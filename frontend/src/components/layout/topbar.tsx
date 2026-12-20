import { Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useLocation } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useSystemInfo } from "@/hooks/use-system";
import { APP_ROUTES } from "@/lib/routes";
import { useUiStore } from "@/store/ui";

export function Topbar() {
  const location = useLocation();
  const { toggleSidebar, sidebarCollapsed } = useUiStore();
  const { data } = useSystemInfo();

  const current = APP_ROUTES.find((route) => route.path === location.pathname);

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
      <Button variant="ghost" size="icon" className="md:hidden" aria-label="Menu">
        <Menu />
      </Button>

      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{current?.label ?? "AEGIS AI"}</p>
        <p className="truncate text-[11px] text-ink-faint">
          {current?.description ?? "Enterprise intelligence and risk analysis"}
        </p>
      </div>

      <div className="hidden items-center gap-2 sm:flex">
        {data && (
          <>
            <Badge tone={data.deployment_mode === "demo" ? "warn" : "info"}>
              {data.deployment_mode} deployment
            </Badge>
            <Badge tone="neutral">v{data.version}</Badge>
          </>
        )}
      </div>
    </header>
  );
}
