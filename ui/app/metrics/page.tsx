// Milestone 6: numbers from GET /metrics (SQLite store fed by the tracing span processor).

export const dynamic = "force-dynamic";

type Latency = { count: number; p50: number; p95: number };
type Metrics = {
  total_requests: number;
  requests_per_day: { day: string; count: number }[];
  outcome_mix: Record<string, number>;
  node_latency_ms: Record<string, Latency>;
  cost: {
    total_usd: number;
    per_request_usd: number;
    llm_calls: number;
    input_tokens: number;
    output_tokens: number;
    by_model: { model: string; calls: number; cost_usd: number }[];
  };
  top_failure_reasons: { reason: string; count: number }[];
};

const API_URL = process.env.API_URL ?? "http://localhost:8000";

async function getMetrics(): Promise<Metrics | null> {
  try {
    const res = await fetch(`${API_URL}/metrics`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) return null;
    return (await res.json()) as Metrics;
  } catch {
    return null;
  }
}

function Table({ title, head, rows }: { title: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <section className="mt-8 rounded-lg border border-stone-200 bg-white p-6">
      <h2 className="text-sm font-medium uppercase tracking-wide text-stone-500">{title}</h2>
      {rows.length === 0 ? (
        <p className="mt-4 text-stone-500">No data yet.</p>
      ) : (
        <table className="mt-4 w-full text-left text-sm">
          <thead>
            <tr className="text-stone-500">
              {head.map((h) => (
                <th key={h} className="py-1 pr-4 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r[0])} className="border-t border-stone-100">
                {r.map((c, i) => (
                  <td key={i} className="py-1 pr-4 font-mono">
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default async function MetricsPage() {
  const m = await getMetrics();
  if (m === null) {
    return (
      <main className="mx-auto max-w-3xl px-6 py-16">
        <h1 className="text-3xl font-semibold tracking-tight">Metrics</h1>
        <p className="mt-4 text-red-700">API unreachable at {API_URL}</p>
      </main>
    );
  }
  const failures = m.top_failure_reasons.map((f) => [f.reason, f.count]);
  return (
    <main className="mx-auto max-w-3xl px-6 py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Metrics</h1>
      <p className="mt-2 text-stone-600">
        {m.total_requests} requests, {m.cost.llm_calls} LLM calls, ${m.cost.per_request_usd.toFixed(4)}{" "}
        per request.
      </p>
      <Table title="Requests per day" head={["day", "requests"]} rows={m.requests_per_day.map((d) => [d.day, d.count])} />
      <Table title="Outcome mix" head={["outcome", "requests"]} rows={Object.entries(m.outcome_mix)} />
      <Table
        title="Latency per node (ms)"
        head={["node", "count", "p50", "p95"]}
        rows={Object.entries(m.node_latency_ms).map(([n, l]) => [n, l.count, l.p50, l.p95])}
      />
      <Table
        title="LLM cost by model"
        head={["model", "calls", "cost USD"]}
        rows={m.cost.by_model.map((b) => [b.model, b.calls, b.cost_usd.toFixed(5)])}
      />
      <Table title="Top failure reasons" head={["reason", "count"]} rows={failures} />
    </main>
  );
}
