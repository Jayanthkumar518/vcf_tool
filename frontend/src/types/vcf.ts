export interface AuthUser {
  user_id?: number | string;
  id?: number;
  full_name?: string;
  username?: string;
  email: string;
  role?: string;
  is_active?: boolean;
  created_at?: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export interface VcfMetadata {
  fileformat?: string;
  fileDate?: string;
  source?: string;
  reference?: string;
}

export interface VcfSummary {
  total_variant_sites: number;
  sample_count: number;
  samples: string[];
  transitions_ti: number;
  transversions_tv: number;
  ti_tv_ratio: number | null;
  unique_genes_affected: number;
  unannotated_sites: number;
}

export interface VcfDistributions {
  by_variant_type: Record<string, number>;
  by_functional_consequence: Record<string, number>;
  by_chromosome: Record<string, number>;
  by_gene: Record<string, number>;
}

export interface VariantPreviewRecord {
  chrom: string;
  pos: number;
  id: string;
  ref: string;
  alt: string[];
  variant_type: string;
  functional_effect: string;
  genes: string[];
  filter: string;
}

export interface AcmgClassifiedVariant {
  chrom: string;
  pos: number;
  rs_id: string;
  ref: string;
  alt: string;
  genes: string[];
  effect: string;
  impact: string;
  filter: string;
  acmg_tier: 'Pathogenic' | 'Likely Pathogenic' | 'VUS' | 'Likely Benign' | 'Benign' | string;
  acmg_rules: string[];
  gnomad_af: number | null;
  clinvar_significance: string | null;
  cadd_phred: number | null;
  ga4gh_vrs_id: string;
}

export interface SomaticVariantRecord {
  chrom: string;
  pos: number;
  ref: string;
  alt: string;
  genes: string[];
  effect: string;
  acmg_tier: string;
  tumor_gt: string;
  normal_gt: string;
  classification: string;
}

export interface TrioVariantRecord {
  chrom: string;
  pos: number;
  ref: string;
  alt: string;
  genes: string[];
  effect: string;
  acmg_tier: string;
  inheritance_mode: string;
  proband_gt: string;
  mother_gt: string;
  father_gt: string;
}

export interface PgxAlertItem {
  gene: string;
  drug_class: string;
  guideline: string;
  risk: string;
  recommendation: string;
  detected_variants: string[];
}

export interface ClinicalGenomicsPayload {
  ga4gh_compliant: boolean;
  acmg_summary: {
    by_tier: Record<string, number>;
    actionable_pathogenic_count: number;
    vus_count: number;
  };
  acmg_variants: AcmgClassifiedVariant[];
  cohort_analysis: {
    sample_count: number;
    samples: string[];
    mode: string;
    tumor_normal: {
      enabled: boolean;
      tumor_sample: string | null;
      normal_sample: string | null;
      somatic_total: number;
      somatic_snvs: number;
      somatic_indels: number;
      germline_shared: number;
      loh_events: number;
      tmb_mut_per_mb: number | null;
      tmb_status: string | null;
      msi_status: string | null;
      somatic_variants: SomaticVariantRecord[];
    };
    trio: {
      enabled: boolean;
      proband_sample: string | null;
      mother_sample: string | null;
      father_sample: string | null;
      de_novo_count: number;
      recessive_hom_count: number;
      inherited_het_count: number;
      findings: TrioVariantRecord[];
    };
  };
  mutational_signatures: {
    total_snvs_profiled: number;
    channel_counts: Record<string, number>;
    channel_percentages: Record<string, number>;
    dominant_channel: string;
    inferred_etiology: string;
  };
  pharmacogenomics: {
    pgx_alert_count: number;
    alerts: PgxAlertItem[];
    polygenic_risk: {
      loci_scored: number;
      z_score: number;
      percentile: number;
      risk_category: string;
    };
  };
}

export interface CivicEvidenceItem {
  evidence_id: string;
  type: string;
  level: string;
  significance: string;
  disease: string;
  therapies: string[];
}

export interface CivicCuratedVariant {
  variant_id: string;
  name: string;
  types: string[];
  evidence: CivicEvidenceItem[];
}

export interface CivicGeneInterpretation {
  civic_gene_id: string;
  symbol: string;
  entrez_id: number | null;
  description: string;
  total_civic_variants: number;
  civic_url: string;
  top_curated_variants: CivicCuratedVariant[];
}

export interface ModelEvaluationMetrics {
  precision: number;
  recall: number;
  accuracy: number;
}

export interface MlPredictionsPayload {
  status: string;
  detail?: string;
  schema_alignment?: {
    exact_match: boolean;
    column_count: number;
    columns: string[];
  };
  engineered_features?: Record<string, number>;
  model_agreement_rate?: number;
  supervised?: {
    model_name: string;
    predicted_class_counts: Record<string, number>;
    dominant_prediction: string;
    metrics: ModelEvaluationMetrics;
  };
  unsupervised_kmeans?: {
    model_name: string;
    predicted_class_counts: Record<string, number>;
    dominant_cluster_label: string;
    silhouette_score: number | null;
    metrics: ModelEvaluationMetrics;
  };
}

export interface VcfAnalysisResponse {
  filename: string;
  size_bytes: number;
  status: string;
  analyzed_by?: string;
  provenance?: {
    upload_id?: string;
    job_id?: string;
    sha256?: string;
    storage_uri?: string;
  };
  metadata: VcfMetadata;
  summary: VcfSummary;
  distributions: VcfDistributions;
  variant_preview: VariantPreviewRecord[];
  clinical_genomics?: ClinicalGenomicsPayload;
  ml_predictions?: MlPredictionsPayload;
  civic_interpretations: CivicGeneInterpretation[];
  civic_errors?: string[];
}

export interface AuditLogItem {
  audit_id: number;
  user_id: number;
  action: string;
  resource_type: string;
  resource_id: string;
  details: Record<string, unknown>;
  created_at: string;
}
