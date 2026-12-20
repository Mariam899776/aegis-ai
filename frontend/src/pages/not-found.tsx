import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="grid min-h-[60vh] place-items-center">
      <div className="text-center">
        <p className="text-xs uppercase tracking-[0.2em] text-ink-faint">404</p>
        <h1 className="mt-2 text-xl font-semibold">This page does not exist</h1>
        <p className="mt-1 text-sm text-ink-muted">Check the address or return to the dashboard.</p>
        <Button asChild className="mt-5">
          <Link to="/">Back to dashboard</Link>
        </Button>
      </div>
    </div>
  );
}
