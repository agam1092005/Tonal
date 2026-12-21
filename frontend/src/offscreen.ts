import { downsampleToPCM16, playBase64PCM16 } from "./lib/audio";

let captureStream: MediaStream | null = null;
let captureCtx: AudioContext | null = null;
let processor: ScriptProcessorNode | null = null;
let playbackCtx: AudioContext | null = null;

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

  // Keep original Meet audio audible to the user while capturing
  source.connect(captureCtx.destination);

  processor = captureCtx.createScriptProcessor(4096, 1, 1);
  source.connect(processor);

  // Connect through muted gain node so ScriptProcessor stays active without echo
  const silentGain = captureCtx.createGain();
  silentGain.gain.value = 0;
  processor.connect(silentGain);
  silentGain.connect(captureCtx.destination);

  const inputSampleRate = captureCtx.sampleRate;
  processor.onaudioprocess = (event) => {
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
}

function playTTS(base64Audio: string): void {
  if (!playbackCtx || playbackCtx.state === "closed") {
    playbackCtx = new AudioContext();
  }
  if (playbackCtx.state === "suspended") {
    playbackCtx.resume().catch(() => {});
  }
  playBase64PCM16(base64Audio, playbackCtx);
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
