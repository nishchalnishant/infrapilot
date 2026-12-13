// [Nis: I-write-it part — written by an agent; review, understand and be ready to rewrite]
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { StreamEvent } from "./api";

// EventSource only does GET, but our streams are POSTs with a JSON body, so we use
// fetch and parse the "event: x\ndata: {...}\n\n" frames from the response body ourselves.
// Aborting the fetch closes the connection; the server notices (is_disconnected) and
// stops after the current node.

export function parseFrame(frame: string): StreamEvent | null {
  let event = "";
  const data: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trim());
  }
  if (!event || data.length === 0) return null;
  return { event, data: JSON.parse(data.join("\n")) } as StreamEvent;
}

export function useEventStream(onEvent: (e: StreamEvent) => void) {
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const handler = useRef(onEvent);
  handler.current = onEvent;

  const abort = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    setRunning(false);
  }, []);

  const start = useCallback(async (url: string, body: unknown) => {
    controller.current?.abort(); // one stream at a time
    const ctl = new AbortController();
    controller.current = ctl;
    setRunning(true);
    setError(null);
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: ctl.signal,
      });
      if (!res.ok || !res.body) {
        const detail = await res.json().then((j) => j.detail).catch(() => null);
        throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status})`);
      }
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? ""; // the last piece may be an incomplete frame
        for (const frame of frames) {
          const parsed = parseFrame(frame);
          if (parsed) handler.current(parsed);
        }
      }
    } catch (e) {
      if (ctl.signal.aborted) return; // user cancelled; not an error
      setError(e instanceof Error ? e.message : "Stream failed");
    } finally {
      if (controller.current === ctl) {
        controller.current = null;
        setRunning(false);
      }
    }
  }, []);

  useEffect(() => abort, [abort]); // leaving the page aborts the stream

  return { start, abort, running, error };
}
