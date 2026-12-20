import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiPost } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { TokenResponse } from "@/lib/types";

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const setSession = useSession((state) => state.setSession);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const tokens = await apiPost<TokenResponse>("/auth/login", { email, password }, true);
      setSession(tokens);
      const from = (location.state as { from?: string } | null)?.from ?? "/";
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Sign in failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-abyss-950 px-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <h1 className="text-xl font-semibold tracking-tight">AEGIS AI</h1>
          <p className="mt-1 text-xs uppercase tracking-[0.18em] text-ink-faint">
            Enterprise intelligence
          </p>
        </div>
        <Card>
          <CardHeader>
            <CardTitle>Sign in</CardTitle>
            <CardDescription>Access is scoped to your organization.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label htmlFor="email" className="text-xs font-medium text-ink-muted">
                  Email
                </label>
                <input
                  id="email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="h-10 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink placeholder:text-ink-faint focus:border-cyan-accent/60 focus:outline-none"
                  placeholder="you@company.com"
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor="password" className="text-xs font-medium text-ink-muted">
                  Password
                </label>
                <input
                  id="password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="h-10 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none"
                />
              </div>

              {error && (
                <p role="alert" className="rounded-lg border border-signal-risk/40 bg-signal-risk/10 px-3 py-2 text-xs text-signal-risk">
                  {error}
                </p>
              )}

              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </Button>
            </form>

            <p className="mt-4 text-center text-xs text-ink-muted">
              No organization yet?{" "}
              <Link to="/register" className="text-cyan-accent hover:underline">
                Create one
              </Link>
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
