"use client";

import type { EmergencyEscalation } from "@/lib/clinic-data";

interface EmergenciesTableProps {
  emergencies: EmergencyEscalation[];
}

export function EmergenciesTable({ emergencies }: EmergenciesTableProps) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5">
        <h2 className="text-lg font-semibold text-slate-900">Emergency Escalations</h2>
        <p className="text-sm text-slate-500">Calls Ava flagged for immediate clinical attention.</p>
      </div>

      <ul className="flex flex-col gap-3">
        {emergencies.map((item) => (
          <li key={item.id} className="rounded-xl border border-red-100 bg-red-50/60 p-4">
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm font-semibold text-red-700">{item.patientName}</p>
              <span className="rounded-full bg-red-600 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-white">
                {item.status}
              </span>
            </div>
            <p className="mt-1 text-sm text-slate-600">{item.reason}</p>
            <p className="mt-2 text-xs text-slate-400">{new Date(item.timestamp).toLocaleString()}</p>
          </li>
        ))}
        {emergencies.length === 0 && (
          <li className="py-6 text-center text-sm text-slate-400">
            No emergency escalations recorded.
          </li>
        )}
      </ul>
    </section>
  );
}
