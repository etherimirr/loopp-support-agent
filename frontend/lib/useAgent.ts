"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { cancelTurn, createSession, getHealth, getSessionHistory, RateLimitedError, streamChat } from "./api";
import type { Faults, Health, Metrics, Mode, SessionState, StepEvent, Trace, UIMessage } from "./types";

const SESSION_KEY = "nimbus.session_id";

function uid() {
  return Math.random().toString(36).slice(2, 10);
}

export interface TurnCallbacks {
  onToken?: (text: string) => void;
  onDone?: (finalText: string, interrupted: boolean) => void;
}

/**
 * All conversation state lives on the server, keyed by session_id. The browser keeps the
 * id (localStorage) and a render copy of messages. Chat and voice both call send(), so
 * switching modes never forks the conversation.
 */
export function useAgent() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [session, setSession] = useState<SessionState | null>(null);
  const [messages, setMessages] = useState<UIMessage[]>([]);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [backendDown, setBackendDown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [degraded, setDegraded] = useState<string | null>(null);
  const [faults, setFaults] = useState<Faults>({ tool_failure: "off", tool_failure_target: "get_contract_status", llm_timeout: false, llm_rate_limit: false });
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef<string | null>(null);
  const faultsRef = useRef(faults);
  faultsRef.current = faults;

  const init = useCallback(async (fresh = false) => {
    try {
      setHealth(await getHealth());
      setBackendDown(false);
      let sid = fresh ? null : typeof window !== "undefined" ? localStorage.getItem(SESSION_KEY) : null;
      if (!sid) {
        const s = await createSession();
        sid = s.session_id;
        setSession(s);
      }
      try {
        localStorage.setItem(SESSION_KEY, sid);
      } catch {}
      setSessionId(sid);
      if (!fresh) {
        // Restore memory after a reload: the server is the source of truth.
        const hist = await getSessionHistory(sid).catch(() => null);
        if (hist) {
          setSession(hist.state);
          setMessages(
            hist.messages.map((m: any, i: number) => ({
              id: `h${i}`,
              role: m.role,
              text: m.content,
              mode: m.mode,
              turnId: m.turn_id,
              steps: [],
              citations: m.citations ?? [],
              escalation: m.escalation ?? null,
              degraded: m.degraded ? "fallback answer" : null,
              interrupted: !!m.interrupted,
            })),
          );
          setTraces([...hist.traces].reverse());
        }
      }
      if (fresh) {
        setMessages([]);
        setTraces([]);
        setDegraded(null);
      }
    } catch {
      setBackendDown(true);
    }
  }, []);

  useEffect(() => {
    init();
  }, [init]);

  const patch = (id: string, fn: (m: UIMessage) => UIMessage) => setMessages((ms) => ms.map((m) => (m.id === id ? fn(m) : m)));

  const interrupt = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    if (turnRef.current) {
      cancelTurn(turnRef.current);
      turnRef.current = null;
    }
  }, []);

  const send = useCallback(
    async (text: string, mode: Mode, cb: TurnCallbacks = {}) => {
      if (!text.trim() || !sessionId) return;
      interrupt(); // a new message always supersedes an in-flight one
      const userMsg: UIMessage = { id: uid(), role: "user", text, mode, steps: [], citations: [] };
      const aid = uid();
      const turnId = uid() + uid();
      const asst: UIMessage = { id: aid, role: "assistant", text: "", mode, steps: [], citations: [], streaming: true, turnId };
      setMessages((ms) => [...ms, userMsg, asst]);
      setBusy(true);
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      turnRef.current = turnId;
      let full = "";
      let interrupted = false;
      try {
        await streamChat({ session_id: sessionId, message: text, mode, faults: faultsRef.current, turn_id: turnId }, ctrl.signal, (ev, data) => {
          switch (ev) {
            case "token":
              full += data.text;
              patch(aid, (m) => ({ ...m, text: m.text + data.text }));
              cb.onToken?.(data.text);
              break;
            case "step":
              patch(aid, (m) => {
                const s = data as StepEvent;
                const i = m.steps.findIndex((x) => x.id === s.id);
                const bump = s.status === "retry" ? 1 : 0;
                const steps =
                  i >= 0 ? m.steps.map((x, j) => (j === i ? { ...x, ...s, retries: (x.retries ?? 0) + bump } : x)) : [...m.steps, { ...s, retries: bump }];
                return { ...m, steps };
              });
              break;
            case "citation":
              patch(aid, (m) => ({ ...m, citations: [...m.citations, data] }));
              break;
            case "escalation":
              patch(aid, (m) => ({ ...m, escalation: data }));
              break;
            case "degraded":
              setDegraded(data.reason);
              patch(aid, (m) => ({ ...m, degraded: data.reason }));
              break;
            case "metrics":
              patch(aid, (m) => ({ ...m, metrics: data as Metrics }));
              if (!(data as Metrics).degraded) setDegraded(null);
              break;
            case "trace":
              setTraces((t) => [data as Trace, ...t].slice(0, 50));
              break;
            case "state":
              setSession(data as SessionState);
              break;
            case "error":
              patch(aid, (m) => ({ ...m, error: data.message }));
              break;
          }
        });
      } catch (e: any) {
        if (e?.name === "AbortError") {
          interrupted = true;
          patch(aid, (m) => ({ ...m, interrupted: true }));
        } else if (e instanceof RateLimitedError) {
          patch(aid, (m) => ({ ...m, error: e.message }));
        } else {
          patch(aid, (m) => ({ ...m, error: "Could not reach the support service. Check your connection and try again." }));
          getHealth().then(() => setBackendDown(false)).catch(() => setBackendDown(true));
        }
      } finally {
        patch(aid, (m) => ({ ...m, streaming: false, steps: m.steps.map((s) => (s.status === "start" ? { ...s, status: interrupted ? "error" : s.status } : s)) }));
        if (abortRef.current === ctrl) {
          abortRef.current = null;
          turnRef.current = null;
          setBusy(false);
        }
        cb.onDone?.(full, interrupted);
      }
    },
    [sessionId, interrupt],
  );

  return { sessionId, session, messages, traces, health, backendDown, busy, degraded, faults, setFaults, send, interrupt, reset: () => init(true), retry: () => init() };
}
