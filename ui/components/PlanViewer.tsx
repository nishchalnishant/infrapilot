import type { RequestView } from "@/lib/api";
import { Markdown } from "./Markdown";

const ACTION_STYLE: Record<string, string> = {
  create: "bg-emerald-100 text-emerald-800",
  update: "bg-amber-100 text-amber-800",
  delete: "bg-red-100 text-red-800",
};

export function PlanViewer({
  view,
  busy,
  onDecision,
}: {
  view: RequestView;
  busy: boolean;
  onDecision: (approved: boolean) => void;
}) {
  const plan = view.plan;
  if (!plan) return null;
  return (
    <section data-testid="plan-viewer" className="rounded-lg border border-stone-200 bg-white p-5">
      <h2 className="text-sm font-medium uppercase tracking-wide text-stone-500">Plan</h2>
      <p className="mt-2 font-mono text-sm" data-testid="plan-counts">
        {plan.add} to add, {plan.change} to change, {plan.destroy} to destroy
      </p>
      <ul className="mt-3 space-y-1">
        {plan.resources.map((r) => (
          <li key={r.address} className="flex items-center gap-2 font-mono text-sm">
            {r.actions.map((a) => (
              <span key={a} className={`rounded px-1.5 py-0.5 text-xs ${ACTION_STYLE[a] ?? "bg-stone-100"}`}>
                {a}
              </span>
            ))}
            {r.address}
          </li>
        ))}
      </ul>
      <p className="mt-4 text-sm" data-testid="plan-cost">
        Estimated cost:{" "}
        {view.cost_usd_month === null ? "unknown" : `$${view.cost_usd_month.toFixed(2)} per month`}
      </p>
      {view.summary && (
        <div className="mt-3 rounded bg-stone-50 p-3" data-testid="plan-summary">
          <Markdown>{view.summary}</Markdown>
        </div>
      )}
      {view.violations.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-red-700" data-testid="plan-violations">
          {view.violations.map((v) => (
            <li key={v.rule}>
              {v.rule}: {v.message}
            </li>
          ))}
        </ul>
      )}
      {view.status === "needs_approval" && (
        <div className="mt-5 flex gap-3">
          <button
            disabled={busy}
            onClick={() => onDecision(true)}
            className="rounded bg-emerald-700 px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            Approve
          </button>
          <button
            disabled={busy}
            onClick={() => onDecision(false)}
            className="rounded border border-stone-300 px-4 py-2 text-sm disabled:opacity-50"
          >
            Reject
          </button>
        </div>
      )}
    </section>
  );
}
