export const TARGET_SAMPLE_RATE = 16000;

/**
 * Downsample Float32 PCM audio to 16kHz and encode as 16-bit signed integer PCM.
 */
export function downsampleToPCM16(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  let samples = input;
  if (inputSampleRate !== TARGET_SAMPLE_RATE && inputSampleRate > TARGET_SAMPLE_RATE) {
    const ratio = inputSampleRate / TARGET_SAMPLE_RATE;
    const outputLength = Math.floor(input.length / ratio);
    samples = new Float32Array(outputLength);
    for (let i = 0; i < outputLength; i++) {
      samples[i] = input[Math.floor(i * ratio)];
    }
  }

  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return buffer;
}

/**
 * Decode a base64-encoded PCM16 (16kHz mono) chunk and play it through Web Audio API.
 */
export function playBase64PCM16(base64Audio: string, audioContext: AudioContext): void {
  const binary = atob(base64Audio);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i);
  }

  const int16 = new Int16Array(bytes.buffer);
  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) {
    float32[i] = int16[i] / 0x8000;
  }

  const audioBuffer = audioContext.createBuffer(1, float32.length, TARGET_SAMPLE_RATE);
  audioBuffer.getChannelData(0).set(float32);

  const source = audioContext.createBufferSource();
  source.buffer = audioBuffer;
  source.connect(audioContext.destination);
  source.start();
}
