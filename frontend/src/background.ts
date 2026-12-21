import { getStoredConfig, isJwtExpired, refreshAccessToken, VoiceGender } from "./lib/auth";
import { GuardrailToggles, ServerMessage, StreamDirection, TonalWebSocketClient } from "./lib/websocket";

let incomingWs: TonalWebSocketClient | null = null;
let outgoingWs: TonalWebSocketClient | null = null;
let currentCallId: string | null = null;
let outgoingCallId: string | null = null;
let outputDeviceId = "";
let connectionStatus: "connecting" | "connected" | "disconnected" | "error" = "disconnected";
let pendingHold: ServerMessage | null = null;
let lastIncoming: ServerMessage | null = null;
let lastOutgoing: ServerMessage | null = null;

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
    justification: "Capture Meet tab and microphone audio for live two-way translation and TTS playback.",
  });
}

function broadcastState(extra?: Record<string, unknown>): void {
  chrome.runtime
    .sendMessage({
      action: "stateUpdate",
      callId: currentCallId,
      connectionStatus,
      pendingHold,
      lastTranscript: lastIncoming,
      lastOutgoing,
      ...extra,
    })
    .catch(() => {
      // Popup may not be open
    });
}

async function startAudioCapture(twoWayEnabled: boolean): Promise<void> {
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
    twoWayEnabled,
  });
  if (resp && !resp.ok) {
    broadcastState({ error: `Audio capture failed: ${resp.error}` });
  }
}

async function stopAudioCapture(): Promise<void> {
  try {
    await chrome.runtime.sendMessage({ target: "offscreen", action: "stopCapture" });
  } catch {
    // Offscreen document may already be closed
  }
}

async function startCall(
  sourceLang: "en" | "hi",
  targetLang: "en" | "hi",
  voiceGender: VoiceGender,
  twoWayEnabled: boolean,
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

  stopCall();
  outputDeviceId = config.outputDeviceId || "";
  currentCallId = generateUUID();
  pendingHold = null;
  lastIncoming = null;
  lastOutgoing = null;

  const makeHandlers = (direction: StreamDirection) => (msg: ServerMessage) => {
    if (msg.type === "guardrail_hold") {
      pendingHold = msg;
      broadcastState();
    } else if (msg.type === "transcription") {
      if (direction === "outgoing") {
        lastOutgoing = msg;
      } else {
        lastIncoming = msg;
      }
      broadcastState();
    } else if (msg.type === "tts" && msg.audio) {
      chrome.runtime
        .sendMessage({
          target: "offscreen",
          action: "playTTS",
          direction,
          audio: msg.audio,
          outputDeviceId: direction === "outgoing" ? outputDeviceId : "",
        })
        .catch(() => {});
    } else if (msg.type === "call_ended" && direction === "incoming") {
      stopCall();
      broadcastState({ callEnded: msg });
    } else if (msg.type === "error") {
      broadcastState({ error: msg.message || msg.code });
    }
  };

  // Stream 1: Incoming (Meet tab audio -> sourceLang -> targetLang -> your headphones)
  incomingWs = new TonalWebSocketClient({
    wsBaseUrl: config.wsUrl,
    callId: currentCallId,
    authToken: token,
    sourceLang,
    targetLang,
    voiceGender,
    direction: "incoming",
    guardrails,
    onStatusChange: (status) => {
      connectionStatus = status;
      broadcastState();
      if (status === "connected") {
        startAudioCapture(twoWayEnabled).catch((err) => {
          broadcastState({ error: err instanceof Error ? err.message : "Could not capture audio" });
        });
      }
    },
    onMessage: makeHandlers("incoming"),
  });
  incomingWs.connect();

  // Stream 2 (Optional): Outgoing (your mic -> targetLang -> sourceLang -> virtual mic e.g. BlackHole 2ch)
  if (twoWayEnabled) {
    outgoingCallId = generateUUID();
    outgoingWs = new TonalWebSocketClient({
      wsBaseUrl: config.wsUrl,
      callId: outgoingCallId,
      authToken: token,
      sourceLang: targetLang,
      targetLang: sourceLang,
      voiceGender,
      direction: "outgoing",
      guardrails,
      onMessage: makeHandlers("outgoing"),
    });
    outgoingWs.connect();
  }
}

function stopCall(): void {
  stopAudioCapture();
  incomingWs?.endCall();
  outgoingWs?.endCall();
  incomingWs = null;
  outgoingWs = null;
  currentCallId = null;
  outgoingCallId = null;
  pendingHold = null;
  connectionStatus = "disconnected";
  broadcastState();
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  switch (message.action) {
    case "getState":
      sendResponse({ callId: currentCallId, connectionStatus, pendingHold, lastTranscript: lastIncoming, lastOutgoing });
      return true;
    case "startCall":
      startCall(
        message.sourceLang,
        message.targetLang,
        message.voiceGender || "male",
        Boolean(message.twoWayEnabled),
        message.guardrails
      );
      sendResponse({ ok: true });
      return true;
    case "stopCall":
      stopCall();
      sendResponse({ ok: true });
      return true;
    case "approveHold":
      incomingWs?.sendGuardrailApproval(message.holdId, Boolean(message.approved));
      outgoingWs?.sendGuardrailApproval(message.holdId, Boolean(message.approved));
      pendingHold = null;
      broadcastState();
      sendResponse({ ok: true });
      return true;
    case "audioChunkB64":
      if (message.audio) {
        const buffer = base64ToArrayBuffer(message.audio as string);
        if (message.direction === "outgoing") {
          outgoingWs?.sendAudioChunk(buffer);
        } else {
          incomingWs?.sendAudioChunk(buffer);
        }
      }
      return false;
    case "listAudioOutputs":
      ensureOffscreenDocument()
        .then(() => chrome.runtime.sendMessage({ target: "offscreen", action: "listAudioOutputs" }))
        .then((resp) => sendResponse(resp))
        .catch((err) => sendResponse({ ok: false, error: String(err) }));
      return true;
    case "meetStatus":
      broadcastState({ onMeet: Boolean(message.inCall) });
      return false;
    default:
      return false;
  }
});
