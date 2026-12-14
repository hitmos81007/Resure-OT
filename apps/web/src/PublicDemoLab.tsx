import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Download,
  FileCheck2,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  API_BASE_URL,
  CapabilitiesResponse,
  DemoCatalog,
  IntegrityResult,
  ModelInfo,
  ReadinessResponse,
  SolveResult,
  TestbedStatus,
  api,
} from "./api";
import { NetworkTopology } from "./NetworkTopology";

type StatusTone = "verified" | "review" | "failed" | "muted";

function StatusPill({ tone, label }: { tone: StatusTone; label: string }) {
  const styles: Record<StatusTone, string> = {
    verified: "border-[#54D9BB]/40 bg-[#54D9BB]/10 text-[#54D9BB]",
    review: "border-[#E8B35A]/40 bg-[#E8B35A]/10 text-[#E8B35A]",
    failed: "border-[#FF7777]/40 bg-[#FF7777]/10 text-[#FF7777]",
    muted: "border-[#263547] bg-[#141F2E] text-[#94A3B8]",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${styles[tone]}`}
    >
      {tone === "verified" && <CheckCircle2 className="h-3.5 w-3.5" />}
      {tone === "review" && <AlertTriangle className="h-3.5 w-3.5" />}
      {tone === "failed" && <XCircle className="h-3.5 w-3.5" />}
      {label}
    </span>
  );
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

export function PublicDemoLab({ onBackToAuth }: { onBackToAuth: () => void }) {
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [catalog, setCatalog] = useState<DemoCatalog | null>(null);
  const [testbedStatus, setTestbedStatus] = useState<TestbedStatus | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [loadingInit, setLoadingInit] = useState<boolean>(true);
  const [loadingModel, setLoadingModel] = useState<boolean>(true);

  const initAbortRef = useRef<AbortController | null>(null);
  const solveAbortRef = useRef<AbortController | null>(null);
  const verifyAbortRef = useRef<AbortController | null>(null);

  const [scenario, setScenario] = useState<string>("baseline");
  const [loadScale, setLoadScale] = useState<number>(100);
  const [sgenScale, setSgenScale] = useState<number>(100);
  const [solving, setSolving] = useState<boolean>(false);
  const [solveError, setSolveError] = useState<string | null>(null);
  const [solveResult, setSolveResult] = useState<SolveResult | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [keyIdOverride, setKeyIdOverride] = useState<string>("");
  const [verifying, setVerifying] = useState<boolean>(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [integrityResult, setIntegrityResult] = useState<IntegrityResult | null>(null);

  async function loadInitial() {
    initAbortRef.current?.abort();
    const controller = new AbortController();
    initAbortRef.current = controller;

    setLoadingInit(true);
    setLoadingModel(true);
    setApiError(null);

    try {
      const [readyRes, capRes] = await Promise.all([
        api.getReadiness(controller.signal),
        api.getCapabilities(controller.signal),
      ]);
      setReadiness(readyRes);
      setCapabilities(capRes);
      api.getTestbedStatus(controller.signal).then(setTestbedStatus).catch(() => null);

      if (capRes.demo_enabled) {
        api
          .getDemoCatalog(controller.signal)
          .then((cat) => {
            setCatalog(cat);
            setKeyIdOverride(cat.sample_artifact.key_id);
          })
          .catch(() => null);
      }
    } catch (err) {
      if (!isAbortError(err)) {
        setApiError(err instanceof Error ? err.message : "Unable to reach backend API.");
      }
      setLoadingInit(false);
      setLoadingModel(false);
      return;
    } finally {
      if (initAbortRef.current === controller) setLoadingInit(false);
    }

    try {
      const modelsRes = await api.getModels(controller.signal);
      setModel(modelsRes.models[0] ?? null);
      const updatedReady = await api.getReadiness(controller.signal);
      setReadiness(updatedReady);
    } catch {
      // handled by status
    } finally {
      if (initAbortRef.current === controller) setLoadingModel(false);
    }
  }

  useEffect(() => {
    void loadInitial();
    return () => {
      initAbortRef.current?.abort();
      solveAbortRef.current?.abort();
      verifyAbortRef.current?.abort();
    };
  }, []);

  async function handleSolve(e: React.FormEvent) {
    e.preventDefault();
    if (!model) return;
    solveAbortRef.current?.abort();
    const controller = new AbortController();
    solveAbortRef.current = controller;
    setSolveResult(null);
    setSolveError(null);
    setSolving(true);
    try {
      const res = await api.solveModel(
        model.model_id,
        { scenario, load_scale_pct: loadScale, sgen_scale_pct: sgenScale },
        controller.signal
      );
      setSolveResult(res);
    } catch (err) {
      if (!isAbortError(err)) setSolveError(err instanceof Error ? err.message : "Power flow solve failed.");
    } finally {
      if (solveAbortRef.current === controller) setSolving(false);
    }
  }

  async function handleVerifyIntegrity(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    verifyAbortRef.current?.abort();
    const controller = new AbortController();
    verifyAbortRef.current = controller;
    setIntegrityResult(null);
    setVerifyError(null);
    setVerifying(true);
    try {
      const fd = new FormData();
      fd.append("file", selectedFile);
      if (catalog) {
        fd.append("manifest_json", JSON.stringify(catalog.sample_artifact.manifest));
        fd.append("signature_b64", catalog.sample_artifact.signature_b64);
      }
      if (keyIdOverride.trim()) fd.append("key_id", keyIdOverride.trim());
      const res = await api.verifyIntegrity(fd, controller.signal);
      setIntegrityResult(res);
    } catch (err) {
      if (!isAbortError(err)) setVerifyError(err instanceof Error ? err.message : "Integrity check failed.");
    } finally {
      if (verifyAbortRef.current === controller) setVerifying(false);
    }
  }

  async function handleOneClickSampleVerify(tamper: boolean) {
    if (!catalog) return;
    setVerifying(true);
    setVerifyError(null);
    setIntegrityResult(null);
    try {
      const resp = await fetch(`${API_BASE_URL}${catalog.sample_artifact.download_path}`);
      if (!resp.ok) throw new Error(`Sample fetch failed (HTTP ${resp.status})`);
      const buf = new Uint8Array(await resp.arrayBuffer());
      if (tamper && buf.length > 0) {
        buf[buf.length - 1] = buf[buf.length - 1] ^ 0xff;
      }
      const fd = new FormData();
      fd.append(
        "file",
        new Blob([buf], { type: "application/zip" }),
        tamper ? "tampered-sample.zip" : catalog.sample_artifact.filename
      );
      fd.append("manifest_json", JSON.stringify(catalog.sample_artifact.manifest));
      fd.append("signature_b64", catalog.sample_artifact.signature_b64);
      if (catalog.sample_artifact.key_id) {
        fd.append("key_id", catalog.sample_artifact.key_id);
      }
      const res = await api.verifyIntegrity(fd);
      setIntegrityResult(res);
    } catch (err) {
      setVerifyError(err instanceof Error ? err.message : "Sample verification failed.");
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0]">
      <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-2 text-center text-xs text-[#94A3B8]">
        Public Laboratory Demo — Controlled benchmark environment, isolated from private organization vaults.
      </div>

      <header className="border-b border-[#263547] bg-[#0B111B]/95">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={onBackToAuth}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#263547] bg-[#141F2E] px-3 py-1.5 text-xs text-[#E2E8F0] hover:border-[#54D9BB]/50"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Sign In
            </button>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#54D9BB]" />
              <span className="text-base font-semibold">ReSure-OT Public Laboratory</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {loadingInit ? (
              <StatusPill tone="muted" label="Probing API..." />
            ) : apiError ? (
              <StatusPill tone="failed" label="API Unavailable" />
            ) : loadingModel || readiness?.api_status === "initializing" ? (
              <StatusPill tone="review" label="Initializing Model..." />
            ) : (
              <StatusPill tone="verified" label="API Connected" />
            )}
            <button
              type="button"
              onClick={() => void loadInitial()}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#263547] bg-[#141F2E] px-3 py-1.5 text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        {apiError && (
          <div className="rounded-lg border border-[#FF7777]/40 bg-[#FF7777]/10 p-4 text-sm text-[#FF7777]">
            <strong>Backend unreachable ({API_BASE_URL}):</strong> {apiError}
          </div>
        )}

        <section className="grid gap-4 md:grid-cols-4">
          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between text-xs text-[#94A3B8]">
              <span>SimBench + pandapower</span>
              <Activity className="h-4 w-4 text-[#54D9BB]" />
            </div>
            <div className="mt-2">
              <StatusPill
                tone={capabilities?.capabilities.simbench_pandapower_solve.available ? "verified" : "failed"}
                label={capabilities?.capabilities.simbench_pandapower_solve.available ? "Available" : "Unavailable"}
              />
            </div>
            <p className="mt-2 font-mono text-xs text-[#94A3B8]">
              {model ? `${model.model_id} (${model.buses} buses)` : "Initializing..."}
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between text-xs text-[#94A3B8]">
              <span>Ed25519 + SHA-256</span>
              <FileCheck2 className="h-4 w-4 text-[#54D9BB]" />
            </div>
            <div className="mt-2">
              <StatusPill tone="verified" label="Non-Executing Verifier" />
            </div>
            <p className="mt-2 font-mono text-xs text-[#94A3B8]">
              Key: {catalog?.sample_artifact.key_id ?? "—"}
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between text-xs text-[#94A3B8]">
              <span>Hosted OpenPLC Sandbox</span>
              <Cpu className="h-4 w-4 text-[#E8B35A]" />
            </div>
            <div className="mt-2">
              <StatusPill
                tone={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "verified" : "review"}
                label={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "Connected" : "Private Host Required"}
              />
            </div>
            <p className="mt-2 text-xs text-[#94A3B8]">
              Public uploads are inspection-only; dynamic execution requires isolated private runtime.
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between text-xs text-[#94A3B8]">
              <span>Organization Vault</span>
              <Lock className="h-4 w-4 text-[#54D9BB]" />
            </div>
            <div className="mt-2">
              <StatusPill
                tone={capabilities?.capabilities.supabase_auth_vault.available ? "verified" : "muted"}
                label={capabilities?.capabilities.supabase_auth_vault.available ? "Active (Sign In)" : "Not Configured"}
              />
            </div>
          </div>
        </section>

        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
            <h2 className="text-base font-semibold">Benchmark Power Flow (SimBench + pandapower)</h2>
            <form onSubmit={(e) => void handleSolve(e)} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3 text-xs">
                <label className="block">
                  <span className="text-[#94A3B8]">Scenario</span>
                  <select
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value)}
                    className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5 text-xs"
                  >
                    {(model?.scenarios ?? [{ id: "baseline", label: "SimBench Base Snapshot" }]).map((sc) => (
                      <option key={sc.id} value={sc.id}>
                        {sc.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="text-[#94A3B8]">Load ({loadScale}%)</span>
                  <input
                    type="range"
                    min={50}
                    max={150}
                    step={5}
                    value={loadScale}
                    onChange={(e) => setLoadScale(Number(e.target.value))}
                    className="mt-2 w-full accent-[#54D9BB]"
                  />
                </label>
                <label className="block">
                  <span className="text-[#94A3B8]">PV / sgen ({sgenScale}%)</span>
                  <input
                    type="range"
                    min={0}
                    max={150}
                    step={5}
                    value={sgenScale}
                    onChange={(e) => setSgenScale(Number(e.target.value))}
                    className="mt-2 w-full accent-[#54D9BB]"
                  />
                </label>
              </div>
              <button
                type="submit"
                disabled={solving || !model}
                className="inline-flex items-center gap-2 rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B] disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {solving ? "Solving..." : "Run Power Flow"}
              </button>
            </form>

            {solveError && <div className="text-xs text-[#FF7777]">{solveError}</div>}

            {solveResult?.summary && (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2 text-xs font-mono">
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2">
                    V: {solveResult.summary.vm_pu_min}–{solveResult.summary.vm_pu_max} pu
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2">
                    Load: {solveResult.summary.line_loading_max_pct}%
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2">
                    Ext P: {solveResult.summary.ext_grid_p_mw} MW
                  </div>
                </div>
                <div className="h-44 rounded border border-[#263547] bg-[#0B111B] p-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={solveResult.buses}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#263547" />
                      <XAxis dataKey="bus_id" stroke="#94A3B8" fontSize={10} />
                      <YAxis domain={[0.9, 1.1]} stroke="#94A3B8" fontSize={10} />
                      <Tooltip contentStyle={{ backgroundColor: "#141F2E", borderColor: "#263547" }} />
                      <Bar dataKey="vm_pu" fill="#54D9BB" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <NetworkTopology buses={solveResult.buses} lines={solveResult.lines} />
              </div>
            )}
          </section>

          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
            <h2 className="text-base font-semibold">Non-Executing Artifact Integrity Verifier</h2>
            {catalog && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                  <span className="font-mono text-[#94A3B8]">{catalog.sample_artifact.filename}</span>
                  <a
                    href={`${API_BASE_URL}${catalog.sample_artifact.download_path}`}
                    className="inline-flex items-center gap-1 text-[#54D9BB]"
                  >
                    <Download className="h-3.5 w-3.5" /> Download Sample ZIP
                  </a>
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  <button
                    type="button"
                    disabled={verifying}
                    onClick={() => void handleOneClickSampleVerify(false)}
                    className="rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 px-3 py-1.5 font-medium text-[#54D9BB] hover:bg-[#54D9BB]/20 disabled:opacity-50"
                  >
                    Verify Approved Sample
                  </button>
                  <button
                    type="button"
                    disabled={verifying}
                    onClick={() => void handleOneClickSampleVerify(true)}
                    className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 px-3 py-1.5 font-medium text-[#FF7777] hover:bg-[#FF7777]/20 disabled:opacity-50"
                  >
                    Test Tampered Rejection
                  </button>
                </div>
              </div>
            )}
            <form onSubmit={(e) => void handleVerifyIntegrity(e)} className="space-y-3 text-xs">
              <input
                type="file"
                accept=".zip"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                className="w-full rounded border border-[#263547] bg-[#0B111B] p-2"
              />
              <input
                type="text"
                value={keyIdOverride}
                onChange={(e) => setKeyIdOverride(e.target.value)}
                placeholder="Key ID"
                className="w-full rounded border border-[#263547] bg-[#0B111B] p-2 font-mono"
              />
              <button
                type="submit"
                disabled={verifying || !selectedFile}
                className="inline-flex items-center gap-2 rounded-md bg-[#54D9BB] px-4 py-2 font-semibold text-[#0B111B] disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5" />
                {verifying ? "Verifying..." : "Verify SHA-256 & Ed25519"}
              </button>
            </form>
            {verifyError && <div className="text-xs text-[#FF7777]">{verifyError}</div>}
            {integrityResult && (
              <div className="space-y-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                <StatusPill
                  tone={integrityResult.decision === "PASS_DEFINED_CHECKS" ? "verified" : "failed"}
                  label={integrityResult.decision}
                />
                <div className="font-mono text-[11px] text-[#94A3B8]">
                  SHA-256: {integrityResult.observed_sha256}
                </div>
                {integrityResult.findings.map((f, i) => (
                  <div key={i} className="flex items-center gap-1.5 text-[#FF7777]">
                    <ShieldAlert className="h-3.5 w-3.5" /> {f.check_id}: {f.message}
                  </div>
                ))}
              </div>
            )}
            {testbedStatus && (
              <div className="rounded border border-[#263547] bg-[#0B111B] p-3 text-xs text-[#94A3B8]">
                <div className="font-semibold text-[#E2E8F0]">Registered Lab Program: {testbedStatus.plc_program.name}</div>
                <div className="font-mono text-[11px]">ST SHA-256: {testbedStatus.plc_program.st_sha256 ?? "—"}</div>
              </div>
            )}
          </section>
        </div>

        <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">
              Recorded Local OpenPLC + SimBench Laboratory Evidence
            </h2>
            <StatusPill
              tone={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "verified" : "review"}
              label={
                capabilities?.capabilities.openplc_v4_hosted_execution.available
                  ? "Hosted Runner Connected"
                  : "Recorded Local Evidence (Hosted OpenPLC Unavailable)"
              }
            />
          </div>
          <p className="text-xs text-[#94A3B8]">
            {capabilities?.capabilities.openplc_v4_hosted_execution.available
              ? "Live OpenPLC v4 sandbox runner is connected."
              : "Hosted cloud OpenPLC execution is currently unprovisioned (returns INCONCLUSIVE for live runs). Below are verified outcomes recorded in the isolated local Docker OpenPLC v4.4.0 + SimBench laboratory."}
          </p>
          <div className="grid gap-3 md:grid-cols-2 text-xs">
            <div className="rounded border border-[#54D9BB]/30 bg-[#0B111B] p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#E2E8F0]">Safe Closed-Loop Recovery Run</span>
                <StatusPill tone="verified" label="RECOMMENDED" />
              </div>
              <div className="font-mono text-[11px] text-[#94A3B8]">
                Scenarios: normal_profile, peak_profile, reduced_generation · Policy: [0.94, 1.06] pu, &le; 85% loading
              </div>
              <div className="text-[#94A3B8]">
                Verified Ed25519-signed assurance report with advancing PLC heartbeat and Modbus TCP round-trips.
              </div>
            </div>
            <div className="rounded border border-[#FF7777]/30 bg-[#0B111B] p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#E2E8F0]">450% Overload Stress &amp; Oscillation Run</span>
                <StatusPill tone="failed" label="REJECTED" />
              </div>
              <div className="font-mono text-[11px] text-[#FF7777]">
                Findings: POL-VOLT-01, POL-THERM-01, POL-OSC-01
              </div>
              <div className="text-[#94A3B8]">
                Policy engine caught transient undervoltage/thermal violations and repeated switching before restoration.
              </div>
            </div>
          </div>
          <div className="text-[11px] text-[#94A3B8]">
            Laboratory Limitations: Steady-state AC power flow (SimBench 1-LV-rural1--0-sw) and OpenPLC v4.4.0 sandbox only; does not certify production grid protection or universal PLC hardware compatibility. Human approval is always required.
          </div>
        </section>
      </main>
    </div>
  );
}
