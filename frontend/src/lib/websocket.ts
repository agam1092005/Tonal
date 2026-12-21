export interface GuardrailToggles {
  sensitiveData: boolean;
  register: boolean;
  profanity: boolean;
}

export type StreamDirection = "incoming" | "outgoing";

export interface ServerMessage {
  type: "ready" | "transcription" | "guardrail_hold" | "tts" | "call_ended" | "error";
  direction?: StreamDirection;
  callId?: string;
  text?: string;
  translatedText?: string;
  confidence?: number | null;
  is_final?: boolean;
  holdId?: number | string | null;
  originalText?: string;
  holdReason?: string;
  holdTimeout?: number;
  audio?: string;
  isComplete?: boolean;
  code?: string;
  message?: string;
  retryable?: boolean;
  transcriptCount?: number;
  totalDuration?: number;
}

const RECONNECT_DELAYS_MS = [3000, 6000, 12000, 30000];

export interface WebSocketClientOptions {
  wsBaseUrl: string;
  callId: string;
  authToken: string;
  sourceLang: string;
  targetLang: string;
  voiceGender: "male" | "female";
  direction: StreamDirection;
  guardrails: GuardrailToggles;
  onMessage: (msg: ServerMessage) => void;
  onStatusChange?: (status: "connecting" | "connected" | "disconnected" | "error") => void;
}

export class TonalWebSocketClient {
  private ws: WebSocket | null = null;
  private options: WebSocketClientOptions;
  private reconnectAttempt = 0;
  private intentionallyClosed = false;

  constructor(options: WebSocketClientOptions) {
    this.options = options;
  }

  connect(): void {
    this.intentionallyClosed = false;
    this.options.onStatusChange?.("connecting");

    const url = `${this.options.wsBaseUrl.replace(/\/$/, "")}/ws/call/${this.options.callId}/`;
    const ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    ws.onopen = () => {
      this.reconnectAttempt = 0;
      ws.send(
        JSON.stringify({
          type: "auth",
          token: this.options.authToken,
          sourceLang: this.options.sourceLang,
          targetLang: this.options.targetLang,
          voiceGender: this.options.voiceGender,
          direction: this.options.direction,
          guardrails: this.options.guardrails,
        })
      );
    };

    ws.onmessage = (event) => {
      if (typeof event.data !== "string") {
        return;
      }
      try {
        const msg = JSON.parse(event.data) as ServerMessage;
        if (msg.type === "ready") {
          this.options.onStatusChange?.("connected");
        }
        if (msg.type === "error" && msg.code === "auth_failed") {
          this.intentionallyClosed = true;
          this.options.onStatusChange?.("error");
        }
        this.options.onMessage(msg);
      } catch {
        // Ignore malformed server payload
      }
    };

    ws.onerror = () => {
      this.options.onStatusChange?.("error");
    };

    ws.onclose = (event) => {
      if (this.intentionallyClosed || event.code === 4001) {
        this.options.onStatusChange?.("disconnected");
        return;
      }
      if (this.reconnectAttempt < RECONNECT_DELAYS_MS.length) {
        const delay = RECONNECT_DELAYS_MS[this.reconnectAttempt++];
        setTimeout(() => this.connect(), delay);
      } else {
        this.options.onStatusChange?.("disconnected");
      }
    };
  }

  sendAudioChunk(pcm16Buffer: ArrayBuffer): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(pcm16Buffer);
    }
  }

  sendGuardrailApproval(holdId: number | string | null | undefined, approved: boolean): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(
        JSON.stringify({
          type: "guardrail_approval",
          holdId,
          approved,
        })
      );
    }
  }

  endCall(): void {
    this.intentionallyClosed = true;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "end_call" }));
    }
    this.ws?.close();
    this.ws = null;
  }
}
