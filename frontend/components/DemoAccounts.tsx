"use client";

import { useEffect, useState } from "react";
import { getDemoAccounts } from "@/lib/api";
import type { DemoAccount } from "@/lib/types";

export function DemoAccounts({ onUse }: { onUse: (text: string) => void }) {
  const [accts, setAccts] = useState<DemoAccount[]>([]);
  useEffect(() => {
    getDemoAccounts().then(setAccts).catch(() => {});
  }, []);
  return (
    <details className="relative">
      <summary className="cursor-pointer list-none rounded-md bg-white px-2 py-1 text-xs text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50">Demo accounts</summary>
      <div className="absolute right-0 z-30 mt-2 w-80 rounded-lg border border-slate-200 bg-white p-2 text-xs shadow-lg">
        <p className="px-1 pb-1 text-slate-500">Mock customers. Click to send their email + PIN.</p>
        {accts.map((a) => (
          <button key={a.email} onClick={() => onUse(`${a.email} ${a.pin}`)} className="block w-full rounded p-2 text-left hover:bg-slate-50">
            <div className="flex justify-between font-medium text-slate-800">
              <span>{a.name}</span>
              <span className="rounded bg-slate-100 px-1.5 capitalize text-slate-600">
                {a.tier} · {a.contract}
              </span>
            </div>
            <div className="font-mono text-slate-500">
              {a.email} · PIN {a.pin}
            </div>
            <div className="text-slate-500">{a.try}</div>
          </button>
        ))}
      </div>
    </details>
  );
}
