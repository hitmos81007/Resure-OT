import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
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
import { VaultPanel } from "./VaultPanel";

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

export function App() {
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [catalog, setCatalog] = useState<DemoCatalog | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [loadingInit, setLoadingInit] = useState<boolean>(true);
  const [loadingModel, setLoadingModel] = useState<boolean>(true);
  const [modelError, setModelError] = useState<string | null>(null);
  const [testbedStatus, setTestbedStatus] = useState<TestbedStatus | null>(null);
  const [activeTab, setActiveTab] = useState<"lab" | "vault">("lab");

  const initAbortRef = useRef<AbortController | null>(null);
  const solveAbortRef = useRef<AbortController | null>(null);
  const verifyAbortRef = useRef<AbortController | null>(null);

  // SimBench / pandapower solver state
  const [scenario, setScenario] = useState<string>("baseline");
  const [loadScale, setLoadScale] = useState<number>(100);
  const [sgenScale, setSgenScale] = useState<number>(100);
  const [solving, setSolving] = useState<boolean>(false);
  const [solveError, setSolveError] = useState<string | null>(null);
  const [solveResult, setSolveResult] = useState<SolveResult | null>(null);

  // Integrity verification state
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
    setModelError(null);
    setReadiness(null);
    setCapabilities(null);

    // 1. Load capabilities & readiness independently so a cold-starting model never marks API unavailable
    try {
      const [readyRes, capRes] = await Promise.all([
        api.getReadiness(controller.signal),
        api.getCapabilities(controller.signal),
      ]);
      setReadiness(readyRes);
      setCapabilities(capRes);

      api
        .getTestbedStatus(controller.signal)
        .then((tb) => setTestbedStatus(tb))
        .catch(() => setTestbedStatus(null));

      if (capRes.demo_enabled) {
        api
          .getDemoCatalog(controller.signal)
          .then((catRes) => {
            setCatalog(catRes);
            setKeyIdOverride(catRes.sample_artifact.key_id);
          })
          .catch((err) => {
            if (!isAbortError(err)) {
              setVerifyError(err instanceof Error ? err.message : "Failed to load demo catalog.");
            }
          });
      } else {
        setCatalog(null);
      }
    } catch (err) {
      if (!isAbortError(err)) {
        setApiError(err instanceof Error ? err.message : "Unable to reach backend API.");
      }
      if (initAbortRef.current === controller) {
        setLoadingInit(false);
        setLoadingModel(false);
      }
      return;
    } finally {
      if (initAbortRef.current === controller) {
        setLoadingInit(false);
      }
    }

    // 2. Load SimBench model metadata (60s timeout + bounded retry for cold-start)
    try {
      const modelsRes = await api.getModels(controller.signal);
      setModel(modelsRes.models[0] ?? null);
      const updatedReady = await api.getReadiness(controller.signal);
      setReadiness(updatedReady);
    } catch (err) {
      if (!isAbortError(err)) {
        setModelError(err instanceof Error ? err.message : "SimBench model failed to initialize.");
      }
    } finally {
      if (initAbortRef.current === controller) {
        setLoadingModel(false);
      }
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

    // Clear previous result immediately so stale output never represents a pending or failed run
    setSolveResult(null);
    setSolveError(null);
    setSolving(true);

    try {
      const res = await api.solveModel(
        model.model_id,
        {
          scenario,
          load_scale_pct: loadScale,
          sgen_scale_pct: sgenScale,
        },
        controller.signal
      );
      setSolveResult(res);
    } catch (err) {
      if (!isAbortError(err)) {
        setSolveError(err instanceof Error ? err.message : "Power flow solve failed.");
      }
    } finally {
      if (solveAbortRef.current === controller) {
        setSolving(false);
      }
    }
  }

  async function handleVerifyIntegrity(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) {
      setVerifyError("Select a ZIP artifact to verify (never executed on server).");
      return;
    }

    verifyAbortRef.current?.abort();
    const controller = new AbortController();
    verifyAbortRef.current = controller;

    // Clear previous result immediately so stale output never represents a pending or failed check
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
      if (keyIdOverride.trim()) {
        fd.append("key_id", keyIdOverride.trim());
      }
      const res = await api.verifyIntegrity(fd, controller.signal);
      setIntegrityResult(res);
    } catch (err) {
      if (!isAbortError(err)) {
        setVerifyError(err instanceof Error ? err.message : "Integrity verification failed.");
      }
    } finally {
      if (verifyAbortRef.current === controller) {
        setVerifying(false);
      }
    }
  }

  return (
    <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0]">
      {/* Persistent Notice Banner */}
      <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-2 text-center text-xs text-[#94A3B8]">
        Controlled benchmark lab — not connected to a production grid.
      </div>

      {/* Header */}
      <header className="border-b border-[#263547] bg-[#0B111B]/95">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#263547] bg-[#141F2E] text-[#54D9BB]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-semibold tracking-tight">ReSure-OT</h1>
                <StatusPill tone="muted" label="Sprint S0.1 Foundation" />
              </div>
              <p className="text-xs text-[#94A3B8]">
                Industrial Cyber-Physical Recovery Assurance Platform — Don&apos;t just restore. Restore with confidence.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {loadingInit ? (
              <StatusPill tone="muted" label="Probing API..." />
            ) : apiError ? (
              <StatusPill tone="failed" label="API Unavailable" />
            ) : loadingModel || readiness?.api_status === "initializing" ? (
              <StatusPill tone="review" label="Initializing Model..." />
            ) : readiness?.api_status === "ready" ? (
              <StatusPill tone="verified" label="API Connected (Partial Foundation)" />
            ) : (
              <StatusPill tone="review" label="API Degraded" />
            )}
            <button
              type="button"
              onClick={() => void loadInitial()}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#263547] bg-[#141F2E] px-3 py-1.5 text-xs font-medium text-[#E2E8F0] hover:border-[#54D9BB]/50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Status
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        <div className="flex items-center gap-2 border-b border-[#263547] pb-3">
          <button
            type="button"
            onClick={() => setActiveTab("lab")}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              activeTab === "lab"
                ? "bg-[#54D9BB] text-[#0B111B]"
                : "border border-[#263547] bg-[#141F2E] text-[#94A3B8]"
            }`}
          >
            Public Benchmark &amp; Integrity Lab
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("vault")}
            className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
              activeTab === "vault"
                ? "bg-[#54D9BB] text-[#0B111B]"
                : "border border-[#263547] bg-[#141F2E] text-[#94A3B8]"
            }`}
          >
            Authenticated Recovery Vault (S2)
          </button>
        </div>

        {activeTab === "vault" ? (
          <VaultPanel />
        ) : (
          <>
        {apiError && (
          <div className="rounded-lg border border-[#FF7777]/40 bg-[#FF7777]/10 p-4 text-sm text-[#FF7777]">
            <strong>Backend unreachable ({API_BASE_URL}):</strong> {apiError}
          </div>
        )}

        {!apiError && (loadingModel || readiness?.api_status === "initializing") && (
          <div className="rounded-lg border border-[#E8B35A]/40 bg-[#E8B35A]/10 p-3 text-xs text-[#E8B35A]">
            <strong>Backend API online:</strong> SimBench distribution model (
            <span className="font-mono">1-LV-rural1--0-sw</span>) is initializing on cold start. Cryptographic
            verification is ready immediately.
          </div>
        )}

        {!apiError && modelError && (
          <div className="rounded-lg border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
            <strong>Model initialization notice:</strong> {modelError}
          </div>
        )}

        {/* Truthful Capability & Readiness Matrix */}
        <section className="grid gap-4 md:grid-cols-4">
          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[#94A3B8]">SimBench + pandapower</span>
              <Activity className="h-4 w-4 text-[#54D9BB]" />
            </div>
            <div className="mt-2">
              {capabilities?.capabilities.simbench_pandapower_solve.available ? (
                <StatusPill tone="verified" label="Available" />
              ) : (
                <StatusPill tone="failed" label="Unavailable" />
              )}
            </div>
            <p className="mt-2 font-mono text-xs text-[#94A3B8]">
              {model ? `${model.model_id} (${model.buses} buses, ${model.lines} lines)` : "Loading model..."}
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[#94A3B8]">Ed25519 + SHA-256</span>
              <FileCheck2 className="h-4 w-4 text-[#54D9BB]" />
            </div>
            <div className="mt-2">
              {capabilities?.capabilities.artifact_integrity_ed25519.available ? (
                <StatusPill tone="verified" label="Available (Non-Executing)" />
              ) : (
                <StatusPill tone="review" label="Demo Disabled" />
              )}
            </div>
            <p className="mt-2 font-mono text-xs text-[#94A3B8]">
              Key: {catalog?.sample_artifact.key_id ?? "—"} (
              {capabilities?.capabilities.artifact_integrity_ed25519.key_provenance ?? "—"})
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[#94A3B8]">OpenPLC Runtime v4</span>
              <Cpu className="h-4 w-4 text-[#E8B35A]" />
            </div>
            <div className="mt-2">
              <StatusPill tone="review" label="Local Verified / Planned S1" />
            </div>
            <p className="mt-2 text-xs text-[#94A3B8]">
              Docker v4.4.0 verified locally; hosted private runtime &amp; Modbus loop scheduled for Sprint S1.
            </p>
          </div>

          <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[#94A3B8]">Supabase Auth &amp; Vault</span>
              <Lock className="h-4 w-4 text-[#94A3B8]" />
            </div>
            <div className="mt-2">
              <StatusPill tone="muted" label="Planned S2" />
            </div>
            <p className="mt-2 text-xs text-[#94A3B8]">
              Schema migration prepared in <code className="text-[#E2E8F0]">supabase/migrations/</code>.
            </p>
          </div>
        </section>

        {/* Main 2-column Workspace */}
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Left: SimBench + pandapower Solver */}
          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold">1. SimBench + pandapower Power Flow</h2>
                <p className="text-xs text-[#94A3B8]">
                  Runs actual steady-state AC load flow (<code className="text-[#E2E8F0]">pandapower.runpp</code>) on{" "}
                  <span className="font-mono text-[#E2E8F0]">1-LV-rural1--0-sw</span>.
                </p>
              </div>
              {solveResult && (
                <StatusPill
                  tone={solveResult.converged ? "verified" : "failed"}
                  label={solveResult.converged ? "Converged" : "Inconclusive"}
                />
              )}
            </div>

            <form onSubmit={(e) => void handleSolve(e)} className="mt-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <label className="block text-xs">
                  <span className="text-[#94A3B8]">Benchmark Scenario</span>
                  <select
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value)}
                    className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5 text-sm text-[#E2E8F0]"
                  >
                    {(model?.scenarios ?? [{ id: "baseline", label: "SimBench Base Snapshot" }]).map((sc) => (
                      <option key={sc.id} value={sc.id}>
                        {sc.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block text-xs">
                  <span className="text-[#94A3B8]">Load Scale ({loadScale}%)</span>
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

                <label className="block text-xs">
                  <span className="text-[#94A3B8]">PV / sgen Scale ({sgenScale}%)</span>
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
                className="inline-flex items-center gap-2 rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B] hover:bg-[#54D9BB]/90 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {solving ? "Solving Power Flow..." : "Run pandapower Calculation"}
              </button>
            </form>

            {solveError && (
              <div className="mt-4 rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
                {solveError}
              </div>
            )}

            {solveResult && solveResult.summary && (
              <div className="mt-5 space-y-4">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5">
                    <div className="text-[11px] text-[#94A3B8]">Voltage Min / Max</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {solveResult.summary.vm_pu_min} / {solveResult.summary.vm_pu_max} pu
                    </div>
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5">
                    <div className="text-[11px] text-[#94A3B8]">Max Line Loading</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {solveResult.summary.line_loading_max_pct}%
                    </div>
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5">
                    <div className="text-[11px] text-[#94A3B8]">Ext Grid P</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {solveResult.summary.ext_grid_p_mw} MW
                    </div>
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5">
                    <div className="text-[11px] text-[#94A3B8]">Total Load</div>
                    <div className="mt-1 font-mono text-sm font-semibold">
                      {solveResult.summary.total_load_p_mw} MW
                    </div>
                  </div>
                </div>

                <div className="h-52 w-full rounded border border-[#263547] bg-[#0B111B] p-3">
                  <div className="mb-1 text-xs text-[#94A3B8]">Bus Voltages (p.u.)</div>
                  <ResponsiveContainer width="100%" height="90%">
                    <BarChart data={solveResult.buses}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#263547" />
                      <XAxis dataKey="bus_id" stroke="#94A3B8" fontSize={11} />
                      <YAxis domain={[0.9, 1.1]} stroke="#94A3B8" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#141F2E",
                          borderColor: "#263547",
                          fontSize: "12px",
                        }}
                      />
                      <Bar dataKey="vm_pu" fill="#54D9BB" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5 font-mono text-[11px] text-[#94A3B8]">
                  result_hash: {solveResult.result_hash}
                </div>

                <div>
                  <div className="mb-1.5 text-xs font-medium text-[#94A3B8]">
                    Benchmark Topology (React Flow from actual pandapower buses &amp; lines)
                  </div>
                  <NetworkTopology buses={solveResult.buses} lines={solveResult.lines} />
                </div>
              </div>
            )}
          </section>

          {/* Right: Non-Executing Ed25519 + SHA-256 Integrity Check */}
          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold">2. Signed Artifact Integrity Verification</h2>
                <p className="text-xs text-[#94A3B8]">
                  Verifies exact SHA-256 digest, Ed25519 canonical manifest signature, and ZIP safety bounds.
                  Never executes uploaded bytes.
                </p>
              </div>
              {integrityResult && (
                <StatusPill
                  tone={integrityResult.decision === "PASS_DEFINED_CHECKS" ? "verified" : "failed"}
                  label={integrityResult.decision}
                />
              )}
            </div>

            {capabilities && !capabilities.demo_enabled ? (
              <div className="mt-4 rounded border border-[#E8B35A]/40 bg-[#E8B35A]/10 p-3 text-xs text-[#E8B35A]">
                Public demo integrity endpoints are disabled (`DEMO_ENABLED=false`).
              </div>
            ) : (
              <>
                {catalog && (
                  <div className="mt-4 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="font-medium text-[#E2E8F0]">
                          Vetted Lab Sample: <span className="font-mono">{catalog.sample_artifact.filename}</span>
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-[#94A3B8]">
                          SHA-256: {catalog.sample_artifact.sha256}
                        </div>
                      </div>
                      <a
                        href={`${API_BASE_URL}${catalog.sample_artifact.download_path}`}
                        className="inline-flex items-center gap-1.5 rounded border border-[#263547] bg-[#141F2E] px-3 py-1.5 text-xs font-medium text-[#54D9BB] hover:border-[#54D9BB]/50"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Download Sample ZIP
                      </a>
                    </div>
                  </div>
                )}

                <form onSubmit={(e) => void handleVerifyIntegrity(e)} className="mt-4 space-y-3">
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Upload ZIP Artifact (Max 10 MiB, bounded inspection only)</span>
                    <div className="mt-1 flex items-center gap-2">
                      <input
                        type="file"
                        accept=".zip"
                        onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                        className="w-full rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5 text-xs text-[#E2E8F0] file:mr-3 file:rounded file:border-0 file:bg-[#263547] file:px-2.5 file:py-1 file:text-xs file:text-[#E2E8F0]"
                      />
                    </div>
                  </label>

                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Trusted Signer Key ID</span>
                    <input
                      type="text"
                      value={keyIdOverride}
                      onChange={(e) => setKeyIdOverride(e.target.value)}
                      placeholder="resure-ot-lab-key-1"
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5 font-mono text-xs text-[#E2E8F0]"
                    />
                  </label>

                  <button
                    type="submit"
                    disabled={verifying || !selectedFile}
                    className="inline-flex items-center gap-2 rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B] hover:bg-[#54D9BB]/90 disabled:opacity-50"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    {verifying ? "Verifying..." : "Verify SHA-256 & Ed25519 Signature"}
                  </button>
                </form>
              </>
            )}

            {verifyError && (
              <div className="mt-4 rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
                {verifyError}
              </div>
            )}

            {integrityResult && (
              <div className="mt-5 space-y-3">
                <div className="grid grid-cols-3 gap-2">
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5 text-xs">
                    <div className="text-[#94A3B8]">SHA-256 Match</div>
                    <div className="mt-1">
                      <StatusPill
                        tone={integrityResult.digest_match ? "verified" : "failed"}
                        label={integrityResult.digest_match ? "Exact Match" : "Mismatch"}
                      />
                    </div>
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5 text-xs">
                    <div className="text-[#94A3B8]">Ed25519 Signature</div>
                    <div className="mt-1">
                      <StatusPill
                        tone={integrityResult.signature_valid ? "verified" : "failed"}
                        label={integrityResult.signature_valid ? "Valid" : "Invalid"}
                      />
                    </div>
                  </div>
                  <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5 text-xs">
                    <div className="text-[#94A3B8]">Archive Safety</div>
                    <div className="mt-1">
                      <StatusPill
                        tone={integrityResult.archive_safety.safe ? "verified" : "failed"}
                        label={integrityResult.archive_safety.safe ? "Safe" : "Rejected"}
                      />
                    </div>
                  </div>
                </div>

                <div className="rounded border border-[#263547] bg-[#0B111B] p-3 font-mono text-[11px] text-[#94A3B8] space-y-1">
                  <div>observed_sha256: {integrityResult.observed_sha256}</div>
                  <div>expected_sha256: {integrityResult.expected_sha256}</div>
                  <div>
                    entries ({integrityResult.archive_safety.entry_count}):{" "}
                    {integrityResult.archive_safety.entries.join(", ") || "none"}
                  </div>
                </div>

                {integrityResult.findings.length > 0 && (
                  <div className="space-y-1.5">
                    {integrityResult.findings.map((f, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-2 rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-2.5 text-xs text-[#FF7777]"
                      >
                        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                        <div>
                          <span className="font-mono font-semibold">{f.check_id}:</span> {f.message}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <p className="text-[11px] text-[#94A3B8]">{integrityResult.note}</p>
              </div>
            )}
          </section>
        </div>

        {/* Sprint S1 Industrial Testbed Metadata & I/O Contract */}
        {testbedStatus && (
          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold">3. Industrial Testbed &amp; OpenPLC v4 I/O Contract</h2>
                <p className="text-xs text-[#94A3B8]">
                  Genuine IEC 61131-3 ST program (<code className="text-[#E2E8F0]">{testbedStatus.plc_program.name}</code>)
                  compiled with {testbedStatus.plc_program.compiler}.
                </p>
              </div>
              <StatusPill
                tone={testbedStatus.hosted_execution_available ? "verified" : "review"}
                label={testbedStatus.hosted_execution_available ? "Hosted Runtime Active" : "Local Isolated Lab Only"}
              />
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-3 text-xs">
              <div className="rounded border border-[#263547] bg-[#0B111B] p-3 space-y-1">
                <div className="font-medium text-[#E2E8F0]">Program Artifact</div>
                <div className="text-[#94A3B8]">Target: {testbedStatus.plc_program.target_board}</div>
                <div className="text-[#94A3B8]">Language: {testbedStatus.plc_program.language}</div>
                <div className="font-mono text-[11px] text-[#94A3B8] break-all">
                  ST SHA-256: {testbedStatus.plc_program.st_sha256 ?? "unavailable"}
                </div>
              </div>

              <div className="rounded border border-[#263547] bg-[#0B111B] p-3 space-y-1">
                <div className="font-medium text-[#E2E8F0]">Modbus Inputs (%IW)</div>
                {testbedStatus.plc_program.io_contract.inputs.map((inp) => (
                  <div key={inp.address} className="font-mono text-[11px] text-[#94A3B8]">
                    {inp.address} {inp.name} ({inp.type}, {inp.unit})
                  </div>
                ))}
              </div>

              <div className="rounded border border-[#263547] bg-[#0B111B] p-3 space-y-1">
                <div className="font-medium text-[#E2E8F0]">Supervisory Outputs (%QX / %QW)</div>
                {testbedStatus.plc_program.io_contract.outputs.map((out) => (
                  <div key={out.address} className="font-mono text-[11px] text-[#94A3B8]">
                    {out.address} {out.name} ({out.type})
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
