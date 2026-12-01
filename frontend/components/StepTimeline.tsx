"use client";

import { useState } from "react";
import type { StepEvent } from "@/lib/types";

const ICON: Record<string, string> = { start: "◌", progress: "◌", end: "✓", retry: "↻", error: "✕", degraded: "!" };
const COLOR: Record<string, string> = {
  start: "text-indigo-500",
  progress: "text-indigo-500",
  end: "text-emerald-600",
  retry: "text-amber-600",
  error: "text-rose-600",
  degraded: "text-amber-600",
};
const KIND_TAG: Record<string, string> = { tool: "tool", llm: "llm", retrieval: "rag", guard: "guard", logic: "rules" };

export function StepTimeline({ steps, live }: { steps: StepEvent[]; live: boolean }) {
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  const total = steps.reduce((a, s) => a + (s.latency_ms ?? 0), 0);
  const retries = steps.reduce((a, s) => a + (s.retries ?? 0), 0);
  const failed = steps.filter((s) => s.status === "error" || s.status === "degraded").length;
  const show = live || open;
  return (
    <div className="mb-2 text-xs">
      {!live && (
        <button onClick={() => setOpen(!open)} className="flex items-center gap-1.5 text-slate-500 hover:text-slate-800">
          <span>{open ? "▾" : "▸"}</span>
          {steps.length} steps
          {total > 0 && <span>· {(total / 1000).toFixed(2)}s in tools/LLM</span>}
          {retries > 0 && <span className="rounded bg-amber-100 px-1.5 text-amber-800">{retries} retr{retries > 1 ? "ies" : "y"}</span>}
          {failed > 0 && <span className="rounded bg-rose-100 px-1.5 text-rose-700">{failed} failed/degraded</span>}
        </button>
      )}
      {show && (
        <ol className="mt-1 space-y-1 border-l-2 border-slate-200 pl-3">
          {steps.map((s) => (
            <li key={s.id} className="flex flex-wrap items-baseline gap-x-2">
              <span className={`${COLOR[s.status]} ${s.status === "start" && live ? "animate-spin inline-block" : ""} w-3 text-center font-bold`}>
                {ICON[s.status]}
              </span>
              <span className="font-medium text-slate-700">{s.label}</span>
              {s.kind && KIND_TAG[s.kind] && <span className="rounded bg-slate-100 px-1 font-mono text-[10px] uppercase text-slate-500">{KIND_TAG[s.kind]}</span>}
              {s.latency_ms != null && <span className="font-mono text-slate-400">{s.latency_ms}ms</span>}
              {(s.retries ?? 0) > 0 && <span className="text-amber-700">↻ {s.retries} retr{(s.retries ?? 0) > 1 ? "ies" : "y"}</span>}
              {s.detail && <span className={`w-full pl-5 ${s.status === "error" ? "text-rose-600" : s.status === "retry" || s.status === "degraded" ? "text-amber-700" : "text-slate-500"}`}>{s.detail}</span>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
