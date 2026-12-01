import type {
  AuditLogItem,
  AuthResponse,
  AuthUser,
  CivicGeneInterpretation,
  VcfAnalysisResponse,
} from '../types/vcf';

async function parseJsonSafely(response: Response): Promise<any> {
  const rawText = await response.text();
  if (!rawText) {
    return {};
  }
  try {
    return JSON.parse(rawText);
  } catch {
    throw new Error(
      `Server returned non-JSON response (HTTP ${response.status}). Check that the backend API is reachable.`
    );
  }
}
export const MAX_VCF_SIZE_BYTES = 5 * 1024 * 1024 * 1024;
const TOKEN_KEY = 'variantscope_token';

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function clearAuthSession(): void {
  localStorage.removeItem(TOKEN_KEY);
}

function authHeaders(): HeadersInit {
  const token = getStoredToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function validateVcfClientSide(file: File): string | null {
  const lower = file.name.toLowerCase();
  if (!lower.endsWith('.vcf') && !lower.endsWith('.vcf.gz')) {
    return `Invalid file "${file.name}". Only .vcf or .vcf.gz files are permitted.`;
  }
  if (file.size === 0) {
    return 'The selected VCF file is empty (0 bytes).';
  }
  if (file.size > MAX_VCF_SIZE_BYTES) {
    return 'File exceeds the 5 GB maximum upload limit.';
  }
  return null;
}

export async function registerUser(
  full_name: string,
  email: string,
  password: string
): Promise<AuthResponse> {
  const res = await fetch('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name, email, username: email, password }),
  });
  const data = await parseJsonSafely(res);
  if (!res.ok) throw new Error(data.detail || 'Registration failed.');
  if (data.access_token) localStorage.setItem(TOKEN_KEY, data.access_token);
  return data as AuthResponse;
}

export async function loginUser(email: string, password: string): Promise<AuthResponse> {
  const res = await fetch('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, username: email, password }),
  });
  const data = await parseJsonSafely(res);
  if (!res.ok) throw new Error(data.detail || 'Sign in failed.');
  if (data.access_token) localStorage.setItem(TOKEN_KEY, data.access_token);
  return data as AuthResponse;
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const res = await fetch('/auth/me', { headers: authHeaders() });
  const data = await parseJsonSafely(res);
  if (!res.ok) throw new Error(data.detail || 'Session expired.');
  return data as AuthUser;
}

export async function logoutUser(): Promise<void> {
  try {
    await fetch('/auth/logout', { method: 'POST', headers: authHeaders() });
  } finally {
    clearAuthSession();
  }
}

export async function analyzeVcfFile(
  file: File,
  previewLimit: number = 50
): Promise<VcfAnalysisResponse> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`/analyze-vcf/?preview_limit=${previewLimit}`, {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });

  const text = await response.text();
  let data: any;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error(`Invalid JSON from server (HTTP ${response.status}): ${text.slice(0, 120)}`);
  }
  if (!response.ok) {
    throw new Error(data.detail || 'VCF verification and analysis failed.');
  }
  return data as VcfAnalysisResponse;
}

export async function analyzeVcfAsyncWithProgress(
  file: File,
  previewLimit: number,
  onProgress: (percent: number, stage: string) => void
): Promise<VcfAnalysisResponse> {
  const formData = new FormData();
  formData.append('file', file);

  onProgress(5, 'Streaming VCF payload to Celery worker queue...');
  const submitRes = await fetch(`/analyze-vcf/async?preview_limit=${previewLimit}`, {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });
  const submitData = await parseJsonSafely(submitRes);
  if (!submitRes.ok) {
    throw new Error(submitData.detail || 'Failed to queue background analysis job.');
  }

  const jobId: string = submitData.job_id;
  return new Promise<VcfAnalysisResponse>((resolve, reject) => {
    const interval = window.setInterval(async () => {
      try {
        const statusRes = await fetch(`/jobs/${jobId}`, { headers: authHeaders() });
        const state = await parseJsonSafely(statusRes);
        if (!statusRes.ok) {
          window.clearInterval(interval);
          reject(new Error(state.detail || 'Failed to poll background job.'));
          return;
        }
        onProgress(state.percent ?? 20, state.stage ?? 'Processing in Celery worker...');
        if (state.status === 'COMPLETED' && state.result) {
          window.clearInterval(interval);
          resolve(state.result as VcfAnalysisResponse);
        } else if (state.status === 'FAILED') {
          window.clearInterval(interval);
          reject(new Error(state.error || 'Background worker analysis failed.'));
        }
      } catch (err) {
        window.clearInterval(interval);
        reject(err);
      }
    }, 900);
  });
}

export async function downloadVcfClinicalPdf(file: File): Promise<void> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch('/analyze-vcf/pdf-report', {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });
  if (!response.ok) {
    const err = await parseJsonSafely(response);
    throw new Error(err.detail || 'Failed to generate Clinical PDF report.');
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `${file.name}_clinical_report.pdf`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export async function downloadFilteredVcf(
  file: File,
  passOnly: boolean = true,
  pathogenicOnly: boolean = false
): Promise<void> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(
    `/analyze-vcf/export-filtered?pass_only=${passOnly}&pathogenic_only=${pathogenicOnly}`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: formData,
    }
  );
  if (!response.ok) {
    const err = await parseJsonSafely(response);
    throw new Error(err.detail || 'Failed to export filtered VCF.');
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `${file.name.replace(/\.vcf(\.gz)?$/i, '')}_filtered.vcf`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export async function downloadVcfTextReport(file: File): Promise<void> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch('/analyze-vcf/report', {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });
  if (!response.ok) {
    const err = await parseJsonSafely(response);
    throw new Error(err.detail || 'Failed to generate plain-text report.');
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `${file.name}_report.txt`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export async function lookupCivicGene(symbol: string): Promise<CivicGeneInterpretation> {
  const response = await fetch(`/civic/gene/${encodeURIComponent(symbol.trim())}`, {
    headers: authHeaders(),
  });
  const data = await parseJsonSafely(response);
  if (!response.ok) {
    throw new Error(data.detail || `Gene '${symbol}' not found in CIViC.`);
  }
  return data as CivicGeneInterpretation;
}

export async function fetchAuditLogs(): Promise<AuditLogItem[]> {
  const response = await fetch('/audit/logs', { headers: authHeaders() });
  const data = await parseJsonSafely(response);
  if (!response.ok) return [];
  return (data.logs || []) as AuditLogItem[];
}
