import { useEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { useSession } from "@/lib/session";

/**
 * Gate for authenticated pages. It only decides where to send the browser; the
 * API enforces access on every request, so a bypassed gate reveals nothing.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  const accessToken = useSession((state) => state.accessToken);

  useEffect(() => {
    if (!accessToken) {
      document.title = "AEGIS AI · Sign in";
    }
  }, [accessToken]);

  if (!accessToken) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}
