import React, { useState } from "react";
import {
  Activity,
  ArrowRight,
  Cpu,
  Database,
  FlaskConical,
  Lock,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { isSupabaseClientConfigured, supabase } from "./supabaseClient";
import { API_BASE_URL } from "./api";
import {
  AlertBanner,
  BrandLogo,
  LabBoundaryBanner,
  SurfaceCard,
  btnPrimaryClass,
  btnSecondaryClass,
  inputClass,
} from "./components/ui";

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
    const { error: err } = await supabase.auth.signInWithPassword({ email, password });
    setLoading(false);
    if (err) {
      setError(err.message);
      return;
    }
    onAuthenticated();
  }

  async function handleSignUp(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setError(null);
    setNotice(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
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
    <div className="min-h-screen bg-[#FFFFFF] text-[#0F172A] flex flex-col">
      <LabBoundaryBanner />

      {/* Top Enterprise Header */}
      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 sm:px-6 py-3.5">
          <BrandLogo />
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onExploreDemo}
              className={btnSecondaryClass}
            >
              <FlaskConical className="h-3.5 w-3.5 text-[#2563EB]" />
              <span className="hidden sm:inline">Public Lab Demo</span>
              <span className="sm:hidden">Demo</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Hero & Workspace Access */}
      <main className="flex-1 bg-gradient-to-b from-[#FFFFFF] to-[#F5F7FA] py-10 sm:py-14">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 sm:px-6 lg:grid-cols-12">
          {/* Left: Product Positioning */}
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#BFDBFE] bg-[#EFF6FF] px-3 py-1 text-xs font-semibold text-[#1D4ED8]">
              <ShieldCheck className="h-3.5 w-3.5" />
              Industrial Cyber-Physical Recovery Assurance
            </div>

            <div className="space-y-3">
              <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-[#0F172A]">
                ReSure-OT
              </h1>
              <p className="text-lg sm:text-xl font-semibold text-[#2563EB]">
                Don&apos;t just restore. Restore with confidence.
              </p>
              <p className="max-w-xl text-sm leading-relaxed text-[#64748B]">
                Verify cryptographic provenance, inspect OpenPLC control artifacts, compare against
                approved baselines, and validate cyber-physical grid behaviour before authorized
                human restoration.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-3 text-xs">
              <SurfaceCard className="p-4">
                <div className="font-semibold text-[#0F172A]">Cryptographic Trust</div>
                <p className="mt-1 text-[#64748B]">
                  SHA-256 &amp; Ed25519 signed manifests with tamper rejection.
                </p>
              </SurfaceCard>
              <SurfaceCard className="p-4">
                <div className="font-semibold text-[#0F172A]">Isolated Execution</div>
                <p className="mt-1 text-[#64748B]">
                  OpenPLC Runtime v4 sandbox coupled via Modbus TCP.
                </p>
              </SurfaceCard>
              <SurfaceCard className="p-4">
                <div className="font-semibold text-[#0F172A]">Grid Verification</div>
                <p className="mt-1 text-[#64748B]">
                  SimBench &amp; pandapower AC load-flow policy checks.
                </p>
              </SurfaceCard>
            </div>

            <div className="pt-1">
              <button
                type="button"
                onClick={onExploreDemo}
                className="inline-flex items-center gap-2 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] px-4 py-2.5 text-xs font-semibold text-[#1D4ED8] transition hover:bg-[#DBEAFE]"
              >
                <FlaskConical className="h-4 w-4" />
                Explore Public Laboratory Demo
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <p className="mt-2 text-xs text-[#64748B]">
                Isolated public sandbox with vetted benchmark models and non-executing integrity checks.
              </p>
            </div>
          </div>

          {/* Right: Authentication Card */}
          <div className="lg:col-span-5">
            <SurfaceCard className="p-6 shadow-md">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-4">
                <div className="flex items-center gap-2">
                  <Lock className="h-4 w-4 text-[#2563EB]" />
                  <span className="text-sm font-semibold text-[#0F172A]">Operator Workspace Access</span>
                </div>
                <div className="flex rounded-lg bg-[#F5F7FA] p-1 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setMode("signin");
                      setError(null);
                    }}
                    className={`rounded-md px-2.5 py-1 font-semibold transition ${
                      mode === "signin"
                        ? "bg-[#FFFFFF] text-[#0F172A] shadow-2xs"
                        : "text-[#64748B] hover:text-[#0F172A]"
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
                    className={`rounded-md px-2.5 py-1 font-semibold transition ${
                      mode === "signup"
                        ? "bg-[#FFFFFF] text-[#0F172A] shadow-2xs"
                        : "text-[#64748B] hover:text-[#0F172A]"
                    }`}
                  >
                    Sign Up
                  </button>
                </div>
              </div>

              {!isSupabaseClientConfigured && (
                <div className="mt-4">
                  <AlertBanner tone="warning">
                    Authentication service is not configured in this environment. Use the Public Laboratory Demo.
                  </AlertBanner>
                </div>
              )}

              {error && (
                <div className="mt-4">
                  <AlertBanner tone="error">{error}</AlertBanner>
                </div>
              )}
              {notice && (
                <div className="mt-4">
                  <AlertBanner tone="success">{notice}</AlertBanner>
                </div>
              )}

              {mode === "signin" && (
                <form onSubmit={(e) => void handleSignIn(e)} className="mt-5 space-y-4">
                  <label className="block text-xs">
                    <span className="font-medium text-[#0F172A]">Work Email</span>
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="engineer@utility-lab.org"
                      className={`mt-1 ${inputClass}`}
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="font-medium text-[#0F172A]">Password</span>
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className={`mt-1 ${inputClass}`}
                    />
                  </label>
                  <div className="flex items-center justify-between text-xs">
                    <button
                      type="button"
                      onClick={() => setMode("forgot")}
                      className="font-medium text-[#2563EB] hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <button
                    type="submit"
                    disabled={loading || !isSupabaseClientConfigured}
                    className={`w-full py-2.5 ${btnPrimaryClass}`}
                  >
                    {loading ? "Signing in..." : "Sign In to Workspace"}
                  </button>
                </form>
              )}

              {mode === "signup" && (
                <form onSubmit={(e) => void handleSignUp(e)} className="mt-5 space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Full Name</span>
                      <input
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Ada Lovelace"
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Work Email</span>
                      <input
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="ada@utility-lab.org"
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Designation</span>
                      <input
                        type="text"
                        required
                        value={designation}
                        onChange={(e) => setDesignation(e.target.value)}
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Industry Sector</span>
                      <input
                        type="text"
                        required
                        value={industrySector}
                        onChange={(e) => setIndustrySector(e.target.value)}
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                  </div>

                  <div className="flex gap-2 pt-1 text-xs">
                    <button
                      type="button"
                      onClick={() => setOrgMode("create")}
                      className={`flex-1 rounded-lg border py-1.5 font-medium transition ${
                        orgMode === "create"
                          ? "border-[#2563EB] bg-[#EFF6FF] text-[#1D4ED8]"
                          : "border-[#E2E8F0] bg-[#FFFFFF] text-[#64748B]"
                      }`}
                    >
                      Create Private Org
                    </button>
                    <button
                      type="button"
                      onClick={() => setOrgMode("join")}
                      className={`flex-1 rounded-lg border py-1.5 font-medium transition ${
                        orgMode === "join"
                          ? "border-[#2563EB] bg-[#EFF6FF] text-[#1D4ED8]"
                          : "border-[#E2E8F0] bg-[#FFFFFF] text-[#64748B]"
                      }`}
                    >
                      Request Existing Org
                    </button>
                  </div>

                  {orgMode === "create" ? (
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Organization Name</span>
                      <input
                        type="text"
                        required
                        value={orgName}
                        onChange={(e) => setOrgName(e.target.value)}
                        placeholder="North Grid Automation Lab"
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                  ) : (
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Existing Organization Slug</span>
                      <input
                        type="text"
                        required
                        value={orgSlug}
                        onChange={(e) => setOrgSlug(e.target.value)}
                        placeholder="resure-lab-a"
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                  )}

                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Password (min 8 chars)</span>
                      <input
                        type="password"
                        required
                        minLength={8}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                    <label className="block text-xs">
                      <span className="font-medium text-[#0F172A]">Confirm Password</span>
                      <input
                        type="password"
                        required
                        minLength={8}
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        className={`mt-1 ${inputClass}`}
                      />
                    </label>
                  </div>

                  <button
                    type="submit"
                    disabled={loading || !isSupabaseClientConfigured}
                    className={`w-full py-2.5 ${btnPrimaryClass}`}
                  >
                    {loading ? "Creating Account..." : "Create Account"}
                  </button>
                </form>
              )}

              {mode === "forgot" && (
                <form onSubmit={(e) => void handleForgotPassword(e)} className="mt-5 space-y-4">
                  <label className="block text-xs">
                    <span className="font-medium text-[#0F172A]">Work Email</span>
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className={`mt-1 ${inputClass}`}
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={loading || !isSupabaseClientConfigured}
                    className={`w-full py-2.5 ${btnPrimaryClass}`}
                  >
                    {loading ? "Sending..." : "Send Password Recovery Email"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setMode("signin")}
                    className="w-full text-center text-xs font-medium text-[#64748B] hover:text-[#0F172A]"
                  >
                    Back to Sign In
                  </button>
                </form>
              )}
            </SurfaceCard>
          </div>
        </div>
      </main>

      {/* Architecture & Operating Boundaries Strip */}
      <section className="border-t border-[#E2E8F0] bg-[#0F172A] py-8 text-white">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 space-y-5">
          <div className="text-center text-[11px] font-semibold tracking-widest text-[#94A3B8] uppercase">
            Laboratory Architecture &amp; Operating Boundaries
          </div>
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 text-center text-xs">
            {[
              { icon: <Lock className="h-4 w-4 text-[#60A5FA]" />, title: "Supabase Auth", desc: "Verified JWT sessions" },
              { icon: <Database className="h-4 w-4 text-[#60A5FA]" />, title: "PostgreSQL + RLS", desc: "Tenant-isolated vault" },
              { icon: <ShieldCheck className="h-4 w-4 text-[#60A5FA]" />, title: "Ed25519 Trust", desc: "Signed manifests & reports" },
              { icon: <Cpu className="h-4 w-4 text-[#60A5FA]" />, title: "OpenPLC v4", desc: "Isolated sandbox runner" },
              { icon: <Activity className="h-4 w-4 text-[#60A5FA]" />, title: "SimBench Grid", desc: "AC load-flow validation" },
              { icon: <UserCheck className="h-4 w-4 text-[#60A5FA]" />, title: "Human Review", desc: "No autonomous restore" },
            ].map((item) => (
              <div
                key={item.title}
                className="rounded-lg border border-white/10 bg-white/5 p-3.5 flex flex-col items-center gap-1.5"
              >
                {item.icon}
                <div className="font-semibold text-white">{item.title}</div>
                <div className="text-[11px] text-[#94A3B8]">{item.desc}</div>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
