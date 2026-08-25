"use client";

import { useCallback, useState } from "react";
import {
  BarVisualizer,
  DisconnectButton,
  LiveKitRoom,
  RoomAudioRenderer,
  useVoiceAssistant,
} from "@livekit/components-react";

function GlowWell({ children, live }: { children: React.ReactNode; live: boolean }) {
  return (
    <div className="relative h-40 w-full max-w-sm">
      <div
        className={`absolute inset-0 rounded-[28px] bg-gradient-to-br from-indigo-500/40 via-teal-400/30 to-transparent blur-xl ${
          live ? "animate-pulse-glow" : ""
        }`}
        aria-hidden
      />
      <div className="relative flex h-full w-full items-center justify-center rounded-[28px] border border-indigo-400/30 bg-slate-900 shadow-[0_0_0_1px_rgba(79,70,229,0.15),0_20px_45px_-20px_rgba(15,23,42,0.55)]">
        {children}
      </div>
    </div>
  );
}

function IdleMark() {
  return (
    <div className="flex flex-col items-center gap-2">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-teal-400 text-xl font-bold text-white">
        A
      </div>
      <p className="text-xs font-medium uppercase tracking-widest text-slate-400">Ready</p>
    </div>
  );
}

function VoicePanel({ onDisconnected }: { onDisconnected: () => void }) {
  const { state, audioTrack } = useVoiceAssistant();

  return (
    <div className="flex flex-col items-center gap-7">
      <GlowWell live>
        <BarVisualizer
          state={state}
          barCount={7}
          trackRef={audioTrack}
          className="h-20 w-full max-w-xs [&>span]:!rounded-full [&>span]:!bg-gradient-to-t [&>span]:!from-indigo-400 [&>span]:!to-teal-300 [&>span]:transition-all [&>span]:duration-300"
        />
      </GlowWell>
      <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">
        {state ?? "connecting"}
      </p>
      <RoomAudioRenderer />
      <DisconnectButton
        onClick={onDisconnected}
        className="rounded-full border-2 border-red-400 bg-white px-7 py-2.5 text-sm font-semibold text-red-600 shadow-sm transition hover:bg-red-50"
      >
        End Call
      </DisconnectButton>
    </div>
  );
}

export function CallCenter() {
  const [token, setToken] = useState("");
  const [isConnecting, setIsConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const serverUrl = process.env.NEXT_PUBLIC_LIVEKIT_URL;

  const startCall = useCallback(async () => {
    setError(null);
    setIsConnecting(true);
    try {
      const res = await fetch("/api/token");
      if (!res.ok) {
        throw new Error("Failed to fetch a call token.");
      }
      const data = await res.json();
      setToken(data.token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setIsConnecting(false);
    }
  }, []);

  const endCall = useCallback(() => {
    setToken("");
  }, []);

  return (
    <div className="flex min-h-[calc(100vh-73px)] items-center justify-center px-6 py-16">
      <div className="w-full max-w-md">
        <div className="mb-10 text-center">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-teal-600">
            GP Surgery Voice Line
          </p>
          <h1 className="mt-3 text-4xl font-bold tracking-tight text-slate-900">Talk to Ava</h1>
          <p className="mx-auto mt-3 max-w-sm text-sm leading-relaxed text-slate-500">
            Ava is our AI clinical receptionist. She triages calls, registers new patients, and
            books routine appointments — day or night.
          </p>
        </div>

        <div className="rounded-3xl border border-slate-200 bg-white p-8 shadow-sm">
          {error && (
            <p className="mb-5 rounded-xl bg-red-50 px-4 py-2.5 text-sm text-red-600">{error}</p>
          )}

          {!token ? (
            <div className="flex flex-col items-center gap-7 py-2">
              <GlowWell live={false}>
                <IdleMark />
              </GlowWell>
              <button
                onClick={startCall}
                disabled={isConnecting}
                className="w-full rounded-full bg-gradient-to-r from-indigo-600 to-teal-500 px-6 py-3 text-sm font-semibold text-white shadow-md shadow-indigo-500/20 transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isConnecting ? "Connecting…" : "Start Call"}
              </button>
            </div>
          ) : (
            <LiveKitRoom
              token={token}
              serverUrl={serverUrl}
              connect={true}
              audio={true}
              video={false}
              onDisconnected={endCall}
              className="flex justify-center py-2"
            >
              <VoicePanel onDisconnected={endCall} />
            </LiveKitRoom>
          )}
        </div>
      </div>
    </div>
  );
}
