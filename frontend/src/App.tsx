import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api/client";
import { LoginPage } from "./pages/LoginPage";
import { SharePage } from "./pages/SharePage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { isSharePath } from "./shareTarget";

export function App() {
  const qc = useQueryClient();
  const sessionQuery = useQuery({
    queryKey: ["session"],
    queryFn: api.getSession,
    retry: false,
  });

  useEffect(() => {
    function onUnauthorized() {
      qc.setQueryData(["session"], { auth_required: true, authenticated: false });
    }
    window.addEventListener("lifeorg:unauthorized", onUnauthorized);
    return () => window.removeEventListener("lifeorg:unauthorized", onUnauthorized);
  }, [qc]);

  if (sessionQuery.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading…
      </div>
    );
  }

  const session = sessionQuery.data;
  if (session?.auth_required && !session.authenticated) {
    return (
      <LoginPage
        onLoggedIn={() => {
          qc.setQueryData(["session"], { auth_required: true, authenticated: true });
          qc.invalidateQueries();
        }}
      />
    );
  }

  if (isSharePath(window.location.pathname)) {
    return <SharePage />;
  }

  return (
    <WorkspacePage
      authRequired={Boolean(session?.auth_required)}
      onLogout={async () => {
        await api.logout();
        qc.setQueryData(["session"], {
          auth_required: Boolean(session?.auth_required),
          authenticated: !session?.auth_required,
        });
        qc.clear();
      }}
    />
  );
}
