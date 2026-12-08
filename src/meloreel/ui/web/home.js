(() => {
  "use strict";

  let bridge = null;
  const byId = (id) => document.getElementById(id);

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function actionButton(label, action, itemId, className, disabled = false) {
    const button = element("button", className, label);
    button.type = "button";
    button.dataset.action = action;
    if (itemId !== null && itemId !== undefined) {
      button.dataset.id = String(itemId);
    }
    button.disabled = Boolean(disabled);
    return button;
  }

  function setMetric(name, value) {
    const target = document.querySelector('[data-metric="' + name + '"]');
    if (target) target.textContent = Number(value || 0).toLocaleString();
  }

  function renderContinueWatching(items) {
    const grid = byId("continueGrid");
    grid.replaceChildren();
    byId("continueEmpty").hidden = items.length > 0;
    grid.hidden = items.length === 0;

    items.forEach((movie, index) => {
      const card = element("article", "continue-card");
      const art = element("div", "continue-art poster-tone-" + (index % 4));
      art.append(element("span", "poster-index", String(index + 1).padStart(2, "0")));
      art.append(element("span", "poster-mark", "▣"));
      art.append(element("span", "poster-wordmark", "MELOREEL"));
      card.append(art);

      const body = element("div", "continue-body");
      body.append(element("span", "card-eyebrow", "CONTINUE WATCHING"));
      body.append(element("h3", "continue-title", movie.title));
      body.append(element("p", "continue-meta", movie.year || "Movie"));
      const progress = element("progress", "progress-track");
      progress.max = 100;
      if (movie.progress_percent !== null) {
        progress.value = Math.max(0, Math.min(100, Number(movie.progress_percent)));
      } else {
        progress.removeAttribute("value");
        progress.classList.add("progress-indeterminate");
      }
      body.append(progress);

      const details = element("div", "continue-details");
      details.append(element("span", "progress-label", movie.progress_label));
      details.append(element("span", "remaining-label", movie.remaining_label));
      body.append(details);
      body.append(element("p", "last-played", "Last watched " + movie.last_played));
      body.append(actionButton("Resume movie", "resume", movie.id, "resume-button"));
      card.append(body);
      grid.append(card);
    });
  }

  function renderTracks(items) {
    const list = byId("recentTracks");
    list.replaceChildren();
    byId("tracksEmpty").hidden = items.length > 0;
    list.hidden = items.length === 0;
    items.forEach((track, index) => {
      const row = element("article", "activity-row");
      const art = element("div", "music-art music-tone-" + (index % 4), "♫");
      row.append(art);
      const info = element("div", "activity-info");
      info.append(element("strong", "activity-title", track.title));
      info.append(element("span", "activity-subtitle", track.artist));
      info.append(element("span", "activity-detail", track.album + " · " + track.added_at));
      row.append(info);
      row.append(actionButton("Play", "play-track", track.id, "row-action", !track.can_play));
      list.append(row);
    });
  }

  function renderMovies(items) {
    const list = byId("recentMovies");
    list.replaceChildren();
    byId("moviesEmpty").hidden = items.length > 0;
    list.hidden = items.length === 0;
    items.forEach((movie, index) => {
      const row = element("article", "activity-row");
      const art = element("div", "movie-art movie-tone-" + (index % 4), "▣");
      row.append(art);
      const info = element("div", "activity-info");
      info.append(element("strong", "activity-title", movie.title));
      info.append(element("span", "activity-subtitle", movie.year || "Year unavailable"));
      info.append(element("span", "activity-detail", "Added " + movie.added_at));
      row.append(info);
      row.append(actionButton("Open", "open-movie", movie.id, "row-action cinema-action", !movie.can_open));
      list.append(row);
    });
  }

  function renderListening(items) {
    const list = byId("recentListening");
    list.replaceChildren();
    byId("listeningEmpty").hidden = items.length > 0;
    list.hidden = items.length === 0;
    items.forEach((item, index) => {
      const row = element("article", "listening-row");
      const position = element("span", "listening-number", String(index + 1).padStart(2, "0"));
      row.append(position);
      const disc = element("span", "listening-disc", "♫");
      row.append(disc);
      const info = element("div", "listening-info");
      info.append(element("strong", "activity-title", item.title));
      info.append(element("span", "activity-subtitle", item.artist));
      row.append(info);
      row.append(element("span", "listening-duration", item.listened));
      row.append(element("span", "listening-date", item.started_at));
      row.append(actionButton("↗", "replay-track", item.id, "listening-action", !item.can_replay));
      list.append(row);
    });
  }

  function renderDashboard(data) {
    const summary = data.summary || {};
    setMetric("tracks", summary.tracks);
    setMetric("artists", summary.artists);
    setMetric("albums", summary.albums);
    setMetric("movies", summary.movies);
    setMetric("playlists", summary.playlists);

    const musicFolders = Number(summary.music_folders || 0);
    const movieFolders = Number(summary.movie_folders || 0);
    const folderCount = Number(summary.total_folders || 0);
    byId("folderSummary").textContent =
      folderCount + (folderCount === 1 ? " registered folder" : " registered folders") +
      " · " + musicFolders + " Music / " + movieFolders + " Cinema";

    const tracks = data.recent_tracks || [];
    const movies = data.recent_movies || [];
    const listening = data.recent_listening || [];
    const watching = data.continue_watching || [];
    renderContinueWatching(watching);
    renderTracks(tracks);
    renderMovies(movies);
    renderListening(listening);

    const hasCollection = Number(summary.tracks || 0) + Number(summary.movies || 0) > 0;
    document.body.dataset.ready = "true";
    document.body.dataset.hasCollection = String(hasCollection);
    document.body.dataset.trackCount = String(tracks.length);
    document.body.dataset.movieCount = String(movies.length);
    document.body.dataset.listeningCount = String(listening.length);
    document.body.dataset.continueCount = String(watching.length);
  }

  function connectBridge() {
    if (!window.qt || typeof QWebChannel === "undefined") return;
    new QWebChannel(qt.webChannelTransport, (channel) => {
      bridge = channel.objects.meloreelHomeBridge;
      document.documentElement.dataset.bridgeReady = "true";
    });
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button || !bridge || button.disabled) return;

    const itemId = Number(button.dataset.id);
    switch (button.dataset.action) {
      case "navigate":
        bridge.navigate(button.dataset.page);
        break;
      case "resume":
        if (Number.isSafeInteger(itemId) && itemId > 0) bridge.resumeMovie(itemId);
        break;
      case "play-track":
      case "replay-track":
        if (Number.isSafeInteger(itemId) && itemId > 0) bridge.playRecentTrack(itemId);
        break;
      case "open-movie":
        if (Number.isSafeInteger(itemId) && itemId > 0) bridge.openRecentMovie(itemId);
        break;
      default:
        break;
    }
  });

  byId("refreshButton").addEventListener("click", () => {
    if (bridge) bridge.refresh();
  });

  window.meloreelHome = Object.freeze({ renderDashboard });
  connectBridge();
})();
