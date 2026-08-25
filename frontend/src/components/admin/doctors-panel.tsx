"use client";

import { type FormEvent, useState } from "react";

import type { Doctor } from "@/lib/clinic-data";

interface DoctorsPanelProps {
  doctors: Doctor[];
  onAdd: (name: string, specialty: string) => void;
  onRemove: (id: string) => void;
}

export function DoctorsPanel({ doctors, onAdd, onRemove }: DoctorsPanelProps) {
  const [name, setName] = useState("");
  const [specialty, setSpecialty] = useState("General Practice");

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      return;
    }
    const fullName = trimmed.toLowerCase().startsWith("dr") ? trimmed : `Dr. ${trimmed}`;
    onAdd(fullName, specialty.trim() || "General Practice");
    setName("");
  };

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Doctors</h2>
          <p className="text-sm text-slate-500">Clinic roster used for doctor-visit bookings.</p>
        </div>
        <span className="rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-700">
          {doctors.length} on roster
        </span>
      </div>

      <form
        onSubmit={handleSubmit}
        className="mb-5 flex flex-wrap items-end gap-3 rounded-xl bg-slate-50 p-4"
      >
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-slate-500" htmlFor="doctor-name">
            Doctor name
          </label>
          <input
            id="doctor-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Okafor"
            className="w-44 rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-slate-500" htmlFor="doctor-specialty">
            Specialty
          </label>
          <input
            id="doctor-specialty"
            value={specialty}
            onChange={(event) => setSpecialty(event.target.value)}
            className="w-44 rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
        <button
          type="submit"
          className="rounded-full bg-teal-600 px-5 py-2 text-sm font-semibold text-white transition hover:bg-teal-700"
        >
          Add Record
        </button>
      </form>

      <div className="flex flex-wrap gap-3">
        {doctors.map((doctor) => (
          <div
            key={doctor.id}
            className="flex items-center gap-3 rounded-full border border-slate-200 bg-slate-50 px-4 py-2"
          >
            <div>
              <p className="text-sm font-semibold text-slate-800">{doctor.name}</p>
              <p className="text-xs text-slate-500">{doctor.specialty}</p>
            </div>
            <button
              onClick={() => onRemove(doctor.id)}
              className="rounded-full border border-red-200 px-2.5 py-1 text-xs font-semibold text-red-600 transition hover:bg-red-50"
            >
              Delete
            </button>
          </div>
        ))}
        {doctors.length === 0 && (
          <p className="text-sm text-slate-400">No doctors on the roster yet.</p>
        )}
      </div>
    </section>
  );
}
