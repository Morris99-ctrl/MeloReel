(() => {
  "use strict";

  /* =========================================================================
     STATE & BRIDGE
     ========================================================================= */
  let bridge = null;
  let currentTab = "home";
  let tracks = [];
  let movies = [];
  let collections = [];
  let homeData = null;
  let analyticsState = null;
  let vaultState = { dbPath: "SQLite Vault", snapshots: [] };
  let preferencesState = { start_page: "Home", default_volume_percent: 80, automatic_backups_enabled: true, backup_retention_count: 5 };
  let locationsState = { music: [], cinema: [] };

  let playbackState = {
    trackId: null,
    title: "No track selected",
    subtitle: "Ready for playback",
    codec: "",
    isPlaying: false,
    positionMs: 0,
    durationMs: 0,
    queueCount: 0,
    shuffle: false,
    repeatMode: "OFF",
    gradientIdx: 0
  };

  let selectedGenre = "All";
  let musicViewMode = "table";
  let smartRuleLogic = "AND";
  let smartRules = [];
  let cinemaFilter = "all";
  let flippedMovieIds = new Set();
  let subSyncMs = 0;
  let subPosition = "flex-end";
  let subColor = "#FFFFFF";
  let activeCinemaMovieId = null;
  let analyticsYear = new Date().getFullYear();
  let analyticsMonth = new Date().getMonth() + 1;
  let analyticsTab = "both";

  const STUDIO_PATCHES = [
    { id: "bus", name: "Nairobi Midnight Bus", tag: "Warm Sub Drone + Engine Purr", desc: "Deep 55 Hz & 110 Hz warm sine-triangle subharmonic hum with gentle rhythmic pulse.", baseFreq: 55, harmFreq: 110, type: "triangle", filterFreq: 340 },
    { id: "tape", name: "Warm Tape Saturation", tag: "Analog Chord + Wow/Flutter", desc: "Lush Fmaj9 warm analog pad with subtle pitch drift and soft harmonic saturation.", baseFreq: 174.61, harmFreq: 261.63, type: "sine", filterFreq: 820 },
    { id: "rain", name: "Rift Valley Rain", tag: "Filtered Pink Noise + Chimes", desc: "Soothing stereo-textured pink noise rainfall passing through a warm resonant lowpass.", baseFreq: 293.66, harmFreq: 440, type: "noise", filterFreq: 950 },
    { id: "copper", name: "Copper Transformer Hum", tag: "50Hz Mains + 5th Harmonic", desc: "Meditative 100 Hz / 150 Hz / 250 Hz copper coil resonance with slow LFO shimmer.", baseFreq: 100, harmFreq: 150, type: "sawtooth", filterFreq: 420 }
  ];

  // Web Audio API Studio State
  let audioCtx = null;
  let isStudioPlaying = false;
  let activePatchId = "bus";
  let studioNodes = null;
  let studioLocalAudioEl = null;
  let studioLocalSourceNode = null;
  let studioLocalObjectUrl = null;
  let analyserNode = null;
  let eqLow = null, eqMid = null, eqHigh = null, masterGainNode = null;
  let meterAnimId = null;

  const byId = (id) => document.getElementById(id);

  function escHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escJsArg(value) {
    const encoded = JSON.stringify(String(value))
      .replace(/\u2028/g, "\\u2028")
      .replace(/\u2029/g, "\\u2029");
    return escHtml(encoded);
  }

  function formatTimeMs(ms) {
    const totalSec = Math.max(0, Math.floor((ms || 0) / 1000));
    const m = Math.floor(totalSec / 60);
    const s = totalSec % 60;
    return `${m}:${s < 10 ? "0" : ""}${s}`;
  }

  /* =========================================================================
     AUDIO OWNERSHIP BADGE & TOAST
     ========================================================================= */
  function updateAudioOwnershipBadge(owner) {
    const badgeOwner = byId("audio-lock-owner");
    const badgeDot = byId("audio-lock-dot");
    if (!badgeOwner || !badgeDot) return;
    if (owner === "Music") {
      badgeOwner.textContent = "Music Library";
      badgeOwner.className = "font-mono text-[11px] font-semibold text-amber-vault";
      badgeDot.style.backgroundColor = "#FF6B4A";
      badgeDot.style.boxShadow = "0 0 10px #FF6B4A";
    } else if (owner === "Studio") {
      badgeOwner.textContent = "Music Studio";
      badgeOwner.className = "font-mono text-[11px] font-semibold text-amber-300";
      badgeDot.style.backgroundColor = "#FBBF24";
      badgeDot.style.boxShadow = "0 0 10px #FBBF24";
    } else if (owner === "Cinema") {
      badgeOwner.textContent = "Cinema Engine";
      badgeOwner.className = "font-mono text-[11px] font-semibold text-cyan-vault";
      badgeDot.style.backgroundColor = "#8B5CF6";
      badgeDot.style.boxShadow = "0 0 10px #8B5CF6";
    } else {
      badgeOwner.textContent = "Idle";
      badgeOwner.className = "font-mono text-[11px] font-semibold text-emerald-300";
      badgeDot.style.backgroundColor = "#34D399";
      badgeDot.style.boxShadow = "0 0 8px #34D399";
    }
  }

  let toastTimeout = null;
  function showToast(msg, timeoutMs = 2800) {
    const toast = byId("vault-toast");
    const label = byId("vault-toast-msg");
    if (!toast || !label) return;
    label.textContent = String(msg || "");
    toast.style.opacity = "1";
    toast.style.transform = "translateY(0)";
    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(8px)";
    }, Math.max(0, Number(timeoutMs) || 2800));
  }

  /* =========================================================================
     NAVIGATION & COLLAPSIBLE RAIL
     ========================================================================= */
  window.toggleNavRail = function () {
    const rail = byId("nav-rail");
    const chevron = byId("rail-chevron");
    if (!rail) return;
    rail.classList.toggle("collapsed");
    if (chevron) {
      chevron.style.transform = rail.classList.contains("collapsed") ? "rotate(180deg)" : "rotate(0deg)";
    }
    setTimeout(updateNavActivePill, 60);
    if (bridge && bridge.setSidebarCollapsed) {
      bridge.setSidebarCollapsed(rail.classList.contains("collapsed"));
    }
  };

  function updateNavActivePill() {
    const pill = byId("nav-active-pill");
    const activeBtn = document.querySelector(`.nav-item[data-tab="${currentTab}"]`);
    if (!pill || !activeBtn) return;
    pill.style.transform = `translateY(${activeBtn.offsetTop}px)`;
    pill.style.height = `${activeBtn.offsetHeight}px`;
  }

  function triggerStaggerCascade(container) {
    if (!container) return;
    const cards = container.querySelectorAll(".tilt-stage, .flip-card-scene, .vault-card-3d, tbody tr");
    cards.forEach((el, idx) => {
      el.classList.remove("stagger-item");
      void el.offsetWidth;
      el.style.setProperty("--stagger-idx", Math.min(idx, 12));
      el.classList.add("stagger-item");
    });
  }

  window.switchTab = function (tabId, notifyBridge = true) {
    const normalized = String(tabId || "home").toLowerCase();
    const target = byId(`view-${normalized}`);
    if (!target) return;

    if (currentTab === "studio" && normalized !== "studio" && isStudioPlaying) {
      stopStudioPlayback(true);
    }

    currentTab = normalized;
    document.querySelectorAll(".workspace-view").forEach((el) => el.classList.add("hidden"));
    target.classList.remove("hidden");
    triggerStaggerCascade(target);

    document.querySelectorAll(".nav-item").forEach((btn) => {
      if (btn.dataset.tab === normalized) {
        btn.className = "nav-item spring-btn relative z-10 w-full flex items-center gap-3.5 px-3 py-2.5 rounded-xl text-left font-semibold text-sm text-white";
      } else {
        btn.className = "nav-item spring-btn relative z-10 w-full flex items-center gap-3.5 px-3 py-2.5 rounded-xl text-left font-medium text-sm text-zinc-400 hover:text-white";
      }
    });
    updateNavActivePill();
    attach3DTiltHandlers();

    if (notifyBridge && bridge && bridge.onWorkspaceChanged) {
      const cap = normalized.charAt(0).toUpperCase() + normalized.slice(1);
      bridge.onWorkspaceChanged(cap);
    }
  };

  /* =========================================================================
     3D TILT / PARALLAX PHYSICS ENGINE
     ========================================================================= */
  function attach3DTiltHandlers() {
    document.querySelectorAll(".tilt-element").forEach((card) => {
      if (card.dataset.tiltBound) return;
      card.dataset.tiltBound = "true";
      const glare = card.querySelector(".tilt-glare");

      card.addEventListener("mousemove", (e) => {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const centerX = rect.width / 2;
        const centerY = rect.height / 2;
        const rotateX = ((y - centerY) / centerY) * -6.5;
        const rotateY = ((x - centerX) / centerX) * 6.5;
        card.style.transform = `rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(2)}deg) scale3d(1.015, 1.015, 1.015)`;
        if (glare) {
          const px = (x / rect.width) * 100;
          const py = (y / rect.height) * 100;
          glare.style.background = `radial-gradient(circle at ${px}% ${py}%, rgba(255,255,255,0.22), transparent 65%)`;
        }
      });

      card.addEventListener("mouseleave", () => {
        card.style.transform = "rotateX(0deg) rotateY(0deg) scale3d(1, 1, 1)";
      });
    });
  }

  /* =========================================================================
     MUSIC ENGINE & TRANSPORT CONTROLS (WIRED TO PYTHON PlaybackController)
     ========================================================================= */
  function spawnMusicNoteBurst(originEl) {
    const target = originEl || byId("transport-main-play-btn");
    if (!target) return;
    const rect = target.getBoundingClientRect();
    const glyphs = ["♪", "♫", "♩", "♬"];
    for (let i = 0; i < 4; i++) {
      const note = document.createElement("span");
      note.className = "floating-note-particle";
      note.textContent = glyphs[i % glyphs.length];
      const offsetX = (i - 1.5) * 18;
      note.style.left = `${rect.left + rect.width / 2 + offsetX}px`;
      note.style.top = `${rect.top - 4}px`;
      note.style.setProperty("--dx", `${(i - 1.5) * 24}px`);
      note.style.animationDelay = `${i * 75}ms`;
      document.body.appendChild(note);
      setTimeout(() => note.remove(), 1150);
    }
  }

  window.playTrackById = function (id, originEl = null) {
    if (isStudioPlaying) stopStudioPlayback(false);
    spawnMusicNoteBurst(originEl);
    if (bridge && bridge.playTrack) {
      bridge.playTrack(Number(id));
    }
  };

  window.toggleMusicPlay = function (e = null) {
    if (!playbackState.isPlaying && isStudioPlaying) {
      stopStudioPlayback(false);
    }
    if (!playbackState.isPlaying) {
      spawnMusicNoteBurst(e?.currentTarget || null);
    }
    if (bridge && bridge.togglePlayPause) {
      bridge.togglePlayPause();
    }
  };

  window.nextTrack = function () {
    if (bridge && bridge.nextTrack) bridge.nextTrack();
  };

  window.prevTrack = function () {
    if (bridge && bridge.previousTrack) bridge.previousTrack();
  };

  window.toggleShuffle = function () {
    if (bridge && bridge.toggleShuffle) bridge.toggleShuffle();
  };

  window.cycleRepeat = function () {
    if (bridge && bridge.cycleRepeatMode) bridge.cycleRepeatMode();
  };

  window.seekTransport = function (val) {
    if (!playbackState.durationMs) return;
    const targetMs = Math.round((Number(val) / 100) * playbackState.durationMs);
    if (bridge && bridge.seekPlayback) bridge.seekPlayback(targetMs);
  };

  function updateTransportUI() {
    const titleEl = byId("transport-title");
    const subEl = byId("transport-subtitle");
    const durEl = byId("transport-duration");
    const elEl = byId("transport-elapsed");
    const seekEl = byId("transport-seek");
    const qEl = byId("transport-queue-count");
    const artEl = byId("transport-art");
    const footer = byId("transport-footer");
    const eq = byId("transport-eq");
    const note = byId("transport-note-icon");
    const playSvg = byId("transport-play-svg");
    const shuffleBtn = byId("btn-shuffle");
    const repeatBtn = byId("btn-repeat");

    if (titleEl) titleEl.textContent = playbackState.title || "No track selected";
    if (subEl) subEl.textContent = playbackState.subtitle || "Ready for playback";
    if (durEl) durEl.textContent = formatTimeMs(playbackState.durationMs);
    if (elEl) elEl.textContent = formatTimeMs(playbackState.positionMs);
    if (qEl) qEl.textContent = String(playbackState.queueCount || 0);
    if (seekEl) {
      const pct = playbackState.durationMs > 0
        ? Math.min(100, Math.round((playbackState.positionMs / playbackState.durationMs) * 100))
        : 0;
      seekEl.value = pct;
    }

    const tone = `cover-tone-${(playbackState.gradientIdx || 0) % 8}`;
    if (artEl) {
      artEl.className = `transport-art-box w-11 h-11 rounded-xl ${tone} flex items-center justify-center shrink-0 shadow-md relative overflow-hidden ${playbackState.isPlaying ? "transport-spin-active" : ""}`;
    }
    if (footer) footer.classList.toggle("is-music-active", Boolean(playbackState.isPlaying));

    if (eq && note && playSvg) {
      if (playbackState.isPlaying) {
        eq.classList.remove("hidden");
        eq.classList.add("flex");
        note.classList.add("hidden");
        playSvg.innerHTML = '<path d="M6 5h4v14H6zm8 0h4v14h-4z"/>';
      } else {
        eq.classList.add("hidden");
        eq.classList.remove("flex");
        note.classList.remove("hidden");
        playSvg.innerHTML = '<path d="M8 5v14l11-7z"/>';
      }
    }

    if (shuffleBtn) {
      shuffleBtn.className = playbackState.shuffle ? "spring-btn text-amber-vault" : "spring-btn text-zinc-400 hover:text-white";
    }
    if (repeatBtn) {
      repeatBtn.textContent = playbackState.repeatMode || "OFF";
      repeatBtn.className = playbackState.repeatMode && playbackState.repeatMode !== "OFF"
        ? "spring-btn font-mono text-[10px] px-1.5 py-0.5 rounded bg-coral-soft text-amber-vault border border-white/15"
        : "spring-btn font-mono text-[10px] px-1.5 py-0.5 rounded bg-white/[0.06] text-zinc-400 hover:text-white";
    }

    // Sync Home 3D Turntable Deck
    const ttCard = byId("home-turntable-card");
    const ttStatus = byId("turntable-status-pill");
    const ttTitle = byId("turntable-track-title");
    const ttArtist = byId("turntable-track-artist");
    const ttCodec = byId("turntable-codec-pill");
    const ttLabel = byId("turntable-label-grad");
    const ttBtnText = byId("turntable-btn-text");
    if (ttCard) {
      ttCard.classList.toggle("turntable-playing", Boolean(playbackState.isPlaying));
      if (ttStatus) {
        ttStatus.textContent = playbackState.isPlaying ? "SPINNING · STYLUS ENGAGED" : "STANDBY · NEEDLE LIFTED";
        ttStatus.className = playbackState.isPlaying
          ? "font-mono text-[10px] px-2 py-0.5 rounded-full bg-coral-soft text-amber-vault border border-white/15"
          : "font-mono text-[10px] px-2 py-0.5 rounded-full bg-white/10 text-zinc-300";
      }
      if (ttTitle) ttTitle.textContent = playbackState.title || "No track loaded";
      if (ttArtist) ttArtist.textContent = playbackState.subtitle || "Select any track from your library to play";
      if (ttCodec) ttCodec.textContent = playbackState.codec || "Ready";
      if (ttLabel) ttLabel.className = `w-8 h-8 rounded-full ${tone} flex items-center justify-center shadow-inner`;
      if (ttBtnText) ttBtnText.textContent = playbackState.isPlaying ? "Lift Needle & Pause" : "Drop Needle & Play";
    }
  }

  /* =========================================================================
     HOME DASHBOARD RENDERING
     ========================================================================= */
  function renderHomeDashboard() {
    if (!homeData) return;
    const s = homeData.summary || {};
    byId("stat-tracks").textContent = Number(s.tracks || 0).toLocaleString();
    byId("stat-artists").textContent = Number(s.artists || 0).toLocaleString();
    byId("stat-albums").textContent = Number(s.albums || 0).toLocaleString();
    byId("stat-movies").textContent = Number(s.movies || 0).toLocaleString();
    byId("stat-playlists").textContent = Number(s.playlists || 0).toLocaleString();
    const totalRoots = (locationsState.music?.length || 0) + (locationsState.cinema?.length || 0);
    byId("stat-vault-roots").textContent = `${totalRoots} Library Root${totalRoots === 1 ? "" : "s"}`;

    const cwContainer = byId("home-continue-watching");
    const cw = homeData.continue_watching || [];
    if (cw.length === 0) {
      cwContainer.innerHTML = `<div class="col-span-full vault-card-3d rounded-2xl p-5 text-xs text-zinc-400">No in-progress movies yet. Add a Cinema folder or start watching a film.</div>`;
    } else {
      cwContainer.innerHTML = cw.map((m, idx) => `
        <div class="tilt-stage">
          <div class="tilt-element vault-card-3d rounded-3xl p-5 flex flex-col sm:flex-row gap-4 items-center">
            <div class="tilt-glare"></div>
            <div class="w-full sm:w-40 h-24 rounded-2xl poster-tone-${idx % 4} border border-white/15 flex items-center justify-center shrink-0 relative overflow-hidden">
              <span class="font-mono text-[10px] px-2 py-0.5 rounded bg-black/50 text-sky-300 border border-white/15">${escHtml(m.year || "Film")}</span>
            </div>
            <div class="flex-1 w-full space-y-2">
              <div class="flex items-start justify-between gap-2">
                <div>
                  <h3 class="font-display font-bold text-base text-white">${escHtml(m.title)}</h3>
                  <p class="text-xs text-zinc-400">${escHtml(m.progress_label || "")} · <span class="text-cyan-vault">${escHtml(m.remaining_label || "")}</span></p>
                </div>
                <button onclick="resumeMovieFromHome(${Number(m.id)})" class="spring-btn px-3 py-1.5 rounded-xl bg-violet-vault text-white text-xs font-semibold shrink-0">Resume</button>
              </div>
              <div class="w-full h-2 rounded-full bg-white/10 overflow-hidden">
                <div class="h-full rounded-full grad-violet-cyan" style="width: ${Math.max(0, Math.min(100, Number(m.progress_percent || 0)))}%"></div>
              </div>
            </div>
          </div>
        </div>
      `).join("");
    }

    const recentMusicContainer = byId("home-recent-music");
    const recentTracks = homeData.recent_tracks || [];
    if (recentTracks.length === 0) {
      recentMusicContainer.innerHTML = `<div class="col-span-full vault-card-3d rounded-2xl p-5 text-xs text-zinc-400">No tracks indexed yet. Click <strong>+ Add Folder</strong> in Music Library to index your collection.</div>`;
    } else {
      recentMusicContainer.innerHTML = recentTracks.slice(0, 4).map((t, idx) => {
        const playingThis = playbackState.isPlaying && playbackState.trackId === t.id;
        return `
          <div class="tilt-stage">
            <div onclick="playTrackById(${Number(t.id)})" class="tilt-element album-card-group ${playingThis ? "is-playing" : ""} vault-card-3d rounded-3xl p-4 cursor-pointer space-y-3">
              <div class="tilt-glare"></div>
              <div class="relative w-full aspect-square pr-6">
                <div class="vinyl-disc"><div class="vinyl-disc-spin w-full h-full rounded-full"></div></div>
                <div class="relative z-10 w-full h-full rounded-2xl cover-tone-${idx % 8} p-3.5 flex flex-col justify-between shadow-xl border border-white/15">
                  <span class="font-mono text-[10px] px-2 py-0.5 rounded-md bg-black/45 text-white" style="align-self: flex-start;">${escHtml(t.album || "Single")}</span>
                  <div class="w-9 h-9 rounded-full bg-black/55 flex items-center justify-center text-white" style="align-self: flex-end;">
                    ${playingThis
                      ? '<div class="flex items-end gap-0.5 h-3.5"><span class="eq-bar"></span><span class="eq-bar"></span><span class="eq-bar"></span></div>'
                      : '<svg class="w-4 h-4 ml-0.5" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>'
                    }
                  </div>
                </div>
              </div>
              <div>
                <h4 class="font-display font-bold text-sm text-white truncate">${escHtml(t.title)}</h4>
                <p class="text-xs text-zinc-400 truncate">${escHtml(t.artist)}</p>
              </div>
            </div>
          </div>
        `;
      }).join("");
    }

    const historyContainer = byId("home-recent-history");
    const history = homeData.recent_listening || [];
    if (history.length === 0) {
      historyContainer.innerHTML = `<div class="text-xs text-zinc-400">No recent listening activity logged yet.</div>`;
    } else {
      historyContainer.innerHTML = history.slice(0, 4).map((t, i) => `
        <div class="flex items-center justify-between p-2.5 rounded-2xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/[0.06]">
          <div class="flex items-center gap-3 min-w-0">
            <div class="w-9 h-9 rounded-xl cover-tone-${i % 8} shrink-0"></div>
            <div class="min-w-0">
              <div class="text-xs font-semibold text-white truncate">${escHtml(t.title)}</div>
              <div class="text-[11px] text-zinc-400 truncate">${escHtml(t.artist)} · ${escHtml(t.played_at)}</div>
            </div>
          </div>
          <button onclick="playTrackById(${Number(t.track_id)})" class="spring-btn px-3 py-1.5 rounded-xl bg-white/[0.07] hover:bg-white/[0.15] text-xs font-medium text-zinc-200 shrink-0">Replay</button>
        </div>
      `).join("");
    }

    const recContainer = byId("home-recommendations");
    const recentMovies = homeData.recent_movies || [];
    if (recentMovies.length === 0) {
      recContainer.innerHTML = `<div class="text-xs text-zinc-400">Add a movie folder to populate deterministic discovery.</div>`;
    } else {
      recContainer.innerHTML = recentMovies.slice(0, 3).map((m) => `
        <div onclick="previewMovieInCinema(${Number(m.id)})" class="p-3 rounded-2xl bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.07] cursor-pointer space-y-1">
          <div class="flex items-center justify-between">
            <span class="font-display font-bold text-xs text-white">${escHtml(m.title)} (${escHtml(m.year || "—")})</span>
            <span class="font-mono text-[10px] text-cyan-vault">${escHtml(m.added_at || "")}</span>
          </div>
          <p class="text-[11px] text-zinc-400 leading-snug">Available in local Cinema Vault</p>
        </div>
      `).join("");
    }
    attach3DTiltHandlers();
  }

  window.refreshAllFromBackend = function () {
    if (bridge && bridge.refreshAll) {
      bridge.refreshAll();
      showToast("Refreshing Velvet Vault from SQLite...");
    }
  };

  window.resumeMovieFromHome = function (movieId) {
    if (bridge && bridge.playMovie) {
      bridge.playMovie(Number(movieId));
    }
  };

  /* =========================================================================
     MUSIC LIBRARY & SMART PLAYLIST BUILDER
     ========================================================================= */
  function renderMusicGenres() {
    const genres = ["All", ...new Set(tracks.map((t) => t.genre).filter(Boolean))];
    const container = byId("music-genre-pills");
    if (!container) return;
    container.innerHTML = genres.map((g) => `
      <button onclick="setMusicGenre(${escJsArg(g)})" class="spring-btn px-3.5 py-1.5 rounded-full text-xs font-medium ${
        selectedGenre === g ? "grad-coral-amber text-black font-semibold shadow-md" : "bg-white/[0.05] text-zinc-300 hover:bg-white/[0.1]"
      }">${escHtml(g)}</button>
    `).join("");
    const allCnt = byId("preset-all-count");
    if (allCnt) allCnt.textContent = String(tracks.length);
  }

  window.setMusicGenre = function (g) {
    selectedGenre = g;
    renderMusicGenres();
    renderMusicTracks();
  };

  window.setMusicViewMode = function (mode) {
    musicViewMode = mode;
    const tableBtn = byId("music-mode-table");
    const vinylBtn = byId("music-mode-vinyl");
    const tableWrap = byId("music-table-wrapper");
    const vinylRack = byId("music-vinyl-rack");
    if (mode === "table") {
      tableBtn.className = "spring-btn px-3 py-1 rounded-lg bg-white/15 text-white font-semibold";
      vinylBtn.className = "spring-btn px-3 py-1 rounded-lg text-zinc-400 hover:text-white font-medium";
      tableWrap.classList.remove("hidden");
      vinylRack.classList.add("hidden");
    } else {
      vinylBtn.className = "spring-btn px-3 py-1 rounded-lg bg-white/15 text-white font-semibold";
      tableBtn.className = "spring-btn px-3 py-1 rounded-lg text-zinc-400 hover:text-white font-medium";
      tableWrap.classList.add("hidden");
      vinylRack.classList.remove("hidden");
    }
    renderMusicTracks();
  };

  window.applySmartPreset = function (presetId) {
    document.querySelectorAll(".smart-pl-btn").forEach((btn) => {
      btn.className = "smart-pl-btn spring-btn w-full text-left px-3 py-2.5 rounded-xl hover:bg-white/[0.05] text-zinc-300 flex justify-between items-center border border-transparent";
    });
    const activeBtn = byId(`preset-btn-${presetId}`);
    if (activeBtn) {
      activeBtn.className = "smart-pl-btn spring-btn w-full text-left px-3 py-2.5 rounded-xl bg-white/[0.08] text-white font-medium flex justify-between items-center border border-white/10";
    }
    if (presetId === "all") {
      smartRules = [];
      setSmartRuleLogic("AND", false);
    } else if (presetId === "midnight") {
      setSmartRuleLogic("OR", false);
      smartRules = [
        { id: Date.now() + 1, field: "genre", op: "contains", value: "Ambient" },
        { id: Date.now() + 2, field: "genre", op: "contains", value: "Lo-Fi" }
      ];
    } else if (presetId === "favorites") {
      setSmartRuleLogic("AND", false);
      smartRules = [{ id: Date.now() + 3, field: "plays", op: ">", value: "0" }];
    } else if (presetId === "short") {
      setSmartRuleLogic("AND", false);
      smartRules = [{ id: Date.now() + 5, field: "sec", op: "<", value: "240" }];
    }
    renderSmartRules();
    renderMusicTracks();
  };

  window.setSmartRuleLogic = function (logic, rerender = true) {
    smartRuleLogic = logic;
    const andBtn = byId("logic-and-btn");
    const orBtn = byId("logic-or-btn");
    if (andBtn && orBtn) {
      if (logic === "AND") {
        andBtn.className = "px-2 py-0.5 rounded-md bg-amber-vault text-black font-bold";
        orBtn.className = "px-2 py-0.5 rounded-md text-zinc-400 hover:text-white";
      } else {
        orBtn.className = "px-2 py-0.5 rounded-md bg-amber-vault text-black font-bold";
        andBtn.className = "px-2 py-0.5 rounded-md text-zinc-400 hover:text-white";
      }
    }
    if (rerender) renderMusicTracks();
  };

  window.addSmartRule = function () {
    smartRules.push({ id: Date.now() + Math.random(), field: "genre", op: "contains", value: "" });
    renderSmartRules();
    renderMusicTracks();
  };

  window.removeSmartRule = function (id) {
    smartRules = smartRules.filter((r) => r.id !== id);
    renderSmartRules();
    renderMusicTracks();
  };

  window.updateSmartRule = function (id, key, val) {
    const rule = smartRules.find((r) => r.id === id);
    if (rule) {
      rule[key] = val;
      renderMusicTracks();
    }
  };

  function renderSmartRules() {
    const container = byId("smart-rules-container");
    if (!container) return;
    if (smartRules.length === 0) {
      container.innerHTML = `<div class="text-xs text-zinc-400 italic py-1">No active filter rules — displaying all local tracks. Click "+ Add Rule" or pick a preset.</div>`;
      return;
    }
    container.innerHTML = smartRules.map((r) => `
      <div class="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-black/45 border border-white/15 text-xs">
        <select onchange="updateSmartRule(${r.id}, 'field', this.value)" class="bg-transparent text-amber-vault font-mono text-[11px]" style="outline:none;">
          <option value="genre" style="background:#14121D" ${r.field === "genre" ? "selected" : ""}>Genre</option>
          <option value="artist" style="background:#14121D" ${r.field === "artist" ? "selected" : ""}>Artist</option>
          <option value="sec" style="background:#14121D" ${r.field === "sec" ? "selected" : ""}>Duration (sec)</option>
          <option value="plays" style="background:#14121D" ${r.field === "plays" ? "selected" : ""}>Play Count</option>
          <option value="codec" style="background:#14121D" ${r.field === "codec" ? "selected" : ""}>Codec</option>
        </select>
        <select onchange="updateSmartRule(${r.id}, 'op', this.value)" class="bg-transparent text-zinc-300 font-mono text-[11px]" style="outline:none;">
          <option value="is" style="background:#14121D" ${r.op === "is" ? "selected" : ""}>is</option>
          <option value="is_not" style="background:#14121D" ${r.op === "is_not" ? "selected" : ""}>is not</option>
          <option value="contains" style="background:#14121D" ${r.op === "contains" ? "selected" : ""}>contains</option>
          <option value=">" style="background:#14121D" ${r.op === ">" ? "selected" : ""}>&gt;</option>
          <option value="<" style="background:#14121D" ${r.op === "<" ? "selected" : ""}>&lt;</option>
        </select>
        <input type="text" value="${escHtml(r.value)}" oninput="updateSmartRule(${r.id}, 'value', this.value)" class="w-24 bg-white/[0.07] px-2 py-0.5 rounded-md text-white font-mono text-[11px] border border-transparent" style="outline:none;" />
        <button onclick="removeSmartRule(${r.id})" title="Remove rule" class="text-zinc-400 hover:text-rose-400 font-bold" style="padding-left:4px;">×</button>
      </div>
    `).join("");
  }

  function evaluateRuleOnTrack(track, rule) {
    const rawVal = String(rule.value || "").trim().toLowerCase();
    if (!rawVal) return true;
    const trackField = track[rule.field];
    if (rule.field === "sec" || rule.field === "plays") {
      const numTrack = Number(trackField || 0);
      const numRule = Number(rawVal);
      if (isNaN(numRule)) return true;
      if (rule.op === ">") return numTrack > numRule;
      if (rule.op === "<") return numTrack < numRule;
      if (rule.op === "is") return numTrack === numRule;
      if (rule.op === "is_not") return numTrack !== numRule;
      return String(numTrack).includes(rawVal);
    }
    const strTrack = String(trackField || "").toLowerCase();
    if (rule.op === "is") return strTrack === rawVal;
    if (rule.op === "is_not") return strTrack !== rawVal;
    if (rule.op === "contains") return strTrack.includes(rawVal);
    return true;
  }

  window.renderMusicTracks = function () {
    const q = (byId("music-search-input")?.value || "").toLowerCase();
    const filtered = tracks.filter((t) => {
      const matchQuery =
        (t.title || "").toLowerCase().includes(q) ||
        (t.artist || "").toLowerCase().includes(q) ||
        (t.album || "").toLowerCase().includes(q) ||
        (t.codec || "").toLowerCase().includes(q);
      const matchGenre = selectedGenre === "All" || t.genre === selectedGenre;
      let matchRules = true;
      if (smartRules.length > 0) {
        matchRules = smartRuleLogic === "AND"
          ? smartRules.every((r) => evaluateRuleOnTrack(t, r))
          : smartRules.some((r) => evaluateRuleOnTrack(t, r));
      }
      return matchQuery && matchGenre && matchRules;
    });

    window._currentFilteredTracks = filtered;
    const totalSec = filtered.reduce((acc, item) => acc + Number(item.sec || 0), 0);
    const badge = byId("smart-match-badge");
    if (badge) {
      badge.textContent = `${filtered.length} track${filtered.length === 1 ? "" : "s"} · ${Math.floor(totalSec / 60)}m ${totalSec % 60}s`;
    }

    const tbody = byId("music-tracks-tbody");
    const vinylRack = byId("music-vinyl-rack");
    if (!tbody) return;

    if (filtered.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" class="py-8 text-center text-zinc-400">No local tracks match your active filters. Add a music folder or clear search.</td></tr>`;
      if (vinylRack) vinylRack.innerHTML = `<div class="col-span-full py-8 text-center text-zinc-400 text-xs">No local tracks match your active filters.</div>`;
      return;
    }

    if (vinylRack) {
      vinylRack.innerHTML = filtered.map((t, idx) => {
        const playingThis = playbackState.isPlaying && playbackState.trackId === t.id;
        return `
          <div class="tilt-stage">
            <div onclick="playTrackById(${Number(t.id)})" class="tilt-element album-card-group ${playingThis ? "is-playing" : ""} vault-card-3d rounded-3xl p-4 cursor-pointer space-y-3">
              <div class="tilt-glare"></div>
              <div class="relative w-full aspect-square pr-6">
                <div class="vinyl-disc"><div class="vinyl-disc-spin w-full h-full rounded-full"></div></div>
                <div class="relative z-10 w-full h-full rounded-2xl cover-tone-${idx % 8} p-3.5 flex flex-col justify-between shadow-xl border border-white/15">
                  <div class="flex justify-between items-center">
                    <span class="font-mono text-[10px] px-2 py-0.5 rounded-md bg-black/45 text-white">${escHtml(t.codec || "AUDIO")}</span>
                    <span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-black/45 text-amber-300">${Number(t.plays || 0)}▶</span>
                  </div>
                  <div class="w-9 h-9 rounded-full bg-black/55 flex items-center justify-center text-white" style="align-self: flex-end;">
                    ${playingThis
                      ? '<div class="flex items-end gap-0.5 h-3.5"><span class="eq-bar"></span><span class="eq-bar"></span><span class="eq-bar"></span></div>'
                      : '<svg class="w-4 h-4 ml-0.5" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>'
                    }
                  </div>
                </div>
              </div>
              <div>
                <h4 class="font-display font-bold text-sm text-white truncate">${escHtml(t.title)}</h4>
                <p class="text-xs text-zinc-400 truncate">${escHtml(t.artist)}</p>
                <div class="flex items-center justify-between mt-2 pt-2 border-t border-white/[0.06]">
                  <span class="text-[11px] text-zinc-300">${escHtml(t.genre || "Unknown")}</span>
                  <button onclick="event.stopPropagation(); openClapModal(${Number(t.id)})" class="font-mono text-[10px] px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-white/10">CLAP AI</button>
                </div>
              </div>
            </div>
          </div>
        `;
      }).join("");
      attach3DTiltHandlers();
    }

    tbody.innerHTML = filtered.map((t, index) => {
      const isCurrent = playbackState.trackId === t.id;
      return `
        <tr onclick="playTrackById(${Number(t.id)})" class="cursor-pointer ${isCurrent ? "bg-coral-soft" : "hover:bg-white/[0.04]"}">
          <td class="font-mono text-zinc-400">
            ${isCurrent && playbackState.isPlaying
              ? '<div class="flex items-end gap-0.5 h-3.5"><span class="eq-bar"></span><span class="eq-bar"></span><span class="eq-bar"></span></div>'
              : index + 1
            }
          </td>
          <td>
            <div class="font-semibold text-white">${escHtml(t.title)}</div>
            <div class="text-[11px] text-zinc-400">${escHtml(t.artist)}</div>
          </td>
          <td class="text-zinc-300 hidden sm:table-cell">${escHtml(t.album)}</td>
          <td>
            <div class="flex items-center gap-1.5">
              <span class="px-2 py-0.5 rounded-md bg-white/[0.06] text-zinc-300 text-[11px]">${escHtml(t.genre || "Unknown")}</span>
              <button onclick="event.stopPropagation(); openClapModal(${Number(t.id)})" class="font-mono text-[9px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-white/10">AI Tag</button>
            </div>
          </td>
          <td class="font-mono text-zinc-300">${Number(t.plays || 0)}</td>
          <td class="font-mono text-[11px] text-amber-vault">${escHtml(t.codec || "AUDIO")}</td>
          <td class="text-right font-mono text-zinc-400">${escHtml(t.duration || "0:00")}</td>
        </tr>
      `;
    }).join("");
  };

  window.playFilteredQueue = function () {
    const ids = (window._currentFilteredTracks || []).map((t) => Number(t.id));
    if (ids.length === 0) return;
    if (bridge && bridge.playTrackList) bridge.playTrackList(ids);
  };

  window.exportM3U8Playlist = function () {
    const ids = (window._currentFilteredTracks || []).map((t) => Number(t.id));
    if (bridge && bridge.exportM3U8) bridge.exportM3U8(ids);
  };

  window.triggerAddMusicFolder = function () {
    if (bridge && bridge.addMusicFolder) bridge.addMusicFolder();
  };
  window.triggerScanMusic = function () {
    if (bridge && bridge.scanMusic) bridge.scanMusic();
  };
  window.triggerAuditMusic = function () {
    if (bridge && bridge.auditMusic) bridge.auditMusic();
  };

  window.openClapModal = function (trackId) {
    const t = tracks.find((x) => x.id === trackId);
    if (!t) return;
    byId("clap-track-title").textContent = t.title;
    byId("clap-track-artist").textContent = `${t.artist} · Local SQLite genre: ${t.genre || "Unclassified"}`;
    const list = byId("clap-scores-list");
    list.innerHTML = `
      <div class="p-3 rounded-2xl bg-white/[0.04] border border-white/[0.08] flex items-center justify-between gap-3">
        <div class="text-xs text-zinc-300">Run local LAION CLAP audio classification on this track (writes only to SQLite).</div>
        <button onclick="runClapForTrack(${Number(t.id)})" class="spring-btn px-3 py-1.5 rounded-xl bg-emerald-500/20 text-emerald-300 font-mono text-[11px] font-semibold shrink-0">Classify Track</button>
      </div>
    `;
    const modal = byId("clap-modal");
    modal.classList.remove("hidden");
    modal.classList.add("flex");
  };

  window.runClapForTrack = function (trackId) {
    closeClapModal();
    if (bridge && bridge.classifyTrackGenre) bridge.classifyTrackGenre(Number(trackId));
  };

  window.closeClapModal = function () {
    const modal = byId("clap-modal");
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  };

  /* =========================================================================
     CINEMA VAULT & SRT SUBTITLE CUSTOMIZER
     ========================================================================= */
  window.toggleCinemaFilter = function (mode) {
    cinemaFilter = mode;
    ["all", "watchlist", "collections"].forEach((m) => {
      const btn = byId(`cin-filter-${m}`);
      if (!btn) return;
      btn.className = m === mode
        ? "spring-btn px-3 py-1.5 rounded-xl bg-violet-vault text-white text-xs font-medium"
        : "spring-btn px-3 py-1.5 rounded-xl bg-white/[0.06] text-zinc-300 text-xs font-medium";
    });
    renderCinemaGrid();
  };

  window.toggleFlipMovieCard = function (id) {
    if (flippedMovieIds.has(id)) flippedMovieIds.delete(id);
    else flippedMovieIds.add(id);
    const scene = byId(`movie-flip-${id}`);
    if (scene) scene.classList.toggle("is-flipped", flippedMovieIds.has(id));
  };

  function renderCinemaGrid() {
    const allBtn = byId("cin-filter-all");
    const wlBtn = byId("cin-filter-watchlist");
    const colBtn = byId("cin-filter-collections");
    if (allBtn) allBtn.textContent = `All Movies (${movies.length})`;
    if (wlBtn) wlBtn.textContent = `Watchlist (${movies.filter((m) => m.watchlist).length})`;
    if (colBtn) colBtn.textContent = `Curated Collections (${collections.length})`;

    const grid = byId("cinema-movies-grid");
    const colView = byId("cinema-collections-view");
    if (!grid) return;

    if (cinemaFilter === "collections") {
      grid.classList.add("hidden");
      if (colView) {
        colView.classList.remove("hidden");
        if (collections.length === 0) {
          colView.innerHTML = `<div class="vault-card-3d rounded-3xl p-5 text-xs text-zinc-400">No curated collections yet.</div>`;
        } else {
          colView.innerHTML = collections.map((col) => `
            <div class="vault-card-3d rounded-3xl p-5 space-y-3 border border-white/10">
              <div class="flex items-center justify-between">
                <h3 class="font-display font-bold text-base text-white">${escHtml(col.name)}</h3>
                <span class="font-mono text-[10px] text-cyan-vault">${col.movie_count || 0} Titles</span>
              </div>
              <p class="text-xs text-zinc-400">${escHtml(col.description || "")}</p>
            </div>
          `).join("");
        }
      }
      return;
    }

    grid.classList.remove("hidden");
    if (colView) colView.classList.add("hidden");

    const list = cinemaFilter === "watchlist" ? movies.filter((m) => m.watchlist) : movies;
    if (list.length === 0) {
      grid.innerHTML = `<div class="col-span-full vault-card-3d rounded-3xl p-6 text-xs text-zinc-400">No movies in this view. Click <strong>+ Add Folder</strong> to index local films.</div>`;
      return;
    }

    grid.innerHTML = list.map((m, idx) => `
      <div id="movie-flip-${Number(m.id)}" class="flip-card-scene ${flippedMovieIds.has(m.id) ? "is-flipped" : ""}" style="height: 278px;">
        <div class="flip-card-inner">
          <div class="flip-face vault-card-3d rounded-3xl p-4 flex flex-col justify-between space-y-3 h-full">
            <div class="w-full h-44 rounded-2xl poster-tone-${idx % 4} p-4 flex flex-col justify-between border border-white/15 relative overflow-hidden">
              <div class="flex justify-between items-center gap-1">
                <span class="font-mono text-[10px] px-2 py-0.5 rounded bg-black/55 text-sky-300">${escHtml(m.year || "—")} · ${escHtml(m.genre || "Film")}</span>
                <div class="flex items-center gap-1.5">
                  <button onclick="toggleFlipMovieCard(${Number(m.id)})" class="spring-btn px-2 py-0.5 rounded-lg text-[10px] font-mono bg-black/60 text-white border border-white/15">NFO ↻</button>
                  <button onclick="toggleWatchlist(${Number(m.id)})" class="spring-btn px-2 py-0.5 rounded-lg text-[10px] font-mono ${m.watchlist ? "bg-amber-400 text-black font-bold" : "bg-black/50 text-zinc-300"}">${m.watchlist ? "★" : "+"}</button>
                </div>
              </div>
              <div>
                <h3 class="font-display font-bold text-lg text-white truncate">${escHtml(m.title)}</h3>
                <p class="font-mono text-[11px] text-zinc-300">${escHtml(m.runtime || "")} ${m.rating ? "· ★" + m.rating : ""}</p>
              </div>
            </div>
            <div class="flex items-center justify-between gap-2">
              <span class="font-mono text-[11px] text-zinc-400">${m.progress > 0 ? `Watched ${m.progress}%` : (m.watched ? "Watched" : "Unwatched")}</span>
              <button onclick="playMovieNow(${Number(m.id)})" class="spring-btn grad-violet-cyan px-3.5 py-1.5 rounded-xl text-black font-bold text-xs">Watch Film</button>
            </div>
          </div>

          <div class="flip-face flip-face-back vault-card-3d rounded-3xl p-4 flex flex-col justify-between h-full border border-white/15" style="background: #13111C;">
            <div class="space-y-2.5">
              <div class="flex items-center justify-between">
                <span class="font-mono text-[10px] px-2 py-0.5 rounded bg-cyan-soft text-sky-300">KODI .NFO METADATA</span>
                <button onclick="toggleFlipMovieCard(${Number(m.id)})" class="spring-btn font-mono text-[10px] px-2 py-0.5 rounded bg-white/10 text-white">Front ↺</button>
              </div>
              <h4 class="font-display font-bold text-sm text-white truncate">${escHtml(m.title)} (${escHtml(m.year || "—")})</h4>
              <p class="text-[11px] text-zinc-300 leading-relaxed">${escHtml(m.synopsis || "Local movie file indexed in Cinema Vault.")}</p>
            </div>
            <button onclick="loadMovieIntoPreview(${Number(m.id)})" class="spring-btn w-full py-1.5 rounded-xl bg-white/10 hover:bg-white/15 text-white font-semibold text-xs">Preview SRT Styling</button>
          </div>
        </div>
      </div>
    `).join("");
  }

  window.toggleWatchlist = function (id) {
    if (bridge && bridge.toggleMovieWatchlist) bridge.toggleMovieWatchlist(Number(id));
  };
  window.previewMovieInCinema = function (id) {
    switchTab("cinema");
    loadMovieIntoPreview(id);
  };
  window.loadMovieIntoPreview = function (id) {
    const m = movies.find((x) => x.id === id);
    if (!m) return;
    activeCinemaMovieId = id;
    byId("preview-movie-title").textContent = `${m.title} (${m.year || "—"})`;
    showToast(`Loaded "${m.title}" into SRT Subtitle Preview`);
  };
  window.playMovieNow = function (id) {
    activeCinemaMovieId = id;
    if (bridge && bridge.playMovie) bridge.playMovie(Number(id));
  };
  window.launchCinemaPlayer = function () {
    const targetId = activeCinemaMovieId || (movies[0] && movies[0].id);
    if (targetId && bridge && bridge.playMovie) {
      bridge.playMovie(Number(targetId));
    } else {
      showToast("Add a movie folder first to launch the Cinema player");
    }
  };
  window.triggerAddMovieFolder = function () {
    if (bridge && bridge.addMovieFolder) bridge.addMovieFolder();
  };
  window.triggerScanMovies = function () {
    if (bridge && bridge.scanMovies) bridge.scanMovies();
  };
  window.triggerAuditMovies = function () {
    if (bridge && bridge.auditMovies) bridge.auditMovies();
  };

  window.adjustSubSync = function (delta) {
    subSyncMs = Math.max(-10000, Math.min(10000, subSyncMs + delta));
    const formatted = `${subSyncMs > 0 ? "+" : ""}${subSyncMs} ms`;
    byId("sub-sync-val").textContent = formatted;
    byId("preview-sync-badge").textContent = `Sync: ${formatted}`;
  };

  window.updateSubtitleStyle = function () {
    const size = Number(byId("sub-size-slider")?.value || 14);
    const opacity = Number(byId("sub-opacity-slider")?.value || 72);
    byId("sub-size-label").textContent = `${size}px`;
    byId("sub-opacity-label").textContent = `${opacity}%`;
    const previewText = byId("srt-preview-text");
    if (previewText) {
      previewText.style.fontSize = `${size}px`;
      previewText.style.backgroundColor = `rgba(0, 0, 0, ${(opacity / 100).toFixed(2)})`;
    }
    if (bridge && bridge.saveSubtitlePrefs) {
      bridge.saveSubtitlePrefs(size, opacity, subPosition, subColor);
    }
  };

  window.setSubPosition = function (alignVal) {
    subPosition = alignVal;
    const wrapper = byId("srt-overlay-wrapper");
    if (wrapper) wrapper.style.alignSelf = alignVal;
    updateSubtitleStyle();
  };

  window.setSubColor = function (hex) {
    subColor = hex;
    const previewText = byId("srt-preview-text");
    if (previewText) previewText.style.color = hex;
    updateSubtitleStyle();
  };

  window.resetSubtitlePrefs = function () {
    subSyncMs = 0;
    byId("sub-size-slider").value = 14;
    byId("sub-opacity-slider").value = 72;
    adjustSubSync(0);
    setSubPosition("flex-end");
    setSubColor("#FFFFFF");
    showToast("Reset SRT subtitle appearance preferences");
  };

  /* =========================================================================
     MUSIC STUDIO — LIVE WEB AUDIO API WORKSTATION
     ========================================================================= */
  function renderStudioPatches() {
    const grid = byId("studio-patches-grid");
    if (!grid) return;
    grid.innerHTML = STUDIO_PATCHES.map((p) => {
      const isSelected = activePatchId === p.id && !studioLocalAudioEl;
      return `
        <div class="tilt-stage">
          <div onclick="selectStudioPatch('${p.id}')" class="tilt-element vault-card-3d rounded-3xl p-4 cursor-pointer space-y-2.5 border ${isSelected ? "bg-coral-soft" : "border-white/[0.08]"}" style="${isSelected ? "border-color: rgba(255, 179, 71, 0.5);" : ""}">
            <div class="tilt-glare"></div>
            <div class="flex items-center justify-between">
              <span class="font-mono text-[10px] px-2 py-0.5 rounded ${isSelected ? "bg-amber-vault text-black font-bold" : "bg-white/10 text-zinc-300"}">${isSelected && isStudioPlaying ? "ACTIVE SYNTH" : "PATCH"}</span>
              <span class="font-mono text-[10px] text-zinc-400">${p.baseFreq} Hz</span>
            </div>
            <h3 class="font-display font-bold text-sm text-white">${escHtml(p.name)}</h3>
            <div class="font-mono text-[10px] text-amber-300">${escHtml(p.tag)}</div>
            <p class="text-[11px] text-zinc-400 leading-relaxed">${escHtml(p.desc)}</p>
          </div>
        </div>
      `;
    }).join("");
    attach3DTiltHandlers();
  }

  function ensureStudioAudioGraph() {
    if (!audioCtx) {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AudioContextClass();

      eqLow = audioCtx.createBiquadFilter();
      eqLow.type = "lowshelf";
      eqLow.frequency.value = 100;

      eqMid = audioCtx.createBiquadFilter();
      eqMid.type = "peaking";
      eqMid.frequency.value = 1000;
      eqMid.Q.value = 1.0;

      eqHigh = audioCtx.createBiquadFilter();
      eqHigh.type = "highshelf";
      eqHigh.frequency.value = 10000;

      const compressor = audioCtx.createDynamicsCompressor();
      compressor.threshold.value = -18;
      compressor.ratio.value = 4;

      masterGainNode = audioCtx.createGain();
      masterGainNode.gain.value = Number(byId("studio-gain-slider")?.value || 0.65);

      analyserNode = audioCtx.createAnalyser();
      analyserNode.fftSize = 256;

      eqLow.connect(eqMid);
      eqMid.connect(eqHigh);
      eqHigh.connect(compressor);
      compressor.connect(masterGainNode);
      masterGainNode.connect(analyserNode);
      analyserNode.connect(audioCtx.destination);
    }
    if (audioCtx.state === "suspended") audioCtx.resume();
  }

  window.selectStudioPatch = function (patchId) {
    activePatchId = patchId;
    if (studioLocalAudioEl) clearStudioLocalAudition(false);
    renderStudioPatches();
    if (isStudioPlaying) {
      stopStudioNodesOnly();
      startStudioSynthNodes();
    }
  };

  function startStudioSynthNodes() {
    ensureStudioAudioGraph();
    const patch = STUDIO_PATCHES.find((p) => p.id === activePatchId) || STUDIO_PATCHES[0];
    const filter = audioCtx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = patch.filterFreq;
    filter.connect(eqLow);

    const nodeGroup = { filter, sources: [] };
    if (patch.type === "noise") {
      const bufferSize = audioCtx.sampleRate * 2;
      const noiseBuffer = audioCtx.createBuffer(1, bufferSize, audioCtx.sampleRate);
      const output = noiseBuffer.getChannelData(0);
      let b0 = 0, b1 = 0, b2 = 0;
      for (let i = 0; i < bufferSize; i++) {
        const white = Math.random() * 2 - 1;
        b0 = 0.99765 * b0 + white * 0.099046;
        b1 = 0.963 * b1 + white * 0.2965164;
        b2 = 0.57 * b2 + white * 1.0526913;
        output[i] = (b0 + b1 + b2 + white * 0.1848) * 0.05;
      }
      const noiseSrc = audioCtx.createBufferSource();
      noiseSrc.buffer = noiseBuffer;
      noiseSrc.loop = true;
      noiseSrc.connect(filter);
      noiseSrc.start();
      nodeGroup.sources.push(noiseSrc);
    } else {
      const osc1 = audioCtx.createOscillator();
      const osc2 = audioCtx.createOscillator();
      const subGain = audioCtx.createGain();
      subGain.gain.value = 0.22;
      osc1.type = patch.type;
      osc1.frequency.value = patch.baseFreq;
      osc2.type = "sine";
      osc2.frequency.value = patch.harmFreq;
      osc1.connect(subGain);
      osc2.connect(subGain);
      subGain.connect(filter);
      osc1.start();
      osc2.start();
      nodeGroup.sources.push(osc1, osc2);
    }
    studioNodes = nodeGroup;
  }

  function stopStudioNodesOnly() {
    if (studioNodes && studioNodes.sources) {
      studioNodes.sources.forEach((src) => {
        try { src.stop(); } catch (_) {}
        try { src.disconnect(); } catch (_) {}
      });
    }
    studioNodes = null;
  }

  window.toggleStudioPlayback = function () {
    if (isStudioPlaying) {
      stopStudioPlayback(true);
    } else {
      isStudioPlaying = true;
      updateAudioOwnershipBadge("Studio");
      if (bridge && bridge.studioPlaybackStarted) bridge.studioPlaybackStarted();
      if (studioLocalAudioEl) {
        ensureStudioAudioGraph();
        studioLocalAudioEl.play();
      } else {
        startStudioSynthNodes();
      }
      updateStudioPowerButton();
      renderStudioPatches();
      startRmsMeterLoop();
    }
  };

  function stopStudioPlayback(notifyBridge = true) {
    isStudioPlaying = false;
    stopStudioNodesOnly();
    if (studioLocalAudioEl) studioLocalAudioEl.pause();
    cancelAnimationFrame(meterAnimId);
    updateStudioPowerButton();
    renderStudioPatches();
    if (notifyBridge && bridge && bridge.studioPlaybackStopped) {
      bridge.studioPlaybackStopped();
    }
  }

  function updateStudioPowerButton() {
    const label = byId("studio-power-label");
    const icon = byId("studio-play-icon");
    if (!label || !icon) return;
    if (isStudioPlaying) {
      label.textContent = "Stop Studio Engine";
      icon.innerHTML = '<path d="M6 6h12v12H6z"/>';
    } else {
      label.textContent = "Start Synth Engine";
      icon.innerHTML = '<path d="M8 5v14l11-7z"/>';
    }
  }

  window.updateStudioEQ = function () {
    const low = parseFloat(byId("eq-low-slider").value);
    const mid = parseFloat(byId("eq-mid-slider").value);
    const high = parseFloat(byId("eq-high-slider").value);
    byId("eq-low-val").textContent = `${low >= 0 ? "+" : ""}${low.toFixed(1)} dB`;
    byId("eq-mid-val").textContent = `${mid >= 0 ? "+" : ""}${mid.toFixed(1)} dB`;
    byId("eq-high-val").textContent = `${high >= 0 ? "+" : ""}${high.toFixed(1)} dB`;
    if (eqLow) eqLow.gain.value = low;
    if (eqMid) eqMid.gain.value = mid;
    if (eqHigh) eqHigh.gain.value = high;
  };

  window.resetStudioEQ = function () {
    byId("eq-low-slider").value = 0;
    byId("eq-mid-slider").value = 0;
    byId("eq-high-slider").value = 0;
    updateStudioEQ();
    showToast("Studio 3-Band EQ flattened to 0.0 dB");
  };

  window.updateStudioGain = function () {
    const val = parseFloat(byId("studio-gain-slider").value);
    byId("studio-gain-val").textContent = `${Math.round(val * 100)}%`;
    if (masterGainNode) masterGainNode.gain.value = val;
  };

  window.handleStudioLocalAudition = function (event) {
    const file = event.target.files?.[0];
    if (!file) return;
    stopStudioNodesOnly();
    ensureStudioAudioGraph();
    if (studioLocalAudioEl) studioLocalAudioEl.pause();
    if (studioLocalObjectUrl) URL.revokeObjectURL(studioLocalObjectUrl);
    studioLocalObjectUrl = URL.createObjectURL(file);
    studioLocalAudioEl = new Audio(studioLocalObjectUrl);
    studioLocalAudioEl.loop = true;
    studioLocalSourceNode = audioCtx.createMediaElementSource(studioLocalAudioEl);
    studioLocalSourceNode.connect(eqLow);
    byId("studio-local-filename").textContent = file.name;
    byId("studio-local-banner").classList.remove("hidden");
    isStudioPlaying = true;
    updateAudioOwnershipBadge("Studio");
    if (bridge && bridge.studioPlaybackStarted) bridge.studioPlaybackStarted();
    studioLocalAudioEl.play();
    updateStudioPowerButton();
    renderStudioPatches();
    startRmsMeterLoop();
    showToast(`Auditioning "${file.name}" through Studio EQ`);
  };

  window.clearStudioLocalAudition = function (restartSynth = true) {
    if (studioLocalAudioEl) {
      studioLocalAudioEl.pause();
      studioLocalAudioEl = null;
    }
    if (studioLocalObjectUrl) {
      URL.revokeObjectURL(studioLocalObjectUrl);
      studioLocalObjectUrl = null;
    }
    byId("studio-local-banner").classList.add("hidden");
    renderStudioPatches();
    if (restartSynth && isStudioPlaying) startStudioSynthNodes();
  };

  function startRmsMeterLoop() {
    cancelAnimationFrame(meterAnimId);
    const canvas = byId("studio-spectrum-canvas");
    const ctx = canvas ? canvas.getContext("2d") : null;
    const freqData = analyserNode ? new Uint8Array(analyserNode.frequencyBinCount) : new Uint8Array(64);
    const timeData = analyserNode ? new Uint8Array(analyserNode.fftSize) : new Uint8Array(128);

    function renderFrame() {
      if (!isStudioPlaying) return;
      if (analyserNode) {
        analyserNode.getByteFrequencyData(freqData);
        analyserNode.getByteTimeDomainData(timeData);
      }
      let sumSq = 0;
      for (let i = 0; i < timeData.length; i++) {
        const norm = (timeData[i] - 128) / 128;
        sumSq += norm * norm;
      }
      const rms = Math.sqrt(sumSq / timeData.length);
      const db = Math.max(-60, Math.min(0, 20 * Math.log10(rms || 0.001)));
      const pct = Math.max(4, Math.min(100, ((db + 60) / 60) * 100));
      byId("rms-left-db").textContent = `${db.toFixed(1)} dBFS`;
      byId("rms-right-db").textContent = `${Math.max(-60, db - 0.4).toFixed(1)} dBFS`;
      byId("rms-left-bar").style.width = `${pct}%`;
      byId("rms-right-bar").style.width = `${Math.max(4, pct - 2)}%`;

      if (ctx && canvas) {
        if (canvas.width !== canvas.clientWidth || canvas.height !== canvas.clientHeight) {
          canvas.width = canvas.clientWidth;
          canvas.height = canvas.clientHeight;
        }
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const bars = 32;
        const barW = canvas.width / bars - 2;
        for (let i = 0; i < bars; i++) {
          const val = freqData[i * 2] || 0;
          const barH = Math.max(3, (val / 255) * (canvas.height - 6));
          const grad = ctx.createLinearGradient(0, canvas.height, 0, 0);
          grad.addColorStop(0, "#FF6B4A");
          grad.addColorStop(0.6, "#FFB347");
          grad.addColorStop(1, "#38BDF8");
          ctx.fillStyle = grad;
          ctx.fillRect(i * (barW + 2), canvas.height - barH, barW, barH);
        }
      }
      meterAnimId = requestAnimationFrame(renderFrame);
    }
    meterAnimId = requestAnimationFrame(renderFrame);
  }

  /* =========================================================================
     ANALYTICS & SQLITE VAULT
     ========================================================================= */
  window.stepAnalyticsMonth = function (delta) {
    analyticsMonth += delta;
    if (analyticsMonth < 1) {
      analyticsMonth = 12;
      analyticsYear -= 1;
    } else if (analyticsMonth > 12) {
      analyticsMonth = 1;
      analyticsYear += 1;
    }
    if (bridge && bridge.loadAnalytics) bridge.loadAnalytics(analyticsYear, analyticsMonth);
  };

  window.setAnalyticsTab = function (tab) {
    analyticsTab = tab;
    const musicPanel = byId("analytics-music-panel");
    const cinemaPanel = byId("analytics-cinema-panel");
    if (musicPanel && cinemaPanel) {
      musicPanel.classList.toggle("hidden", tab === "cinema");
      cinemaPanel.classList.toggle("hidden", tab === "music");
    }
  };

  function renderAnalyticsDashboard() {
    const label = byId("analytics-month-label");
    if (label) {
      const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      label.textContent = `${monthNames[(analyticsMonth - 1) % 12]} ${analyticsYear}`;
    }

    const d = analyticsState || {
      musicHours: "0m", qualifiedPlays: 0, topArtist: "—", topTrack: "—",
      cinemaHours: "0m", watchSessions: 0, uniqueMovies: 0, completedSessions: 0,
      days: [], musicLeaders: [], musicGenres: [], cinemaLeaders: [], cinemaGenres: []
    };

    const kpiGrid = byId("analytics-kpi-grid");
    if (kpiGrid) {
      kpiGrid.innerHTML = `
        <div class="vault-card-3d rounded-2xl p-4 border-l-2" style="border-left-color: #A855F7;">
          <span class="font-mono text-[10px] uppercase text-purple-300">Listening Time</span>
          <div class="font-display text-2xl font-bold text-white mt-1">${escHtml(d.musicHours)}</div>
          <div class="text-[11px] text-zinc-400 mt-0.5">${Number(d.qualifiedPlays || 0)} qualified plays</div>
        </div>
        <div class="vault-card-3d rounded-2xl p-4 border-l-2" style="border-left-color: #C084FC;">
          <span class="font-mono text-[10px] uppercase text-purple-300">Top Artist</span>
          <div class="font-display text-base font-bold text-white mt-1.5 truncate">${escHtml(d.topArtist || "—")}</div>
          <div class="text-[11px] text-zinc-400 mt-0.5 truncate">Peak: ${escHtml(d.topTrack || "—")}</div>
        </div>
        <div class="vault-card-3d rounded-2xl p-4 border-l-2" style="border-left-color: #F43F5E;">
          <span class="font-mono text-[10px] uppercase text-rose-300">Viewing Time</span>
          <div class="font-display text-2xl font-bold text-white mt-1">${escHtml(d.cinemaHours)}</div>
          <div class="text-[11px] text-zinc-400 mt-0.5">${Number(d.watchSessions || 0)} watch sessions</div>
        </div>
        <div class="vault-card-3d rounded-2xl p-4 border-l-2" style="border-left-color: #FB7185;">
          <span class="font-mono text-[10px] uppercase text-rose-300">Completed Films</span>
          <div class="font-display text-2xl font-bold text-white mt-1">${Number(d.completedSessions || 0)} / ${Number(d.uniqueMovies || 0)}</div>
          <div class="text-[11px] text-zinc-400 mt-0.5">Unique titles watched</div>
        </div>
      `;
    }

    const chart = byId("analytics-30day-chart");
    if (chart) {
      const days = d.days || [];
      const maxVal = Math.max(30, ...days.map((x) => Math.max(x.musicMin || 0, x.cinemaMin || 0)));
      chart.innerHTML = days.map((day, idx) => {
        const mH = day.musicMin > 0 ? Math.max(8, Math.round((day.musicMin / maxVal) * 140)) : 2;
        const cH = day.cinemaMin > 0 ? Math.max(8, Math.round((day.cinemaMin / maxVal) * 140)) : 2;
        return `
          <div onmouseenter="updateAnalyticsHover(${day.day}, ${day.musicMin}, ${day.cinemaMin})" class="flex-1 flex items-end justify-center h-full cursor-pointer" style="gap: 2px;">
            <div class="bar-grow-y w-full rounded-t" style="--stagger-idx:${idx}; height:${mH}px; background: rgba(168, 85, 247, 0.85);"></div>
            <div class="bar-grow-y w-full rounded-t" style="--stagger-idx:${idx}; height:${cH}px; background: rgba(244, 63, 94, 0.85);"></div>
          </div>
        `;
      }).join("");
    }

    const renderLeaders = (elId, items, gradClass, textClass, emptyMsg) => {
      const el = byId(elId);
      if (!el) return;
      if (!items || items.length === 0) {
        el.innerHTML = `<div class="text-xs text-zinc-400">${emptyMsg}</div>`;
        return;
      }
      el.innerHTML = items.map((item, idx) => `
        <div class="space-y-1.5">
          <div class="flex justify-between text-xs">
            <div class="truncate"><span class="font-semibold text-white">${escHtml(item.name)}</span> <span class="text-zinc-400">· ${escHtml(item.sub || "")}</span></div>
            <span class="font-mono text-[11px] ${textClass} shrink-0">${escHtml(item.val)}</span>
          </div>
          <div class="w-full h-2 rounded-full bg-white/10 overflow-hidden">
            <div class="bar-grow-x h-full rounded-full ${gradClass}" style="--stagger-idx:${idx}; width:${Math.max(4, item.pct || 0)}%"></div>
          </div>
        </div>
      `).join("");
    };

    renderLeaders("analytics-music-leaders", d.musicLeaders, "grad-purple-pink", "text-purple-300", "No music listening recorded for this month.");
    renderLeaders("analytics-music-genres", d.musicGenres, "grad-purple-pink", "text-purple-300", "No genre distribution yet.");
    renderLeaders("analytics-cinema-leaders", d.cinemaLeaders, "grad-rose", "text-rose-300", "No cinema viewing recorded for this month.");
    renderLeaders("analytics-cinema-genres", d.cinemaGenres, "grad-rose", "text-rose-300", "No cinema genre distribution yet.");

    renderVaultSnapshots();
  }

  window.updateAnalyticsHover = function (day, mMin, cMin) {
    byId("hover-day-label").textContent = `Day ${day} · Local Calendar Telemetry`;
    byId("hover-day-metrics").innerHTML =
      `Music: <strong class="text-purple-300">${mMin} min</strong> · Cinema: <strong class="text-rose-300">${cMin} min</strong>`;
  };

  window.runSqliteIntegrityCheck = function () {
    if (bridge && bridge.verifyDatabase) bridge.verifyDatabase();
  };

  window.createNewVaultSnapshot = function () {
    if (bridge && bridge.createBackup) bridge.createBackup();
  };

  window.restoreVaultSnapshot = function (path) {
    if (bridge && bridge.restoreBackup) bridge.restoreBackup(path);
  };

  function renderVaultSnapshots() {
    const pathLabel = byId("vault-db-path-label");
    if (pathLabel) pathLabel.textContent = vaultState.dbPath || "SQLite Vault · Foreign Keys: ENFORCED";
    const list = byId("vault-snapshots-list");
    if (!list) return;
    const snaps = vaultState.snapshots || [];
    if (snaps.length === 0) {
      list.innerHTML = `<div class="col-span-full text-xs text-zinc-400">No backup snapshots yet. Click "+ Create Snapshot" to create one.</div>`;
      return;
    }
    list.innerHTML = snaps.slice(0, 6).map((s) => `
      <div class="p-3.5 rounded-2xl bg-black/35 border border-white/[0.08] flex flex-col justify-between gap-2.5">
        <div>
          <div class="flex items-center justify-between">
            <span class="font-mono text-[10px] px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300">${escHtml(s.kind || "Snapshot")}</span>
            <span class="font-mono text-[10px] text-zinc-400">${escHtml(s.size || "")}</span>
          </div>
          <div class="font-mono text-xs text-white font-semibold truncate mt-1.5">${escHtml(s.name)}</div>
          <div class="text-[11px] text-zinc-400">${escHtml(s.created_at || "")}</div>
        </div>
        <button onclick="restoreVaultSnapshot(${escJsArg(s.path)})" class="spring-btn w-full py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-zinc-200 font-mono text-[11px]">Restore Snapshot</button>
      </div>
    `).join("");
  }

  /* =========================================================================
     SETTINGS & PREFERENCES
     ========================================================================= */
  function renderSettings() {
    byId("pref-start-page").value = preferencesState.start_page || "Home";
    byId("pref-volume").value = preferencesState.default_volume_percent ?? 80;
    byId("pref-volume-label").textContent = `${byId("pref-volume").value}%`;
    byId("pref-auto-backups").checked = Boolean(preferencesState.automatic_backups_enabled);
    byId("pref-retention").value = preferencesState.backup_retention_count ?? 5;

    const locList = byId("settings-locations-list");
    const mLocs = (locationsState.music || []).map((l) => `<div class="p-2.5 rounded-xl bg-black/30 border border-white/10 flex justify-between"><span>🎵 ${escHtml(l.path)}</span><span class="font-mono text-[10px] text-amber-vault">Music</span></div>`);
    const cLocs = (locationsState.cinema || []).map((l) => `<div class="p-2.5 rounded-xl bg-black/30 border border-white/10 flex justify-between"><span>🎬 ${escHtml(l.path)}</span><span class="font-mono text-[10px] text-violet-vault">Cinema</span></div>`);
    locList.innerHTML = (mLocs.length + cLocs.length) > 0
      ? [...mLocs, ...cLocs].join("")
      : `<div class="text-zinc-400">No media folders configured yet.</div>`;
  }

  window.savePreferences = function () {
    if (!bridge || !bridge.savePreferences) return;
    bridge.savePreferences(
      byId("pref-start-page").value,
      Number(byId("pref-volume").value),
      Boolean(byId("pref-auto-backups").checked),
      Number(byId("pref-retention").value)
    );
  };

  /* =========================================================================
     GLOBAL COMMAND CENTER (Ctrl+K)
     ========================================================================= */
  window.openCommandCenter = function () {
    const modal = byId("command-modal");
    const input = byId("command-input");
    if (!modal || !input) return;
    modal.classList.remove("hidden");
    modal.classList.add("flex");
    input.value = "";
    filterCommands();
    setTimeout(() => input.focus(), 30);
  };

  window.closeCommandCenter = function () {
    const modal = byId("command-modal");
    if (!modal) return;
    modal.classList.add("hidden");
    modal.classList.remove("flex");
  };

  window.filterCommands = function () {
    const q = (byId("command-input")?.value || "").toLowerCase();
    const resultsEl = byId("command-results");
    if (!resultsEl) return;

    const items = [
      { label: "Navigate: Home Dashboard", tag: "Workspace", action: () => switchTab("home") },
      { label: "Navigate: Music Library & Smart Playlists", tag: "Workspace", action: () => switchTab("music") },
      { label: "Navigate: Cinema Vault & SRT Player", tag: "Workspace", action: () => switchTab("cinema") },
      { label: "Navigate: Music Studio (Web Audio)", tag: "Phase 38", action: () => switchTab("studio") },
      { label: "Navigate: Monthly Analytics & SQLite Vault", tag: "Telemetry", action: () => switchTab("analytics") },
      { label: "Navigate: Settings & Media Folders", tag: "Settings", action: () => switchTab("settings") },
      { label: "Action: Create SQLite Vault Snapshot", tag: "Backup", action: () => createNewVaultSnapshot() },
      ...tracks.slice(0, 20).map((t) => ({
        label: `Play Track: ${t.title} — ${t.artist}`,
        tag: t.codec || "AUDIO",
        action: () => playTrackById(t.id)
      })),
      ...movies.slice(0, 20).map((m) => ({
        label: `Watch Movie: ${m.title} (${m.year || "—"})`,
        tag: m.genre || "Film",
        action: () => playMovieNow(m.id)
      }))
    ].filter((item) => item.label.toLowerCase().includes(q) || item.tag.toLowerCase().includes(q));

    window._cmdActions = items;
    resultsEl.innerHTML = items.slice(0, 12).map((item, idx) => `
      <button onclick="executeCommandItem(${idx})" class="w-full text-left px-3.5 py-2.5 rounded-xl hover:bg-white/10 flex items-center justify-between gap-2 text-xs text-zinc-200">
        <span class="truncate">${escHtml(item.label)}</span>
        <span class="font-mono text-[10px] px-2 py-0.5 rounded bg-white/10 text-amber-300 shrink-0">${escHtml(item.tag)}</span>
      </button>
    `).join("");
  };

  window.executeCommandItem = function (idx) {
    const item = window._cmdActions?.[idx];
    closeCommandCenter();
    if (item && item.action) item.action();
  };

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCommandCenter();
    } else if (e.key === "Escape") {
      closeCommandCenter();
      closeClapModal();
    }
  });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".spring-btn");
    if (!btn) return;
    const rect = btn.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height);
    const ripple = document.createElement("span");
    ripple.className = "spring-ripple";
    ripple.style.width = `${size}px`;
    ripple.style.height = `${size}px`;
    ripple.style.left = `${e.clientX - rect.left - size / 2}px`;
    ripple.style.top = `${e.clientY - rect.top - size / 2}px`;
    btn.appendChild(ripple);
    setTimeout(() => ripple.remove(), 620);
  });

  /* =========================================================================
     PYTHON -> JAVASCRIPT PUBLIC API
     ========================================================================= */
  window.meloreelApp = Object.freeze({
    setHomeData(data) {
      homeData = data;
      renderHomeDashboard();
    },
    setTracks(list) {
      tracks = Array.isArray(list) ? list : [];
      renderMusicGenres();
      renderSmartRules();
      renderMusicTracks();
    },
    setMovies(list, cols) {
      movies = Array.isArray(list) ? list : [];
      if (Array.isArray(cols)) collections = cols;
      renderCinemaGrid();
    },
    setPlaybackState(state) {
      playbackState = { ...playbackState, ...(state || {}) };
      updateTransportUI();
      renderHomeDashboard();
      renderMusicTracks();
    },
    setAnalyticsData(data) {
      analyticsState = data;
      renderAnalyticsDashboard();
    },
    setVaultState(state) {
      vaultState = { ...vaultState, ...(state || {}) };
      renderVaultSnapshots();
    },
    setIntegrityResult(ok, message) {
      const banner = byId("sqlite-check-banner");
      const status = byId("sqlite-check-status");
      if (banner && status) {
        banner.classList.remove("hidden");
        status.textContent = String(message || (ok ? "PRAGMA integrity_check: ok" : "Integrity check failed"));
      }
      showToast(ok ? "SQLite integrity & foreign_key_check passed" : "SQLite integrity check reported issues");
    },
    setPreferences(prefs) {
      preferencesState = { ...preferencesState, ...(prefs || {}) };
      renderSettings();
    },
    setLocations(locs) {
      locationsState = { ...locationsState, ...(locs || {}) };
      renderSettings();
      renderHomeDashboard();
    },
    setSubtitlePrefs(prefs) {
      if (!prefs) return;
      if (prefs.font_size_px) {
        byId("sub-size-slider").value = prefs.font_size_px;
        byId("sub-size-label").textContent = `${prefs.font_size_px}px`;
        byId("srt-preview-text").style.fontSize = `${prefs.font_size_px}px`;
      }
      if (prefs.background_opacity_percent !== undefined) {
        byId("sub-opacity-slider").value = prefs.background_opacity_percent;
        byId("sub-opacity-label").textContent = `${prefs.background_opacity_percent}%`;
        byId("srt-preview-text").style.backgroundColor = `rgba(0, 0, 0, ${(prefs.background_opacity_percent / 100).toFixed(2)})`;
      }
      if (prefs.text_color) {
        subColor = prefs.text_color;
        byId("srt-preview-text").style.color = prefs.text_color;
      }
    },
    setAudioOwner(owner) {
      updateAudioOwnershipBadge(owner);
    },
    navigateTo(pageName) {
      switchTab(pageName, false);
    },
    pauseStudio() {
      if (isStudioPlaying) stopStudioPlayback(false);
    },
    shutdownStudio() {
      stopStudioPlayback(false);
      clearStudioLocalAudition(false);
      if (audioCtx) {
        try { audioCtx.close(); } catch (_) {}
        audioCtx = null;
      }
    },
    showToast(msg, timeoutMs) {
      showToast(msg, timeoutMs);
    },
    openCommandPalette() {
      openCommandCenter();
    }
  });

  function connectBridge() {
    if (!window.qt || typeof QWebChannel === "undefined") return;
    new QWebChannel(qt.webChannelTransport, (channel) => {
      bridge = channel.objects.meloreelVaultBridge;
      document.documentElement.dataset.bridgeReady = "true";
      if (bridge && bridge.requestInitialState) {
        bridge.requestInitialState();
      }
    });
  }

  window.addEventListener("DOMContentLoaded", () => {
    renderStudioPatches();
    renderSmartRules();
    updateTransportUI();
    updateNavActivePill();
    attach3DTiltHandlers();
    connectBridge();
  });
})();
