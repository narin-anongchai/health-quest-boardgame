/**
 * Enhanced Web Audio API sound effects + Haptic vibration + Web Speech API TTS
 * Mobile-friendly: auto-unlocks AudioContext on first touch/click (iOS & Android).
 */

class SoundManager {
  constructor() {
    this.sfxEnabled = true;
    this.ttsEnabled = true;
    this.ctx = null;
    this._bindUnlock();
  }

  _bindUnlock() {
    const unlock = () => {
      this._ensureCtx();
      if (this.ctx && this.ctx.state === "running") {
        window.removeEventListener("touchstart", unlock, true);
        window.removeEventListener("pointerdown", unlock, true);
        window.removeEventListener("click", unlock, true);
      }
    };
    window.addEventListener("touchstart", unlock, true);
    window.addEventListener("pointerdown", unlock, true);
    window.addEventListener("click", unlock, true);
  }

  _ensureCtx() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        this.ctx = new AudioCtx();
      }
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  vibrate(pattern) {
    try {
      if (navigator.vibrate) navigator.vibrate(pattern);
    } catch (_) {}
  }

  _tone(freq, duration, type = "sine", gainVal = 0.16, delay = 0, slideTo = null) {
    if (!this.sfxEnabled) return;
    const ctx = this._ensureCtx();
    if (!ctx) return;

    const now = ctx.currentTime + delay;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (slideTo) {
      osc.frequency.exponentialRampToValueAtTime(slideTo, now + duration);
    }

    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainVal, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + duration + 0.03);
  }

  play(name) {
    if (!this.sfxEnabled) return;
    switch (name) {
      case "click":
        this._tone(620, 0.045, "sine", 0.08, 0);
        break;
      case "join":
        this._tone(523, 0.11, "triangle", 0.14, 0);
        this._tone(659, 0.15, "triangle", 0.14, 0.09);
        break;
      case "start":
        [440, 554, 659, 880].forEach((f, i) => this._tone(f, 0.16, "triangle", 0.16, i * 0.08));
        this.vibrate([40, 30, 60]);
        break;
      case "dice":
        [240, 330, 420, 300, 480, 560].forEach((f, i) => this._tone(f, 0.055, "square", 0.08, i * 0.05));
        this.vibrate(35);
        break;
      case "step":
        this._tone(520, 0.06, "sine", 0.09, 0);
        break;
      case "question":
        this._tone(440, 0.1, "sine", 0.13, 0);
        this._tone(587, 0.14, "sine", 0.13, 0.08);
        break;
      case "correct":
        // Bright celebratory game-show chime + sparkle top note
        this._tone(523.25, 0.12, "triangle", 0.2, 0);      // C5
        this._tone(659.25, 0.12, "triangle", 0.2, 0.08);   // E5
        this._tone(783.99, 0.14, "triangle", 0.22, 0.16);  // G5
        this._tone(1046.5, 0.34, "triangle", 0.22, 0.24);  // C6
        this._tone(1318.5, 0.25, "sine", 0.1, 0.26);       // E6 shimmer
        this.vibrate([45, 30, 65]);
        break;
      case "wrong":
        // Distinct game-show descending buzzer
        this._tone(240, 0.18, "sawtooth", 0.16, 0, 195);
        this._tone(185, 0.32, "sawtooth", 0.17, 0.17, 130);
        this._tone(120, 0.28, "square", 0.08, 0.17, 95);
        this.vibrate([100, 45, 130]);
        break;
      case "card":
        this._tone(587, 0.09, "triangle", 0.14, 0);
        this._tone(740, 0.09, "triangle", 0.14, 0.07);
        this._tone(880, 0.18, "triangle", 0.15, 0.14);
        this.vibrate(40);
        break;
      case "alarm":
        this._tone(740, 0.12, "square", 0.11, 0);
        this._tone(540, 0.12, "square", 0.11, 0.13);
        this._tone(740, 0.16, "square", 0.11, 0.26);
        this.vibrate([70, 40, 70]);
        break;
      case "victory":
        [523, 659, 784, 1046, 784, 1046].forEach((f, i) =>
          this._tone(f, i === 5 ? 0.5 : 0.13, "triangle", 0.19, i * 0.11)
        );
        this.vibrate([60, 40, 60, 40, 140]);
        break;
      default:
        break;
    }
  }

  speak(text, force = false) {
    if (!text || (!this.ttsEnabled && !force)) return;
    if (!("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = "en-US";
      utter.rate = 0.92;
      utter.pitch = 1.0;
      const voices = window.speechSynthesis.getVoices();
      const enVoice =
        voices.find((v) => v.lang === "en-US" && /Google|Natural|Aria|Jenny|Samantha/i.test(v.name)) ||
        voices.find((v) => v.lang.startsWith("en"));
      if (enVoice) utter.voice = enVoice;
      window.speechSynthesis.speak(utter);
    } catch (_) {
      // Ignore speech synthesis errors on restricted browsers
    }
  }
}

window.soundManager = new SoundManager();
