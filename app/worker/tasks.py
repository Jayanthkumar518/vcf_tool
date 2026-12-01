from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import redis
from dotenv import load_dotenv

from app.repository import genomics_repo
from app.service import civic_service, clinical_genomics_service, ml_service, vcf_service
from app.worker.celery_app import REDIS_URL, celery_app

load_dotenv()

_LOCAL_JOB_FALLBACK: dict[str, dict] = {}


def _get_redis():
    try:
        client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def set_job_state(job_id: str, payload: dict) -> None:
    r = _get_redis()
    if r is not None:
        r.setex(f"variantscope:job:{job_id}", 86400, json.dumps(payload, default=str))
    else:
        _LOCAL_JOB_FALLBACK[job_id] = payload


def get_job_state(job_id: str) -> dict | None:
    r = _get_redis()
    if r is not None:
        raw = r.get(f"variantscope:job:{job_id}")
        return json.loads(raw) if raw else None
    return _LOCAL_JOB_FALLBACK.get(job_id)


@celery_app.task(name="variantscope.process_vcf_async")
def process_vcf_async_task(
    job_id: str,
    file_path: str,
    original_filename: str,
    user_id: int,
    user_email: str,
    preview_limit: int = 50,
) -> dict:
    """Executes full streaming VCF, Clinical ACMG/Cohort, ML, and CIViC enrichment asynchronously."""
    try:
        set_job_state(job_id, {"job_id": job_id, "status": "RUNNING", "percent": 15, "stage": "Validating VCF headers & GZIP stream..."})
        p = Path(file_path)
        with p.open("rb") as fh:
            is_gz, size_bytes = vcf_service.validate_vcf_stream_metadata(original_filename, fh)

            set_job_state(job_id, {"job_id": job_id, "status": "RUNNING", "percent": 35, "stage": "Streaming variant loci & computing Ti/Tv distributions..."})
            analysis = vcf_service.analyze_vcf_stream(fh, is_gz=is_gz, preview_limit=preview_limit)

            set_job_state(job_id, {"job_id": job_id, "status": "RUNNING", "percent": 60, "stage": "Running ACMG/AMP tiering, Tumor-Normal/Trio & PGx analysis..."})
            clinical = clinical_genomics_service.run_clinical_genomics_pipeline(fh, is_gz=is_gz)

            set_job_state(job_id, {"job_id": job_id, "status": "RUNNING", "percent": 75, "stage": "Executing Supervised & K-Means ML stratification..."})
            ml_results = ml_service.predict_on_uploaded_vcf(fh, is_gz=is_gz)

            set_job_state(job_id, {"job_id": job_id, "status": "RUNNING", "percent": 88, "stage": "Persisting provenance to PostgreSQL & querying CIViC..."})
            provenance = vcf_service.persist_vcf_to_storage_and_db(
                filename=original_filename,
                file_obj=fh,
                size_bytes=size_bytes,
                user_id=user_id,
                analysis=analysis,
            )

        top_genes = list(analysis["distributions"]["by_gene"].keys())[:8]
        civic_interpretations, civic_errors = asyncio.run(civic_service.enrich_top_genes(top_genes))

        public_analysis = {k: v for k, v in analysis.items() if not k.startswith("_")}
        final_result = {
            "filename": original_filename,
            "size_bytes": size_bytes,
            "status": "Verified & Analyzed (Async Worker)",
            "analyzed_by": user_email,
            "provenance": provenance,
            **public_analysis,
            "clinical_genomics": clinical,
            "ml_predictions": ml_results,
            "civic_interpretations": civic_interpretations,
            "civic_errors": civic_errors,
        }

        genomics_repo.log_audit_event(
            user_id=user_id,
            action="ASYNC_VCF_ANALYSIS_COMPLETED",
            resource_type="analysis_job",
            resource_id=job_id,
            details={"filename": original_filename, "total_sites": analysis["summary"]["total_variant_sites"]},
        )

        set_job_state(
            job_id,
            {
                "job_id": job_id,
                "status": "COMPLETED",
                "percent": 100,
                "stage": "Analysis complete",
                "result": final_result,
            },
        )
        return {"job_id": job_id, "status": "COMPLETED"}

    except Exception as exc:
        set_job_state(
            job_id,
            {
                "job_id": job_id,
                "status": "FAILED",
                "percent": 100,
                "stage": f"Error: {exc}",
                "error": str(exc),
            },
        )
        raise
