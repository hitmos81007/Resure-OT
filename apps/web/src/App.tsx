import { useEffect, useState } from "react";
import { Session } from "@supabase/supabase-js";
import { AuthLanding } from "./AuthLanding";
import { Dashboard } from "./Dashboard";
import { PublicDemoLab } from "./PublicDemoLab";
import { supabase } from "./supabaseClient";

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [showPublicDemo, setShowPublicDemo] = useState(false);

  useEffect(() => {
    if (!supabase) return;
    void supabase.auth.getSession().then(({ data }) => setSession(data.session ?? null));
    const { data: sub } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      if (nextSession) {
        setShowPublicDemo(false);
      }
    });
    return () => sub.subscription.unsubscribe();
  }, []);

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
