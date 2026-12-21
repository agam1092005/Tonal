import { decodeBase64PCM16, downsampleToPCM16 } from "./lib/audio";

// Incoming (Meet tab -> your headphones)
let incomingStream: MediaStream | null = null;
let incomingCtx: AudioContext | null = null;
let incomingProcessor: ScriptProcessorNode | null = null;
let incomingPlaybackCtx: AudioContext | null = null;
let incomingNextPlayTime = 0;
let incomingSuppressUntilMs = 0;

// Outgoing (your mic -> virtual mic e.g. BlackHole 2ch -> Meet)
let outgoingStream: MediaStream | null = null;
let outgoingCtx: AudioContext | null = null;
let outgoingProcessor: ScriptProcessorNode | null = null;
let outgoingPlaybackCtx: AudioContext | null = null;
let outgoingNextPlayTime = 0;
let outgoingSuppressUntilMs = 0;

const ECHO_TAIL_MS = 350;

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

async function startIncomingCapture(streamId: string): Promise<void> {
  await stopIncomingCapture();

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      // @ts-expect-error Chrome tabCapture constraints
      mandatory: {
        chromeMediaSource: "tab",
        chromeMediaSourceId: streamId,
      },
    },
    video: false,
  });

  incomingStream = stream;
  incomingCtx = new AudioContext();
  const source = incomingCtx.createMediaStreamSource(stream);

  // Mute original remote audio so user hears ONLY the translated voice
  const mutedOriginal = incomingCtx.createGain();
  mutedOriginal.gain.value = 0;
  source.connect(mutedOriginal);
  mutedOriginal.connect(incomingCtx.destination);

  incomingProcessor = incomingCtx.createScriptProcessor(4096, 1, 1);
  source.connect(incomingProcessor);
  incomingProcessor.connect(mutedOriginal);

  const sampleRate = incomingCtx.sampleRate;
  incomingProcessor.onaudioprocess = (event) => {
    if (Date.now() < incomingSuppressUntilMs) return;
    const pcm16 = downsampleToPCM16(event.inputBuffer.getChannelData(0), sampleRate);
    chrome.runtime
      .sendMessage({
        action: "audioChunkB64",
        direction: "incoming",
        audio: arrayBufferToBase64(pcm16),
      })
      .catch(() => {});
  };
}

async function stopIncomingCapture(): Promise<void> {
  if (incomingProcessor) {
    incomingProcessor.disconnect();
    incomingProcessor.onaudioprocess = null;
    incomingProcessor = null;
  }
  if (incomingStream) {
    incomingStream.getTracks().forEach((t) => t.stop());
    incomingStream = null;
  }
  if (incomingCtx) {
    await incomingCtx.close().catch(() => {});
    incomingCtx = null;
  }
  incomingNextPlayTime = 0;
  incomingSuppressUntilMs = 0;
}

async function startOutgoingCapture(): Promise<void> {
  await stopOutgoingCapture();

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
    video: false,
  });

  outgoingStream = stream;
  outgoingCtx = new AudioContext();
  const source = outgoingCtx.createMediaStreamSource(stream);

  outgoingProcessor = outgoingCtx.createScriptProcessor(4096, 1, 1);
  const silentGain = outgoingCtx.createGain();
  silentGain.gain.value = 0;
  source.connect(outgoingProcessor);
  outgoingProcessor.connect(silentGain);
  silentGain.connect(outgoingCtx.destination);

  const sampleRate = outgoingCtx.sampleRate;
  outgoingProcessor.onaudioprocess = (event) => {
    if (Date.now() < outgoingSuppressUntilMs) return;
    const pcm16 = downsampleToPCM16(event.inputBuffer.getChannelData(0), sampleRate);
    chrome.runtime
      .sendMessage({
        action: "audioChunkB64",
        direction: "outgoing",
        audio: arrayBufferToBase64(pcm16),
      })
      .catch(() => {});
  };
}

async function stopOutgoingCapture(): Promise<void> {
  if (outgoingProcessor) {
    outgoingProcessor.disconnect();
    outgoingProcessor.onaudioprocess = null;
    outgoingProcessor = null;
  }
  if (outgoingStream) {
    outgoingStream.getTracks().forEach((t) => t.stop());
    outgoingStream = null;
  }
  if (outgoingCtx) {
    await outgoingCtx.close().catch(() => {});
    outgoingCtx = null;
  }
  outgoingNextPlayTime = 0;
  outgoingSuppressUntilMs = 0;
}

async function ensurePlaybackContext(
  existing: AudioContext | null,
  sinkDeviceId?: string
): Promise<AudioContext> {
  let ctx = existing;
  if (!ctx || ctx.state === "closed") {
    ctx = new AudioContext();
  }
  if (sinkDeviceId && "setSinkId" in ctx) {
    try {
      await (ctx as AudioContext & { setSinkId: (id: string) => Promise<void> }).setSinkId(sinkDeviceId);
    } catch {
      // Fall back to default device if virtual mic sink is unavailable
    }
  }
  if (ctx.state === "suspended") {
    await ctx.resume().catch(() => {});
  }
  return ctx;
}

async function playTTS(base64Audio: string, direction: "incoming" | "outgoing", outputDeviceId?: string) {
  if (direction === "outgoing") {
    // NEVER leak outgoing translated audio onto laptop speakers.
    // Only play when routed to a dedicated virtual microphone (e.g. BlackHole 2ch).
    if (!outputDeviceId) {
      return;
    }
    outgoingPlaybackCtx = await ensurePlaybackContext(outgoingPlaybackCtx, outputDeviceId);
    const buffer = decodeBase64PCM16(base64Audio, outgoingPlaybackCtx);
    const source = outgoingPlaybackCtx.createBufferSource();
    source.buffer = buffer;
    source.connect(outgoingPlaybackCtx.destination);

    const now = outgoingPlaybackCtx.currentTime;
    const startAt = Math.max(now + 0.02, outgoingNextPlayTime);
    source.start(startAt);
    outgoingNextPlayTime = startAt + buffer.duration;
    outgoingSuppressUntilMs = Math.max(
      outgoingSuppressUntilMs,
      Date.now() + Math.max(0, (outgoingNextPlayTime - now) * 1000) + ECHO_TAIL_MS
    );
    return;
  }

  incomingPlaybackCtx = await ensurePlaybackContext(incomingPlaybackCtx);
  const buffer = decodeBase64PCM16(base64Audio, incomingPlaybackCtx);
  const source = incomingPlaybackCtx.createBufferSource();
  source.buffer = buffer;
  source.connect(incomingPlaybackCtx.destination);

  const now = incomingPlaybackCtx.currentTime;
  const startAt = Math.max(now + 0.02, incomingNextPlayTime);
  source.start(startAt);
  incomingNextPlayTime = startAt + buffer.duration;
  incomingSuppressUntilMs = Math.max(
    incomingSuppressUntilMs,
    Date.now() + Math.max(0, (incomingNextPlayTime - now) * 1000) + ECHO_TAIL_MS
  );
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.target !== "offscreen") return false;

  if (message.action === "startCapture") {
    startIncomingCapture(message.streamId)
      .then(async () => {
        if (!message.twoWayEnabled) {
          await stopOutgoingCapture();
          return { ok: true };
        }
        try {
          await startOutgoingCapture();
          return { ok: true };
        } catch (micErr) {
          const msg = micErr instanceof Error ? micErr.message : String(micErr);
          return {
            ok: false,
            error: `Incoming translation active, but mic permission is needed (${msg}). Click "Enable microphone" in Settings and notes.`,
          };
        }
      })
      .then((result) => sendResponse(result))
      .catch((err) => sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) }));
    return true;
  }
  if (message.action === "stopCapture") {
    Promise.all([stopIncomingCapture(), stopOutgoingCapture()]).then(() => sendResponse({ ok: true }));
    return true;
  }
  if (message.action === "playTTS" && message.audio) {
    playTTS(message.audio, message.direction || "incoming", message.outputDeviceId);
    sendResponse({ ok: true });
    return false;
  }
  if (message.action === "listAudioOutputs") {
    navigator.mediaDevices
      .enumerateDevices()
      .then((devices) =>
        sendResponse({
          ok: true,
          devices: devices
            .filter((d) => d.kind === "audiooutput")
            .map((d) => ({ deviceId: d.deviceId, label: d.label || `Output ${d.deviceId.slice(0, 6)}` })),
        })
      )
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  return false;
});
