import { decodeBase64PCM16, downsampleToPCM16 } from "./lib/audio";

let captureStream: MediaStream | null = null;
let captureCtx: AudioContext | null = null;
let processor: ScriptProcessorNode | null = null;
let playbackCtx: AudioContext | null = null;
let nextPlayTime = 0;

// Echo suppression gate: pause sending audio chunks while Tonal's own TTS plays (+ tail buffer)
const ECHO_TAIL_MS = 350;
let suppressUntilMs = 0;

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

async function startCapture(streamId: string): Promise<void> {
  await stopCapture();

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

  captureStream = stream;
  captureCtx = new AudioContext();
  const source = captureCtx.createMediaStreamSource(stream);

  // Keep original Meet audio softly audible without overpowering translated voice
  const originalGain = captureCtx.createGain();
  originalGain.gain.value = 0.2;
  source.connect(originalGain);
  originalGain.connect(captureCtx.destination);

  processor = captureCtx.createScriptProcessor(4096, 1, 1);
  source.connect(processor);

  // Keep ScriptProcessor active without feeding captured signal back to output
  const silentGain = captureCtx.createGain();
  silentGain.gain.value = 0;
  processor.connect(silentGain);
  silentGain.connect(captureCtx.destination);

  const inputSampleRate = captureCtx.sampleRate;
  processor.onaudioprocess = (event) => {
    // Drop outbound chunks while our own translated TTS is playing to prevent echo loops
    if (Date.now() < suppressUntilMs) {
      return;
    }
    const channelData = event.inputBuffer.getChannelData(0);
    const pcm16 = downsampleToPCM16(channelData, inputSampleRate);
    const b64 = arrayBufferToBase64(pcm16);
    chrome.runtime.sendMessage({ action: "audioChunkB64", audio: b64 }).catch(() => {});
  };
}

async function stopCapture(): Promise<void> {
  if (processor) {
    processor.disconnect();
    processor.onaudioprocess = null;
    processor = null;
  }
  if (captureStream) {
    captureStream.getTracks().forEach((t) => t.stop());
    captureStream = null;
  }
  if (captureCtx) {
    await captureCtx.close().catch(() => {});
    captureCtx = null;
  }
  nextPlayTime = 0;
  suppressUntilMs = 0;
}

/**
 * Queue synthesized TTS clips sequentially and engage echo suppression gate
 * for the clip duration + tail guard so Tonal never re-transcribes its own voice.
 */
function playTTS(base64Audio: string): void {
  if (!playbackCtx || playbackCtx.state === "closed") {
    playbackCtx = new AudioContext();
    nextPlayTime = 0;
  }
  if (playbackCtx.state === "suspended") {
    playbackCtx.resume().catch(() => {});
  }

  const audioBuffer = decodeBase64PCM16(base64Audio, playbackCtx);
  const source = playbackCtx.createBufferSource();
  source.buffer = audioBuffer;
  source.connect(playbackCtx.destination);

  const now = playbackCtx.currentTime;
  const startAt = Math.max(now + 0.02, nextPlayTime);
  source.start(startAt);
  nextPlayTime = startAt + audioBuffer.duration;

  // Suppress outbound audio until after this queued clip finishes + tail buffer
  const remainingMs = Math.max(0, (nextPlayTime - now) * 1000) + ECHO_TAIL_MS;
  suppressUntilMs = Math.max(suppressUntilMs, Date.now() + remainingMs);
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.target !== "offscreen") return false;

  if (message.action === "startCapture") {
    startCapture(message.streamId)
      .then(() => sendResponse({ ok: true }))
      .catch((err) => sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) }));
    return true;
  }
  if (message.action === "stopCapture") {
    stopCapture().then(() => sendResponse({ ok: true }));
    return true;
  }
  if (message.action === "playTTS" && message.audio) {
    playTTS(message.audio);
    sendResponse({ ok: true });
    return false;
  }
  return false;
});
