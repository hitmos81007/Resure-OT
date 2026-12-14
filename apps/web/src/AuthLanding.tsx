import React, { useState } from "react";
import { ArrowRight, FlaskConical, Lock, ShieldCheck } from "lucide-react";
import { isSupabaseClientConfigured, supabase } from "./supabaseClient";
import { API_BASE_URL } from "./api";

type AuthMode = "signin" | "signup" | "forgot";

export function AuthLanding({
  onExploreDemo,
  onAuthenticated,
}: {
  onExploreDemo: () => void;
  onAuthenticated: () => void;
}) {
  const [mode, setMode] = useState<AuthMode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("OT Control Engineer");
  const [industrySector, setIndustrySector] = useState("Power Distribution & Microgrids");
  const [orgMode, setOrgMode] = useState<"create" | "join">("create");
  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setLoading(true);
    setError(null);
    setNotice(null);
    const { data, error: err } = await supabase.auth.signInWithPassword({ email, password });
    setLoading(false);
    if (err) {
      setError(err.message);
      return;
    }
    if (data.session) {
      onAuthenticated();
    }
  }

  async function handleSignUp(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setError(null);
    setNotice(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    const slug = (orgSlug || orgName)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    if (!slug) {
      setError("Provide a valid organization name or slug.");
      return;
    }

    setLoading(true);
    localStorage.setItem(
      "resure_pending_onboarding",
      JSON.stringify({
        full_name: fullName,
        designation,
        industry_sector: industrySector,
        org_name: orgName || slug,
        org_slug: slug,
        org_mode: orgMode,
      })
    );
    const { data, error: err } = await supabase.auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo: window.location.origin,
        data: {
          full_name: fullName,
          designation,
          industry_sector: industrySector,
          org_name: orgName || slug,
          org_slug: slug,
          org_mode: orgMode,
        },
      },
    });
    if (err) {
      setLoading(false);
      setError(err.message);
      return;
    }

    if (data.session?.access_token) {
      const endpoint =
        orgMode === "create" ? "/api/v1/onboarding/register-org" : "/api/v1/onboarding/request-access";
      const body =
        orgMode === "create"
          ? { full_name: fullName, designation, industry_sector: industrySector, org_name: orgName || slug, org_slug: slug }
          : { full_name: fullName, designation, industry_sector: industrySector, org_slug: slug };

      const resp = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${data.session.access_token}`,
        },
        body: JSON.stringify(body),
      });
      setLoading(false);
      if (!resp.ok) {
        const errBody = (await resp.json().catch(() => ({}))) as { detail?: string; message?: string };
        setError(errBody.detail || errBody.message || "Organization onboarding failed.");
        return;
      }
      if (orgMode === "join") {
        localStorage.removeItem("resure_pending_onboarding");
        setNotice("Access request submitted to organization administrator. Sign in once approved.");
        return;
      }
      localStorage.removeItem("resure_pending_onboarding");
      onAuthenticated();
      return;
    }

    setLoading(false);
    setNotice("Verification email sent. Confirm your email address, then sign in to complete onboarding.");
    setMode("signin");
  }

  async function handleForgotPassword(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setLoading(true);
    setError(null);
    setNotice(null);
    const { error: err } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: window.location.origin,
    });
    setLoading(false);
    if (err) {
      setError(err.message);
    } else {
      setNotice("Password recovery instructions sent if an account exists for this email.");
    }
  }

  return (
    <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0] flex flex-col">
      <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-2 text-center text-xs text-[#94A3B8]">
        Controlled benchmark lab — not connected to a production grid.
      </div>

      <main className="mx-auto flex w-full max-w-6xl flex-1 items-center px-4 py-10">
        <div className="grid w-full gap-10 lg:grid-cols-2 lg:items-center">
          {/* Left: Product Positioning */}
          <div className="space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#54D9BB]/30 bg-[#54D9BB]/10 px-3 py-1 text-xs font-medium text-[#54D9BB]">
              <ShieldCheck className="h-4 w-4" />
              Industrial Cyber-Physical Recovery Assurance
            </div>

            <div className="space-y-3">
              <h1 className="text-4xl font-bold tracking-tight text-[#E2E8F0]">ReSure-OT</h1>
              <p className="text-lg font-medium text-[#54D9BB]">
                Don&apos;t just restore. Restore with confidence.
              </p>
              <p className="max-w-xl text-sm leading-relaxed text-[#94A3B8]">
                Verify cryptographic provenance, inspect OpenPLC control artifacts, compare against approved
                baselines, and validate cyber-physical grid behaviour before authorized human restoration.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-3 text-xs">
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-3.5">
                <div className="font-semibold text-[#E2E8F0]">Cryptographic Trust</div>
                <p className="mt-1 text-[#94A3B8]">SHA-256 &amp; Ed25519 signed manifests with tamper rejection.</p>
              </div>
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-3.5">
                <div className="font-semibold text-[#E2E8F0]">Isolated Execution</div>
                <p className="mt-1 text-[#94A3B8]">OpenPLC Runtime v4 sandbox coupled via Modbus TCP.</p>
              </div>
              <div className="rounded-lg border border-[#263547] bg-[#141F2E] p-3.5">
                <div className="font-semibold text-[#E2E8F0]">Grid Verification</div>
                <p className="mt-1 text-[#94A3B8]">SimBench &amp; pandapower AC load-flow policy checks.</p>
              </div>
            </div>

            <div className="pt-2">
              <button
                type="button"
                onClick={onExploreDemo}
                className="inline-flex items-center gap-2 rounded-lg border border-[#263547] bg-[#141F2E] px-4 py-2.5 text-xs font-semibold text-[#54D9BB] hover:border-[#54D9BB]/60"
              >
                <FlaskConical className="h-4 w-4" />
                Explore Public Laboratory Demo
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <p className="mt-2 text-[11px] text-[#94A3B8]">
                Isolated public sandbox with vetted benchmark models and non-executing integrity checks.
              </p>
            </div>
          </div>

          {/* Right: Authentication Card */}
          <div className="rounded-xl border border-[#263547] bg-[#141F2E] p-6 shadow-xl">
            <div className="flex items-center justify-between border-b border-[#263547] pb-4">
              <div className="flex items-center gap-2">
                <Lock className="h-4 w-4 text-[#54D9BB]" />
                <span className="text-sm font-semibold">Operator Workspace Access</span>
              </div>
              <div className="flex gap-1 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setError(null);
                  }}
                  className={`rounded px-2.5 py-1 ${
                    mode === "signin" ? "bg-[#54D9BB] font-semibold text-[#0B111B]" : "text-[#94A3B8]"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("signup");
                    setError(null);
                  }}
                  className={`rounded px-2.5 py-1 ${
                    mode === "signup" ? "bg-[#54D9BB] font-semibold text-[#0B111B]" : "text-[#94A3B8]"
                  }`}
                >
                  Sign Up
                </button>
              </div>
            </div>

            {!isSupabaseClientConfigured && (
              <div className="mt-4 rounded border border-[#E8B35A]/40 bg-[#E8B35A]/10 p-3 text-xs text-[#E8B35A]">
                Authentication service is not configured in this environment. Use the Public Laboratory Demo.
              </div>
            )}

            {error && (
              <div className="mt-4 rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
                {error}
              </div>
            )}
            {notice && (
              <div className="mt-4 rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 p-3 text-xs text-[#54D9BB]">
                {notice}
              </div>
            )}

            {mode === "signin" && (
              <form onSubmit={(e) => void handleSignIn(e)} className="mt-5 space-y-4">
                <label className="block text-xs">
                  <span className="text-[#94A3B8]">Work Email</span>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="engineer@utility-lab.org"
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
                <div className="flex items-center justify-between text-xs">
                  <button
                    type="button"
                    onClick={() => setMode("forgot")}
                    className="text-[#54D9BB] hover:underline"
                  >
                    Forgot password?
                  </button>
                </div>
                <button
                  type="submit"
                  disabled={loading || !isSupabaseClientConfigured}
                  className="w-full rounded-md bg-[#54D9BB] px-4 py-2.5 text-xs font-semibold text-[#0B111B] hover:bg-[#54D9BB]/90 disabled:opacity-50"
                >
                  {loading ? "Signing in..." : "Sign In to Workspace"}
                </button>
              </form>
            )}

            {mode === "signup" && (
              <form onSubmit={(e) => void handleSignUp(e)} className="mt-4 space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Full Name</span>
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Work Email</span>
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Designation</span>
                    <input
                      type="text"
                      required
                      value={designation}
                      onChange={(e) => setDesignation(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Industry Sector</span>
                    <input
                      type="text"
                      required
                      value={industrySector}
                      onChange={(e) => setIndustrySector(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                </div>

                <div className="flex gap-3 text-xs pt-1">
                  <label className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      checked={orgMode === "create"}
                      onChange={() => setOrgMode("create")}
                      className="accent-[#54D9BB]"
                    />
                    Create Private Lab Organization
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      checked={orgMode === "join"}
                      onChange={() => setOrgMode("join")}
                      className="accent-[#54D9BB]"
                    />
                    Request Access to Existing Org
                  </label>
                </div>

                {orgMode === "create" ? (
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Organization Name</span>
                    <input
                      type="text"
                      required
                      value={orgName}
                      onChange={(e) => setOrgName(e.target.value)}
                      placeholder="Microgrid Security Lab"
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                ) : (
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Existing Organization Slug</span>
                    <input
                      type="text"
                      required
                      value={orgSlug}
                      onChange={(e) => setOrgSlug(e.target.value)}
                      placeholder="resure-lab-a"
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 font-mono text-xs text-[#E2E8F0]"
                    />
                  </label>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Password</span>
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="text-[#94A3B8]">Confirm Password</span>
                    <input
                      type="password"
                      required
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-1.5 text-xs text-[#E2E8F0]"
                    />
                  </label>
                </div>

                <button
                  type="submit"
                  disabled={loading || !isSupabaseClientConfigured}
                  className="w-full rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B] hover:bg-[#54D9BB]/90 disabled:opacity-50"
                >
                  {loading ? "Creating Account..." : "Create Account"}
                </button>
              </form>
            )}

            {mode === "forgot" && (
              <form onSubmit={(e) => void handleForgotPassword(e)} className="mt-5 space-y-4">
                <label className="block text-xs">
                  <span className="text-[#94A3B8]">Work Email</span>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm text-[#E2E8F0]"
                  />
                </label>
                <button
                  type="submit"
                  disabled={loading || !isSupabaseClientConfigured}
                  className="w-full rounded-md bg-[#54D9BB] px-4 py-2 text-xs font-semibold text-[#0B111B]"
                >
                  {loading ? "Sending..." : "Send Password Recovery Email"}
                </button>
                <button
                  type="button"
                  onClick={() => setMode("signin")}
                  className="w-full text-center text-xs text-[#94A3B8] hover:text-[#E2E8F0]"
                >
                  Back to Sign In
                </button>
              </form>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
