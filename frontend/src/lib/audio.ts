export const TARGET_SAMPLE_RATE = 16000;

/**
 * Downsample Float32 PCM audio to 16kHz using proper box-filter averaging
 * (avoids aliasing artifacts that severely hurt ASR accuracy) and encode as
 * 16-bit signed integer little-endian PCM.
 */
export function downsampleToPCM16(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  let samples: Float32Array;
  if (inputSampleRate === TARGET_SAMPLE_RATE) {
    samples = input;
  } else {
    const ratio = inputSampleRate / TARGET_SAMPLE_RATE;
    const outputLength = Math.floor(input.length / ratio);
    samples = new Float32Array(outputLength);
    let offsetResult = 0;
    let offsetBuffer = 0;
    while (offsetResult < outputLength) {
      const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
      let accum = 0;
      let count = 0;
      for (let i = offsetBuffer; i < nextOffsetBuffer && i < input.length; i++) {
        accum += input[i];
        count++;
      }
      samples[offsetResult] = count > 0 ? accum / count : 0;
      offsetResult++;
      offsetBuffer = nextOffsetBuffer;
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
 * Decode a base64-encoded PCM16 (16kHz mono) chunk into an AudioBuffer.
 */
export function decodeBase64PCM16(base64Audio: string, audioContext: AudioContext): AudioBuffer {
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
  return audioBuffer;
}

/**
 * Decode and play immediately (legacy helper).
 */
export function playBase64PCM16(base64Audio: string, audioContext: AudioContext): void {
  const source = audioContext.createBufferSource();
  source.buffer = decodeBase64PCM16(base64Audio, audioContext);
  source.connect(audioContext.destination);
  source.start();
}
