// Mic capture worklet used by src/voice/capture.ts: 16 kHz mono 16-bit PCM every 100 ms with RMS.
class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.pos = 0; this.acc = 0; this.accN = 0;
    this.out = new Int16Array(1600); this.n = 0; this.sq = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.accN++; this.pos += 1;
      if (this.pos >= this.step) {
        this.pos -= this.step;
        let s = this.acc / this.accN; this.acc = 0; this.accN = 0;
        s = Math.max(-1, Math.min(1, s));
        this.sq += s * s;
        this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
        if (this.n === this.out.length) {
          const rms = Math.sqrt(this.sq / this.n);
          this.port.postMessage({ pcm: this.out.buffer, rms }, [this.out.buffer]);
          this.out = new Int16Array(1600); this.n = 0; this.sq = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("kalvi-pcm-capture", PcmCapture);
