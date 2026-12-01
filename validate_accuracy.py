import io
import json
from datetime import datetime, timezone
from app.service import clinical_genomics_service, vcf_service

# Curated truth set: (chrom, pos, id, ref, alt, af, ann_effect, ann_impact, gene, true_clnsig, expected_binary)
# expected_binary: "POSITIVE" (Pathogenic / Likely Pathogenic) vs "NEGATIVE" (Benign / Likely Benign)
TRUTH_VARIANTS = [
    # --- True Positives (Known Pathogenic / Likely Pathogenic Drivers) ---
    ("17", 43124027, "rs80357914", "AG", "A", 0.00001, "frameshift_variant", "HIGH", "BRCA1", "Pathogenic", "POSITIVE"),
    ("13", 32339652, "rs80359550", "GT", "G", 0.00001, "frameshift_variant", "HIGH", "BRCA2", "Pathogenic", "POSITIVE"),
    ("17", 7675088,  "rs28934576", "C",  "T", 0.00001, "missense_variant",   "MODERATE", "TP53",  "Pathogenic", "POSITIVE"),
    ("7",  140753336,"rs113488022","A",  "T", 0.00002, "missense_variant",   "MODERATE", "BRAF",  "Pathogenic", "POSITIVE"),
    ("12", 25245350, "rs121913529","C",  "T", 0.00003, "missense_variant",   "MODERATE", "KRAS",  "Pathogenic", "POSITIVE"),
    ("3",  37025749, "rs63750447", "G",  "A", 0.00001, "splice_donor_variant","HIGH",    "MLH1",  "Pathogenic", "POSITIVE"),
    ("5",  112839514,"rs121913332","C",  "T", 0.00001, "stop_gained",        "HIGH",     "APC",   "Pathogenic", "POSITIVE"),
    ("10", 87933147, "rs121909219","C",  "T", 0.00001, "stop_gained",        "HIGH",     "PTEN",  "Pathogenic", "POSITIVE"),
    ("13", 48367512, "rs121913300","G",  "A", 0.00001, "splice_acceptor_variant","HIGH",  "RB1",   "Pathogenic", "POSITIVE"),
    ("7",  117559590,"rs113993960","ATCT","A",0.00040, "inframe_deletion",   "MODERATE", "CFTR",  "Pathogenic", "POSITIVE"),

    # --- True Negatives (Common Benign Polymorphisms, AF > 0.05 -> BA1/BS1) ---
    ("17", 43091434, "rs1799966",  "A",  "G", 0.32000, "missense_variant",   "MODERATE", "BRCA1", "Benign", "NEGATIVE"),
    ("17", 7676154,  "rs1042522",  "G",  "C", 0.41000, "missense_variant",   "MODERATE", "TP53",  "Benign", "NEGATIVE"),
    ("7",  55174772, "rs1050171",  "G",  "A", 0.44000, "synonymous_variant", "LOW",      "EGFR",  "Benign", "NEGATIVE"),
    ("1",  97450065, "rs1801159",  "T",  "C", 0.19000, "missense_variant",   "MODERATE", "DPYD",  "Benign", "NEGATIVE"),
    ("19", 44908684, "rs429358",   "T",  "C", 0.15000, "missense_variant",   "MODERATE", "APOE",  "Benign", "NEGATIVE"),
    ("13", 32332592, "rs144848",   "A",  "C", 0.28000, "missense_variant",   "MODERATE", "BRCA2", "Benign", "NEGATIVE"),
    ("3",  37012077, "rs1799977",  "A",  "G", 0.31000, "missense_variant",   "MODERATE", "MLH1",  "Benign", "NEGATIVE"),
    ("12", 25227343, "rs1137282",  "T",  "C", 0.22000, "synonymous_variant", "LOW",      "KRAS",  "Benign", "NEGATIVE"),
    ("5",  112840254,"rs41115",    "G",  "A", 0.39000, "synonymous_variant", "LOW",      "APC",   "Benign", "NEGATIVE"),
    ("10", 87957915, "rs701848",   "T",  "C", 0.46000, "3_prime_UTR_variant","MODIFIER", "PTEN",  "Benign", "NEGATIVE"),
]


def build_vcf_bytes(include_clnsig: bool) -> bytes:
    lines = [
        "##fileformat=VCFv4.2",
        "##reference=GRCh38",
        '##INFO=<ID=AF,Number=A,Type=Float,Description="Allele Frequency">',
        '##INFO=<ID=CLNSIG,Number=.,Type=String,Description="ClinVar Clinical Significance">',
        '##INFO=<ID=ANN,Number=.,Type=String,Description="Functional annotations">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tBENCHMARK_SAMPLE",
    ]
    for chrom, pos, rsid, ref, alt, af, eff, imp, gene, clnsig, _ in TRUTH_VARIANTS:
        info_parts = [f"AF={af}", f"ANN={alt}|{eff}|{imp}|{gene}|ENSG000000"]
        if include_clnsig:
            info_parts.append(f"CLNSIG={clnsig}")
        lines.append(f"{chrom}\t{pos}\t{rsid}\t{ref}\t{alt}\t99\tPASS\t{';'.join(info_parts)}\tGT\t0/1")
    # Edge-case row: multiallelic site with missing genotype (./.) to verify parser stability
    lines.append("20\t1110696\trs6040355\tA\tG,T\t67\tPASS\tAF=0.33,0.45\tGT\t./.")
    return ("\n".join(lines) + "\n").encode("utf-8")


def extract_variant_predictions(clinical_payload: dict) -> dict[tuple[str, int], str]:
    preds = {}
    for val in clinical_payload.values():
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and ("chrom" in item or "chromosome" in item) and "pos" in item:
                    c = str(item.get("chrom") or item.get("chromosome"))
                    p = int(item["pos"])
                    tier = str(item.get("acmg_tier") or item.get("tier") or item.get("classification") or "VUS")
                    preds[(c, p)] = tier
    return preds


def evaluate_pass(include_clnsig: bool) -> dict:
    raw = build_vcf_bytes(include_clnsig=include_clnsig)
    qc = vcf_service.analyze_vcf_stream(io.BytesIO(raw), is_gz=False, preview_limit=50)
    clinical = clinical_genomics_service.run_clinical_genomics_pipeline(io.BytesIO(raw), is_gz=False)
    pred_map = extract_variant_predictions(clinical)

    tp = fp = tn = fn = 0
    details = []
    for chrom, pos, rsid, ref, alt, af, eff, imp, gene, clnsig, expected in TRUTH_VARIANTS:
        tier = pred_map.get((chrom, pos), "Uncertain Significance (VUS)")
        predicted_pos = tier in {"Pathogenic", "Likely Pathogenic"}
        if expected == "POSITIVE" and predicted_pos:
            tp += 1
            outcome = "TP"
        elif expected == "POSITIVE" and not predicted_pos:
            fn += 1
            outcome = "FN"
        elif expected == "NEGATIVE" and predicted_pos:
            fp += 1
            outcome = "FP"
        else:
            tn += 1
            outcome = "TN"
        details.append({
            "locus": f"chr{chrom}:{pos} {ref}>{alt}",
            "rsid": rsid,
            "gene": gene,
            "af": af,
            "truth": clnsig,
            "predicted_tier": tier,
            "outcome": outcome,
        })

    sensitivity = round(tp / max(tp + fn, 1), 4)
    specificity = round(tn / max(tn + fp, 1), 4)
    precision = round(tp / max(tp + fp, 1), 4)
    accuracy = round((tp + tn) / len(TRUTH_VARIANTS), 4)
    f1 = round(2 * precision * sensitivity / max(precision + sensitivity, 1e-9), 4)

    return {
        "mode": "ClinVar-Annotated Concordance" if include_clnsig else "Blinded De-Novo ACMG Inference (CLNSIG Stripped)",
        "total_benchmark_variants": len(TRUTH_VARIANTS),
        "edge_case_total_sites_parsed": qc["summary"]["total_variant_sites"],
        "ti_tv_ratio": qc["summary"]["ti_tv_ratio"],
        "confusion_matrix": {"TP": tp, "FP": fp, "TN": tn, "FN": fn},
        "metrics": {
            "sensitivity_recall": sensitivity,
            "specificity": specificity,
            "precision_ppv": precision,
            "f1_score": f1,
            "accuracy": accuracy,
        },
        "variant_breakdown": details,
    }


if __name__ == "__main__":
    blinded = evaluate_pass(include_clnsig=False)
    annotated = evaluate_pass(include_clnsig=True)

    dossier = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipeline": "VariantScope Clinical Genomics & VCF Engine",
        "blinded_benchmark": blinded,
        "annotated_concordance": annotated,
    }

    with open("validation_dossier.json", "w", encoding="utf-8") as jf:
        json.dump(dossier, jf, indent=2)

    lines = [
        "====================================================================",
        "VARIANTSCOPE ANALYTICAL VALIDATION & CONCORDANCE DOSSIER",
        f"Generated (UTC): {dossier['generated_at_utc']}",
        "====================================================================",
    ]
    for block in (blinded, annotated):
        cm = block["confusion_matrix"]
        m = block["metrics"]
        lines.extend([
            f"\n[{block['mode']}]",
            f"  Benchmark Variants : {block['total_benchmark_variants']} (+ multiallelic/missing-GT edge case -> {block['edge_case_total_sites_parsed']} total sites parsed)",
            f"  Confusion Matrix   : TP={cm['TP']} | FP={cm['FP']} | TN={cm['TN']} | FN={cm['FN']}",
            f"  Sensitivity/Recall : {m['sensitivity_recall']*100:.2f}%",
            f"  Specificity        : {m['specificity']*100:.2f}%",
            f"  Precision (PPV)    : {m['precision_ppv']*100:.2f}%",
            f"  F1-Score           : {m['f1_score']*100:.2f}%",
            f"  Overall Accuracy   : {m['accuracy']*100:.2f}%",
        ])

    lines.append("\n[Blinded Per-Variant Audit]")
    for row in blinded["variant_breakdown"]:
        lines.append(
            f"  {row['outcome']} | {row['gene']:<6} | {row['locus']:<22} | AF={row['af']:<7} | Truth={row['truth']:<10} -> Predicted={row['predicted_tier']}"
        )

    report_text = "\n".join(lines) + "\n"
    with open("validation_dossier.txt", "w", encoding="utf-8") as tf:
        tf.write(report_text)

    print(report_text)
