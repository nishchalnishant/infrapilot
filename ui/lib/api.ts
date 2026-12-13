// Browser-side API base URL; the status page uses the server-only API_URL instead.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Violation = { rule: string; field: string; message: string };
export type PlanResource = { address: string; type: string; actions: string[] };
export type Plan = { add: number; change: number; destroy: number; resources: PlanResource[] };

// Mirrors the API's RequestView (api/src/infrapilot/request_view.py).
export type RequestView = {
  id: string;
  status: "needs_answer" | "needs_approval" | "done" | "failed";
  request: string | null;
  question: string | null;
  resource_type: string | null;
  resource: Record<string, unknown> | null;
  plan: Plan | null;
  summary: string | null;
  cost_usd_month: number | null;
  violations: Violation[];
  outcome: string | null;
  reason: string | null;
  approval: string | null;
};

export type StreamEvent =
  | { event: "node_started"; data: { id: string; node: string } }
  | { event: "node_finished"; data: { id: string; node: string } }
  | { event: "question"; data: RequestView }
  | { event: "plan_ready"; data: RequestView }
  | { event: "done"; data: RequestView }
  | { event: "error"; data: { id: string; message: string } };
