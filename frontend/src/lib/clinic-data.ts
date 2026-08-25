/**
 * Client-only mock data for the Admin Dashboard. Mirrors the shape of records
 * Ava's MongoDB-backed MCP tools (see `ava.py`) create during real calls, but
 * this module holds no network or database access — it is local React state only.
 */

export type AppointmentType = "General Checkup" | "Blood Test" | "Doctor Visit";
export type AppointmentStatus = "booked" | "pending_results" | "completed";
export type EscalationStatus = "Active" | "Resolved";

export interface Doctor {
  id: string;
  name: string;
  specialty: string;
}

export interface Patient {
  id: string;
  name: string;
  dob: string;
  age: number;
  nhsNumber: string;
}

export interface Appointment {
  id: string;
  patientName: string;
  doctor: string;
  type: AppointmentType;
  date: string;
  time: string;
  status: AppointmentStatus;
}

export interface EmergencyEscalation {
  id: string;
  patientName: string;
  reason: string;
  timestamp: string;
  status: EscalationStatus;
}

export const CLINIC_OPEN_HOUR = 9;
export const CLINIC_CLOSE_HOUR = 21;
export const SLOT_MINUTES = 30;

function isoDateWithOffset(offsetDays: number): string {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

export function todayISO(): string {
  return isoDateWithOffset(0);
}

export const INITIAL_DOCTORS: Doctor[] = [
  { id: "doc-smith", name: "Dr. Smith", specialty: "General Practice" },
  { id: "doc-patel", name: "Dr. Patel", specialty: "General Practice" },
  { id: "doc-chen", name: "Dr. Chen", specialty: "General Practice" },
  { id: "doc-khan", name: "Dr. Khan", specialty: "General Practice" },
];

export const INITIAL_PATIENTS: Patient[] = [
  { id: "pat-1", name: "Sandeep Srinivasan", dob: "2001-11-26", age: 24, nhsNumber: "123-456-7890" },
  { id: "pat-2", name: "Priya Nair", dob: "1994-03-12", age: 32, nhsNumber: "234-567-8901" },
  { id: "pat-3", name: "James Walker", dob: "1978-07-04", age: 48, nhsNumber: "345-678-9012" },
];

export const INITIAL_APPOINTMENTS: Appointment[] = [
  { id: "apt-1", patientName: "Sandeep Srinivasan", doctor: "Dr. Patel", type: "Doctor Visit", date: isoDateWithOffset(0), time: "10:00", status: "booked" },
  { id: "apt-2", patientName: "Priya Nair", doctor: "Phlebotomy", type: "Blood Test", date: isoDateWithOffset(0), time: "11:30", status: "pending_results" },
  { id: "apt-3", patientName: "James Walker", doctor: "Dr. Smith", type: "Doctor Visit", date: isoDateWithOffset(0), time: "14:00", status: "booked" },
  { id: "apt-4", patientName: "James Walker", doctor: "Duty GP", type: "General Checkup", date: isoDateWithOffset(1), time: "09:30", status: "booked" },
  { id: "apt-5", patientName: "Priya Nair", doctor: "Dr. Chen", type: "Doctor Visit", date: isoDateWithOffset(0), time: "16:30", status: "completed" },
];

export const INITIAL_EMERGENCIES: EmergencyEscalation[] = [
  {
    id: "esc-1",
    patientName: "Unregistered caller",
    reason: "Reported sudden chest pain and shortness of breath during triage.",
    timestamp: new Date().toISOString(),
    status: "Active",
  },
];

export function generateId(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 9)}`;
}

export function formatTime12h(time: string): string {
  const [hourStr, minuteStr] = time.split(":");
  const hour = Number(hourStr);
  const period = hour >= 12 ? "PM" : "AM";
  const displayHour = ((hour + 11) % 12) + 1;
  return `${displayHour}:${minuteStr} ${period}`;
}

export function buildDaySlots(): string[] {
  const slots: string[] = [];
  for (let hour = CLINIC_OPEN_HOUR; hour < CLINIC_CLOSE_HOUR; hour += 1) {
    for (let minute = 0; minute < 60; minute += SLOT_MINUTES) {
      slots.push(`${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`);
    }
  }
  return slots;
}
