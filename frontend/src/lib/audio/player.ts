// The agent's voice: 16-bit mono PCM chunks (24 kHz) played back to back with no gaps, and stoppable at once.
//
//   push(chunk) ─► AudioBuffer ─► starts exactly when the previous one ends (nextAt on the audio clock)
//   flush()     ─► every queued source stops now (barge-in: the caller started talking)
export class Player {
  private ctx = new AudioContext();
  private nextAt = 0;
  private leftover: Uint8Array | null = null; // a network chunk may split one 2-byte sample
  private sources = new Set<AudioBufferSourceNode>();

  constructor(private rate = 24_000) {}

  setRate(rate: number): void {
    this.rate = rate;
  }

  async resume(): Promise<void> {
    if (this.ctx.state === "suspended") await this.ctx.resume(); // audio may start only after a click
  }

  get playing(): boolean {
    return this.sources.size > 0;
  }

  push(data: ArrayBuffer): void {
    let bytes = new Uint8Array(data);
    if (this.leftover) {
      const joined = new Uint8Array(this.leftover.length + bytes.length);
      joined.set(this.leftover);
      joined.set(bytes, this.leftover.length);
      bytes = joined;
      this.leftover = null;
    }
    if (bytes.length % 2) {
      this.leftover = bytes.slice(-1);
      bytes = bytes.slice(0, -1);
    }
    if (!bytes.length) return;
    const pcm = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length / 2);
    const buf = this.ctx.createBuffer(1, pcm.length, this.rate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = (pcm[i] ?? 0) / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.ctx.destination);
    const at = Math.max(this.ctx.currentTime + 0.02, this.nextAt);
    src.start(at);
    this.nextAt = at + buf.duration;
    this.sources.add(src);
    src.onended = () => this.sources.delete(src);
  }

  flush(): void {
    this.sources.forEach((s) => {
      try {
        s.stop();
      } catch {
        // already stopped
      }
    });
    this.sources.clear();
    this.nextAt = 0;
    this.leftover = null;
  }

  close(): void {
    this.flush();
    void this.ctx.close();
  }
}
