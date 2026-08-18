import { AccessToken } from "livekit-server-sdk";
import { NextResponse } from "next/server";

const ROOM_NAME = "clinic-room";

export async function GET() {
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;

  if (!apiKey || !apiSecret) {
    return NextResponse.json(
      { error: "Server is missing LIVEKIT_API_KEY / LIVEKIT_API_SECRET." },
      { status: 500 }
    );
  }

  const identity = "patient-" + Math.random().toString(36).substring(7);

  const at = new AccessToken(apiKey, apiSecret, { identity });
  at.addGrant({
    roomJoin: true,
    room: ROOM_NAME,
    canPublish: true,
    canSubscribe: true,
  });

  const token = await at.toJwt();

  return NextResponse.json({ token, identity, room: ROOM_NAME });
}
