(() => {
  "use strict";

  const root = document.documentElement;
  const byId = (id) => document.getElementById(id);
  const playButton = byId("playBtn");
  const scrubber = byId("scrubber");
  const mediaElement = new Audio();
  mediaElement.preload = "metadata";
  mediaElement.playsInline = true;

  const patches = [
    {
      channel: "01", title: "Nairobi Midnight Bus",
      artist: "Sub-Surface Collective · Built-in Studio Synth",
      bpm: 116, duration: 96, accentA: "#ff6848", accentB: "#f4b942",
      rootNotes: [55.0, 55.0, 65.41, 49.0],
      chordOffsets: [0, 7, 10, 14], wave: "triangle", hatDensity: 2
    },
    {
      channel: "02", title: "Warm Tape Saturation",
      artist: "Kibo & The Modulars · Built-in Studio Synth",
      bpm: 124, duration: 88, accentA: "#00bbd4", accentB: "#00e5aa",
      rootNotes: [65.41, 77.78, 87.31, 58.27],
      chordOffsets: [0, 3, 7, 10], wave: "sawtooth", hatDensity: 4
    },
    {
      channel: "03", title: "Rift Valley Rain",
      artist: "Amani Quartet · Built-in Studio Synth",
      bpm: 96, duration: 112, accentA: "#9b70e8", accentB: "#f078b3",
      rootNotes: [73.42, 65.41, 82.41, 61.74],
      chordOffsets: [0, 4, 7, 11], wave: "sine", hatDensity: 1
    },
    {
      channel: "04", title: "Copper Transformer Hum",
      artist: "Karura Sound Lab · Built-in Studio Synth",
      bpm: 110, duration: 104, accentA: "#2ec4b6", accentB: "#ff9f43",
      rootNotes: [49.0, 58.27, 65.41, 73.42],
      chordOffsets: [0, 5, 7, 12], wave: "square", hatDensity: 3
    }
  ];

  const state = {
    audioContext: null,
    lowFilter: null,
    midFilter: null,
    highFilter: null,
    compressor: null,
    masterGain: null,
    analyserLeft: null,
    analyserRight: null,
    noiseBuffer: null,
    mediaSource: null,
    objectUrl: null,
    isPlaying: false,
    mode: "synth",
    activePatch: 0,
    elapsedSec: 0,
    synthStartTime: 0,
    stepIndex: 0,
    nextStepTime: 0,
    schedulerId: null,
    renderFrameId: null,
    shutdown: false
  };

  const bridgeState = { bridge: null };
  const strips = Array.from(document.querySelectorAll(".channel-strip"));
  const knobs = Array.from(document.querySelectorAll(".knob-dial"));
  const leftSegments = Array.from(document.querySelectorAll("#vuLeft .vu-seg"));
  const rightSegments = Array.from(document.querySelectorAll("#vuRight .vu-seg"));
  const leftBuffer = new Uint8Array(256);
  const rightBuffer = new Uint8Array(256);

  function setStatus(message, isError = false) {
    const target = byId("statusMessage");
    target.textContent = message;
    target.classList.toggle("is-error", Boolean(isError));
  }

  function updateDspStatus(playing) {
    const led = byId("dspLed");
    led.classList.toggle("is-live", Boolean(playing));
    if (state.audioContext) {
      const rate = (state.audioContext.sampleRate / 1000).toFixed(1);
      byId("sampleRatePill").textContent = rate + " kHz / DSP " + (playing ? "ACTIVE" : "READY");
    } else {
      byId("sampleRatePill").textContent = "DSP STANDBY";
    }
  }

  function ensureAudioEngine() {
    if (state.audioContext) return;
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) {
      throw new Error("This WebEngine build does not provide the Web Audio API.");
    }

    const context = new AudioContextClass();
    const low = context.createBiquadFilter();
    low.type = "lowshelf";
    low.frequency.value = 100;
    const mid = context.createBiquadFilter();
    mid.type = "peaking";
    mid.frequency.value = 1000;
    mid.Q.value = 1.0;
    const high = context.createBiquadFilter();
    high.type = "highshelf";
    high.frequency.value = 10000;

    const compressor = context.createDynamicsCompressor();
    compressor.threshold.value = -7;
    compressor.knee.value = 7;
    compressor.ratio.value = 10;
    compressor.attack.value = 0.004;
    compressor.release.value = 0.22;

    const master = context.createGain();
    master.gain.value = 0.76;
    const splitter = context.createChannelSplitter(2);
    const analyserLeft = context.createAnalyser();
    const analyserRight = context.createAnalyser();
    analyserLeft.fftSize = 256;
    analyserRight.fftSize = 256;

    low.connect(mid);
    mid.connect(high);
    high.connect(compressor);
    compressor.connect(master);
    master.connect(context.destination);
    master.connect(splitter);
    splitter.connect(analyserLeft, 0);
    splitter.connect(analyserRight, 1);

    state.audioContext = context;
    state.lowFilter = low;
    state.midFilter = mid;
    state.highFilter = high;
    state.compressor = compressor;
    state.masterGain = master;
    state.analyserLeft = analyserLeft;
    state.analyserRight = analyserRight;
    state.noiseBuffer = context.createBuffer(1, context.sampleRate, context.sampleRate);

    const noiseData = state.noiseBuffer.getChannelData(0);
    for (let index = 0; index < noiseData.length; index += 1) {
      noiseData[index] = Math.random() * 2 - 1;
    }

    state.mediaSource = context.createMediaElementSource(mediaElement);
    state.mediaSource.connect(low);

    knobs.forEach((knob) => {
      const value = Number(knob.dataset.db || 0);
      applyBandGain(knob.dataset.band, value);
    });
    updateDspStatus(false);
  }

  function notifyPlaybackStarted() {
    if (bridgeState.bridge) bridgeState.bridge.playbackStarted();
  }

  function notifyPlaybackStopped() {
    if (bridgeState.bridge) bridgeState.bridge.playbackStopped();
  }

  function setVisualPlayState(playing) {
    state.isPlaying = Boolean(playing);
    root.style.setProperty("--play-state", state.isPlaying ? "running" : "paused");
    byId("tonearm").classList.toggle("is-engaged", state.isPlaying);
    playButton.textContent = state.isPlaying ? "PAUSE" : "PLAY";
    playButton.setAttribute("aria-pressed", String(state.isPlaying));
    updateDspStatus(state.isPlaying);
    if (state.isPlaying) {
      scheduleRenderFrame();
    } else {
      if (state.renderFrameId !== null) {
        window.cancelAnimationFrame(state.renderFrameId);
        state.renderFrameId = null;
      }
      renderMeters();
    }
  }

  function stopScheduler() {
    if (state.schedulerId !== null) {
      window.clearInterval(state.schedulerId);
      state.schedulerId = null;
    }
  }

  function pausePlayback() {
    if (!state.isPlaying) return;
    if (state.mode === "file") {
      mediaElement.pause();
      if (Number.isFinite(mediaElement.currentTime)) {
        state.elapsedSec = mediaElement.currentTime;
      }
    } else if (state.audioContext) {
      const patch = patches[state.activePatch];
      state.elapsedSec = Math.min(
        patch.duration,
        Math.max(0, state.audioContext.currentTime - state.synthStartTime)
      );
    }
    stopScheduler();
    if (state.audioContext && state.audioContext.state === "running") {
      state.audioContext.suspend().catch(() => {});
    }
    setVisualPlayState(false);
    notifyPlaybackStopped();
    setStatus("Playback paused.");
    updateProgressUI(
      state.elapsedSec,
      currentDuration()
    );
  }

  function releaseCurrentFile() {
    mediaElement.pause();
    mediaElement.removeAttribute("src");
    mediaElement.load();
    if (state.objectUrl) {
      URL.revokeObjectURL(state.objectUrl);
      state.objectUrl = null;
    }
  }

  async function togglePlayback() {
    if (state.isPlaying) {
      pausePlayback();
      return;
    }
    if (!bridgeState.bridge) {
      setStatus("The Studio connection is still starting. Try again shortly.", true);
      return;
    }

    try {
      ensureAudioEngine();
      const startPromises = [state.audioContext.resume()];

      if (state.mode === "file") {
        if (!mediaElement.src) {
          throw new Error("Load a local audio file before pressing Play.");
        }
        // Request media playback in the same user activation as AudioContext.resume().
        startPromises.push(mediaElement.play());
      }

      await Promise.all(startPromises);

      if (state.mode === "synth") {
        const patch = patches[state.activePatch];
        const stepDuration = 60 / patch.bpm / 4;
        state.synthStartTime = state.audioContext.currentTime - state.elapsedSec;
        state.stepIndex = Math.floor(state.elapsedSec / stepDuration);
        state.nextStepTime = state.audioContext.currentTime + 0.04;
        startScheduler();
      }

      setVisualPlayState(true);
      notifyPlaybackStarted();
      setStatus(state.mode === "file" ? "Local audio is playing through the Studio DSP chain." : "Synth patch is playing through the Studio DSP chain.");
    } catch (error) {
      stopScheduler();
      if (state.mode === "file") mediaElement.pause();
      if (state.audioContext && state.audioContext.state !== "closed") {
        state.audioContext.suspend().catch(() => {});
      }
      setVisualPlayState(false);
      const message = error && error.message ? error.message : "Studio audio could not be started.";
      setStatus(message, true);
    }
  }

  function startScheduler() {
    stopScheduler();
    state.schedulerId = window.setInterval(scheduleSynth, 25);
  }

  function scheduleSynth() {
    if (!state.isPlaying || state.mode !== "synth" || !state.audioContext) return;
    const patch = patches[state.activePatch];
    const now = state.audioContext.currentTime;
    const stepDuration = 60 / patch.bpm / 4;

    if (state.nextStepTime < now - stepDuration * 2) {
      const elapsed = Math.max(0, now - state.synthStartTime);
      state.stepIndex = Math.floor(elapsed / stepDuration);
      state.nextStepTime = now + 0.035;
    }

    let scheduled = 0;
    while (state.nextStepTime < now + 0.14 && scheduled < 24) {
      triggerSynthStep(state.nextStepTime, state.stepIndex);
      state.nextStepTime += stepDuration;
      state.stepIndex += 1;
      scheduled += 1;
    }
  }

  function triggerSynthStep(time, step) {
    const patch = patches[state.activePatch];
    const bar = Math.floor(step / 16) % patch.rootNotes.length;
    const rootFrequency = patch.rootNotes[bar];

    if (step % 4 === 0) {
      const oscillator = state.audioContext.createOscillator();
      const gain = state.audioContext.createGain();
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(125, time);
      oscillator.frequency.exponentialRampToValueAtTime(38, time + 0.14);
      gain.gain.setValueAtTime(0.52, time);
      gain.gain.exponentialRampToValueAtTime(0.001, time + 0.28);
      oscillator.connect(gain);
      gain.connect(state.lowFilter);
      oscillator.start(time);
      oscillator.stop(time + 0.3);
    }

    const bassPattern = [1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1];
    if (bassPattern[step % 16]) {
      const oscillator = state.audioContext.createOscillator();
      const filter = state.audioContext.createBiquadFilter();
      const gain = state.audioContext.createGain();
      const panner = state.audioContext.createStereoPanner();
      const octave = step % 8 === 6 ? 2 : 1;
      oscillator.type = patch.wave;
      oscillator.frequency.setValueAtTime(rootFrequency * octave, time);
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(patch.wave === "sawtooth" ? 680 : 340, time);
      filter.frequency.exponentialRampToValueAtTime(140, time + 0.22);
      gain.gain.setValueAtTime(0.25, time);
      gain.gain.exponentialRampToValueAtTime(0.001, time + 0.25);
      panner.pan.value = -0.12;
      oscillator.connect(filter);
      filter.connect(gain);
      gain.connect(panner);
      panner.connect(state.lowFilter);
      oscillator.start(time);
      oscillator.stop(time + 0.26);
    }

    if (step % 16 === 2 || step % 16 === 10) {
      patch.chordOffsets.forEach((semitone, index) => {
        const oscillator = state.audioContext.createOscillator();
        const gain = state.audioContext.createGain();
        const panner = state.audioContext.createStereoPanner();
        const frequency = rootFrequency * 4 * Math.pow(2, semitone / 12);
        oscillator.type = index % 2 === 0 ? "triangle" : "sine";
        oscillator.frequency.setValueAtTime(frequency, time);
        gain.gain.setValueAtTime(0.065, time);
        gain.gain.exponentialRampToValueAtTime(0.0008, time + 0.55);
        panner.pan.value = index % 2 === 0 ? -0.45 : 0.45;
        oscillator.connect(gain);
        gain.connect(panner);
        panner.connect(state.lowFilter);
        oscillator.start(time);
        oscillator.stop(time + 0.58);
      });
    }

    const hatInterval = patch.hatDensity === 4 ? 1 : (patch.hatDensity === 3 ? 2 : 4);
    if (step % hatInterval === 0) {
      const noise = state.audioContext.createBufferSource();
      noise.buffer = state.noiseBuffer;
      const highpass = state.audioContext.createBiquadFilter();
      highpass.type = "highpass";
      highpass.frequency.value = 7200;
      const gain = state.audioContext.createGain();
      const panner = state.audioContext.createStereoPanner();
      const accent = step % 4 === 2 ? 0.12 : 0.045;
      gain.gain.setValueAtTime(accent, time);
      gain.gain.exponentialRampToValueAtTime(0.001, time + 0.055);
      panner.pan.value = 0.28;
      noise.connect(highpass);
      highpass.connect(gain);
      gain.connect(panner);
      panner.connect(state.lowFilter);
      noise.start(time);
      noise.stop(time + 0.06);
    }
  }

  function selectSynthPatch(index) {
    const wasPlaying = state.isPlaying;
    stopScheduler();
    if (state.mode === "file") releaseCurrentFile();

    state.mode = "synth";
    state.activePatch = (index + patches.length) % patches.length;
    state.elapsedSec = 0;
    state.stepIndex = 0;

    const patch = patches[state.activePatch];
    root.style.setProperty("--accent-a", patch.accentA);
    root.style.setProperty("--accent-b", patch.accentB);
    byId("sourcePill").textContent = "SOURCE: INTERNAL SYNTH";
    byId("trackKicker").textContent = "CHANNEL " + patch.channel + " / ANALOG SYNTH ENGINE";
    byId("trackTitle").textContent = patch.title;
    byId("trackArtist").textContent = patch.artist;
    strips.forEach((strip, stripIndex) => {
      const active = stripIndex === state.activePatch;
      strip.classList.toggle("is-active", active);
      strip.setAttribute("aria-pressed", String(active));
    });
    updateRulerTicks(patch.duration);
    updateProgressUI(0, patch.duration);

    if (wasPlaying && state.audioContext) {
      const stepDuration = 60 / patch.bpm / 4;
      state.synthStartTime = state.audioContext.currentTime;
      state.nextStepTime = state.audioContext.currentTime + 0.04;
      state.stepIndex = Math.floor(state.elapsedSec / stepDuration);
      startScheduler();
      setVisualPlayState(true);
      setStatus("Synth patch changed. Studio playback continues.");
    } else {
      setVisualPlayState(false);
      setStatus("Patch selected. Press Play to start the built-in synth.");
    }
  }

  function currentDuration() {
    if (state.mode === "synth") return patches[state.activePatch].duration;
    return Number.isFinite(mediaElement.duration) ? mediaElement.duration : 0;
  }

  function formatTime(seconds) {
    const safeSeconds = Math.max(0, Math.floor(Number(seconds) || 0));
    const minutes = String(Math.floor(safeSeconds / 60)).padStart(2, "0");
    const remainder = String(safeSeconds % 60).padStart(2, "0");
    return minutes + ":" + remainder;
  }

  function updateRulerTicks(totalSeconds) {
    byId("tick0").textContent = "00:00";
    byId("tick25").textContent = formatTime(totalSeconds * 0.25);
    byId("tick50").textContent = formatTime(totalSeconds * 0.5);
    byId("tick75").textContent = formatTime(totalSeconds * 0.75);
    byId("tick100").textContent = totalSeconds > 0 ? formatTime(totalSeconds) : "--:--";
  }

  function updateProgressUI(current, total) {
    const safeTotal = Number.isFinite(total) && total > 0 ? total : 0;
    const safeCurrent = Math.max(0, Number(current) || 0);
    const percentage = safeTotal > 0 ? Math.max(0, Math.min(100, safeCurrent / safeTotal * 100)) : 0;
    root.style.setProperty("--progress", percentage.toFixed(2) + "%");
    scrubber.setAttribute("aria-valuenow", String(Math.round(percentage)));
    scrubber.setAttribute("aria-valuetext", Math.round(percentage) + " percent");
    byId("timecode").textContent = formatTime(safeCurrent) + " / " + (safeTotal > 0 ? formatTime(safeTotal) : "--:--");
  }

  function seekToRatio(ratio) {
    const total = currentDuration();
    if (!(total > 0)) return;
    const bounded = Math.max(0, Math.min(1, ratio));
    const target = bounded * total;

    if (state.mode === "file") {
      if (Number.isFinite(mediaElement.duration) && mediaElement.duration > 0) {
        mediaElement.currentTime = Math.min(target, mediaElement.duration);
        state.elapsedSec = mediaElement.currentTime;
        updateProgressUI(state.elapsedSec, total);
      }
      return;
    }

    state.elapsedSec = target;
    updateProgressUI(state.elapsedSec, total);
    if (state.isPlaying && state.audioContext) {
      const stepDuration = 60 / patches[state.activePatch].bpm / 4;
      state.synthStartTime = state.audioContext.currentTime - state.elapsedSec;
      state.stepIndex = Math.floor(state.elapsedSec / stepDuration);
      state.nextStepTime = state.audioContext.currentTime + 0.04;
    }
  }

  function seekFromPointer(event) {
    const bounds = scrubber.getBoundingClientRect();
    if (bounds.width <= 0) return;
    seekToRatio((event.clientX - bounds.left) / bounds.width);
  }

  function applyBandGain(band, value) {
    const targetValue = Math.max(-12, Math.min(12, Math.round(value * 2) / 2));
    const knob = knobs.find((item) => item.dataset.band === band);
    if (!knob) return;

    const normalised = (targetValue + 12) / 24;
    const angle = -135 + normalised * 270;
    knob.dataset.db = String(targetValue);
    knob.style.setProperty("--angle", angle + "deg");
    knob.style.setProperty("--arc-pct", (normalised * 75).toFixed(2) + "%");
    knob.setAttribute("aria-valuenow", String(targetValue));
    knob.setAttribute("aria-valuetext", targetValue.toFixed(1) + " decibels");

    const readoutId = band === "bass" ? "readoutBass" : (band === "mid" ? "readoutMid" : "readoutTreble");
    const sign = targetValue > 0 ? "+" : "";
    byId(readoutId).textContent = sign + targetValue.toFixed(1) + " dB";

    if (!state.audioContext) return;
    const filter = band === "bass" ? state.lowFilter : (band === "mid" ? state.midFilter : state.highFilter);
    if (filter) {
      filter.gain.setTargetAtTime(targetValue, state.audioContext.currentTime, 0.018);
    }
  }

  function bindKnob(knob) {
    let dragPointerId = null;
    let startY = 0;
    let startValue = 0;

    const stopDrag = (event) => {
      if (dragPointerId === null) return;
      knob.removeEventListener("pointermove", movePointer);
      knob.removeEventListener("pointerup", stopDrag);
      knob.removeEventListener("pointercancel", stopDrag);
      if (knob.hasPointerCapture && knob.hasPointerCapture(dragPointerId)) {
        knob.releasePointerCapture(dragPointerId);
      }
      dragPointerId = null;
    };

    const movePointer = (event) => {
      if (event.pointerId !== dragPointerId) return;
      const deltaY = startY - event.clientY;
      applyBandGain(knob.dataset.band, startValue + deltaY * 0.16);
    };

    knob.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      dragPointerId = event.pointerId;
      startY = event.clientY;
      startValue = Number(knob.dataset.db || 0);
      knob.setPointerCapture(event.pointerId);
      knob.addEventListener("pointermove", movePointer);
      knob.addEventListener("pointerup", stopDrag);
      knob.addEventListener("pointercancel", stopDrag);
    });

    knob.addEventListener("wheel", (event) => {
      event.preventDefault();
      const step = event.deltaY < 0 ? 1 : -1;
      applyBandGain(knob.dataset.band, Number(knob.dataset.db || 0) + step);
    }, { passive: false });

    knob.addEventListener("keydown", (event) => {
      const current = Number(knob.dataset.db || 0);
      if (event.key === "ArrowUp" || event.key === "ArrowRight") {
        event.preventDefault();
        applyBandGain(knob.dataset.band, current + 1);
      } else if (event.key === "ArrowDown" || event.key === "ArrowLeft") {
        event.preventDefault();
        applyBandGain(knob.dataset.band, current - 1);
      } else if (event.key === "Home") {
        event.preventDefault();
        applyBandGain(knob.dataset.band, 0);
      }
    });

    knob.addEventListener("dblclick", () => applyBandGain(knob.dataset.band, 0));
    applyBandGain(knob.dataset.band, 0);
  }

  function renderVuChannel(analyser, buffer, segments, label) {
    if (!analyser || !state.isPlaying) {
      segments.forEach((segment) => segment.classList.remove("is-lit"));
      label.textContent = "−∞ dB";
      return;
    }

    analyser.getByteTimeDomainData(buffer);
    let sumSquares = 0;
    for (let index = 0; index < buffer.length; index += 1) {
      const sample = (buffer[index] - 128) / 128;
      sumSquares += sample * sample;
    }
    const rms = Math.sqrt(sumSquares / buffer.length);
    const db = rms > 0.0001 ? Math.max(-48, 20 * Math.log10(rms)) : -48;
    const normalised = Math.max(0, Math.min(1, (db + 42) / 42));
    const litCount = Math.round(normalised * segments.length);
    segments.forEach((segment, index) => segment.classList.toggle("is-lit", index < litCount));
    label.textContent = db <= -47 ? "−∞ dB" : db.toFixed(0) + " dB";
  }

  function renderMeters() {
    renderVuChannel(state.analyserLeft, leftBuffer, leftSegments, byId("dbLeft"));
    renderVuChannel(state.analyserRight, rightBuffer, rightSegments, byId("dbRight"));
  }

  function scheduleRenderFrame() {
    if (state.renderFrameId === null && !state.shutdown) {
      state.renderFrameId = window.requestAnimationFrame(renderFrame);
    }
  }

  function renderFrame() {
    state.renderFrameId = null;
    if (!state.isPlaying) {
      renderMeters();
      return;
    }

    if (state.mode === "synth" && state.audioContext) {
      const patch = patches[state.activePatch];
      state.elapsedSec = Math.max(0, state.audioContext.currentTime - state.synthStartTime);
      if (state.elapsedSec >= patch.duration) {
        selectSynthPatch(state.activePatch + 1);
      } else {
        updateProgressUI(state.elapsedSec, patch.duration);
      }
    } else if (state.mode === "file" && Number.isFinite(mediaElement.duration)) {
      state.elapsedSec = mediaElement.currentTime;
      updateProgressUI(state.elapsedSec, mediaElement.duration);
    }

    renderMeters();
    scheduleRenderFrame();
  }

  function connectBridge() {
    if (!window.qt || typeof QWebChannel === "undefined") {
      setStatus("The local Studio bridge could not be loaded.", true);
      return;
    }
    new QWebChannel(qt.webChannelTransport, (channel) => {
      const bridge = channel.objects.meloreelStudioBridge;
      if (!bridge) {
        setStatus("The local Studio bridge is unavailable.", true);
        return;
      }
      bridgeState.bridge = bridge;
      playButton.disabled = false;
      document.documentElement.dataset.bridgeReady = "true";
      setStatus("Choose a synth patch or load a local audio file to begin.");
    });
  }

  function loadSelectedFile(file) {
    if (!file) return;
    pausePlayback();
    stopScheduler();
    releaseCurrentFile();

    state.mode = "file";
    state.elapsedSec = 0;
    const patchStrips = strips;
    patchStrips.forEach((strip) => {
      strip.classList.remove("is-active");
      strip.setAttribute("aria-pressed", "false");
    });

    state.objectUrl = URL.createObjectURL(file);
    mediaElement.src = state.objectUrl;
    mediaElement.load();
    byId("sourcePill").textContent = "SOURCE: LOCAL AUDIO FILE";
    byId("trackKicker").textContent = "LOCAL INPUT / WEB AUDIO DSP";
    byId("trackTitle").textContent = file.name.replace(/\.[^/.]+$/, "");
    byId("trackArtist").textContent = "This device · " + (file.size / (1024 * 1024)).toFixed(2) + " MB";
    byId("trackTitle").title = file.name;
    byId("timecode").textContent = "00:00 / --:--";
    updateRulerTicks(0);
    updateProgressUI(0, 0);
    setStatus("Local file loaded. Press Play to audition it through the EQ.");
  }

  function shutdown() {
    if (state.shutdown) return;
    pausePlayback();
    state.shutdown = true;
    stopScheduler();
    releaseCurrentFile();
    if (state.audioContext && state.audioContext.state !== "closed") {
      state.audioContext.close().catch(() => {});
    }
  }

  playButton.addEventListener("click", togglePlayback);
  byId("prevBtn").addEventListener("click", () => selectSynthPatch(state.activePatch - 1));
  byId("nextBtn").addEventListener("click", () => selectSynthPatch(state.activePatch + 1));
  byId("loadFileBtn").addEventListener("click", () => byId("audioFileInput").click());
  byId("audioFileInput").addEventListener("change", (event) => {
    const file = event.target.files && event.target.files[0];
    if (file) loadSelectedFile(file);
    event.target.value = "";
  });
  byId("musicLink").addEventListener("click", () => {
    if (bridgeState.bridge) bridgeState.bridge.navigate("Music");
  });
  strips.forEach((strip, index) => {
    strip.addEventListener("click", () => selectSynthPatch(index));
  });
  byId("eqReset").addEventListener("click", () => {
    knobs.forEach((knob) => applyBandGain(knob.dataset.band, 0));
  });

  scrubber.addEventListener("click", seekFromPointer);
  scrubber.addEventListener("keydown", (event) => {
    const total = currentDuration();
    if (!(total > 0)) return;
    const currentRatio = state.elapsedSec / total;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      seekToRatio(currentRatio + 0.05);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      seekToRatio(currentRatio - 0.05);
    } else if (event.key === "Home") {
      event.preventDefault();
      seekToRatio(0);
    } else if (event.key === "End") {
      event.preventDefault();
      seekToRatio(1);
    }
  });

  mediaElement.addEventListener("loadedmetadata", () => {
    if (state.mode !== "file") return;
    updateRulerTicks(mediaElement.duration);
    updateProgressUI(0, mediaElement.duration);
    setStatus("Local audio is ready. Press Play when you are ready.");
  });
  mediaElement.addEventListener("ended", () => {
    if (!state.isPlaying) return;
    state.elapsedSec = Number.isFinite(mediaElement.duration) ? mediaElement.duration : state.elapsedSec;
    setVisualPlayState(false);
    notifyPlaybackStopped();
    updateProgressUI(state.elapsedSec, currentDuration());
    setStatus("Local audio finished.");
  });
  mediaElement.addEventListener("error", () => {
    if (state.mode !== "file") return;
    if (state.isPlaying) {
      state.isPlaying = false;
      stopScheduler();
      setVisualPlayState(false);
      notifyPlaybackStopped();
    }
    mediaElement.pause();
    if (state.audioContext && state.audioContext.state !== "closed") {
      state.audioContext.suspend().catch(() => {});
    }
    setStatus("The browser could not decode this local audio file.", true);
  });

  knobs.forEach(bindKnob);
  strips.forEach((strip, index) => strip.setAttribute("aria-pressed", String(index === 0)));
  selectSynthPatch(0);
  connectBridge();

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) pausePlayback();
  });
  window.addEventListener("pagehide", shutdown);

  window.meloreelStudio = Object.freeze({
    pause: pausePlayback,
    shutdown,
    getState: () => ({
      isPlaying: state.isPlaying,
      mode: state.mode,
      activePatch: state.activePatch,
      elapsedSec: state.elapsedSec,
      hasAudioContext: Boolean(state.audioContext)
    })
  });

})();
