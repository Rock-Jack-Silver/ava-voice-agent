"use client";

import { useState } from "react";

import {
  type Appointment,
  type Doctor,
  type EmergencyEscalation,
  type Patient,
  INITIAL_APPOINTMENTS,
  INITIAL_DOCTORS,
  INITIAL_EMERGENCIES,
  INITIAL_PATIENTS,
  generateId,
} from "@/lib/clinic-data";

import { PatientsPanel } from "./patients-panel";
import { DoctorsPanel } from "./doctors-panel";
import { SchedulesTable } from "./schedules-table";
import { EmergenciesTable } from "./emergencies-table";
import { DoctorSchedule } from "./doctor-schedule";

export function AdminDashboard() {
  const [doctors, setDoctors] = useState<Doctor[]>(INITIAL_DOCTORS);
  const [patients, setPatients] = useState<Patient[]>(INITIAL_PATIENTS);
  const [appointments, setAppointments] = useState<Appointment[]>(INITIAL_APPOINTMENTS);
  const [emergencies] = useState<EmergencyEscalation[]>(INITIAL_EMERGENCIES);

  const addDoctor = (name: string, specialty: string) => {
    setDoctors((prev) => [...prev, { id: generateId("doc"), name, specialty }]);
  };

  const removeDoctor = (id: string) => {
    setDoctors((prev) => prev.filter((doctor) => doctor.id !== id));
  };

  const addPatient = (name: string, dob: string, age: number) => {
    setPatients((prev) => {
      const sequence = prev.length + 1;
      return [
        ...prev,
        {
          id: generateId("pat"),
          name,
          dob,
          age,
          nhsNumber: `900-${200 + sequence}-${4000 + sequence}`,
        },
      ];
    });
  };

  const removePatient = (id: string) => {
    setPatients((prev) => prev.filter((patient) => patient.id !== id));
  };

  const removeAppointment = (id: string) => {
    setAppointments((prev) => prev.filter((appointment) => appointment.id !== id));
  };

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <div className="mb-8">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-teal-600">
          Clinic Operations
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">Admin Dashboard</h1>
        <p className="mt-1 text-sm text-slate-500">
          Live view of patients, schedules, and escalations captured during Ava&apos;s calls.
        </p>
      </div>

      <div className="grid gap-8">
        <PatientsPanel patients={patients} onAdd={addPatient} onRemove={removePatient} />

        <div className="grid gap-8 lg:grid-cols-[1.15fr_1fr]">
          <SchedulesTable appointments={appointments} onRemove={removeAppointment} />
          <EmergenciesTable emergencies={emergencies} />
        </div>

        <DoctorsPanel doctors={doctors} onAdd={addDoctor} onRemove={removeDoctor} />

        <DoctorSchedule doctors={doctors} appointments={appointments} />
      </div>
    </div>
  );
}
