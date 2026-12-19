import { getStoredConfig } from "./lib/auth";
import { GuardrailToggles, ServerMessage, TonalWebSocketClient } from "./lib/websocket";

let wsClient: TonalWebSocketClient | null = null;
let currentCallId: string | null = null;
let connectionStatus: "connecting" | "connected" | "disconnected" | "error" = "disconnected";
let pendingHold: ServerMessage | null = null;

function generateUUID(): string {
  return crypto.randomUUID();
}

function broadcastState(extra?: Record<string, unknown>): void {
  chrome.runtime
    .sendMessage({
      action: "stateUpdate",
      callId: currentCallId,
      connectionStatus,
      pendingHold,
      ...extra,
    })
    .catch(() => {
      // Popup may not be open
    });
}

async function startCall(
  sourceLang: "en" | "hi",
  targetLang: "en" | "hi",
  guardrails: GuardrailToggles
): Promise<void> {
  const config = await getStoredConfig();
  if (!config.authToken) {
    connectionStatus = "error";
    broadcastState({ error: "Please log in first." });
    return;
  }

  currentCallId = generateUUID();
  pendingHold = null;

  wsClient = new TonalWebSocketClient({
    wsBaseUrl: config.wsUrl,
    callId: currentCallId,
    authToken: config.authToken,
    sourceLang,
    targetLang,
    guardrails,
    onStatusChange: (status) => {
      connectionStatus = status;
      broadcastState();
    },
    onMessage: (msg) => {
      if (msg.type === "guardrail_hold") {
        pendingHold = msg;
        broadcastState();
      } else if (msg.type === "transcription") {
        broadcastState({ lastTranscript: msg });
      } else if (msg.type === "tts" && msg.audio) {
        broadcastState({ ttsAudio: msg.audio });
      } else if (msg.type === "call_ended") {
        currentCallId = null;
        pendingHold = null;
        broadcastState({ callEnded: msg });
      } else if (msg.type === "error") {
        broadcastState({ error: msg.message || msg.code });
      }
    },
  });

  wsClient.connect();
}

function stopCall(): void {
  wsClient?.endCall();
  wsClient = null;
  currentCallId = null;
  pendingHold = null;
  connectionStatus = "disconnected";
  broadcastState();
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  switch (message.action) {
    case "getState":
      sendResponse({ callId: currentCallId, connectionStatus, pendingHold });
      return true;
    case "startCall":
      startCall(message.sourceLang, message.targetLang, message.guardrails);
      sendResponse({ ok: true });
      return true;
    case "stopCall":
      stopCall();
      sendResponse({ ok: true });
      return true;
    case "approveHold":
      wsClient?.sendGuardrailApproval(message.holdId, Boolean(message.approved));
      pendingHold = null;
      broadcastState();
      sendResponse({ ok: true });
      return true;
    case "audioChunk":
      if (message.buffer && wsClient) {
        wsClient.sendAudioChunk(message.buffer as ArrayBuffer);
      }
      return false;
    case "meetStatus":
      broadcastState({ onMeet: Boolean(message.inCall) });
      return false;
    default:
      return false;
  }
});
