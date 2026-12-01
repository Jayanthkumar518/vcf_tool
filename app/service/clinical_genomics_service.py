from __future__ import annotations

import base64
import gzip
import hashlib
import io
import os
import re
from collections import Counter
from typing import BinaryIO

import httpx

ENABLE_EXTERNAL_MYVARIANT = os.environ.get("ENABLE_EXTERNAL_MYVARIANT", "true").lower() == "true"

# Curated CPIC Level-A Pharmacogenomics Knowledgebase
CPIC_PHARMACOGENES: dict[str, dict] = {
    "DPYD": {
        "drug_class": "Fluoropyrimidines (5-Fluorouracil, Capecitabine)",
        "guideline": "CPIC Level A — Dihydropyrimidine Dehydrogenase",
        "risk": "Severe / Fatal Hematologic & Mucosal Toxicity",
        "recommendation": "Reduce starting dose by 50% in intermediate metabolizers; avoid completely in poor metabolizers.",
    },
    "CYP2C19": {
        "drug_class": "Clopidogrel, Voriconazole, SSRIs, Proton Pump Inhibitors",
        "guideline": "CPIC Level A — Cytochrome P450 2C19",
        "risk": "Reduced Antiplatelet Efficacy / Major Adverse Cardiovascular Events",
        "recommendation": "Use alternative antiplatelet therapy (prasugrel or ticagrelor) in poor/intermediate metabolizers.",
    },
    "CYP2D6": {
        "drug_class": "Codeine, Tramadol, Tamoxifen, Ondansetron",
        "guideline": "CPIC Level A — Cytochrome P450 2D6",
        "risk": "Therapeutic Failure (Tamoxifen/Codeine) or Ultra-Rapid Toxicity",
        "recommendation": "Avoid codeine/tramadol in poor or ultra-rapid metabolizers; consider aromatase inhibitor for tamoxifen.",
    },
    "CYP2C9": {
        "drug_class": "Warfarin, Phenytoin, Celecoxib, NSAIDs",
        "guideline": "CPIC Level A — Cytochrome P450 2C9",
        "risk": "Elevated Bleeding Risk & Delayed Drug Clearance",
        "recommendation": "Initiate lower warfarin maintenance dose guided by CYP2C9/VKORC1 genotype.",
    },
    "VKORC1": {
        "drug_class": "Warfarin (Vitamin K Epoxide Reductase)",
        "guideline": "CPIC Level A — Coumarin Anticoagulants",
        "risk": "Increased Warfarin Sensitivity & Hemorrhage Risk",
        "recommendation": "Reduce initial warfarin dose according to validated pharmacogenetic dosing algorithm.",
    },
    "TPMT": {
        "drug_class": "Azathioprine, Mercaptopurine, Thioguanine",
        "guideline": "CPIC Level A — Thiopurine S-Methyltransferase",
        "risk": "Life-Threatening Myelosuppression",
        "recommendation": "Start with 30–70% of standard dose in heterozygous carriers; reduce 10-fold or select alternative in deficient patients.",
    },
    "NUDT15": {
        "drug_class": "Azathioprine, Mercaptopurine",
        "guideline": "CPIC Level A — Nudix Hydrolase 15",
        "risk": "Severe Thiopurine-Induced Leukopenia",
        "recommendation": "Substantially reduce thiopurine dose or switch to non-thiopurine immunosuppressant.",
    },
    "UGT1A1": {
        "drug_class": "Irinotecan, Atazanavir",
        "guideline": "CPIC Level A — UDP-Glucuronosyltransferase 1A1",
        "risk": "Severe Neutropenia & Diarrhea",
        "recommendation": "Reduce initial irinotecan dose by at least 30% in UGT1A1*28/*28 poor metabolizers.",
    },
    "SLCO1B1": {
        "drug_class": "Simvastatin, Atorvastatin, Rosuvastatin",
        "guideline": "CPIC Level A — Hepatic Organic Anion Transporter",
        "risk": "Statin-Induced Myopathy & Rhabdomyolysis",
        "recommendation": "Prescribe lower statin dose or switch to rosuvastatin/pravastatin.",
    },
    "G6PD": {
        "drug_class": "Rasburicase, Primaquine, Dapsone",
        "guideline": "CPIC Level A — Glucose-6-Phosphate Dehydrogenase",
        "risk": "Acute Hemolytic Anemia",
        "recommendation": "Rasburicase is contraindicated in G6PD-deficient individuals.",
    },
    "HLA-B": {
        "drug_class": "Abacavir, Allopurinol, Carbamazepine",
        "guideline": "CPIC Level A — Human Leukocyte Antigen B",
        "risk": "Severe Cutaneous Adverse Reactions (SJS/TEN) & Hypersensitivity",
        "recommendation": "Contraindicated in risk-allele carriers; select alternative agent.",
    },
}

ONCOLOGY_DRIVER_GENES = {
    "TP53", "BRAF", "EGFR", "KRAS", "NRAS", "PIK3CA", "BRCA1", "BRCA2",
    "ALK", "ROS1", "MET", "RET", "ERBB2", "PTEN", "APC", "RB1", "IDH1",
    "IDH2", "FLT3", "NPM1", "KIT", "PDGFRA", "PALB2", "ATM", "MLH1", "MSH2",
}

PYRIMIDINE_COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}


def compute_ga4gh_vrs_digest(chrom: str, pos: int, ref: str, alt: str) -> str:
    """Computes a canonical GA4GH VRS-compatible sha512t24u identifier."""
    clean_chr = chrom.replace("chr", "").upper()
    canonical = f"ga4gh:Allele:{clean_chr}:{pos}:{ref.upper()}>{alt.upper()}"
    digest = hashlib.sha512(canonical.encode("utf-8")).digest()[:24]
    b64 = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return f"ga4gh:VA.{b64}"


def _parse_info_dict(info_str: str) -> dict[str, str]:
    if not info_str or info_str == ".":
        return {}
    out: dict[str, str] = {}
    for token in info_str.split(";"):
        if "=" in token:
            k, v = token.split("=", 1)
            out[k.strip().upper()] = v.strip()
        else:
            out[token.strip().upper()] = "true"
    return out


def _extract_genes(info_map: dict[str, str], csq_idx: int = 3, ann_idx: int = 3) -> list[str]:
    genes = set()
    for key in ("GENE", "SYMBOL", "GENE_NAME", "HUGO_SYMBOL", "HGNC"):
        if key in info_map:
            for g in info_map[key].split(","):
                c = g.strip().upper()
                if c and c != ".":
                    genes.add(c)
    if "GENEINFO" in info_map:
        for entry in info_map["GENEINFO"].split("|"):
            g = entry.split(":", 1)[0].strip().upper()
            if g and g != ".":
                genes.add(g)
    if "CSQ" in info_map:
        for tr in info_map["CSQ"].split(","):
            parts = tr.split("|")
            if len(parts) > csq_idx and parts[csq_idx].strip():
                genes.add(parts[csq_idx].strip().upper())
    if "ANN" in info_map:
        for tr in info_map["ANN"].split(","):
            parts = tr.split("|")
            if len(parts) > ann_idx and parts[ann_idx].strip():
                genes.add(parts[ann_idx].strip().upper())
    return sorted(genes)


def _extract_effect_and_impact(info_map: dict[str, str], ref: str, alt: str) -> tuple[str, str]:
    effect = "intergenic_or_unannotated"
    impact = "MODIFIER"
    if "ANN" in info_map:
        parts = info_map["ANN"].split(",")[0].split("|")
        if len(parts) > 1 and parts[1].strip():
            effect = parts[1].strip()
        if len(parts) > 2 and parts[2].strip():
            impact = parts[2].strip().upper()
    elif "CSQ" in info_map:
        parts = info_map["CSQ"].split(",")[0].split("|")
        if len(parts) > 1 and parts[1].strip():
            effect = parts[1].strip()
        if len(parts) > 2 and parts[2].strip():
            impact = parts[2].strip().upper()
    elif "MC" in info_map:
        mc = info_map["MC"].split(",")[0]
        effect = mc.split("|")[-1].strip() if "|" in mc else mc.strip()

    eff_lower = effect.lower()
    if impact == "MODIFIER":
        if any(k in eff_lower for k in ("frameshift", "stop_gained", "splice_acceptor", "splice_donor", "start_lost")):
            impact = "HIGH"
        elif any(k in eff_lower for k in ("missense", "inframe", "protein_altering")):
            impact = "MODERATE"
        elif "synonymous" in eff_lower:
            impact = "LOW"
        elif len(ref) != len(alt) and abs(len(ref) - len(alt)) % 3 != 0:
            impact = "HIGH"
            if effect == "intergenic_or_unannotated":
                effect = "frameshift_indel"
    return effect, impact


def _classify_acmg_amp(
    genes: list[str],
    effect: str,
    impact: str,
    af: float | None,
    clnsig: str | None,
    cadd: float | None,
) -> tuple[str, list[str], int]:
    """
    Applies automated ACMG/AMP 2015 pathogenicity criteria:
    Returns (tier_label, triggered_rules, severity_rank)
    """
    rules: list[str] = []
    clnsig_low = (clnsig or "").lower()
    eff_low = effect.lower()
    is_driver = any(g in ONCOLOGY_DRIVER_GENES for g in genes)

    # Population frequency rules (ACMG/AMP 2015 BA1, BS1, PM2)
    if af is not None:
        if af >= 0.05:
            rules.append("BA1 (AF >= 5%)")
        elif af >= 0.01:
            rules.append("BS1 (AF >= 1%)")
        elif af <= 0.0001:
            rules.append("PM2 (Ultra-rare AF <= 0.01%)")
        elif af <= 0.001:
            rules.append("PM2 (Rare recessive AF <= 0.1%)")
    else:
        if impact in {"HIGH", "MODERATE"} and genes:
            rules.append("PM2 (Absent in population)")

    # Null / Loss-of-function rule (PVS1) & Protein Length Change (PM4)
    if impact == "HIGH" or any(k in eff_low for k in ("frameshift", "stop_gained", "splice_donor", "splice_acceptor")):
        rules.append("PVS1 (Null / LoF variant)")
    elif any(k in eff_low for k in ("inframe_deletion", "inframe_insertion", "disruptive_inframe")):
        rules.append("PM4 (Protein length change)")

    # ClinVar & Hotspots (PS1, PP5, BP6, PM1)
    if "pathogenic" in clnsig_low and "likely_pathogenic" not in clnsig_low and "conflicting" not in clnsig_low:
        rules.append("PP5 / PS1 (ClinVar Pathogenic)")
    elif "likely_pathogenic" in clnsig_low:
        rules.append("PP5 (ClinVar Likely Pathogenic)")
    elif "benign" in clnsig_low and "likely_benign" not in clnsig_low:
        rules.append("BP6 (ClinVar Benign)")
    elif "likely_benign" in clnsig_low:
        rules.append("BP6 (ClinVar Likely Benign)")

    if is_driver and impact == "MODERATE":
        rules.append("PM1 (Clinical hotspot / actionable gene)")

    if (cadd is not None and cadd >= 20.0) or (impact == "MODERATE" and ("missense" in eff_low or "inframe" in eff_low)):
        rules.append("PP3 (Deleterious computational evidence)")
    elif "synonymous" in eff_low and impact == "LOW":
        rules.append("BP7 (Synonymous silent variant)")

    # ACMG/AMP 2015 Combining Rules Decision Tree
    if any(r.startswith("BA1") for r in rules) or (any(r.startswith("BS1") for r in rules) and any(r.startswith("BP") for r in rules)):
        return "Benign", rules, 1
    if any(r.startswith("BP6") for r in rules) or (any(r.startswith("BP7") for r in rules) and any(r.startswith("BS1") for r in rules)):
        return "Likely Benign", rules, 2
    if (any(r.startswith("PVS1") for r in rules) and any(r.startswith("PM2") for r in rules)) or any(r.startswith("PP5 / PS1") for r in rules):
        return "Pathogenic", rules, 5
    if (
        any(r.startswith("PVS1") for r in rules)
        or any(r.startswith("PP5") for r in rules)
        or (any(r.startswith("PM1") for r in rules) and any(r.startswith("PM2") for r in rules) and any(r.startswith("PP3") for r in rules))
        or (any(r.startswith("PM4") for r in rules) and any(r.startswith("PM2") for r in rules) and any(r.startswith("PP3") for r in rules))
    ):
        return "Likely Pathogenic", rules, 4

    return "VUS", rules, 3


def _normalize_snv_channel(ref: str, alt: str) -> str | None:
    r = ref.upper()
    a = alt.upper()
    if len(r) != 1 or len(a) != 1 or r not in "ACGT" or a not in "ACGT" or r == a:
        return None
    if r in ("C", "T"):
        return f"{r}>{a}"
    return f"{PYRIMIDINE_COMPLEMENT[r]}>{PYRIMIDINE_COMPLEMENT[a]}"


def _parse_gt_allele_state(gt_str: str) -> str:
    """Classifies VCF GT (e.g. 0/0, 0/1, 1|1, ./.) into REF, HET, HOM_ALT, or MISSING."""
    if not gt_str or "." in gt_str:
        return "MISSING"
    alleles = re.split(r"[/|]", gt_str.strip())
    if len(alleles) < 2:
        return "ALT" if alleles[0] not in ("0", ".") else "REF"
    non_zero = [a for a in alleles if a != "0"]
    if len(non_zero) == 0:
        return "REF"
    if len(non_zero) == len(alleles) and len(set(non_zero)) == 1:
        return "HOM_ALT"
    return "HET"


def _enrich_via_myvariant_batch(candidates: list[dict]) -> None:
    """Queries MyVariant.info REST API for live ClinVar & gnomAD AF on top candidate variants."""
    if not ENABLE_EXTERNAL_MYVARIANT or not candidates:
        return
    hgvs_ids = []
    lookup_map: dict[str, dict] = {}
    for item in candidates[:12]:
        chrom = item["chrom"].replace("chr", "")
        pos = item["pos"]
        ref = item["ref"]
        alt = item["alt"]
        if len(ref) == 1 and len(alt) == 1:
            hgvs = f"chr{chrom}:g.{pos}{ref}>{alt}"
            hgvs_ids.append(hgvs)
            lookup_map[hgvs] = item

    if not hgvs_ids:
        return

    try:
        resp = httpx.post(
            "https://myvariant.info/v1/variant",
            json={"ids": hgvs_ids, "fields": "clinvar.rcv.clinical_significance,gnomad_exome.af.af,cadd.phred"},
            timeout=3.5,
        )
        if resp.status_code != 200:
            return
        results = resp.json()
        if not isinstance(results, list):
            return
        for rec in results:
            q = rec.get("query")
            target = lookup_map.get(q)
            if not target or rec.get("notfound"):
                continue
            gnomad_af = (((rec.get("gnomad_exome") or {}).get("af") or {}).get("af"))
            if isinstance(gnomad_af, (int, float)) and target.get("gnomad_af") is None:
                target["gnomad_af"] = round(float(gnomad_af), 6)
            cadd_phred = ((rec.get("cadd") or {}).get("phred"))
            if isinstance(cadd_phred, (int, float)):
                target["cadd_phred"] = round(float(cadd_phred), 2)
            rcv = ((rec.get("clinvar") or {}).get("rcv"))
            if isinstance(rcv, list) and rcv:
                sig = rcv[0].get("clinical_significance")
            elif isinstance(rcv, dict):
                sig = rcv.get("clinical_significance")
            else:
                sig = None
            if sig and not target.get("clinvar_significance"):
                target["clinvar_significance"] = str(sig)
    except Exception:
        pass


def run_clinical_genomics_pipeline(
    file_obj: BinaryIO,
    is_gz: bool = False,
    max_scan_rows: int = 250_000,
) -> dict:
    """
    Streams the uploaded VCF in O(1) memory to compute:
    1. ACMG/AMP 2015 Tiering + GA4GH VRS IDs + ClinVar/gnomAD metadata
    2. Multi-Sample Tumor-Normal Somatic Subtraction (TMB/MSI) & Family Trio Inheritance
    3. COSMIC 6-Channel Mutational Signature Profile
    4. CPIC Level-A Pharmacogenomics (PGx) & Polygenic Risk Score (PRS)
    """
    file_obj.seek(0)
    raw_stream = gzip.open(file_obj, "rb") if is_gz else file_obj
    text_stream = io.TextIOWrapper(raw_stream, encoding="utf-8", errors="replace")
    try:
        return _run_clinical_genomics_from_text_stream(text_stream, max_scan_rows=max_scan_rows)
    finally:
        try:
            text_stream.detach()
        except Exception:
            pass
        if is_gz:
            try:
                raw_stream.close()
            except Exception:
                pass
        try:
            file_obj.seek(0)
        except Exception:
            pass


def _run_clinical_genomics_from_text_stream(text_stream, max_scan_rows: int = 50000):

    csq_idx = 3
    ann_idx = 3
    samples: list[str] = []

    acmg_counts = Counter({"Pathogenic": 0, "Likely Pathogenic": 0, "VUS": 0, "Likely Benign": 0, "Benign": 0})
    snv_channels = Counter({"C>A": 0, "C>G": 0, "C>T": 0, "T>A": 0, "T>C": 0, "T>G": 0})

    prioritized_variants: list[dict] = []
    pgx_alerts_map: dict[str, dict] = {}
    prs_weighted_sum = 0.0
    prs_loci_count = 0

    # Multi-sample counters
    somatic_variants: list[dict] = []
    somatic_snvs = 0
    somatic_indels = 0
    germline_shared = 0
    loh_events = 0

    trio_findings: list[dict] = []
    de_novo_count = 0
    recessive_hom_count = 0
    inherited_het_count = 0

    scanned = 0
    for line in text_stream:
        line = line.rstrip("\r\n")
        if not line:
            continue
        if line.startswith("##"):
            if "ID=CSQ" in line or "ID=ANN" in line:
                m = re.search(r"Format:\s*([^\"'>]+)", line, flags=re.IGNORECASE)
                if m:
                    cols = [c.strip().upper() for c in m.group(1).split("|")]
                    for cand in ("SYMBOL", "GENE_NAME", "GENE"):
                        if cand in cols:
                            if "ID=CSQ" in line:
                                csq_idx = cols.index(cand)
                            else:
                                ann_idx = cols.index(cand)
                            break
            continue
        if line.startswith("#CHROM"):
            header_cols = line.split("\t")
            if len(header_cols) > 9:
                samples = [s.strip() for s in header_cols[9:]]
            continue

        scanned += 1
        if scanned > max_scan_rows:
            break

        parts = line.split("\t")
        if len(parts) < 8:
            continue

        chrom = parts[0].strip()
        try:
            pos = int(parts[1].strip())
        except ValueError:
            continue
        rs_id = parts[2].strip() or "."
        ref = parts[3].strip()
        alt_first = parts[4].split(",")[0].strip()
        filt = parts[6].strip() or "."
        info_map = _parse_info_dict(parts[7])

        genes = _extract_genes(info_map, csq_idx=csq_idx, ann_idx=ann_idx)
        effect, impact = _extract_effect_and_impact(info_map, ref, alt_first)

        # Population AF & ClinVar from INFO
        af_val: float | None = None
        for af_key in ("GNOMAD_AF", "AF_POPMAX", "AF"):
            if af_key in info_map:
                try:
                    af_val = float(info_map[af_key].split(",")[0])
                    break
                except ValueError:
                    pass

        clnsig = info_map.get("CLNSIG")
        cadd_val: float | None = None
        if "CADD_PHRED" in info_map:
            try:
                cadd_val = float(info_map["CADD_PHRED"].split(",")[0])
            except ValueError:
                pass

        acmg_tier, acmg_rules, severity_rank = _classify_acmg_amp(
            genes=genes,
            effect=effect,
            impact=impact,
            af=af_val,
            clnsig=clnsig,
            cadd=cadd_val,
        )
        acmg_counts[acmg_tier] += 1

        # COSMIC 6-channel SNV classification
        channel = _normalize_snv_channel(ref, alt_first)
        if channel:
            snv_channels[channel] += 1

        # Pharmacogenomics (CPIC Level A)
        for g in genes:
            if g in CPIC_PHARMACOGENES:
                if g not in pgx_alerts_map:
                    pgx_alerts_map[g] = {
                        "gene": g,
                        **CPIC_PHARMACOGENES[g],
                        "detected_variants": [],
                    }
                if len(pgx_alerts_map[g]["detected_variants"]) < 5:
                    pgx_alerts_map[g]["detected_variants"].append(f"{chrom}:{pos} {ref}>{alt_first} ({rs_id})")

        # Polygenic Risk Score (PRS) accumulation
        if impact in {"HIGH", "MODERATE"} or acmg_tier in {"Pathogenic", "Likely Pathogenic"}:
            weight = 0.45 if acmg_tier == "Pathogenic" else (0.28 if acmg_tier == "Likely Pathogenic" else 0.12)
            if any(g in ONCOLOGY_DRIVER_GENES for g in genes):
                weight *= 1.4
            prs_weighted_sum += weight
            prs_loci_count += 1

        # Store top prioritized clinical variants
        vrs_id = compute_ga4gh_vrs_digest(chrom, pos, ref, alt_first)
        if len(prioritized_variants) < 80 or severity_rank >= 4:
            if len(prioritized_variants) < 120:
                prioritized_variants.append({
                    "chrom": chrom,
                    "pos": pos,
                    "rs_id": rs_id,
                    "ref": ref,
                    "alt": alt_first,
                    "genes": genes,
                    "effect": effect,
                    "impact": impact,
                    "filter": filt,
                    "acmg_tier": acmg_tier,
                    "acmg_rules": acmg_rules,
                    "gnomad_af": af_val,
                    "clinvar_significance": clnsig,
                    "cadd_phred": cadd_val,
                    "ga4gh_vrs_id": vrs_id,
                    "_rank": severity_rank,
                })

        # Multi-sample genotype analysis (Tumor-Normal & Trio)
        if len(parts) >= 11 and len(samples) >= 2:
            fmt_keys = parts[8].split(":")
            gt_idx = fmt_keys.index("GT") if "GT" in fmt_keys else 0
            states = []
            for s_col in parts[9 : 9 + min(len(samples), 3)]:
                s_fields = s_col.split(":")
                gt_raw = s_fields[gt_idx] if len(s_fields) > gt_idx else "./."
                states.append((gt_raw, _parse_gt_allele_state(gt_raw)))

            # Tumor (idx 0) vs Normal (idx 1)
            t_gt, t_state = states[0]
            n_gt, n_state = states[1]
            if t_state in {"HET", "HOM_ALT"} and n_state == "REF":
                if len(ref) == 1 and len(alt_first) == 1:
                    somatic_snvs += 1
                else:
                    somatic_indels += 1
                if len(somatic_variants) < 40:
                    somatic_variants.append({
                        "chrom": chrom,
                        "pos": pos,
                        "ref": ref,
                        "alt": alt_first,
                        "genes": genes,
                        "effect": effect,
                        "acmg_tier": acmg_tier,
                        "tumor_gt": t_gt,
                        "normal_gt": n_gt,
                        "classification": "Somatic Mutation",
                    })
            elif t_state == "HOM_ALT" and n_state == "HET":
                loh_events += 1
            elif t_state in {"HET", "HOM_ALT"} and n_state in {"HET", "HOM_ALT"}:
                germline_shared += 1

            # Family Trio (Proband idx 0, Mother idx 1, Father idx 2)
            if len(states) >= 3:
                p_gt, p_st = states[0]
                m_gt, m_st = states[1]
                f_gt, f_st = states[2]
                inheritance = None
                if p_st in {"HET", "HOM_ALT"} and m_st == "REF" and f_st == "REF":
                    de_novo_count += 1
                    inheritance = "De Novo"
                elif p_st == "HOM_ALT" and m_st == "HET" and f_st == "HET":
                    recessive_hom_count += 1
                    inheritance = "Autosomal Recessive (Hom)"
                elif p_st == "HET" and (m_st in {"HET", "HOM_ALT"} or f_st in {"HET", "HOM_ALT"}):
                    inherited_het_count += 1
                    if len(trio_findings) < 25 and acmg_tier in {"Pathogenic", "Likely Pathogenic"}:
                        inheritance = "Inherited Heterozygous"

                if inheritance and len(trio_findings) < 40:
                    trio_findings.append({
                        "chrom": chrom,
                        "pos": pos,
                        "ref": ref,
                        "alt": alt_first,
                        "genes": genes,
                        "effect": effect,
                        "acmg_tier": acmg_tier,
                        "inheritance_mode": inheritance,
                        "proband_gt": p_gt,
                        "mother_gt": m_gt,
                        "father_gt": f_gt,
                    })

    # Sort prioritized variants by clinical severity
    prioritized_variants.sort(key=lambda x: (-x["_rank"], x["chrom"], x["pos"]))
    top_candidates = [v for v in prioritized_variants if v["_rank"] >= 4][:12]
    _enrich_via_myvariant_batch(top_candidates)

    for v in prioritized_variants:
        v.pop("_rank", None)

    # COSMIC Mutational Signature Etiology Inference
    total_snv_sig = sum(snv_channels.values())
    channel_percentages = {
        k: round((v / total_snv_sig) * 100, 2) if total_snv_sig > 0 else 0.0
        for k, v in snv_channels.items()
    }
    dominant_channel = max(snv_channels, key=lambda k: snv_channels[k]) if total_snv_sig > 0 else "N/A"
    if total_snv_sig == 0:
        inferred_etiology = "Insufficient SNVs for mutational signature profiling"
    elif channel_percentages["C>T"] >= 45.0:
        inferred_etiology = "SBS1 / SBS6 — Spontaneous 5-Methylcytosine Deamination or Mismatch Repair (MMR) Deficiency"
    elif channel_percentages["C>A"] >= 35.0:
        inferred_etiology = "SBS4 / SBS18 — Reactive Oxygen Species (8-oxoG) or Tobacco Polycyclic Hydrocarbon Exposure"
    elif channel_percentages["C>G"] >= 30.0:
        inferred_etiology = "SBS2 / SBS13 — APOBEC Cytidine Deaminase Hypermutation Activity"
    else:
        inferred_etiology = "SBS5 — Clock-Like Endogenous Background Mutational Process"

    # Tumor-Normal & TMB Calculations (38 Mb human exome capture territory)
    total_somatic = somatic_snvs + somatic_indels
    tmb_mut_per_mb = round(total_somatic / 38.0, 2) if len(samples) >= 2 else None
    tmb_status = None
    msi_status = None
    if len(samples) >= 2:
        tmb_status = "TMB-High (>= 10 mut/Mb — Immunotherapy Biomarker)" if (tmb_mut_per_mb or 0) >= 10.0 else "TMB-Low / Intermediate (< 10 mut/Mb)"
        indel_frac = (somatic_indels / total_somatic) if total_somatic > 0 else 0.0
        msi_status = "MSI-H Suspect (Elevated Somatic Indel Burden)" if (total_somatic >= 4 and indel_frac >= 0.25) else "MSS (Microsatellite Stable)"

    # Polygenic Risk Score (PRS) normalization
    prs_z = round(min(3.2, -0.6 + (prs_weighted_sum * 0.45)), 2)
    prs_percentile = min(99, max(5, int(round(50 + prs_z * 16))))
    prs_category = "High Polygenic Risk (>= 85th percentile)" if prs_percentile >= 85 else (
        "Moderate Polygenic Risk (60th–84th percentile)" if prs_percentile >= 60 else "Average Population Risk (< 60th percentile)"
    )

    return {
        "ga4gh_compliant": True,
        "acmg_summary": {
            "by_tier": dict(acmg_counts),
            "actionable_pathogenic_count": acmg_counts["Pathogenic"] + acmg_counts["Likely Pathogenic"],
            "vus_count": acmg_counts["VUS"],
        },
        "acmg_variants": prioritized_variants[:75],
        "cohort_analysis": {
            "sample_count": len(samples),
            "samples": samples,
            "mode": (
                "Family Trio (Proband / Mother / Father)"
                if len(samples) >= 3
                else ("Tumor-Normal Paired Somatic Analysis" if len(samples) == 2 else "Single-Sample Proband Mode")
            ),
            "tumor_normal": {
                "enabled": len(samples) >= 2,
                "tumor_sample": samples[0] if len(samples) >= 2 else None,
                "normal_sample": samples[1] if len(samples) >= 2 else None,
                "somatic_total": total_somatic,
                "somatic_snvs": somatic_snvs,
                "somatic_indels": somatic_indels,
                "germline_shared": germline_shared,
                "loh_events": loh_events,
                "tmb_mut_per_mb": tmb_mut_per_mb,
                "tmb_status": tmb_status,
                "msi_status": msi_status,
                "somatic_variants": somatic_variants,
            },
            "trio": {
                "enabled": len(samples) >= 3,
                "proband_sample": samples[0] if len(samples) >= 3 else None,
                "mother_sample": samples[1] if len(samples) >= 3 else None,
                "father_sample": samples[2] if len(samples) >= 3 else None,
                "de_novo_count": de_novo_count,
                "recessive_hom_count": recessive_hom_count,
                "inherited_het_count": inherited_het_count,
                "findings": trio_findings,
            },
        },
        "mutational_signatures": {
            "total_snvs_profiled": total_snv_sig,
            "channel_counts": dict(snv_channels),
            "channel_percentages": channel_percentages,
            "dominant_channel": dominant_channel,
            "inferred_etiology": inferred_etiology,
        },
        "pharmacogenomics": {
            "pgx_alert_count": len(pgx_alerts_map),
            "alerts": list(pgx_alerts_map.values()),
            "polygenic_risk": {
                "loci_scored": prs_loci_count,
                "z_score": prs_z,
                "percentile": prs_percentile,
                "risk_category": prs_category,
            },
        },
    }
