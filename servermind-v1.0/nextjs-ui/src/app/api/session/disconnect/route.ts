import { NextRequest, NextResponse } from "next/server";
import { ipcFetch } from "@/lib/ipc-client";

export async function POST(req: NextRequest) {
  try {
    // Accept optional { session_uuid } body for targeted disconnect
    let body: Record<string, string> = {};
    try {
      body = await req.json();
    } catch {
      // no body — will be handled by IPC (disconnects first active)
    }
    const res = await ipcFetch("/session/disconnect", {
      method: "POST",
      body: JSON.stringify(body),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json({ error: String(err) }, { status: 503 });
  }
}
