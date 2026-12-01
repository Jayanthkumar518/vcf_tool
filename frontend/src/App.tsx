import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Dna,
  Download,
  ExternalLink,
  FileText,
  Filter,
  History,
  Layers,
  LogOut,
  Pill,
  Search,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  Users,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  analyzeVcfAsyncWithProgress,
  analyzeVcfFile,
  clearAuthSession,
  downloadFilteredVcf,
  downloadVcfClinicalPdf,
  downloadVcfTextReport,
  fetchAuditLogs,
  fetchCurrentUser,
  getStoredToken,
  loginUser,
  logoutUser,
  lookupCivicGene,
  registerUser,
  validateVcfClientSide,
} from './services/api';
import type {
  AuditLogItem,
  AuthUser,
  CivicGeneInterpretation,
  VcfAnalysisResponse,
} from './types/vcf';

type TabKey =
  | 'overview'
  | 'acmg'
  | 'cohort'
  | 'pgx'
  | 'ml'
  | 'civic'
  | 'explorer'
  | 'audit';

const ACMG_COLORS: Record<string, string> = {
  Pathogenic: 'bg-rose-100 text-rose-800 border-rose-300',
  'Likely Pathogenic': 'bg-amber-100 text-amber-800 border-amber-300',
  VUS: 'bg-slate-100 text-slate-700 border-slate-300',
  'Likely Benign': 'bg-sky-100 text-sky-800 border-sky-300',
  Benign: 'bg-emerald-100 text-emerald-800 border-emerald-300',
};

const SIG_COLORS = ['#0284c7', '#0f172a', '#e11d48', '#d97706', '#059669', '#7c3aed'];

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authLoading, setAuthLoading] = useState<boolean>(true);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [authError, setAuthError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewLimit, setPreviewLimit] = useState<number>(50);
  const [useAsyncWorker, setUseAsyncWorker] = useState<boolean>(false);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [progressPct, setProgressPct] = useState<number>(0);
  const [progressStage, setProgressStage] = useState<string>('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [analysis, setAnalysis] = useState<VcfAnalysisResponse | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('overview');

  // Filters
  const [acmgFilter, setAcmgFilter] = useState<string>('ALL');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [civicInput, setCivicInput] = useState<string>('');
  const [civicCards, setCivicCards] = useState<CivicGeneInterpretation[]>([]);
  const [civicBusy, setCivicBusy] = useState<boolean>(false);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [exportBusy, setExportBusy] = useState<string | null>(null);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthLoading(false);
      return;
    }
    fetchCurrentUser()
      .then((u) => {
        setUser(u);
        fetchAuditLogs().then(setAuditLogs);
      })
      .catch(() => clearAuthSession())
      .finally(() => setAuthLoading(false));
  }, []);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      const resp =
        authMode === 'register'
          ? await registerUser(fullName.trim() || 'Clinical Analyst', email.trim(), password)
          : await loginUser(email.trim(), password);
      setUser(resp.user);
      const logs = await fetchAuditLogs();
      setAuditLogs(logs);
    } catch (err: any) {
      setAuthError(err.message || 'Authentication error.');
    }
  };

  const handleFileChange = (file: File | null) => {
    setErrorMsg(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const validationErr = validateVcfClientSide(file);
    if (validationErr) {
      setErrorMsg(validationErr);
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
  };

  const handleRunAnalysis = async () => {
    if (!selectedFile) return;
    setAnalyzing(true);
    setErrorMsg(null);
    setProgressPct(10);
    setProgressStage('Initializing streaming VCF validation...');

    try {
      const result = useAsyncWorker
        ? await analyzeVcfAsyncWithProgress(selectedFile, previewLimit, (pct, stg) => {
            setProgressPct(pct);
            setProgressStage(stg);
          })
        : await analyzeVcfFile(selectedFile, previewLimit);

      setAnalysis(result);
      setCivicCards(result.civic_interpretations || []);
      setActiveTab('overview');
      const logs = await fetchAuditLogs();
      setAuditLogs(logs);
    } catch (err: any) {
      setErrorMsg(err.message || 'Analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCivicLookup = async (symbolOverride?: string) => {
    const sym = (symbolOverride ?? civicInput).trim().toUpperCase();
    if (!sym) return;
    setCivicBusy(true);
    setErrorMsg(null);
    try {
      const card = await lookupCivicGene(sym);
      setCivicCards((prev) => [card, ...prev.filter((c) => c.symbol !== card.symbol)]);
      setActiveTab('civic');
    } catch (err: any) {
      setErrorMsg(err.message || `CIViC lookup failed for ${sym}`);
    } finally {
      setCivicBusy(false);
    }
  };

  const triggerExport = async (kind: 'pdf' | 'vcf_pass' | 'vcf_path' | 'txt' | 'json') => {
    if (!analysis) return;
    setExportBusy(kind);
    setErrorMsg(null);
    try {
      if (kind === 'json') {
        const blob = new Blob([JSON.stringify(analysis, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${analysis.filename}_clinical_bundle.json`;
        a.click();
        URL.revokeObjectURL(url);
      } else if (selectedFile) {
        if (kind === 'pdf') await downloadVcfClinicalPdf(selectedFile);
        if (kind === 'vcf_pass') await downloadFilteredVcf(selectedFile, true, false);
        if (kind === 'vcf_path') await downloadFilteredVcf(selectedFile, false, true);
        if (kind === 'txt') await downloadVcfTextReport(selectedFile);
      }
      const logs = await fetchAuditLogs();
      setAuditLogs(logs);
    } catch (err: any) {
      setErrorMsg(err.message || 'Export failed.');
    } finally {
      setExportBusy(null);
    }
  };

  const acmgChartData = useMemo(() => {
    const byTier = analysis?.clinical_genomics?.acmg_summary?.by_tier || {};
    return ['Pathogenic', 'Likely Pathogenic', 'VUS', 'Likely Benign', 'Benign'].map((tier) => ({
      tier,
      count: byTier[tier] || 0,
    }));
  }, [analysis]);

  const signatureChartData = useMemo(() => {
    const counts = analysis?.clinical_genomics?.mutational_signatures?.channel_counts || {};
    return ['C>A', 'C>G', 'C>T', 'T>A', 'T>C', 'T>G'].map((ch) => ({
      channel: ch,
      count: counts[ch] || 0,
    }));
  }, [analysis]);

  const topGenesData = useMemo(() => {
    const byGene = analysis?.distributions?.by_gene || {};
    return Object.entries(byGene)
      .slice(0, 12)
      .map(([name, count]) => ({ name, count }));
  }, [analysis]);

  const filteredAcmgVariants = useMemo(() => {
    const list = analysis?.clinical_genomics?.acmg_variants || [];
    return list.filter((v) => {
      if (acmgFilter !== 'ALL' && v.acmg_tier !== acmgFilter) return false;
      if (searchTerm.trim()) {
        const q = searchTerm.toLowerCase();
        const hay = `${v.chrom}:${v.pos} ${v.rs_id} ${v.genes.join(' ')} ${v.effect} ${v.acmg_tier}`.toLowerCase();
        return hay.includes(q);
      }
      return true;
    });
  }, [analysis, acmgFilter, searchTerm]);

  if (authLoading) {
    return (
      <div className="min-h-screen bg-slate-950 text-white flex items-center justify-center">
        <div className="text-sm tracking-wide text-slate-300">Initializing VariantScope Clinical Workbench...</div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-blue-950 flex items-center justify-center p-6">
        <div className="w-full max-w-md bg-white/95 backdrop-blur rounded-2xl shadow-2xl border border-slate-200 p-8">
          <div className="flex items-center gap-3 mb-6">
            <div className="p-2.5 rounded-xl bg-blue-600 text-white">
              <Dna className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900">VariantScope Enterprise</h1>
              <p className="text-xs text-slate-500">Clinical Genomics, ACMG/AMP &amp; Precision Oncology Workbench</p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 p-1 bg-slate-100 rounded-lg mb-6 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setAuthMode('login')}
              className={`py-2 rounded-md transition ${authMode === 'login' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'}`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setAuthMode('register')}
              className={`py-2 rounded-md transition ${authMode === 'register' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'}`}
            >
              Create Account
            </button>
          </div>

          {authError && (
            <div className="mb-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
              {authError}
            </div>
          )}

          <form onSubmit={handleAuthSubmit} className="space-y-4">
            {authMode === 'register' && (
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Full Name / Clinician ID</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Dr. Jayanth Kumar"
                  className="w-full px-3.5 py-2.5 text-sm rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            )}
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Institutional Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="analyst@genomics.org"
                className="w-full px-3.5 py-2.5 text-sm rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Password</label>
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full px-3.5 py-2.5 text-sm rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <button
              type="submit"
              className="w-full py-2.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm transition shadow-sm"
            >
              {authMode === 'login' ? 'Access Clinical Workbench' : 'Register & Launch'}
            </button>
          </form>

          <div className="mt-6 pt-4 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <span className="flex items-center gap-1"><ShieldCheck className="w-3.5 h-3.5 text-emerald-600" /> Bcrypt + Revocable JWT</span>
            <span>GA4GH VRS &amp; ACMG Ready</span>
          </div>
        </div>
      </div>
    );
  }

  const clinical = analysis?.clinical_genomics;
  const tn = clinical?.cohort_analysis?.tumor_normal;
  const trio = clinical?.cohort_analysis?.trio;
  const pgx = clinical?.pharmacogenomics;
  const ml = analysis?.ml_predictions;

  const navItems: { key: TabKey; label: string; icon: React.ReactNode; badge?: string }[] = [
    { key: 'overview', label: 'Overview & QC', icon: <Activity className="w-4 h-4" /> },
    {
      key: 'acmg',
      label: 'ACMG Pathogenicity',
      icon: <ShieldCheck className="w-4 h-4" />,
      badge: clinical ? String(clinical.acmg_summary.actionable_pathogenic_count) : undefined,
    },
    { key: 'cohort', label: 'Tumor-Normal & Trio', icon: <Users className="w-4 h-4" /> },
    {
      key: 'pgx',
      label: 'Pharmacogenomics',
      icon: <Pill className="w-4 h-4" />,
      badge: pgx && pgx.pgx_alert_count > 0 ? String(pgx.pgx_alert_count) : undefined,
    },
    { key: 'ml', label: 'ML Stratification', icon: <Cpu className="w-4 h-4" /> },
    { key: 'civic', label: 'CIViC Oncology', icon: <Sparkles className="w-4 h-4" /> },
    { key: 'explorer', label: 'Variants & Exports', icon: <Layers className="w-4 h-4" /> },
    { key: 'audit', label: 'Audit Governance', icon: <History className="w-4 h-4" /> },
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex">
      {/* Sidebar */}
      <aside className="w-64 bg-slate-950 text-slate-200 flex flex-col justify-between shrink-0">
        <div>
          <div className="p-5 border-b border-slate-800 flex items-center gap-3">
            <div className="p-2 rounded-lg bg-blue-600 text-white">
              <Dna className="w-5 h-5" />
            </div>
            <div>
              <div className="font-bold text-white text-sm tracking-tight">VariantScope</div>
              <div className="text-[11px] text-blue-400 font-medium">Enterprise Clinical v3</div>
            </div>
          </div>

          <nav className="p-3 space-y-1">
            {navItems.map((item) => (
              <button
                key={item.key}
                onClick={() => setActiveTab(item.key)}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-xs font-medium transition ${
                  activeTab === item.key
                    ? 'bg-blue-600 text-white shadow-sm'
                    : 'text-slate-400 hover:bg-slate-900 hover:text-white'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  {item.label}
                </span>
                {item.badge && (
                  <span className="px-1.5 py-0.5 text-[10px] font-bold rounded-full bg-rose-500 text-white">
                    {item.badge}
                  </span>
                )}
              </button>
            ))}
          </nav>
        </div>

        <div className="p-4 border-t border-slate-800 space-y-3">
          <div className="text-xs">
            <div className="font-semibold text-white truncate">{user.full_name || user.email}</div>
            <div className="text-[11px] text-slate-400 truncate">{user.email}</div>
          </div>
          <button
            onClick={async () => {
              await logoutUser();
              setUser(null);
            }}
            className="w-full flex items-center justify-center gap-2 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs text-slate-300 transition"
          >
            <LogOut className="w-3.5 h-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto p-6 lg:p-8 space-y-6">
        {/* Top Ingestion & Control Bar */}
        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="flex items-center gap-4">
              <label className="cursor-pointer flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition">
                <UploadCloud className="w-4 h-4 text-blue-400" />
                <span>Select .VCF / .VCF.GZ</span>
                <input
                  type="file"
                  accept=".vcf,.gz"
                  className="hidden"
                  onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
                />
              </label>
              <div>
                <div className="text-sm font-bold text-slate-900">
                  {selectedFile ? selectedFile.name : 'No VCF dataset loaded'}
                </div>
                <div className="text-xs text-slate-500">
                  {selectedFile
                    ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • Ready for ACMG, Cohort, ML & CIViC pipeline`
                    : 'Supports up to 5 GB • Single-Sample, Tumor-Normal Somatic & Family Trio VCFv4.x'}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2 text-xs text-slate-600 bg-slate-100 px-3 py-2 rounded-lg cursor-pointer">
                <input
                  type="checkbox"
                  checked={useAsyncWorker}
                  onChange={(e) => setUseAsyncWorker(e.target.checked)}
                  className="rounded text-blue-600"
                />
                <span>Celery Async Worker</span>
              </label>

              <select
                value={previewLimit}
                onChange={(e) => setPreviewLimit(Number(e.target.value))}
                className="text-xs border border-slate-300 rounded-lg px-2.5 py-2 bg-white"
              >
                <option value={25}>25 preview rows</option>
                <option value={50}>50 preview rows</option>
                <option value={100}>100 preview rows</option>
                <option value={250}>250 preview rows</option>
              </select>

              <button
                disabled={!selectedFile || analyzing}
                onClick={handleRunAnalysis}
                className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white text-xs font-bold transition shadow-sm"
              >
                {analyzing ? 'Running Pipeline...' : 'Run Clinical Analysis'}
              </button>
            </div>
          </div>

          {analyzing && (
            <div className="mt-4 pt-4 border-t border-slate-100">
              <div className="flex justify-between text-xs font-semibold text-blue-700 mb-1.5">
                <span>{progressStage}</span>
                <span>{progressPct}%</span>
              </div>
              <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                <div
                  className="h-full bg-blue-600 transition-all duration-300"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="mt-4 p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{errorMsg}</span>
            </div>
          )}
        </section>

        {/* Export Action Toolbar when analysis is loaded */}
        {analysis && (
          <section className="flex flex-wrap items-center justify-between gap-3 bg-slate-900 text-white px-5 py-3.5 rounded-2xl">
            <div className="flex items-center gap-3 text-xs">
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              <span className="font-semibold">{analysis.filename}</span>
              <span className="text-slate-400">•</span>
              <span className="text-blue-300 font-medium">{clinical?.cohort_analysis.mode}</span>
              {analysis.provenance?.sha256 && (
                <span className="hidden md:inline font-mono text-[11px] text-slate-400">
                  SHA256: {analysis.provenance.sha256.slice(0, 14)}…
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => triggerExport('pdf')}
                disabled={exportBusy !== null}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-xs font-semibold transition"
              >
                <FileText className="w-3.5 h-3.5" />
                {exportBusy === 'pdf' ? 'Building PDF...' : 'Clinical PDF Report'}
              </button>
              <button
                onClick={() => triggerExport('vcf_path')}
                disabled={exportBusy !== null}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-semibold transition"
              >
                <Filter className="w-3.5 h-3.5" />
                Export Pathogenic VCF
              </button>
              <button
                onClick={() => triggerExport('vcf_pass')}
                disabled={exportBusy !== null}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold transition"
              >
                <Download className="w-3.5 h-3.5" />
                Export PASS VCF
              </button>
              <button
                onClick={() => triggerExport('json')}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold transition"
              >
                JSON
              </button>
            </div>
          </section>
        )}

        {/* TAB 1: OVERVIEW & QC */}
        {activeTab === 'overview' && (
          <div className="space-y-6">
            {!analysis ? (
              <div className="bg-white rounded-2xl border border-dashed border-slate-300 p-12 text-center">
                <Dna className="w-10 h-10 text-blue-600 mx-auto mb-3" />
                <h2 className="text-base font-bold text-slate-900">Ready for Precision Genomics Analysis</h2>
                <p className="text-xs text-slate-500 max-w-lg mx-auto mt-1">
                  Upload any single-sample, Tumor-Normal paired, or Family Trio VCF file above to run ACMG/AMP 2015 pathogenicity classification, COSMIC mutational signature profiling, CPIC pharmacogenomics, ML stratification, and CIViC clinical enrichment.
                </p>
              </div>
            ) : (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
                    <div className="text-xs text-slate-500 font-medium">Total Variant Sites</div>
                    <div className="text-2xl font-extrabold text-slate-900 mt-1">
                      {analysis.summary.total_variant_sites.toLocaleString()}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      {analysis.summary.sample_count} sample(s) • Build {analysis.metadata.reference || 'GRCh38'}
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
                    <div className="text-xs text-slate-500 font-medium">ACMG Actionable (Tier I/II)</div>
                    <div className="text-2xl font-extrabold text-rose-600 mt-1">
                      {clinical?.acmg_summary.actionable_pathogenic_count ?? 0}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      VUS: {clinical?.acmg_summary.vus_count ?? 0} • GA4GH VRS Indexed
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
                    <div className="text-xs text-slate-500 font-medium">
                      {tn?.enabled ? 'Tumor Mutational Burden' : 'Transition / Transversion'}
                    </div>
                    <div className="text-2xl font-extrabold text-blue-700 mt-1">
                      {tn?.enabled
                        ? `${tn.tmb_mut_per_mb} mut/Mb`
                        : analysis.summary.ti_tv_ratio ?? 'N/A'}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      {tn?.enabled
                        ? `${tn.somatic_total} somatic • ${tn.msi_status?.split(' ')[0]}`
                        : `Ti: ${analysis.summary.transitions_ti} / Tv: ${analysis.summary.transversions_tv}`}
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
                    <div className="text-xs text-slate-500 font-medium">CPIC PGx Alerts &amp; CIViC</div>
                    <div className="text-2xl font-extrabold text-emerald-700 mt-1">
                      {pgx?.pgx_alert_count ?? 0} PGx / {analysis.civic_interpretations.length} CIViC
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      PRS Percentile: {pgx?.polygenic_risk.percentile ?? 50}th
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm">
                    <h3 className="text-sm font-bold text-slate-900">ACMG / AMP 2015 Pathogenicity Distribution</h3>
                    <p className="text-xs text-slate-500 mb-4">Automated clinical classification across Tier I–V</p>
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={acmgChartData}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                          <XAxis dataKey="tier" tick={{ fontSize: 11 }} />
                          <YAxis />
                          <Tooltip />
                          <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                            {acmgChartData.map((entry, idx) => (
                              <Cell
                                key={entry.tier}
                                fill={['#e11d48', '#d97706', '#64748b', '#0284c7', '#059669'][idx]}
                              />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm">
                    <h3 className="text-sm font-bold text-slate-900">Top Affected Genes</h3>
                    <p className="text-xs text-slate-500 mb-4">Click any gene in CIViC Oncology to inspect therapies</p>
                    {topGenesData.length === 0 ? (
                      <div className="h-64 flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-200 rounded-xl">
                        No gene symbols annotated in INFO (Unannotated sites: {analysis.summary.unannotated_sites})
                      </div>
                    ) : (
                      <div className="h-64">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={topGenesData} layout="vertical" margin={{ left: 16 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                            <XAxis type="number" />
                            <YAxis dataKey="name" type="category" width={75} tick={{ fontSize: 11 }} />
                            <Tooltip />
                            <Bar dataKey="count" fill="#2563eb" radius={[0, 6, 6, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB 2: ACMG / AMP PATHOGENICITY */}
        {activeTab === 'acmg' && analysis && clinical && (
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">ACMG / AMP 2015 Variant Pathogenicity &amp; GA4GH VRS Registry</h2>
                <p className="text-xs text-slate-500">
                  Combines loss-of-function rules (PVS1), gnomAD rarity (PM2), driver hotspots (PM1), and ClinVar assertions
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {['ALL', 'Pathogenic', 'Likely Pathogenic', 'VUS', 'Likely Benign', 'Benign'].map((tier) => (
                  <button
                    key={tier}
                    onClick={() => setAcmgFilter(tier)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                      acmgFilter === tier
                        ? 'bg-slate-900 text-white border-slate-900'
                        : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    {tier}
                  </button>
                ))}
              </div>
            </div>

            <div className="relative max-w-sm">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Filter by gene, locus, rsID, or consequence..."
                className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-slate-300"
              />
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 uppercase text-[11px]">
                    <th className="py-2.5 px-3">Gene</th>
                    <th className="py-2.5 px-3">Locus &amp; Alleles</th>
                    <th className="py-2.5 px-3">Consequence</th>
                    <th className="py-2.5 px-3">ACMG Tier</th>
                    <th className="py-2.5 px-3">Triggered Rules</th>
                    <th className="py-2.5 px-3">gnomAD AF / ClinVar</th>
                    <th className="py-2.5 px-3">GA4GH VRS Digest</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredAcmgVariants.map((v, i) => (
                    <tr key={`${v.ga4gh_vrs_id}-${i}`} className="hover:bg-slate-50">
                      <td className="py-2.5 px-3 font-bold text-blue-700">
                        {v.genes.length > 0 ? v.genes.join(', ') : 'Intergenic'}
                      </td>
                      <td className="py-2.5 px-3 font-mono">
                        {v.chrom}:{v.pos} {v.ref}&gt;{v.alt}
                      </td>
                      <td className="py-2.5 px-3">{v.effect}</td>
                      <td className="py-2.5 px-3">
                        <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold border ${ACMG_COLORS[v.acmg_tier] || ACMG_COLORS.VUS}`}>
                          {v.acmg_tier}
                        </span>
                      </td>
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap gap-1">
                          {v.acmg_rules.length > 0 ? (
                            v.acmg_rules.map((rule, rIdx) => {
                              const badgeColor = rule.startsWith('PVS') || rule.startsWith('PS')
                                ? 'bg-rose-50 text-rose-700 border-rose-200'
                                : rule.startsWith('PM')
                                ? 'bg-amber-50 text-amber-800 border-amber-200'
                                : rule.startsWith('PP')
                                ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
                                : 'bg-emerald-50 text-emerald-700 border-emerald-200';
                              return (
                                <span
                                  key={rIdx}
                                  className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold border ${badgeColor}`}
                                >
                                  {rule}
                                </span>
                              );
                            })
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-3">
                        <div>AF: {v.gnomad_af !== null ? v.gnomad_af : 'Novel'}</div>
                        {v.clinvar_significance && (
                          <div className="text-[11px] font-semibold text-slate-700">{v.clinvar_significance}</div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[10px] text-slate-500">{v.ga4gh_vrs_id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 3: TUMOR-NORMAL, TRIO & COSMIC SIGNATURES */}
        {activeTab === 'cohort' && analysis && clinical && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* COSMIC Mutational Signatures */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
                <h3 className="text-sm font-bold text-slate-900">COSMIC 6-Channel Mutational Signature Profile</h3>
                <p className="text-xs text-blue-700 font-semibold mt-1">
                  {clinical.mutational_signatures.inferred_etiology}
                </p>
                <div className="h-60 mt-4">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={signatureChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
                      <XAxis dataKey="channel" tick={{ fontSize: 12, fontWeight: 700 }} />
                      <YAxis />
                      <Tooltip />
                      <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                        {signatureChartData.map((entry, idx) => (
                          <Cell key={entry.channel} fill={SIG_COLORS[idx % SIG_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Multi-Sample Cohort Summary */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
                <h3 className="text-sm font-bold text-slate-900">Multi-Sample Cohort &amp; Somatic Biomarkers</h3>
                <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1">
                  <div className="font-bold text-slate-800">Detected Mode: {clinical.cohort_analysis.mode}</div>
                  <div className="text-slate-600">
                    Samples: {clinical.cohort_analysis.samples.join(', ') || 'Site-only VCF (no sample columns)'}
                  </div>
                </div>

                {tn?.enabled ? (
                  <div className="grid grid-cols-2 gap-3 text-xs">
                    <div className="p-3 rounded-xl bg-rose-50 border border-rose-200">
                      <div className="text-rose-700 font-semibold">Somatic Mutations</div>
                      <div className="text-xl font-extrabold text-rose-900">{tn.somatic_total}</div>
                      <div className="text-[11px] text-rose-700">SNVs: {tn.somatic_snvs} | Indels: {tn.somatic_indels}</div>
                    </div>
                    <div className="p-3 rounded-xl bg-blue-50 border border-blue-200">
                      <div className="text-blue-700 font-semibold">Tumor Mutational Burden</div>
                      <div className="text-xl font-extrabold text-blue-900">{tn.tmb_mut_per_mb} mut/Mb</div>
                      <div className="text-[11px] text-blue-700">{tn.tmb_status}</div>
                    </div>
                    <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                      <div className="text-slate-600 font-semibold">Germline Shared / LOH</div>
                      <div className="text-base font-bold text-slate-900">
                        {tn.germline_shared} Shared / {tn.loh_events} LOH
                      </div>
                    </div>
                    <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                      <div className="text-slate-600 font-semibold">Microsatellite Status</div>
                      <div className="text-xs font-bold text-slate-900 mt-1">{tn.msi_status}</div>
                    </div>
                  </div>
                ) : (
                  <div className="text-xs text-slate-500 p-4 border border-dashed border-slate-200 rounded-xl">
                    Upload a 2-sample (Tumor + Normal) or 3-sample (Proband + Mother + Father) VCF to activate somatic subtraction, TMB calculation, and Mendelian Trio inheritance detection.
                  </div>
                )}
              </div>
            </div>

            {tn?.enabled && tn.somatic_variants.length > 0 && (
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
                <h4 className="text-sm font-bold text-slate-900 mb-3">Isolated Somatic Mutations (Tumor-Only Calls)</h4>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500 text-[11px] uppercase">
                        <th className="py-2 px-3">Gene</th>
                        <th className="py-2 px-3">Locus</th>
                        <th className="py-2 px-3">Consequence</th>
                        <th className="py-2 px-3">ACMG Tier</th>
                        <th className="py-2 px-3">Tumor GT</th>
                        <th className="py-2 px-3">Normal GT</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {tn.somatic_variants.map((sv, idx) => (
                        <tr key={idx}>
                          <td className="py-2 px-3 font-bold text-blue-700">{sv.genes.join(', ') || 'Intergenic'}</td>
                          <td className="py-2 px-3 font-mono">{sv.chrom}:{sv.pos} {sv.ref}&gt;{sv.alt}</td>
                          <td className="py-2 px-3">{sv.effect}</td>
                          <td className="py-2 px-3 font-semibold">{sv.acmg_tier}</td>
                          <td className="py-2 px-3 font-mono text-rose-700 font-bold">{sv.tumor_gt}</td>
                          <td className="py-2 px-3 font-mono text-slate-500">{sv.normal_gt}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {trio?.enabled && (
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-bold text-slate-900">
                    Family Trio Mendelian Inheritance ({trio.proband_sample} / {trio.mother_sample} / {trio.father_sample})
                  </h4>
                  <div className="flex gap-3 text-xs font-semibold">
                    <span className="px-2.5 py-1 rounded-lg bg-rose-50 text-rose-700">De Novo: {trio.de_novo_count}</span>
                    <span className="px-2.5 py-1 rounded-lg bg-amber-50 text-amber-700">Recessive Hom: {trio.recessive_hom_count}</span>
                    <span className="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700">Inherited Het: {trio.inherited_het_count}</span>
                  </div>
                </div>
                {trio.findings.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 text-slate-500 text-[11px] uppercase">
                          <th className="py-2 px-3">Gene</th>
                          <th className="py-2 px-3">Locus</th>
                          <th className="py-2 px-3">Inheritance Mode</th>
                          <th className="py-2 px-3">Proband</th>
                          <th className="py-2 px-3">Mother</th>
                          <th className="py-2 px-3">Father</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {trio.findings.map((tf, i) => (
                          <tr key={i}>
                            <td className="py-2 px-3 font-bold text-blue-700">{tf.genes.join(', ') || 'Intergenic'}</td>
                            <td className="py-2 px-3 font-mono">{tf.chrom}:{tf.pos} {tf.ref}&gt;{tf.alt}</td>
                            <td className="py-2 px-3 font-semibold text-rose-700">{tf.inheritance_mode}</td>
                            <td className="py-2 px-3 font-mono font-bold">{tf.proband_gt}</td>
                            <td className="py-2 px-3 font-mono">{tf.mother_gt}</td>
                            <td className="py-2 px-3 font-mono">{tf.father_gt}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB 4: PHARMACOGENOMICS & PRS */}
        {activeTab === 'pgx' && analysis && pgx && (
          <div className="space-y-6">
            <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">CPIC Level-A Pharmacogenomics (PGx) &amp; Polygenic Risk</h2>
                <p className="text-xs text-slate-500 mt-1">
                  Screens 14 high-evidence drug-metabolizing enzymes and transporters to prevent severe adverse drug reactions
                </p>
              </div>
              <div className="px-4 py-3 rounded-xl bg-blue-50 border border-blue-200 text-xs">
                <div className="font-bold text-blue-900">
                  Polygenic Risk Score: {pgx.polygenic_risk.percentile}th Percentile (Z = {pgx.polygenic_risk.z_score})
                </div>
                <div className="text-blue-700">{pgx.polygenic_risk.risk_category}</div>
              </div>
            </div>

            {pgx.alerts.length === 0 ? (
              <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-xs text-slate-500">
                No actionable CPIC Level-A pharmacogene variants detected in this VCF.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {pgx.alerts.map((al) => (
                  <div key={al.gene} className="bg-white rounded-2xl border border-amber-200 p-5 shadow-sm space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="px-2.5 py-1 rounded-lg bg-amber-100 text-amber-900 font-extrabold text-xs">
                        {al.gene}
                      </span>
                      <span className="text-[11px] font-semibold text-slate-500">{al.guideline}</span>
                    </div>
                    <div className="text-xs font-bold text-slate-900">Affected Therapies: {al.drug_class}</div>
                    <div className="text-xs text-rose-700 font-semibold">Clinical Risk: {al.risk}</div>
                    <p className="text-xs text-slate-600 bg-slate-50 p-2.5 rounded-lg border border-slate-100">
                      <strong>CPIC Guidance:</strong> {al.recommendation}
                    </p>
                    <div className="text-[11px] font-mono text-slate-500">
                      Detected: {al.detected_variants.join(', ')}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* TAB 5: ML STRATIFICATION */}
        {activeTab === 'ml' && analysis && (
          <div className="space-y-6">
            {!ml || (ml.status !== 'ok' && ml.status !== 'success') ? (
              <div className="bg-white rounded-2xl border border-slate-200 p-8 text-xs text-slate-600">
                {ml?.detail || 'ML model bundle not loaded.'}
              </div>
            ) : (
              <>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  {ml.supervised && (
                    <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-3">
                      <div className="text-xs font-bold uppercase text-blue-600">Supervised Classification</div>
                      <h3 className="text-lg font-extrabold text-slate-900">{ml.supervised.model_name}</h3>
                      <div className="text-xs text-slate-600">
                        Dominant Prediction: <strong className="text-slate-900">{ml.supervised.dominant_prediction}</strong>
                      </div>
                      <div className="grid grid-cols-3 gap-2 pt-2">
                        {(['accuracy', 'precision', 'recall'] as const).map((m) => (
                          <div key={m} className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-center">
                            <div className="text-[11px] uppercase text-slate-500">{m}</div>
                            <div className="text-base font-extrabold text-slate-900">
                              {(ml.supervised!.metrics[m] * 100).toFixed(1)}%
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {ml.unsupervised_kmeans && (
                    <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-3">
                      <div className="text-xs font-bold uppercase text-emerald-600">Unsupervised Clustering</div>
                      <h3 className="text-lg font-extrabold text-slate-900">{ml.unsupervised_kmeans.model_name}</h3>
                      <div className="text-xs text-slate-600">
                        Dominant Cluster: <strong className="text-slate-900">{ml.unsupervised_kmeans.dominant_cluster_label}</strong>
                        {' • '}Silhouette: <strong>{ml.unsupervised_kmeans.silhouette_score ?? 'N/A'}</strong>
                      </div>
                      <div className="grid grid-cols-3 gap-2 pt-2">
                        {(['accuracy', 'precision', 'recall'] as const).map((m) => (
                          <div key={m} className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-center">
                            <div className="text-[11px] uppercase text-slate-500">{m}</div>
                            <div className="text-base font-extrabold text-slate-900">
                              {(ml.unsupervised_kmeans!.metrics[m] * 100).toFixed(1)}%
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {ml.engineered_features && (
                  <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
                    <h4 className="text-sm font-bold text-slate-900 mb-3">Engineered Genomic Feature Vector</h4>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                      {Object.entries(ml.engineered_features).map(([k, v]) => (
                        <div key={k} className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                          <div className="text-[11px] text-slate-500 font-mono">{k}</div>
                          <div className="text-sm font-bold text-slate-900 mt-0.5">{String(v)}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* TAB 6: CIVIC ONCOLOGY */}
        {activeTab === 'civic' && (
          <div className="space-y-6">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm flex flex-col sm:flex-row gap-3">
              <input
                type="text"
                value={civicInput}
                onChange={(e) => setCivicInput(e.target.value)}
                placeholder="Query CIViC cancer gene symbol (e.g., BRAF, TP53, EGFR, KRAS)..."
                className="flex-1 px-3.5 py-2 text-xs rounded-xl border border-slate-300"
              />
              <button
                onClick={() => handleCivicLookup()}
                disabled={civicBusy}
                className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold"
              >
                {civicBusy ? 'Querying CIViC GraphQL...' : 'Lookup CIViC Gene'}
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {civicCards.map((cg) => (
                <div key={cg.symbol} className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="text-base font-extrabold text-slate-900">{cg.symbol}</span>
                      <span className="ml-2 text-xs text-slate-500">({cg.total_civic_variants} CIViC variants)</span>
                    </div>
                    <a
                      href={cg.civic_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-blue-600 hover:underline flex items-center gap-1 font-semibold"
                    >
                      CIViC Portal <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                  <p className="text-xs text-slate-600 line-clamp-3">{cg.description}</p>
                  <div className="space-y-2">
                    {cg.top_curated_variants.slice(0, 3).map((cv) => (
                      <div key={cv.variant_id} className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs">
                        <div className="font-bold text-slate-800">{cv.name}</div>
                        {cv.evidence.slice(0, 2).map((ev) => (
                          <div key={ev.evidence_id} className="text-[11px] text-slate-600 mt-1">
                            • [{ev.level}] {ev.disease} — <strong>{ev.significance}</strong>
                            {ev.therapies.length > 0 ? ` (${ev.therapies.join(', ')})` : ''}
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 7: VARIANT EXPLORER */}
        {activeTab === 'explorer' && analysis && (
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm overflow-x-auto">
            <h3 className="text-sm font-bold text-slate-900 mb-4">
              Variant Call Preview ({analysis.variant_preview.length} rows shown)
            </h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 text-[11px] uppercase">
                  <th className="py-2 px-3">Chrom</th>
                  <th className="py-2 px-3">Pos</th>
                  <th className="py-2 px-3">rsID</th>
                  <th className="py-2 px-3">Ref &gt; Alt</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3">Effect</th>
                  <th className="py-2 px-3">Genes</th>
                  <th className="py-2 px-3">Filter</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {analysis.variant_preview.map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-50">
                    <td className="py-2 px-3 font-mono">{row.chrom}</td>
                    <td className="py-2 px-3 font-mono">{row.pos.toLocaleString()}</td>
                    <td className="py-2 px-3 font-mono text-slate-500">{row.id}</td>
                    <td className="py-2 px-3 font-mono font-bold">{row.ref}&gt;{row.alt.join(',')}</td>
                    <td className="py-2 px-3">{row.variant_type}</td>
                    <td className="py-2 px-3">{row.functional_effect}</td>
                    <td className="py-2 px-3 font-bold text-blue-700">{row.genes.join(', ') || '—'}</td>
                    <td className="py-2 px-3">{row.filter}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* TAB 8: HIPAA/GDPR AUDIT GOVERNANCE */}
        {activeTab === 'audit' && (
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div>
              <h2 className="text-base font-bold text-slate-900">Compliance &amp; Provenance Audit Trail</h2>
              <p className="text-xs text-slate-500">
                Immutable user-scoped ledger of every VCF ingestion, asynchronous job, and clinical report export
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 text-[11px] uppercase">
                    <th className="py-2 px-3">Timestamp (UTC)</th>
                    <th className="py-2 px-3">Action</th>
                    <th className="py-2 px-3">Resource</th>
                    <th className="py-2 px-3">Metadata</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditLogs.map((log) => (
                    <tr key={log.audit_id}>
                      <td className="py-2.5 px-3 font-mono text-slate-500">{log.created_at}</td>
                      <td className="py-2.5 px-3 font-bold text-slate-900">{log.action}</td>
                      <td className="py-2.5 px-3 font-mono text-blue-700">{log.resource_id}</td>
                      <td className="py-2.5 px-3 font-mono text-[11px] text-slate-600">
                        {JSON.stringify(log.details)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
