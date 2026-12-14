import React, { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import {
  CheckCircle2,
  Download,
  FileDiff,
  History,
  KeyRound,
  LogOut,
  Plus,
  Shield,
  Upload,
} from "lucide-react";
import { API_BASE_URL } from "./api";
import { isSupabaseClientConfigured, supabase } from "./supabaseClient";

interface MemberProfile {
  user_id: string;
  email: string | null;
  org_id: string;
  role: string;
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
  approved_by: string;
  approved_at: string;
}

interface AuditEventRecord {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  created_at: string;
}

interface CompareResponse {
  comparison_status: string;
  baseline_completeness: string;
  candidate_completeness: string;
  semantic_io_changes: Array<{ variable: string; change: string; old: unknown; new: unknown }>;
  modbus_config_changes: Array<{ path: string; old: unknown; new: unknown }>;
  st_unified_diff: string[];
  unsupported_syntax_detected: string[];
  note: string;
}

async function authedFetch<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.headers || {}),
      Authorization: `Bearer ${token}`,
    },
  });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { message?: string; detail?: string | { message?: string } };
      if (typeof body.detail === "string") msg = body.detail;
      else if (body.detail && typeof body.detail === "object" && body.detail.message) msg = body.detail.message;
      else if (body.message) msg = body.message;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export function VaultPanel() {
  const [session, setSession] = useState<Session | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authLoading, setAuthLoading] = useState(false);

  const [member, setMember] = useState<MemberProfile | null>(null);
  const [memberError, setMemberError] = useState<string | null>(null);

  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [selectedAssetId, setSelectedAssetId] = useState<string>("");
  const [newAssetLabel, setNewAssetLabel] = useState("");

  const [artifacts, setArtifacts] = useState<ArtifactRecord[]>([]);
  const [baselines, setBaselines] = useState<BaselineRecord[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);

  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [versionLabel, setVersionLabel] = useState("v1.0.0");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const [baseCompareId, setBaseCompareId] = useState("");
  const [candCompareId, setCandCompareId] = useState("");
  const [compareResult, setCompareResult] = useState<CompareResponse | null>(null);
  const [assuranceResult, setAssuranceResult] = useState<{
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
  const [reportVerifyMsg, setReportVerifyMsg] = useState<string | null>(null);
  const [humanDecisionMsg, setHumanDecisionMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!supabase) return;
    void supabase.auth.getSession().then(({ data }) => setSession(data.session ?? null));
    const { data: sub } = supabase.auth.onAuthStateChange((_ev, s) => setSession(s));
    return () => sub.subscription.unsubscribe();
  }, []);

  async function refreshOrgData(token: string, assetIdOverride?: string) {
    setMemberError(null);
    try {
      const me = await authedFetch<MemberProfile>("/api/v1/auth/me", token);
      setMember(me);

      const assetsRes = await authedFetch<{ assets: AssetRecord[] }>("/api/v1/assets", token);
      setAssets(assetsRes.assets);

      const activeAsset = assetIdOverride || selectedAssetId || assetsRes.assets[0]?.id || "";
      setSelectedAssetId(activeAsset);

      if (activeAsset) {
        const [artRes, baseRes] = await Promise.all([
          authedFetch<{ artifacts: ArtifactRecord[] }>(`/api/v1/assets/${activeAsset}/artifacts`, token),
          authedFetch<{ baselines: BaselineRecord[] }>(`/api/v1/baselines?asset_id=${activeAsset}`, token),
        ]);
        setArtifacts(artRes.artifacts);
        setBaselines(baseRes.baselines);
      } else {
        setArtifacts([]);
        setBaselines([]);
      }

      if (["reviewer", "approver", "admin"].includes(me.role)) {
        const audRes = await authedFetch<{ events: AuditEventRecord[] }>("/api/v1/audit?limit=25", token);
        setAuditEvents(audRes.events);
      } else {
        setAuditEvents([]);
      }
    } catch (err) {
      setMember(null);
      setMemberError(err instanceof Error ? err.message : "Failed to load organization workspace.");
    }
  }

  useEffect(() => {
    if (session?.access_token) {
      void refreshOrgData(session.access_token);
    } else {
      setMember(null);
      setAssets([]);
      setArtifacts([]);
      setBaselines([]);
      setAuditEvents([]);
    }
  }, [session?.access_token]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setAuthLoading(true);
    setAuthError(null);
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    if (error) setAuthError(error.message);
    setAuthLoading(false);
  }

  async function handleLogout() {
    if (!supabase) return;
    await supabase.auth.signOut();
  }

  async function handleCreateAsset(e: React.FormEvent) {
    e.preventDefault();
    if (!session?.access_token || !newAssetLabel.trim()) return;
    setActionError(null);
    setActionSuccess(null);
    try {
      const res = await authedFetch<{ asset: AssetRecord }>("/api/v1/assets", session.access_token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: newAssetLabel.trim(), adapter_type: "openplc_v4", runtime_version: "v4.4.0" }),
      });
      setNewAssetLabel("");
      setActionSuccess(`Registered asset '${res.asset.label}'.`);
      await refreshOrgData(session.access_token, res.asset.id);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Asset registration failed.");
    }
  }

  async function handleUploadArtifact(e: React.FormEvent) {
    e.preventDefault();
    if (!session?.access_token || !selectedAssetId || !uploadFile) return;
    setActionError(null);
    setActionSuccess(null);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("version_label", versionLabel.trim());
      const res = await authedFetch<{ artifact: ArtifactRecord }>(
        `/api/v1/assets/${selectedAssetId}/artifacts`,
        session.access_token,
        { method: "POST", body: fd }
      );
      setActionSuccess(
        `Uploaded ${res.artifact.version_label} (SHA-256: ${res.artifact.sha256.slice(0, 16)}..., completeness: ${res.artifact.inspection_json?.completeness_status}).`
      );
      await refreshOrgData(session.access_token, selectedAssetId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Artifact upload failed.");
    }
  }

  async function handleApproval(artifactId: string, action: "approved" | "rejected", promoteBaseline: boolean) {
    if (!session?.access_token) return;
    setActionError(null);
    setActionSuccess(null);
    try {
      await authedFetch(`/api/v1/artifacts/${artifactId}/approve`, session.access_token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          rationale: `${action} via Sprint S2 review workflow`,
          promote_baseline: promoteBaseline,
        }),
      });
      setActionSuccess(`Recorded '${action}'${promoteBaseline ? " and promoted active baseline" : ""}.`);
      await refreshOrgData(session.access_token, selectedAssetId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Approval action failed.");
    }
  }

  async function handleCompare(e: React.FormEvent) {
    e.preventDefault();
    if (!session?.access_token || !baseCompareId || !candCompareId) return;
    setActionError(null);
    setCompareResult(null);
    try {
      const res = await authedFetch<CompareResponse>("/api/v1/compare", session.access_token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          baseline_artifact_id: baseCompareId,
          candidate_artifact_id: candCompareId,
        }),
      });
      setCompareResult(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Comparison failed.");
    }
  }

  async function handleRunAssurance(artifactId: string) {
    if (!session?.access_token || !selectedAssetId) return;
    setActionError(null);
    setAssuranceResult(null);
    setReportVerifyMsg(null);
    setHumanDecisionMsg(null);
    setRunningAssurance(true);
    try {
      const res = await authedFetch<{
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
      }>("/api/v1/runs", session.access_token, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          asset_id: selectedAssetId,
          artifact_id: artifactId,
          scenarios: ["normal_profile", "peak_profile", "reduced_generation"],
        }),
      });
      setAssuranceResult(res);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Assurance run failed.");
    } finally {
      setRunningAssurance(false);
    }
  }

  async function handleVerifySignedReport() {
    if (!assuranceResult) return;
    setReportVerifyMsg(null);
    try {
      const resp = await fetch(`${API_BASE_URL}/api/v1/verify/report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          report_payload: assuranceResult.report_payload,
          signature_b64: assuranceResult.signature_b64,
          key_id: assuranceResult.key_id,
        }),
      });
      const data = (await resp.json()) as { decision: string; message: string };
      setReportVerifyMsg(`${data.decision}: ${data.message}`);
    } catch (err) {
      setReportVerifyMsg(err instanceof Error ? err.message : "Report verification failed.");
    }
  }

  function handleDownloadSignedReport() {
    if (!assuranceResult) return;
    const blob = new Blob(
      [
        JSON.stringify(
          {
            report_payload: assuranceResult.report_payload,
            report_hash: assuranceResult.report_hash,
            signature_b64: assuranceResult.signature_b64,
            key_id: assuranceResult.key_id,
          },
          null,
          2
        ),
      ],
      { type: "application/json" }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `resure-ot-report-${assuranceResult.run_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleHumanDecision(humanDecision: "approved_for_reviewed_recovery" | "declined") {
    if (!session?.access_token || !assuranceResult) return;
    setActionError(null);
    setHumanDecisionMsg(null);
    try {
      const res = await authedFetch<{ human_decision: string; note: string }>(
        `/api/v1/runs/${assuranceResult.run_id}/decision`,
        session.access_token,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            human_decision: humanDecision,
            rationale: `${humanDecision} after S3 assurance review`,
          }),
        }
      );
      setHumanDecisionMsg(`${res.human_decision}: ${res.note}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Human decision failed.");
    }
  }

  async function handleDownload(artifactId: string, filename: string) {
    if (!session?.access_token) return;
    const resp = await fetch(`${API_BASE_URL}/api/v1/artifacts/${artifactId}/download`, {
      headers: { Authorization: `Bearer ${session.access_token}` },
    });
    if (!resp.ok) {
      setActionError(`Download failed (HTTP ${resp.status})`);
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${filename}.zip`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (!isSupabaseClientConfigured) {
    return (
      <div className="rounded-lg border border-[#E8B35A]/40 bg-[#141F2E] p-5 text-sm text-[#E8B35A]">
        Supabase frontend environment variables (`VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`) are not configured.
      </div>
    );
  }

  if (!session) {
    return (
      <section className="mx-auto max-w-md rounded-lg border border-[#263547] bg-[#141F2E] p-6">
        <div className="flex items-center gap-2 text-[#54D9BB]">
          <KeyRound className="h-5 w-5" />
          <h2 className="text-base font-semibold text-[#E2E8F0]">Authenticated Recovery Vault Sign-In</h2>
        </div>
        <p className="mt-1 text-xs text-[#94A3B8]">
          Sign in with your organization Supabase account. Roles and organization isolation are enforced server-side.
        </p>
        <form onSubmit={(e) => void handleLogin(e)} className="mt-4 space-y-3">
          <label className="block text-xs">
            <span className="text-[#94A3B8]">Email</span>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm text-[#E2E8F0]"
            />
          </label>
          <label className="block text-xs">
            <span className="text-[#94A3B8]">Password</span>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm text-[#E2E8F0]"
            />
          </label>
          {authError && (
            <div className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-2.5 text-xs text-[#FF7777]">
              {authError}
            </div>
          )}
          <button
            type="submit"
            disabled={authLoading}
            className="w-full rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B] hover:bg-[#54D9BB]/90 disabled:opacity-50"
          >
            {authLoading ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      {/* Member Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[#263547] bg-[#141F2E] p-4">
        <div className="flex items-center gap-3">
          <Shield className="h-5 w-5 text-[#54D9BB]" />
          <div className="text-xs">
            <div className="font-semibold text-[#E2E8F0]">
              {member?.email ?? session.user.email} — Role:{" "}
              <span className="font-mono text-[#54D9BB]">{member?.role ?? "unassigned"}</span>
            </div>
            <div className="font-mono text-[11px] text-[#94A3B8]">org_id: {member?.org_id ?? "none"}</div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void handleLogout()}
          className="inline-flex items-center gap-1.5 rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0] hover:border-[#FF7777]/50"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
      </div>

      {memberError && (
        <div className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
          {memberError}
        </div>
      )}
      {actionError && (
        <div className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
          {actionError}
        </div>
      )}
      {actionSuccess && (
        <div className="rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 p-3 text-xs text-[#54D9BB]">
          {actionSuccess}
        </div>
      )}

      {member && (
        <>
          {/* Assets & Artifact Upload */}
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
              <h3 className="text-sm font-semibold">1. Organization Assets</h3>
              <select
                value={selectedAssetId}
                onChange={(e) => {
                  setSelectedAssetId(e.target.value);
                  if (session.access_token) void refreshOrgData(session.access_token, e.target.value);
                }}
                className="w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-xs text-[#E2E8F0]"
              >
                {assets.length === 0 && <option value="">No assets registered</option>}
                {assets.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.label} ({a.adapter_type} {a.runtime_version})
                  </option>
                ))}
              </select>

              {["engineer", "admin"].includes(member.role) && (
                <form onSubmit={(e) => void handleCreateAsset(e)} className="flex gap-2">
                  <input
                    type="text"
                    placeholder="New asset label (e.g. Feeder-LV-01)"
                    value={newAssetLabel}
                    onChange={(e) => setNewAssetLabel(e.target.value)}
                    className="flex-1 rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded bg-[#54D9BB] px-3 py-1.5 text-xs font-semibold text-[#0B111B]"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Register
                  </button>
                </form>
              )}
            </section>

            <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
              <h3 className="text-sm font-semibold">2. Upload Recovery Artifact (OpenPLC v4 ZIP)</h3>
              {["engineer", "admin"].includes(member.role) ? (
                <form onSubmit={(e) => void handleUploadArtifact(e)} className="space-y-3">
                  <div className="grid gap-2 sm:grid-cols-2">
                    <input
                      type="text"
                      value={versionLabel}
                      onChange={(e) => setVersionLabel(e.target.value)}
                      placeholder="Version (e.g. v1.0.0)"
                      className="rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                    <input
                      type="file"
                      accept=".zip"
                      onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                      className="rounded border border-[#263547] bg-[#0B111B] px-2 py-1 text-xs text-[#E2E8F0]"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={!selectedAssetId || !uploadFile}
                    className="inline-flex items-center gap-1.5 rounded bg-[#54D9BB] px-4 py-1.5 text-xs font-semibold text-[#0B111B] disabled:opacity-50"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    Upload &amp; Sign Manifest
                  </button>
                </form>
              ) : (
                <p className="text-xs text-[#94A3B8]">Only Engineer or Admin roles can upload new artifacts.</p>
              )}
            </section>
          </div>

          {/* Vault & Baselines */}
          <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">3. Backup Version History &amp; Review Workflow</h3>
              <span className="font-mono text-xs text-[#94A3B8]">
                Active Baselines: {baselines.filter((b) => b.status === "active").length}
              </span>
            </div>

            {artifacts.length === 0 ? (
              <p className="text-xs text-[#94A3B8]">No artifacts uploaded for this asset yet.</p>
            ) : (
              <div className="space-y-2">
                {artifacts.map((art) => {
                  const isActiveBaseline = baselines.some(
                    (b) => b.artifact_id === art.id && b.status === "active"
                  );
                  return (
                    <div
                      key={art.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded border border-[#263547] bg-[#0B111B] p-3 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 font-semibold">
                          <span>{art.version_label}</span>
                          <span className="rounded border border-[#263547] px-2 py-0.5 font-mono text-[10px] text-[#E8B35A]">
                            {art.state}
                          </span>
                          <span className="rounded border border-[#263547] px-2 py-0.5 font-mono text-[10px] text-[#94A3B8]">
                            {art.inspection_json?.completeness_status ?? "unknown"}
                          </span>
                          {isActiveBaseline && (
                            <span className="inline-flex items-center gap-1 rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 px-2 py-0.5 text-[10px] text-[#54D9BB]">
                              <CheckCircle2 className="h-3 w-3" /> Active Baseline
                            </span>
                          )}
                        </div>
                        <div className="font-mono text-[11px] text-[#94A3B8]">
                          sha256: {art.sha256} ({art.byte_size} B)
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={runningAssurance}
                          onClick={() => void handleRunAssurance(art.id)}
                          className="rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 px-2.5 py-1 text-xs text-[#54D9BB] disabled:opacity-50"
                        >
                          Run Assurance (S3)
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDownload(art.id, art.version_label)}
                          className="inline-flex items-center gap-1 rounded border border-[#263547] bg-[#141F2E] px-2.5 py-1 text-xs text-[#54D9BB]"
                        >
                          <Download className="h-3 w-3" /> Download
                        </button>
                        {art.state === "pending_review" &&
                          ["reviewer", "approver", "admin"].includes(member.role) && (
                            <>
                              <button
                                type="button"
                                onClick={() =>
                                  void handleApproval(
                                    art.id,
                                    "approved",
                                    ["approver", "admin"].includes(member.role)
                                  )
                                }
                                className="rounded bg-[#54D9BB] px-2.5 py-1 text-xs font-semibold text-[#0B111B]"
                              >
                                {["approver", "admin"].includes(member.role) ? "Approve & Promote" : "Approve"}
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleApproval(art.id, "rejected", false)}
                                className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 px-2.5 py-1 text-xs text-[#FF7777]"
                              >
                                Reject
                              </button>
                            </>
                          )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Semantic Comparison & Audit */}
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
              <div className="flex items-center gap-2">
                <FileDiff className="h-4 w-4 text-[#54D9BB]" />
                <h3 className="text-sm font-semibold">4. Semantic Configuration Comparison</h3>
              </div>
              <form onSubmit={(e) => void handleCompare(e)} className="grid gap-2 sm:grid-cols-3">
                <select
                  value={baseCompareId}
                  onChange={(e) => setBaseCompareId(e.target.value)}
                  className="rounded border border-[#263547] bg-[#0B111B] px-2 py-1.5 text-xs"
                >
                  <option value="">Baseline artifact...</option>
                  {artifacts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.version_label}
                    </option>
                  ))}
                </select>
                <select
                  value={candCompareId}
                  onChange={(e) => setCandCompareId(e.target.value)}
                  className="rounded border border-[#263547] bg-[#0B111B] px-2 py-1.5 text-xs"
                >
                  <option value="">Candidate artifact...</option>
                  {artifacts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.version_label}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={!baseCompareId || !candCompareId}
                  className="rounded bg-[#54D9BB] px-3 py-1.5 text-xs font-semibold text-[#0B111B] disabled:opacity-50"
                >
                  Compare
                </button>
              </form>
              {compareResult && (
                <div className="rounded border border-[#263547] bg-[#0B111B] p-3 font-mono text-[11px] text-[#94A3B8] space-y-1.5">
                  <div>I/O Variable Changes: {compareResult.semantic_io_changes.length}</div>
                  <div>Modbus Config Changes: {compareResult.modbus_config_changes.length}</div>
                  {compareResult.st_unified_diff.length > 0 && (
                    <pre className="max-h-40 overflow-auto text-[10px] text-[#E2E8F0]">
                      {compareResult.st_unified_diff.join("\n")}
                    </pre>
                  )}
                  <div className="text-[10px]">{compareResult.note}</div>
                </div>
              )}
            </section>

            <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-3">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-[#54D9BB]" />
                <h3 className="text-sm font-semibold">5. Organization Audit Trail</h3>
              </div>
              {auditEvents.length === 0 ? (
                <p className="text-xs text-[#94A3B8]">
                  {["reviewer", "approver", "admin"].includes(member.role)
                    ? "No audit events recorded yet."
                    : "Audit history requires Reviewer, Approver, or Admin role."}
                </p>
              ) : (
                <div className="max-h-52 space-y-1.5 overflow-auto">
                  {auditEvents.map((ev) => (
                    <div
                      key={ev.id}
                      className="flex items-center justify-between rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1.5 font-mono text-[11px]"
                    >
                      <span className="text-[#E2E8F0]">{ev.action}</span>
                      <span className="text-[#54D9BB]">{ev.outcome}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Sprint S3 Recovery Assurance Result */}
          {assuranceResult && (
            <section className="rounded-lg border border-[#263547] bg-[#141F2E] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">6. Recovery Assurance Run (S3)</h3>
                <span
                  className={`rounded border px-2.5 py-1 font-mono text-xs ${
                    assuranceResult.decision === "RECOMMENDED"
                      ? "border-[#54D9BB]/40 bg-[#54D9BB]/10 text-[#54D9BB]"
                      : assuranceResult.decision === "REJECTED"
                      ? "border-[#FF7777]/40 bg-[#FF7777]/10 text-[#FF7777]"
                      : "border-[#E8B35A]/40 bg-[#E8B35A]/10 text-[#E8B35A]"
                  }`}
                >
                  {assuranceResult.decision}
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {assuranceResult.stages.map((st) => (
                  <span
                    key={st.stage}
                    className="rounded border border-[#263547] bg-[#0B111B] px-2.5 py-1 font-mono text-[11px] text-[#E2E8F0]"
                  >
                    {st.stage}: {st.status}
                  </span>
                ))}
              </div>
              {assuranceResult.cosim_results && assuranceResult.cosim_results.length > 0 && (
                <div className="grid gap-2 sm:grid-cols-3 text-xs">
                  {assuranceResult.cosim_results.map((cr) => {
                    const last = cr.trace?.[cr.trace.length - 1]?.after;
                    return (
                      <div key={cr.scenario} className="rounded border border-[#263547] bg-[#0B111B] p-2.5 font-mono text-[11px]">
                        <div className="text-[#E2E8F0]">{cr.scenario} ({cr.cosim_status})</div>
                        {last && (
                          <div className="mt-1 text-[#94A3B8]">
                            V=[{last.vm_pu_min}, {last.vm_pu_max ?? last.vm_pu_min}] pu | Load={last.line_loading_max_pct}%
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
              <div className="rounded border border-[#263547] bg-[#0B111B] p-2.5 font-mono text-[11px] text-[#94A3B8]">
                report_hash: {assuranceResult.report_hash}
              </div>
              {assuranceResult.findings.length > 0 && (
                <div className="space-y-1.5 text-xs">
                  {assuranceResult.findings.map((f, i) => (
                    <div key={i} className="rounded border border-[#E8B35A]/30 bg-[#0B111B] p-2 text-[#E8B35A]">
                      <div>
                        <span className="font-mono font-semibold">{f.check_id}:</span> {f.message}
                      </div>
                      {f.remedy_text && (
                        <div className="mt-0.5 text-[11px] text-[#94A3B8]">Remedy: {f.remedy_text}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleDownloadSignedReport()}
                  className="inline-flex items-center gap-1 rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#54D9BB]"
                >
                  <Download className="h-3.5 w-3.5" /> Download Signed Report
                </button>
                <button
                  type="button"
                  onClick={() => void handleVerifySignedReport()}
                  className="rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                >
                  Verify Report Signature
                </button>
                {["approver", "admin"].includes(member.role) && (
                  <>
                    <button
                      type="button"
                      disabled={assuranceResult.decision !== "RECOMMENDED"}
                      onClick={() => void handleHumanDecision("approved_for_reviewed_recovery")}
                      className="rounded bg-[#54D9BB] px-3 py-1.5 text-xs font-semibold text-[#0B111B] disabled:opacity-40"
                    >
                      Approve Recovery (Human Review)
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleHumanDecision("declined")}
                      className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 px-3 py-1.5 text-xs text-[#FF7777]"
                    >
                      Decline Recovery
                    </button>
                  </>
                )}
              </div>
              {reportVerifyMsg && <div className="text-xs text-[#54D9BB]">{reportVerifyMsg}</div>}
              {humanDecisionMsg && <div className="text-xs text-[#54D9BB]">{humanDecisionMsg}</div>}
            </section>
          )}
        </>
      )}
    </div>
  );
}
