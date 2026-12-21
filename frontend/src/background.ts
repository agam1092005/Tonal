import { getStoredConfig, isJwtExpired, refreshAccessToken } from "./lib/auth";
import { GuardrailToggles, ServerMessage, TonalWebSocketClient } from "./lib/websocket";

let wsClient: TonalWebSocketClient | null = null;
let currentCallId: string | null = null;
let connectionStatus: "connecting" | "connected" | "disconnected" | "error" = "disconnected";
let pendingHold: ServerMessage | null = null;
let lastTranscript: ServerMessage | null = null;

function generateUUID(): string {
  return crypto.randomUUID();
}

function base64ToArrayBuffer(b64: string): ArrayBuffer {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

async function ensureOffscreenDocument(): Promise<void> {
  const existing = await chrome.offscreen.hasDocument?.();
  if (existing) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: [chrome.offscreen.Reason.USER_MEDIA, chrome.offscreen.Reason.AUDIO_PLAYBACK],
    justification: "Capture Google Meet tab audio for live translation and play synthesized TTS preview.",
  });
}

function broadcastState(extra?: Record<string, unknown>): void {
  chrome.runtime
    .sendMessage({
      action: "stateUpdate",
      callId: currentCallId,
      connectionStatus,
      pendingHold,
      lastTranscript,
      ...extra,
    })
    .catch(() => {
      // Popup may not be open
    });
}

async function startTabAudioCapture(): Promise<void> {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) {
    broadcastState({ error: "No active Google Meet tab found." });
    return;
  }

  await ensureOffscreenDocument();
  const streamId = await new Promise<string>((resolve, reject) => {
    chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id! }, (id) => {
      if (chrome.runtime.lastError || !id) {
        reject(new Error(chrome.runtime.lastError?.message || "Failed to get tab stream ID"));
      } else {
        resolve(id);
      }
    });
  });
  const resp = await chrome.runtime.sendMessage({
    target: "offscreen",
    action: "startCapture",
    streamId,
  });
  if (resp && !resp.ok) {
    broadcastState({ error: `Audio capture failed: ${resp.error}` });
  }
}

async function stopTabAudioCapture(): Promise<void> {
  try {
    await chrome.runtime.sendMessage({ target: "offscreen", action: "stopCapture" });
  } catch {
    // Offscreen document may already be closed
  }
}

async function startCall(
  sourceLang: "en" | "hi",
  targetLang: "en" | "hi",
  guardrails: GuardrailToggles
): Promise<void> {
  const config = await getStoredConfig();
  let token = config.authToken;
  if (!token) {
    connectionStatus = "error";
    broadcastState({ error: "Please sign in first." });
    return;
  }

  if (isJwtExpired(token) && config.refreshToken) {
    const refreshed = await refreshAccessToken(config.backendUrl, config.refreshToken);
    if (refreshed) {
      token = refreshed;
    } else {
      connectionStatus = "error";
      broadcastState({ error: "Session expired. Please sign out and sign in again." });
      return;
    }
  }

  // Close any previous WebSocket before opening a new call
  if (wsClient) {
    wsClient.endCall();
    wsClient = null;
  }

  currentCallId = generateUUID();
  pendingHold = null;
  lastTranscript = null;

  wsClient = new TonalWebSocketClient({
    wsBaseUrl: config.wsUrl,
    callId: currentCallId,
    authToken: token,
    sourceLang,
    targetLang,
    guardrails,
    onStatusChange: (status) => {
      connectionStatus = status;
      broadcastState();
      if (status === "connected") {
        startTabAudioCapture().catch((err) => {
          broadcastState({ error: err instanceof Error ? err.message : "Could not capture tab audio" });
        });
      }
    },
    onMessage: (msg) => {
      if (msg.type === "guardrail_hold") {
        pendingHold = msg;
        broadcastState();
      } else if (msg.type === "transcription") {
        lastTranscript = msg;
        broadcastState();
      } else if (msg.type === "tts" && msg.audio) {
        chrome.runtime
          .sendMessage({ target: "offscreen", action: "playTTS", audio: msg.audio })
          .catch(() => {});
      } else if (msg.type === "call_ended") {
        stopTabAudioCapture();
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
  stopTabAudioCapture();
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
      sendResponse({ callId: currentCallId, connectionStatus, pendingHold, lastTranscript });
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
    case "audioChunkB64":
      if (message.audio && wsClient) {
        wsClient.sendAudioChunk(base64ToArrayBuffer(message.audio as string));
      }
      return false;
    case "meetStatus":
      broadcastState({ onMeet: Boolean(message.inCall) });
      return false;
    default:
      return false;
  }
});
