"use client";

import { type FormEvent, useState } from "react";

import type { Patient } from "@/lib/clinic-data";

interface PatientsPanelProps {
  patients: Patient[];
  onAdd: (name: string, dob: string, age: number) => void;
  onRemove: (id: string) => void;
}

export function PatientsPanel({ patients, onAdd, onRemove }: PatientsPanelProps) {
  const [name, setName] = useState("");
  const [dob, setDob] = useState("");
  const [age, setAge] = useState("");

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const parsedAge = Number(age);
    if (!name.trim() || !dob.trim() || !Number.isFinite(parsedAge) || parsedAge <= 0) {
      return;
    }
    onAdd(name.trim(), dob, parsedAge);
    setName("");
    setDob("");
    setAge("");
  };

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Patients</h2>
          <p className="text-sm text-slate-500">Registered and authenticated patient records.</p>
        </div>
        <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
          {patients.length} on file
        </span>
      </div>

      <form
        onSubmit={handleSubmit}
        className="mb-5 flex flex-wrap items-end gap-3 rounded-xl bg-slate-50 p-4"
      >
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-slate-500" htmlFor="patient-name">
            Full name
          </label>
          <input
            id="patient-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Jane Doe"
            className="w-44 rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-slate-500" htmlFor="patient-dob">
            Date of birth
          </label>
          <input
            id="patient-dob"
            type="date"
            value={dob}
            onChange={(event) => setDob(event.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-slate-500" htmlFor="patient-age">
            Age
          </label>
          <input
            id="patient-age"
            type="number"
            min={0}
            max={130}
            value={age}
            onChange={(event) => setAge(event.target.value)}
            placeholder="32"
            className="w-20 rounded-lg border border-slate-200 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
        <button
          type="submit"
          className="rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700"
        >
          Add Record
        </button>
      </form>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-400">
              <th className="py-2 pr-4 font-medium">Name</th>
              <th className="py-2 pr-4 font-medium">Date of birth</th>
              <th className="py-2 pr-4 font-medium">Age</th>
              <th className="py-2 pr-4 font-medium">NHS number</th>
              <th className="py-2 pr-4 text-right font-medium">Action</th>
            </tr>
          </thead>
          <tbody>
            {patients.map((patient) => (
              <tr key={patient.id} className="border-b border-slate-100 last:border-none">
                <td className="py-2.5 pr-4 font-medium text-slate-800">{patient.name}</td>
                <td className="py-2.5 pr-4 text-slate-500">{patient.dob}</td>
                <td className="py-2.5 pr-4 text-slate-500">{patient.age}</td>
                <td className="py-2.5 pr-4 text-slate-500">{patient.nhsNumber}</td>
                <td className="py-2.5 pr-4 text-right">
                  <button
                    onClick={() => onRemove(patient.id)}
                    className="rounded-full border border-red-200 px-3 py-1 text-xs font-semibold text-red-600 transition hover:bg-red-50"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {patients.length === 0 && (
              <tr>
                <td colSpan={5} className="py-6 text-center text-sm text-slate-400">
                  No patients on file yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
