"use client";

import { useEffect, useRef } from "react";

interface Props {
  analyser: React.MutableRefObject<AnalyserNode | null>;
  active: boolean;
  interim: string;
  speaking: boolean;
  thinking: boolean;
  error: string | null;
  bargeIns: number;
  onInterrupt: () => void;
  onExit: () => void;
}

/** Live mic waveform (Web Audio AnalyserNode) + state + interim transcript. */
export function VoicePanel({ analyser, active, interim, speaking, thinking, error, bargeIns, onInterrupt, onExit }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef({ speaking, thinking });
  stateRef.current = { speaking, thinking };

  useEffect(() => {
    let raf = 0;
    const draw = (t: number) => {
      const c = canvas.current;
      const an = analyser.current;
      if (c) {
        const dpr = window.devicePixelRatio || 1;
        const w = c.clientWidth;
        const h = c.clientHeight;
        if (c.width !== w * dpr) {
          c.width = w * dpr;
          c.height = h * dpr;
        }
        const g = c.getContext("2d")!;
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        g.clearRect(0, 0, w, h);
        const { speaking, thinking } = stateRef.current;
        // user's mic
        if (an) {
          const buf = new Float32Array(an.fftSize);
          an.getFloatTimeDomainData(buf);
          g.lineWidth = 2;
          g.strokeStyle = "#4f46e5";
          g.beginPath();
          for (let i = 0; i < buf.length; i++) {
            const x = (i / (buf.length - 1)) * w;
            const y = h / 2 + buf[i] * h * 1.6;
            i ? g.lineTo(x, y) : g.moveTo(x, y);
          }
          g.stroke();
        }
        // assistant speaking: synthetic wave (TTS audio is not exposed to Web Audio)
        if (speaking || thinking) {
          g.lineWidth = 2;
          g.strokeStyle = speaking ? "rgba(16,185,129,0.85)" : "rgba(148,163,184,0.7)";
          g.beginPath();
          const amp = speaking ? h * 0.28 : h * 0.06;
          for (let x = 0; x <= w; x += 3) {
            const y = h / 2 + Math.sin(x / 18 + t / 120) * amp * Math.sin((x / w) * Math.PI) * (0.6 + 0.4 * Math.sin(t / 300));
            x ? g.lineTo(x, y) : g.moveTo(x, y);
          }
          g.stroke();
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [analyser]);

  const label = !active ? "Starting microphone" : error && !speaking && !thinking ? "Voice replies on (no mic)" : speaking ? "Speaking · just talk to interrupt" : thinking ? "Thinking" : "Listening";
  return (
    <div className="rounded-xl border border-indigo-100 bg-gradient-to-b from-indigo-50 to-white p-3">
      <div className="flex items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 font-medium text-indigo-900">
          <span className={`h-2 w-2 rounded-full ${speaking ? "bg-emerald-500" : thinking ? "bg-slate-400" : "animate-pulse bg-rose-500"}`} />
          {label}
          {bargeIns > 0 && <span className="rounded bg-white px-1.5 text-[10px] text-slate-500">{bargeIns} interruption{bargeIns > 1 ? "s" : ""} handled</span>}
        </div>
        <div className="flex gap-2">
          {(speaking || thinking) && (
            <button onClick={onInterrupt} className="rounded-md bg-white px-2 py-1 text-slate-700 shadow-sm ring-1 ring-slate-200 hover:bg-slate-50">
              Interrupt
            </button>
          )}
          <button onClick={onExit} className="rounded-md bg-white px-2 py-1 text-slate-700 shadow-sm ring-1 ring-slate-200 hover:bg-slate-50">
            Back to chat
          </button>
        </div>
      </div>
      <canvas ref={canvas} className="mt-2 h-16 w-full" aria-label="audio waveform" />
      <div className="min-h-[1.5rem] text-sm italic text-slate-600">{interim || (active && !speaking && !thinking ? "Say something like “I need a refund for my last invoice”" : "")}</div>
      {error && <div className="mt-1 text-xs text-rose-600">{error}</div>}
    </div>
  );
}
