import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { RequireAuth } from "@/components/require-auth";
import { AuditPage } from "@/pages/audit";
import { ChatPage } from "@/pages/chat";
import { DashboardPage } from "@/pages/dashboard";
import { DocumentDetailPage } from "@/pages/document-detail";
import { DocumentsPage } from "@/pages/documents";
import { EvidencePage } from "@/pages/evidence";
import { AgentPage } from "@/pages/agent";
import { GraphPage } from "@/pages/graph";
import { ProcessingPage } from "@/pages/processing";
import { RetrievalPage } from "@/pages/retrieval";
import { RisksPage } from "@/pages/risks";
import { SuppliersPage } from "@/pages/suppliers";
import { UploadPage } from "@/pages/upload";
import { LoginPage } from "@/pages/login";
import { NotFoundPage } from "@/pages/not-found";
import { OrganizationPage } from "@/pages/organization";
import { PlannedPage } from "@/pages/planned";
import { RegisterPage } from "@/pages/register";
import { RolesPage } from "@/pages/roles";
import { UsersPage } from "@/pages/users";
import { APP_ROUTES } from "@/lib/routes";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, retry: 1 },
  },
});

/** Pages that exist today. Everything else renders its planned state. */
const IMPLEMENTED: Record<string, React.ReactElement> = {
  "/": <DashboardPage />,
  "/users": <UsersPage />,
  "/roles": <RolesPage />,
  "/organization": <OrganizationPage />,
  "/audit": <AuditPage />,
  "/documents": <DocumentsPage />,
  "/documents/upload": <UploadPage />,
  "/processing": <ProcessingPage />,
  "/retrieval": <RetrievalPage />,
  "/chat": <ChatPage />,
  "/evidence": <EvidencePage />,
  "/suppliers": <SuppliersPage />,
  "/graph": <GraphPage />,
  "/risks": <RisksPage />,
  "/agent": <AgentPage />,
};

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route
          path="*"
          element={
            <RequireAuth>
              <AppShell>
                <Routes>
                  {APP_ROUTES.map((route) => (
                    <Route
                      key={route.path}
                      path={route.path}
                      element={IMPLEMENTED[route.path] ?? <PlannedPage route={route} />}
                    />
                  ))}
                  <Route path="/documents/:documentId" element={<DocumentDetailPage />} />
                  <Route path="*" element={<NotFoundPage />} />
                </Routes>
              </AppShell>
            </RequireAuth>
          }
        />
      </Routes>
    </QueryClientProvider>
  );
}
