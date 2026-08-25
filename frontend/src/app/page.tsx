"use client";

import { useState } from "react";

import { AdminDashboard } from "@/components/admin/admin-dashboard";
import { CallCenter } from "@/components/call-center";

type ViewTab = "call-center" | "admin";

const TABS: { id: ViewTab; label: string }[] = [
  { id: "call-center", label: "Call Center" },
  { id: "admin", label: "Admin Dashboard" },
];

export default function Home() {
  const [tab, setTab] = useState<ViewTab>("call-center");

  return (
    <div className="flex min-h-screen flex-col bg-[var(--background)]">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/85 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-teal-500 text-sm font-bold text-white">
              A
            </div>
            <div>
              <p className="text-base font-semibold leading-tight tracking-tight text-slate-900">
                Ava
              </p>
              <p className="text-[11px] font-medium uppercase tracking-widest text-slate-400">
                Clinic Voice Platform
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100 p-1">
            {TABS.map((item) => (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`rounded-full px-4 py-1.5 text-sm font-medium transition ${
                  tab === item.id
                    ? "bg-white text-indigo-700 shadow-sm"
                    : "text-slate-500 hover:text-slate-700"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="flex-1">{tab === "call-center" ? <CallCenter /> : <AdminDashboard />}</main>
    </div>
  );
}
