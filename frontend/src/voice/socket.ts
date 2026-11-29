// Typed WebSocket client for /ws. Text frames are JSON messages; binary frames from the server
// are TTS PCM (between tts.start and tts.end); binary frames to the server are mic PCM.
import { ClientMessage, Hello, ServerMessage, parseServerMessage } from "./protocol";

export interface SocketHandlers {
  message?: (msg: ServerMessage) => void;
  audio?: (pcm: ArrayBuffer) => void;
  close?: (ev: CloseEvent) => void;
}

/** Default URL: same origin as the page, path /ws. Pass a full ws(s):// URL to override. */
export function defaultSocketUrl(path = "/ws"): string {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${location.host}${path}`;
}

export const HEARTBEAT_MS = 5000; // the server ends a session that is silent for 15 seconds

export class VoiceSocket {
  private ws: WebSocket | null = null;
  private ready: Promise<Hello> | null = null;
  hello: Hello | null = null;

  constructor(private readonly url: string, private readonly handlers: SocketHandlers) {}

  get open(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }

  /** Opens the socket (once) and resolves with the server's hello message. */
  connect(timeoutMs = 8000): Promise<Hello> {
    if (this.ready && this.ws && this.ws.readyState <= WebSocket.OPEN) return this.ready;
    const ws = new WebSocket(this.url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    this.ready = new Promise<Hello>((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("no hello from the server")), timeoutMs);
      ws.addEventListener("message", (ev: MessageEvent) => {
        // A socket this tab already replaced (StrictMode, a reconnect) must never touch the
        // live one: its late messages, "replaced" error and close are ignored.
        if (this.ws !== ws) return;
        if (typeof ev.data !== "string") {
          this.handlers.audio?.(ev.data as ArrayBuffer);
          return;
        }
        const msg = parseServerMessage(ev.data);
        if (!msg) return;
        if (msg.type === "hello") {
          clearTimeout(timer);
          this.hello = msg;
          resolve(msg);
          const beat = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ping" }));
          }, HEARTBEAT_MS);
          ws.addEventListener("close", () => clearInterval(beat));
        }
        this.handlers.message?.(msg);
      });
      ws.addEventListener("error", () => {
        clearTimeout(timer);
        reject(new Error("socket error"));
      });
      ws.addEventListener("close", (ev) => {
        clearTimeout(timer);
        const stale = this.ws !== ws && this.ws !== null;
        if (this.ws === ws) {
          this.ws = null;
          this.ready = null;
        }
        reject(new Error("socket closed")); // no effect once the hello has arrived
        if (stale) return;
        this.handlers.close?.(ev);
      });
    });
    return this.ready;
  }

  send(msg: ClientMessage): void {
    if (this.open) this.ws!.send(JSON.stringify(msg));
  }

  /** Any JSON text frame, for message types beyond the typed protocol (lesson.* etc.). */
  sendRaw(msg: { type: string } & Record<string, unknown>): void {
    if (this.open) this.ws!.send(JSON.stringify(msg));
  }

  sendAudio(pcm: ArrayBuffer): void {
    if (this.open) this.ws!.send(pcm);
  }

  close(): void {
    const ws = this.ws;
    this.ws = null;
    this.ready = null;
    ws?.close();
  }
}
