import React from "react";
import type { AgentLogEntry } from "../types";

interface AgentLogSidebarProps {
  logs: AgentLogEntry[];
}

function getAgentBadgeClass(agent: string): string {
  if (agent.startsWith("Agent 1")) {
    return "border-sky-300 bg-sky-50 text-sky-900";
  }
  if (agent.startsWith("Agent 2")) {
    return "border-indigo-300 bg-indigo-50 text-indigo-900";
  }
  if (agent.startsWith("Agent 3")) {
    return "border-amber-300 bg-amber-50 text-amber-900";
  }
  return "border-emerald-300 bg-emerald-50 text-emerald-900";
}

export const AgentLogSidebar: React.FC<AgentLogSidebarProps> = ({ logs }) => {
  return (
    <section
      aria-labelledby="diagnostics-log-heading"
      className="rounded-2xl border border-slate-200 bg-white shadow-sm"
    >
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <h2 id="diagnostics-log-heading" className="text-xs font-semibold text-slate-900">
          System Diagnostics Trace
        </h2>
        <span className="rounded-full border border-slate-300 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-800">
          {logs.length} events
        </span>
      </div>

      <div
        aria-live="polite"
        aria-relevant="additions text"
        className="max-h-80 space-y-2.5 overflow-y-auto p-4"
      >
        {logs.length === 0 ? (
          <p className="text-xs text-slate-600">No diagnostic events recorded yet.</p>
        ) : (
          logs.map((entry) => (
            <div
              key={entry.id}
              className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${getAgentBadgeClass(
                    entry.agent
                  )}`}
                >
                  {entry.agent}
                </span>
                <time
                  dateTime={entry.timestamp}
                  className="text-[11px] font-medium text-slate-600"
                >
                  {new Date(entry.timestamp).toLocaleTimeString()}
                </time>
              </div>
              <p className="mt-2 font-semibold text-slate-900">{entry.action}</p>
              <p className="mt-1 leading-relaxed text-slate-700">{entry.reasoning}</p>
              {entry.metadata && (
                <div className="mt-2 rounded-lg bg-white px-2 py-1 font-mono text-[11px] text-slate-700 ring-1 ring-slate-300">
                  {entry.metadata}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </section>
  );
};
