import gzip
import re
from typing import BinaryIO
import numpy as np
import pandas as pd

TRANSITIONS = {("A", "G"), ("G", "A"), ("C", "T"), ("T", "C")}
TRANSVERSIONS = {
    ("A", "C"), ("C", "A"), ("A", "T"), ("T", "A"),
    ("G", "C"), ("C", "G"), ("G", "T"), ("T", "G"),
}

IMPACT_SCORE_MAP = {
    "HIGH": 3,
    "MODERATE": 2,
    "LOW": 1,
    "MODIFIER": 0,
}

HIGH_IMPACT_CONSEQUENCES = {
    "stop_gained",
    "frameshift_variant",
    "splice_acceptor_variant",
    "splice_donor_variant",
    "start_lost",
    "stop_lost",
    "transcript_ablation",
}

# Exact column schema shared between CSV training data and uploaded VCF inference
EXACT_FEATURE_COLUMNS = [
    "is_transition",
    "is_transversion",
    "is_snv",
    "is_insertion",
    "is_deletion",
    "variant_length",
    "is_het",
    "is_hom_alt",
    "allele_freq",
    "is_rare_variant",
    "impact_score",
    "is_high_impact",
    "qual",
    "cadd_phred",
    "revel_score",
    "sift_score",
    "spliceai_score",
]


def _classify_alleles(ref: str, alt: str, explicit_type: str = "") -> tuple[int, int, int, int, int, int]:
    """Returns (is_transition, is_transversion, is_snv, is_insertion, is_deletion, variant_length)."""
    ref_u = str(ref).strip().upper()
    alt_u = str(alt).strip().upper()
    vtype_l = str(explicit_type).strip().lower()

    is_ti = 0
    is_tv = 0
    is_snv = 0
    is_ins = 0
    is_del = 0

    if vtype_l == "snv" or (len(ref_u) == 1 and len(alt_u) == 1 and ref_u != "." and alt_u != "."):
        is_snv = 1
        var_len = 1
        if (ref_u, alt_u) in TRANSITIONS:
            is_ti = 1
        elif (ref_u, alt_u) in TRANSVERSIONS:
            is_tv = 1
    elif vtype_l == "insertion" or len(ref_u) < len(alt_u):
        is_ins = 1
        var_len = max(1, len(alt_u) - len(ref_u))
    elif vtype_l == "deletion" or len(ref_u) > len(alt_u):
        is_del = 1
        var_len = max(1, len(ref_u) - len(alt_u))
    else:
        var_len = max(1, abs(len(alt_u) - len(ref_u)))

    return is_ti, is_tv, is_snv, is_ins, is_del, var_len


def _parse_genotype_flags(gt_raw: str, zygosity_raw: str = "") -> tuple[int, int]:
    """
    Returns (is_het, is_hom_alt).
    Handles standard VCF genotypes (0/1, 1/1, 0|1, 1|1) and Excel-mangled '01-Jan' for '1/1'.
    """
    gt = str(gt_raw).strip().lower()
    zyg = str(zygosity_raw).strip().lower()

    if gt in {"0/1", "1/0", "0|1", "1|0"} or zyg == "heterozygous":
        return 1, 0
    if gt in {"1/1", "1|1", "01-jan", "1-jan"} or (zyg == "homozygous" and gt not in {"0/0", "0|0"}):
        return 0, 1
    return 0, 0


def engineer_features_from_csv(df: pd.DataFrame, af_threshold: float = 0.01) -> tuple[pd.DataFrame, dict]:
    """
    Transforms the labelled CSV dataset into:
      1. X_df with EXACT_FEATURE_COLUMNS
      2. Dataset-level summary statistics matching the VCF summary schema
    """
    rows = []
    for _, r in df.iterrows():
        is_ti, is_tv, is_snv, is_ins, is_del, calc_len = _classify_alleles(
            r.get("ref", ""), r.get("alt", ""), r.get("variant_type", "")
        )
        v_len = pd.to_numeric(r.get("variant_length", calc_len), errors="coerce")
        if pd.isna(v_len):
            v_len = calc_len

        is_het, is_hom_alt = _parse_genotype_flags(r.get("genotype", ""), r.get("zygosity", ""))

        af = pd.to_numeric(r.get("allele_freq", np.nan), errors="coerce")
        is_rare = 1 if (not pd.isna(af) and af < af_threshold) else 0

        impact_str = str(r.get("impact", "")).strip().upper()
        conseq_str = str(r.get("consequence", "")).strip().lower()
        if impact_str not in IMPACT_SCORE_MAP and any(t in conseq_str for t in HIGH_IMPACT_CONSEQUENCES):
            impact_str = "HIGH"
        impact_score = IMPACT_SCORE_MAP.get(impact_str, 0)
        is_high_impact = 1 if impact_str == "HIGH" else 0

        rows.append({
            "is_transition": is_ti,
            "is_transversion": is_tv,
            "is_snv": is_snv,
            "is_insertion": is_ins,
            "is_deletion": is_del,
            "variant_length": float(v_len),
            "is_het": is_het,
            "is_hom_alt": is_hom_alt,
            "allele_freq": float(af) if not pd.isna(af) else np.nan,
            "is_rare_variant": is_rare,
            "impact_score": impact_score,
            "is_high_impact": is_high_impact,
            "qual": float(pd.to_numeric(r.get("QUAL", np.nan), errors="coerce")),
            "cadd_phred": float(pd.to_numeric(r.get("CADD_phred", np.nan), errors="coerce")),
            "revel_score": float(pd.to_numeric(r.get("REVEL_score", np.nan), errors="coerce")),
            "sift_score": float(pd.to_numeric(r.get("SIFT_score", np.nan), errors="coerce")),
            "spliceai_score": float(pd.to_numeric(r.get("SpliceAI_score", np.nan), errors="coerce")),
        })

    X_df = pd.DataFrame(rows, columns=EXACT_FEATURE_COLUMNS)
    summary = compute_sample_level_summary(X_df)
    return X_df, summary


def _parse_info_map(info_str: str) -> dict[str, str]:
    info = {}
    if not info_str or info_str == ".":
        return info
    for item in info_str.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            info[k.upper()] = v
    return info


def _extract_vcf_impact(info_map: dict[str, str]) -> str:
    if "IMPACT" in info_map:
        val = info_map["IMPACT"].split(",")[0].strip().upper()
        if val in IMPACT_SCORE_MAP:
            return val
    for tag in ("ANN", "CSQ"):
        raw = info_map.get(tag, "")
        for tx in raw.split(","):
            parts = [p.strip() for p in tx.split("|")]
            for p in parts:
                if p.upper() in IMPACT_SCORE_MAP:
                    return p.upper()
                if any(term in p.lower() for term in HIGH_IMPACT_CONSEQUENCES):
                    return "HIGH"
    return "MODIFIER"


def engineer_features_from_vcf(
    file_obj: BinaryIO,
    is_gz: bool = False,
    af_threshold: float = 0.01,
) -> tuple[pd.DataFrame, dict, list[str]]:
    """
    Streams an uploaded .vcf or .vcf.gz file and produces:
      1. X_vcf DataFrame with EXACT_FEATURE_COLUMNS (matching training data)
      2. Sample-level engineered feature summary dict (Ti/Tv, SNVs, Indels, Het/Hom, Rare, High-Impact)
      3. Optional ground-truth labels if CLNSIG/LABEL exists in VCF INFO
    """
    file_obj.seek(0)
    stream = (
        gzip.open(file_obj, "rt", encoding="utf-8")
        if is_gz
        else (line.decode("utf-8") for line in file_obj)
    )

    rows = []
    optional_true_labels = []

    for raw_line in stream:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        cols = line.split("\t")
        if len(cols) < 8:
            continue

        _, _, _, ref, alt_str, qual_str, _, info_str = cols[:8]
        info_map = _parse_info_map(info_str)

        # Parse sample genotype (first sample column if present)
        gt_raw = ""
        if len(cols) > 9:
            fmt_keys = cols[8].split(":")
            if "GT" in fmt_keys:
                gt_idx = fmt_keys.index("GT")
                sample_vals = cols[9].split(":")
                if gt_idx < len(sample_vals):
                    gt_raw = sample_vals[gt_idx]

        is_het, is_hom_alt = _parse_genotype_flags(gt_raw)

        # Parse numeric annotations from INFO if available (missing values are imputed by pipeline)
        af_val = np.nan
        if "AF" in info_map:
            try:
                af_val = float(info_map["AF"].split(",")[0])
            except ValueError:
                af_val = np.nan

        qual_val = np.nan
        if qual_str != ".":
            try:
                qual_val = float(qual_str)
            except ValueError:
                qual_val = np.nan

        def _get_float_tag(*keys: str) -> float:
            for k in keys:
                if k in info_map:
                    try:
                        return float(info_map[k].split(",")[0])
                    except ValueError:
                        continue
            return np.nan

        cadd_val = _get_float_tag("CADD_PHRED", "CADD")
        revel_val = _get_float_tag("REVEL_SCORE", "REVEL")
        sift_val = _get_float_tag("SIFT_SCORE", "SIFT")
        spliceai_val = _get_float_tag("SPLICEAI_SCORE", "SPLICEAI")

        impact_str = _extract_vcf_impact(info_map)
        impact_score = IMPACT_SCORE_MAP.get(impact_str, 0)
        is_high_impact = 1 if impact_str == "HIGH" else 0

        for alt in alt_str.split(","):
            alt_clean = alt.strip()
            if not alt_clean or alt_clean.startswith("<"):
                continue

            is_ti, is_tv, is_snv, is_ins, is_del, v_len = _classify_alleles(ref, alt_clean)
            is_rare = 1 if (not np.isnan(af_val) and af_val < af_threshold) else 0

            rows.append({
                "is_transition": is_ti,
                "is_transversion": is_tv,
                "is_snv": is_snv,
                "is_insertion": is_ins,
                "is_deletion": is_del,
                "variant_length": float(v_len),
                "is_het": is_het,
                "is_hom_alt": is_hom_alt,
                "allele_freq": af_val,
                "is_rare_variant": is_rare,
                "impact_score": impact_score,
                "is_high_impact": is_high_impact,
                "qual": qual_val,
                "cadd_phred": cadd_val,
                "revel_score": revel_val,
                "sift_score": sift_val,
                "spliceai_score": spliceai_val,
            })

            # Check if VCF carries ground-truth labels (e.g., LABEL=Pathogenic or CLNSIG=Pathogenic)
            raw_lbl = info_map.get("LABEL") or info_map.get("CLNSIG") or ""
            if raw_lbl:
                lbl_norm = "Pathogenic" if "pathogenic" in raw_lbl.lower() else (
                    "Benign" if "benign" in raw_lbl.lower() else ""
                )
                if lbl_norm:
                    optional_true_labels.append(lbl_norm)

    file_obj.seek(0)
    X_vcf = pd.DataFrame(rows, columns=EXACT_FEATURE_COLUMNS)
    summary = compute_sample_level_summary(X_vcf)
    return X_vcf, summary, optional_true_labels


def compute_sample_level_summary(X_df: pd.DataFrame) -> dict:
    """Computes the 8 engineered summary features from the feature DataFrame."""
    if X_df.empty:
        return {
            "transitions": 0,
            "transversions": 0,
            "ti_tv_ratio": 0.0,
            "total_snvs": 0,
            "total_insertions": 0,
            "total_deletions": 0,
            "het_count": 0,
            "hom_alt_count": 0,
            "het_hom_ratio": 0.0,
            "rare_variant_count": 0,
            "high_impact_count": 0,
            "total_variants_evaluated": 0,
        }

    transitions = int(X_df["is_transition"].sum())
    transversions = int(X_df["is_transversion"].sum())
    ti_tv_ratio = round(transitions / transversions, 4) if transversions > 0 else 0.0

    total_snvs = int(X_df["is_snv"].sum())
    total_insertions = int(X_df["is_insertion"].sum())
    total_deletions = int(X_df["is_deletion"].sum())

    het_count = int(X_df["is_het"].sum())
    hom_alt_count = int(X_df["is_hom_alt"].sum())
    het_hom_ratio = round(het_count / hom_alt_count, 4) if hom_alt_count > 0 else float(het_count)

    rare_variant_count = int(X_df["is_rare_variant"].sum())
    high_impact_count = int(X_df["is_high_impact"].sum())

    return {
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
        "total_variants_evaluated": int(len(X_df)),
    }