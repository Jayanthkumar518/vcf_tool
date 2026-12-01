from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse

from app.handler.auth_handler import verify_active_user
from app.repository import genomics_repo
from app.service import (
    civic_service,
    clinical_genomics_service,
    ml_service,
    pdf_report_service,
    vcf_service,
)
from app.worker.tasks import get_job_state, process_vcf_async_task, set_job_state

router = APIRouter(tags=["VCF Genomics & Clinical Workbench"])

STORAGE_DIR = Path(os.environ.get("STORAGE_DIR", "storage"))
STORAGE_DIR.mkdir(parents=True, exist_ok=True)


async def _run_full_sync_pipeline(
    file: UploadFile,
    current_user: dict,
    preview_limit: int = 50,
    persist: bool = True,
) -> dict:
    is_gz, size_bytes = vcf_service.validate_vcf_stream_metadata(file.filename or "uploaded.vcf", file.file)
    analysis = vcf_service.analyze_vcf_stream(file.file, is_gz=is_gz, preview_limit=preview_limit)
    clinical = clinical_genomics_service.run_clinical_genomics_pipeline(file.file, is_gz=is_gz)
    ml_results = ml_service.predict_on_uploaded_vcf(file.file, is_gz=is_gz)

    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    user_email = current_user.get("email") or current_user.get("username") or "analyst"

    provenance = {}
    if persist:
        provenance = vcf_service.persist_vcf_to_storage_and_db(
            filename=file.filename or "uploaded.vcf",
            file_obj=file.file,
            size_bytes=size_bytes,
            user_id=user_id,
            analysis=analysis,
        )

    top_genes = list(analysis["distributions"]["by_gene"].keys())[:8]
    civic_interpretations, civic_errors = await civic_service.enrich_top_genes(top_genes)

    public_analysis = {k: v for k, v in analysis.items() if not k.startswith("_")}
    return {
        "filename": file.filename or "uploaded.vcf",
        "size_bytes": size_bytes,
        "status": "Verified & Analyzed",
        "analyzed_by": user_email,
        "provenance": provenance,
        **public_analysis,
        "clinical_genomics": clinical,
        "ml_predictions": ml_results,
        "civic_interpretations": civic_interpretations,
        "civic_errors": civic_errors,
    }


@router.post("/analyze-vcf/")
async def analyze_vcf_endpoint(
    file: UploadFile = File(...),
    preview_limit: int = Query(50, ge=10, le=500),
    current_user: dict = Depends(verify_active_user),
):
    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    payload = await _run_full_sync_pipeline(file, current_user, preview_limit=preview_limit, persist=True)
    genomics_repo.log_audit_event(
        user_id=user_id,
        action="VCF_ANALYZED",
        resource_type="vcf_file",
        resource_id=payload["filename"],
        details={
            "total_sites": payload["summary"]["total_variant_sites"],
            "acmg_pathogenic": payload["clinical_genomics"]["acmg_summary"]["actionable_pathogenic_count"],
        },
    )
    return payload


@router.post("/analyze-vcf/async")
async def analyze_vcf_async_endpoint(
    file: UploadFile = File(...),
    preview_limit: int = Query(50, ge=10, le=500),
    current_user: dict = Depends(verify_active_user),
):
    """Dispatches multi-gigabyte VCF analysis to the Celery + Redis background worker."""
    is_gz, size_bytes = vcf_service.validate_vcf_stream_metadata(file.filename or "uploaded.vcf", file.file)
    file.file.seek(0)

    job_id = str(uuid.uuid4())
    safe_name = f"async_{job_id}_{Path(file.filename or 'uploaded.vcf').name}"
    staged_path = STORAGE_DIR / safe_name
    with staged_path.open("wb") as out_fh:
        shutil.copyfileobj(file.file, out_fh)

    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    user_email = current_user.get("email") or current_user.get("username") or "analyst"

    set_job_state(job_id, {"job_id": job_id, "status": "QUEUED", "percent": 5, "stage": "Queued for Celery genomic worker..."})
    process_vcf_async_task.delay(
        job_id=job_id,
        file_path=str(staged_path),
        original_filename=file.filename or "uploaded.vcf",
        user_id=user_id,
        user_email=user_email,
        preview_limit=preview_limit,
    )

    genomics_repo.log_audit_event(
        user_id=user_id,
        action="ASYNC_VCF_QUEUED",
        resource_type="analysis_job",
        resource_id=job_id,
        details={"filename": file.filename, "size_bytes": size_bytes},
    )
    return {"job_id": job_id, "status": "QUEUED", "filename": file.filename, "size_bytes": size_bytes}


@router.get("/jobs/{job_id}")
async def get_async_job_status(job_id: str, current_user: dict = Depends(verify_active_user)):
    state = get_job_state(job_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Background job '{job_id}' not found.")
    return state


@router.get("/jobs/{job_id}/stream")
async def stream_async_job_sse(job_id: str):
    """Server-Sent Events (SSE) stream for live frontend progress bars."""
    async def event_generator():
        for _ in range(300):
            state = get_job_state(job_id)
            if not state:
                yield f"data: {json.dumps({'job_id': job_id, 'status': 'NOT_FOUND'})}\n\n"
                break
            yield f"data: {json.dumps(state, default=str)}\n\n"
            if state.get("status") in {"COMPLETED", "FAILED"}:
                break
            await asyncio.sleep(0.8)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/analyze-vcf/report")
async def download_text_report_endpoint(
    file: UploadFile = File(...),
    current_user: dict = Depends(verify_active_user),
):
    is_gz, size_bytes = vcf_service.validate_vcf_stream_metadata(file.filename or "uploaded.vcf", file.file)
    analysis = vcf_service.analyze_vcf_stream(file.file, is_gz=is_gz, preview_limit=25)
    report_txt = vcf_service.generate_plain_text_report(file.filename or "uploaded.vcf", size_bytes, analysis)
    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    genomics_repo.log_audit_event(user_id, "EXPORT_TXT_REPORT", "report", file.filename or "uploaded.vcf")
    return Response(
        content=report_txt,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{file.filename}_report.txt"'},
    )


@router.post("/analyze-vcf/pdf-report")
async def download_clinical_pdf_report_endpoint(
    file: UploadFile = File(...),
    current_user: dict = Depends(verify_active_user),
):
    """Generates and returns a hospital-ready Clinical Genomics PDF report."""
    payload = await _run_full_sync_pipeline(file, current_user, preview_limit=25, persist=False)
    pdf_bytes = pdf_report_service.generate_clinical_pdf_report(payload)
    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    genomics_repo.log_audit_event(user_id, "EXPORT_CLINICAL_PDF", "report", payload["filename"])
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{payload["filename"]}_clinical_report.pdf"'},
    )


@router.post("/analyze-vcf/export-filtered")
async def export_filtered_vcf_endpoint(
    file: UploadFile = File(...),
    pass_only: bool = Query(True),
    pathogenic_only: bool = Query(False),
    current_user: dict = Depends(verify_active_user),
):
    """Streams through the uploaded VCF and exports a clean, filtered subset VCF file."""
    is_gz, _ = vcf_service.validate_vcf_stream_metadata(file.filename or "uploaded.vcf", file.file)
    file.file.seek(0)
    raw_stream = gzip.open(file.file, "rb") if is_gz else file.file
    text_stream = io.TextIOWrapper(raw_stream, encoding="utf-8", errors="replace")

    out_lines: list[str] = []
    kept = 0
    for line in text_stream:
        stripped = line.rstrip("\r\n")
        if not stripped:
            continue
        if stripped.startswith("#"):
            if stripped.startswith("#CHROM"):
                out_lines.append('##FILTER=<ID=VariantScopeFiltered,Description="Filtered by VariantScope Clinical Workbench">')
            out_lines.append(stripped)
            continue
        parts = stripped.split("\t")
        if len(parts) < 8:
            continue
        filt = parts[6].strip()
        if pass_only and filt not in {"PASS", "."}:
            continue
        if pathogenic_only:
            info_map = clinical_genomics_service._parse_info_dict(parts[7])
            genes = clinical_genomics_service._extract_genes(info_map)
            effect, impact = clinical_genomics_service._extract_effect_and_impact(info_map, parts[3], parts[4].split(",")[0])
            tier, _, _ = clinical_genomics_service._classify_acmg_amp(
                genes=genes, effect=effect, impact=impact, af=None, clnsig=info_map.get("CLNSIG"), cadd=None
            )
            if tier not in {"Pathogenic", "Likely Pathogenic"}:
                continue
        out_lines.append(stripped)
        kept += 1

    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    genomics_repo.log_audit_event(
        user_id,
        "EXPORT_FILTERED_VCF",
        "vcf_file",
        file.filename or "filtered.vcf",
        details={"pass_only": pass_only, "pathogenic_only": pathogenic_only, "retained_variants": kept},
    )
    base_name = (file.filename or "variants.vcf").replace(".vcf.gz", "").replace(".vcf", "")
    return Response(
        content="\n".join(out_lines) + "\n",
        media_type="text/vcard; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{base_name}_filtered.vcf"'},
    )


@router.get("/uploads")
async def list_user_uploads(current_user: dict = Depends(verify_active_user)):
    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    return {"uploads": genomics_repo.list_uploads_by_user(user_id)}


@router.get("/audit/logs")
async def get_user_audit_logs(current_user: dict = Depends(verify_active_user)):
    user_id = int(current_user.get("user_id") or current_user.get("id") or 1)
    return {"logs": genomics_repo.list_audit_logs(user_id)}
