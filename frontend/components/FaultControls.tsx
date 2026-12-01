"use client";

import type { Faults } from "@/lib/types";

export function FaultControls({ faults, setFaults }: { faults: Faults; setFaults: (f: Faults) => void }) {
  const on = faults.tool_failure !== "off" || faults.llm_timeout || faults.llm_rate_limit;
  return (
    <details className="group relative">
      <summary className={`cursor-pointer list-none rounded-md px-2 py-1 text-xs ring-1 ${on ? "bg-rose-50 text-rose-700 ring-rose-200" : "bg-white text-slate-600 ring-slate-200"} hover:bg-slate-50`}>
        Failure injection{on ? " · ON" : ""}
      </summary>
      <div className="absolute right-0 z-30 mt-2 w-72 rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-lg">
        <p className="mb-2 text-slate-500">Applied to the next messages you send.</p>
        <label className="block font-medium text-slate-700">Simulate tool failure</label>
        <select
          className="mt-1 w-full rounded border border-slate-200 p-1"
          value={faults.tool_failure}
          onChange={(e) => setFaults({ ...faults, tool_failure: e.target.value as Faults["tool_failure"] })}
        >
          <option value="off">Off</option>
          <option value="transient">Transient (fails twice, then recovers)</option>
          <option value="persistent">Persistent (all retries fail)</option>
        </select>
        <label className="mt-2 block font-medium text-slate-700">Failing tool</label>
        <select
          className="mt-1 w-full rounded border border-slate-200 p-1"
          value={faults.tool_failure_target}
          onChange={(e) => setFaults({ ...faults, tool_failure_target: e.target.value })}
        >
          {["verify_identity", "get_subscription_tier", "get_contract_status", "fetch_tier_docs", "execute_action"].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <label className="mt-3 flex items-center gap-2">
          <input type="checkbox" checked={faults.llm_timeout} onChange={(e) => setFaults({ ...faults, llm_timeout: e.target.checked })} />
          Simulate LLM timeout (every attempt)
        </label>
        <label className="mt-1 flex items-center gap-2">
          <input type="checkbox" checked={faults.llm_rate_limit} onChange={(e) => setFaults({ ...faults, llm_rate_limit: e.target.checked })} />
          Simulate rate limit (429 once, then retry)
        </label>
      </div>
    </details>
  );
}
