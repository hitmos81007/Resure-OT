export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://localhost:8000";

export interface ReadinessResponse {
  status: string;
  api_status: string;
  recovery_readiness: string;
  timestamp: string;
  checks: Record<string, Record<string, unknown>>;
}

export interface CapabilitiesResponse {
  sprint: string;
  environment: string;
  demo_enabled: boolean;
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
  model_fingerprint: string;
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
  applied_load_profiles_count: number;
  applied_sgen_profiles_count: number;
  load_scale_pct: number;
  sgen_scale_pct: number;
  simbench_version: string;
  pandapower_version: string;
  converged: boolean;
  decision: string;
  error?: string;
  summary: {
    vm_pu_min: number;
    vm_pu_max: number;
    line_loading_max_pct: number;
    total_load_p_mw: number;
    total_sgen_p_mw: number;
    ext_grid_p_mw: number;
    ext_grid_q_mvar: number;
  } | null;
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

async function fetchJson<T>(
  path: string,
  init?: RequestInit & { timeoutMs?: number; retries?: number }
): Promise<T> {
  const timeoutMs = init?.timeoutMs ?? 15000;
  const maxRetries = init?.retries ?? 0;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    const controller = new AbortController();
    const externalSignal = init?.signal;

    const onExternalAbort = () => controller.abort(externalSignal?.reason);
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort(externalSignal.reason);
      } else {
        externalSignal.addEventListener("abort", onExternalAbort, { once: true });
      }
    }

    let timedOut = false;
    const timer = window.setTimeout(() => {
      timedOut = true;
      controller.abort(new Error(`Request timed out after ${timeoutMs}ms`));
    }, timeoutMs);

    try {
      const resp = await fetch(`${API_BASE_URL}${path}`, {
        ...init,
        signal: controller.signal,
      });
      if (!resp.ok) {
        let msg = `HTTP ${resp.status}`;
        try {
          const errBody = (await resp.json()) as { message?: string; detail?: string };
          msg = errBody.message || errBody.detail || msg;
        } catch {
          // ignore JSON parse errors
        }
        if (resp.status === 503 && attempt < maxRetries) {
          await new Promise((r) => window.setTimeout(r, 1500));
          continue;
        }
        throw new Error(msg);
      }
      return (await resp.json()) as T;
    } catch (err) {
      if (externalSignal?.aborted) {
        throw err;
      }
      if (attempt < maxRetries) {
        await new Promise((r) => window.setTimeout(r, 1500));
        continue;
      }
      if (timedOut) {
        throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s`);
      }
      throw err;
    } finally {
      window.clearTimeout(timer);
      if (externalSignal) {
        externalSignal.removeEventListener("abort", onExternalAbort);
      }
    }
  }
  throw new Error("Unreachable");
}

export interface TestbedStatus {
  sprint: string;
  plc_program: {
    name: string;
    language: string;
    target_board: string;
    compiler: string;
    st_source_exists: boolean;
    st_sha256: string | null;
    io_contract: {
      inputs: Array<{ address: string; name: string; type: string; unit: string }>;
      outputs: Array<{ address: string; name: string; type: string; unit: string }>;
    };
  };
  runtime_isolation: {
    operational_network: string;
    sandbox_network: string;
    public_exposure: boolean;
  };
  hosted_execution_available: boolean;
}

export const api = {
  getReadiness: (signal?: AbortSignal) =>
    fetchJson<ReadinessResponse>("/health/ready", { signal, timeoutMs: 15000 }),
  getCapabilities: (signal?: AbortSignal) =>
    fetchJson<CapabilitiesResponse>("/api/v1/capabilities", { signal, timeoutMs: 15000 }),
  getModels: (signal?: AbortSignal) =>
    fetchJson<{ models: ModelInfo[] }>("/api/v1/models", { signal, timeoutMs: 60000, retries: 1 }),
  solveModel: (
    modelId: string,
    payload: { scenario: string; load_scale_pct: number; sgen_scale_pct: number },
    signal?: AbortSignal
  ) =>
    fetchJson<SolveResult>(`/api/v1/models/${encodeURIComponent(modelId)}/solve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
      timeoutMs: 60000,
    }),
  getDemoCatalog: (signal?: AbortSignal) =>
    fetchJson<DemoCatalog>("/api/v1/demo/catalog", { signal, timeoutMs: 15000 }),
  verifyIntegrity: (formData: FormData, signal?: AbortSignal) =>
    fetchJson<IntegrityResult>("/api/v1/demo/integrity", {
      method: "POST",
      body: formData,
      signal,
      timeoutMs: 25000,
    }),
  getTestbedStatus: (signal?: AbortSignal) =>
    fetchJson<TestbedStatus>("/api/v1/testbed/status", { signal, timeoutMs: 15000 }),
  verifyReport: (
    payload: { report_payload: Record<string, unknown>; signature_b64: string; key_id: string },
    signal?: AbortSignal
  ) =>
    fetchJson<{ decision: string; signature_valid?: boolean; message: string }>("/api/v1/verify/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
      timeoutMs: 15000,
    }),
};
