// Runs on the browser's audio thread. Mic samples (usually 48 kHz float) ─► 16 kHz 16-bit frames of 20 ms
// (320 samples) posted to the page, plus a loudness level the page uses to stop the agent's voice at once
// when you talk over it (barge-in). Plain JS: AudioWorklet files are loaded as-is, not bundled with the app.
class MicFrames extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0; // fractional read position into the incoming stream
    this.acc = 0;
    this.count = 0;
    this.frame = new Int16Array(320);
    this.filled = 0;
    this.energy = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      // box filter: average every input sample that falls inside one 16 kHz output sample
      this.acc += ch[i];
      this.count += 1;
      this.pos += 1;
      if (this.pos >= this.ratio) {
        this.pos -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.acc / this.count));
        this.acc = 0;
        this.count = 0;
        this.energy += v * v;
        this.frame[this.filled++] = v * 0x7fff;
        if (this.filled === this.frame.length) {
          const rms = Math.sqrt(this.energy / this.frame.length);
          this.port.postMessage({ pcm: this.frame.buffer, rms }, [this.frame.buffer]);
          this.frame = new Int16Array(320);
          this.filled = 0;
          this.energy = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("mic-frames", MicFrames);
