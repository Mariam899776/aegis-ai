import { create } from "zustand";
import { persist } from "zustand/middleware";

import { apiPost } from "@/lib/api";
import type { TokenResponse } from "@/lib/types";

/**
 * Session state.
 *
 * The access token is short-lived (15 minutes) and is refreshed from the refresh
 * token when a request returns 401. Tokens are persisted in localStorage, which
 * is the practical choice for a static SPA talking to a separate API; moving the
 * refresh token into an httpOnly SameSite cookie is the hardening step recorded
 * in SECURITY.md, and it needs the API to serve the frontend origin.
 */

export interface SessionUser {
  id: string;
  email: string;
  full_name: string;
}

interface SessionState {
  accessToken: string | null;
  refreshToken: string | null;
  user: SessionUser | null;
  organization: { id: string; name: string; slug: string } | null;
  role: string | null;
  permissions: string[];
  setSession: (tokens: TokenResponse) => void;
  clear: () => void;
  can: (permission: string) => boolean;
}

export const useSession = create<SessionState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      organization: null,
      role: null,
      permissions: [],
      setSession: (tokens) =>
        set({
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          user: {
            id: tokens.user.id,
            email: tokens.user.email,
            full_name: tokens.user.full_name,
          },
          organization: tokens.organization,
          role: tokens.role,
          permissions: tokens.permissions,
        }),
      clear: () =>
        set({
          accessToken: null,
          refreshToken: null,
          user: null,
          organization: null,
          role: null,
          permissions: [],
        }),
      can: (permission) => get().permissions.includes(permission),
    }),
    { name: "aegis-session" },
  ),
);

/** Exchange the refresh token for a new pair. Returns false when the session is over. */
export async function refreshSession(): Promise<boolean> {
  const { refreshToken, setSession, clear } = useSession.getState();
  if (!refreshToken) return false;
  try {
    const tokens = await apiPost<TokenResponse>(
      "/auth/refresh",
      { refresh_token: refreshToken },
      true,
    );
    setSession(tokens);
    return true;
  } catch {
    clear();
    return false;
  }
}
