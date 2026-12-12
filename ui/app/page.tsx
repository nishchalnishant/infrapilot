// Milestone 1 page: proves the UI can reach the API and shows dependency status.
// The chat, plan viewer and approval flow arrive in milestone 3.

export const dynamic = "force-dynamic"; // fetch on every request, never at build time

type Check = { ok: boolean; detail: string };
type Ready = { status: string; checks: Record<string, Check> };

// Server-side fetch: inside Docker the API is reachable as http://api:8000.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

async function getReadiness(): Promise<Ready | null> {
  try {
    const res = await fetch(`${API_URL}/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    // /ready returns 503 with a body when a dependency is down; we still want that body.
    return (await res.json()) as Ready;
  } catch {
    return null;
  }
}

export default async function Home() {
  const ready = await getReadiness();

  return (
    <main className="mx-auto max-w-2xl px-6 py-16">
      <h1 className="text-3xl font-semibold tracking-tight">InfraPilot</h1>
      <p className="mt-2 text-stone-600">
        Plain-English infrastructure requests to reviewed, policy-checked Terraform plans.
      </p>

      <section className="mt-10 rounded-lg border border-stone-200 bg-white p-6">
        <h2 className="text-sm font-medium uppercase tracking-wide text-stone-500">System status</h2>
        {ready === null ? (
          <p className="mt-4 text-red-700">API unreachable at {API_URL}</p>
        ) : (
          <ul className="mt-4 space-y-2">
            {Object.entries(ready.checks).map(([name, check]) => (
              <li key={name} className="flex items-center justify-between">
                <span className="font-mono text-sm">{name}</span>
                <span className={check.ok ? "text-emerald-700" : "text-red-700"}>
                  {check.ok ? "ok" : check.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
