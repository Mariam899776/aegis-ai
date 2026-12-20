import { motion } from "framer-motion";
import { ShieldCheck } from "lucide-react";
import { NavLink } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { APP_ROUTES, CURRENT_MILESTONE } from "@/lib/routes";
import { cn } from "@/lib/utils";
import { useUiStore } from "@/store/ui";

const GROUPS = ["Overview", "Documents", "Intelligence", "Governance", "Administration"] as const;

export function Sidebar() {
  const collapsed = useUiStore((state) => state.sidebarCollapsed);

  return (
    <aside
      className={cn(
        "hidden shrink-0 border-r border-line bg-abyss-900/80 md:flex md:flex-col",
        collapsed ? "w-[68px]" : "w-[260px]",
      )}
    >
      <div className="flex h-16 items-center gap-2.5 border-b border-line px-4">
        <div className="grid size-8 place-items-center rounded-lg bg-cyan-accent/12 text-cyan-accent ring-1 ring-cyan-accent/25">
          <ShieldCheck className="size-4" aria-hidden="true" />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold tracking-tight">AEGIS AI</p>
            <p className="truncate text-[10px] uppercase tracking-[0.14em] text-ink-faint">
              Enterprise intelligence
            </p>
          </div>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label="Main">
        {GROUPS.map((group) => {
          const items = APP_ROUTES.filter((route) => route.group === group);
          if (items.length === 0) return null;
          return (
            <div key={group} className="mb-4">
              {!collapsed && (
                <p className="px-3 pb-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                  {group}
                </p>
              )}
              <ul className="space-y-0.5">
                {items.map((route) => {
                  const Icon = route.icon;
                  return (
                    <li key={route.path}>
                      <NavLink
                        to={route.path}
                        end={route.path === "/"}
                        title={collapsed ? route.label : undefined}
                        className={({ isActive }) =>
                          cn(
                            "group flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] transition-colors",
                            isActive
                              ? "bg-abyss-700 text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)]"
                              : "text-ink-muted hover:bg-abyss-800 hover:text-ink",
                          )
                        }
                      >
                        {({ isActive }) => (
                          <>
                            <Icon
                              className={cn("size-4 shrink-0", isActive && "text-cyan-accent")}
                              aria-hidden="true"
                            />
                            {!collapsed && <span className="truncate">{route.label}</span>}
                            {!collapsed && route.milestone !== null && (
                              <span
                                className="ml-auto size-1.5 shrink-0 rounded-full bg-ink-faint/60"
                                aria-label={`Planned for milestone ${route.milestone}`}
                              />
                            )}
                          </>
                        )}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>

      {!collapsed && (
        <div className="border-t border-line px-4 py-3">
          <Badge tone="neutral" className="w-full justify-center">
            Milestone {CURRENT_MILESTONE.number} · {CURRENT_MILESTONE.name}
          </Badge>
        </div>
      )}
    </aside>
  );
}

export function MobileNav() {
  return (
    <motion.nav
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      className="flex gap-1 overflow-x-auto border-b border-line bg-abyss-900/80 px-2 py-2 md:hidden"
      aria-label="Main"
    >
      {APP_ROUTES.filter((route) => route.group === "Overview" || route.group === "Intelligence").map(
        (route) => {
          const Icon = route.icon;
          return (
            <NavLink
              key={route.path}
              to={route.path}
              end={route.path === "/"}
              className={({ isActive }) =>
                cn(
                  "flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs",
                  isActive ? "bg-abyss-700 text-ink" : "text-ink-muted",
                )
              }
            >
              <Icon className="size-3.5" aria-hidden="true" />
              {route.label}
            </NavLink>
          );
        },
      )}
    </motion.nav>
  );
}
