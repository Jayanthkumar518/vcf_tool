import gzip
import hashlib
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO
from app.repository import genomics_repo
from app.service.exceptions import ValidationError
from app.service.hotspot_fallback import lookup_hotspot_fallback

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORAGE_DIR = PROJECT_ROOT / "storage"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 5 * 1024 * 1024 * 1024  # 5 GB
REQUIRED_COLS = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO"]

TRANSITIONS = {("A", "G"), ("G", "A"), ("C", "T"), ("T", "C")}
TRANSVERSIONS = {
    ("A", "C"), ("C", "A"), ("A", "T"), ("T", "A"),
    ("G", "C"), ("C", "G"), ("G", "T"), ("T", "G"),
}

CONSEQUENCE_MAP = {
    "missense_variant": "Missense",
    "synonymous_variant": "Synonymous",
    "stop_gained": "Nonsense (Stop-Gained)",
    "stop_lost": "Stop-Lost",
    "start_lost": "Start-Lost",
    "frameshift_variant": "Frameshift",
    "inframe_insertion": "Inframe Insertion",
    "inframe_deletion": "Inframe Deletion",
    "splice_acceptor_variant": "Splice-Site",
    "splice_donor_variant": "Splice-Site",
    "splice_region_variant": "Splice-Region",
    "intron_variant": "Intronic",
    "5_prime_utr_variant": "5' UTR",
    "3_prime_utr_variant": "3' UTR",
    "intergenic_region": "Intergenic",
    "intergenic_variant": "Intergenic",
    "upstream_gene_variant": "Upstream/Downstream",
    "downstream_gene_variant": "Upstream/Downstream",
}


def validate_vcf_stream_metadata(filename: str, file_obj: BinaryIO) -> tuple[bool, int]:
    lower_name = (filename or "").lower()
    if not lower_name.endswith((".vcf", ".vcf.gz")):
        raise ValidationError("Invalid file format. Only .vcf or .vcf.gz files are accepted.")

    file_obj.seek(0, 2)
    size_bytes = file_obj.tell()
    file_obj.seek(0)

    if size_bytes == 0:
        raise ValidationError("Uploaded file is empty.")
    if size_bytes > MAX_FILE_SIZE:
        raise ValidationError("File exceeds the 5 GB limit.")

    is_gz = lower_name.endswith(".vcf.gz")
    if is_gz:
        magic = file_obj.read(2)
        file_obj.seek(0)
        if magic != b"\x1f\x8b":
            raise ValidationError("File has .vcf.gz extension but is not a valid GZIP archive.")

    return is_gz, size_bytes


def classify_sequence_variant(ref: str, alt: str, info_str: str = "") -> str:
    alt_u, ref_u = alt.upper(), ref.upper()
    if alt_u.startswith("<") and alt_u.endswith(">"):
        return f"SV ({alt_u[1:-1]})"
    if "[" in alt_u or "]" in alt_u:
        return "SV (BND)"

    for field in info_str.split(";"):
        if field.startswith("SVTYPE="):
            sv_type = field.split("=", 1)[1].strip().upper()
            if sv_type:
                return f"SV ({sv_type})"

    if len(ref_u) == 1 and len(alt_u) == 1:
        return "SNP"
    if len(ref_u) < len(alt_u) and alt_u.startswith(ref_u):
        return "Insertion"
    if len(ref_u) > len(alt_u) and ref_u.startswith(alt_u):
        return "Deletion"
    if len(ref_u) == len(alt_u) and len(ref_u) > 1:
        return "MNP"
    return "Complex Indel"


def extract_functional_consequences(info_str: str) -> list[str]:
    if not info_str or info_str == ".":
        return ["Unannotated"]

    found = set()
    for field in info_str.split(";"):
        if "=" not in field:
            continue
        key, val = field.split("=", 1)
        if key in {"ANN", "CSQ"}:
            for transcript in val.split(","):
                parts = transcript.split("|")
                if len(parts) > 1 and parts[1]:
                    for raw_term in parts[1].split("&"):
                        term = raw_term.strip().lower()
                        found.add(CONSEQUENCE_MAP.get(term, raw_term.strip()))
        elif key == "MC":
            for item in val.split(","):
                term = item.split("|")[-1].strip().lower()
                if term:
                    found.add(CONSEQUENCE_MAP.get(term, item.split("|")[-1].strip()))
    return list(found) if found else ["Unannotated"]


def extract_genes_from_info(info_str: str) -> list[str]:
    if not info_str or info_str == ".":
        return []

    genes = set()
    for field in info_str.split(";"):
        if "=" not in field:
            continue
        key, val = field.split("=", 1)
        if key in {"GENE", "SYMBOL", "Gene"}:
            for g in val.split(","):
                if g and g != ".":
                    genes.add(g.strip().upper())
        elif key == "GENEINFO":
            for entry in val.split("|"):
                gene_name = entry.split(":", 1)[0].strip().upper()
                if gene_name:
                    genes.add(gene_name)
        elif key in {"ANN", "CSQ"}:
            for transcript in val.split(","):
                parts = transcript.split("|")
                if len(parts) > 3 and parts[3].strip():
                    genes.add(parts[3].strip().upper())
    return list(genes)


def analyze_vcf_stream(file_obj: BinaryIO, is_gz: bool, preview_limit: int = 50, db_persist_limit: int = 500) -> dict:
    try:
        file_obj.seek(0)
        stream = (
            gzip.open(file_obj, "rt", encoding="utf-8")
            if is_gz
            else (line.decode("utf-8") for line in file_obj)
        )

        metadata = {}
        samples = []
        has_format = False
        has_header = False

        total_sites = 0
        ti_count = 0
        tv_count = 0
        unannotated_gene_sites = 0

        seq_type_counts = Counter()
        func_type_counts = Counter()
        chrom_counts = Counter()
        gene_counts = Counter()
        preview_variants = []
        db_variant_rows = []

        for line_idx, raw_line in enumerate(stream):
            line = raw_line.strip()
            if not line:
                continue

            if line_idx == 0:
                if not line.startswith("##fileformat=VCF"):
                    raise ValueError("Missing '##fileformat=VCF' header on line 1.")
                metadata["fileformat"] = line.split("=", 1)[1]
                has_format = True
                continue

            if line.startswith("##"):
                if not has_header and "=" in line:
                    k, v = line[2:].split("=", 1)
                    if k in {"fileDate", "source", "reference"}:
                        metadata[k] = v
                continue

            if line.startswith("#CHROM"):
                cols = line.split("\t")
                if cols[:8] != REQUIRED_COLS:
                    raise ValueError("Invalid #CHROM header columns.")
                has_header = True
                if len(cols) > 9:
                    samples = cols[9:]
                continue

            if not (has_format and has_header):
                raise ValueError("Variant records encountered before valid VCF headers.")

            cols = line.split("\t")
            if len(cols) < 8:
                continue

            total_sites += 1
            chrom, pos_str, var_id, ref, alt_str, _, flt, info_str = cols[:8]
            alts = alt_str.split(",")
            chrom_counts[chrom] += 1

            row_seq_types = []
            for alt in alts:
                v_type = classify_sequence_variant(ref, alt, info_str)
                seq_type_counts[v_type] += 1
                row_seq_types.append(v_type)
                if v_type == "SNP":
                    pair = (ref.upper(), alt.upper())
                    if pair in TRANSITIONS:
                        ti_count += 1
                    elif pair in TRANSVERSIONS:
                        tv_count += 1

            consequences = extract_functional_consequences(info_str)
            genes = extract_genes_from_info(info_str)

            if not genes or consequences == ["Unannotated"]:
                fb = lookup_hotspot_fallback(chrom, int(pos_str), ref, var_id)
                if fb:
                    if not genes and fb.get("gene"):
                        genes = [fb["gene"]]
                    if consequences == ["Unannotated"] and fb.get("effect"):
                        consequences = [f"{fb['effect']} [Fallback]"]

            for c in consequences:
                func_type_counts[c] += 1
            if genes:
                for g in genes:
                    gene_counts[g] += 1
            else:
                unannotated_gene_sites += 1

            record = {
                "chrom": chrom,
                "pos": int(pos_str),
                "id": var_id,
                "ref": ref,
                "alt": alts,
                "variant_type": ", ".join(dict.fromkeys(row_seq_types)),
                "functional_effect": ", ".join(consequences),
                "genes": genes if genes else ["Intergenic / Unannotated"],
                "filter": flt,
            }
            if len(preview_variants) < preview_limit:
                preview_variants.append(record)
            if len(db_variant_rows) < db_persist_limit:
                db_variant_rows.append({**record, "info_raw": info_str})

        if not (has_format and has_header):
            raise ValueError("Incomplete VCF file: missing required headers.")

        ti_tv_ratio = round(ti_count / tv_count, 3) if tv_count > 0 else None
        sorted_genes = dict(gene_counts.most_common())

        return {
            "metadata": metadata,
            "summary": {
                "total_variant_sites": total_sites,
                "sample_count": len(samples),
                "samples": samples,
                "transitions_ti": ti_count,
                "transversions_tv": tv_count,
                "ti_tv_ratio": ti_tv_ratio,
                "unique_genes_affected": len(sorted_genes),
                "unannotated_sites": unannotated_gene_sites,
            },
            "distributions": {
                "by_variant_type": dict(seq_type_counts),
                "by_functional_consequence": dict(func_type_counts),
                "by_chromosome": dict(chrom_counts),
                "by_gene": sorted_genes,
            },
            "variant_preview": preview_variants,
            "_db_variant_rows": db_variant_rows,
        }

    except (UnicodeDecodeError, gzip.BadGzipFile, OSError, ValueError) as exc:
        raise ValidationError(f"VCF Verification Failed: {exc}") from exc
    finally:
        file_obj.seek(0)


def persist_vcf_to_storage_and_db(
    filename: str,
    file_obj: BinaryIO,
    size_bytes: int,
    user_id: int,
    analysis: dict,
) -> dict:
    """Computes SHA-256 checksum, writes file to storage/, and saves provenance + variants via Repository."""
    upload_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    safe_name = Path(filename).name
    dest_path = STORAGE_DIR / f"{upload_id}_{safe_name}"

    hasher = hashlib.sha256()
    file_obj.seek(0)
    with open(dest_path, "wb") as out_f:
        while chunk := file_obj.read(1024 * 1024):
            hasher.update(chunk)
            out_f.write(chunk)
    file_obj.seek(0)

    sha256_hex = hasher.hexdigest()
    relative_uri = f"storage/{dest_path.name}"

    genomics_repo.save_upload_and_variants_tx(
        upload_record={
            "upload_id": upload_id,
            "original_filename": safe_name,
            "sha256": sha256_hex,
            "size_bytes": size_bytes,
            "storage_uri": relative_uri,
            "uploaded_by": user_id,
            "created_at": now,
        },
        job_record={
            "job_id": job_id,
            "upload_id": upload_id,
            "user_id": user_id,
            "status": "COMPLETED",
            "total_sites": analysis["summary"]["total_variant_sites"],
            "ti_tv_ratio": analysis["summary"]["ti_tv_ratio"],
            "created_at": now,
        },
        variant_rows=analysis.get("_db_variant_rows", []),
    )

    return {
        "upload_id": upload_id,
        "job_id": job_id,
        "sha256": sha256_hex,
        "storage_uri": relative_uri,
    }


def get_user_upload_history(user_id: int) -> list[dict]:
    return genomics_repo.list_uploads_by_user(user_id=user_id)


def build_text_report(
    filename: str,
    size_bytes: int,
    analysis: dict,
    civic_data: list[dict],
    analyst_email: str,
) -> str:
    s = analysis["summary"]
    d = analysis["distributions"]
    meta = analysis["metadata"]

    lines = [
        "==========================================================================",
        "             GENOMIC VCF & CIViC CLINICAL VARIANT ANALYSIS REPORT         ",
        "==========================================================================",
        f"Generated (UTC)   : {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}",
        f"Analyst Account   : {analyst_email}",
        f"File Name         : {filename}",
        f"File Size         : {round(size_bytes / (1024 * 1024), 3)} MB ({size_bytes:,} bytes)",
        f"VCF Format        : {meta.get('fileformat', 'Unknown')}",
        f"Reference Genome  : {meta.get('reference', 'Not specified')}",
        "",
        "1. OVERVIEW & TRANSITION / TRANSVERSION (Ti/Tv) RATIO",
        "--------------------------------------------------------------------------",
        f"Total Variant Sites       : {s['total_variant_sites']:,}",
        f"Samples in VCF            : {s['sample_count']} ({', '.join(s['samples']) if s['samples'] else 'None'})",
        f"Transitions (Ti)          : {s['transitions_ti']:,}",
        f"Transversions (Tv)        : {s['transversions_tv']:,}",
        f"Ti/Tv Ratio               : {s['ti_tv_ratio'] if s['ti_tv_ratio'] is not None else 'N/A'}",
        "",
        "2. CLASSIFICATION BY VARIANT TYPE (SEQUENCE / STRUCTURAL)",
        "--------------------------------------------------------------------------",
    ]
    for vtype, count in d["by_variant_type"].items():
        lines.append(f"  - {vtype:<24}: {count:,}")

    lines.extend(["", "3. CLASSIFICATION BY FUNCTIONAL CONSEQUENCE", "--------------------------------------------------------------------------"])
    for effect, count in d["by_functional_consequence"].items():
        lines.append(f"  - {effect:<24}: {count:,}")

    lines.extend(["", "4. CHROMOSOME-WISE VARIANT DISTRIBUTION", "--------------------------------------------------------------------------"])
    for chrom, count in d["by_chromosome"].items():
        lines.append(f"  - Chromosome {chrom:<12}: {count:,}")

    lines.extend(["", "5. GENE-WISE VARIANT DISTRIBUTION (TOP 30 GENES)", "--------------------------------------------------------------------------"])
    if d["by_gene"]:
        for gene, count in list(d["by_gene"].items())[:30]:
            lines.append(f"  - {gene:<24}: {count:,}")
    else:
        lines.append("  No gene annotations found in VCF INFO column.")

    lines.extend(["", "6. CIViC CLINICAL INTERPRETATION (MATCHED CANCER GENES)", "--------------------------------------------------------------------------"])
    if civic_data:
        for g in civic_data:
            lines.append(f"Gene: {g['symbol']} ({g['civic_gene_id']}) | Total CIViC Variants: {g['total_civic_variants']}")
            lines.append(f"URL : {g['civic_url']}")
            lines.append(f"Summary: {g['description'][:350]}...")
            for cv in g["top_curated_variants"][:3]:
                lines.append(f"  * Variant: {cv['name']} ({cv['variant_id']})")
                for ev in cv["evidence"][:2]:
                    therapies = ", ".join(ev["therapies"]) if ev["therapies"] else "None listed"
                    lines.append(
                        f"      - [{ev['evidence_id']}] {ev['type']} | Level {ev['level']} | "
                        f"{ev['significance']} | Disease: {ev['disease']} | Therapies: {therapies}"
                    )
            lines.append("")
    else:
        lines.append("  No matching genes found in CIViC database (or VCF lacks gene symbols).")

    lines.append("==========================================================================")
    return "\n".join(lines)