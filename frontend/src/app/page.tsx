"use client";

import { useCallback, useState } from "react";
import {
  BarVisualizer,
  DisconnectButton,
  LiveKitRoom,
  RoomAudioRenderer,
  useVoiceAssistant,
} from "@livekit/components-react";

function CallPanel({ onDisconnected }: { onDisconnected: () => void }) {
  const { state, audioTrack } = useVoiceAssistant();

  return (
    <div className="flex flex-col items-center gap-6">
      <div className="h-32 w-full max-w-sm rounded-xl bg-slate-900/5 flex items-center justify-center">
        <BarVisualizer
          state={state}
          barCount={7}
          trackRef={audioTrack}
          className="h-20 w-full max-w-xs"
        />
      </div>
      <p className="text-sm font-medium capitalize text-slate-500">
        {state ?? "connecting"}
      </p>
      <RoomAudioRenderer />
      <DisconnectButton
        onClick={onDisconnected}
        className="rounded-full bg-red-600 px-6 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-red-700"
      >
        End Call
      </DisconnectButton>
    </div>
  );
}

export default function Home() {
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
    <main className="flex min-h-screen flex-1 items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-8 text-center">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-600">
            GP Surgery Voice Line
          </p>
          <h1 className="mt-2 text-2xl font-bold text-slate-900">
            Talk to Ava
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Ava is our AI receptionist. She can triage your call, register new
            patients, and book routine appointments.
          </p>
        </div>

        {error && (
          <p className="mb-4 rounded-lg bg-red-50 px-4 py-2 text-sm text-red-600">
            {error}
          </p>
        )}

        {!token ? (
          <button
            onClick={startCall}
            disabled={isConnecting}
            className="w-full rounded-full bg-sky-600 px-6 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isConnecting ? "Connecting..." : "Start Call"}
          </button>
        ) : (
          <LiveKitRoom
            token={token}
            serverUrl={serverUrl}
            connect={true}
            audio={true}
            video={false}
            onDisconnected={endCall}
            className="flex justify-center"
          >
            <CallPanel onDisconnected={endCall} />
          </LiveKitRoom>
        )}
      </div>
    </main>
  );
}
