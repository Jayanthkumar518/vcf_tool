from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_clinical_pdf_report(analysis_payload: dict) -> bytes:
    """Generates a multi-section hospital-ready Clinical Genomics & Precision Oncology PDF report."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title="VariantScope Clinical Genomics Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BannerTitle",
        parent=styles["Heading1"],
        fontSize=17,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "BannerSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#1e3a8a"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodySmall",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#1e293b"),
    )

    story = []
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    filename = escape(str(analysis_payload.get("filename", "uploaded.vcf")))
    analyst = escape(str(analysis_payload.get("analyzed_by", "Authenticated Analyst")))
    provenance = analysis_payload.get("provenance") or {}
    sha256 = escape(str(provenance.get("sha256", "N/A")))
    summary = analysis_payload.get("summary") or {}
    clinical = analysis_payload.get("clinical_genomics") or {}
    acmg_sum = clinical.get("acmg_summary") or {}
    cohort = clinical.get("cohort_analysis") or {}
    tn = cohort.get("tumor_normal") or {}
    sig = clinical.get("mutational_signatures") or {}
    pgx = clinical.get("pharmacogenomics") or {}
    ml = analysis_payload.get("ml_predictions") or {}

    # Header
    story.append(Paragraph("VARIANTSCOPE CLINICAL GENOMICS &amp; PRECISION ONCOLOGY REPORT", title_style))
    story.append(
        Paragraph(
            f"Generated: {now_str} &bull; Analyst: {analyst} &bull; GA4GH VRS &amp; ACMG/AMP 2015 Standard",
            sub_style,
        )
    )

    # 1. Sample & Chain-of-Custody Metadata
    meta_rows = [
        ["VCF Filename", filename, "Reference Build", escape(str((analysis_payload.get("metadata") or {}).get("reference", "GRCh38 / VCFv4")))],
        ["Total Variant Sites", f"{summary.get('total_variant_sites', 0):,}", "Ti / Tv Ratio", str(summary.get("ti_tv_ratio", "N/A"))],
        ["Cohort Mode", escape(str(cohort.get("mode", "Single Sample"))), "Unique Genes", f"{summary.get('unique_genes_affected', 0):,}"],
        ["SHA-256 Provenance", sha256[:36] + ("..." if len(sha256) > 36 else ""), "ACMG Pathogenic / LP", str(acmg_sum.get("actionable_pathogenic_count", 0))],
    ]
    meta_tbl = Table(meta_rows, colWidths=[1.4 * inch, 2.2 * inch, 1.4 * inch, 2.3 * inch])
    meta_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
            ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("PADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 8))

    # 2. ACMG / AMP Variant Classification Summary
    story.append(Paragraph("1. ACMG / AMP 2015 Variant Pathogenicity &amp; Actionable Findings", h2_style))
    tiers = acmg_sum.get("by_tier") or {}
    tier_tbl = Table(
        [
            ["Pathogenic (Tier I)", "Likely Pathogenic (Tier II)", "VUS (Tier III)", "Likely Benign (Tier IV)", "Benign (Tier V)"],
            [
                str(tiers.get("Pathogenic", 0)),
                str(tiers.get("Likely Pathogenic", 0)),
                str(tiers.get("VUS", 0)),
                str(tiers.get("Likely Benign", 0)),
                str(tiers.get("Benign", 0)),
            ],
        ],
        colWidths=[1.46 * inch] * 5,
    )
    tier_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("PADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(tier_tbl)
    story.append(Spacer(1, 6))

    acmg_vars = clinical.get("acmg_variants") or []
    if acmg_vars:
        var_rows = [["Gene", "Locus (hg)", "Change", "Consequence", "ACMG Tier", "Evidence Rules"]]
        for v in acmg_vars[:15]:
            genes_txt = escape(", ".join(v.get("genes") or []) or "Intergenic")
            locus_txt = escape(f"{v.get('chrom')}:{v.get('pos')}")
            chg_txt = escape(f"{v.get('ref')}>{v.get('alt')}")
            eff_txt = escape(str(v.get("effect", ""))[:26])
            tier_txt = escape(str(v.get("acmg_tier", "")))
            rules_txt = Paragraph(escape(", ".join(v.get("acmg_rules") or []) or "Standard"), ParagraphStyle("RuleCell", fontSize=7, leading=8.5, textColor=colors.HexColor("#1e293b")))
            var_rows.append([genes_txt, locus_txt, chg_txt, eff_txt, tier_txt, rules_txt])

        v_tbl = Table(var_rows, colWidths=[0.85 * inch, 1.1 * inch, 0.75 * inch, 1.45 * inch, 1.15 * inch, 2.0 * inch])
        v_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d4ed8")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("PADDING", (0, 0), (-1, -1), 4),
            ])
        )
        story.append(v_tbl)

    # 3. Biomarkers, Mutational Signatures & ML Stratification
    story.append(Paragraph("2. Precision Oncology Biomarkers, Mutational Signatures &amp; ML Stratification", h2_style))
    sup = ml.get("supervised") or {}
    unsup = ml.get("unsupervised_kmeans") or {}
    bio_lines = [
        f"<b>COSMIC Mutational Signature:</b> Dominant Channel {escape(str(sig.get('dominant_channel', 'N/A')))} &mdash; {escape(str(sig.get('inferred_etiology', 'N/A')))}",
        f"<b>Supervised ML Model ({escape(str(sup.get('model_name', 'N/A')))}):</b> Dominant Prediction = {escape(str(sup.get('dominant_prediction', 'N/A')))} (Accuracy: {round(((sup.get('metrics') or {}).get('accuracy', 0)) * 100, 1)}%)",
        f"<b>Unsupervised K-Means Stratification:</b> Dominant Cluster = {escape(str(unsup.get('dominant_cluster_label', 'N/A')))} (Silhouette: {unsup.get('silhouette_score', 'N/A')})",
    ]
    if tn.get("enabled"):
        bio_lines.insert(
            0,
            f"<b>Tumor-Normal Somatic Subtraction:</b> Somatic Variants = {tn.get('somatic_total', 0)} | TMB = {tn.get('tmb_mut_per_mb', 0)} mut/Mb ({escape(str(tn.get('tmb_status', '')))}) | MSI = {escape(str(tn.get('msi_status', '')))}",
        )
    for line in bio_lines:
        story.append(Paragraph("&bull; " + line, body_style))
        story.append(Spacer(1, 3))

    # 4. CPIC Pharmacogenomics & CIViC Clinical Evidence
    story.append(Paragraph("3. CPIC Pharmacogenomics (PGx) &amp; CIViC Targeted Oncology Evidence", h2_style))
    alerts = pgx.get("alerts") or []
    if alerts:
        for al in alerts[:8]:
            story.append(
                Paragraph(
                    f"&bull; <b>{escape(al['gene'])}</b> ({escape(al['drug_class'])}): {escape(al['risk'])} &mdash; <i>{escape(al['recommendation'])}</i>",
                    body_style,
                )
            )
            story.append(Spacer(1, 3))
    else:
        story.append(Paragraph("&bull; No high-risk CPIC Level-A pharmacogene variants detected in scanned loci.", body_style))

    civic_list = analysis_payload.get("civic_interpretations") or []
    if civic_list:
        story.append(Spacer(1, 4))
        for cg in civic_list[:5]:
            story.append(
                Paragraph(
                    f"&bull; <b>CIViC {escape(cg.get('symbol', ''))}</b> ({cg.get('total_civic_variants', 0)} curated variants): {escape(str(cg.get('description', ''))[:220])}...",
                    body_style,
                )
            )
            story.append(Spacer(1, 3))

    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            "<i>Disclaimer: Generated by VariantScope Clinical Genomics Platform for research and decision-support use. Pathogenic and pharmacogenomic findings should be confirmed via orthogonal clinical testing prior to therapeutic intervention.</i>",
            sub_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
