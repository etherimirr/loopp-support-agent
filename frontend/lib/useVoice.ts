"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { stripCitations } from "./api";

/* Browser-native voice: Web Speech API for speech-to-text and text-to-speech, Web Audio
 * AnalyserNode for the waveform and a simple energy VAD used for barge-in. No API keys. */

type SR = any;

function getRecognitionCtor(): SR | null {
  if (typeof window === "undefined") return null;
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

function words(s: string) {
  return s.toLowerCase().match(/[a-z0-9]+/g) ?? [];
}

export interface VoiceOptions {
  onFinal: (text: string) => void;
  onBargeIn: () => void;
}

export function useVoice({ onFinal, onBargeIn }: VoiceOptions) {
  const [supported, setSupported] = useState({ stt: false, tts: false });
  const [active, setActive] = useState(false);
  const [interim, setInterim] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bargeIns, setBargeIns] = useState(0);

  const analyserRef = useRef<AnalyserNode | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recRef = useRef<SR | null>(null);
  const activeRef = useRef(false);
  const speakingRef = useRef(false);
  const agentBusyRef = useRef(false);
  const ttsBuf = useRef("");
  const spokenRef = useRef(""); // what the assistant has said this turn (echo filter)
  const pendingUtterances = useRef(0);
  const vad = useRef({ floor: 0.01, echo: 0, aboveSince: 0, ttsStartedAt: 0 });
  const cbRef = useRef({ onFinal, onBargeIn });
  cbRef.current = { onFinal, onBargeIn };

  useEffect(() => {
    setSupported({ stt: !!getRecognitionCtor(), tts: typeof window !== "undefined" && "speechSynthesis" in window });
  }, []);

  const setSpeakingBoth = (v: boolean) => {
    speakingRef.current = v;
    setSpeaking(v);
    if (v) vad.current.ttsStartedAt = performance.now();
  };

  /** Stop talking now: used by barge-in, the stop button, and new user input. */
  const cancelSpeech = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    ttsBuf.current = "";
    pendingUtterances.current = 0;
    setSpeakingBoth(false);
  }, []);

  const bargeIn = useCallback(() => {
    if (!speakingRef.current && !agentBusyRef.current) return;
    cancelSpeech();
    agentBusyRef.current = false;
    setBargeIns((n) => n + 1);
    cbRef.current.onBargeIn();
  }, [cancelSpeech]);

  const speakNow = (text: string) => {
    const clean = stripCitations(text).replace(/[*_#`>]/g, "").trim();
    if (!clean || !("speechSynthesis" in window)) return;
    const u = new SpeechSynthesisUtterance(clean);
    u.rate = 1.05;
    const voice = window.speechSynthesis.getVoices().find((v) => /en[-_]US/i.test(v.lang) && /Samantha|Google US|Jenny|Aria/i.test(v.name));
    if (voice) u.voice = voice;
    pendingUtterances.current += 1;
    u.onstart = () => setSpeakingBoth(true);
    u.onend = u.onerror = () => {
      pendingUtterances.current = Math.max(0, pendingUtterances.current - 1);
      if (pendingUtterances.current === 0) setSpeakingBoth(false);
    };
    spokenRef.current += " " + clean;
    window.speechSynthesis.speak(u);
  };

  /** Feed streamed tokens; speak sentence by sentence so audio starts before the answer finishes. */
  const feed = useCallback((token: string) => {
    if (!activeRef.current) return;
    ttsBuf.current += token;
    const m = ttsBuf.current.match(/^([\s\S]*?[.!?])(\s+|$)/);
    if (m && m[1].length > 12) {
      speakNow(m[1]);
      ttsBuf.current = ttsBuf.current.slice(m[0].length);
    }
  }, []);

  const flush = useCallback(() => {
    if (activeRef.current && ttsBuf.current.trim()) speakNow(ttsBuf.current);
    ttsBuf.current = "";
  }, []);

  const setAgentBusy = useCallback((b: boolean) => {
    agentBusyRef.current = b;
    if (b) spokenRef.current = "";
  }, []);

  const startRecognition = useCallback(() => {
    const Ctor = getRecognitionCtor();
    if (!Ctor) return;
    const rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = "en-US";
    rec.onresult = (e: any) => {
      let interimText = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        const t: string = r[0].transcript;
        if (r.isFinal) {
          const text = t.trim();
          if (!text) continue;
          // Echo filter: ignore transcripts that are just our own TTS leaking into the mic.
          const w = words(text);
          const spoken = new Set(words(spokenRef.current));
          const overlap = w.filter((x) => spoken.has(x)).length / Math.max(1, w.length);
          if (speakingRef.current && overlap > 0.6) continue;
          setInterim("");
          cbRef.current.onFinal(text);
        } else {
          interimText += t;
        }
      }
      setInterim(interimText);
      // Words while the agent talks = the user is interrupting.
      if (interimText && words(interimText).length >= 2 && speakingRef.current) {
        const spoken = new Set(words(spokenRef.current));
        const w = words(interimText);
        if (w.filter((x) => spoken.has(x)).length / w.length < 0.6) bargeIn();
      }
    };
    rec.onerror = (e: any) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        setError("Microphone permission was denied.");
        activeRef.current = false;
        setActive(false);
      }
    };
    rec.onend = () => {
      // Chrome ends recognition after silence; keep it alive while voice mode is on.
      if (activeRef.current) {
        try {
          rec.start();
        } catch {}
      }
    };
    rec.start();
    recRef.current = rec;
  }, [bargeIn]);

  const vadLoop = useCallback(() => {
    const an = analyserRef.current;
    if (!an || !activeRef.current) return;
    const buf = new Float32Array(an.fftSize);
    an.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const x of buf) sum += x * x;
    const rms = Math.sqrt(sum / buf.length);
    const v = vad.current;
    const now = performance.now();
    if (!speakingRef.current) {
      v.floor = v.floor * 0.98 + Math.min(rms, 0.05) * 0.02; // track ambient noise
    } else if (now - v.ttsStartedAt < 350) {
      v.echo = Math.max(v.echo * 0.9, rms); // learn how loud our own TTS echo is
    }
    const threshold = Math.max(0.045, v.floor * 4, speakingRef.current ? v.echo * 1.8 : 0);
    if ((speakingRef.current || agentBusyRef.current) && rms > threshold) {
      if (!v.aboveSince) v.aboveSince = now;
      if (now - v.aboveSince > 220) {
        v.aboveSince = 0;
        bargeIn();
      }
    } else {
      v.aboveSince = 0;
    }
    requestAnimationFrame(vadLoop);
  }, [bargeIn]);

  const start = useCallback(async () => {
    setError(null);
    // Voice mode is on even if the mic fails: replies are still spoken and typed input works.
    activeRef.current = true;
    setActive(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const an = ctx.createAnalyser();
      an.fftSize = 1024;
      an.smoothingTimeConstant = 0.6;
      src.connect(an);
      streamRef.current = stream;
      ctxRef.current = ctx;
      analyserRef.current = an;
    } catch {
      setError("Microphone unavailable or permission denied. You can type; replies will still be spoken.");
      return;
    }
    if (!getRecognitionCtor()) {
      setError("Live speech recognition needs Chrome or Edge. You can type; replies will still be spoken.");
    } else {
      startRecognition();
    }
    requestAnimationFrame(vadLoop);
  }, [startRecognition, vadLoop]);

  const stop = useCallback(() => {
    activeRef.current = false;
    setActive(false);
    setInterim("");
    cancelSpeech();
    try {
      recRef.current?.stop();
    } catch {}
    recRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    ctxRef.current?.close().catch(() => {});
    analyserRef.current = null;
  }, [cancelSpeech]);

  useEffect(() => stop, [stop]);

  return { supported, active, interim, speaking, error, bargeIns, analyser: analyserRef, start, stop, feed, flush, cancelSpeech, setAgentBusy };
}
