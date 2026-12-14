import React, { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  CheckSquare,
  Clock,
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
  RefreshCw,
  Settings,
  ShieldCheck,
  Upload,
  UserPlus,
  X,
  XCircle,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { API_BASE_URL, BusResult, LineResult, ModelInfo, api } from "./api";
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

interface OnboardingStatus {
  has_membership: boolean;
  membership: MemberProfile | null;
  profile: { full_name?: string; designation?: string; industry_sector?: string } | null;
  access_requests: Array<{
    id: string;
    org_id: string;
    status: string;
    requested_role: string;
    assigned_role?: string | null;
    review_rationale?: string | null;
    created_at: string;
    organization?: { id: string; name: string; slug: string };
  }>;
}

interface AdminAccessRequest {
  id: string;
  user_id: string;
  status: string;
  requested_role: string;
  created_at: string;
  profile?: { full_name?: string; designation?: string; industry_sector?: string };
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

interface ScenarioMetric {
  scenario: string;
  cosim_status: string;
  error?: string | null;
  steps?: Array<{
    step: number;
    vm_pu_min_before?: number;
    vm_pu_min_after?: number;
    vm_pu_max_after?: number;
    line_loading_max_pct_after?: number;
    action_code?: number;
  }>;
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

interface ReportRecord {
  id?: string;
  run_id: string;
  report_hash: string;
  report_json: Record<string, unknown> & { scenario_metrics?: ScenarioMetric[] };
  signature: string;
  key_id: string;
}

interface AuditEvent {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  created_at: string;
}

function DecisionBadge({ decision }: { decision: string }) {
  if (decision === "RECOMMENDED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#54D9BB]/40 bg-[#54D9BB]/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#54D9BB]">
        <CheckCircle2 className="h-3.5 w-3.5" /> RECOMMENDED
      </span>
    );
  }
  if (decision === "REJECTED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#FF7777]/40 bg-[#FF7777]/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#FF7777]">
        <XCircle className="h-3.5 w-3.5" /> REJECTED
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-[#E8B35A]/40 bg-[#E8B35A]/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#E8B35A]">
      <AlertTriangle className="h-3.5 w-3.5" /> {decision || "INCONCLUSIVE"}
    </span>
  );
}

function ScenarioCharts({ metrics }: { metrics: ScenarioMetric[] }) {
  if (!metrics.length) return null;
  const chartData = metrics.map((m) => {
    const steps = m.steps || [];
    const last = steps[steps.length - 1];
    return {
      scenario: m.scenario.replace(/_/g, " "),
      vmMin: last?.vm_pu_min_after ?? 0,
      vmMax: last?.vm_pu_max_after ?? 0,
      loadingPct: last?.line_loading_max_pct_after ?? 0,
      actionCode: last?.action_code ?? 0,
    };
  });

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="rounded border border-[#263547] bg-[#0B111B] p-3">
        <div className="mb-2 text-xs font-medium text-[#94A3B8]">
          Post-Control Bus Voltage Envelope (pu) — Policy [0.94, 1.06]
        </div>
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#263547" />
              <XAxis dataKey="scenario" tick={{ fill: "#94A3B8", fontSize: 10 }} />
              <YAxis domain={[0.85, 1.12]} tick={{ fill: "#94A3B8", fontSize: 10 }} />
              <Tooltip contentStyle={{ backgroundColor: "#141F2E", borderColor: "#263547", fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="vmMin" name="Min V (pu)" fill="#54D9BB" />
              <Bar dataKey="vmMax" name="Max V (pu)" fill="#E8B35A" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div className="rounded border border-[#263547] bg-[#0B111B] p-3">
        <div className="mb-2 text-xs font-medium text-[#94A3B8]">
          Max Line Loading (%) &amp; PLC Action Code — Threshold 85%
        </div>
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#263547" />
              <XAxis dataKey="scenario" tick={{ fill: "#94A3B8", fontSize: 10 }} />
              <YAxis tick={{ fill: "#94A3B8", fontSize: 10 }} />
              <Tooltip contentStyle={{ backgroundColor: "#141F2E", borderColor: "#263547", fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="loadingPct" name="Line Loading (%)" fill="#54D9BB" />
              <Bar dataKey="actionCode" name="PLC Action Code" fill="#FF7777" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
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
  const [onboardingStatus, setOnboardingStatus] = useState<OnboardingStatus | null>(null);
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
  const [topology, setTopology] = useState<{ buses: BusResult[]; lines: LineResult[] }>({ buses: [], lines: [] });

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
    cosim_results?: ScenarioMetric[];
    report_payload: Record<string, unknown> & { scenario_metrics?: ScenarioMetric[] };
    report_hash: string;
    signature_b64: string;
    key_id: string;
  } | null>(null);
  const [runningAssurance, setRunningAssurance] = useState(false);
  const [selectedReportDetail, setSelectedReportDetail] = useState<{ run: RunRecord; report: ReportRecord } | null>(null);
  const [reportVerifyResult, setReportVerifyResult] = useState<{ valid: boolean; message: string } | null>(null);

  // Approval rationale per item
  const [rationaleMap, setRationaleMap] = useState<Record<string, string>>({});

  // Admin access request & invite state
  const [adminRequests, setAdminRequests] = useState<AdminAccessRequest[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"engineer" | "reviewer" | "approver">("engineer");
  const [reqRoleMap, setReqRoleMap] = useState<Record<string, "engineer" | "reviewer" | "approver">>({});

  // Onboarding fallback form
  const [onboardMode, setOnboardMode] = useState<"create" | "join">("create");
  const [onboardOrgName, setOnboardOrgName] = useState("");
  const [onboardOrgSlug, setOnboardOrgSlug] = useState("");
  const [onboardLoading, setOnboardLoading] = useState(false);

  async function loadAll(assetIdOverride?: string) {
    setLoading(true);
    setError(null);
    try {
      const obStatus = await authedFetch<OnboardingStatus>("/api/v1/onboarding/status", token);
      setOnboardingStatus(obStatus);

      if (!obStatus.has_membership) {
        // Attempt auto-completion of preserved signup intent once if no access request exists yet
        const savedRaw = localStorage.getItem("resure_pending_onboarding");
        if (savedRaw && obStatus.access_requests.length === 0) {
          try {
            const saved = JSON.parse(savedRaw) as {
              full_name?: string;
              designation?: string;
              industry_sector?: string;
              org_name?: string;
              org_slug?: string;
              org_mode?: "create" | "join";
            };
            if (saved.org_slug) {
              const ep = saved.org_mode === "join" ? "/api/v1/onboarding/request-access" : "/api/v1/onboarding/register-org";
              const body =
                saved.org_mode === "join"
                  ? {
                      full_name: saved.full_name || "Operator",
                      designation: saved.designation || "OT Engineer",
                      industry_sector: saved.industry_sector || "Power Distribution",
                      org_slug: saved.org_slug,
                    }
                  : {
                      full_name: saved.full_name || "Operator",
                      designation: saved.designation || "OT Engineer",
                      industry_sector: saved.industry_sector || "Power Distribution",
                      org_name: saved.org_name || saved.org_slug,
                      org_slug: saved.org_slug,
                    };
              await authedFetch(ep, token, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
              });
              localStorage.removeItem("resure_pending_onboarding");
              const refreshed = await authedFetch<OnboardingStatus>("/api/v1/onboarding/status", token);
              setOnboardingStatus(refreshed);
              if (!refreshed.has_membership) {
                setNeedsOnboarding(true);
                setLoading(false);
                return;
              }
            }
          } catch {
            // Fall through to interactive onboarding screen
          }
        } else {
          setNeedsOnboarding(true);
          setLoading(false);
          return;
        }
      }

      localStorage.removeItem("resure_pending_onboarding");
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

      const activeAsset = assetIdOverride !== undefined ? assetIdOverride : selectedAssetId || asRes.assets[0]?.id || "";
      setSelectedAssetId(activeAsset);
      if (activeAsset) {
        const [artRes, baseRes] = await Promise.all([
          authedFetch<{ artifacts: ArtifactRecord[] }>(`/api/v1/assets/${activeAsset}/artifacts`, token),
          authedFetch<{ baselines: BaselineRecord[] }>(`/api/v1/baselines?asset_id=${activeAsset}`, token),
        ]);
        setArtifacts(artRes.artifacts);
        setBaselines(baseRes.baselines);
        if (assetIdOverride !== undefined || !artRes.artifacts.some((a) => a.id === selectedArtifactId)) {
          setSelectedArtifactId(artRes.artifacts[0]?.id ?? "");
          setCompareResult(null);
        }
      } else {
        setArtifacts([]);
        setBaselines([]);
        setSelectedArtifactId("");
      }

      if (["reviewer", "approver", "admin"].includes(me.role)) {
        const aud = await authedFetch<{ events: AuditEvent[] }>("/api/v1/audit?limit=40", token);
        setAuditEvents(aud.events);
      }
      if (me.role === "admin") {
        const reqs = await authedFetch<{ requests: AdminAccessRequest[] }>("/api/v1/admin/access-requests", token);
        setAdminRequests(reqs.requests);
      }
      api.getModels().then((m) => setModelInfo(m.models[0] ?? null)).catch(() => null);
      authedFetch<{ buses: BusResult[]; lines: LineResult[] }>("/api/v1/model/topology", token)
        .then((t) => setTopology({ buses: t.buses || [], lines: t.lines || [] }))
        .catch(() => null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workspace.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, [token]);

  async function handleCompleteOnboarding(e: React.FormEvent) {
    e.preventDefault();
    const slug = (onboardOrgSlug || onboardOrgName).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    if (!slug) return;
    setOnboardLoading(true);
    setError(null);
    try {
      const meta = (session.user.user_metadata || {}) as Record<string, string>;
      if (onboardMode === "create") {
        await authedFetch("/api/v1/onboarding/register-org", token, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: meta.full_name || session.user.email || "Operator",
            designation: meta.designation || "OT Engineer",
            industry_sector: meta.industry_sector || "Power Distribution",
            org_name: onboardOrgName.trim() || slug,
            org_slug: slug,
          }),
        });
      } else {
        await authedFetch("/api/v1/onboarding/request-access", token, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: meta.full_name || session.user.email || "Operator",
            designation: meta.designation || "OT Engineer",
            industry_sector: meta.industry_sector || "Power Distribution",
            org_slug: slug,
          }),
        });
      }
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

  async function handleDownloadArtifact(artifactId: string, version: string) {
    setError(null);
    try {
      const resp = await fetch(`${API_BASE_URL}/api/v1/artifacts/${artifactId}/download`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) throw new Error(`Download failed (HTTP ${resp.status})`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${version || artifactId}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Artifact download failed.");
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
    const rationale = (rationaleMap[artifactId] || "").trim();
    if (rationale.length < 3) {
      setError("Enter a meaningful engineering rationale (at least 3 characters) before submitting.");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await authedFetch(`/api/v1/artifacts/${artifactId}/approve`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, rationale, promote_baseline: promote }),
      });
      setNotice(`Artifact ${action}${promote ? " and promoted to active baseline" : ""}.`);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  }

  async function handleRecoveryDecision(runId: string, dec: "approved_for_reviewed_recovery" | "declined") {
    const rationale = (rationaleMap[runId] || "").trim();
    if (rationale.length < 3) {
      setError("Enter a meaningful recovery decision rationale (at least 3 characters) before submitting.");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      const res = await authedFetch<{ note: string }>(`/api/v1/runs/${runId}/decision`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ human_decision: dec, rationale }),
      });
      setNotice(res.note);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Decision failed.");
    }
  }

  async function handleViewReport(runId: string) {
    setError(null);
    setReportVerifyResult(null);
    try {
      const detail = await authedFetch<{ run: RunRecord; report: ReportRecord }>(`/api/v1/runs/${runId}`, token);
      setSelectedReportDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report.");
    }
  }

  function handleDownloadSignedReport(report: ReportRecord) {
    const bundle = {
      report_payload: report.report_json,
      report_hash: report.report_hash,
      signature_b64: report.signature,
      key_id: report.key_id,
    };
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `resure-ot-report-${report.run_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleVerifySignedReport(report: ReportRecord) {
    setError(null);
    try {
      const res = await api.verifyReport({
        report_payload: report.report_json,
        signature_b64: report.signature,
        key_id: report.key_id,
      });
      setReportVerifyResult({
        valid: res.signature_valid ?? res.decision === "PASS_DEFINED_CHECKS",
        message: res.message,
      });
    } catch (err) {
      setReportVerifyResult({ valid: false, message: err instanceof Error ? err.message : "Verification failed." });
    }
  }

  async function handleReviewAccessRequest(requestId: string, decision: "approved" | "rejected") {
    const rationale = (rationaleMap[requestId] || "").trim();
    if (rationale.length < 3) {
      setError("Provide a review rationale (at least 3 characters) for access request decisions.");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await authedFetch(`/api/v1/admin/access-requests/${requestId}/decision`, token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision,
          assigned_role: reqRoleMap[requestId] || "engineer",
          rationale,
        }),
      });
      setNotice(`Access request ${decision}.`);
      await loadAll(selectedAssetId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Access request review failed.");
    }
  }

  async function handleInviteMember(e: React.FormEvent) {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const res = await authedFetch<{ email: string; invited_via_email: boolean }>("/api/v1/admin/members/invite", token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: inviteEmail.trim(), role: inviteRole }),
      });
      setInviteEmail("");
      setNotice(`Provisioned ${inviteRole} access for ${res.email}${res.invited_via_email ? " (invitation email sent)" : ""}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Member invitation failed.");
    }
  }

  const navItems: Array<{ key: NavKey; label: string; icon: React.ReactNode }> = [
    { key: "overview", label: "Recovery Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
    { key: "assets", label: "Asset Management", icon: <Cpu className="h-4 w-4" /> },
    { key: "vault", label: "Backup Vault", icon: <FolderLock className="h-4 w-4" /> },
    { key: "assurance", label: "Recovery Assurance", icon: <Activity className="h-4 w-4" /> },
    { key: "reports", label: "Reports", icon: <FileText className="h-4 w-4" /> },
    { key: "approvals", label: "Approval Queue", icon: <CheckSquare className="h-4 w-4" /> },
    ...(member && ["reviewer", "approver", "admin"].includes(member.role)
      ? [{ key: "audit" as NavKey, label: "Audit Logs", icon: <History className="h-4 w-4" /> }]
      : []),
    { key: "settings", label: "Account Settings", icon: <Settings className="h-4 w-4" /> },
  ];

  if (needsOnboarding) {
    const latestReq = onboardingStatus?.access_requests?.[0];
    return (
      <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0] flex flex-col">
        <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-1.5 text-center text-[11px] text-[#94A3B8]">
          Controlled benchmark lab — not connected to a production grid.
        </div>
        <div className="flex-1 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-xl border border-[#263547] bg-[#141F2E] p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#54D9BB]" />
              <span className="font-semibold">ReSure-OT Organization Onboarding</span>
            </div>

            {latestReq?.status === "pending" && (
              <div className="rounded-lg border border-[#E8B35A]/40 bg-[#E8B35A]/10 p-4 space-y-2 text-xs">
                <div className="flex items-center gap-2 font-semibold text-[#E8B35A]">
                  <Clock className="h-4 w-4" /> Pending Organization Access
                </div>
                <p className="text-[#E2E8F0]">
                  Your access request for{" "}
                  <span className="font-mono font-semibold">
                    {latestReq.organization?.name || latestReq.organization?.slug || latestReq.org_id}
                  </span>{" "}
                  is awaiting administrator approval.
                </p>
                <button
                  type="button"
                  onClick={() => void loadAll()}
                  className="inline-flex items-center gap-1.5 rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#54D9BB]"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Check Approval Status
                </button>
              </div>
            )}

            {latestReq?.status === "rejected" && (
              <div className="rounded-lg border border-[#FF7777]/40 bg-[#FF7777]/10 p-4 space-y-1 text-xs">
                <div className="font-semibold text-[#FF7777]">Organization Access Request Declined</div>
                <p className="text-[#94A3B8]">
                  Rationale: {latestReq.review_rationale || "Declined by organization administrator."}
                </p>
              </div>
            )}

            {(!latestReq || latestReq.status === "rejected") && (
              <form onSubmit={(e) => void handleCompleteOnboarding(e)} className="space-y-3">
                <div className="flex gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setOnboardMode("create")}
                    className={`flex-1 rounded border py-1.5 ${
                      onboardMode === "create" ? "border-[#54D9BB] bg-[#54D9BB]/10 text-[#54D9BB]" : "border-[#263547] text-[#94A3B8]"
                    }`}
                  >
                    Create Private Org
                  </button>
                  <button
                    type="button"
                    onClick={() => setOnboardMode("join")}
                    className={`flex-1 rounded border py-1.5 ${
                      onboardMode === "join" ? "border-[#54D9BB] bg-[#54D9BB]/10 text-[#54D9BB]" : "border-[#263547] text-[#94A3B8]"
                    }`}
                  >
                    Request Org Access
                  </button>
                </div>
                {error && <div className="text-xs text-[#FF7777]">{error}</div>}
                {onboardMode === "create" ? (
                  <input
                    type="text"
                    required
                    value={onboardOrgName}
                    onChange={(e) => setOnboardOrgName(e.target.value)}
                    placeholder="Private Laboratory Organization Name"
                    className="w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm"
                  />
                ) : (
                  <input
                    type="text"
                    required
                    value={onboardOrgSlug}
                    onChange={(e) => setOnboardOrgSlug(e.target.value)}
                    placeholder="Existing Organization Slug (e.g. resure-lab-a)"
                    className="w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm"
                  />
                )}
                <button
                  type="submit"
                  disabled={onboardLoading}
                  className="w-full rounded-md bg-[#54D9BB] py-2 text-xs font-semibold text-[#0B111B]"
                >
                  {onboardLoading
                    ? "Submitting..."
                    : onboardMode === "create"
                    ? "Create Private Organization"
                    : "Submit Access Request"}
                </button>
              </form>
            )}

            <button
              type="button"
              onClick={() => void supabase?.auth.signOut()}
              className="w-full text-center text-xs text-[#94A3B8] hover:text-[#E2E8F0]"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    );
  }

  const activeChartMetrics: ScenarioMetric[] =
    (liveRunResult?.cosim_results as ScenarioMetric[] | undefined) ||
    liveRunResult?.report_payload?.scenario_metrics ||
    [];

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
                        <DecisionBadge decision={r.decision} />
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
                  {assets.length === 0 ? (
                    <p className="text-xs text-[#94A3B8]">No industrial assets registered yet.</p>
                  ) : (
                    assets.map((a) => (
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
                    ))
                  )}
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
                  {artifacts.length === 0 ? (
                    <p className="text-xs text-[#94A3B8]">No backup artifacts uploaded for the selected asset.</p>
                  ) : (
                    artifacts.map((art) => (
                      <div key={art.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <div>
                          <div className="font-semibold">
                            {art.version_label} · <span className="font-mono text-[#E8B35A]">{art.state}</span> ·{" "}
                            <span className="font-mono text-[11px] text-[#94A3B8]">
                              {art.inspection_json?.completeness_status || "UNINSPECTED"}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-[#94A3B8]">sha256: {art.sha256}</div>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => void handleDownloadArtifact(art.id, art.version_label)}
                            className="inline-flex items-center gap-1 rounded border border-[#263547] px-2.5 py-1 text-[#E2E8F0]"
                          >
                            <Download className="h-3 w-3" /> Download
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleCompareWithBaseline(art.id)}
                            className="rounded border border-[#263547] px-2.5 py-1 text-[#54D9BB]"
                          >
                            Compare Baseline
                          </button>
                        </div>
                      </div>
                    ))
                  )}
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
                    {artifacts.length === 0 && <option value="">No backups for asset</option>}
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
                  <div className="space-y-4 rounded border border-[#263547] bg-[#0B111B] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs text-[#94A3B8]">run_id: {liveRunResult.run_id}</span>
                      <DecisionBadge decision={liveRunResult.decision} />
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {liveRunResult.stages.map((s) => (
                        <span key={s.stage} className="rounded border border-[#263547] px-2 py-0.5 font-mono text-[11px]">
                          {s.stage}: {s.status}
                        </span>
                      ))}
                    </div>
                    <ScenarioCharts metrics={activeChartMetrics} />
                    {liveRunResult.findings.map((f, idx) => (
                      <div key={idx} className="rounded border border-[#E8B35A]/30 bg-[#141F2E] p-3 text-xs space-y-1">
                        <div className="text-[#E8B35A]">
                          <span className="font-mono font-semibold">{f.check_id}:</span> {f.message}
                        </div>
                        {f.remedy_text && <div className="text-[#94A3B8]">Recommendation: {f.remedy_text}</div>}
                      </div>
                    ))}
                  </div>
                )}

                {modelInfo && (
                  <div className="space-y-2 text-xs text-[#94A3B8]">
                    <div>
                      Benchmark Grid: <span className="font-mono text-[#E2E8F0]">{modelInfo.model_id}</span> ({modelInfo.buses} buses, {modelInfo.lines} lines)
                    </div>
                    <NetworkTopology buses={topology.buses} lines={topology.lines} />
                  </div>
                )}
              </div>
            )}

            {!loading && nav === "reports" && (
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
                <h3 className="text-sm font-semibold">Signed Assurance Reports</h3>
                {runs.length === 0 ? (
                  <p className="text-xs text-[#94A3B8]">No assurance reports available yet.</p>
                ) : (
                  runs.map((r) => (
                    <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                      <div>
                        <div className="font-mono">{r.id}</div>
                        <div className="mt-1 flex items-center gap-2 text-[11px] text-[#94A3B8]">
                          <DecisionBadge decision={r.decision} />
                          <span>Policy: {r.policy_version}</span>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleViewReport(r.id)}
                        className="inline-flex items-center gap-1 rounded border border-[#263547] px-2.5 py-1 text-[#54D9BB]"
                      >
                        <FileText className="h-3.5 w-3.5" /> Inspect Signed Report
                      </button>
                    </div>
                  ))
                )}

                {selectedReportDetail && (
                  <div className="space-y-3 rounded border border-[#263547] bg-[#0B111B] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-mono text-xs">
                        Report Hash: <span className="text-[#54D9BB]">{selectedReportDetail.report.report_hash}</span>
                      </div>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => void handleVerifySignedReport(selectedReportDetail.report)}
                          className="inline-flex items-center gap-1 rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 px-3 py-1 text-xs font-medium text-[#54D9BB]"
                        >
                          <ShieldCheck className="h-3.5 w-3.5" /> Verify Signature
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDownloadSignedReport(selectedReportDetail.report)}
                          className="inline-flex items-center gap-1 rounded bg-[#54D9BB] px-3 py-1 text-xs font-semibold text-[#0B111B]"
                        >
                          <Download className="h-3.5 w-3.5" /> Download Signed JSON
                        </button>
                      </div>
                    </div>
                    {reportVerifyResult && (
                      <div
                        className={`rounded border p-2.5 text-xs ${
                          reportVerifyResult.valid
                            ? "border-[#54D9BB]/40 bg-[#54D9BB]/10 text-[#54D9BB]"
                            : "border-[#FF7777]/40 bg-[#FF7777]/10 text-[#FF7777]"
                        }`}
                      >
                        {reportVerifyResult.message}
                      </div>
                    )}
                    <ScenarioCharts metrics={selectedReportDetail.report.report_json?.scenario_metrics || []} />
                    <pre className="max-h-64 overflow-auto rounded border border-[#263547] bg-[#141F2E] p-3 font-mono text-[11px]">
                      {JSON.stringify(selectedReportDetail.report, null, 2)}
                    </pre>
                  </div>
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
                      <div key={art.id} className="space-y-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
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
                        {["reviewer", "approver", "admin"].includes(member?.role || "") && (
                          <input
                            type="text"
                            value={rationaleMap[art.id] || ""}
                            onChange={(e) => setRationaleMap({ ...rationaleMap, [art.id]: e.target.value })}
                            placeholder="Required review rationale (e.g. Verified ST & I/O contract matches feeder baseline)"
                            className="w-full rounded border border-[#263547] bg-[#141F2E] px-2.5 py-1.5 text-xs"
                          />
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
                      <div key={r.id} className="space-y-2 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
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
                        {["approver", "admin"].includes(member?.role || "") && (
                          <input
                            type="text"
                            value={rationaleMap[r.id] || ""}
                            onChange={(e) => setRationaleMap({ ...rationaleMap, [r.id]: e.target.value })}
                            placeholder="Required recovery rationale (e.g. Policy envelope & signed report verified)"
                            className="w-full rounded border border-[#263547] bg-[#141F2E] px-2.5 py-1.5 text-xs"
                          />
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
              <div className="space-y-5">
                <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3 text-xs">
                  <h3 className="text-sm font-semibold">Account Settings</h3>
                  <div>Email: <span className="font-mono">{member?.email}</span></div>
                  <div>Organization ID: <span className="font-mono">{member?.org_id}</span></div>
                  <div>Assigned Role: <span className="font-mono text-[#54D9BB]">{member?.role}</span></div>
                </div>

                {member?.role === "admin" && (
                  <>
                    <form onSubmit={(e) => void handleInviteMember(e)} className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3 text-xs">
                      <h3 className="text-sm font-semibold flex items-center gap-2">
                        <UserPlus className="h-4 w-4 text-[#54D9BB]" /> Invite Authorized Engineer, Reviewer, or Approver
                      </h3>
                      <div className="grid gap-3 sm:grid-cols-3">
                        <input
                          type="email"
                          required
                          value={inviteEmail}
                          onChange={(e) => setInviteEmail(e.target.value)}
                          placeholder="colleague@utility-lab.org"
                          className="rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5"
                        />
                        <select
                          value={inviteRole}
                          onChange={(e) => setInviteRole(e.target.value as "engineer" | "reviewer" | "approver")}
                          className="rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5"
                        >
                          <option value="engineer">Engineer</option>
                          <option value="reviewer">Reviewer</option>
                          <option value="approver">Approver</option>
                        </select>
                        <button type="submit" className="rounded bg-[#54D9BB] px-4 py-1.5 font-semibold text-[#0B111B]">
                          Invite Member
                        </button>
                      </div>
                    </form>

                    <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3 text-xs">
                      <h3 className="text-sm font-semibold">Organization Access Requests</h3>
                      {adminRequests.length === 0 ? (
                        <p className="text-[#94A3B8]">No access requests submitted for this organization.</p>
                      ) : (
                        adminRequests.map((req) => (
                          <div key={req.id} className="space-y-2 rounded border border-[#263547] bg-[#0B111B] p-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <span className="font-semibold">{req.profile?.full_name || req.user_id}</span> ·{" "}
                                <span className="text-[#94A3B8]">{req.profile?.designation || "Operator"}</span> ·{" "}
                                <span className="font-mono text-[#E8B35A]">{req.status}</span>
                              </div>
                              {req.status === "pending" && (
                                <div className="flex items-center gap-2">
                                  <select
                                    value={reqRoleMap[req.id] || "engineer"}
                                    onChange={(e) =>
                                      setReqRoleMap({
                                        ...reqRoleMap,
                                        [req.id]: e.target.value as "engineer" | "reviewer" | "approver",
                                      })
                                    }
                                    className="rounded border border-[#263547] bg-[#141F2E] px-2 py-1"
                                  >
                                    <option value="engineer">engineer</option>
                                    <option value="reviewer">reviewer</option>
                                    <option value="approver">approver</option>
                                  </select>
                                  <button
                                    type="button"
                                    onClick={() => void handleReviewAccessRequest(req.id, "approved")}
                                    className="rounded bg-[#54D9BB] px-2.5 py-1 font-semibold text-[#0B111B]"
                                  >
                                    Approve
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => void handleReviewAccessRequest(req.id, "rejected")}
                                    className="rounded border border-[#FF7777]/40 px-2.5 py-1 text-[#FF7777]"
                                  >
                                    Reject
                                  </button>
                                </div>
                              )}
                            </div>
                            {req.status === "pending" && (
                              <input
                                type="text"
                                value={rationaleMap[req.id] || ""}
                                onChange={(e) => setRationaleMap({ ...rationaleMap, [req.id]: e.target.value })}
                                placeholder="Access review rationale"
                                className="w-full rounded border border-[#263547] bg-[#141F2E] px-2.5 py-1"
                              />
                            )}
                          </div>
                        ))
                      )}
                    </div>
                  </>
                )}
              </div>
            )}
          </main>
        </div>
      </div>
    </div>
  );
}
