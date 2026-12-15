import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Cpu,
  Download,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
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
import {
  AlertBanner,
  BrandLogo,
  LabBoundaryBanner,
  StatusBadge,
  SurfaceCard,
  btnPrimaryClass,
  btnSecondaryClass,
  inputClass,
  selectClass,
} from "./components/ui";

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
      const [capRes, readyRes] = await Promise.allSettled([
        api.getCapabilities(controller.signal),
        api.getReadiness(controller.signal),
      ]);
      if (initAbortRef.current !== controller) return;

      if (capRes.status === "fulfilled") {
        setCapabilities(capRes.value);
      } else if (!isAbortError(capRes.reason)) {
        setApiError(capRes.reason instanceof Error ? capRes.reason.message : "Backend unreachable.");
      }

      if (readyRes.status === "fulfilled") {
        setReadiness(readyRes.value);
      }
      setLoadingInit(false);

      const [modelsRes, catalogRes, tbRes] = await Promise.allSettled([
        api.getModels(controller.signal),
        api.getDemoCatalog(controller.signal),
        api.getTestbedStatus(controller.signal),
      ]);
      if (initAbortRef.current !== controller) return;

      if (modelsRes.status === "fulfilled") setModel(modelsRes.value.models[0] ?? null);
      if (catalogRes.status === "fulfilled") {
        setCatalog(catalogRes.value);
        setKeyIdOverride(catalogRes.value.sample_artifact.key_id);
      }
      if (tbRes.status === "fulfilled") setTestbedStatus(tbRes.value);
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
    <div className="min-h-screen bg-[#F5F7FA] text-[#0F172A] flex flex-col">
      <LabBoundaryBanner text="Public Laboratory Demo — Controlled benchmark environment, isolated from private organization vaults." />

      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 sm:px-6 py-3.5">
          <div className="flex items-center gap-3">
            <button type="button" onClick={onBackToAuth} className={btnSecondaryClass}>
              <ArrowLeft className="h-3.5 w-3.5" /> Back to Sign In
            </button>
            <BrandLogo subtitle="PUBLIC LABORATORY DEMO" />
          </div>
          <div className="flex items-center gap-2.5">
            {loadingInit ? (
              <StatusBadge tone="neutral" label="Connecting..." />
            ) : loadingModel ? (
              <StatusBadge tone="warning" label="Initializing Model..." />
            ) : readiness?.api_status === "READY" ? (
              <StatusBadge tone="success" label="Benchmark Ready" />
            ) : (
              <StatusBadge tone="warning" label={readiness?.api_status ?? "Unavailable"} />
            )}
            <button type="button" onClick={() => void loadInitial()} className={btnSecondaryClass}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl space-y-6 px-4 sm:px-6 py-6">
        {apiError && <AlertBanner tone="error">{apiError}</AlertBanner>}

        {/* Capability Summary */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SurfaceCard className="p-4 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-[#64748B]">
              <span>SimBench + pandapower</span>
              <Activity className="h-4 w-4 text-[#2563EB]" />
            </div>
            <StatusBadge
              tone={capabilities?.capabilities.simbench_pandapower_solve.available ? "success" : "warning"}
              label={capabilities?.capabilities.simbench_pandapower_solve.available ? "Available" : "Initializing"}
            />
            <div className="font-mono text-[11px] text-[#64748B]">
              {model ? `${model.model_id} (${model.buses} buses)` : "Initializing..."}
            </div>
          </SurfaceCard>

          <SurfaceCard className="p-4 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-[#64748B]">
              <span>Ed25519 + SHA-256</span>
              <ShieldCheck className="h-4 w-4 text-[#2563EB]" />
            </div>
            <StatusBadge tone="success" label="Non-Executing Verifier" />
            <div className="font-mono text-[11px] text-[#64748B]">
              Key: {catalog?.sample_artifact.key_id ?? "resure-ot-lab-key-1"}
            </div>
          </SurfaceCard>

          <SurfaceCard className="p-4 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-[#64748B]">
              <span>Hosted OpenPLC Sandbox</span>
              <Cpu className="h-4 w-4 text-[#D97706]" />
            </div>
            <StatusBadge
              tone={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "success" : "warning"}
              label={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "Connected" : "Private Host Required"}
            />
            <div className="text-[11px] text-[#64748B]">
              Public uploads are inspection-only; dynamic execution requires isolated private runtime.
            </div>
          </SurfaceCard>

          <SurfaceCard className="p-4 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-[#64748B]">
              <span>Organization Vault</span>
              <Lock className="h-4 w-4 text-[#2563EB]" />
            </div>
            <StatusBadge tone="info" label="Active (Sign In)" />
            <div className="text-[11px] text-[#64748B]">
              Sign in for multi-tenant backups, baselines, and approvals.
            </div>
          </SurfaceCard>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          {/* SimBench Power Flow */}
          <SurfaceCard className="p-5 space-y-4">
            <div>
              <h2 className="text-base font-semibold text-[#0F172A]">Benchmark Power Flow (SimBench + pandapower)</h2>
              <p className="mt-0.5 text-xs text-[#64748B]">
                Execute steady-state AC load flow across validated rural feeder scenarios.
              </p>
            </div>
            <form onSubmit={(e) => void handleSolve(e)} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-[#0F172A] mb-1">Scenario</label>
                <select value={scenario} onChange={(e) => setScenario(e.target.value)} className={selectClass}>
                  {(model?.scenarios ?? [{ id: "baseline", label: "Baseline", description: "" }]).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 text-xs">
                <label className="block">
                  <span className="font-medium text-[#0F172A]">Load ({loadScale}%)</span>
                  <input
                    type="range"
                    min={50}
                    max={150}
                    step={5}
                    value={loadScale}
                    onChange={(e) => setLoadScale(Number(e.target.value))}
                    className="mt-2 w-full accent-[#2563EB]"
                  />
                </label>
                <label className="block">
                  <span className="font-medium text-[#0F172A]">PV / sgen ({sgenScale}%)</span>
                  <input
                    type="range"
                    min={0}
                    max={150}
                    step={5}
                    value={sgenScale}
                    onChange={(e) => setSgenScale(Number(e.target.value))}
                    className="mt-2 w-full accent-[#2563EB]"
                  />
                </label>
              </div>
              <button type="submit" disabled={solving || !model} className={btnPrimaryClass}>
                <Play className="h-3.5 w-3.5" />
                {solving ? "Solving..." : "Run Power Flow"}
              </button>
            </form>

            {solveError && <AlertBanner tone="error">{solveError}</AlertBanner>}

            {solveResult?.summary && (
              <div className="space-y-3">
                <div className="grid grid-cols-3 gap-2 text-xs font-mono">
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[#0F172A]">
                    V: {solveResult.summary.vm_pu_min}–{solveResult.summary.vm_pu_max} pu
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[#0F172A]">
                    Load: {solveResult.summary.line_loading_max_pct}%
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[#0F172A]">
                    Ext P: {solveResult.summary.ext_grid_p_mw} MW
                  </div>
                </div>
                <div className="h-44 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={solveResult.buses}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="bus_id" stroke="#64748B" fontSize={10} />
                      <YAxis domain={[0.9, 1.1]} stroke="#64748B" fontSize={10} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#FFFFFF",
                          borderColor: "#E2E8F0",
                          color: "#0F172A",
                          fontSize: 11,
                        }}
                      />
                      <Bar dataKey="vm_pu" fill="#2563EB" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <NetworkTopology buses={solveResult.buses} lines={solveResult.lines} />
              </div>
            )}
          </SurfaceCard>

          {/* Non-Executing Artifact Integrity Verifier */}
          <SurfaceCard className="p-5 space-y-4">
            <div>
              <h2 className="text-base font-semibold text-[#0F172A]">Non-Executing Artifact Integrity Verifier</h2>
              <p className="mt-0.5 text-xs text-[#64748B]">
                Verify SHA-256 digests and Ed25519 manifest signatures without compiling or running uploaded archives.
              </p>
            </div>
            {catalog && (
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs">
                  <span className="font-mono text-[#475569]">{catalog.sample_artifact.filename}</span>
                  <a
                    href={`${API_BASE_URL}${catalog.sample_artifact.download_path}`}
                    className="inline-flex items-center gap-1 font-semibold text-[#2563EB] hover:underline"
                  >
                    <Download className="h-3.5 w-3.5" /> Download Sample ZIP
                  </a>
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  <button
                    type="button"
                    disabled={verifying}
                    onClick={() => void handleOneClickSampleVerify(false)}
                    className="rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-3 py-1.5 font-semibold text-[#047857] hover:bg-[#D1FAE5] disabled:opacity-50"
                  >
                    Verify Approved Sample
                  </button>
                  <button
                    type="button"
                    disabled={verifying}
                    onClick={() => void handleOneClickSampleVerify(true)}
                    className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-1.5 font-semibold text-[#B91C1C] hover:bg-[#FEE2E2] disabled:opacity-50"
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
                className="w-full rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-2 text-xs text-[#0F172A]"
              />
              <input
                type="text"
                value={keyIdOverride}
                onChange={(e) => setKeyIdOverride(e.target.value)}
                placeholder="Key ID"
                className={`${inputClass} font-mono text-xs`}
              />
              <button type="submit" disabled={verifying || !selectedFile} className={btnPrimaryClass}>
                <Upload className="h-3.5 w-3.5" />
                {verifying ? "Verifying..." : "Verify SHA-256 & Ed25519"}
              </button>
            </form>
            {verifyError && <AlertBanner tone="error">{verifyError}</AlertBanner>}
            {integrityResult && (
              <div className="space-y-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-xs">
                <StatusBadge
                  tone={integrityResult.decision === "PASS_DEFINED_CHECKS" ? "success" : "danger"}
                  label={integrityResult.decision}
                />
                <div className="font-mono text-[11px] text-[#64748B] break-all">
                  SHA-256: {integrityResult.observed_sha256}
                </div>
                {integrityResult.findings.map((f, i) => (
                  <div key={i} className="flex items-start gap-1.5 text-[#B91C1C]">
                    <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>
                      <span className="font-mono font-semibold">{f.check_id}:</span> {f.message}
                    </span>
                  </div>
                ))}
              </div>
            )}
            {testbedStatus && (
              <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs text-[#64748B]">
                <div className="font-semibold text-[#0F172A]">
                  Registered Lab Program: {testbedStatus.plc_program.name}
                </div>
                <div className="font-mono text-[11px] break-all">
                  ST SHA-256: {testbedStatus.plc_program.st_sha256 ?? "—"}
                </div>
              </div>
            )}
          </SurfaceCard>
        </div>

        {/* Recorded Local Evidence */}
        <SurfaceCard className="p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-[#0F172A]">
              Recorded Local OpenPLC + SimBench Laboratory Evidence
            </h2>
            <StatusBadge
              tone={capabilities?.capabilities.openplc_v4_hosted_execution.available ? "success" : "warning"}
              label={
                capabilities?.capabilities.openplc_v4_hosted_execution.available
                  ? "Hosted Runner Connected"
                  : "Recorded Local Evidence (Hosted OpenPLC Unavailable)"
              }
            />
          </div>
          <p className="text-xs text-[#64748B]">
            {capabilities?.capabilities.openplc_v4_hosted_execution.available
              ? "Live OpenPLC v4 sandbox runner is connected."
              : "Hosted cloud OpenPLC execution is currently unprovisioned (returns INCONCLUSIVE for live runs). Below are verified outcomes recorded in the isolated local Docker OpenPLC v4.4.0 + SimBench laboratory."}
          </p>
          <div className="grid gap-3 md:grid-cols-2 text-xs">
            <div className="rounded-lg border border-[#A7F3D0] bg-[#ECFDF5]/60 p-3.5 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#0F172A]">Safe Closed-Loop Recovery Run</span>
                <StatusBadge tone="success" label="RECOMMENDED" />
              </div>
              <div className="font-mono text-[11px] text-[#475569]">
                Scenarios: normal_profile, peak_profile, reduced_generation · Policy: [0.94, 1.06] pu, &le; 85% loading
              </div>
              <div className="text-[#475569]">
                Verified Ed25519-signed assurance report with advancing PLC heartbeat and Modbus TCP round-trips.
              </div>
            </div>
            <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2]/60 p-3.5 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#0F172A]">450% Overload Stress &amp; Oscillation Run</span>
                <StatusBadge tone="danger" label="REJECTED" />
              </div>
              <div className="font-mono text-[11px] text-[#B91C1C]">
                Findings: POL-VOLT-01, POL-THERM-01, POL-OSC-01
              </div>
              <div className="text-[#475569]">
                Policy engine caught transient undervoltage/thermal violations and repeated switching before restoration.
              </div>
            </div>
          </div>
          <div className="text-[11px] text-[#64748B]">
            Laboratory Limitations: Steady-state AC power flow (SimBench 1-LV-rural1--0-sw) and OpenPLC v4.4.0 sandbox only; does not certify production grid protection or universal PLC hardware compatibility. Human approval is always required.
          </div>
        </SurfaceCard>
      </main>
    </div>
  );
}
