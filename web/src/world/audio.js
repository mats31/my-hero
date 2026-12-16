// All sound is made in the page with the Web Audio API: no sound file, nothing borrowed.
// A browser only lets sound start after a key press or a touch, so start() is called then.

const SCALE = [293.66, 329.63, 369.99, 440.0, 493.88, 587.33, 659.25, 739.99, 880.0]; // D major pentatonic

export class Sound {
  constructor() { this.ctx = null; this.muted = false; }

  start() {
    if (this.ctx) { if (this.ctx.state === 'suspended') this.ctx.resume(); return; }
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = (this.ctx = new Ctx());
    this.master = ctx.createGain();
    this.master.gain.value = this.muted ? 0 : 0.9;
    this.master.connect(ctx.destination);
    // a simple echo gives the notes some room
    const delay = ctx.createDelay(1.0), back = ctx.createGain(), damp = ctx.createBiquadFilter();
    delay.delayTime.value = 0.37; back.gain.value = 0.34; damp.type = 'lowpass'; damp.frequency.value = 1800;
    delay.connect(damp); damp.connect(back); back.connect(delay); back.connect(this.master);
    this.echo = delay;
    const len = ctx.sampleRate * 2, buffer = ctx.createBuffer(1, len, ctx.sampleRate), data = buffer.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;
    this.noise = buffer;
    // evening wind: filtered noise that swells slowly
    const wind = ctx.createBufferSource(), lp = ctx.createBiquadFilter(), g = ctx.createGain(), lfo = ctx.createOscillator(), depth = ctx.createGain();
    wind.buffer = buffer; wind.loop = true; lp.type = 'lowpass'; lp.frequency.value = 320; g.gain.value = 0.05;
    lfo.frequency.value = 0.09; depth.gain.value = 0.03; lfo.connect(depth); depth.connect(g.gain);
    wind.connect(lp); lp.connect(g); g.connect(this.master); wind.start(); lfo.start();
    this.nextNote = ctx.currentTime + 0.6; this.nextCricket = ctx.currentTime + 2;
  }

  toggle() { this.muted = !this.muted; if (this.master) this.master.gain.value = this.muted ? 0 : 0.9; return this.muted; }

  tone(freq, when, { gain = 0.1, decay = 1.2, type = 'sine', echo = 0.5, slide = 0 } = {}) {
    const ctx = this.ctx, o = ctx.createOscillator(), g = ctx.createGain();
    o.type = type; o.frequency.setValueAtTime(freq, when);
    if (slide) o.frequency.exponentialRampToValueAtTime(freq * slide, when + decay);
    g.gain.setValueAtTime(0, when); g.gain.linearRampToValueAtTime(gain, when + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, when + decay);
    o.connect(g); g.connect(this.master);
    if (echo) { const e = ctx.createGain(); e.gain.value = echo; g.connect(e); e.connect(this.echo); }
    o.start(when); o.stop(when + decay + 0.05);
  }

  hiss(when, { gain = 0.1, decay = 0.08, freq = 900, q = 1, to = 0 } = {}) {
    const ctx = this.ctx, s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    s.buffer = this.noise; f.type = 'bandpass'; f.frequency.setValueAtTime(freq, when); f.Q.value = q;
    if (to) f.frequency.exponentialRampToValueAtTime(to, when + decay);
    g.gain.setValueAtTime(gain, when); g.gain.exponentialRampToValueAtTime(0.0001, when + decay);
    s.connect(f); f.connect(g); g.connect(this.master);
    s.start(when, Math.random()); s.stop(when + decay + 0.05);
  }

  // Called every frame: a slow music box and a cricket now and then.
  tick() {
    const ctx = this.ctx;
    if (!ctx || ctx.state !== 'running') return;
    const now = ctx.currentTime;
    if (now > this.nextNote - 0.1) {
      const f = SCALE[Math.floor(Math.random() * SCALE.length)];
      this.tone(f, this.nextNote, { gain: 0.035, decay: 2.4, type: 'triangle', echo: 0.7 });
      if (Math.random() < 0.3) this.tone(f * 1.5, this.nextNote + 0.18, { gain: 0.02, decay: 2.0, type: 'sine', echo: 0.7 });
      this.nextNote += [0.55, 0.55, 1.1, 1.65][Math.floor(Math.random() * 4)];
    }
    if (now > this.nextCricket) {
      const n = 3 + Math.floor(Math.random() * 3);
      for (let i = 0; i < n; i++) this.tone(4100 + Math.random() * 200, now + i * 0.075, { gain: 0.006, decay: 0.05, echo: 0 });
      this.nextCricket = now + 1.5 + Math.random() * 4;
    }
  }

  step() {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    // soft and not too low: a phone's speaker gives nothing under about 200 Hz
    this.hiss(t, { gain: 0.03, decay: 0.045, freq: 900 + Math.random() * 700, q: 0.7 });
    this.tone(230 + Math.random() * 50, t, { gain: 0.022, decay: 0.06, echo: 0, slide: 0.6 });
  }

  swap() {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    [0, 2, 4, 7].forEach((n, i) => this.tone(SCALE[n], t + i * 0.07, { gain: 0.07, decay: 0.9, type: 'triangle' }));
    this.hiss(t, { gain: 0.05, decay: 0.25, freq: 500, to: 3000, q: 2 });
  }

  act(strength = 1) {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    this.hiss(t, { gain: 0.12, decay: 0.45, freq: 300, to: 2400, q: 1.5 });
    this.tone(180, t, { gain: 0.14, decay: 0.3, echo: 0, slide: 0.5 });
    [1, 3, 5, 8].forEach((n, i) => this.tone(SCALE[n] * (strength > 1 ? 1.5 : 1), t + 0.05 + i * 0.045, { gain: 0.05, decay: 1.4, echo: 0.8 }));
  }

  // every lantern of the town is lit
  finale() {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    [0, 2, 4, 5, 7, 8].forEach((n, i) => this.tone(SCALE[n], t + i * 0.11, { gain: 0.07, decay: 2.6, type: 'triangle', echo: 0.8 }));
    [0, 4, 7].forEach((n) => this.tone(SCALE[n] * 0.5, t + 0.7, { gain: 0.05, decay: 3.5, echo: 0.6 }));
  }

  // the tab is hidden or shown again
  pause(hidden) {
    if (!this.ctx) return;
    if (hidden) this.ctx.suspend(); else this.ctx.resume();
  }

  // a lantern or a piece of the set touched by the burst
  ting(delay = 0) {
    if (!this.ctx) return;
    this.tone(SCALE[4 + Math.floor(Math.random() * 5)] * 2, this.ctx.currentTime + delay, { gain: 0.018, decay: 0.7, echo: 0.6 });
  }
}
