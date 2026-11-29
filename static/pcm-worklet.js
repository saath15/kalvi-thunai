// AudioWorklet: mic audio at the context rate -> 16 kHz mono 16-bit PCM, posted every 100 ms
// together with the frame's RMS level (used by the fallback VAD and the barge-in loudness check).
class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000; // input samples per output sample
    this.pos = 0; // fractional read position carried across blocks
    this.acc = 0;
    this.accN = 0;
    this.out = new Int16Array(1600); // 100 ms at 16 kHz
    this.n = 0;
    this.sq = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      // Box-filter decimation: average every `step` input samples into one output sample.
      this.acc += ch[i];
      this.accN++;
      this.pos += 1;
      if (this.pos >= this.step) {
        this.pos -= this.step;
        let s = this.acc / this.accN;
        this.acc = 0;
        this.accN = 0;
        s = Math.max(-1, Math.min(1, s));
        this.sq += s * s;
        this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
        if (this.n === this.out.length) {
          const rms = Math.sqrt(this.sq / this.n);
          this.port.postMessage({ pcm: this.out.buffer, rms }, [this.out.buffer]);
          this.out = new Int16Array(1600);
          this.n = 0;
          this.sq = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("pcm-capture", PcmCapture);
