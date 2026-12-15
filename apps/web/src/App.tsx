import React, { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import { KeyRound } from "lucide-react";
import { AuthLanding } from "./AuthLanding";
import { Dashboard } from "./Dashboard";
import { PublicDemoLab } from "./PublicDemoLab";
import {
  AlertBanner,
  BrandLogo,
  LabBoundaryBanner,
  SurfaceCard,
  btnPrimaryClass,
  inputClass,
} from "./components/ui";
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
      <div className="min-h-screen bg-[#F5F7FA] text-[#0F172A] flex flex-col">
        <LabBoundaryBanner />
        <div className="flex-1 flex items-center justify-center p-4">
          <SurfaceCard className="w-full max-w-md p-6 space-y-4 shadow-md">
            <BrandLogo />
            <div className="flex items-center gap-2 border-t border-[#E2E8F0] pt-4 text-sm font-semibold text-[#0F172A]">
              <KeyRound className="h-4 w-4 text-[#2563EB]" />
              Set New Password
            </div>
            <p className="text-xs text-[#64748B]">
              Enter a new password for{" "}
              <span className="font-mono font-medium text-[#0F172A]">{session.user.email}</span>.
            </p>
            {recoveryError && <AlertBanner tone="error">{recoveryError}</AlertBanner>}
            {recoveryNotice && <AlertBanner tone="success">{recoveryNotice}</AlertBanner>}
            <form onSubmit={(e) => void handleUpdatePassword(e)} className="space-y-3">
              <label className="block text-xs">
                <span className="font-medium text-[#0F172A]">New Password</span>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className={`mt-1 ${inputClass}`}
                />
              </label>
              <label className="block text-xs">
                <span className="font-medium text-[#0F172A]">Confirm New Password</span>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  className={`mt-1 ${inputClass}`}
                />
              </label>
              <button type="submit" disabled={recoveryLoading} className={`w-full ${btnPrimaryClass}`}>
                {recoveryLoading ? "Updating Password..." : "Update Password & Continue"}
              </button>
              <button
                type="button"
                onClick={() => setPasswordRecoveryMode(false)}
                className="w-full text-center text-xs font-medium text-[#64748B] hover:text-[#0F172A]"
              >
                Cancel
              </button>
            </form>
          </SurfaceCard>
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
