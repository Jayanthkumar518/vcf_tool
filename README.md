# VariantScope — Genomic VCF Analysis & Clinical Decision-Support Workbench

VariantScope is a full-stack bioinformatics web application for streaming Variant Call Format (`.vcf` / `.vcf.gz`) files, evaluating variant pathogenicity under ACMG/AMP 2015 rules, enriching cancer genes through the CIViC GraphQL API, and running dual supervised/unsupervised machine learning models.

> **Research Use Only (RUO):** VariantScope is built for academic research, bioinformatics benchmarking, and educational exploration. Outputs are not clinically certified and should not be used for primary medical diagnosis or treatment decisions.

---

## Project Background

This project began during a five-day Student Development Programme (SDP) on *"Applied Bioinformatics: Database Development, Web Applications, and Machine Learning Integration"* conducted by **Mediomix Diagnosis & Bioresearch Pvt. Ltd.** in association with the **Department of Biotechnology, School of Applied Sciences, REVA University** (November 2026).

Following the programme, the initial prototype was re-architected from the ground up into a modular, containerized platform with asynchronous background processing, relational provenance tracking, rule-based clinical genomics, and automated analytical validation.

---

## Core Capabilities

### 1. Streaming VCF Ingestion & Quality Control
* **Memory-Safe Streaming:** Parses plain-text `.vcf` and GZIP-compressed `.vcf.gz` files up to **5 GB** line-by-line in $O(1)$ memory without loading entire variant matrices into RAM.
* **Format & Integrity Validation:** Enforces VCFv4.x header structure (`##fileformat=VCF`, `#CHROM`), verifies GZIP magic bytes, and computes **SHA-256** file checksums for reproducible provenance.
* **Sequence & Functional Classification:** Categorizes SNPs, insertions, deletions, MNPs, complex indels, and symbolic structural variants (`<DEL>`, `<DUP>`, `<INV>`, `<CNV>`, `<BND>`), alongside functional consequences parsed from SnpEff `ANN`, Ensembl VEP `CSQ`, and ClinVar `MC` tags.
* **Cohort & QC Metrics:** Computes Transition/Transversion (**Ti/Tv**) ratios, per-chromosome distributions, top mutated genes, and sample genotype summaries.

### 2. Clinical Genomics & CIViC Enrichment
* **Automated ACMG/AMP 2015 Tiering:** Evaluates population allele frequencies (`BA1`, `BS1`, `PM2`), loss-of-function/null alleles (`PVS1`), in-frame protein-length changes (`PM4`), computational pathogenicity scores (`PP3`), hotspot domains (`PM1`), and ClinVar assertions (`PS1`/`PP5`, `BP6`, `BP7`) to classify variants across Tiers I–V.
* **Live CIViC GraphQL v2 Integration:** Queries the Clinical Interpretation of Variants in Cancer ([CIViC](https://civicdb.org/)) API asynchronously for affected genes to surface curated variants, evidence levels, associated diseases, and targeted therapies.
* **Extended Oncology & PGx Modules:** Includes GA4GH VRS digest generation, Tumor-Normal somatic subtraction (TMB/MSI estimation), COSMIC 6-channel mutational signature profiling, CPIC pharmacogenomics (PGx) screening, and a curated locus/rsID hotspot fallback index for unannotated VCFs.

### 3. Dual Machine Learning & Analytical Validation
* **Supervised + Unsupervised Pipeline:** Combines a supervised classifier with label-free K-Means clustering (`scikit-learn`) to benchmark variant prioritization and inspect model concordance.
* **Blinded Truth-Set Benchmark (`validate_accuracy.py`):** Includes a reproducible validation script that strips `CLNSIG` labels from known pathogenic and benign variants to audit sensitivity, specificity, precision, and F1-score.

### 4. Full-Stack Architecture & Reporting
* **Backend (`FastAPI` + `Python 3.13`):** Layered into `database`, `repository`, `service`, and `handler` packages with JWT + Bcrypt authentication, revocable session tracking, and relational persistence (`users`, `sessions`, `uploads`, `analysis_jobs`, `variant_loci`, `variant_calls`, `reports`).
* **Async Processing (`Celery` + `Redis`):** Offloads large multi-gigabyte VCF jobs to background workers without blocking the API.
* **Frontend (`React` + `TypeScript` + `Vite` + `Tailwind CSS`):** Interactive dashboard with Recharts visualizations, filterable variant explorer, color-coded ACMG rule badges, and CIViC gene lookup.
* **Exportable Reports:** Generates structured clinical-style PDF reports (`ReportLab`), plain-text summaries (`.txt`), and filtered JSON exports.

---

## Architecture Overview

```text
vcf_tool/
├── backend.py                  # FastAPI application entrypoint
├── validate_accuracy.py        # Blinded ClinVar & negative-control benchmark
├── docker-compose.yml          # Multi-container stack (API, Worker, DB, Redis, UI)
├── app/
│   ├── database/               # Schema definitions, migrations & connection pooling
│   ├── repository/             # Data access layer for users, uploads & variant calls
│   ├── service/                # VCF streaming, ACMG rules, CIViC GraphQL, ML & PDF engine
│   ├── handler/                # REST endpoints & JWT auth dependencies
│   └── worker/                 # Celery asynchronous task definitions
└── frontend/
    └── src/
        ├── types/              # Strict TypeScript interfaces for API payloads
        ├── services/           # Typed API client & client-side VCF validation
        └── App.tsx             # Interactive genomics dashboard & variant explorer
