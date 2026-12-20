import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { App } from "@/App";
import { useSession } from "@/lib/session";
import { refreshSession } from "@/lib/session";
import { configureSession } from "@/lib/api";
import "@/index.css";

// The API client asks the session store for a token and for a refresh attempt.
configureSession({
  getAccessToken: () => useSession.getState().accessToken,
  refresh: refreshSession,
  onSessionLost: () => useSession.getState().clear(),
});

const container = document.getElementById("root");
if (!container) throw new Error("Root element #root is missing from index.html");

createRoot(container).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
