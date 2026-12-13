"use client";

import { useState } from "react";
import { Markdown } from "@/components/Markdown";
import { PlanViewer } from "@/components/PlanViewer";
import { API_URL, type RequestView, type StreamEvent } from "@/lib/api";
import { useEventStream } from "@/lib/useEventStream";

export default function Chat() {
  const [text, setText] = useState("");
  const [answer, setAnswer] = useState("");
  const [steps, setSteps] = useState<{ node: string; done: boolean }[]>([]);
  const [view, setView] = useState<RequestView | null>(null);
  const [requestId, setRequestId] = useState<string | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  const { start, abort, running, error } = useEventStream((e: StreamEvent) => {
    if (e.event === "node_started") {
      setRequestId(e.data.id);
      setSteps((s) => [...s, { node: e.data.node, done: false }]);
    } else if (e.event === "node_finished") {
      setSteps((s) => s.map((x) => (x.node === e.data.node ? { ...x, done: true } : x)));
    } else if (e.event === "error") {
      setStreamError(e.data.message);
    } else {
      setRequestId(e.data.id);
      setView(e.data);
    }
  });

  function run(path: string, body: unknown) {
    setStreamError(null);
    setSteps([]);
    void start(`${API_URL}${path}`, body);
  }

  function submit(ev: React.FormEvent) {
    ev.preventDefault();
    if (!text.trim()) return;
    setView(null);
    setRequestId(null);
    run("/requests/stream", { request: text.trim() });
  }

  function sendAnswer(ev: React.FormEvent) {
    ev.preventDefault();
    if (!view || !answer.trim()) return;
    run(`/requests/${view.id}/answer/stream`, { answer: answer.trim() });
    setAnswer("");
  }

  async function cancel() {
    abort();
    if (requestId) {
      // Aborting stops the stream; this also records the cancel and removes the workdir.
      await fetch(`${API_URL}/requests/${requestId}/cancel`, { method: "POST" }).catch(() => null);
    }
  }

  // A node crashed after its checkpoint: the API keeps the request as `failed` and
  // POST /requests/{id}/retry continues from there (ADR 031).
  async function retry() {
    if (!requestId) return;
    setStreamError(null);
    setRetrying(true);
    try {
      const res = await fetch(`${API_URL}/requests/${requestId}/retry`, { method: "POST" });
      if (!res.ok) {
        const detail = await res.json().then((j) => j.detail).catch(() => null);
        throw new Error(typeof detail === "string" ? detail : `Retry failed (${res.status})`);
      }
      setView((await res.json()) as RequestView);
    } catch (e) {
      setStreamError(e instanceof Error ? e.message : "Retry failed");
    } finally {
      setRetrying(false);
    }
  }

  const problem = streamError ?? error;

  return (
    <main className="mx-auto max-w-2xl space-y-6 px-6 py-10">
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor="request" className="text-sm font-medium">
          What infrastructure do you need?
        </label>
        <textarea
          id="request"
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={3}
          maxLength={2000}
          placeholder="A small Postgres database in staging for the payments team"
          className="w-full rounded border border-stone-300 bg-white p-3 text-sm"
        />
        <div className="flex gap-3">
          <button
            type="submit"
            disabled={running}
            className="rounded bg-stone-900 px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            Send
          </button>
          {running && (
            <button type="button" onClick={cancel} className="rounded border border-stone-300 px-4 py-2 text-sm">
              Cancel
            </button>
          )}
        </div>
      </form>

      {steps.length > 0 && (
        <ol data-testid="steps" className="space-y-1 font-mono text-sm text-stone-600">
          {steps.map((s, i) => (
            <li key={`${s.node}-${i}`}>
              {s.done ? "done " : "...  "}
              {s.node}
            </li>
          ))}
        </ol>
      )}

      {problem && (
        <div role="alert" data-testid="problem" className="flex items-center gap-3 text-sm text-red-700">
          <p>{problem}</p>
          {requestId && !running && (
            <button
              type="button"
              onClick={retry}
              disabled={retrying}
              className="rounded border border-red-300 px-3 py-1 disabled:opacity-50"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {view?.status === "needs_answer" && view.question && (
        <form onSubmit={sendAnswer} className="space-y-3 rounded-lg border border-stone-200 bg-white p-5">
          <div data-testid="question">
            <Markdown>{view.question}</Markdown>
          </div>
          <input
            aria-label="Your answer"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            maxLength={500}
            className="w-full rounded border border-stone-300 p-2 text-sm"
          />
          <button type="submit" disabled={running} className="rounded bg-stone-900 px-4 py-2 text-sm text-white disabled:opacity-50">
            Answer
          </button>
        </form>
      )}

      {view && view.plan && (
        <PlanViewer
          view={view}
          busy={running}
          onDecision={(approved) => run(`/requests/${view.id}/approve/stream`, { approved })}
        />
      )}

      {view?.status === "done" && (
        <p data-testid="outcome" className="rounded bg-stone-100 p-3 text-sm">
          Outcome: <strong>{view.outcome ?? "none"}</strong>
          {view.reason ? ` - ${view.reason}` : ""}
        </p>
      )}
    </main>
  );
}
