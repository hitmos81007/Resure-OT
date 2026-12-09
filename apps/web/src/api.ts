export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://localhost:8000";

export interface ReadinessResponse {
  status: string;
  timestamp: string;
  checks: Record<string, Record<string, unknown>>;
}

export interface CapabilitiesResponse {
  sprint: string;
  environment: string;
  notice: string;
  capabilities: {
    simbench_pandapower_solve: {
      available: boolean;
      model_id: string;
      scenarios: string[];
    };
    artifact_integrity_ed25519: {
      available: boolean;
      execution: boolean;
      max_upload_bytes: number;
      key_provenance: string;
    };
    openplc_v4_hosted_execution: {
      available: boolean;
      status: string;
      local_verification: string;
    };
    supabase_auth_vault: {
      available: boolean;
      status: string;
    };
  };
  timestamp: string;
}

export interface ModelScenario {
  id: string;
  label: string;
  description: string;
}

export interface ModelInfo {
  model_id: string;
  dataset_name: string;
  simbench_version: string;
  pandapower_version: string;
  buses: number;
  lines: number;
  loads: number;
  sgens: number;
  ext_grids: number;
  switches: number;
  profile_keys: string[];
  model_hash: string;
  scenarios: ModelScenario[];
}

export interface BusResult {
  bus_id: number;
  name: string;
  vn_kv: number;
  vm_pu: number;
  va_degree: number;
}

export interface LineResult {
  line_id: number;
  name: string;
  from_bus: number;
  to_bus: number;
  loading_percent: number;
  p_from_mw: number;
}

export interface SolveResult {
  model_id: string;
  scenario: string;
  applied_profile_step: number | null;
  load_scale_pct: number;
  sgen_scale_pct: number;
  simbench_version: string;
  pandapower_version: string;
  converged: boolean;
  summary: {
    vm_pu_min: number;
    vm_pu_max: number;
    line_loading_max_pct: number;
    total_load_p_mw: number;
    total_sgen_p_mw: number;
    ext_grid_p_mw: number;
    ext_grid_q_mvar: number;
  };
  buses: BusResult[];
  lines: LineResult[];
  limitations: string[];
  result_hash: string;
}

export interface DemoCatalog {
  trusted_keys: Array<{
    key_id: string;
    public_key_b64: string;
    purpose: string;
    provenance: string;
    revoked: boolean;
  }>;
  public_key_pem: string;
  sample_artifact: {
    filename: string;
    download_path: string;
    sha256: string;
    byte_size: number;
    manifest: Record<string, unknown>;
    signature_b64: string;
    key_id: string;
    execution_note: string;
  };
}

export interface IntegrityResult {
  decision: "PASS_DEFINED_CHECKS" | "REJECT";
  execution_performed: boolean;
  observed_sha256: string;
  expected_sha256: string;
  digest_match: boolean;
  signature_valid: boolean;
  signature_message: string;
  key_id: string;
  archive_safety: {
    safe: boolean;
    entry_count: number;
    total_expanded_bytes: number;
    entries: string[];
    errors: string[];
  };
  findings: Array<{ check_id: string; severity: string; message: string }>;
  note: string;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE_URL}${path}`, init);
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const errBody = (await resp.json()) as { message?: string; detail?: string };
      msg = errBody.message || errBody.detail || msg;
    } catch {
      // ignore JSON parse errors
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  getReadiness: () => fetchJson<ReadinessResponse>("/health/ready"),
  getCapabilities: () => fetchJson<CapabilitiesResponse>("/api/v1/capabilities"),
  getModels: () => fetchJson<{ models: ModelInfo[] }>("/api/v1/models"),
  solveModel: (
    modelId: string,
    payload: { scenario: string; load_scale_pct: number; sgen_scale_pct: number }
  ) =>
    fetchJson<SolveResult>(`/api/v1/models/${encodeURIComponent(modelId)}/solve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getDemoCatalog: () => fetchJson<DemoCatalog>("/api/v1/demo/catalog"),
  verifyIntegrity: (formData: FormData) =>
    fetchJson<IntegrityResult>("/api/v1/demo/integrity", {
      method: "POST",
      body: formData,
    }),
};
