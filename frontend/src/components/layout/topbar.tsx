import { LogOut, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useSystemInfo } from "@/hooks/use-system";
import { apiPost } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useUiStore } from "@/store/ui";

export function Topbar() {
  const navigate = useNavigate();
  const { toggleSidebar, sidebarCollapsed } = useUiStore();
  const { data } = useSystemInfo();
  const { user, organization, role, refreshToken, clear } = useSession();

  async function signOut() {
    try {
      if (refreshToken) await apiPost<void>("/auth/logout", { refresh_token: refreshToken });
    } catch {
      // A failed logout still ends the local session; the refresh token expires
      // server-side either way.
    } finally {
      clear();
      navigate("/login", { replace: true });
    }
  }

  return (
    <header className="flex h-16 shrink-0 items-center gap-3 border-b border-line bg-abyss-900/60 px-4 backdrop-blur md:px-6">
      <Button
        variant="ghost"
        size="icon"
        className="hidden md:inline-flex"
        onClick={toggleSidebar}
        aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
      >
        {sidebarCollapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
      </Button>

      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{organization?.name ?? "AEGIS AI"}</p>
        <p className="truncate text-[11px] text-ink-faint">
          {user ? `${user.full_name} · ${user.email}` : "Not signed in"}
        </p>
      </div>

      <div className="hidden items-center gap-2 sm:flex">
        {data && (
          <Badge tone={data.deployment_mode === "demo" ? "warn" : "info"}>
            {data.deployment_mode}
          </Badge>
        )}
        {role && <Badge tone="accent">{role}</Badge>}
      </div>

      <Button variant="ghost" size="icon" onClick={signOut} aria-label="Sign out">
        <LogOut />
      </Button>
    </header>
  );
}
