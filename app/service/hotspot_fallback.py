# Curated clinical hotspot & pharmacogenomic fallback index (GRCh38 / GRCh37 common coordinates & rsIDs)
# Used ONLY when a VCF record lacks ANN/CSQ/GENE/AF/CLNSIG annotations so bare-bones VCFs remain useful.

HOTSPOT_BY_RSID: dict[str, dict] = {
    "rs113488022": {
        "gene": "BRAF",
        "effect": "Missense (V600E)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.00001,
        "clnsig": "Pathogenic",
    },
    "rs28934576": {
        "gene": "TP53",
        "effect": "Missense (R175H)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.00001,
        "clnsig": "Pathogenic",
    },
    "rs121913529": {
        "gene": "KRAS",
        "effect": "Missense (G12D)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.00002,
        "clnsig": "Pathogenic",
    },
    "rs80357914": {
        "gene": "BRCA1",
        "effect": "Frameshift (185delAG)",
        "so_term": "frameshift_variant",
        "impact": "HIGH",
        "af": 0.00001,
        "clnsig": "Pathogenic",
    },
    "rs80359550": {
        "gene": "BRCA2",
        "effect": "Frameshift (6174delT)",
        "so_term": "frameshift_variant",
        "impact": "HIGH",
        "af": 0.00001,
        "clnsig": "Pathogenic",
    },
    "rs113993960": {
        "gene": "CFTR",
        "effect": "Inframe Deletion (F508del)",
        "so_term": "inframe_deletion",
        "impact": "MODERATE",
        "af": 0.0004,
        "clnsig": "Pathogenic",
    },
    "rs121434568": {
        "gene": "EGFR",
        "effect": "Missense (L858R)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.00001,
        "clnsig": "Pathogenic",
    },
    "rs121913279": {
        "gene": "PIK3CA",
        "effect": "Missense (H1047R)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.00002,
        "clnsig": "Pathogenic",
    },
    "rs3918290": {
        "gene": "DPYD",
        "effect": "Splice-Site (*2A)",
        "so_term": "splice_donor_variant",
        "impact": "HIGH",
        "af": 0.005,
        "clnsig": "Pathogenic",
    },
    "rs4244285": {
        "gene": "CYP2C19",
        "effect": "Splice-Region (*2)",
        "so_term": "splice_region_variant",
        "impact": "LOW",
        "af": 0.15,
        "clnsig": "Drug-Response",
    },
    "rs1042522": {
        "gene": "TP53",
        "effect": "Missense (P72R)",
        "so_term": "missense_variant",
        "impact": "MODERATE",
        "af": 0.41,
        "clnsig": "Benign",
    },
}

HOTSPOT_BY_LOCUS: dict[tuple[str, int, str], dict] = {
    ("7", 140753336, "A"): HOTSPOT_BY_RSID["rs113488022"],
    ("17", 7675088, "C"): HOTSPOT_BY_RSID["rs28934576"],
    ("12", 25245350, "C"): HOTSPOT_BY_RSID["rs121913529"],
    ("17", 43124027, "AG"): HOTSPOT_BY_RSID["rs80357914"],
    ("13", 32339652, "GT"): HOTSPOT_BY_RSID["rs80359550"],
    ("7", 117559590, "ATCT"): HOTSPOT_BY_RSID["rs113993960"],
    ("17", 7676154, "G"): HOTSPOT_BY_RSID["rs1042522"],
}


def lookup_hotspot_fallback(chrom: str, pos: int, ref: str, var_id: str | None) -> dict | None:
    if var_id:
        for token in str(var_id).replace(";", ",").split(","):
            rs = token.strip().lower()
            if rs in HOTSPOT_BY_RSID:
                return HOTSPOT_BY_RSID[rs]
    norm_chrom = str(chrom).replace("chr", "").replace("CHR", "").upper()
    return HOTSPOT_BY_LOCUS.get((norm_chrom, int(pos), str(ref).upper()))
