import React, { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import {
  Activity,
  CheckSquare,
  Cpu,
  Download,
  FileText,
  FolderLock,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Play,
  Plus,
  Settings,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { API_BASE_URL, ModelInfo, api } from "./api";
import { NetworkTopology } from "./NetworkTopology";
import { supabase } from "./supabaseClient";

type NavKey =
  | "overview"
  | "assets"
  | "vault"
  | "assurance"
  | "reports"
  | "approvals"
  | "audit"
  | "settings";

interface MemberProfile {
  user_id: string;
  email: string | null;
  org_id: string;
  role: string;
}

interface OverviewData {
  counts: {
    assets: number;
    artifacts: number;
    active_baselines: number;
    pending_reviews: number;
    validation_runs: number;
  };
  recent_runs: RunRecord[];
}

interface AssetRecord {
  id: string;
  label: string;
  adapter_type: string;
  runtime_version: string;
  status: string;
}

interface ArtifactRecord {
  id: string;
  asset_id: string;
  version_label: string;
  sha256: string;
  byte_size: number;
  state: string;
  uploader_id: string;
  created_at: string;
  inspection_json: {
    completeness_status?: string;
    missing_files?: string[];
    findings?: Array<{ check_id: string; severity: string; message: string }>;
  };
}

interface BaselineRecord {
  id: string;
  asset_id: string;
  artifact_id: string;
  status: string;
  approved_at: string;
}

interface RunRecord {
  id: string;
  asset_id: string;
  artifact_id: string;
  artifact_sha256: string;
  decision: string;
  status: string;
  policy_version: string;
  stages_json: Array<{ stage: string; status: string }>;
  findings_json: Array<{ check_id: string; severity: string; message: string; remedy_text?: string }>;
  started_at: string;
  recovery_decision?: { decision: string; rationale: string; created_at: string } | null;
}

interface AuditEvent {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  created_at: string;
}

async function authedFetch<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { ...(init?.headers || {}), Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const b = (await resp.json()) as { detail?: string | { message?: string }; message?: string };
      if (typeof b.detail === "string") msg = b.detail;
      else if (b.detail && typeof b.detail === "object" && b.detail.message) msg = b.detail.message;
      else if (b.message) msg = b.message;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export function Dashboard({ session }: { session: Session }) {
  const token = session.access_token;
  const [nav, setNav] = useState<NavKey>("overview");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const [member, setMember] = useState<MemberProfile | null>(null);
  const [needsOnboarding, setNeedsOnboarding] = useState(false);
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [selectedAssetId, setSelectedAssetId] = useState("");
  const [artifacts, setArtifacts] = useState<ArtifactRecord[]>([]);
  const [baselines, setBaselines] = useState<BaselineRecord[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [queue, setQueue] = useState<{ pending_artifacts: ArtifactRecord[]; pending_recovery_runs: RunRecord[] }>({
    pending_artifacts: [],
    pending_recovery_runs: [],
  });
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [modelInfo, setModelInfo] = useState<ModelInfo | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Forms & workspace state
  const [newAssetLabel, setNewAssetLabel] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [versionLabel, setVersionLabel] = useState("v1.0.0");
  const [selectedArtifactId, setSelectedArtifactId] = useState("");
  const [compareResult, setCompareResult] = useState<{
    semantic_io_changes: Array<{ variable: string; change: string }>;
    st_unified_diff: string[];
    note: string;
  } | null>(null);
  const [liveRunResult, setLiveRunResult] = useState<{
    run_id: string;
    decision: string;
    stages: Array<{ stage: string; status: string }>;
    findings: Array<{ check_id: string; severity: string; message: string; remedy_text?: string }>;
    cosim_results?: Array<{
      scenario: string;
      cosim_status: string;
      trace?: Array<{ step: number; after?: { vm_pu_min?: number; vm_pu_max?: number; line_loading_max_pct?: number } }>;
    }>;
    report_payload: Record<string, unknown>;
    report_hash: string;
    signature_b64: string;
    key_id: string;
  } | null>(null);
  const [runningAssurance, setRunningAssurance] = useState(false);
  const [selectedReportDetail, setSelectedReportDetail] = useState<{ run: RunRecord; report: Record<string, unknown> } | null>(null);

  // Onboarding fallback form if user confirmed email without org
  const [onboardOrgName, setOnboardOrgName] = useState("");
  const [onboardLoading, setOnboardLoading] = useState(false);

  async function loadAll(assetIdOverride?: string) {
    setLoading(true);
    setError(null);
    try {
      const me = await authedFetch<MemberProfile>("/api/v1/auth/me", token);
      setMember(me);
      setNeedsOnboarding(false);

      const [ov, asRes, runsRes, qRes] = await Promise.all([
        authedFetch<OverviewData>("/api/v1/overview", token),
        authedFetch<{ assets: AssetRecord[] }>("/api/v1/assets", token),
        authedFetch<{ runs: RunRecord[] }>("/api/v1/runs", token),
        authedFetch<{ pending_artifacts: ArtifactRecord[]; pending_recovery_runs: RunRecord[] }>("/api/v1/approvals/queue", token),
      ]);
      setOverview(ov);
      setAssets(asRes.assets);
      setRuns(runsRes.runs);
      setQueue(qRes);

      const activeAsset = assetIdOverride || selectedAssetId || asRes.assets[0]?.id || "";
      setSelectedAssetId(activeAsset);
      if (activeAsset) {
        const [artRes, baseRes] = await Promise.all([
          authedFetch<{ artifacts: ArtifactRecord[] }>(`/api/v1/assets/${activeAsset}/artifacts`, token),
          authedFetch<{ baselines: BaselineRecord[] }>(`/api/v1/baselines?asset_id=${activeAsset}`, token),
        ]);
        setArtifacts(artRes.artifacts);
        setBaselines(baseRes.baselines);
        if (!selectedArtifactId && artRes.artifacts[0]) {
          setSelectedArtifactId(artRes.artifacts[0].id);
        }
      } else {
        setArtifacts([]);
        setBaselines([]);
      }

      if (["reviewer", "approver", "admin"].includes(me.role)) {
        const aud = await authedFetch<{ events: AuditEvent[] }>("/api/v1/audit?limit=40", token);
        setAuditEvents(aud.events);
      }
      api.getModels().then((m) => setModelInfo(m.models[0] ?? null)).catch(() => null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load workspace.";
      if (msg.includes("no active organization membership")) {
        setNeedsOnboarding(true);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, [token]);

  async function handleCompleteOnboarding(e: React.FormEvent) {
    e.preventDefault();
    const slug = onboardOrgName.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    if (!slug) return;
    setOnboardLoading(true);
    setError(null);
    try {
      const meta = (session.user.user_metadata || {}) as Record<string, string>;
      await authedFetch("/api/v1/onboarding/register-org", token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: meta.full_name || session.user.email || "Operator",
          designation: meta.designation || "OT Engineer",
          industry_sector: meta.industry_sector || "Power Distribution",
          org_name: onboardOrgName.trim(),
          org_slug: slug,
        }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Onboarding failed.");
    } finally {
      setOnboardLoading(false);
    }
  }

  async function handleCreateAsset(e: React.FormEvent) {
    e.preventDefault();
    if (!newAssetLabel.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const res = await authedFetch<{ asset: AssetRecord }>("/api/v1/assets", token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: newAssetLabel.trim(), adapter_type: "openplc_v4", runtime_version: "v4.4.0" }),
      });
      setNewAssetLabel("");
      setNotice(`Registered asset '${res.asset.label}'.`);
      await loadAll(res.asset.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Asset creation failed.");
    }
  }

  async function handleUploadBackup(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedAssetId || !uploadFile) return;
    setError(null);
    setNotice(null);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("version_label", versionLabel.trim());
      const res = await authedFetch<{ artifact: ArtifactRecord }>(`/api/v1/assets/${selectedAssetId}/artifacts`, token, {
        method: "POST",
        body: fd,
      });
      setSelectedArtifactId(res.artifact.id);
      setNotice(`Uploaded ${res.artifact.version_label} (${res.artifact.inspection_json?.completeness_status}).`);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    }
  }

  async function handleCompareWithBaseline(candidateId: string) {
    const activeBase = baselines.find((b) => b.status === "active");
    if (!activeBase) {
      setError("No active approved baseline exists for this asset.");
      return;
    }
    setError(null);
    try {
      const res = await authedFetch<{
        semantic_io_changes: Array<{ variable: string; change: string }>;
        st_unified_diff: string[];
        note: string;
      }>("/api/v1/compare", token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ baseline_artifact_id: activeBase.artifact_id, candidate_artifact_id: candidateId }),
      });
      setCompareResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    }
  }

  async function handleRunAssurance(artifactId: string) {
    if (!selectedAssetId) return;
    setError(null);
    setNotice(null);
    setLiveRunResult(null);
    setRunningAssurance(true);
    try {
      const res = await authedFetch<typeof liveRunResult>("/api/v1/runs", token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          asset_id: selectedAssetId,
          artifact_id: artifactId,
          scenarios: ["normal_profile", "peak_profile", "reduced_generation"],
        }),
      });
      setLiveRunResult(res);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assurance run failed.");
    } finally {
      setRunningAssurance(false);
    }
  }

  async function handleApproveArtifact(artifactId: string, action: "approved" | "rejected", promote: boolean) {
    setError(null);
    setNotice(null);
    try {
      await authedFetch(`/api/v1/artifacts/${artifactId}/approve`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, rationale: `${action} by ${member?.role}`, promote_baseline: promote }),
      });
      setNotice(`Artifact ${action}${promote ? " and promoted to active baseline" : ""}.`);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  }

  async function handleRecoveryDecision(runId: string, dec: "approved_for_reviewed_recovery" | "declined") {
    setError(null);
    setNotice(null);
    try {
      const res = await authedFetch<{ note: string }>(`/api/v1/runs/${runId}/decision`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ human_decision: dec, rationale: `${dec} via operator dashboard` }),
      });
      setNotice(res.note);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed.");
    }
  }

  async function handleViewReport(runId: string) {
    setError(null);
    try {
      const detail = await authedFetch<{ run: RunRecord; report: Record<string, unknown> }>(`/api/v1/runs/${runId}`, token);
      setSelectedReportDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report.");
    }
  }

  const navItems: Array<{ key: NavKey; label: string; icon: React.ReactNode }> = [
    { key: "overview", label: "Recovery Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
    { key: "assets", label: "Asset Management", icon: <Cpu className="h-4 w-4" /> },
    { key: "vault", label: "Backup Vault", icon: <FolderLock className="h-4 w-4" /> },
    { key: "assurance", label: "Recovery Assurance", icon: <Activity className="h-4 w-4" /> },
    { key: "reports", label: "Reports", icon: <FileText className="h-4 w-4" /> },
    { key: "approvals", label: "Approval Queue", icon: <CheckSquare className="h-4 w-4" /> },
    { key: "audit", label: "Audit Logs", icon: <History className="h-4 w-4" /> },
    { key: "settings", label: "Account Settings", icon: <Settings className="h-4 w-4" /> },
  ];

  if (needsOnboarding) {
    return (
      <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0] flex items-center justify-center p-4">
        <div className="w-full max-w-md rounded-xl border border-[#263547] bg-[#141F2E] p-6 space-y-4">
          <h2 className="text-lg font-semibold">Complete Organization Onboarding</h2>
          <p className="text-xs text-[#94A3B8]">
            Create your private laboratory organization to activate your ReSure-OT workspace.
          </p>
          {error && <div className="text-xs text-[#FF7777]">{error}</div>}
          <form onSubmit={(e) => void handleCompleteOnboarding(e)} className="space-y-3">
            <input
              type="text"
              required
              value={onboardOrgName}
              onChange={(e) => setOnboardOrgName(e.target.value)}
              placeholder="Organization Name"
              className="w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={onboardLoading}
              className="w-full rounded-md bg-[#54D9BB] py-2 text-xs font-semibold text-[#0B111B]"
            >
              {onboardLoading ? "Creating..." : "Create Private Organization"}
            </button>
            <button
              type="button"
              onClick={() => void supabase?.auth.signOut()}
              className="w-full text-xs text-[#94A3B8]"
            >
              Sign Out
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0] flex flex-col">
      <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-1.5 text-center text-[11px] text-[#94A3B8]">
        Controlled benchmark lab — not connected to a production grid.
      </div>

      <div className="flex flex-1">
        {/* Sidebar */}
        <aside
          className={`${
            mobileNavOpen ? "fixed inset-y-0 left-0 z-40 block" : "hidden"
          } w-64 shrink-0 border-r border-[#263547] bg-[#141F2E] p-4 lg:block`}
        >
          <div className="flex items-center justify-between pb-6">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#54D9BB]" />
              <span className="font-semibold tracking-tight">ReSure-OT</span>
            </div>
            <button type="button" onClick={() => setMobileNavOpen(false)} className="lg:hidden text-[#94A3B8]">
              <X className="h-4 w-4" />
            </button>
          </div>

          <nav className="space-y-1">
            {navItems.map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => {
                  setNav(item.key);
                  setMobileNavOpen(false);
                }}
                className={`flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium ${
                  nav === item.key
                    ? "bg-[#54D9BB]/15 text-[#54D9BB] border border-[#54D9BB]/30"
                    : "text-[#94A3B8] hover:bg-[#0B111B]/50 hover:text-[#E2E8F0]"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </nav>

          <div className="mt-8 border-t border-[#263547] pt-4">
            <button
              type="button"
              onClick={() => void supabase?.auth.signOut()}
              className="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium text-[#FF7777] hover:bg-[#FF7777]/10"
            >
              <LogOut className="h-4 w-4" />
              Logout
            </button>
          </div>
        </aside>

        {/* Main Workspace */}
        <div className="flex-1 flex flex-col min-w-0">
          <header className="flex items-center justify-between border-b border-[#263547] bg-[#0B111B] px-6 py-3.5">
            <div className="flex items-center gap-3">
              <button type="button" onClick={() => setMobileNavOpen(true)} className="lg:hidden text-[#E2E8F0]">
                <Menu className="h-5 w-5" />
              </button>
              <h2 className="text-sm font-semibold">{navItems.find((i) => i.key === nav)?.label}</h2>
            </div>
            <div className="text-xs text-[#94A3B8]">
              {member?.email} · <span className="font-mono text-[#54D9BB]">{member?.role}</span>
            </div>
          </header>

          <main className="flex-1 p-6 space-y-5 overflow-auto">
            {error && (
              <div className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">{error}</div>
            )}
            {notice && (
              <div className="rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 p-3 text-xs text-[#54D9BB]">{notice}</div>
            )}
            {loading && <div className="text-xs text-[#94A3B8]">Loading organization data...</div>}

            {!loading && nav === "overview" && overview && (
              <div className="space-y-6">
                <div className="grid gap-4 sm:grid-cols-5">
                  {[
                    ["Registered Assets", overview.counts.assets],
                    ["Vault Backups", overview.counts.artifacts],
                    ["Active Baselines", overview.counts.active_baselines],
                    ["Pending Reviews", overview.counts.pending_reviews],
                    ["Assurance Runs", overview.counts.validation_runs],
                  ].map(([lbl, val]) => (
                    <div key={String(lbl)} className="rounded-lg border border-[#263547] bg-[#141F2E] p-4">
                      <div className="text-xs text-[#94A3B8]">{lbl}</div>
                      <div className="mt-1 text-2xl font-bold font-mono text-[#E2E8F0]">{val}</div>
                    </div>
                  ))}
                </div>
                <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                  <h3 className="text-sm font-semibold">Recent Recovery Assurance Runs</h3>
                  {overview.recent_runs.length === 0 ? (
                    <p className="text-xs text-[#94A3B8]">No validation runs recorded yet.</p>
                  ) : (
                    overview.recent_runs.map((r) => (
                      <div key={r.id} className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <span className="font-mono">{r.id}</span>
                        <span className="font-mono text-[#54D9BB]">{r.decision}</span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            {!loading && nav === "assets" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
                <h3 className="text-sm font-semibold">Organization Industrial Assets</h3>
                {["engineer", "admin"].includes(member?.role || "") && (
                  <form onSubmit={(e) => void handleCreateAsset(e)} className="flex gap-2 max-w-md">
                    <input
                      type="text"
                      value={newAssetLabel}
                      onChange={(e) => setNewAssetLabel(e.target.value)}
                      placeholder="New asset label (e.g. Feeder-LV-01)"
                      className="flex-1 rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs"
                    />
                    <button type="submit" className="inline-flex items-center gap-1 rounded bg-[#54D9BB] px-3 py-1.5 text-xs font-semibold text-[#0B111B]">
                      <Plus className="h-3.5 w-3.5" /> Register
                    </button>
                  </form>
                )}
                <div className="space-y-2">
                  {assets.map((a) => (
                    <div key={a.id} className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                      <div>
                        <div className="font-semibold">{a.label}</div>
                        <div className="font-mono text-[11px] text-[#94A3B8]">{a.adapter_type} · {a.runtime_version}</div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedAssetId(a.id);
                          void loadAll(a.id);
                        }}
                        className="rounded border border-[#263547] px-2.5 py-1 text-[11px] text-[#54D9BB]"
                      >
                        {selectedAssetId === a.id ? "Selected" : "Select"}
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {!loading && nav === "vault" && (
              <div className="space-y-5">
                {["engineer", "admin"].includes(member?.role || "") && (
                  <form onSubmit={(e) => void handleUploadBackup(e)} className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                    <h3 className="text-sm font-semibold">Upload OpenPLC v4 Backup Artifact</h3>
                    <div className="grid gap-3 sm:grid-cols-3 text-xs">
                      <select
                        value={selectedAssetId}
                        onChange={(e) => {
                          setSelectedAssetId(e.target.value);
                          void loadAll(e.target.value);
                        }}
                        className="rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5"
                      >
                        {assets.map((a) => (
                          <option key={a.id} value={a.id}>{a.label}</option>
                        ))}
                      </select>
                      <input
                        type="text"
                        value={versionLabel}
                        onChange={(e) => setVersionLabel(e.target.value)}
                        placeholder="Version label"
                        className="rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5"
                      />
                      <input
                        type="file"
                        accept=".zip"
                        onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                        className="rounded border border-[#263547] bg-[#0B111B] px-2 py-1"
                      />
                    </div>
                    <button type="submit" disabled={!selectedAssetId || !uploadFile} className="inline-flex items-center gap-1.5 rounded bg-[#54D9BB] px-4 py-1.5 text-xs font-semibold text-[#0B111B] disabled:opacity-50">
                      <Upload className="h-3.5 w-3.5" /> Upload &amp; Sign Manifest
                    </button>
                  </form>
                )}

                <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                  <h3 className="text-sm font-semibold">Backup Version History</h3>
                  {artifacts.map((art) => (
                    <div key={art.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                      <div>
                        <div className="font-semibold">{art.version_label} · <span className="font-mono text-[#E8B35A]">{art.state}</span></div>
                        <div className="font-mono text-[11px] text-[#94A3B8]">sha256: {art.sha256}</div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleCompareWithBaseline(art.id)}
                        className="rounded border border-[#263547] px-2.5 py-1 text-[#54D9BB]"
                      >
                        Compare Baseline
                      </button>
                    </div>
                  ))}
                  {compareResult && (
                    <div className="rounded border border-[#263547] bg-[#0B111B] p-3 font-mono text-[11px] text-[#94A3B8]">
                      <div>I/O Changes: {compareResult.semantic_io_changes.length}</div>
                      <pre className="mt-2 max-h-36 overflow-auto text-[#E2E8F0]">{compareResult.st_unified_diff.join("\n") || "No ST diff"}</pre>
                    </div>
                  )}
                </div>
              </div>
            )}

            {!loading && nav === "assurance" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
                <h3 className="text-sm font-semibold">Guided Recovery Assurance Workspace</h3>
                <div className="grid gap-3 sm:grid-cols-3 text-xs">
                  <select
                    value={selectedAssetId}
                    onChange={(e) => {
                      setSelectedAssetId(e.target.value);
                      void loadAll(e.target.value);
                    }}
                    className="rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5"
                  >
                    {assets.map((a) => (
                      <option key={a.id} value={a.id}>{a.label}</option>
                    ))}
                  </select>
                  <select
                    value={selectedArtifactId}
                    onChange={(e) => setSelectedArtifactId(e.target.value)}
                    className="rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5"
                  >
                    {artifacts.map((a) => (
                      <option key={a.id} value={a.id}>{a.version_label} ({a.state})</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={runningAssurance || !selectedArtifactId}
                    onClick={() => void handleRunAssurance(selectedArtifactId)}
                    className="inline-flex items-center justify-center gap-1.5 rounded bg-[#54D9BB] px-4 py-1.5 font-semibold text-[#0B111B] disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {runningAssurance ? "Executing Pipeline..." : "Execute Assurance Run"}
                  </button>
                </div>

                {liveRunResult && (
                  <div className="space-y-3 rounded border border-[#263547] bg-[#0B111B] p-4">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs text-[#94A3B8]">run_id: {liveRunResult.run_id}</span>
                      <span className="font-mono text-sm font-bold text-[#54D9BB]">{liveRunResult.decision}</span>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {liveRunResult.stages.map((s) => (
                        <span key={s.stage} className="rounded border border-[#263547] px-2 py-0.5 font-mono text-[11px]">
                          {s.stage}: {s.status}
                        </span>
                      ))}
                    </div>
                    {liveRunResult.findings.map((f, idx) => (
                      <div key={idx} className="rounded border border-[#E8B35A]/30 p-2 text-xs text-[#E8B35A]">
                        <span className="font-mono font-semibold">{f.check_id}:</span> {f.message}
                      </div>
                    ))}
                  </div>
                )}

                {modelInfo && (
                  <div className="text-xs text-[#94A3B8]">
                    Benchmark Grid: <span className="font-mono text-[#E2E8F0]">{modelInfo.model_id}</span> ({modelInfo.buses} buses, {modelInfo.lines} lines)
                    <NetworkTopology buses={[]} lines={[]} />
                  </div>
                )}
              </div>
            )}

            {!loading && nav === "reports" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                <h3 className="text-sm font-semibold">Signed Assurance Reports</h3>
                {runs.map((r) => (
                  <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                    <div>
                      <div className="font-mono">{r.id}</div>
                      <div className="text-[11px] text-[#94A3B8]">Decision: {r.decision} · Policy: {r.policy_version}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleViewReport(r.id)}
                      className="inline-flex items-center gap-1 rounded border border-[#263547] px-2.5 py-1 text-[#54D9BB]"
                    >
                      <Download className="h-3.5 w-3.5" /> Inspect Signed Report
                    </button>
                  </div>
                ))}
                {selectedReportDetail && (
                  <pre className="max-h-64 overflow-auto rounded border border-[#263547] bg-[#0B111B] p-3 font-mono text-[11px]">
                    {JSON.stringify(selectedReportDetail.report, null, 2)}
                  </pre>
                )}
              </div>
            )}

            {!loading && nav === "approvals" && (
              <div className="space-y-5">
                <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                  <h3 className="text-sm font-semibold">Pending Artifact Reviews</h3>
                  {queue.pending_artifacts.length === 0 ? (
                    <p className="text-xs text-[#94A3B8]">No artifacts awaiting review.</p>
                  ) : (
                    queue.pending_artifacts.map((art) => (
                      <div key={art.id} className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <span>{art.version_label} ({art.sha256.slice(0, 12)}...)</span>
                        {["reviewer", "approver", "admin"].includes(member?.role || "") && (
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => void handleApproveArtifact(art.id, "approved", ["approver", "admin"].includes(member?.role || ""))}
                              className="rounded bg-[#54D9BB] px-2.5 py-1 font-semibold text-[#0B111B]"
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleApproveArtifact(art.id, "rejected", false)}
                              className="rounded border border-[#FF7777]/40 px-2.5 py-1 text-[#FF7777]"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>

                <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
                  <h3 className="text-sm font-semibold">RECOMMENDED Runs Awaiting Human Recovery Decision</h3>
                  {queue.pending_recovery_runs.length === 0 ? (
                    <p className="text-xs text-[#94A3B8]">No recovery runs awaiting decision.</p>
                  ) : (
                    queue.pending_recovery_runs.map((r) => (
                      <div key={r.id} className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <span className="font-mono">{r.id}</span>
                        {["approver", "admin"].includes(member?.role || "") && (
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => void handleRecoveryDecision(r.id, "approved_for_reviewed_recovery")}
                              className="rounded bg-[#54D9BB] px-2.5 py-1 font-semibold text-[#0B111B]"
                            >
                              Approve Recovery
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleRecoveryDecision(r.id, "declined")}
                              className="rounded border border-[#FF7777]/40 px-2.5 py-1 text-[#FF7777]"
                            >
                              Decline
                            </button>
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            {!loading && nav === "audit" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-2">
                <h3 className="text-sm font-semibold">Tamper-Evident Organization Audit Trail</h3>
                {auditEvents.map((ev) => (
                  <div key={ev.id} className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] px-3 py-2 font-mono text-[11px]">
                    <span>{ev.action} ({ev.resource_type})</span>
                    <span className="text-[#54D9BB]">{ev.outcome}</span>
                  </div>
                ))}
              </div>
            )}

            {!loading && nav === "settings" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3 text-xs">
                <h3 className="text-sm font-semibold">Account Settings</h3>
                <div>Email: <span className="font-mono">{member?.email}</span></div>
                <div>Organization ID: <span className="font-mono">{member?.org_id}</span></div>
                <div>Assigned Role: <span className="font-mono text-[#54D9BB]">{member?.role}</span></div>
              </div>
            )}
          </main>
        </div>
      </div>
    </div>
  );
}
