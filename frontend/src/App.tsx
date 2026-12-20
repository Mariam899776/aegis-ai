import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { DashboardPage } from "@/pages/dashboard";
import { NotFoundPage } from "@/pages/not-found";
import { PlannedPage } from "@/pages/planned";
import { APP_ROUTES, AUTH_ROUTES } from "@/lib/routes";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, retry: 1 },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AppShell>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          {APP_ROUTES.filter((route) => route.path !== "/").map((route) => (
            <Route key={route.path} path={route.path} element={<PlannedPage route={route} />} />
          ))}
          {AUTH_ROUTES.map((route) => (
            <Route key={route.path} path={route.path} element={<PlannedPage route={route} />} />
          ))}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AppShell>
    </QueryClientProvider>
  );
}
