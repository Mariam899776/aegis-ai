import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiPost } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { TokenResponse } from "@/lib/types";

export function RegisterPage() {
  const navigate = useNavigate();
  const setSession = useSession((state) => state.setSession);

  const [form, setForm] = useState({
    organization_name: "",
    full_name: "",
    email: "",
    password: "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function update(field: keyof typeof form) {
    return (event: React.ChangeEvent<HTMLInputElement>) =>
      setForm((current) => ({ ...current, [field]: event.target.value }));
  }

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const tokens = await apiPost<TokenResponse>("/auth/register", form, true);
      setSession(tokens);
      navigate("/", { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Registration failed.");
    } finally {
      setBusy(false);
    }
  }

  const fields: { name: keyof typeof form; label: string; type: string; hint?: string }[] = [
    { name: "organization_name", label: "Organization", type: "text" },
    { name: "full_name", label: "Your name", type: "text" },
    { name: "email", label: "Email", type: "email" },
    {
      name: "password",
      label: "Password",
      type: "password",
      hint: "At least 12 characters, with a letter and a number.",
    },
  ];

  return (
    <div className="grid min-h-screen place-items-center bg-abyss-950 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <h1 className="text-xl font-semibold tracking-tight">AEGIS AI</h1>
          <p className="mt-1 text-xs uppercase tracking-[0.18em] text-ink-faint">
            Create your organization
          </p>
        </div>
        <Card>
          <CardHeader>
            <CardTitle>New organization</CardTitle>
            <CardDescription>
              You become its owner. Documents and data are isolated from every other organization.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onSubmit} className="space-y-4">
              {fields.map((field) => (
                <div key={field.name} className="space-y-1.5">
                  <label htmlFor={field.name} className="text-xs font-medium text-ink-muted">
                    {field.label}
                  </label>
                  <input
                    id={field.name}
                    type={field.type}
                    required
                    value={form[field.name]}
                    onChange={update(field.name)}
                    className="h-10 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none"
                  />
                  {field.hint && <p className="text-[11px] text-ink-faint">{field.hint}</p>}
                </div>
              ))}

              {error && (
                <p role="alert" className="rounded-lg border border-signal-risk/40 bg-signal-risk/10 px-3 py-2 text-xs text-signal-risk">
                  {error}
                </p>
              )}

              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? "Creating…" : "Create organization"}
              </Button>
            </form>

            <p className="mt-4 text-center text-xs text-ink-muted">
              Already have an account?{" "}
              <Link to="/login" className="text-cyan-accent hover:underline">
                Sign in
              </Link>
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
