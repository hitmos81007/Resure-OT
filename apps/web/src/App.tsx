import React, { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import { KeyRound, ShieldCheck } from "lucide-react";
import { AuthLanding } from "./AuthLanding";
import { Dashboard } from "./Dashboard";
import { PublicDemoLab } from "./PublicDemoLab";
import { supabase } from "./supabaseClient";

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [showPublicDemo, setShowPublicDemo] = useState(false);
  const [passwordRecoveryMode, setPasswordRecoveryMode] = useState(
    () => typeof window !== "undefined" && window.location.hash.includes("type=recovery")
  );
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [recoveryLoading, setRecoveryLoading] = useState(false);
  const [recoveryError, setRecoveryError] = useState<string | null>(null);
  const [recoveryNotice, setRecoveryNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!supabase) return;
    void supabase.auth.getSession().then(({ data }) => setSession(data.session ?? null));
    const { data: sub } = supabase.auth.onAuthStateChange((event, nextSession) => {
      setSession(nextSession);
      if (event === "PASSWORD_RECOVERY") {
        setPasswordRecoveryMode(true);
        setShowPublicDemo(false);
      } else if (event === "SIGNED_OUT") {
        setPasswordRecoveryMode(false);
      } else if (nextSession) {
        setShowPublicDemo(false);
      }
    });
    return () => sub.subscription.unsubscribe();
  }, []);

  async function handleUpdatePassword(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setRecoveryError(null);
    setRecoveryNotice(null);
    if (newPassword.length < 8) {
      setRecoveryError("Password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setRecoveryError("Passwords do not match.");
      return;
    }
    setRecoveryLoading(true);
    const { error } = await supabase.auth.updateUser({ password: newPassword });
    setRecoveryLoading(false);
    if (error) {
      setRecoveryError(error.message);
      return;
    }
    setRecoveryNotice("Password updated successfully.");
    setPasswordRecoveryMode(false);
    setNewPassword("");
    setConfirmNewPassword("");
    if (window.location.hash.includes("type=recovery")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }

  if (passwordRecoveryMode && session) {
    return (
      <div className="min-h-screen bg-[#0B111B] text-[#E2E8F0] flex flex-col">
        <div className="border-b border-[#263547] bg-[#141F2E] px-4 py-2 text-center text-xs text-[#94A3B8]">
          Controlled benchmark lab — not connected to a production grid.
        </div>
        <div className="flex-1 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-xl border border-[#263547] bg-[#141F2E] p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#54D9BB]" />
              <span className="font-semibold">ReSure-OT</span>
            </div>
            <div className="flex items-center gap-2 text-sm font-semibold">
              <KeyRound className="h-4 w-4 text-[#54D9BB]" />
              Set New Password
            </div>
            <p className="text-xs text-[#94A3B8]">
              Enter a new password for <span className="font-mono text-[#E2E8F0]">{session.user.email}</span>.
            </p>
            {recoveryError && (
              <div className="rounded border border-[#FF7777]/40 bg-[#FF7777]/10 p-3 text-xs text-[#FF7777]">
                {recoveryError}
              </div>
            )}
            {recoveryNotice && (
              <div className="rounded border border-[#54D9BB]/40 bg-[#54D9BB]/10 p-3 text-xs text-[#54D9BB]">
                {recoveryNotice}
              </div>
            )}
            <form onSubmit={(e) => void handleUpdatePassword(e)} className="space-y-3">
              <label className="block text-xs">
                <span className="text-[#94A3B8]">New Password</span>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm"
                />
              </label>
              <label className="block text-xs">
                <span className="text-[#94A3B8]">Confirm New Password</span>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  className="mt-1 w-full rounded border border-[#263547] bg-[#0B111B] px-3 py-2 text-sm"
                />
              </label>
              <button
                type="submit"
                disabled={recoveryLoading}
                className="w-full rounded-md bg-[#54D9BB] py-2 text-xs font-semibold text-[#0B111B] disabled:opacity-50"
              >
                {recoveryLoading ? "Updating Password..." : "Update Password & Continue"}
              </button>
              <button
                type="button"
                onClick={() => setPasswordRecoveryMode(false)}
                className="w-full text-center text-xs text-[#94A3B8] hover:text-[#E2E8F0]"
              >
                Cancel
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  if (session) {
    return <Dashboard session={session} />;
  }

  if (showPublicDemo) {
    return <PublicDemoLab onBackToAuth={() => setShowPublicDemo(false)} />;
  }

  return (
    <AuthLanding
      onExploreDemo={() => setShowPublicDemo(true)}
      onAuthenticated={() => {
        if (supabase) {
          void supabase.auth.getSession().then(({ data }) => setSession(data.session ?? null));
        }
      }}
    />
  );
}

export default App;
