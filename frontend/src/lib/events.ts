"use client";

import type { LiveEvent } from "@/types";
import { bootstrapSession } from "@/lib/api";

export type StreamStatus = "connecting" | "open" | "closed" | "error";

export class EventStream {
  private socket: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private delay = 1200;
  private closedByUser = false;
  private handlers = new Set<(event: LiveEvent) => void>();
  private statusHandlers = new Set<(status: StreamStatus) => void>();
  private status: StreamStatus = "closed";

  onEvent(handler: (event: LiveEvent) => void): () => void {
    this.handlers.add(handler);
    return () => this.handlers.delete(handler);
  }

  onStatus(handler: (status: StreamStatus) => void): () => void {
    this.statusHandlers.add(handler);
    handler(this.status);
    return () => this.statusHandlers.delete(handler);
  }

  getStatus(): StreamStatus {
    return this.status;
  }

  private setStatus(status: StreamStatus) {
    this.status = status;
    for (const handler of this.statusHandlers) handler(status);
  }

  async connect() {
    this.closedByUser = false;
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    this.setStatus("connecting");
    let session;
    try {
      session = await bootstrapSession(true);
    } catch {
      this.setStatus("error");
      this.scheduleReconnect();
      return;
    }
    const url = `${session.ws_url}?token=${encodeURIComponent(session.token)}&batch=1`;
    const socket = new WebSocket(url);
    this.socket = socket;

    socket.onopen = () => {
      this.delay = 1200;
      this.setStatus("open");
    };
    socket.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data) as LiveEvent & {
          payload?: { events?: LiveEvent[] };
        };
        if (event.type === "ping") return;
        if (event.type === "batch") {
          for (const item of event.payload?.events ?? []) {
            for (const handler of this.handlers) handler(item);
          }
          return;
        }
        for (const handler of this.handlers) handler(event);
      } catch {
        // ignore malformed frames
      }
    };
    socket.onclose = () => {
      this.socket = null;
      this.setStatus("closed");
      if (!this.closedByUser) this.scheduleReconnect();
    };
    socket.onerror = () => {
      this.setStatus("error");
      socket.close();
    };
  }

  private scheduleReconnect() {
    if (this.reconnectTimer || this.closedByUser) return;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.delay = Math.min(this.delay * 1.8, 30000);
      this.connect();
    }, this.delay);
  }

  disconnect() {
    this.closedByUser = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.socket?.close();
    this.socket = null;
    this.setStatus("closed");
  }
}

export const eventStream = new EventStream();
