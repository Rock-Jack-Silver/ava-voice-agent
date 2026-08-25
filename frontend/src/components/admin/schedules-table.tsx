"use client";

import type { Appointment } from "@/lib/clinic-data";
import { formatTime12h } from "@/lib/clinic-data";

interface SchedulesTableProps {
  appointments: Appointment[];
  onRemove: (id: string) => void;
}

const STATUS_STYLES: Record<Appointment["status"], string> = {
  booked: "bg-indigo-50 text-indigo-700",
  pending_results: "bg-amber-50 text-amber-700",
  completed: "bg-slate-100 text-slate-600",
};

const STATUS_LABELS: Record<Appointment["status"], string> = {
  booked: "Booked",
  pending_results: "Pending results",
  completed: "Completed",
};

export function SchedulesTable({ appointments, onRemove }: SchedulesTableProps) {
  const sorted = [...appointments].sort((a, b) =>
    `${a.date}${a.time}`.localeCompare(`${b.date}${b.time}`)
  );

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5">
        <h2 className="text-lg font-semibold text-slate-900">Schedules &amp; Appointments</h2>
        <p className="text-sm text-slate-500">Every booking captured through Ava&apos;s voice line.</p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-400">
              <th className="py-2 pr-4 font-medium">Patient</th>
              <th className="py-2 pr-4 font-medium">Doctor</th>
              <th className="py-2 pr-4 font-medium">Type</th>
              <th className="py-2 pr-4 font-medium">When</th>
              <th className="py-2 pr-4 font-medium">Status</th>
              <th className="py-2 pr-4 text-right font-medium">Action</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((appointment) => (
              <tr key={appointment.id} className="border-b border-slate-100 last:border-none">
                <td className="py-2.5 pr-4 font-medium text-slate-800">{appointment.patientName}</td>
                <td className="py-2.5 pr-4 text-slate-500">{appointment.doctor}</td>
                <td className="py-2.5 pr-4 text-slate-500">{appointment.type}</td>
                <td className="py-2.5 pr-4 text-slate-500">
                  {appointment.date} · {formatTime12h(appointment.time)}
                </td>
                <td className="py-2.5 pr-4">
                  <span
                    className={`rounded-full px-2.5 py-1 text-xs font-semibold ${STATUS_STYLES[appointment.status]}`}
                  >
                    {STATUS_LABELS[appointment.status]}
                  </span>
                </td>
                <td className="py-2.5 pr-4 text-right">
                  <button
                    onClick={() => onRemove(appointment.id)}
                    className="rounded-full border border-red-200 px-3 py-1 text-xs font-semibold text-red-600 transition hover:bg-red-50"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr>
                <td colSpan={6} className="py-6 text-center text-sm text-slate-400">
                  No appointments booked yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
