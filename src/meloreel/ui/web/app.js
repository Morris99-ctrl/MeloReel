/* MeloReel Velvet Vault — Offline QtWebEngine Application Controller */
(function () {
  "use strict";

  const GRADIENTS = [
    "linear-gradient(135deg, #ff6b4a, #8b5cf6)",
    "linear-gradient(135deg, #38bdf8, #6366f1)",
    "linear-gradient(135deg, #ffb347, #ff6b4a)",
    "linear-gradient(135deg, #34d399, #38bdf8)",
    "linear-gradient(135deg, #f472b6, #8b5cf6)",
    "linear-gradient(135deg, #a78bfa, #38bdf8)"
  ];

  const state = {
    activeWorkspace: "Home",
    sidebarCollapsed: false,
    audioOwner: "Idle",
    tracks: [],
    movies: [],
    collections: [],
    playback: {
      trackId: null,
      title: "Ready to Play",
      subtitle: "Select a track from Music or Home",
      codec: "",
      isPlaying: false,
      positionMs: 0,
      durationMs: 0,
      queueCount: 0,
      shuffle: false,
      repeatMode: "off",
      gradientIdx: 0
    },
    analytics: null,
    vault: null,
    preferences: null,
    locations: { music: [], cinema: [] },
    subtitlePrefs: null
  };

  let bridge = null;
  let toastTimer = null;

  // Web Audio Studio Engine
  const studioAudio = {
    ctx: null,
    masterGain: null,
    lowFilter: null,
    midFilter: null,
    highFilter: null,
    analyser: null,
    activeVoices: new Map(),
    rafId: null,
    waveform: "sawtooth"
  };

  function el(id) {
    return document.getElementById(id);
  }

  function escapeHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMs(ms) {
    const totalSec = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
    const m = Math.floor(totalSec / 60);
    const s = totalSec % 60;
    return m + ":" + (s < 10 ? "0" + s : s);
  }

  function callBridge(method, ...args) {
    if (bridge && typeof bridge[method] === "function") {
      try {
        return bridge[method](...args);
      } catch (_err) {
        return undefined;
      }
    }
    return undefined;
  }

  function showToast(message, timeoutMs) {
    const toast = el("vault-toast");
    const msgEl = el("vault-toast-msg");
    if (!toast || !msgEl) return;
    msgEl.textContent = String(message || "");
    toast.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toast.classList.add("hidden");
    }, Number(timeoutMs) || 3200);
  }

  function setAudioOwner(owner) {
    state.audioOwner = owner || "Idle";
    const label = el("audio-owner-label");
    const dot = el("audio-owner-dot");
    if (label) label.textContent = state.audioOwner;
    if (dot) {
      const colorMap = {
        Idle: "#34d399",
        Music: "#ff6b4a",
        Studio: "#ffb347",
        Cinema: "#8b5cf6"
      };
      const c = colorMap[state.audioOwner] || "#34d399";
      dot.style.background = c;
      dot.style.boxShadow = "0 0 10px " + c;
    }
  }

  function navigateTo(pageName, notifyBridge) {
    const normalized = String(pageName || "Home");
    const tabKey = normalized.toLowerCase();
    const targetView = el("view-" + tabKey);
    if (!targetView) return;

    state.activeWorkspace = normalized;
    document.querySelectorAll(".workspace-view").forEach(function (v) {
      v.classList.toggle("active", v === targetView);
    });
    document.querySelectorAll(".nav-item").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.tab === tabKey);
    });

    const heading = el("workspace-heading");
    if (heading) heading.textContent = normalized;

    if (normalized === "Analytics" && state.analytics) {
      renderAnalyticsChart(state.analytics.days || []);
    }
    if (normalized === "Studio") {
      ensureStudioScopeLoop();
    }
    if (notifyBridge !== false) {
      callBridge("onWorkspaceChanged", normalized);
    }
  }

  function toggleSidebar() {
    state.sidebarCollapsed = !state.sidebarCollapsed;
    const shell = el("vault-shell");
    if (shell) shell.classList.toggle("sidebar-collapsed", state.sidebarCollapsed);
    callBridge("setSidebarCollapsed", state.sidebarCollapsed);
  }

  function setHomeData(data) {
    const d = data || {};
    const s = d.summary || {};
    if (el("stat-tracks")) el("stat-tracks").textContent = s.tracks ?? 0;
    if (el("stat-artists")) el("stat-artists").textContent = s.artists ?? 0;
    if (el("stat-albums")) el("stat-albums").textContent = s.albums ?? 0;
    if (el("stat-movies")) el("stat-movies").textContent = s.movies ?? 0;
    if (el("stat-playlists")) el("stat-playlists").textContent = s.playlists ?? 0;

    const cwEl = el("home-continue-list");
    if (cwEl) {
      const items = d.continue_watching || [];
      cwEl.innerHTML = items.length
        ? items
            .map(function (m, idx) {
              const pct = Math.max(0, Math.min(100, Number(m.progress_percent) || 0));
              return (
                '<div class="glass-row" data-play-movie="' +
                escapeHtml(m.id) +
                '">' +
                '<div class="row-main">' +
                '<div class="art-thumb" style="background:' +
                GRADIENTS[idx % GRADIENTS.length] +
                '">' +
                escapeHtml((m.title || "M").slice(0, 2).toUpperCase()) +
                "</div>" +
                '<div style="min-width:0;flex:1;">' +
                '<div class="row-title">' +
                escapeHtml(m.title) +
                " (" +
                escapeHtml(m.year || "—") +
                ")</div>" +
                '<div class="row-sub">' +
                escapeHtml(m.progress_label || pct + "%") +
                " · " +
                escapeHtml(m.remaining_label || "") +
                "</div>" +
                '<div class="progress-track" style="margin-top:5px;"><div class="progress-fill" style="width:' +
                pct +
                '%;"></div></div>' +
                "</div></div>" +
                '<span class="kbd-chip">Resume</span></div>'
              );
            })
            .join("")
        : '<div class="text-muted" style="font-size:13px;">No movies in progress yet.</div>';
    }

    const rlEl = el("home-recent-listening");
    if (rlEl) {
      const items = d.recent_listening || [];
      rlEl.innerHTML = items.length
        ? items
            .map(function (t, idx) {
              return (
                '<div class="glass-row" data-play-track="' +
                escapeHtml(t.track_id) +
                '">' +
                '<div class="row-main">' +
                '<div class="art-thumb" style="background:' +
                GRADIENTS[(idx + 1) % GRADIENTS.length] +
                '">♪</div>' +
                '<div style="min-width:0;">' +
                '<div class="row-title">' +
                escapeHtml(t.title) +
                "</div>" +
                '<div class="row-sub">' +
                escapeHtml(t.artist) +
                " · " +
                escapeHtml(t.played_at || "") +
                "</div></div></div>" +
                '<span class="kbd-chip">Play</span></div>'
              );
            })
            .join("")
        : '<div class="text-muted" style="font-size:13px;">No recent listening sessions.</div>';
    }

    const rtEl = el("home-recent-tracks");
    if (rtEl) {
      const items = d.recent_tracks || [];
      rtEl.innerHTML = items.length
        ? items
            .map(function (t) {
              return (
                '<div class="glass-row" data-play-track="' +
                escapeHtml(t.id) +
                '">' +
                '<div style="min-width:0;"><div class="row-title">' +
                escapeHtml(t.title) +
                '</div><div class="row-sub">' +
                escapeHtml(t.artist) +
                " — " +
                escapeHtml(t.album) +
                "</div></div>" +
                '<span class="text-muted mono" style="font-size:11px;">' +
                escapeHtml(t.added_at || "") +
                "</span></div>"
              );
            })
            .join("")
        : '<div class="text-muted" style="font-size:13px;">No recently added tracks.</div>';
    }

    const rmEl = el("home-recent-movies");
    if (rmEl) {
      const items = d.recent_movies || [];
      rmEl.innerHTML = items.length
        ? items
            .map(function (m) {
              return (
                '<div class="glass-row" data-play-movie="' +
                escapeHtml(m.id) +
                '">' +
                '<div style="min-width:0;"><div class="row-title">' +
                escapeHtml(m.title) +
                '</div><div class="row-sub">' +
                escapeHtml(m.year || "") +
                "</div></div>" +
                '<span class="text-muted mono" style="font-size:11px;">' +
                escapeHtml(m.added_at || "") +
                "</span></div>"
              );
            })
            .join("")
        : '<div class="text-muted" style="font-size:13px;">No recently added movies.</div>';
    }
  }

  function renderTracks() {
    const tbody = el("music-track-tbody");
    if (!tbody) return;
    const query = (el("music-search-input")?.value || "").trim().toLowerCase();
    const genre = el("music-genre-filter")?.value || "";

    const filtered = state.tracks.filter(function (t) {
      const matchesGenre = !genre || String(t.genre || "") === genre;
      if (!matchesGenre) return false;
      if (!query) return true;
      return (
        String(t.title || "").toLowerCase().includes(query) ||
        String(t.artist || "").toLowerCase().includes(query) ||
        String(t.album || "").toLowerCase().includes(query)
      );
    });

    tbody.innerHTML = filtered
      .map(function (t, idx) {
        const isPlaying = state.playback.trackId === t.id;
        return (
          '<tr class="track-row' +
          (isPlaying ? " playing" : "") +
          '" data-track-id="' +
          escapeHtml(t.id) +
          '">' +
          '<td class="mono text-muted">' +
          (idx + 1) +
          "</td>" +
          '<td style="font-weight:600;">' +
          escapeHtml(t.title) +
          "</td>" +
          '<td class="text-muted">' +
          escapeHtml(t.artist) +
          "</td>" +
          '<td class="text-muted">' +
          escapeHtml(t.album) +
          "</td>" +
          "<td>" +
          escapeHtml(t.genre || "—") +
          "</td>" +
          '<td><span class="codec-pill">' +
          escapeHtml(t.codec || "audio") +
          "</span></td>" +
          '<td class="mono text-muted">' +
          escapeHtml(t.duration || "0:00") +
          "</td>" +
          '<td class="mono">' +
          escapeHtml(t.plays ?? 0) +
          "</td>" +
          '<td><button class="icon-btn" data-classify-track="' +
          escapeHtml(t.id) +
          '" type="button" title="Auto-Classify Genre">✦</button></td>' +
          "</tr>"
        );
      })
      .join("");
  }

  function setTracks(tracks) {
    state.tracks = Array.isArray(tracks) ? tracks : [];
    const genreSelect = el("music-genre-filter");
    if (genreSelect) {
      const current = genreSelect.value;
      const genres = Array.from(
        new Set(
          state.tracks
            .map(function (t) {
              return t.genre;
            })
            .filter(Boolean)
        )
      ).sort();
      genreSelect.innerHTML =
        '<option value="">All Genres</option>' +
        genres
          .map(function (g) {
            return '<option value="' + escapeHtml(g) + '">' + escapeHtml(g) + "</option>";
          })
          .join("");
      genreSelect.value = current;
    }
    renderTracks();
  }

  function renderMovies() {
    const grid = el("cinema-grid");
    if (!grid) return;
    const query = (el("cinema-search-input")?.value || "").trim().toLowerCase();
    const filter = el("cinema-filter-select")?.value || "all";

    const filtered = state.movies.filter(function (m) {
      if (filter === "watchlist" && !m.watchlist) return false;
      if (filter === "watched" && !m.watched) return false;
      if (filter === "in-progress" && !(Number(m.progress) > 0 && !m.watched)) return false;
      if (!query) return true;
      return (
        String(m.title || "").toLowerCase().includes(query) ||
        String(m.genre || "").toLowerCase().includes(query)
      );
    });

    grid.innerHTML = filtered
      .map(function (m, idx) {
        const pct = Math.max(0, Math.min(100, Number(m.progress) || 0));
        return (
          '<article class="movie-flip-card" data-movie-card="' +
          escapeHtml(m.id) +
          '">' +
          '<div class="movie-flip-inner">' +
          '<div class="movie-face movie-front">' +
          '<div class="poster-art" style="background:' +
          GRADIENTS[(idx + 2) % GRADIENTS.length] +
          '">' +
          '<div class="poster-badges">' +
          '<span class="rating-pill">★ ' +
          escapeHtml(m.rating ?? "—") +
          "</span>" +
          '<button class="icon-btn" data-flip-movie="' +
          escapeHtml(m.id) +
          '" type="button" title="Flip for NFO">i</button>' +
          "</div>" +
          '<div style="font-size:22px;font-weight:800;letter-spacing:-0.02em;text-shadow:0 4px 16px rgba(0,0,0,0.65);">' +
          escapeHtml(m.title) +
          "</div>" +
          "</div>" +
          '<div class="poster-footer">' +
          '<div class="row-sub">' +
          escapeHtml(m.year || "—") +
          " · " +
          escapeHtml(m.runtime || "—") +
          " · " +
          escapeHtml(m.genre || "Cinema") +
          "</div>" +
          '<div class="progress-track"><div class="progress-fill" style="width:' +
          pct +
          '%;"></div></div>' +
          '<div class="movie-actions-row">' +
          '<button class="btn-glass btn-violet-3d" style="padding:6px 12px;font-size:12px;" data-play-movie="' +
          escapeHtml(m.id) +
          '" type="button">' +
          (pct > 0 && !m.watched ? "Resume" : "Watch") +
          "</button>" +
          '<button class="icon-btn" data-watchlist-movie="' +
          escapeHtml(m.id) +
          '" type="button" title="Toggle Watchlist">' +
          (m.watchlist ? "♥" : "♡") +
          "</button></div></div></div>" +
          '<div class="movie-face movie-back">' +
          '<div><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">' +
          '<h4 style="font-size:15px;font-weight:700;">' +
          escapeHtml(m.title) +
          "</h4>" +
          '<button class="icon-btn" data-flip-movie="' +
          escapeHtml(m.id) +
          '" type="button" title="Flip Back">↩</button>' +
          "</div>" +
          '<p class="text-muted" style="font-size:12.5px;line-height:1.55;">' +
          escapeHtml(m.synopsis || "No synopsis available in local NFO metadata.") +
          "</p></div>" +
          '<div class="movie-actions-row">' +
          '<span class="mono text-muted" style="font-size:11px;">' +
          escapeHtml(m.runtime || "") +
          "</span>" +
          '<button class="btn-glass btn-violet-3d" style="padding:6px 12px;font-size:12px;" data-play-movie="' +
          escapeHtml(m.id) +
          '" type="button">Play Movie</button>' +
          "</div></div></div></article>"
        );
      })
      .join("");
  }

  function setMovies(movies, collections) {
    state.movies = Array.isArray(movies) ? movies : [];
    state.collections = Array.isArray(collections) ? collections : [];

    const colRow = el("cinema-collections-row");
    if (colRow) {
      colRow.innerHTML = state.collections
        .map(function (c) {
          return (
            '<span class="workspace-badge" title="' +
            escapeHtml(c.description || "") +
            '">' +
            escapeHtml(c.name) +
            " (" +
            escapeHtml(c.movie_count ?? 0) +
            ")</span>"
          );
        })
        .join("");
    }
    renderMovies();
  }

  function setPlaybackState(pb) {
    state.playback = Object.assign({}, state.playback, pb || {});
    const p = state.playback;

    if (el("transport-title")) el("transport-title").textContent = p.title || "Ready to Play";
    if (el("transport-subtitle")) el("transport-subtitle").textContent = p.subtitle || "";
    const codecEl = el("transport-codec");
    if (codecEl) {
      if (p.codec) {
        codecEl.textContent = p.codec;
        codecEl.classList.remove("hidden");
      } else {
        codecEl.classList.add("hidden");
      }
    }

    if (el("transport-elapsed")) el("transport-elapsed").textContent = formatMs(p.positionMs);
    if (el("transport-duration")) el("transport-duration").textContent = formatMs(p.durationMs);
    if (el("transport-queue-pill")) el("transport-queue-pill").textContent = "Queue: " + (p.queueCount ?? 0);

    const seek = el("transport-seek");
    if (seek && Number(p.durationMs) > 0) {
      seek.value = Math.round((Number(p.positionMs) / Number(p.durationMs)) * 1000);
    }

    const playIcon = el("icon-play");
    const pauseIcon = el("icon-pause");
    if (playIcon && pauseIcon) {
      playIcon.classList.toggle("hidden", !!p.isPlaying);
      pauseIcon.classList.toggle("hidden", !p.isPlaying);
    }

    const tDisc = el("transport-disc");
    const hDisc = el("home-vinyl-disc");
    if (tDisc) tDisc.classList.toggle("spinning", !!p.isPlaying);
    if (hDisc) hDisc.classList.toggle("spinning", !!p.isPlaying);

    const grad = GRADIENTS[(Number(p.gradientIdx) || 0) % GRADIENTS.length];
    if (tDisc) tDisc.style.background = grad;

    const shuffleBtn = el("btn-shuffle");
    if (shuffleBtn) shuffleBtn.style.color = p.shuffle ? "var(--accent-coral)" : "";
    const repeatBtn = el("btn-repeat");
    if (repeatBtn) repeatBtn.style.color = p.repeatMode && p.repeatMode !== "off" ? "var(--accent-cyan)" : "";

    renderTracks();
  }

  function renderAnalyticsChart(days) {
    const canvas = el("analytics-canvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, Math.floor(rect.width));
    const h = Math.max(150, Math.floor(rect.height));
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, w, h);

    const list = Array.isArray(days) ? days : [];
    if (!list.length) return;

    const maxVal = Math.max(
      30,
      ...list.map(function (d) {
        return Math.max(Number(d.musicMin) || 0, Number(d.cinemaMin) || 0);
      })
    );

    const padX = 24;
    const padY = 20;
    const usableW = w - padX * 2;
    const usableH = h - padY * 2;
    const slotW = usableW / list.length;

    list.forEach(function (d, i) {
      const x = padX + i * slotW;
      const barW = Math.max(4, slotW * 0.32);
      const mH = ((Number(d.musicMin) || 0) / maxVal) * usableH;
      const cH = ((Number(d.cinemaMin) || 0) / maxVal) * usableH;

      ctx.fillStyle = "rgba(255, 107, 74, 0.85)";
      ctx.fillRect(x, h - padY - mH, barW, mH);

      ctx.fillStyle = "rgba(139, 92, 246, 0.85)";
      ctx.fillRect(x + barW + 2, h - padY - cH, barW, cH);
    });
  }

  function setAnalyticsData(data) {
    state.analytics = data || {};
    const d = state.analytics;
    if (el("an-music-hours")) el("an-music-hours").textContent = (d.musicHours ?? 0) + "h";
    if (el("an-qualified-plays")) el("an-qualified-plays").textContent = d.qualifiedPlays ?? 0;
    if (el("an-cinema-hours")) el("an-cinema-hours").textContent = (d.cinemaHours ?? 0) + "h";
    if (el("an-watch-sessions")) el("an-watch-sessions").textContent = d.watchSessions ?? 0;
    if (el("an-top-artist")) el("an-top-artist").textContent = d.topArtist || "—";

    const ml = el("an-music-leaders");
    if (ml) {
      ml.innerHTML = (d.musicLeaders || [])
        .map(function (item) {
          return (
            '<div class="glass-row" style="cursor:default;">' +
            '<div><div class="row-title">' +
            escapeHtml(item.name) +
            '</div><div class="row-sub">' +
            escapeHtml(item.sub) +
            "</div></div>" +
            '<span class="mono text-coral">' +
            escapeHtml(item.val) +
            "</span></div>"
          );
        })
        .join("");
    }

    const cl = el("an-cinema-leaders");
    if (cl) {
      cl.innerHTML = (d.cinemaLeaders || [])
        .map(function (item) {
          return (
            '<div class="glass-row" style="cursor:default;">' +
            '<div><div class="row-title">' +
            escapeHtml(item.name) +
            '</div><div class="row-sub">' +
            escapeHtml(item.sub) +
            "</div></div>" +
            '<span class="mono text-violet">' +
            escapeHtml(item.val) +
            "</span></div>"
          );
        })
        .join("");
    }

    renderAnalyticsChart(d.days || []);
  }

  function setVaultState(vs) {
    state.vault = vs || {};
    if (el("vault-db-path")) el("vault-db-path").textContent = state.vault.dbPath || "—";
    const list = el("vault-snapshots-list");
    if (list) {
      const snaps = state.vault.snapshots || [];
      list.innerHTML = snaps.length
        ? snaps
            .map(function (s) {
              return (
                '<div class="glass-row">' +
                '<div style="min-width:0;"><div class="row-title">' +
                escapeHtml(s.name) +
                '</div><div class="row-sub">' +
                escapeHtml(s.kind) +
                " · " +
                escapeHtml(s.size) +
                " · " +
                escapeHtml(s.created_at) +
                "</div></div>" +
                '<button class="btn-glass" data-restore-backup="' +
                escapeHtml(s.path) +
                '" type="button">Restore</button></div>'
              );
            })
            .join("")
        : '<div class="text-muted" style="font-size:13px;">No snapshots created yet.</div>';
    }
  }

  function setIntegrityResult(ok, message) {
    const status = el("vault-integrity-status");
    if (!status) return;
    status.textContent = message || (ok ? "Integrity verified." : "Integrity check failed.");
    status.className = ok ? "text-emerald" : "text-coral";
  }

  function setPreferences(prefs) {
    state.preferences = prefs || {};
    if (el("pref-start-page") && prefs.start_page) el("pref-start-page").value = prefs.start_page;
    if (el("pref-volume") && prefs.default_volume_percent != null) el("pref-volume").value = prefs.default_volume_percent;
    if (el("pref-auto-backups")) el("pref-auto-backups").checked = !!prefs.automatic_backups_enabled;
    if (el("pref-retention") && prefs.backup_retention_count != null) el("pref-retention").value = prefs.backup_retention_count;
  }

  function setLocations(locs) {
    state.locations = locs || { music: [], cinema: [] };
    const list = el("settings-locations-list");
    if (!list) return;
    const all = [
      ...(state.locations.music || []).map(function (l) {
        return { kind: "Music", path: l.path };
      }),
      ...(state.locations.cinema || []).map(function (l) {
        return { kind: "Cinema", path: l.path };
      })
    ];
    list.innerHTML = all.length
      ? all
          .map(function (l) {
            return (
              '<div class="glass-row" style="cursor:default;">' +
              '<span class="row-title mono" style="font-size:12px;">' +
              escapeHtml(l.path) +
              "</span>" +
              '<span class="workspace-badge">' +
              escapeHtml(l.kind) +
              "</span></div>"
            );
          })
          .join("")
      : '<div class="text-muted" style="font-size:13px;">No library folders added yet.</div>';
  }

  function setSubtitlePrefs(prefs) {
    state.subtitlePrefs = prefs || {};
    if (el("sub-size") && prefs.font_size_px != null) el("sub-size").value = prefs.font_size_px;
    if (el("sub-opacity") && prefs.background_opacity_percent != null) el("sub-opacity").value = prefs.background_opacity_percent;
    if (el("sub-align") && prefs.position) el("sub-align").value = prefs.position;
    if (el("sub-color") && prefs.text_color) el("sub-color").value = prefs.text_color;
  }

  // Command Center
  function openCommandPalette() {
    const modal = el("command-modal");
    const input = el("command-input");
    if (!modal) return;
    modal.classList.remove("hidden");
    renderCommandResults("");
    if (input) {
      input.value = "";
      input.focus();
    }
  }

  function closeCommandPalette() {
    const modal = el("command-modal");
    if (modal) modal.classList.add("hidden");
  }

  function renderCommandResults(query) {
    const container = el("command-results");
    if (!container) return;
    const q = String(query || "").trim().toLowerCase();
    const commands = [
      { label: "Go to Home", sub: "Workspace", run: function () { navigateTo("Home"); } },
      { label: "Go to Music", sub: "Workspace", run: function () { navigateTo("Music"); } },
      { label: "Go to Cinema", sub: "Workspace", run: function () { navigateTo("Cinema"); } },
      { label: "Go to Studio", sub: "Workspace", run: function () { navigateTo("Studio"); } },
      { label: "Go to Analytics", sub: "Workspace", run: function () { navigateTo("Analytics"); } },
      { label: "Go to Settings", sub: "Workspace", run: function () { navigateTo("Settings"); } },
      ...state.tracks.slice(0, 6).map(function (t) {
        return {
          label: "Play Track: " + t.title,
          sub: t.artist + " · " + t.album,
          run: function () { callBridge("playTrack", Number(t.id)); }
        };
      }),
      ...state.movies.slice(0, 6).map(function (m) {
        return {
          label: "Watch Movie: " + m.title,
          sub: (m.year || "") + " · " + (m.genre || "Cinema"),
          run: function () { callBridge("playMovie", Number(m.id)); }
        };
      })
    ].filter(function (c) {
      return !q || c.label.toLowerCase().includes(q) || c.sub.toLowerCase().includes(q);
    });

    container.innerHTML = commands
      .map(function (c, idx) {
        return (
          '<div class="glass-row" data-cmd-idx="' +
          idx +
          '">' +
          '<div><div class="row-title">' +
          escapeHtml(c.label) +
          '</div><div class="row-sub">' +
          escapeHtml(c.sub) +
          "</div></div>" +
          '<span class="kbd-chip">↵</span></div>'
        );
      })
      .join("");

    container._commands = commands;
  }

  // Web Audio Studio Synth
  function initStudioAudio() {
    if (studioAudio.ctx) return true;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return false;
    const ctx = new AudioCtx();
    const low = ctx.createBiquadFilter();
    low.type = "lowshelf";
    low.frequency.value = 180;
    const mid = ctx.createBiquadFilter();
    mid.type = "peaking";
    mid.frequency.value = 1100;
    const high = ctx.createBiquadFilter();
    high.type = "highshelf";
    high.frequency.value = 4200;
    const gain = ctx.createGain();
    gain.gain.value = 0.45;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;

    low.connect(mid);
    mid.connect(high);
    high.connect(gain);
    gain.connect(analyser);
    analyser.connect(ctx.destination);

    studioAudio.ctx = ctx;
    studioAudio.lowFilter = low;
    studioAudio.midFilter = mid;
    studioAudio.highFilter = high;
    studioAudio.masterGain = gain;
    studioAudio.analyser = analyser;
    return true;
  }

  function playStudioNote(freq, noteId) {
    if (!initStudioAudio()) return;
    if (studioAudio.ctx.state === "suspended") {
      studioAudio.ctx.resume();
    }
    if (studioAudio.activeVoices.has(noteId)) return;

    const osc = studioAudio.ctx.createOscillator();
    const env = studioAudio.ctx.createGain();
    osc.type = studioAudio.waveform;
    osc.frequency.setValueAtTime(freq, studioAudio.ctx.currentTime);
    env.gain.setValueAtTime(0.001, studioAudio.ctx.currentTime);
    env.gain.exponentialRampToValueAtTime(0.32, studioAudio.ctx.currentTime + 0.02);

    osc.connect(env);
    env.connect(studioAudio.lowFilter);
    osc.start();

    studioAudio.activeVoices.set(noteId, { osc: osc, env: env });
    if (el("studio-freq-readout")) el("studio-freq-readout").textContent = Math.round(freq) + " Hz";
    callBridge("studioPlaybackStarted");
    ensureStudioScopeLoop();
  }

  function stopStudioNote(noteId) {
    const voice = studioAudio.activeVoices.get(noteId);
    if (!voice || !studioAudio.ctx) return;
    const now = studioAudio.ctx.currentTime;
    voice.env.gain.cancelScheduledValues(now);
    voice.env.gain.setValueAtTime(Math.max(0.001, voice.env.gain.value), now);
    voice.env.gain.exponentialRampToValueAtTime(0.0001, now + 0.14);
    voice.osc.stop(now + 0.15);
    studioAudio.activeVoices.delete(noteId);
    if (studioAudio.activeVoices.size === 0) {
      callBridge("studioPlaybackStopped");
    }
  }

  function pauseStudio() {
    Array.from(studioAudio.activeVoices.keys()).forEach(stopStudioNote);
  }

  function shutdownStudio() {
    pauseStudio();
    if (studioAudio.ctx) {
      studioAudio.ctx.close().catch(function () {});
      studioAudio.ctx = null;
    }
  }

  function ensureStudioScopeLoop() {
    if (studioAudio.rafId) return;
    const canvas = el("studio-scope");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");

    function draw() {
      if (state.activeWorkspace !== "Studio") {
        studioAudio.rafId = null;
        return;
      }
      const rect = canvas.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        canvas.width = Math.floor(rect.width);
        canvas.height = Math.floor(rect.height);
      }
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      ctx.strokeStyle = "rgba(255, 179, 71, 0.9)";
      ctx.lineWidth = 2.2;
      ctx.beginPath();

      if (studioAudio.analyser) {
        const buf = new Uint8Array(studioAudio.analyser.frequencyBinCount);
        studioAudio.analyser.getByteTimeDomainData(buf);
        for (let i = 0; i < buf.length; i++) {
          const x = (i / (buf.length - 1)) * w;
          const y = (buf[i] / 255) * h;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
      } else {
        ctx.moveTo(0, h / 2);
        ctx.lineTo(w, h / 2);
      }
      ctx.stroke();
      studioAudio.rafId = requestAnimationFrame(draw);
    }

    studioAudio.rafId = requestAnimationFrame(draw);
  }

  function buildPianoDeck() {
    const deck = el("studio-piano-deck");
    if (!deck) return;
    const notes = [
      { name: "C4", key: "A", freq: 261.63, sharp: false },
      { name: "C#4", key: "W", freq: 277.18, sharp: true },
      { name: "D4", key: "S", freq: 293.66, sharp: false },
      { name: "D#4", key: "E", freq: 311.13, sharp: true },
      { name: "E4", key: "D", freq: 329.63, sharp: false },
      { name: "F4", key: "F", freq: 349.23, sharp: false },
      { name: "F#4", key: "T", freq: 369.99, sharp: true },
      { name: "G4", key: "G", freq: 392.0, sharp: false },
      { name: "G#4", key: "Y", freq: 415.3, sharp: true },
      { name: "A4", key: "H", freq: 440.0, sharp: false },
      { name: "A#4", key: "U", freq: 466.16, sharp: true },
      { name: "B4", key: "J", freq: 493.88, sharp: false },
      { name: "C5", key: "K", freq: 523.25, sharp: false }
    ];

    deck.innerHTML = notes
      .map(function (n) {
        return (
          '<button class="piano-key' +
          (n.sharp ? " sharp" : "") +
          '" data-freq="' +
          n.freq +
          '" data-note="' +
          n.name +
          '" data-kbd="' +
          n.key +
          '" type="button">' +
          "<span>" +
          n.name +
          '</span><span class="mono" style="opacity:0.6;font-size:10px;">' +
          n.key +
          "</span></button>"
        );
      })
      .join("");

    deck.querySelectorAll(".piano-key").forEach(function (btn) {
      const freq = Number(btn.dataset.freq);
      const note = btn.dataset.note;
      btn.addEventListener("pointerdown", function () {
        btn.classList.add("active");
        playStudioNote(freq, note);
      });
      ["pointerup", "pointerleave", "pointercancel"].forEach(function (ev) {
        btn.addEventListener(ev, function () {
          btn.classList.remove("active");
          stopStudioNote(note);
        });
      });
    });

    window.addEventListener("keydown", function (e) {
      if (e.repeat) return;
      if (e.ctrlKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openCommandPalette();
        return;
      }
      if (e.key === "Escape") {
        if (cinemaPlayer.open) { if (cinemaPlayer.fullscreen) setCinemaFullscreen(false); else closeCinemaPlayer(); return; }
        closeCommandPalette();
        return;
      }
      if (cinemaPlayer.open && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setCinemaFullscreen(!cinemaPlayer.fullscreen);
        return;
      }
      if (state.activeWorkspace !== "Studio") return;
      const keyChar = e.key.toUpperCase();
      const match = deck.querySelector('.piano-key[data-kbd="' + keyChar + '"]');
      if (match) {
        match.classList.add("active");
        playStudioNote(Number(match.dataset.freq), match.dataset.note);
      }
    });

    window.addEventListener("keyup", function (e) {
      if (state.activeWorkspace !== "Studio") return;
      const keyChar = e.key.toUpperCase();
      const match = deck.querySelector('.piano-key[data-kbd="' + keyChar + '"]');
      if (match) {
        match.classList.remove("active");
        stopStudioNote(match.dataset.note);
      }
    });
  }

  function init3DTiltCards() {
    document.querySelectorAll('[data-tilt="true"]').forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        const rect = card.getBoundingClientRect();
        const px = (e.clientX - rect.left) / rect.width;
        const py = (e.clientY - rect.top) / rect.height;
        const rx = (0.5 - py) * 7;
        const ry = (px - 0.5) * 9;
        card.style.transform = "perspective(1000px) rotateX(" + rx.toFixed(2) + "deg) rotateY(" + ry.toFixed(2) + "deg)";
        card.style.setProperty("--mx", (px * 100).toFixed(1) + "%");
        card.style.setProperty("--my", (py * 100).toFixed(1) + "%");
      });
      card.addEventListener("pointerleave", function () {
        card.style.transform = "";
      });
    });
  }

  function populateAnalyticsSelects() {
    const mSel = el("analytics-month");
    const ySel = el("analytics-year");
    if (!mSel || !ySel) return;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const now = new Date();
    mSel.innerHTML = months
      .map(function (m, i) {
        return '<option value="' + (i + 1) + '">' + m + "</option>";
      })
      .join("");
    mSel.value = String(now.getMonth() + 1);

    const curY = now.getFullYear();
    ySel.innerHTML = [curY - 1, curY, curY + 1]
      .map(function (y) {
        return '<option value="' + y + '">' + y + "</option>";
      })
      .join("");
    ySel.value = String(curY);
  }


  // Cinema Glass Player & Edge-to-Edge Fullscreen
  const cinemaPlayer = {
    open: false,
    playing: true,
    fullscreen: false,
    idleTimer: null,
    movie: null
  };

  function applyCinemaSubtitleStyle() {
    const overlay = el("cp-subtitle-overlay");
    if (!overlay) return;
    const track = el("cp-sub-track")?.value || "en";
    if (track === "off") {
      overlay.classList.add("hidden");
      return;
    }
    overlay.classList.remove("hidden");
    overlay.textContent =
      track === "cc"
        ? "[Director] Recorded live inside an analog glass chamber."
        : "“The resonant frequency is coming from beneath the crystalline sea.”";

    const pos = el("cp-sub-pos")?.value || "bottom";
    overlay.classList.remove("pos-bottom", "pos-center", "pos-top");
    overlay.classList.add("pos-" + pos);

    const sizePx = Math.max(14, Math.min(48, Number(el("cp-sub-size")?.value) || 22));
    const opacityPct = Math.max(0, Math.min(100, Number(el("cp-sub-opacity")?.value) || 70));
    overlay.style.fontSize = sizePx + "px";
    overlay.style.background = "rgba(8, 7, 14, " + (opacityPct / 100).toFixed(2) + ")";
    overlay.style.color = state.subtitlePrefs?.text_color || "#FFFFFF";
  }

  function resetCinemaHudIdle() {
    const stage = el("cinema-player-stage");
    if (!stage) return;
    stage.classList.remove("hud-idle");
    if (cinemaPlayer.idleTimer) clearTimeout(cinemaPlayer.idleTimer);
    if (cinemaPlayer.fullscreen && cinemaPlayer.playing) {
      cinemaPlayer.idleTimer = setTimeout(function () {
        if (el("cp-cc-popover")?.classList.contains("hidden") && el("cp-quality-popover")?.classList.contains("hidden")) {
          stage.classList.add("hud-idle");
        }
      }, 2400);
    }
  }

  function setCinemaFullscreen(enable) {
    const stage = el("cinema-player-stage");
    if (!stage) return;
    cinemaPlayer.fullscreen = !!enable;
    stage.classList.toggle("is-cinema-fullscreen", cinemaPlayer.fullscreen);
    el("cp-cc-popover")?.classList.add("hidden");
    el("cp-quality-popover")?.classList.add("hidden");

    const label = cinemaPlayer.fullscreen ? "Exit Full Screen" : "Full Screen";
    if (el("cp-btn-fullscreen")) el("cp-btn-fullscreen").textContent = label;
    if (el("cp-btn-fullscreen-top")) el("cp-btn-fullscreen-top").textContent = label + " (F)";

    if (cinemaPlayer.fullscreen) {
      if (stage.requestFullscreen && document.fullscreenElement !== stage) {
        stage.requestFullscreen().catch(function () {});
      }
      resetCinemaHudIdle();
    } else {
      if (document.fullscreenElement && document.exitFullscreen) {
        document.exitFullscreen().catch(function () {});
      }
      stage.classList.remove("hud-idle");
    }
  }


  function applyCinemaQuality() {
    const res = el("cp-quality-res")?.value || "1080p";
    const fit = el("cp-quality-fit")?.value || "fit";
    const btn = el("cp-btn-quality");
    if (btn) btn.textContent = res === "2160p" ? "4K" : res;
    const vp = el("cp-video-viewport");
    if (vp) {
      vp.classList.remove("fit-fill", "fit-native");
      if (fit === "fill") vp.classList.add("fit-fill");
      else if (fit === "native") vp.classList.add("fit-native");
    }
    callBridge("setCinemaQuality", res, fit);
    showToast("Cinema Quality: " + res + " (" + fit + ")");
  }

  function openCinemaPlayer(movie) {
    const modal = el("cinema-player-modal");
    if (!modal || !movie) return;
    cinemaPlayer.open = true;
    cinemaPlayer.playing = true;
    cinemaPlayer.movie = movie;
    if (el("cp-movie-title")) el("cp-movie-title").textContent = movie.title || "Cinema";
    if (el("cp-movie-meta")) el("cp-movie-meta").textContent = (movie.year || "—") + " · " + (movie.runtime || "—");
    if (el("cp-screen-title")) el("cp-screen-title").textContent = movie.title || "Cinema";
    if (el("cp-screen-synopsis")) el("cp-screen-synopsis").textContent = movie.synopsis || "";
    if (el("cp-btn-play")) el("cp-btn-play").textContent = "❚❚";
    el("cp-cc-popover")?.classList.add("hidden");
    el("cp-quality-popover")?.classList.add("hidden");
    applyCinemaSubtitleStyle();
    modal.classList.remove("hidden");
  }

  function closeCinemaPlayer() {
    setCinemaFullscreen(false);
    cinemaPlayer.open = false;
    el("cinema-player-modal")?.classList.add("hidden");
  }

  function bindEvents() {
    document.querySelectorAll(".nav-item").forEach(function (btn) {
      btn.addEventListener("click", function () {
        navigateTo(btn.dataset.workspace || "Home", true);
      });
    });

    el("btn-toggle-sidebar")?.addEventListener("click", toggleSidebar);
    el("btn-open-command")?.addEventListener("click", openCommandPalette);
    el("btn-close-command")?.addEventListener("click", closeCommandPalette);
    el("command-modal")?.addEventListener("click", function (e) {
      if (e.target === el("command-modal")) closeCommandPalette();
    });
    el("command-input")?.addEventListener("input", function (e) {
      renderCommandResults(e.target.value);
    });
    el("command-results")?.addEventListener("click", function (e) {
      const row = e.target.closest("[data-cmd-idx]");
      if (!row) return;
      const cmds = el("command-results")._commands || [];
      const cmd = cmds[Number(row.dataset.cmdIdx)];
      if (cmd && typeof cmd.run === "function") {
        closeCommandPalette();
        cmd.run();
      }
    });

    el("btn-refresh-vault")?.addEventListener("click", function () {
      callBridge("refreshAll");
    });

    el("btn-home-play-mix")?.addEventListener("click", function () {
      const ids = state.tracks.map(function (t) { return Number(t.id); });
      if (ids.length) callBridge("playTrackList", ids);
      else navigateTo("Music");
    });
    el("btn-home-open-cinema")?.addEventListener("click", function () { navigateTo("Cinema"); });
    el("btn-home-open-studio")?.addEventListener("click", function () { navigateTo("Studio"); });

    // Music
    el("music-search-input")?.addEventListener("input", renderTracks);
    el("music-genre-filter")?.addEventListener("change", renderTracks);
    el("btn-music-play-all")?.addEventListener("click", function () {
      callBridge("playTrackList", state.tracks.map(function (t) { return Number(t.id); }));
    });
    el("btn-music-export-m3u8")?.addEventListener("click", function () {
      callBridge("exportM3U8", state.tracks.map(function (t) { return Number(t.id); }));
    });
    el("btn-music-add-folder")?.addEventListener("click", function () { callBridge("addMusicFolder"); });
    el("btn-music-scan")?.addEventListener("click", function () { callBridge("scanMusic"); });
    el("btn-music-audit")?.addEventListener("click", function () { callBridge("auditMusic"); });

    el("music-track-tbody")?.addEventListener("click", function (e) {
      const classifyBtn = e.target.closest("[data-classify-track]");
      if (classifyBtn) {
        e.stopPropagation();
        callBridge("classifyTrackGenre", Number(classifyBtn.dataset.classifyTrack));
        return;
      }
      const row = e.target.closest("tr[data-track-id]");
      if (row) {
        callBridge("playTrack", Number(row.dataset.trackId));
      }
    });

    // Cinema
    el("cinema-search-input")?.addEventListener("input", renderMovies);
    el("cinema-filter-select")?.addEventListener("change", renderMovies);
    el("btn-cinema-add-folder")?.addEventListener("click", function () { callBridge("addMovieFolder"); });
    el("btn-cinema-scan")?.addEventListener("click", function () { callBridge("scanMovies"); });
    el("btn-cinema-audit")?.addEventListener("click", function () { callBridge("auditMovies"); });

    document.body.addEventListener("click", function (e) {
      const playMovieBtn = e.target.closest("[data-play-movie]");
      if (playMovieBtn) {
        e.stopPropagation();
        callBridge("playMovie", Number(playMovieBtn.dataset.playMovie));
        return;
      }
      const playTrackBtn = e.target.closest("[data-play-track]");
      if (playTrackBtn) {
        e.stopPropagation();
        callBridge("playTrack", Number(playTrackBtn.dataset.playTrack));
        return;
      }
      const watchBtn = e.target.closest("[data-watchlist-movie]");
      if (watchBtn) {
        e.stopPropagation();
        callBridge("toggleMovieWatchlist", Number(watchBtn.dataset.watchlistMovie));
        return;
      }
      const flipBtn = e.target.closest("[data-flip-movie]");
      if (flipBtn) {
        e.stopPropagation();
        const card = flipBtn.closest(".movie-flip-card");
        if (card) card.classList.toggle("flipped");
        return;
      }
      const restoreBtn = e.target.closest("[data-restore-backup]");
      if (restoreBtn) {
        callBridge("restoreBackup", restoreBtn.dataset.restoreBackup);
      }
    });

    // Studio Controls
    el("studio-preset-select")?.addEventListener("change", function (e) {
      studioAudio.waveform = e.target.value;
    });
    el("btn-studio-panic")?.addEventListener("click", pauseStudio);
    el("eq-low")?.addEventListener("input", function (e) {
      if (el("eq-low-val")) el("eq-low-val").textContent = (e.target.value > 0 ? "+" : "") + e.target.value + " dB";
      if (studioAudio.lowFilter) studioAudio.lowFilter.gain.value = Number(e.target.value);
    });
    el("eq-mid")?.addEventListener("input", function (e) {
      if (el("eq-mid-val")) el("eq-mid-val").textContent = (e.target.value > 0 ? "+" : "") + e.target.value + " dB";
      if (studioAudio.midFilter) studioAudio.midFilter.gain.value = Number(e.target.value);
    });
    el("eq-high")?.addEventListener("input", function (e) {
      if (el("eq-high-val")) el("eq-high-val").textContent = (e.target.value > 0 ? "+" : "") + e.target.value + " dB";
      if (studioAudio.highFilter) studioAudio.highFilter.gain.value = Number(e.target.value);
    });
    el("studio-gain")?.addEventListener("input", function (e) {
      if (studioAudio.masterGain) studioAudio.masterGain.gain.value = Number(e.target.value) / 100;
    });

    // Analytics & Settings
    el("btn-analytics-load")?.addEventListener("click", function () {
      callBridge("loadAnalytics", Number(el("analytics-year").value), Number(el("analytics-month").value));
    });
    el("btn-verify-db")?.addEventListener("click", function () { callBridge("verifyDatabase"); });
    el("btn-create-backup")?.addEventListener("click", function () { callBridge("createBackup"); });
    el("btn-settings-add-music")?.addEventListener("click", function () { callBridge("addMusicFolder"); });
    el("btn-settings-add-cinema")?.addEventListener("click", function () { callBridge("addMovieFolder"); });
    el("btn-save-prefs")?.addEventListener("click", function () {
      callBridge(
        "savePreferences",
        el("pref-start-page").value,
        Number(el("pref-volume").value),
        !!el("pref-auto-backups").checked,
        Number(el("pref-retention").value)
      );
    });
    el("btn-save-subs")?.addEventListener("click", function () {
      callBridge(
        "saveSubtitlePrefs",
        Number(el("sub-size").value),
        Number(el("sub-opacity").value),
        el("sub-align").value,
        el("sub-color").value
      );
    });


    // Cinema Player Modal
    el("cp-btn-close")?.addEventListener("click", closeCinemaPlayer);
    el("cp-btn-fullscreen")?.addEventListener("click", function () { setCinemaFullscreen(!cinemaPlayer.fullscreen); });
    el("cp-btn-fullscreen-top")?.addEventListener("click", function () { setCinemaFullscreen(!cinemaPlayer.fullscreen); });
    el("cp-btn-cc")?.addEventListener("click", function () {
      el("cp-quality-popover")?.classList.add("hidden");
      el("cp-cc-popover")?.classList.toggle("hidden");
      resetCinemaHudIdle();
    });
    el("cp-btn-quality")?.addEventListener("click", function () {
      el("cp-cc-popover")?.classList.add("hidden");
      el("cp-quality-popover")?.classList.toggle("hidden");
      resetCinemaHudIdle();
    });
    el("cp-quality-close")?.addEventListener("click", function () { el("cp-quality-popover")?.classList.add("hidden"); });
    el("cp-quality-res")?.addEventListener("change", applyCinemaQuality);
    el("cp-quality-fit")?.addEventListener("change", applyCinemaQuality);

    el("cp-cc-close")?.addEventListener("click", function () { el("cp-cc-popover")?.classList.add("hidden"); });
    el("cp-btn-play")?.addEventListener("click", function () {
      cinemaPlayer.playing = !cinemaPlayer.playing;
      el("cp-btn-play").textContent = cinemaPlayer.playing ? "❚❚" : "▶";
      if (el("cp-playback-badge")) el("cp-playback-badge").textContent = cinemaPlayer.playing ? "Now Screening" : "Paused";
      resetCinemaHudIdle();
    });
    ["cp-sub-track", "cp-sub-pos", "cp-sub-size", "cp-sub-opacity"].forEach(function (id) {
      el(id)?.addEventListener("input", applyCinemaSubtitleStyle);
      el(id)?.addEventListener("change", applyCinemaSubtitleStyle);
    });
    el("cinema-player-stage")?.addEventListener("pointermove", resetCinemaHudIdle);
    document.addEventListener("fullscreenchange", function () {
      const stage = el("cinema-player-stage");
      if (stage && !document.fullscreenElement && cinemaPlayer.fullscreen) {
        cinemaPlayer.fullscreen = false;
        stage.classList.remove("is-cinema-fullscreen", "hud-idle");
        if (el("cp-btn-fullscreen")) el("cp-btn-fullscreen").textContent = "Full Screen";
      }
    });

    // Transport
    el("btn-play-pause")?.addEventListener("click", function () { callBridge("togglePlayPause"); });
    el("btn-next")?.addEventListener("click", function () { callBridge("nextTrack"); });
    el("btn-prev")?.addEventListener("click", function () { callBridge("previousTrack"); });
    el("btn-shuffle")?.addEventListener("click", function () { callBridge("toggleShuffle"); });
    el("btn-repeat")?.addEventListener("click", function () { callBridge("cycleRepeatMode"); });
    el("transport-seek")?.addEventListener("change", function (e) {
      if (Number(state.playback.durationMs) > 0) {
        const ms = Math.round((Number(e.target.value) / 1000) * Number(state.playback.durationMs));
        callBridge("seekPlayback", ms);
      }
    });
  }

  window.meloreelApp = {
    setHomeData: setHomeData,
    setTracks: setTracks,
    setMovies: setMovies,
    setPlaybackState: setPlaybackState,
    setAnalyticsData: setAnalyticsData,
    setVaultState: setVaultState,
    setPreferences: setPreferences,
    setLocations: setLocations,
    setSubtitlePrefs: setSubtitlePrefs,
    setAudioOwner: setAudioOwner,
    navigateTo: function (page) { navigateTo(page, false); },
    openCommandPalette: openCommandPalette,
    openCinemaPlayer: openCinemaPlayer,
    pauseStudio: pauseStudio,
    shutdownStudio: shutdownStudio,
    showToast: showToast,
    setIntegrityResult: setIntegrityResult
  };

  function initBridge() {
    if (typeof QWebChannel !== "undefined" && window.qt && window.qt.webChannelTransport) {
      new QWebChannel(window.qt.webChannelTransport, function (channel) {
        bridge = channel.objects.meloreelVaultBridge || null;
        window.meloreelVaultBridge = bridge;
        document.documentElement.dataset.bridgeReady = "true";
        callBridge("requestInitialState");
      });
    } else {
      document.documentElement.dataset.bridgeReady = "true";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    populateAnalyticsSelects();
    buildPianoDeck();
    init3DTiltCards();
    bindEvents();
    initBridge();
  });
})();
