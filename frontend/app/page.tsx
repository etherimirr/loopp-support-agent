"use client";

import { useCallback, useRef, useState } from "react";
import { DemoAccounts } from "@/components/DemoAccounts";
import { FaultControls } from "@/components/FaultControls";
import { MessageList } from "@/components/MessageList";
import { ObservabilityDrawer } from "@/components/ObservabilityDrawer";
import { VoicePanel } from "@/components/VoicePanel";
import { API_URL } from "@/lib/api";
import { useAgent } from "@/lib/useAgent";
import { useVoice } from "@/lib/useVoice";

export default function Home() {
  const agent = useAgent();
  const [input, setInput] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [voiceOn, setVoiceOn] = useState(false);
  const voiceOnRef = useRef(false);
  voiceOnRef.current = voiceOn;

  // Voice turns go through the same send() as chat: same session, same memory.
  const sendVoice = useCallback(
    (text: string) => {
      voice.cancelSpeech();
      voice.setAgentBusy(true);
      agent.send(text, "voice", {
        onToken: (t) => voice.feed(t),
        onDone: (_full, interrupted) => {
          voice.setAgentBusy(false);
          if (!interrupted) voice.flush();
        },
      });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [agent.send],
  );

  const voice = useVoice({
    onFinal: (text) => sendVoice(text),
    onBargeIn: () => agent.interrupt(),
  });

  const submit = (text: string) => {
    const t = text.trim();
    if (!t) return;
    setInput("");
    if (voiceOnRef.current) {
      sendVoice(t); // typed while in voice mode: still spoken back
    } else {
      agent.send(t, "chat");
    }
  };

  const toggleVoice = async () => {
    if (voiceOn) {
      voice.stop();
      setVoiceOn(false);
    } else {
      setVoiceOn(true);
      await voice.start();
    }
  };

  const interruptAll = () => {
    voice.cancelSpeech();
    voice.setAgentBusy(false);
    agent.interrupt();
  };

  const s = agent.session;
  const h = agent.health;
  const mockMode = h?.llm_provider === "mock";

  return (
    <div className="flex h-[100dvh] flex-col">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
        <div className="flex items-center gap-2">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-600 text-sm font-bold text-white">N</div>
          <div>
            <div className="text-sm font-semibold leading-tight">Nimbus Cloud Support</div>
            <div className="flex flex-wrap items-center gap-1 text-[11px]">
              {h ? (
                <span className={`rounded px-1.5 ${mockMode ? "bg-slate-100 text-slate-600" : "bg-indigo-50 text-indigo-700"}`} title={`${h.embedder} · ${h.vector_store} · ${h.chunks} chunks`}>
                  {mockMode ? "Offline mode (mock LLM)" : h.llm_model}
                </span>
              ) : (
                <span className="text-slate-400">connecting</span>
              )}
              {agent.degraded && <span className="rounded bg-amber-100 px-1.5 text-amber-800" title={agent.degraded}>Degraded mode</span>}
              {s?.verified ? (
                <span className="rounded bg-emerald-50 px-1.5 text-emerald-700">
                  ✓ {s.customer_name} · {s.tier}
                </span>
              ) : (
                <span className="rounded bg-slate-100 px-1.5 text-slate-500">Not verified</span>
              )}
              {s?.awaiting_confirmation && <span className="rounded bg-sky-50 px-1.5 text-sky-700">awaiting confirmation</span>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <DemoAccounts onUse={submit} />
          <FaultControls faults={agent.faults} setFaults={agent.setFaults} />
          <button onClick={() => agent.reset()} className="rounded-md bg-white px-2 py-1 text-xs text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50">
            New session
          </button>
          <button onClick={() => setDrawer(!drawer)} className="rounded-md bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-700">
            Observability {agent.traces.length ? `(${agent.traces.length})` : ""}
          </button>
        </div>
      </header>

      {agent.backendDown && (
        <div className="bg-rose-50 px-4 py-2 text-center text-sm text-rose-700">
          Can&apos;t reach the backend at {API_URL}.{" "}
          <button className="underline" onClick={() => agent.retry()}>
            Retry
          </button>
        </div>
      )}

      <main className="scrollbar-thin flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl">
          <MessageList messages={agent.messages} onPrompt={submit} />
        </div>
      </main>

      <footer className="border-t border-slate-200 bg-white px-4 py-3">
        <div className="mx-auto max-w-3xl space-y-2">
          {voiceOn && (
            <VoicePanel
              analyser={voice.analyser}
              active={voice.active}
              interim={voice.interim}
              speaking={voice.speaking}
              thinking={agent.busy && !voice.speaking}
              error={voice.error}
              bargeIns={voice.bargeIns}
              onInterrupt={interruptAll}
              onExit={toggleVoice}
            />
          )}
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              submit(input);
            }}
          >
            <button
              type="button"
              onClick={toggleVoice}
              className={`h-10 shrink-0 rounded-lg px-3 text-sm font-medium ring-1 ${voiceOn ? "bg-rose-600 text-white ring-rose-600" : "bg-white text-slate-700 ring-slate-200 hover:bg-slate-50"}`}
              title="Toggle real-time voice"
            >
              {voiceOn ? "● Voice on" : "🎙 Voice"}
            </button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit(input);
                }
              }}
              rows={1}
              placeholder={voiceOn ? "Speak, or type here" : "Ask about refunds, plans, 2FA, data retention"}
              className="h-10 max-h-32 min-w-0 flex-1 resize-none rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
            />
            {agent.busy ? (
              <button type="button" onClick={interruptAll} className="h-10 shrink-0 rounded-lg bg-slate-800 px-4 text-sm font-medium text-white">
                Stop
              </button>
            ) : (
              <button type="submit" disabled={!input.trim() || !agent.sessionId} className="h-10 shrink-0 rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white disabled:opacity-40">
                Send
              </button>
            )}
          </form>
        </div>
      </footer>

      <ObservabilityDrawer traces={agent.traces} open={drawer} onClose={() => setDrawer(false)} />
    </div>
  );
}
