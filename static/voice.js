// Kalvi Thunai voice client: /ws socket, mic capture (AudioWorklet, 16 kHz PCM16), local VAD
// (Silero via the vendored @ricky0123/vad-web, or an RMS energy fallback), TTS playback and
// barge-in. Message shapes: docs/ws-protocol.md. Exposes window.KalviVoice.
(() => {
  "use strict";

  const VENDOR = "/static/vendor/vad/";
  const BARGE_LOUD_MS = 300; // spec: 300+ ms of loud speech plus one partial STT word
  const LOUD_RMS = 0.015;

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`script[data-src="${src}"]`)) return resolve();
      const s = document.createElement("script");
      s.src = src;
      s.dataset.src = src;
      s.onload = () => resolve();
      s.onerror = () => reject(new Error(`could not load ${src}`));
      document.head.appendChild(s);
    });
  }

  // ---- playback of TTS PCM chunks -----------------------------------------------------------
  class Player {
    constructor() {
      this.ctx = null;
      this.sources = new Set();
      this.next = 0;
      this.rate = 24000;
      this.id = null;
      this.done = true;
      this.playing = false;
      this.onStart = null;
      this.onIdle = null;
    }
    ensure() {
      if (!this.ctx) this.ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (this.ctx.state === "suspended") this.ctx.resume();
      return this.ctx;
    }
    begin(id, rate) {
      this.ensure();
      if (this.id !== id) this.next = 0;
      this.id = id;
      this.rate = rate || 24000;
      this.muted = id === this.stoppedId; // late audio of a stopped line is dropped
      this.done = this.muted;
    }
    push(buf) {
      if (!this.ctx || this.muted) return;
      const pcm = new Int16Array(buf);
      if (!pcm.length) return;
      const audio = this.ctx.createBuffer(1, pcm.length, this.rate);
      const ch = audio.getChannelData(0);
      for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
      const src = this.ctx.createBufferSource();
      src.buffer = audio;
      src.connect(this.ctx.destination);
      const at = Math.max(this.ctx.currentTime + 0.03, this.next);
      src.start(at);
      this.next = at + audio.duration;
      this.sources.add(src);
      src.onended = () => {
        this.sources.delete(src);
        this.checkIdle();
      };
      if (!this.playing) {
        this.playing = true;
        if (this.onStart) this.onStart(this.id);
      }
    }
    finish() {
      this.done = true;
      this.checkIdle();
    }
    checkIdle() {
      if (this.done && this.sources.size === 0 && this.playing) {
        this.playing = false;
        if (this.onIdle) this.onIdle(this.id, "ended");
      }
    }
    // Stop now. Returns the estimated ms until the speaker is silent (render quantum + output).
    stop() {
      const t0 = performance.now();
      for (const s of this.sources) {
        s.onended = null;
        try { s.stop(); } catch (e) { /* already stopped */ }
      }
      this.sources.clear();
      this.next = 0;
      this.stoppedId = this.id;
      this.muted = true;
      const was = this.playing;
      this.playing = false;
      this.done = true;
      const ctx = this.ctx;
      const out = ctx ? ((ctx.baseLatency || 0) + (ctx.outputLatency || 0)) * 1000 : 0;
      if (was && this.onIdle) this.onIdle(this.id, "stopped");
      return { callMs: performance.now() - t0, outputMs: out };
    }
  }

  // ---- the voice client ---------------------------------------------------------------------
  class KalviVoice {
    constructor(handlers = {}) {
      this.on = handlers;
      this.ws = null;
      this.hello = null;
      this.player = new Player();
      this.player.onStart = (id) => this.emit("playback", { event: "started", id });
      this.player.onIdle = (id, how) => {
        this.send({ type: "playback", event: how, id });
        this.emit("playback", { event: how, id });
      };
      this.stream = null;
      this.captureCtx = null;
      this.vad = null;
      this.vadMode = "off";
      this.speaking = false; // the student, per local VAD
      this.loudMs = 0;
      this.lastRms = 0;
      this.partialSincePlay = false;
      this.quietFrames = 0;
      this.loudFrames = 0;
    }

    emit(name, data) {
      const fn = this.on[name];
      if (fn) fn(data);
    }

    send(obj) {
      if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify(obj));
    }

    connect() {
      if (this.ws && this.ws.readyState <= 1) return this.ready;
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${scheme}://${location.host}/ws`);
      ws.binaryType = "arraybuffer";
      this.ws = ws;
      this.ready = new Promise((resolve, reject) => {
        ws.addEventListener("message", (ev) => {
          if (typeof ev.data !== "string") {
            this.player.push(ev.data);
            return;
          }
          let msg;
          try { msg = JSON.parse(ev.data); } catch (e) { return; }
          if (msg.type === "hello") {
            this.hello = msg;
            resolve(msg);
          }
          this.handle(msg);
        });
        ws.addEventListener("error", () => reject(new Error("socket error")));
        ws.addEventListener("close", () => {
          this.ws = null;
          this.emit("closed", {});
        });
      });
      return this.ready;
    }

    handle(msg) {
      switch (msg.type) {
        case "tts.start":
          this.partialSincePlay = false;
          this.player.begin(msg.id, msg.sample_rate);
          this.emit("tts", msg);
          break;
        case "tts.end":
          if (msg.last || msg.ok === false) this.player.finish();
          this.emit("tts", msg);
          break;
        case "tts.stopped":
          this.emit("tts", msg);
          break;
        case "caption":
          if (msg.kind === "partial" && msg.text && msg.text.trim()) {
            this.partialSincePlay = true;
            this.maybeBargeIn();
          }
          this.emit("caption", msg);
          break;
        default:
          this.emit(msg.type, msg);
      }
    }

    // ---- mic + VAD --------------------------------------------------------------------------
    async startMic(opts = {}) {
      this.player.ensure(); // unlock audio output inside the tap gesture
      if (!this.stream) {
        this.stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
        });
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        await ctx.audioWorklet.addModule("/static/pcm-worklet.js");
        const src = ctx.createMediaStreamSource(this.stream);
        const node = new AudioWorkletNode(ctx, "pcm-capture");
        node.port.onmessage = (ev) => this.onPcm(ev.data);
        src.connect(node);
        this.captureCtx = ctx;
        this.captureNode = node;
        this.startVad(); // loads in the background; RMS covers until it is ready
      } else if (this.captureCtx.state === "suspended") {
        await this.captureCtx.resume();
      }
      this.send({ type: "start", keyterms: opts.keyterms || [], mode: opts.mode || "answer" });
    }

    async stopMic() {
      this.send({ type: "stop" });
      if (this.vad) {
        try { await this.vad.destroy(); } catch (e) { /* ignore */ }
        this.vad = null;
      }
      if (this.captureCtx) await this.captureCtx.close();
      if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
      this.captureCtx = null;
      this.setVadMode("off");
      if (this.speaking) this.vadEvent("speech_end");
    }

    setVadMode(mode) {
      this.vadMode = mode;
      this.emit("vadmode", { mode });
    }

    async startVad() {
      this.setVadMode("rms");
      try {
        await loadScript(VENDOR + "ort.wasm.min.js");
        await loadScript(VENDOR + "bundle.min.js");
        window.ort.env.wasm.numThreads = 1; // no SharedArrayBuffer needed
        const stream = this.stream;
        this.vad = await window.vad.MicVAD.new({
          model: "v5",
          baseAssetPath: VENDOR,
          onnxWASMBasePath: VENDOR,
          getStream: async () => stream,
          pauseStream: async () => {},
          resumeStream: async () => stream,
          positiveSpeechThreshold: 0.5,
          negativeSpeechThreshold: 0.35,
          redemptionMs: 400,
          minSpeechMs: 160,
          onSpeechStart: () => this.vadEvent("speech_start"),
          onSpeechEnd: () => this.vadEvent("speech_end"),
          onVADMisfire: () => this.vadEvent("speech_end"),
          onFrameProcessed: (p) => this.loudness(p.isSpeech > 0.5 && this.lastRms > LOUD_RMS * 0.6, 32),
        });
        if (!this.stream) { await this.vad.destroy(); this.vad = null; return; }
        if (!this.vad.listening) await this.vad.start();
        this.setVadMode("silero");
      } catch (err) {
        this.vad = null;
        this.setVadMode("rms"); // simple energy VAD keeps the timers working
        this.emit("notice", { code: "vad_fallback", detail: String(err && err.message) });
      }
    }

    vadEvent(event) {
      this.speaking = event === "speech_start";
      if (!this.speaking) this.loudMs = 0;
      this.send({ type: "vad", event, t: Math.round(performance.now()) });
      this.emit("vad", { event, source: "browser" });
    }

    onPcm({ pcm, rms }) {
      this.lastRms = rms;
      if (this.ws && this.ws.readyState === 1) this.ws.send(pcm);
      this.emit("level", { rms });
      if (this.vadMode === "silero") return;
      // RMS fallback VAD: 200 ms loud starts speech, 500 ms quiet ends it.
      const loud = rms > LOUD_RMS;
      this.loudFrames = loud ? this.loudFrames + 1 : 0;
      this.quietFrames = loud ? 0 : this.quietFrames + 1;
      if (!this.speaking && this.loudFrames >= 2) this.vadEvent("speech_start");
      if (this.speaking && this.quietFrames >= 5) this.vadEvent("speech_end");
      this.loudness(loud, 100);
    }

    loudness(isLoud, frameMs) {
      this.loudMs = isLoud ? this.loudMs + frameMs : 0;
      this.maybeBargeIn();
    }

    maybeBargeIn() {
      if (!this.player.playing || this.loudMs < BARGE_LOUD_MS || !this.partialSincePlay) return;
      this.bargeIn("voice");
    }

    bargeIn(trigger) {
      const id = this.player.id;
      const r = this.player.stop();
      const stopMs = Math.round((r.callMs + r.outputMs) * 10) / 10;
      this.send({ type: "barge_in", id, stop_ms: stopMs });
      this.emit("bargein", { id, trigger, stop_ms: stopMs, call_ms: r.callMs, output_ms: r.outputMs });
      this.loudMs = 0;
      return stopMs;
    }

    say(phrase, values) {
      this.player.ensure();
      this.send({ type: "say", phrase, values });
    }

    setMode(mode) {
      this.send({ type: "mode", mode });
    }
  }

  window.KalviVoice = KalviVoice;
})();
