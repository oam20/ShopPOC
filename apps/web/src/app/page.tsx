import Link from "next/link";

export const dynamic = "force-dynamic";

interface ReadyzResponse {
  status: string;
  checks?: {
    postgres?: string;
    redis?: string;
    migration?: string;
  };
}

async function fetchBackendReadiness(): Promise<ReadyzResponse | null> {
  const internalApiUrl = process.env.INTERNAL_API_URL || "http://api:8000";
  try {
    const res = await fetch(`${internalApiUrl}/readyz`, { cache: "no-store" });
    return (await res.json()) as ReadyzResponse;
  } catch {
    return null;
  }
}

export default async function HomePage() {
  const readiness = await fetchBackendReadiness();

  return (
    <div className="space-y-8">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <span className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
          Phase 0 · Foundation Shell
        </span>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-slate-900">
          E-Commerce Platform POC
        </h1>
        <p className="mt-2 max-w-2xl text-slate-600">
          Next.js storefront talking to a FastAPI modular monolith through a single-origin{" "}
          <code className="rounded bg-slate-100 px-1.5 py-0.5 text-sm">/api/*</code> proxy, backed
          by PostgreSQL 16 and Redis 7.
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/auth"
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Test Auth (Register / Login)
          </Link>
          <a
            href="http://localhost:8000/docs"
            target="_blank"
            rel="noreferrer"
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Open FastAPI Swagger Docs
          </a>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">
          Live Backend Status (Server-Rendered via Next.js → FastAPI)
        </h2>
        {readiness ? (
          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <StatusCard label="PostgreSQL" value={readiness.checks?.postgres ?? "unknown"} />
            <StatusCard label="Redis" value={readiness.checks?.redis ?? "unknown"} />
            <StatusCard label="DB Migration" value={readiness.checks?.migration ?? "unknown"} />
          </div>
        ) : (
          <p className="mt-3 text-sm text-rose-600">
            Could not reach FastAPI at <code>INTERNAL_API_URL</code>.
          </p>
        )}
      </section>
    </div>
  );
}

function StatusCard({ label, value }: { label: string; value: string }) {
  const isHealthy = value !== "error" && value !== "missing" && value !== "unknown";
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div
        className={`mt-1 text-base font-semibold ${isHealthy ? "text-emerald-700" : "text-rose-700"}`}
      >
        {value}
      </div>
    </div>
  );
}
