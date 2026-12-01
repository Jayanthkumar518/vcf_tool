import gzip
import re
from typing import BinaryIO
import pandas as pd

TRANSITIONS = {("A", "G"), ("G", "A"), ("C", "T"), ("T", "C")}
TRANSVERSIONS = {
    ("A", "C"), ("C", "A"), ("A", "T"), ("T", "A"),
    ("G", "C"), ("C", "G"), ("G", "T"), ("T", "G"),
}

HIGH_IMPACT_TERMS = {
    "stop_gained",
    "frameshift_variant",
    "splice_acceptor_variant",
    "splice_donor_variant",
    "start_lost",
    "stop_lost",
    "transcript_ablation",
}

# Canonical feature schema matching your feature engineering table
CANONICAL_FEATURE_COLUMNS = [
    "transitions",
    "transversions",
    "ti_tv_ratio",
    "total_snvs",
    "total_insertions",
    "total_deletions",
    "het_hom_ratio",
    "rare_variant_count",
    "high_impact_count",
]


def _parse_info_dict(info_str: str) -> dict[str, str]:
    info_map = {}
    if not info_str or info_str == ".":
        return info_map
    for item in info_str.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            info_map[k] = v
    return info_map


def _is_high_impact(info_map: dict[str, str]) -> bool:
    """Checks SnpEff (ANN) / VEP (CSQ) impact fields and high-impact SO terms."""
    for tag in ("ANN", "CSQ"):
        raw = info_map.get(tag, "")
        if not raw:
            continue
        for transcript in raw.split(","):
            parts = [p.strip() for p in transcript.split("|")]
            if "HIGH" in (p.upper() for p in parts):
                return True
            for part in parts:
                for subterm in part.lower().split("&"):
                    if subterm in HIGH_IMPACT_TERMS:
                        return True
    return False


def extract_vcf_features(
    file_obj: BinaryIO,
    is_gz: bool = False,
    af_threshold: float = 0.01,
    expected_columns: list[str] | None = None,
) -> tuple[dict, pd.DataFrame]:
    """
    Streams a VCF file to compute sample-level genomic features and returns:
      1. Detailed feature dictionary (including raw counts & ratios)
      2. 1-row DataFrame aligned strictly to `expected_columns`
    """
    file_obj.seek(0)
    stream = (
        gzip.open(file_obj, "rt", encoding="utf-8")
        if is_gz
        else (line.decode("utf-8") for line in file_obj)
    )

    transitions = 0
    transversions = 0
    total_snvs = 0
    total_insertions = 0
    total_deletions = 0
    het_count = 0
    hom_alt_count = 0
    rare_variant_count = 0
    high_impact_count = 0
    total_records = 0

    for raw_line in stream:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        cols = line.split("\t")
        if len(cols) < 8:
            continue

        total_records += 1
        _, _, _, ref, alt_str, _, _, info_str = cols[:8]
        ref_u = ref.upper()
        alts = [a.strip().upper() for a in alt_str.split(",") if a.strip()]

        # 1. Sequence variant counts (SNVs, Insertions, Deletions) & Ti/Tv
        for alt_u in alts:
            if alt_u.startswith("<") or "[" in alt_u or "]" in alt_u:
                continue  # Skip symbolic structural alleles
            if len(ref_u) == 1 and len(alt_u) == 1:
                total_snvs += 1
                pair = (ref_u, alt_u)
                if pair in TRANSITIONS:
                    transitions += 1
                elif pair in TRANSVERSIONS:
                    transversions += 1
            elif len(ref_u) < len(alt_u):
                total_insertions += 1
            elif len(ref_u) > len(alt_u):
                total_deletions += 1

        # 2. Genotype distribution (Het vs Hom Alt across sample columns)
        if len(cols) > 9:
            fmt_fields = cols[8].split(":")
            if "GT" in fmt_fields:
                gt_idx = fmt_fields.index("GT")
                for sample_col in cols[9:]:
                    sample_parts = sample_col.split(":")
                    if gt_idx >= len(sample_parts):
                        continue
                    alleles = [
                        a for a in re.split(r"[/|]", sample_parts[gt_idx]) if a and a != "."
                    ]
                    if len(alleles) == 2:
                        if alleles[0] != alleles[1]:
                            het_count += 1
                        elif alleles[0] != "0":
                            hom_alt_count += 1

        # 3. Rare variant count (AF < af_threshold) & High-impact functional count
        info_map = _parse_info_dict(info_str)
        if "AF" in info_map:
            for af_token in info_map["AF"].split(","):
                try:
                    if float(af_token) < af_threshold:
                        rare_variant_count += 1
                        break
                except ValueError:
                    continue

        if _is_high_impact(info_map):
            high_impact_count += 1

    file_obj.seek(0)

    ti_tv_ratio = round(transitions / transversions, 4) if transversions > 0 else 0.0
    het_hom_ratio = (
        round(het_count / hom_alt_count, 4) if hom_alt_count > 0 else float(het_count)
    )

    feature_dict = {
        "transitions": transitions,
        "transversions": transversions,
        "ti_tv_ratio": ti_tv_ratio,
        "total_snvs": total_snvs,
        "total_insertions": total_insertions,
        "total_deletions": total_deletions,
        "het_count": het_count,
        "hom_alt_count": hom_alt_count,
        "het_hom_ratio": het_hom_ratio,
        "rare_variant_count": rare_variant_count,
        "high_impact_count": high_impact_count,
        "total_records": total_records,
    }

    target_cols = expected_columns or CANONICAL_FEATURE_COLUMNS
    aligned_row = {col: feature_dict.get(col, 0.0) for col in target_cols}
    feature_df = pd.DataFrame([aligned_row], columns=target_cols)

    return feature_dict, feature_df