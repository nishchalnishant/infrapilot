"use client";

import { useEffect, useState } from "react";
import { API_URL, type RequestView } from "@/lib/api";

export default function History() {
  const [rows, setRows] = useState<RequestView[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    fetch(`${API_URL}/requests`, { signal: ctl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Failed (${r.status})`))))
      .then(setRows)
      .catch((e) => !ctl.signal.aborted && setError(String(e.message ?? e)));
    return () => ctl.abort();
  }, []);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="text-xl font-semibold">History</h1>
      {error && <p role="alert" className="mt-4 text-sm text-red-700">{error}</p>}
      {rows?.length === 0 && <p className="mt-4 text-sm text-stone-600">No requests yet.</p>}
      <ul className="mt-4 divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
        {rows?.map((r) => (
          <li key={r.id} className="flex items-center justify-between gap-4 p-4 text-sm">
            <span className="truncate">{r.request}</span>
            <span className="shrink-0 font-mono text-xs text-stone-500">
              {r.resource_type ?? "?"} / {r.outcome ?? r.status}
            </span>
          </li>
        ))}
      </ul>
    </main>
  );
}
