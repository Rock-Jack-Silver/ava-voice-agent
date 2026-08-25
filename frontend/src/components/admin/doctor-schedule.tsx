"use client";

import { useMemo, useState } from "react";

import type { Appointment, Doctor } from "@/lib/clinic-data";
import { buildDaySlots, formatTime12h, todayISO } from "@/lib/clinic-data";

interface DoctorScheduleProps {
  doctors: Doctor[];
  appointments: Appointment[];
}

export function DoctorSchedule({ doctors, appointments }: DoctorScheduleProps) {
  const [doctorId, setDoctorId] = useState(doctors[0]?.id ?? "");
  const [date, setDate] = useState(todayISO());

  const selectedDoctor = doctors.find((doctor) => doctor.id === doctorId) ?? doctors[0];
  const slots = useMemo(() => buildDaySlots(), []);

  const bookedByTime = useMemo(() => {
    const map = new Map<string, Appointment>();
    if (!selectedDoctor) {
      return map;
    }
    appointments
      .filter((appointment) => appointment.doctor === selectedDoctor.name && appointment.date === date)
      .forEach((appointment) => map.set(appointment.time, appointment));
    return map;
  }, [appointments, selectedDoctor, date]);

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Doctor Availability</h2>
          <p className="text-sm text-slate-500">
            Free and appointment slots for the selected doctor and day.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <select
            value={selectedDoctor?.id ?? ""}
            onChange={(event) => setDoctorId(event.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          >
            {doctors.map((doctor) => (
              <option key={doctor.id} value={doctor.id}>
                {doctor.name}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={date}
            onChange={(event) => setDate(event.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
      </div>

      {!selectedDoctor ? (
        <p className="text-sm text-slate-400">Add a doctor to see their schedule.</p>
      ) : (
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-6">
          {slots.map((slot) => {
            const booked = bookedByTime.get(slot);
            return (
              <div
                key={slot}
                title={booked ? `${booked.patientName} — ${booked.type}` : "Free"}
                className={`rounded-lg border px-2 py-2 text-center text-xs font-medium ${
                  booked
                    ? "border-red-200 bg-red-50 text-red-700"
                    : "border-teal-200 bg-teal-50 text-teal-700"
                }`}
              >
                <p>{formatTime12h(slot)}</p>
                <p className="mt-0.5 text-[10px] uppercase tracking-wide opacity-70">
                  {booked ? "Booked" : "Free"}
                </p>
              </div>
            );
          })}
        </div>
      )}

      <div className="mt-4 flex items-center gap-4 text-xs text-slate-500">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-teal-500" /> Free slot
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Appointment booked
        </span>
      </div>
    </section>
  );
}
