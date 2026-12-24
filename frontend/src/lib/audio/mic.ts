// The microphone, as a stream of 20 ms frames of 16 kHz 16-bit PCM (what the server's endpointer expects).
// The worklet is a plain file in public/audio/: the audio thread loads it by URL, outside the bundle.
const WORKLET_URL = "/audio/mic-worklet.js";

export type MicFrame = { pcm: ArrayBuffer; rms: number };

export class MicError extends Error {}

export class Mic {
  private ctx?: AudioContext;
  private stream?: MediaStream;
  private node?: AudioWorkletNode;

  async start(onFrame: (f: MicFrame) => void): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new MicError("This browser cannot use a microphone here. Use a recent browser over https or localhost.");
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        // echo cancellation removes the agent's voice (from your speakers) from what the mic hears
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      const name = e instanceof DOMException ? e.name : "";
      throw new MicError(
        name === "NotAllowedError"
          ? "Microphone access was blocked. Allow it in the browser's site settings, or type instead."
          : name === "NotFoundError"
            ? "No microphone was found. Plug one in, or type instead."
            : "The microphone could not start. You can still type.",
      );
    }
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule(WORKLET_URL);
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(this.ctx, "mic-frames");
    this.node.port.onmessage = (e: MessageEvent<MicFrame>) => onFrame(e.data);
    source.connect(this.node);
  }

  stop(): void {
    this.node?.port.close();
    this.node?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    this.ctx = undefined;
    this.stream = undefined;
    this.node = undefined;
  }
}
