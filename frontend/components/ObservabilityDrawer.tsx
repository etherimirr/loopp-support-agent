"use client";

import type { Trace } from "@/lib/types";

const LAT_KEYS: [string, string][] = [
  ["guard_ms", "Guard"],
  ["route_ms", "Route"],
  ["retrieval_ms", "Retrieval"],
  ["tools_ms", "Tools"],
  ["llm_ttft_ms", "LLM TTFT"],
  ["llm_total_ms", "LLM total"],
  ["first_token_ms", "First token (turn)"],
  ["total_ms", "Total"],
];

function Section({ title, children, defaultOpen = false }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) {
  return (
    <details open={defaultOpen} className="border-t border-slate-100 py-1.5">
      <summary className="cursor-pointer text-[11px] font-semibold uppercase tracking-wide text-slate-500">{title}</summary>
      <div className="mt-1.5">{children}</div>
    </details>
  );
}

function Json({ v }: { v: unknown }) {
  return <pre className="scrollbar-thin max-h-56 overflow-auto rounded bg-slate-900 p-2 font-mono text-[10.5px] leading-snug text-slate-100">{JSON.stringify(v, null, 2)}</pre>;
}

function TurnCard({ t, open }: { t: Trace; open: boolean }) {
  const m = t.metrics;
  const lat = m?.latency ?? {};
  const maxLat = Math.max(1, lat.total_ms ?? 1);
  const intent = (t.route?.resumed_intent as string) ?? (t.route?.intent as string) ?? (t.guard && (t.guard as any).blocked ? `blocked:${(t.guard as any).category}` : "n/a");
  return (
    <details open={open} className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-sm">
      <summary className="cursor-pointer list-none">
        <div className="flex items-center justify-between gap-2">
          <span className="truncate font-medium text-slate-800">{t.user_message}</span>
          <span className="shrink-0 font-mono text-slate-400">{Math.round(lat.total_ms ?? 0)}ms</span>
        </div>
        <div className="mt-1 flex flex-wrap gap-1">
          <span className="rounded bg-indigo-50 px-1.5 text-indigo-700">{intent}</span>
          <span className="rounded bg-slate-100 px-1.5 text-slate-600">{t.mode}</span>
          {m && <span className="rounded bg-slate-100 px-1.5 text-slate-600">{m.provider}</span>}
          {m?.degraded && <span className="rounded bg-amber-100 px-1.5 text-amber-800">degraded</span>}
          {t.escalation && <span className="rounded bg-orange-100 px-1.5 text-orange-800">escalated</span>}
          {t.cancelled && <span className="rounded bg-slate-200 px-1.5 text-slate-700">interrupted</span>}
          {m && (
            <span className="rounded bg-slate-100 px-1.5 font-mono text-slate-600">
              {m.tokens.input}+{m.tokens.output} tok · ${m.cost_usd.toFixed(5)}
            </span>
          )}
        </div>
      </summary>

      <Section title="Latency breakdown" defaultOpen>
        <div className="space-y-0.5">
          {LAT_KEYS.filter(([k]) => lat[k] != null).map(([k, label]) => (
            <div key={k} className="flex items-center gap-2">
              <span className="w-28 shrink-0 text-slate-500">{label}</span>
              <div className="h-2 flex-1 rounded bg-slate-100">
                <div className={`h-2 rounded ${k === "total_ms" ? "bg-slate-500" : k.startsWith("llm") ? "bg-indigo-500" : k === "tools_ms" ? "bg-emerald-500" : "bg-sky-400"}`} style={{ width: `${Math.min(100, ((lat[k] ?? 0) / maxLat) * 100)}%` }} />
              </div>
              <span className="w-16 text-right font-mono text-slate-600">{Math.round(lat[k] ?? 0)}ms</span>
            </div>
          ))}
        </div>
        {m && (
          <div className="mt-1.5 text-slate-500">
            Tokens {m.tokens.input} in / {m.tokens.output} out{m.tokens.estimated ? " (estimated)" : ""} · cost ${m.cost_usd.toFixed(6)} · {m.cost_basis}
          </div>
        )}
      </Section>

      {t.retrieval && (
        <Section title={`Retrieval (${t.retrieval.hits.length} chunks)`} defaultOpen={open}>
          <div className="mb-1 text-slate-500">
            query “{t.retrieval.query}”{t.retrieval.tier_filter ? ` · tier=${t.retrieval.tier_filter}` : ""} · threshold {t.retrieval.threshold.toFixed(2)}
            {t.retrieval.query_coverage != null && ` · term coverage ${(t.retrieval.query_coverage * 100).toFixed(0)}%`}
            {t.retrieval.missing_terms?.length ? ` (missing: ${t.retrieval.missing_terms.join(", ")})` : ""} ·{" "}
            <b className={t.retrieval.confident ? "text-emerald-700" : "text-rose-700"}>{t.retrieval.confident ? "confident" : "low confidence"}</b>
          </div>
          {t.retrieval.hits.map((h) => (
            <div key={h.chunk_id} className="mb-1 rounded border border-slate-100 p-1.5">
              <div className="flex items-center gap-2">
                <span className="font-mono text-slate-700">{h.chunk_id}</span>
                <div className="relative h-1.5 flex-1 rounded bg-slate-100">
                  <div className={`h-1.5 rounded ${h.score >= t.retrieval!.threshold ? "bg-emerald-500" : "bg-slate-400"}`} style={{ width: `${Math.max(0, Math.min(100, h.score * 100))}%` }} />
                  <div className="absolute top-[-2px] h-2.5 w-px bg-rose-500" style={{ left: `${t.retrieval!.threshold * 100}%` }} />
                </div>
                <span className="font-mono">{h.score.toFixed(3)}</span>
              </div>
              <div className="text-slate-500">{h.title} › {h.section}</div>
              <div className="line-clamp-2 text-slate-400">{h.text}</div>
            </div>
          ))}
        </Section>
      )}

      {t.tool_calls.length > 0 && (
        <Section title={`Tool calls (${t.tool_calls.length})`} defaultOpen={open}>
          {t.tool_calls.map((c, i) => (
            <details key={i} className="mb-1 rounded border border-slate-100 p-1.5">
              <summary className="flex cursor-pointer items-center gap-2">
                <span className={c.status === "ok" ? "text-emerald-600" : "text-rose-600"}>{c.status === "ok" ? "✓" : "✕"}</span>
                <span className="font-mono text-slate-800">{c.name}</span>
                <span className="text-slate-400">{c.latency_ms}ms</span>
                {c.attempts > 1 && <span className="text-amber-700">{c.attempts} attempts</span>}
              </summary>
              <div className="mt-1 space-y-1">
                <div className="text-slate-500">args</div>
                <Json v={c.args} />
                {c.retries.length > 0 && (
                  <>
                    <div className="text-slate-500">retries</div>
                    <Json v={c.retries} />
                  </>
                )}
                <div className="text-slate-500">{c.error ? "error" : "result"}</div>
                <Json v={c.error ?? c.result} />
              </div>
            </details>
          ))}
        </Section>
      )}

      {t.prompt && (
        <Section title="Prompt trace">
          <div className="text-slate-500">system</div>
          <pre className="scrollbar-thin max-h-40 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 font-mono text-[10.5px]">{t.prompt.system}</pre>
          <div className="mt-1 text-slate-500">messages ({t.prompt.messages.length})</div>
          {t.prompt.messages.map((mm, i) => (
            <pre key={i} className="scrollbar-thin mt-1 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 font-mono text-[10.5px]">
              <b>{mm.role}:</b> {mm.content}
            </pre>
          ))}
        </Section>
      )}

      {t.llm && (
        <Section title="LLM call">
          <Json v={t.llm} />
        </Section>
      )}
      {(t.verification || t.decision || t.guard || t.escalation) && (
        <Section title="Guardrails, decision, escalation">
          <Json v={{ guard: t.guard, route: t.route, decision: t.decision, verification: t.verification, escalation: t.escalation }} />
        </Section>
      )}
      <Section title="State machine path">
        <div className="flex flex-wrap gap-1">
          {t.states.map((s, i) => (
            <span key={i} className="rounded bg-slate-100 px-1.5 font-mono text-[10px] text-slate-600">
              {s.state} <span className="text-slate-400">{Math.round(s.t_ms)}ms</span>
            </span>
          ))}
        </div>
      </Section>
    </details>
  );
}

export function ObservabilityDrawer({ traces, open, onClose }: { traces: Trace[]; open: boolean; onClose: () => void }) {
  const totals = traces.reduce(
    (a, t) => {
      const m = t.metrics;
      if (!m) return a;
      return { tin: a.tin + m.tokens.input, tout: a.tout + m.tokens.output, cost: a.cost + m.cost_usd, lat: a.lat + (m.latency.total_ms ?? 0) };
    },
    { tin: 0, tout: 0, cost: 0, lat: 0 },
  );
  return (
    <aside
      className={`fixed inset-y-0 right-0 z-40 flex w-full max-w-[460px] flex-col border-l border-slate-200 bg-slate-50 shadow-xl transition-transform duration-200 ${open ? "translate-x-0" : "translate-x-full"}`}
      aria-hidden={!open}
    >
      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
        <div>
          <div className="text-sm font-semibold text-slate-800">Observability</div>
          <div className="font-mono text-[11px] text-slate-500">
            {traces.length} turns · {totals.tin}+{totals.tout} tokens · ${totals.cost.toFixed(5)} · avg {traces.length ? Math.round(totals.lat / traces.length) : 0}ms
          </div>
        </div>
        <button onClick={onClose} className="rounded-md px-2 py-1 text-slate-500 hover:bg-slate-100" aria-label="Close observability drawer">
          ✕
        </button>
      </div>
      <div className="scrollbar-thin flex-1 space-y-2 overflow-y-auto p-3">
        {traces.length === 0 && <p className="text-sm text-slate-500">Send a message to see prompt traces, retrieved chunks, tool calls, latency, tokens and cost.</p>}
        {traces.map((t, i) => (
          <TurnCard key={t.turn_id} t={t} open={i === 0} />
        ))}
      </div>
    </aside>
  );
}
