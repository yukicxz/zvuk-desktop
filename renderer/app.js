const API = window.zvukApp.apiBase;
const audioA = document.getElementById("audioEl");
const audioB = document.getElementById("audioEl2");
const trailerAudio = document.getElementById("trailerAudioEl");
let audio = audioA;
let crossfading = false;
let crossfadeCleanupTimer = null;

const SVG_PIN = `<svg class="ico-svg" viewBox="0 0 24 24"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>`;
const SVG_TRASH = `<svg class="ico-svg" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`;
const SVG_DISLIKE = `<svg class="ico-svg" viewBox="0 0 24 24"><path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/></svg>`;
const SVG_DJ = `<svg class="ico-svg" viewBox="0 0 24 24"><path d="M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3"/></svg>`;

const MOOD_PALETTES = {
  any: ["rgba(203,195,184,0.18)", "rgba(148,140,130,0.15)", "rgba(90,85,80,0.14)"],
  energetic: ["rgba(220,208,192,0.22)", "rgba(170,158,142,0.17)", "rgba(110,102,92,0.15)"],
  calm: ["rgba(190,188,184,0.18)", "rgba(140,138,134,0.15)", "rgba(92,90,88,0.14)"],
  sad: ["rgba(162,158,154,0.18)", "rgba(116,112,108,0.15)", "rgba(76,74,72,0.14)"],
  romantic: ["rgba(212,188,184,0.2)", "rgba(170,150,146,0.16)", "rgba(195,186,176,0.14)"],
  aggressive: ["rgba(196,144,138,0.22)", "rgba(150,126,120,0.17)", "rgba(98,84,80,0.15)"],
  dreamy: ["rgba(208,198,190,0.2)", "rgba(160,152,146,0.16)", "rgba(112,106,102,0.14)"],
};

const state = {
  config: { quality: "flac", volume: 0.85, discordRpc: true, discordClientId: "", minimizeToTray: true },
  profile: null,
  playlists: [],
  recentArtists: [],
  similarArtists: [],
  recentTracks: [],
  dailyMixes: [],
  moodWaves: [],
  newReleases: [],
  likesCount: 0,
  likesCover: null,

  history: [],
  historyIdx: -1,
  currentView: { type: "home" },
  viewGen: 0,

  queue: [],
  queueIdx: -1,
  currentTrack: null,
  playing: false,
  shuffle: false,
  repeat: "off",
  djMode: false,
  djAnalysisCache: {}, // trackId -> { dropSec, outroSec, duration }
  playGen: 0,

  // Сила Звука wave state
  waveActive: false,
  waveMode: "balanced",
  waveMood: "any",
  waveActivity: "any",
  waveGenre: "any",
  waveLanguage: "any",
  waveEra: "any",
  wavePlaylistId: null,
  waveSeedArtistId: null,
  waveSeedArtistIds: null,
  waveSeedQueries: null,
  waveSeedTrackId: null,
  aiFactsLoaded: {},
  wavePlayedIds: new Set(),
  waveFetching: false,
  waveGen: 0,
  waveLabel: "Сила Звука",
  waveSourceView: null,
  wavePanelOpen: false,
  homeScrollTop: 0,

  // Sleep Timer
  sleepTimerId: null,
  sleepEndOfTrack: false,
  sleepRemainingMin: 0,

  // Drawer & Fullscreen Lyrics
  drawerOpen: false,
  drawerTab: "queue",
  nowPlayingOpen: false,
  nowPlayingTab: "lyrics", // lyrics | queue | info
  nowPlayingPreferredTab: "lyrics",
  nowPlayingCentered: false,
  nowPlayingHasLyrics: false,
  npRenderGen: 0,
  npLastPanelMode: "",
  lyricsCache: {}, // trackId -> { type, lines, raw }
  trackInfoCache: {}, // trackId -> info
  activeLyricIdx: -1,
  activeLyricText: "",
  lyricsManualPauseUntil: 0,

  addTrackIds: [],
  selectedTrackIds: new Set(),
  lastSelectedIdx: -1,
  bulkRemoveHandler: null,
  bulkRemoveLabel: "✕ Удалить из плейлиста",
};

async function apiGet(path) {
  const r = await fetch(`${API}${path}`);
  if (!r.ok) {
    const rawErr = await r.text();
    let msg = rawErr;
    try { const parsed = JSON.parse(rawErr); if (parsed && parsed.error) msg = parsed.error; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

async function apiPost(path, body) {
  const r = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) {
    const rawErr = await r.text();
    let msg = rawErr;
    try { const parsed = JSON.parse(rawErr); if (parsed && parsed.error) msg = parsed.error; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

function fmtTime(sec) {
  if (!sec || !isFinite(sec)) return "0:00";
  const s = Math.floor(sec);
  return `${Math.floor(s / 60)}:${s % 60 < 10 ? "0" : ""}${s % 60}`;
}

function esc(s) {
  return String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function setNowPlayingOpen(open) {
  state.nowPlayingOpen = !!open;
  document.getElementById("nowPlayingOverlay").classList.toggle("hidden", !state.nowPlayingOpen);
  document.body.classList.toggle("np-open", state.nowPlayingOpen);
  if (state.nowPlayingOpen) startNowPlayingBgReact();
  else stopNowPlayingBgReact();
}

function clearSelection() {
  state.selectedTrackIds.clear();
  state.lastSelectedIdx = -1;
  state.bulkRemoveHandler = null;
  document.querySelectorAll(".track-row.selected").forEach((r) => {
    r.classList.remove("selected");
    const cb = r.querySelector(".tr-check");
    if (cb) cb.checked = false;
  });
  updateBulkBar();
}

function updateBulkBar() {
  const bar = document.getElementById("bulkBar");
  if (!bar) return;
  const n = state.selectedTrackIds.size;
  bar.classList.toggle("hidden", n === 0);
  document.getElementById("bulkCount").textContent = `Выбрано: ${n}`;
  const remBtn = document.getElementById("bulkRemoveBtn");
  if (remBtn) {
    remBtn.classList.toggle("hidden", !state.bulkRemoveHandler);
    remBtn.textContent = state.bulkRemoveLabel || "✕ Удалить из плейлиста";
  }
}

function navigate(view, push = true) {
  if (state.nowPlayingOpen) setNowPlayingOpen(false);
  const main = document.getElementById("mainContent");
  if (main && state.history[state.historyIdx]) {
    state.history[state.historyIdx]._scrollTop = main.scrollTop;
  }
  if (state.currentView && state.currentView.type === "home" && view.type !== "home") {
    if (main) state.homeScrollTop = main.scrollTop;
    state.wavePanelOpen = false;
  }
  clearSelection();
  state.currentView = view;
  if (push) {
    state.history = state.history.slice(0, state.historyIdx + 1);
    state.history.push(view);
    state.historyIdx = state.history.length - 1;
  }
  const restoreScroll = !push && typeof view._scrollTop === "number" ? view._scrollTop : (view.type === "home" ? (state.homeScrollTop || 0) : 0);
  updateSidebarActive();
  renderCurrentView(restoreScroll);
}

function updateSidebarActive() {
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === state.currentView.type);
  });
  document.querySelectorAll(".pl-nav-item").forEach((b) => {
    b.classList.toggle("active", state.currentView.type === "playlist" && b.dataset.pid === state.currentView.id);
  });
}

function getPinnedPlaylists() {
  try { return JSON.parse(localStorage.getItem("zvuk_pinned_playlists") || "[]"); } catch (e) { return []; }
}

function togglePinPlaylist(pid) {
  let pins = getPinnedPlaylists();
  const sPid = String(pid);
  if (pins.includes(sPid)) {
    pins = pins.filter((x) => x !== sPid);
    showToast("Плейлист откреплён");
  } else {
    pins.unshift(sPid);
    showToast("Плейлист закреплён сверху");
  }
  localStorage.setItem("zvuk_pinned_playlists", JSON.stringify(pins));
  renderSidebarPlaylists();
}

function getSortedPlaylists() {
  const pins = getPinnedPlaylists();
  const pinSet = new Set(pins);
  const pinned = state.playlists.filter((p) => pinSet.has(String(p.id)));
  const rest = state.playlists.filter((p) => !pinSet.has(String(p.id)));
  return [...pinned, ...rest];
}

function renderSidebarPlaylists() {
  document.getElementById("likesCountBadge").textContent = state.likesCount;
  const wrap = document.getElementById("sidebarPlaylists");
  const pinSet = new Set(getPinnedPlaylists());
  const sorted = getSortedPlaylists();
  wrap.innerHTML = sorted
    .map(
      (pl) => `
    <button class="pl-nav-item ${state.currentView.type === "playlist" && state.currentView.id === pl.id ? "active" : ""}" data-pid="${esc(pl.id)}">
      <div class="pl-nav-thumb" style="${pl.cover ? `background-image:url('${esc(pl.cover)}')` : ""}"></div>
      <div class="pl-nav-meta">
        <div class="pl-nav-title">${esc(pl.title)}${pinSet.has(String(pl.id)) ? `<span class="pin-tag">${SVG_PIN}</span>` : ""}</div>
        <div class="pl-nav-sub">${pl.trackCount} треков</div>
      </div>
    </button>`
    )
    .join("");
  wrap.querySelectorAll(".pl-nav-item").forEach((btn) => {
    btn.addEventListener("click", () => navigate({ type: "playlist", id: btn.dataset.pid }));
    btn.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      const pl = state.playlists.find((p) => String(p.id) === btn.dataset.pid);
      if (pl) openPlaylistContextMenu(e.clientX, e.clientY, pl);
    });
  });
}

// Audio-Reactive Zvuk Wave Canvas (live bass/mid/high soundwave rings + aurora blobs + beat ripples, 0% CPU when hidden/scrolled away!)
let waveAnimId = null;
function startWaveCanvas() {
  cancelAnimationFrame(waveAnimId);
  const canvas = document.getElementById("waveCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d", { alpha: true });
  let t = 0;
  let lastDraw = 0;
  let cachedW = 0;
  let cachedH = 0;
  let smoothBass = 0;
  let smoothMid = 0;
  let smoothHigh = 0;
  let prevBass = 0;
  const ripples = []; // { r, alpha, speed }

  function syncSize() {
    const nw = Math.max(240, Math.floor((canvas.offsetWidth || 800) * 0.6));
    const nh = Math.max(140, Math.floor((canvas.offsetHeight || 360) * 0.6));
    if (nw !== cachedW || nh !== cachedH) {
      cachedW = canvas.width = nw;
      cachedH = canvas.height = nh;
    }
  }
  syncSize();
  const mainEl = document.getElementById("mainContent");

  function draw(now) {
    if (!document.getElementById("waveCanvas") || state.currentView.type !== "home") return;
    waveAnimId = requestAnimationFrame(draw);

    // 0% CPU/GPU when minimized to tray or scrolled past hero banner!
    if (document.hidden || (mainEl && mainEl.scrollTop > 520)) return;

    const minInterval = state.playing ? 32 : 120; // ~30fps reactive playing, ~8fps idle
    if (now - lastDraw < minInterval) return;
    lastDraw = now;

    syncSize();
    const w = cachedW;
    const h = cachedH;
    ctx.clearRect(0, 0, w, h);

    const bands = state.playing ? getAudioBands() : { bass: 0, mid: 0, high: 0 };
    smoothBass = smoothBass * 0.65 + bands.bass * 0.35;
    smoothMid = smoothMid * 0.72 + bands.mid * 0.28;
    smoothHigh = smoothHigh * 0.72 + bands.high * 0.28;

    // Trigger expanding shockwave ring on punchy kick/bass transients
    if (state.playing && (bands.bass - prevBass) > 0.085 && bands.bass > 0.28 && ripples.length < 4) {
      ripples.push({ r: Math.min(w, h) * 0.16, alpha: 0.32 + bands.bass * 0.28, speed: 1.8 + bands.bass * 2.4 });
    }
    prevBass = bands.bass;

    const speed = state.playing ? 0.028 + smoothBass * 0.065 + smoothMid * 0.03 : 0.016;
    t += speed;
    const pal = MOOD_PALETTES[state.waveMood] || MOOD_PALETTES.any;
    const isLight = document.body.classList.contains("theme-light");
    const cx = w * 0.5;
    const cy = h * 0.27;

    const orbBtn = document.getElementById("btnHeroWave");
    if (orbBtn && state.playing) {
      const sc = 1 + smoothBass * 0.16 + smoothMid * 0.04;
      const glow = Math.round(14 + smoothBass * 38);
      const glowAlpha = (0.22 + smoothBass * 0.42).toFixed(2);
      orbBtn.style.transform = `scale(${sc.toFixed(3)})`;
      orbBtn.style.boxShadow = `0 0 ${glow}px rgba(224,218,209,${glowAlpha}), 0 10px 28px rgba(0,0,0,0.45)`;
    } else if (orbBtn && (orbBtn.style.transform || orbBtn.style.boxShadow)) {
      orbBtn.style.transform = "";
      orbBtn.style.boxShadow = "";
    }

    // 1. Live audio-reactive aurora orbs
    const boost = smoothBass * 58 + smoothMid * 26;
    const orbs = [
      { x: w * 0.34 + Math.sin(t * 0.95) * (62 + smoothMid * 24), y: h * 0.30 + Math.cos(t * 0.72) * 28, r: 120 + boost, c: pal[0] },
      { x: w * 0.66 + Math.cos(t * 0.85) * (64 + smoothHigh * 28), y: h * 0.34 + Math.sin(t * 1.12) * 30, r: 115 + boost * 0.95, c: pal[1] },
      { x: w * 0.50 + Math.sin(t * 1.25) * 44, y: h * 0.56 + Math.cos(t * 0.88) * 22, r: 105 + boost * 0.85, c: pal[2] },
    ];
    for (const o of orbs) {
      const grad = ctx.createRadialGradient(o.x, o.y, 4, o.x, o.y, o.r);
      grad.addColorStop(0, o.c);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(o.x, o.y, o.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // 2. Concentric organic audio-reactive soundwave rings around the central orb
    const ringRgb = isLight ? "76,69,62" : "224,218,209";
    for (let k = 0; k < 3; k++) {
      const baseR = Math.min(w, h) * (0.21 + k * 0.13) + (k === 0 ? smoothBass * 26 : k === 1 ? smoothMid * 24 : smoothHigh * 20);
      const alpha = (state.playing ? 0.14 + smoothBass * 0.22 : 0.07) * (1 - k * 0.25);
      ctx.strokeStyle = `rgba(${ringRgb},${alpha.toFixed(3)})`;
      ctx.lineWidth = k === 0 ? 1.6 : 1.1;
      ctx.beginPath();
      const segs = 40;
      for (let i = 0; i <= segs; i++) {
        const ang = (i / segs) * Math.PI * 2;
        const wobble = Math.sin(ang * (3 + k) + t * (1.4 + k * 0.4)) * (2.5 + smoothBass * 9 + smoothHigh * 6);
        const rr = baseR + wobble;
        const px = cx + Math.cos(ang) * rr;
        const py = cy + Math.sin(ang) * rr * 0.84;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }

    // 3. Expanding beat-hit ripples
    for (let i = ripples.length - 1; i >= 0; i--) {
      const rp = ripples[i];
      rp.r += rp.speed;
      rp.alpha *= 0.92;
      if (rp.alpha < 0.015 || rp.r > Math.max(w, h) * 0.72) {
        ripples.splice(i, 1);
        continue;
      }
      ctx.strokeStyle = `rgba(${ringRgb},${rp.alpha.toFixed(3)})`;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.ellipse(cx, cy, rp.r, rp.r * 0.82, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
  }
  waveAnimId = requestAnimationFrame(draw);
}

// Audio-Reactive Fullscreen Now Playing Background (0% CPU when closed, paused, or minimized!)
let npBgAnimId = null;
function stopNowPlayingBgReact() {
  if (npBgAnimId) {
    cancelAnimationFrame(npBgAnimId);
    npBgAnimId = null;
  }
  const bg = document.getElementById("npBg");
  const cov = document.getElementById("npCover");
  if (bg) { bg.style.transform = ""; bg.style.filter = ""; }
  if (cov) { cov.style.boxShadow = ""; }
}

function startNowPlayingBgReact() {
  if (npBgAnimId) return;
  let t = 0;
  let lastDraw = 0;
  let sBass = 0;
  let sMid = 0;

  function step(now) {
    if (!state.nowPlayingOpen) {
      npBgAnimId = null;
      return;
    }
    npBgAnimId = requestAnimationFrame(step);
    if (document.hidden) return;

    const minInt = state.playing && !audio.paused ? 32 : 160;
    if (now - lastDraw < minInt) return;
    lastDraw = now;

    const bg = document.getElementById("npBg");
    if (!bg) return;

    const playing = state.playing && !audio.paused;
    const bands = playing ? getAudioBands() : { bass: 0, mid: 0, high: 0 };
    sBass = sBass * 0.7 + bands.bass * 0.3;
    sMid = sMid * 0.75 + bands.mid * 0.25;
    t += playing ? (0.014 + sBass * 0.025 + sMid * 0.014) : 0.004;

    const dx = Math.sin(t * 0.7) * (2.6 + sMid * 2.2);
    const dy = Math.cos(t * 0.55) * (2.2 + sBass * 2.0);
    const rot = Math.sin(t * 0.35) * (1.8 + sMid * 1.4);
    const scale = 1.16 + sBass * 0.14 + Math.sin(t * 0.9) * 0.02;
    bg.style.transform = `translate3d(${dx.toFixed(2)}%, ${dy.toFixed(2)}%, 0) scale(${scale.toFixed(3)}) rotate(${rot.toFixed(2)}deg)`;

    const isLight = document.body.classList.contains("theme-light");
    if (isLight) {
      const br = (1.14 + sBass * 0.12).toFixed(2);
      const sat = (0.75 + sMid * 0.3).toFixed(2);
      bg.style.filter = `blur(75px) brightness(${br}) saturate(${sat})`;
    } else {
      const br = (0.42 + sBass * 0.22 + sMid * 0.08).toFixed(2);
      const sat = (1.12 + sMid * 0.45).toFixed(2);
      bg.style.filter = `blur(72px) brightness(${br}) saturate(${sat})`;
    }

    const cov = document.getElementById("npCover");
    if (cov && playing) {
      const spread = Math.round(28 + sBass * 42);
      const alpha = (0.28 + sBass * 0.38).toFixed(2);
      cov.style.boxShadow = `0 18px ${spread}px rgba(0,0,0,${alpha}), 0 0 ${Math.round(12 + sBass * 28)}px rgba(224,218,209,${(sBass * 0.22).toFixed(2)})`;
    } else if (cov && cov.style.boxShadow) {
      cov.style.boxShadow = "";
    }
  }
  npBgAnimId = requestAnimationFrame(step);
}

function getSearchHistory() {
  try {
    return JSON.parse(localStorage.getItem("zvuk_search_history") || "[]");
  } catch (e) {
    return [];
  }
}

function saveSearchQuery(q) {
  const clean = (q || "").trim();
  if (!clean) return;
  let hist = getSearchHistory().filter((x) => x.toLowerCase() !== clean.toLowerCase());
  hist.unshift(clean);
  localStorage.setItem("zvuk_search_history", JSON.stringify(hist.slice(0, 15)));
}

function removeSearchQuery(q) {
  const hist = getSearchHistory().filter((x) => x !== q);
  localStorage.setItem("zvuk_search_history", JSON.stringify(hist));
}

function getTodayKey() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

let statsMemCache = null;
function loadListeningStats() {
  const today = getTodayKey();
  if (statsMemCache) {
    if (statsMemCache.todayKey !== today) {
      statsMemCache.todayKey = today;
      statsMemCache.todaySec = 0;
      statsMemCache.todayTracks = 0;
    }
    return statsMemCache;
  }
  let st = { todayKey: today, todaySec: 0, totalSec: 0, todayTracks: 0, totalTracks: 0, trackPlays: {} };
  try {
    const raw = JSON.parse(localStorage.getItem("zvuk_stats") || "null");
    if (raw) {
      st = { ...st, ...raw };
      if (st.todayKey !== today) {
        st.todayKey = today;
        st.todaySec = 0;
        st.todayTracks = 0;
      }
    }
  } catch (e) {}
  statsMemCache = st;
  return st;
}

function saveListeningStats(st) {
  statsMemCache = st;
  try { localStorage.setItem("zvuk_stats", JSON.stringify(st)); } catch (e) {}
}

function loadPcHistory() {
  try { return JSON.parse(localStorage.getItem("zvuk_pc_history") || "[]"); } catch (e) { return []; }
}

function recordTrackPlayStat(tr) {
  if (!tr || !tr.id) return;
  const st = loadListeningStats();
  st.todayTracks += 1;
  st.totalTracks += 1;
  const cur = st.trackPlays[tr.id] || {
    id: tr.id,
    title: tr.title,
    artists: tr.artists,
    artistIds: tr.artistIds || [],
    releaseId: tr.releaseId || "",
    album: tr.album || "",
    duration: tr.duration || 0,
    hasFlac: !!tr.hasFlac,
    liked: !!tr.liked,
    cover: tr.cover || "",
    count: 0,
  };
  cur.count += 1;
  cur.title = tr.title;
  cur.artists = tr.artists;
  if (tr.artistIds && tr.artistIds.length) cur.artistIds = tr.artistIds;
  if (tr.releaseId) cur.releaseId = tr.releaseId;
  if (tr.album) cur.album = tr.album;
  if (tr.duration) cur.duration = tr.duration;
  if (tr.hasFlac !== undefined) cur.hasFlac = !!tr.hasFlac;
  if (tr.liked !== undefined) cur.liked = !!tr.liked;
  if (tr.cover) cur.cover = tr.cover;
  st.trackPlays[tr.id] = cur;
  saveListeningStats(st);

  try {
    const nowIso = new Date().toISOString();
    const todayStr = new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD in local timezone
    const entry = {
      id: tr.id,
      title: tr.title,
      artists: tr.artists,
      artistIds: tr.artistIds || [],
      releaseId: tr.releaseId || "",
      album: tr.album || "",
      duration: tr.duration || 0,
      hasFlac: !!tr.hasFlac,
      liked: !!tr.liked,
      cover: tr.cover || "",
      playedAt: nowIso,
      date: todayStr,
      source: "pc",
    };
    let hist = loadPcHistory();
    // Avoid duplicate consecutive play within 60s
    const top = hist[0];
    if (!top || String(top.id) !== String(tr.id) || (Date.now() - Date.parse(top.playedAt || 0)) > 60000) {
      hist.unshift(entry);
    }
    localStorage.setItem("zvuk_pc_history", JSON.stringify(hist.slice(0, 1000)));
    apiPost("/api/history/record", { track: entry }).catch(() => {});
  } catch (e) {}
}

function fmtDurationStats(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h} ч ${m} мин`;
  if (m > 0) return `${m} мин`;
  return `${s} сек`;
}

let statsTick = 0;
setInterval(() => {
  if (state.playing && !audio.paused && state.currentTrack) {
    const st = loadListeningStats();
    st.todaySec += 5;
    st.totalSec += 5;
    if (++statsTick % 3 === 0) saveListeningStats(st);
  }
}, 5000);
window.addEventListener("beforeunload", () => { if (statsMemCache) saveListeningStats(statsMemCache); });

function getPromptHistory() {
  try { return JSON.parse(localStorage.getItem("zvuk_prompt_history") || "[]"); } catch (e) { return []; }
}

function savePromptHistory(p) {
  const clean = (p || "").trim();
  if (!clean) return;
  let arr = getPromptHistory().filter((x) => x.toLowerCase() !== clean.toLowerCase());
  arr.unshift(clean);
  localStorage.setItem("zvuk_prompt_history", JSON.stringify(arr.slice(0, 8)));
}

function isAiReady() {
  const c = state.config || {};
  const prov = String(c.aiProvider || "builtin").toLowerCase();
  if (prov === "builtin") return false;
  if (typeof c.aiActive === "boolean") return c.aiActive;
  if (prov === "ollama" || prov === "local") return !!c.localLlmModel;
  if (prov === "gemini") return !!c.aiApiKey;
  if (prov === "openai") return !!(c.localLlmUrl && c.localLlmModel);
  return false;
}

function getAiLabelShort() {
  const c = state.config || {};
  if (!isAiReady()) return "";
  if (c.aiModelLabel) return c.aiModelLabel;
  return String(c.localLlmModel || c.aiProvider || "ИИ").replace(/(-instruct)?\.gguf$/i, "");
}

function updateAiStatusPill() {
  const pill = document.getElementById("aiStatusPill");
  if (!pill) return;
  pill.classList.toggle("hidden", isAiReady());
}

function removePromptHistory(txt) {
  const clean = (txt || "").trim().toLowerCase();
  const arr = getPromptHistory().filter((x) => x.toLowerCase() !== clean);
  localStorage.setItem("zvuk_prompt_history", JSON.stringify(arr));
}

function renderPromptPresetsHtml() {
  const topArt = state.recentArtists && state.recentArtists[0] ? state.recentArtists[0].title : "";
  const secondArt = state.recentArtists && state.recentArtists[1] ? state.recentArtists[1].title : "";
  const personalized = [];
  if (topArt) personalized.push(`В стиле ${topArt}`);
  if (secondArt) personalized.push(`Вайб как ${secondArt}`);
  const defaults = [...personalized, "Ночная поездка", "Грущу на работе", "Фокус и кодинг", "Энергия в зал", "Спокойный вечер"];
  const hist = getPromptHistory();
  const seen = new Set(hist.map((x) => x.toLowerCase()));
  const histHtml = hist
    .map(
      (txt) =>
        `<span class="chip pw-hist-chip" data-pw="${esc(txt)}"><span>↺ ${esc(txt)}</span><button type="button" class="chip-del-x" data-pw-del="${esc(txt)}" title="Удалить из истории">✕</button></span>`
    )
    .join("");
  const defHtml = defaults
    .filter((d) => !seen.has(d.toLowerCase()))
    .map((txt) => `<button type="button" class="chip" data-pw="${esc(txt)}">${esc(txt)}</button>`)
    .join("");
  return histHtml + defHtml;
}

// Unified Neuro-Wave card shared identically between Home and Search
function renderPromptWaveCardHtml(prefix = "home") {
  const aiOk = isAiReady();
  const modelLbl = getAiLabelShort();
  return `
    <div class="prompt-wave-box" data-pw-box="${esc(prefix)}">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
        <div style="font-size:15px;font-weight:700;">✦ Нейро-волна по описанию</div>
        ${
          aiOk
            ? `<span style="font-size:11.5px;color:var(--accent);font-weight:600;">✦ ${esc(modelLbl)}</span>`
            : `<span style="font-size:11.5px;color:var(--text-dim);">Требуется ИИ-модель</span>`
        }
      </div>
      <div style="font-size:13px;color:var(--text-dim);margin-top:2px;">Опиши ситуацию, настроение или жанр — ИИ соберёт волну под тебя</div>
      ${
        aiOk
          ? `<div class="prompt-wave-row">
               <input class="prompt-wave-input" id="${esc(prefix)}PromptInput" placeholder="Например: катка в валорант, грущу на работе, ночная поездка..." />
               <button class="primary-btn" id="${esc(prefix)}PromptGo" style="padding:10px 22px;">Запустить</button>
             </div>
             <div class="prompt-wave-status hidden" data-pw-status="${esc(prefix)}"></div>
             <div class="prompt-wave-presets" data-pw-presets="${esc(prefix)}">
               ${renderPromptPresetsHtml()}
             </div>`
          : `<div class="ai-gate-banner" data-open-ai-settings="1">
               <div class="ai-gate-text">
                 <b>Для работы Нейро-волны установи локальную ИИ-модель</b>
                 <span>Нажми, чтобы открыть настройки и скачать компактную модель в 1 клик</span>
               </div>
               <button type="button" class="primary-btn" style="padding:7px 14px;font-size:12px;flex-shrink:0;">Настроить ИИ →</button>
             </div>`
      }
    </div>
  `;
}

function bindPromptWaveCard(root, prefix = "home", onRefresh = null) {
  const box = root.querySelector(`[data-pw-box="${prefix}"]`);
  if (!box) return;
  box.querySelectorAll("[data-open-ai-settings]").forEach((el) => {
    el.addEventListener("click", () => openSettingsModal(true));
  });
  const inp = document.getElementById(`${prefix}PromptInput`);
  const btn = document.getElementById(`${prefix}PromptGo`);
  if (inp && btn) {
    const launch = () => {
      const val = inp.value.trim();
      if (val) startPromptWave(val);
    };
    btn.addEventListener("click", launch);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") launch(); });
  }
  function bindPresets() {
    box.querySelectorAll("[data-pw]").forEach((b) => {
      b.addEventListener("click", (e) => {
        if (e.target.closest("[data-pw-del]")) return;
        if (inp) inp.value = b.dataset.pw;
        startPromptWave(b.dataset.pw);
      });
    });
    box.querySelectorAll("[data-pw-del]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        removePromptHistory(btn.dataset.pwDel);
        document.querySelectorAll("[data-pw-presets]").forEach((wrap) => {
          wrap.innerHTML = renderPromptPresetsHtml();
        });
        if (typeof onRefresh === "function") onRefresh();
        else bindPresets();
      });
    });
  }
  bindPresets();
}

async function renderCurrentView(restoreScroll = 0) {
  const myGen = ++state.viewGen;
  const main = document.getElementById("mainContent");
  main.classList.remove("view-animate");
  void main.offsetWidth;
  main.classList.add("view-animate");
  const v = state.currentView;
  document.body.classList.toggle("on-search-page", v.type === "search");
  if (v.type === "home") {
    renderHome(main);
  } else {
    main.scrollTop = 0;
    if (v.type === "profile") renderProfile(main);
    else if (v.type === "playlists") renderAllPlaylists(main);
    else if (v.type === "history") await renderHistoryView(main, myGen);
    else if (v.type === "flac-tracks") await renderFlacView(main, myGen);
    else if (v.type === "recommendations") await renderRecommendations(main, false, myGen);
    else if (v.type === "feed") await renderFeed(main);
    else if (v.type === "collection") await renderCollection(main, myGen);
    else if (v.type === "mix") await renderMix(main, v.id, !!v.refresh, myGen);
    else if (v.type === "tag") await renderTagView(main, v, myGen);
    else if (v.type === "likes") await renderLikes(main, myGen);
    else if (v.type === "playlist") await renderPlaylist(main, v.id, myGen);
    else if (v.type === "search") await renderSearch(main, v.query || "", myGen);
    else if (v.type === "artist") await renderArtist(main, v.id, myGen);
    else if (v.type === "artist-releases") renderArtistReleasesPage(main, v.artist);
    else if (v.type === "release") await renderRelease(main, v.id, myGen);
  }
  if (state.viewGen === myGen && restoreScroll > 0) {
    requestAnimationFrame(() => {
      if (state.viewGen === myGen) main.scrollTop = restoreScroll;
    });
    setTimeout(() => {
      if (state.viewGen === myGen && Math.abs(main.scrollTop - restoreScroll) > 10) {
        main.scrollTop = restoreScroll;
      }
    }, 85);
  }
}

function renderArtistReleasesPage(main, ar) {
  if (!ar) { navigate({ type: "home" }); return; }
  const releases = ar.releases || [];
  let releaseFilter = "all";
  main.innerHTML = `
    <div class="section-head">
      <div style="display:flex;align-items:center;gap:12px;">
        <button class="secondary-btn" id="btnBackToArtist">← Назад к ${esc(ar.title)}</button>
        <h2 class="section-title" style="margin:0;">Все релизы · ${esc(ar.title)} (${releases.length})</h2>
      </div>
      <div style="display:flex;gap:6px;">
        <button class="chip active" data-rfilt="all">Все</button>
        <button class="chip" data-rfilt="album">Альбомы</button>
        <button class="chip" data-rfilt="single">Синглы</button>
      </div>
    </div>
    <div class="cards-grid" id="allArtistReleasesGrid"></div>
  `;
  function paint() {
    const grid = document.getElementById("allArtistReleasesGrid");
    const filtered = releases.filter((r) => {
      if (releaseFilter === "all") return true;
      if (releaseFilter === "album") return r.type === "album" || r.type === "ep" || r.type === "compilation" || r.type === "deluxe";
      return r.type === "single";
    });
    grid.innerHTML = filtered.length
      ? filtered
          .map(
            (r) => `
          <div class="media-card" data-open-rel="${esc(r.id)}">
            <div class="card-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div>
            <div class="card-title">${esc(r.title)}</div>
            <div class="card-sub">${esc(r.date)}${r.type ? " · " + esc(r.type) : ""}</div>
          </div>`
          )
          .join("")
      : `<div class="loading-state" style="grid-column:1/-1;">Нет релизов в этой категории</div>`;
    grid.querySelectorAll("[data-open-rel]").forEach((el) => el.addEventListener("click", () => navigate({ type: "release", id: el.dataset.openRel })));
  }
  paint();
  document.getElementById("btnBackToArtist").addEventListener("click", () => navigate({ type: "artist", id: ar.id }));
  main.querySelectorAll("[data-rfilt]").forEach((b) => {
    b.addEventListener("click", () => {
      releaseFilter = b.dataset.rfilt;
      main.querySelectorAll("[data-rfilt]").forEach((x) => x.classList.toggle("active", x === b));
      paint();
    });
  });
}

function renderProfile(main) {
  if (!state.profile) { renderLoginView(main); return; }
  const p = state.profile || {};
  const loc = loadListeningStats();
  const regDate = p.registered ? new Date(Number(p.registered)).toLocaleDateString("ru-RU", { year: "numeric", month: "long", day: "numeric" }) : "—";
  const maskedPhone = p.phone ? p.phone.replace(/(\+\d{2})\d{5}(\d{4})/, "$1•••••$2") : "—";
  const curQ = (state.config.quality || "flac").toLowerCase();
  const qualLabel = curQ === "flac" ? "✦ HiFi FLAC активен" : curQ === "high" ? "✦ HIGH 320 kbps" : "✦ MID 128 kbps";
  const hideExp = !!state.config.hideExplicit;
  const aiOk = isAiReady();

  main.innerHTML = `
    <h2 class="section-title">Профиль</h2>
    <div class="profile-hero">
      <div class="profile-avatar" style="${p.avatar ? `background-image:url('${esc(p.avatar)}')` : ""}"></div>
      <div style="flex:1;min-width:0;">
        <div style="font-size:28px;font-weight:800;letter-spacing:-0.4px;">${esc(p.name || "Пользователь")}</div>
        <div style="font-size:14px;color:var(--text-dim);margin-top:4px;">ID: ${esc(p.id || "—")} · ${esc(p.username || "")}</div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;">
          <button type="button" class="chip ${curQ === "flac" ? "active" : ""} profile-chip-btn" id="profQualityChip" title="Нажми, чтобы переключить качество аудио (FLAC / 320 / 128)">${qualLabel}</button>
          <button type="button" class="chip ${!hideExp ? "active" : ""} profile-chip-btn" id="profExplicitChip" title="Нажми, чтобы скрыть или разрешить 18+ треки в волнах и поиске">${hideExp ? "18+ Скрыт (фильтр вкл)" : "18+ Контент разрешён"}</button>
          <button type="button" class="chip ${aiOk ? "active" : ""} profile-chip-btn" id="profAiChip" title="Открыть настройки ИИ-модели">${aiOk ? `✦ ИИ: ${esc(getAiLabelShort())}` : "✦ Без ИИ · Подключить"}</button>
          <span class="chip" style="cursor:default;">С нами с ${esc(regDate)}</span>
        </div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="secondary-btn" id="btnProfileSettings">⚙ Настройки</button>
        <button class="secondary-btn danger-btn" id="btnProfileLogout">Выйти</button>
      </div>
    </div>

    <div class="np-info-card" style="margin-bottom:26px;">
      <div class="info-label">Данные аккаунта Звук</div>
      <div class="info-facts-grid">
        <div class="info-fact-item"><div class="info-fact-k">Email</div><div class="info-fact-v">${esc(p.email || "—")}</div></div>
        <div class="info-fact-item"><div class="info-fact-k">Телефон</div><div class="info-fact-v">${esc(maskedPhone)}</div></div>
        <div class="info-fact-item"><div class="info-fact-k">Плейлистов</div><div class="info-fact-v">${state.playlists.length}</div></div>
        <div class="info-fact-item"><div class="info-fact-k">Любимых треков</div><div class="info-fact-v">${state.likesCount}</div></div>
        <div class="info-fact-item"><div class="info-fact-k">Любимых артистов</div><div class="info-fact-v">${p.artistsCount || 0}</div></div>
        <div class="info-fact-item"><div class="info-fact-k">Прослушано сегодня</div><div class="info-fact-v">${fmtDurationStats(loc.todaySec)}</div></div>
      </div>
    </div>

    <h3 class="section-title" style="font-size:19px;">Быстрый переход</h3>
    <div class="browse-grid">
      <div class="browse-tile" style="background:linear-gradient(135deg,#2b1f22,#141112);" id="profGoLikes">
        <div class="browse-tile-title">♥ Любимое</div>
        <div class="browse-tile-sub">${state.likesCount} треков</div>
      </div>
      <div class="browse-tile" style="background:linear-gradient(135deg,#25221e,#141210);" id="profGoPl">
        <div class="browse-tile-title">☰ Мои плейлисты</div>
        <div class="browse-tile-sub">${state.playlists.length} плейлистов</div>
      </div>
      <div class="browse-tile" style="background:linear-gradient(135deg,#1e2428,#101315);" id="profGoCol">
        <div class="browse-tile-title">◫ Коллекция и статистика</div>
        <div class="browse-tile-sub">Артисты, альбомы, офлайн FLAC</div>
      </div>
    </div>
  `;
  document.getElementById("btnProfileSettings").addEventListener("click", () => openSettingsModal(false));
  document.getElementById("btnProfileLogout").addEventListener("click", doLogout);
  document.getElementById("profQualityChip").addEventListener("click", async () => {
    const order = ["flac", "high", "mid"];
    const next = order[(order.indexOf((state.config.quality || "flac").toLowerCase()) + 1) % order.length];
    state.config.quality = next;
    document.getElementById("btnQuality").textContent = next.toUpperCase();
    await apiPost("/api/config", { quality: next }).catch(() => {});
    showToast(`Качество аудио: ${next.toUpperCase()}`);
    renderProfile(main);
  });
  document.getElementById("profExplicitChip").addEventListener("click", async () => {
    const nextHide = !state.config.hideExplicit;
    state.config.hideExplicit = nextHide;
    await apiPost("/api/config", { hideExplicit: nextHide }).catch(() => {});
    showToast(nextHide ? "18+ контент скрыт в волнах и рекомендациях" : "18+ контент разрешён");
    renderProfile(main);
  });
  document.getElementById("profAiChip").addEventListener("click", () => openSettingsModal(true));
  document.getElementById("profGoLikes").addEventListener("click", () => navigate({ type: "likes" }));
  document.getElementById("profGoPl").addEventListener("click", () => navigate({ type: "playlists" }));
  document.getElementById("profGoCol").addEventListener("click", () => navigate({ type: "collection" }));
}

function renderLoginView(main) {
  main.innerHTML = `
    <div style="max-width:500px;margin:40px auto;padding:28px;border-radius:20px;background:var(--card-bg);border:1px solid var(--border);display:flex;flex-direction:column;gap:14px;">
      <div style="font-size:24px;font-weight:800;letter-spacing:-0.3px;">Вход в Звук</div>
      <div style="font-size:13.5px;color:var(--text-dim);line-height:1.5;">
        Нажми кнопку ниже — откроется окно СберЗвука. Войди через Сбер ID, и приложение само подхватит твой аккаунт.
      </div>
      <button class="primary-btn" id="btnLoginAuto" style="width:100%;padding:12px 16px;font-size:14px;">✦ Войти через Сбер ID (в приложении)</button>
      <div style="display:flex;align-items:center;gap:10px;margin:4px 0;color:var(--text-muted);font-size:12px;">
        <span style="flex:1;height:1px;background:var(--border);"></span>
        <span>или вручную через браузер</span>
        <span style="flex:1;height:1px;background:var(--border);"></span>
      </div>
      <div style="font-size:12.5px;color:var(--text-dim);line-height:1.45;">
        1. Сначала войди через Сбер ID на <b>zvuk.com</b>.<br/>
        2. Затем открой <code>zvuk.com/api/tiny/profile</code> (убедись, что <code>"is_registered": true</code>) и скопируй <code>"token"</code> или весь JSON.
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="secondary-btn" id="btnLoginOpenSite" style="font-size:12.5px;">↗ 1. Войти на zvuk.com</button>
        <button class="secondary-btn" id="btnLoginOpenZvuk" style="font-size:12.5px;">↗ 2. Открыть /api/tiny/profile</button>
      </div>
      <input class="modal-input" id="loginTokenInput" placeholder="Вставь токен Звука (32 символа) или JSON..." autocomplete="off" />
      <div id="loginErrorMsg" style="font-size:12.5px;color:#d68a8a;min-height:18px;line-height:1.4;"></div>
      <button class="secondary-btn" id="btnLoginSubmit" style="width:100%;">Войти по токену</button>
    </div>
  `;
  const err = document.getElementById("loginErrorMsg");
  const completeLoginWithToken = async (tok) => {
    err.style.color = "var(--text-dim)";
    err.textContent = "Проверяю аккаунт...";
    try {
      await apiPost("/api/config", { token: tok });
      await apiGet("/api/profile");
      showToast("Вы успешно вошли в аккаунт!");
      boot();
    } catch (e) {
      err.style.color = "#d68a8a";
      err.textContent = (e && e.message) ? e.message : "Не удалось войти: проверь правильность токена";
    }
  };
  document.getElementById("btnLoginAuto").addEventListener("click", async () => {
    if (!window.zvukApp || !window.zvukApp.loginWithZvuk) {
      window.zvukApp.openExternal("https://zvuk.com/login");
      return;
    }
    err.style.color = "var(--text-dim)";
    err.textContent = "Ожидаю вход через Сбер ID в открытом окне...";
    try {
      const res = await window.zvukApp.loginWithZvuk();
      if (res && res.ok && res.token) {
        await completeLoginWithToken(res.token);
      } else {
        err.textContent = "";
      }
    } catch (e) {
      err.style.color = "#d68a8a";
      err.textContent = "Не удалось открыть окно входа: " + (e.message || e);
    }
  });
  document.getElementById("btnLoginOpenSite").addEventListener("click", () => {
    window.zvukApp.openExternal("https://zvuk.com/login");
  });
  document.getElementById("btnLoginOpenZvuk").addEventListener("click", () => {
    window.zvukApp.openExternal("https://zvuk.com/api/tiny/profile");
  });
  const submit = async () => {
    const inp = document.getElementById("loginTokenInput");
    const raw = (inp.value || "").trim();
    let tok = raw;
    try {
      const parsed = JSON.parse(raw);
      const r = (parsed && parsed.result) ? parsed.result : parsed;
      if (r && r.is_registered === false) {
        err.style.color = "#d68a8a";
        err.textContent = "Это гостевой JSON (is_registered: false)! Сначала войди через Сбер ID на zvuk.com, затем обнови страницу /api/tiny/profile.";
        return;
      }
      if (r && r.token) tok = r.token;
    } catch (e) {}
    if (!tok || tok.length < 10) {
      err.style.color = "#d68a8a";
      err.textContent = "Вставь корректный токен (или весь JSON со страницы профиля)";
      return;
    }
    await completeLoginWithToken(tok);
  };
  document.getElementById("btnLoginSubmit").addEventListener("click", submit);
  document.getElementById("loginTokenInput").addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
}

async function doLogout() {
  if (!confirm("Выйти из текущего аккаунта Звука?")) return;
  try {
    audio.pause();
    audioA.src = "";
    audioB.src = "";
    await apiPost("/api/logout", {});
    if (window.zvukApp && window.zvukApp.clearAuthSession) {
      await window.zvukApp.clearAuthSession().catch(() => {});
    }
    state.profile = null;
    state.playlists = [];
    state.recentArtists = [];
    state.similarArtists = [];
    state.recentTracks = [];
    state.dailyMixes = [];
    state.moodWaves = [];
    state.newReleases = [];
    state.likesCount = 0;
    state.queue = [];
    state.queueIdx = -1;
    state.currentTrack = null;
    state.playing = false;
    setNowPlayingOpen(false);
    document.getElementById("settingsModal").classList.add("hidden");
    document.getElementById("userPill").innerHTML = `<span>Войти</span>`;
    document.getElementById("sidebarPlaylists").innerHTML = "";
    document.getElementById("likesCountBadge").textContent = "0";
    showToast("Вы вышли из аккаунта");
    renderLoginView(document.getElementById("mainContent"));
  } catch (e) {
    showToast("Ошибка выхода: " + e.message);
  }
}

function renderAllPlaylists(main) {
  main.innerHTML = `
    <div class="section-head">
      <h2 class="section-title" style="margin:0;">Все твои плейлисты</h2>
      <button class="secondary-btn" id="btnAllPlNew">+ Новый плейлист</button>
    </div>
    <div class="cards-grid">
      <div class="media-card" id="cardLikesAll">
        <div class="card-cover" style="${state.likesCover ? `background-image:url('${esc(state.likesCover)}')` : "background:linear-gradient(135deg,#7d4745,#a68b72);display:flex;align-items:center;justify-content:center;font-size:48px;color:#fffaf4;"}">
          ${state.likesCover ? "" : "♥"}
          <button class="card-play-fab" data-play-likes="1">▶</button>
        </div>
        <div class="card-title">Любимое</div>
        <div class="card-sub">${state.likesCount} треков</div>
      </div>
      ${state.playlists
        .map(
          (pl) => `
        <div class="media-card" data-open-pl="${esc(pl.id)}">
          <div class="card-cover" style="${pl.cover ? `background-image:url('${esc(pl.cover)}')` : ""}">
            <button class="card-play-fab" data-play-pl="${esc(pl.id)}">▶</button>
          </div>
          <div class="card-title">${esc(pl.title)}</div>
          <div class="card-sub">${pl.trackCount} треков</div>
        </div>`
        )
        .join("")}
    </div>
  `;
  document.getElementById("btnAllPlNew").addEventListener("click", () => document.getElementById("btnNewPlaylist").click());
  document.getElementById("cardLikesAll").addEventListener("click", (e) => {
    if (e.target.dataset.playLikes) { e.stopPropagation(); playLikesFromStart(); }
    else navigate({ type: "likes" });
  });
  main.querySelectorAll("[data-open-pl]").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.dataset.playPl) { e.stopPropagation(); playPlaylistFromStart(e.target.dataset.playPl); }
      else navigate({ type: "playlist", id: card.dataset.openPl });
    });
  });
}

function renderFactCardHtml(f, idx, isExtra = false) {
  return `
    <div class="fact-card ${isExtra ? "fact-extra" : ""}">
      <div>
        <div class="fact-src">${esc(f.source || "Факт")}</div>
        <div class="fact-text">${esc(f.text)}</div>
      </div>
      <div class="fact-actions">
        ${f.action ? `<button class="fact-btn" data-fact-idx="${idx}" data-fact-slot="1">${esc(f.action.label)}</button>` : ""}
        ${f.secondaryAction ? `<button class="fact-btn" data-fact-idx="${idx}" data-fact-slot="2">${esc(f.secondaryAction.label)}</button>` : ""}
      </div>
    </div>`;
}

function renderFactsHtml(facts, opts = {}) {
  const list = facts || [];
  if (!list.length && !opts.artistId) return "";
  const aiOk = isAiReady();
  return `
    <div class="facts-section" data-facts-initial="${list.length}">
      <div class="section-head" style="margin-top:22px;margin-bottom:10px;">
        <h3 class="section-title" style="font-size:19px;margin:0;">Факты и истории</h3>
      </div>
      <div class="facts-strip">
        ${list.map((f, idx) => renderFactCardHtml(f, idx, false)).join("")}
      </div>
      ${
        opts.artistId
          ? `<div class="facts-footer">
               ${
                 aiOk
                   ? `<button class="secondary-btn" data-more-facts="${esc(opts.artistId)}" style="padding:6px 14px;font-size:12.5px;">✦ + Ещё факты</button>`
                   : `<button type="button" class="ai-gate-inline" data-facts-ai-setup="1">✦ Подключить ИИ для новых фактов →</button>`
               }
               <button class="secondary-btn hidden" data-less-facts="1" style="padding:6px 14px;font-size:12.5px;">↑ Меньше</button>
             </div>`
          : ""
      }
    </div>`;
}

function bindFactsEvents(container, facts, opts = {}) {
  const list = facts || [];
  const section = container.querySelector(".facts-section") || container;
  const initialCount = Number(section.dataset.factsInitial ?? list.length);

  function updateLessBtn() {
    const lessBtn = section.querySelector("[data-less-facts]");
    if (!lessBtn) return;
    const hasExtra = section.querySelectorAll(".fact-card.fact-extra").length > 0;
    lessBtn.classList.toggle("hidden", !hasExtra);
  }

  function bindButtons(root) {
    root.querySelectorAll("[data-fact-idx]").forEach((btn) => {
      if (btn.dataset.factBound) return;
      btn.dataset.factBound = "1";
      btn.addEventListener("click", () => {
        const f = list[Number(btn.dataset.factIdx)];
        if (!f) return;
        const act = btn.dataset.factSlot === "2" ? f.secondaryAction : f.action;
        if (!act) return;
        if (act.type === "play_track" && act.track) {
          state.waveActive = false;
          state.waveSourceView = null;
          state.waveLabel = act.track.artists;
          playQueue([act.track], 0);
        } else if (act.type === "wave_track") {
          startTrackWave(act.id, act.title);
        } else if (act.type === "open_release") {
          setNowPlayingOpen(false);
          navigate({ type: "release", id: act.id });
        } else if (act.type === "open_artist") {
          setNowPlayingOpen(false);
          navigate({ type: "artist", id: act.id });
        } else if (act.type === "wave_artist") {
          state.waveMode = "balanced";
          state.waveMood = "any";
          state.waveActivity = "any";
          state.waveGenre = "any";
          state.waveSeedArtistId = act.id;
          state.waveSeedTrackId = null;
          state.waveLabel = `Волна по артисту · ${act.title || ""}`;
          startWave(true);
        }
      });
    });
  }
  bindButtons(container);
  updateLessBtn();

  const aiSetupBtn = section.querySelector("[data-facts-ai-setup]");
  if (aiSetupBtn && !aiSetupBtn.dataset.bound) {
    aiSetupBtn.dataset.bound = "1";
    aiSetupBtn.addEventListener("click", () => {
      setNowPlayingOpen(false);
      openSettingsModal(true);
    });
  }

  const lessBtn = section.querySelector("[data-less-facts]");
  if (lessBtn && !lessBtn.dataset.bound) {
    lessBtn.dataset.bound = "1";
    lessBtn.addEventListener("click", () => {
      const strip = section.querySelector(".facts-strip");
      if (!strip) return;
      strip.querySelectorAll(".fact-card.fact-extra").forEach((c) => c.remove());
      if (list.length > initialCount) list.splice(initialCount);
      updateLessBtn();
      strip.scrollTo({ left: 0, behavior: "smooth" });
    });
  }

  const moreBtn = section.querySelector("[data-more-facts]");
  if (moreBtn && !moreBtn.dataset.bound) {
    moreBtn.dataset.bound = "1";
    moreBtn.addEventListener("click", async () => {
      if (!isAiReady()) {
        setNowPlayingOpen(false);
        openSettingsModal(true);
        return;
      }
      const aid = moreBtn.dataset.moreFacts;
      if (!aid || moreBtn.disabled) return;
      moreBtn.disabled = true;
      const origTxt = moreBtn.textContent;
      moreBtn.textContent = "✦ Генерирую...";
      try {
        const res = await apiPost("/api/artist-more-facts", {
          artistId: aid,
          existing: list.map((x) => x.text),
        });
        const fresh = res.facts || [];
        const strip = section.querySelector(".facts-strip");
        if (fresh.length && strip) {
          const startIdx = list.length;
          fresh.forEach((f, i) => {
            list.push(f);
            strip.insertAdjacentHTML("beforeend", renderFactCardHtml(f, startIdx + i, true));
          });
          bindButtons(strip);
          updateLessBtn();
          strip.scrollTo({ left: strip.scrollWidth, behavior: "smooth" });
          showToast(`Добавлено фактов: ${fresh.length}`);
        } else {
          showToast("Новые факты не нашлись");
        }
      } catch (e) {
        showToast("Не удалось сгенерировать факты");
      }
      moreBtn.disabled = false;
      moreBtn.textContent = origTxt;
    });
  }
}

function launchCategoryTag(tag, seedCtx = null) {
  if (!tag) return;
  navigate({
    type: "tag",
    tag,
    seedTracks: seedCtx && Array.isArray(seedCtx.tracks) ? seedCtx.tracks.slice(0, 6) : [],
    seedTitle: seedCtx && seedCtx.title ? seedCtx.title : "",
  });
}

async function renderTagView(main, view, myGen = state.viewGen) {
  const tag = view.tag || { label: "Подборка" };
  main.innerHTML = `<div class="loading-state">Собираю подборку по тегу «#${esc(tag.label)}»...</div>`;
  try {
    const data = await apiPost("/api/tag-playlist", {
      label: tag.label,
      mode: tag.mode || "balanced",
      mood: tag.mood || "any",
      activity: tag.activity || "any",
      genre: tag.genre || "any",
      language: tag.language || "any",
      seedTracks: view.seedTracks || [],
      seedTitle: view.seedTitle || "",
    });
    if (myGen !== state.viewGen) return;
    const tracks = data.tracks || [];
    main.innerHTML = `
      <div class="detail-head">
        <div class="detail-cover" style="${data.cover ? `background-image:url('${esc(data.cover)}')` : ""}"></div>
        <div class="detail-info">
          <div class="detail-type">Подборка по тегу</div>
          <div class="detail-title">${esc(data.title || ("#" + tag.label))}</div>
          <div class="detail-meta">${esc(data.subtitle || "")} · ${tracks.length} треков</div>
          <div class="detail-actions">
            <button class="primary-btn" id="btnTagPlayAll">▶ Слушать</button>
            <button class="secondary-btn" id="btnTagWave">◉ Волна по тегу</button>
            <button class="secondary-btn" id="btnTagSearch">⌕ Искать «${esc(tag.label)}»</button>
          </div>
        </div>
      </div>
      <div class="track-list" id="tagTrackList"></div>
    `;
    const box = document.getElementById("tagTrackList");
    box.innerHTML = tracks.length ? buildTrackRowsHtml(tracks, 0) : `<div class="loading-state">Треки по тегу не найдены</div>`;
    bindTrackRowEvents(box, tracks, `#${tag.label}`, { sourceView: view });
    document.getElementById("btnTagPlayAll").addEventListener("click", () => {
      if (!tracks.length) return;
      state.waveActive = false;
      state.waveSourceView = view;
      state.waveLabel = `#${tag.label}`;
      playQueue(tracks, 0);
    });
    document.getElementById("btnTagWave").addEventListener("click", () => {
      state.waveMode = tag.mode || "balanced";
      state.waveMood = tag.mood || "any";
      state.waveActivity = tag.activity || "any";
      state.waveGenre = tag.genre || "any";
      state.waveLanguage = tag.language || "any";
      state.waveSeedArtistId = null;
      state.waveSeedArtistIds = null;
      state.waveSeedTrackId = tracks[0] ? tracks[0].id : null;
      state.waveLabel = `Волна · #${tag.label}`;
      startWave(true);
    });
    document.getElementById("btnTagSearch").addEventListener("click", () => {
      document.getElementById("globalSearch").value = tag.label;
      navigate({ type: "search", query: tag.label });
    });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

function renderTagsHtml(tags) {
  if (!tags || !tags.length) return "";
  return `<div class="fc-tags">${tags.map((t, i) => `<button class="fc-tag" data-tag-idx="${i}">${esc(t.label)}</button>`).join("")}</div>`;
}

function bindTagsEvents(container, tags, seedCtx = null) {
  if (!tags || !tags.length) return;
  container.querySelectorAll("[data-tag-idx]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      launchCategoryTag(tags[Number(btn.dataset.tagIdx)], seedCtx);
    });
  });
}

let feedCleanupScroll = null;
function mountInfiniteFeed(main, listEl, loaderEl, viewType) {
  if (feedCleanupScroll) { feedCleanupScroll(); feedCleanupScroll = null; }
  const seenIds = [];
  let loadingMore = false;

  async function openCardTarget(item, autoPlay = false) {
    if (item.cardType === "artist") {
      if (autoPlay) {
        state.waveMode = "artist_only";
        state.waveMood = "any"; state.waveActivity = "any"; state.waveGenre = "any"; state.waveLanguage = "any";
        state.waveSeedArtistId = item.targetId; state.waveSeedTrackId = null;
        state.waveLabel = `Только ${item.title}`;
        startWave(true);
      } else {
        navigate({ type: "artist", id: item.targetId });
      }
    } else if (item.cardType === "release") {
      if (autoPlay) {
        try {
          const rel = await apiGet(`/api/release/${encodeURIComponent(item.targetId)}`);
          if (rel.tracks && rel.tracks.length) {
            state.waveActive = false; state.waveSourceView = { type: "release", id: item.targetId }; state.waveLabel = rel.title;
            playQueue(rel.tracks, 0);
            return;
          }
        } catch (e) {}
      }
      navigate({ type: "release", id: item.targetId });
    } else if (item.cardType === "mix") {
      if (autoPlay) {
        try {
          const mx = await apiGet(`/api/mix/${encodeURIComponent(item.targetId)}`);
          if (mx.tracks && mx.tracks.length) {
            state.waveActive = false; state.waveSourceView = { type: "mix", id: item.targetId }; state.waveLabel = mx.title;
            playQueue(mx.tracks, 0);
            return;
          }
        } catch (e) {}
      }
      navigate({ type: "mix", id: item.targetId });
    } else {
      if (!autoPlay && item.seedArtistId) {
        navigate({ type: "artist", id: item.seedArtistId });
        return;
      }
      startTrackWave(item.targetId, item.title);
    }
  }

  async function appendBatch() {
    if (loadingMore || state.currentView.type !== viewType) return;
    loadingMore = true;
    if (loaderEl) loaderEl.style.display = "";
    try {
      const data = await apiGet(`/api/feed?exclude=${encodeURIComponent(seenIds.slice(-120).join(","))}`);
      const items = data.items || [];
      if (!items.length) {
        if (loaderEl) loaderEl.textContent = "Пока всё — попробуй обновить чуть позже";
        loadingMore = false;
        return;
      }
      for (const item of items) {
        seenIds.push(item.id);
        const slides = item.slides && item.slides.length ? item.slides : [item];
        const totalSlides = slides.length + 1; // +1 for End CTA slide!
        const isArtist = item.cardType === "artist";
        const card = document.createElement("div");
        card.className = "feed-carousel-card";
        card.innerHTML = `
          <div class="fc-viewport">
            <div class="fc-track">
              ${slides
                .map(
                  (sl, si) => `
                <div class="fc-slide" style="${sl.cover ? `background-image:url('${esc(sl.cover)}')` : ""};cursor:pointer;" data-sidx="${si}">
                  <div class="fc-slide-top">
                    <div class="fc-slide-label" data-sopen="${si}" title="Открыть альбом / артиста">${esc(sl.artists)} — ${esc(sl.title)}</div>
                    <button class="icon-btn small" data-smore="${si}" title="Действия с треком" style="color:#fff;">⋯</button>
                  </div>
                  <div class="fc-slide-bottom">
                    <button class="fc-frag-pill" data-sfrag="${si}">ılı Слушать фрагмент</button>
                  </div>
                </div>`
                )
                .join("")}
              <div class="fc-end-slide" data-end-open="1">
                <div class="fc-end-cover ${isArtist ? "round" : ""}" style="${item.cover ? `background-image:url('${esc(item.cover)}')` : ""}"></div>
                <div class="fc-end-title">${esc(item.title)}</div>
                <div class="fc-end-sub">${esc(item.subtitle || "")}</div>
                <div class="fc-end-actions">
                  <button class="fc-end-cta" data-end-play="1">▶ ${esc(item.ctaLabel || "Слушать")}</button>
                  <button class="fc-end-open" data-end-nav="1">Открыть ›</button>
                </div>
              </div>
            </div>
            <button class="fc-nav-btn prev hidden" data-fc-prev="1" title="Предыдущий фрагмент">‹</button>
            <button class="fc-nav-btn next" data-fc-next="1" title="Следующий фрагмент">›</button>
            <div class="fc-dots">
              ${Array.from({ length: totalSlides }, (_, di) => `<span class="fc-dot ${di === 0 ? "active" : ""}"></span>`).join("")}
            </div>
          </div>
          <div class="fc-footer">
            <div class="fc-footer-meta">
              <div class="fc-title" data-fc-open="1">${esc(item.title)}</div>
              <div class="fc-sub">${esc(item.subtitle || "")}</div>
              ${renderTagsHtml(item.tags)}
            </div>
            <button class="fc-play-big" data-fc-play="1" title="Слушать полностью">▶</button>
          </div>
        `;

        const trackEl = card.querySelector(".fc-track");
        const prevBtn = card.querySelector("[data-fc-prev]");
        const nextBtn = card.querySelector("[data-fc-next]");
        const dots = card.querySelectorAll(".fc-dot");
        let curSlide = 0;

        function syncCarouselUI() {
          const w = trackEl.clientWidth || 1;
          curSlide = Math.max(0, Math.min(totalSlides - 1, Math.round(trackEl.scrollLeft / w)));
          dots.forEach((d, idx) => d.classList.toggle("active", idx === curSlide));
          prevBtn.classList.toggle("hidden", curSlide <= 0);
          nextBtn.classList.toggle("hidden", curSlide >= totalSlides - 1);
        }
        trackEl.addEventListener("scroll", syncCarouselUI, { passive: true });
        prevBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          trackEl.scrollTo({ left: Math.max(0, curSlide - 1) * trackEl.clientWidth, behavior: "smooth" });
        });
        nextBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          trackEl.scrollTo({ left: Math.min(totalSlides - 1, curSlide + 1) * trackEl.clientWidth, behavior: "smooth" });
        });

        card.querySelectorAll("[data-sfrag]").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            const si = Number(btn.dataset.sfrag);
            const ordered = slides.slice(si).concat(slides.slice(0, si));
            openTrailerPopup(ordered, item.title, item.cover, () => openCardTarget(item, true));
          });
        });
        card.querySelectorAll("[data-smore]").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            const sl = slides[Number(btn.dataset.smore)];
            if (sl) openTrackContextMenu(e.clientX, e.clientY, sl);
          });
        });
        card.querySelectorAll("[data-sopen]").forEach((el) => {
          el.addEventListener("click", (e) => {
            e.stopPropagation();
            const sl = slides[Number(el.dataset.sopen)];
            if (sl && sl.releaseId) navigate({ type: "release", id: sl.releaseId });
            else if (sl && sl.artistIds && sl.artistIds[0]) navigate({ type: "artist", id: sl.artistIds[0] });
            else openCardTarget(item, false);
          });
        });
        card.querySelectorAll(".fc-slide").forEach((slEl) => {
          slEl.addEventListener("click", (e) => {
            if (e.target.closest("button") || e.target.closest("[data-sopen]")) return;
            openCardTarget(item, false);
          });
        });
        card.querySelector("[data-end-open]").addEventListener("click", (e) => {
          if (e.target.closest("[data-end-play]")) return;
          openCardTarget(item, false);
        });
        card.querySelector("[data-end-nav]").addEventListener("click", (e) => {
          e.stopPropagation();
          openCardTarget(item, false);
        });
        card.querySelector("[data-end-play]").addEventListener("click", (e) => {
          e.stopPropagation();
          openCardTarget(item, true);
        });
        card.querySelector("[data-fc-play]").addEventListener("click", (e) => {
          e.stopPropagation();
          openCardTarget(item, true);
        });
        card.querySelector(".fc-footer-meta").addEventListener("click", (e) => {
          if (e.target.closest(".fc-tag")) return;
          openCardTarget(item, false);
        });
        bindTagsEvents(card, item.tags, { tracks: slides, title: item.title });
        listEl.appendChild(card);
      }
    } catch (e) {}
    if (loaderEl) loaderEl.style.display = "none";
    loadingMore = false;
  }

  appendBatch();
  const onScroll = () => {
    if (state.currentView.type !== viewType) return;
    if (main.scrollTop + main.clientHeight >= main.scrollHeight - 450) {
      appendBatch();
    }
  };
  main.addEventListener("scroll", onScroll);
  feedCleanupScroll = () => main.removeEventListener("scroll", onScroll);
}

async function renderFeed(main) {
  main.innerHTML = `
    <div class="section-head">
      <h2 class="section-title" style="margin:0;">Лента открытий</h2>
      <span style="font-size:13px;color:var(--text-dim);">Бесконечный поток новых треков</span>
    </div>
    <div class="feed-list" id="feedList"></div>
    <div class="loading-state" id="feedLoader">Загружаю треки для ленты...</div>
  `;
  mountInfiniteFeed(main, document.getElementById("feedList"), document.getElementById("feedLoader"), "feed");
}

async function renderCollection(main, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю коллекцию и статистику...</div>`;
  try {
    const data = await apiGet("/api/collection");
    if (myGen !== state.viewGen) return;
    const st = data.stats || {};
    const loc = loadListeningStats();
    const topPlayed = Object.values(loc.trackPlays || {}).sort((a, b) => b.count - a.count).slice(0, 3);
    let activeTab = "artists";

    main.innerHTML = `
      <h2 class="section-title">Про вас сегодня</h2>
      <div class="stats-banner">
        <div class="stat-tile clickable" id="statHistToday"><div class="stat-val">${fmtDurationStats(loc.todaySec)}</div><div class="stat-lbl">Прослушано сегодня ›</div></div>
        <div class="stat-tile clickable" id="statHistTotal"><div class="stat-val">${fmtDurationStats(loc.totalSec)}</div><div class="stat-lbl">Всего времени в приложении ›</div></div>
        <div class="stat-tile clickable" id="statHistTracks"><div class="stat-val">${loc.todayTracks} / ${loc.totalTracks}</div><div class="stat-lbl">Треков сегодня / всего ›</div></div>
        <div class="stat-tile clickable" id="statLikesTile"><div class="stat-val">${st.likesCount || 0}</div><div class="stat-lbl">Любимых треков ›</div></div>
        <div class="stat-tile clickable" id="statFlacTile"><div class="stat-val">${st.flacPercent || 0}%</div><div class="stat-lbl">Недавних в FLAC HiFi ›</div></div>
        <div class="stat-tile clickable" id="statTopArtistTile"><div class="stat-val" style="font-size:18px;">${esc(st.topRecentArtist || "—")}</div><div class="stat-lbl">Чаще всего слушаешь ›</div></div>
      </div>
      ${
        topPlayed.length
          ? `<div class="np-info-card" style="margin-bottom:26px;">
               <div class="info-label">Твой топ прослушиваний в приложении</div>
               ${topPlayed
                 .map(
                   (t, i) => `
                 <div class="queue-item" data-top-play="${i}" style="padding:7px 8px;">
                   <span style="color:var(--accent);font-weight:800;width:24px;flex-shrink:0;">#${i + 1}</span>
                   <span class="top-link" data-top-rel="${i}" title="Открыть альбом" style="font-weight:700;cursor:pointer;">${esc(t.title)}</span>
                   <span style="color:var(--text-dim);">—</span>
                   <span class="top-link" data-top-art="${i}" title="Открыть исполнителя" style="color:var(--text-dim);cursor:pointer;">${esc(t.artists)}</span>
                   <span style="margin-left:auto;font-size:12px;color:var(--text-dim);">${t.count}×</span>
                 </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }

      <div class="section-head">
        <h2 class="section-title" style="margin:0;">Моя коллекция</h2>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="chip active" data-ctab="artists">Артисты (${(data.artists || []).length})</button>
          <button class="chip" data-ctab="releases">Альбомы (${(data.releases || []).length})</button>
          <button class="chip" data-ctab="downloads">Скачанные (${(data.downloads || []).length})</button>
          <button class="chip" data-ctab="hidden">Скрытые (${(data.hiddenTracks || []).length})</button>
        </div>
      </div>
      <div id="collectionBody"></div>
    `;

    function paintTab() {
      const box = document.getElementById("collectionBody");
      if (activeTab === "artists") {
        const arr = data.artists || [];
        box.innerHTML = arr.length
          ? `<div class="cards-grid">${arr.map((a) => `<div class="media-card" data-open-artist="${esc(a.id)}"><div class="card-cover round" style="${a.image ? `background-image:url('${esc(a.image)}')` : ""}"></div><div class="card-title" style="text-align:center;">${esc(a.title)}</div></div>`).join("")}</div>`
          : `<div class="loading-state">Нет любимых артистов — подпишись на странице любого исполнителя</div>`;
        box.querySelectorAll("[data-open-artist]").forEach((el) => el.addEventListener("click", () => navigate({ type: "artist", id: el.dataset.openArtist })));
      } else if (activeTab === "releases") {
        const arr = data.releases || [];
        box.innerHTML = arr.length
          ? `<div class="cards-grid">${arr.map((r) => `<div class="media-card" data-open-rel="${esc(r.id)}"><div class="card-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div><div class="card-title">${esc(r.title)}</div><div class="card-sub">${esc(r.artists)} ${r.date ? "· " + esc(r.date) : ""}</div></div>`).join("")}</div>`
          : `<div class="loading-state">Нет сохранённых альбомов</div>`;
        box.querySelectorAll("[data-open-rel]").forEach((el) => el.addEventListener("click", () => navigate({ type: "release", id: el.dataset.openRel })));
      } else if (activeTab === "downloads") {
        const arr = data.downloads || [];
        if (!arr.length) {
          box.innerHTML = `<div class="loading-state">Пока нет скачанных треков. Нажми правой кнопкой на любой трек → «⬇ Скачать (FLAC / офлайн)»</div>`;
        } else {
          box.innerHTML = `<div class="track-list" id="dlTracks"></div>`;
          const tbox = document.getElementById("dlTracks");
          tbox.innerHTML = buildTrackRowsHtml(arr, 0);
          bindTrackRowEvents(tbox, arr, "Офлайн-загрузки");
        }
      } else if (activeTab === "hidden") {
        const arr = data.hiddenTracks || [];
        if (!arr.length) {
          box.innerHTML = `<div class="loading-state">Нет скрытых треков</div>`;
        } else {
          box.innerHTML = `<div class="track-list" id="hidTracks"></div>`;
          const tbox = document.getElementById("hidTracks");
          tbox.innerHTML = buildTrackRowsHtml(arr, 0, { editable: true });
          bindTrackRowEvents(tbox, arr, "Скрытые треки", {
            onRemove: async (tid) => {
              await apiPost("/api/unhide", { trackId: tid });
              data.hiddenTracks = data.hiddenTracks.filter((x) => x.id !== tid);
              showToast("Трек возвращён из скрытых");
              paintTab();
            },
          });
        }
      }
    }
    paintTab();

    ["statHistToday", "statHistTotal", "statHistTracks"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("click", () => navigate({ type: "history" }));
    });
    const likesTile = document.getElementById("statLikesTile");
    if (likesTile) likesTile.addEventListener("click", () => navigate({ type: "likes" }));
    const flacTile = document.getElementById("statFlacTile");
    if (flacTile) flacTile.addEventListener("click", () => navigate({ type: "flac-tracks" }));
    const topArTile = document.getElementById("statTopArtistTile");
    if (topArTile && st.topRecentArtistId) {
      topArTile.addEventListener("click", () => navigate({ type: "artist", id: st.topRecentArtistId }));
    }
    main.querySelectorAll("[data-top-play]").forEach((el) => {
      el.addEventListener("click", async (e) => {
        const idx = Number(el.dataset.topPlay);
        const t = topPlayed[idx];
        if (!t || !t.id) return;
        if (e.target.dataset.topRel !== undefined) {
          e.stopPropagation();
          if (t.releaseId) { navigate({ type: "release", id: t.releaseId }); return; }
          const info = await fetchTrackInfo(t.id);
          if (info && info.releaseId) { navigate({ type: "release", id: info.releaseId }); return; }
          return;
        }
        if (e.target.dataset.topArt !== undefined) {
          e.stopPropagation();
          const list = getArtistsListForItem(t);
          if (list.length > 1 || (list.length === 1 && !String(t.artists || "").includes(","))) {
            openArtistOrPicker(e, t, false);
            return;
          }
          const info = await fetchTrackInfo(t.id);
          if (info && info.artistsList && info.artistsList.length) {
            t.artistsList = info.artistsList;
            openArtistOrPicker(e, t, false);
            return;
          }
          if (info && info.artistId) { navigate({ type: "artist", id: info.artistId }); return; }
          if (list.length) openArtistOrPicker(e, t, false);
          return;
        }
        state.waveActive = false;
        state.waveSourceView = { type: "collection" };
        state.waveLabel = "Твой топ";
        playQueue([t], 0);
      });
    });

    main.querySelectorAll("[data-ctab]").forEach((b) => {
      b.addEventListener("click", () => {
        activeTab = b.dataset.ctab;
        main.querySelectorAll("[data-ctab]").forEach((x) => x.classList.toggle("active", x === b));
        paintTab();
      });
    });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function hideTrackAction(tid) {
  try {
    await apiPost("/api/hide", { trackId: tid });
    showToast("Трек скрыт из рекомендаций и волн");
    if (state.currentTrack && state.currentTrack.id === tid) playNext();
  } catch (e) {
    showToast("Не удалось скрыть трек");
  }
}

async function downloadTrackAction(tr) {
  showToast(`Скачиваю «${tr.title}»...`);
  try {
    const res = await apiPost("/api/download", { trackId: tr.id, quality: state.config.quality || "flac" });
    showToast(`Скачано (${(res.quality || "flac").toUpperCase()}): ${tr.title}`);
  } catch (e) {
    showToast("Ошибка скачивания: " + e.message);
  }
}

function formatHistoryDayLabel(dateStr) {
  if (!dateStr || dateStr === "earlier") return "Ранее";
  const today = new Date();
  const yest = new Date(today.getTime() - 86400000);
  const tStr = today.toLocaleDateString("sv-SE");
  const yStr = yest.toLocaleDateString("sv-SE");
  if (dateStr === tStr) return "Сегодня";
  if (dateStr === yStr) return "Вчера";
  const parts = dateStr.split("-");
  if (parts.length === 3) {
    const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (!isNaN(dt.getTime())) {
      const sameYear = dt.getFullYear() === today.getFullYear();
      return dt.toLocaleDateString("ru-RU", sameYear ? { day: "numeric", month: "long" } : { day: "numeric", month: "long", year: "numeric" });
    }
  }
  return dateStr;
}

let historyLegacyMigrated = false;

async function renderHistoryView(main, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю полную историю прослушиваний (ПК + телефон)...</div>`;
  try {
    if (!historyLegacyMigrated) {
      historyLegacyMigrated = true;
      const legacy = loadPcHistory();
      if (legacy.length) {
        await apiPost("/api/history/import", { tracks: legacy }).catch(() => {});
      }
    }
    const sync = await apiGet("/api/sync-history?limit=1500");
    if (myGen !== state.viewGen) return;
    const allTracks = (sync.tracks || []).map((t) => ({
      ...t,
      date: t.date || (t.playedAt && t.playedAt.length >= 10 ? t.playedAt.slice(0, 10) : "earlier"),
    }));

    const dayOrder = [];
    const byDay = new Map();
    for (const tr of allTracks) {
      const d = tr.date || "earlier";
      if (!byDay.has(d)) {
        byDay.set(d, []);
        dayOrder.push(d);
      }
      byDay.get(d).push(tr);
    }

    let activeDay = "all";
    main.innerHTML = `
      <div class="section-head">
        <div style="display:flex;align-items:center;gap:12px;">
          <button class="secondary-btn" id="btnBackColHist">← Коллекция</button>
          <h2 class="section-title" style="margin:0;">История прослушиваний (${allTracks.length})</h2>
        </div>
        <button class="primary-btn" id="btnPlayHistAll">▶ Слушать всё</button>
      </div>
      ${
        dayOrder.length > 1
          ? `<div class="history-day-chips" id="histDayChips">
               <button class="chip active" data-hday="all">Все дни (${allTracks.length})</button>
               ${dayOrder.slice(0, 14).map((d) => `<button class="chip" data-hday="${esc(d)}">${esc(formatHistoryDayLabel(d))} (${byDay.get(d).length})</button>`).join("")}
             </div>`
          : ""
      }
      <div id="histDaysWrap"></div>
    `;

    function paintHistory() {
      const wrap = document.getElementById("histDaysWrap");
      if (!allTracks.length) {
        wrap.innerHTML = `<div class="loading-state">История пуста</div>`;
        return;
      }
      const daysToShow = activeDay === "all" ? dayOrder : dayOrder.filter((d) => d === activeDay);
      wrap.innerHTML = daysToShow
        .map((d) => {
          const list = byDay.get(d) || [];
          return `
            <div class="history-day-section" data-day-sec="${esc(d)}">
              <div class="history-day-head">
                <span>${esc(formatHistoryDayLabel(d))}</span>
                <span class="history-day-count">${list.length} треков</span>
              </div>
              <div class="track-list" data-day-list="${esc(d)}">${buildTrackRowsHtml(list, 0)}</div>
            </div>
          `;
        })
        .join("");

      daysToShow.forEach((d) => {
        const list = byDay.get(d) || [];
        const box = wrap.querySelector(`[data-day-list="${CSS.escape(d)}"]`);
        if (box) bindTrackRowEvents(box, list, `История · ${formatHistoryDayLabel(d)}`, { sourceView: { type: "history" } });
      });
    }

    paintHistory();
    const chipsWrap = document.getElementById("histDayChips");
    if (chipsWrap) {
      chipsWrap.querySelectorAll("[data-hday]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeDay = btn.dataset.hday;
          chipsWrap.querySelectorAll("[data-hday]").forEach((b) => b.classList.toggle("active", b.dataset.hday === activeDay));
          paintHistory();
        });
      });
    }
    document.getElementById("btnBackColHist").addEventListener("click", () => navigate({ type: "collection" }));
    document.getElementById("btnPlayHistAll").addEventListener("click", () => {
      const list = activeDay === "all" ? allTracks : (byDay.get(activeDay) || []);
      if (list.length) {
        state.waveActive = false;
        state.waveSourceView = { type: "history" };
        state.waveLabel = "История";
        playQueue(list, 0);
      }
    });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function renderFlacView(main, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Собираю треки в качестве FLAC HiFi...</div>`;
  try {
    const data = await apiGet("/api/flac-tracks");
    if (myGen !== state.viewGen) return;
    const tracks = data.tracks || [];
    main.innerHTML = `
      <div class="section-head">
        <div style="display:flex;align-items:center;gap:12px;">
          <button class="secondary-btn" id="btnBackColFlac">← Коллекция</button>
          <h2 class="section-title" style="margin:0;">Треки в FLAC HiFi (${tracks.length})</h2>
        </div>
        <button class="primary-btn" id="btnPlayFlacAll">▶ Слушать всё</button>
      </div>
      <div class="track-list" id="flacTrackList"></div>
    `;
    const box = document.getElementById("flacTrackList");
    box.innerHTML = tracks.length ? buildTrackRowsHtml(tracks, 0) : `<div class="loading-state">FLAC треки не найдены</div>`;
    bindTrackRowEvents(box, tracks, "FLAC HiFi");
    document.getElementById("btnBackColFlac").addEventListener("click", () => navigate({ type: "collection" }));
    document.getElementById("btnPlayFlacAll").addEventListener("click", () => { if (tracks.length) { state.waveActive = false; state.waveLabel = "FLAC HiFi"; playQueue(tracks, 0); } });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

function renderSynthesisBoxHtml(prefix = "rec") {
  return `
    <div class="synth-box">
      <div class="section-head" style="margin-bottom:4px;">
        <h3 class="section-title" style="font-size:18px;margin:0;">✦ Синтез двух артистов</h3>
        <button class="primary-btn" id="${prefix}RunSynth" style="padding:8px 18px;font-size:13px;">Синтезировать</button>
      </div>
      <div style="font-size:13px;color:var(--text-dim);">Выбери двух артистов из недавних или найди любого через поиск ниже</div>
      <div class="synth-search-wrap" style="margin-top:10px;">
        <div class="prompt-wave-row" style="margin-top:0;">
          <input class="prompt-wave-input" id="${prefix}SynthInp" placeholder="Начни вводить имя артиста..." autocomplete="off" style="padding:8px 14px;font-size:13px;" />
          <button class="secondary-btn" id="${prefix}SynthSearchBtn" style="padding:7px 14px;font-size:12.5px;">Найти</button>
        </div>
        <div class="synth-drop hidden" id="${prefix}SynthDrop"></div>
      </div>
      <div id="${prefix}SynthSelLine" style="font-size:12.5px;color:var(--accent-bright);margin-top:10px;font-weight:600;"></div>
      <div class="synth-picks" id="${prefix}SynthPicks"></div>
    </div>`;
}

function bindSynthesisBox(main, prefix = "rec") {
  const synthBtn = document.getElementById(`${prefix}RunSynth`);
  if (!synthBtn) return;
  const pool = [...state.recentArtists.slice(0, 12)];
  const picked = pool.slice(0, 2).map((a) => ({ id: String(a.id), title: a.title }));
  const drop = document.getElementById(`${prefix}SynthDrop`);
  const sInp = document.getElementById(`${prefix}SynthInp`);

  function selectArtist(aid, name, forceAdd = false) {
    const sId = String(aid);
    const idx = picked.findIndex((x) => x.id === sId);
    if (idx >= 0) {
      if (!forceAdd) picked.splice(idx, 1);
    } else {
      if (picked.length >= 2) picked.shift();
      picked.push({ id: sId, title: name });
    }
    if (!pool.some((x) => String(x.id) === sId)) pool.unshift({ id: sId, title: name });
    paintSynth();
  }

  function paintSynth() {
    const picksBox = document.getElementById(`${prefix}SynthPicks`);
    const selLine = document.getElementById(`${prefix}SynthSelLine`);
    if (selLine) {
      selLine.textContent = picked.length ? `Выбрано (${picked.length}/2): ${picked.map((x) => x.title).join(" × ")}` : "Выбери двух артистов";
    }
    const pSet = new Set(picked.map((x) => x.id));
    picksBox.innerHTML = pool
      .map((a) => `<button class="chip ${pSet.has(String(a.id)) ? "active" : ""}" data-sa="${esc(a.id)}" data-sn="${esc(a.title)}">${esc(a.title)}</button>`)
      .join("");
    picksBox.querySelectorAll("[data-sa]").forEach((btn) => {
      btn.addEventListener("click", () => selectArtist(btn.dataset.sa, btn.dataset.sn));
    });
  }
  paintSynth();

  let synthTimer = null;
  async function doSynthSearch() {
    const q = sInp.value.trim();
    if (q.length < 2) { drop.classList.add("hidden"); return; }
    try {
      const res = await apiGet(`/api/quick-search?q=${encodeURIComponent(q)}`);
      const found = res.artists || [];
      if (!found.length) {
        drop.innerHTML = `<div style="padding:10px;font-size:12.5px;color:var(--text-dim);">Артисты не найдены</div>`;
        drop.classList.remove("hidden");
        return;
      }
      drop.innerHTML = found
        .map((a) => `<div class="qs-item" data-sd-id="${esc(a.id)}" data-sd-name="${esc(a.title)}"><div class="qs-thumb round" style="${a.image ? `background-image:url('${esc(a.image)}')` : ""}"></div><div class="qs-meta"><div class="qs-title">${esc(a.title)}</div><div class="qs-sub">Нажми, чтобы выбрать</div></div></div>`)
        .join("");
      drop.classList.remove("hidden");
      drop.querySelectorAll("[data-sd-id]").forEach((el) => {
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          selectArtist(el.dataset.sdId, el.dataset.sdName, true);
          sInp.value = "";
          drop.classList.add("hidden");
        });
      });
    } catch (e) {}
  }

  sInp.addEventListener("input", () => {
    clearTimeout(synthTimer);
    if (sInp.value.trim().length < 2) { drop.classList.add("hidden"); return; }
    synthTimer = setTimeout(doSynthSearch, 240);
  });
  sInp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); doSynthSearch(); }
    else if (e.key === "Escape") drop.classList.add("hidden");
  });
  document.getElementById(`${prefix}SynthSearchBtn`).addEventListener("click", (e) => { e.stopPropagation(); doSynthSearch(); });

  synthBtn.addEventListener("click", async () => {
    if (picked.length < 2) { showToast("Выбери 2 артистов для синтеза"); return; }
    showToast(`Синтезирую: ${picked[0].title} × ${picked[1].title}...`);
    try {
      const afCompact = {};
      if (state.djAnalysisCache) {
        for (const [tid, af] of Object.entries(state.djAnalysisCache)) {
          if (af && af.energy !== undefined) {
            afCompact[tid] = {
              energy: af.energy,
              brightness: af.brightness,
              bpm: af.bpm,
              introEnergy: af.introEnergy,
              outroEnergy: af.outroEnergy,
            };
          }
        }
      }
      const res = await apiPost("/api/synthesis", {
        artist1Id: picked[0].id,
        artist2Id: picked[1].id,
        audioFeatures: afCompact,
      });
      navigate({ type: "mix", id: res.id });
    } catch (e) {
      showToast("Ошибка синтеза: " + e.message);
    }
  });
}

async function renderMix(main, mixId, forceRefresh = false, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Собираю подборку...</div>`;
  try {
    const data = await apiGet(`/api/mix/${encodeURIComponent(mixId)}${forceRefresh ? "?refresh=1" : ""}`);
    if (myGen !== state.viewGen) return;
    const tracks = data.tracks || [];
    const coverHtml = data.cover2
      ? `<div class="detail-cover split-cover"><div class="split-cover-half" style="${data.cover ? `background-image:url('${esc(data.cover)}')` : ""}"></div><div class="split-cover-half" style="background-image:url('${esc(data.cover2)}')"></div></div>`
      : `<div class="detail-cover" style="${data.cover ? `background-image:url('${esc(data.cover)}')` : ""}"></div>`;
    const mixBg = data.cover || (tracks[0] && tracks[0].cover) || "";
    main.innerHTML = `
      <div class="artist-hero">
        ${mixBg ? `<div class="artist-hero-bg" style="background-image:url('${esc(mixBg)}')"></div>` : ""}
        <div class="detail-header">
          ${coverHtml}
          <div class="detail-info">
            <div class="detail-type">Персональная подборка</div>
            <div class="detail-title">${esc(data.title)}</div>
            <div class="detail-meta">${esc(data.subtitle)} · ${tracks.length} треков</div>
            ${data.tags && data.tags.length ? `<div class="detail-tags" id="mixTagsWrap">${data.tags.map((t, i) => `<button class="fc-tag" data-tag-idx="${i}">${esc(t.label)}</button>`).join("")}</div>` : ""}
            <div class="detail-actions">
              <button class="primary-btn" id="btnPlayMix">▶ Слушать</button>
              ${data.artistIds && data.artistIds.length === 2 ? `<button class="secondary-btn" id="btnMixSynthWave">◉ Бесконечная волна</button>` : ""}
              <button class="secondary-btn" id="btnShuffleMix">⇄ Перемешать</button>
              <button class="secondary-btn" id="btnRefreshMix">↻ Обновить</button>
              <button class="secondary-btn" id="btnSaveMixPl">+ Сохранить как плейлист</button>
            </div>
          </div>
        </div>
      </div>
      <div class="track-list" id="mixTracks"></div>
    `;
    const box = document.getElementById("mixTracks");
    box.innerHTML = buildTrackRowsHtml(tracks, 0);
    bindTrackRowEvents(box, tracks, data.title, { sourceView: { type: "mix", id: mixId } });
    const mtWrap = document.getElementById("mixTagsWrap");
    if (mtWrap && data.tags) bindTagsEvents(mtWrap, data.tags, { tracks: tracks.slice(0, 6), title: data.title });

    document.getElementById("btnPlayMix").addEventListener("click", () => {
      state.waveActive = false;
      state.waveSourceView = { type: "mix", id: mixId };
      state.waveLabel = data.title;
      playQueue(tracks, 0);
    });
    const swBtn = document.getElementById("btnMixSynthWave");
    if (swBtn) {
      swBtn.addEventListener("click", () => {
        state.waveMode = "synthesis_wave";
        state.waveSeedArtistId = null;
        state.waveSeedArtistIds = data.artistIds;
        state.waveSeedTrackId = null;
        state.waveLabel = data.title;
        startWave(true);
      });
    }
    document.getElementById("btnShuffleMix").addEventListener("click", () => {
      state.waveActive = false;
      state.waveLabel = data.title;
      playQueue([...tracks].sort(() => Math.random() - 0.5), 0);
    });
    document.getElementById("btnRefreshMix").addEventListener("click", () => renderMix(main, mixId, true));
    document.getElementById("btnSaveMixPl").addEventListener("click", async () => {
      try {
        const cr = await apiPost("/api/playlist/create", { name: data.title });
        if (cr.id && tracks.length) {
          await apiPost("/api/playlist/add", { playlistId: cr.id, trackIds: tracks.map((t) => t.id) });
        }
        showToast(`Плейлист «${data.title}» сохранён в Звуке!`);
        loadLibraryMeta();
      } catch (e) {
        showToast("Не удалось сохранить плейлист");
      }
    });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function renderRecommendations(main, forceRefresh = false, myGen = state.viewGen) {
  if (forceRefresh || (!state.dailyMixes.length && !state.recentTracks.length)) {
    main.innerHTML = `<div class="loading-state">Собираю персональные рекомендации...</div>`;
    try {
      const recs = await apiGet(`/api/home-recommendations${forceRefresh ? "?refresh=1" : ""}`);
      if (myGen !== state.viewGen) return;
      state.recentArtists = recs.recentArtists || [];
      state.similarArtists = recs.similarArtists || [];
      state.recentTracks = recs.recentTracks || [];
      state.dailyMixes = recs.dailyMixes || [];
      state.moodWaves = recs.moodWaves || [];
      state.newReleases = recs.newReleases || [];
    } catch (e) {}
  }

  main.innerHTML = `
    <div class="section-head">
      <h2 class="section-title" style="margin:0;">Рекомендации для тебя</h2>
      <button class="secondary-btn" id="btnRefreshRecs">↻ Обновить</button>
    </div>

    ${renderSynthesisBoxHtml("rec")}

    ${
      state.dailyMixes.length
        ? `<div class="mixes-grid">
             ${state.dailyMixes
               .map(
                 (m) => `
               <div class="mix-card" data-mix-id="${esc(m.id)}">
                 <div class="mix-thumb" style="${m.cover ? `background-image:url('${esc(m.cover)}')` : ""}"></div>
                 <div class="mix-meta">
                   <div class="mix-title">${esc(m.title)}</div>
                   <div class="mix-sub">${esc(m.subtitle)}</div>
                 </div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.moodWaves.length
        ? `<h2 class="section-title">Волны по настроению и жанру</h2>
           <div class="mixes-grid">
             ${state.moodWaves
               .map(
                 (mw) => `
               <div class="mix-card" data-mw-id="${esc(mw.id)}">
                 <div class="mix-thumb" style="display:flex;align-items:center;justify-content:center;font-size:24px;color:var(--accent);">◉</div>
                 <div class="mix-meta">
                   <div class="mix-title">${esc(mw.title)}</div>
                   <div class="mix-sub">${esc(mw.subtitle)}</div>
                 </div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.recentArtists.length
        ? `<h2 class="section-title">Волна по твоим артистам</h2>
           <div class="artist-wave-strip">
             ${state.recentArtists
               .map(
                 (ar) => `
               <div class="artist-wave-card" data-aw-open="${esc(ar.id)}">
                 <div class="aw-avatar" style="${ar.image ? `background-image:url('${esc(ar.image)}')` : ""}">
                   <div class="aw-overlay">
                     <button class="aw-mini-btn primary" data-aw-wave="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Волна по артисту (+ похожие)">◉</button>
                     <button class="aw-mini-btn" data-aw-only="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Только треки этого артиста">▶</button>
                   </div>
                 </div>
                 <div class="aw-name">${esc(ar.title)}</div>
                 <div class="aw-sub">◉ волна · ▶ треки</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.similarArtists.length
        ? `<h2 class="section-title">Похожие артисты — открой новое</h2>
           <div class="artist-wave-strip">
             ${state.similarArtists
               .map(
                 (ar) => `
               <div class="artist-wave-card" data-aw-open="${esc(ar.id)}">
                 <div class="aw-avatar" style="${ar.image ? `background-image:url('${esc(ar.image)}')` : ""}">
                   <div class="aw-overlay">
                     <button class="aw-mini-btn primary" data-aw-wave="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Волна по артисту (+ похожие)">◉</button>
                     <button class="aw-mini-btn" data-aw-only="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Только треки этого артиста">▶</button>
                   </div>
                 </div>
                 <div class="aw-name">${esc(ar.title)}</div>
                 <div class="aw-sub">${ar.because ? `как ${esc(ar.because)}` : "◉ волна · ▶ треки"}</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.recentTracks.length
        ? `<h2 class="section-title">Недавно слушали</h2>
           <div class="recent-strip">
             ${state.recentTracks
               .map(
                 (tr, idx) => `
               <div class="recent-card" data-rt-idx="${idx}">
                 <div class="recent-cover" style="${tr.cover ? `background-image:url('${esc(tr.cover)}')` : ""}">
                   <button class="recent-wave-btn" data-rt-wave="${esc(tr.id)}" data-rt-title="${esc(tr.title)}" title="Волна по треку">◉</button>
                   <button class="card-play-fab" data-rt-play="${idx}">▶</button>
                 </div>
                 <div class="card-title">${esc(tr.title)}</div>
                 <div class="card-sub">${esc(tr.artists)}</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.newReleases.length
        ? `<h2 class="section-title">Свежие релизы твоих артистов</h2>
           <div class="recent-strip">
             ${state.newReleases
               .map(
                 (r, idx) => `
               <div class="recent-card" data-home-rel="${esc(r.id)}">
                 <div class="recent-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div>
                 <div class="card-title">${esc(r.title)}</div>
                 <div class="card-sub"><span class="card-sub-artist" data-rel-ar-idx="${idx}" title="Перейти к исполнителю">${esc(r.artists)}</span>${r.date ? " · " + esc(r.date.slice(0, 4)) : ""}</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }
  `;

  document.getElementById("btnRefreshRecs").addEventListener("click", () => renderRecommendations(main, true));
  bindSynthesisBox(main, "rec");
  bindHomeRecsEvents(main);
}

function getArtistsListForItem(item) {
  if (!item) return [];
  if (Array.isArray(item.artistsList) && item.artistsList.length) {
    return item.artistsList.filter((a) => a && a.id && a.title);
  }
  const ids = Array.isArray(item.artistIds) ? item.artistIds.filter(Boolean) : [];
  const names = String(item.artists || "").split(/\s*,\s*/).filter(Boolean);
  if (ids.length > 1) {
    return ids.map((id, idx) => ({ id: String(id), title: names[idx] || names[0] || "Исполнитель" }));
  }
  if (ids.length === 1) {
    return [{ id: String(ids[0]), title: names[0] || item.artists || "Исполнитель" }];
  }
  return [];
}

function openArtistOrPicker(e, item, closeNp = false) {
  if (e && typeof e.stopPropagation === "function") e.stopPropagation();
  const list = getArtistsListForItem(item);
  if (!list.length) return false;
  if (list.length === 1) {
    if (closeNp) setNowPlayingOpen(false);
    navigate({ type: "artist", id: list[0].id });
    return true;
  }
  const menu = document.getElementById("ctxMenu");
  if (!menu) {
    if (closeNp) setNowPlayingOpen(false);
    navigate({ type: "artist", id: list[0].id });
    return true;
  }
  menu.classList.add("artist-picker-menu");
  menu.innerHTML =
    `<div style="padding:6px 12px;font-size:11.5px;font-weight:700;color:var(--text-dim);text-transform:uppercase;letter-spacing:0.5px;">Выбери исполнителя</div>` +
    list.map((a, i) => `<button class="ctx-item" data-pick-ar="${i}">♪ ${esc(a.title)}</button>`).join("");
  menu.classList.remove("hidden");
  const mw = 230, mh = Math.min(320, 44 + list.length * 38);
  const cx = (e && typeof e.clientX === "number") ? e.clientX : window.innerWidth / 2;
  const cy = (e && typeof e.clientY === "number") ? e.clientY : window.innerHeight / 2;
  menu.style.left = Math.max(8, Math.min(cx, window.innerWidth - mw - 12)) + "px";
  menu.style.top = Math.max(8, Math.min(cy, window.innerHeight - mh - 12)) + "px";
  menu.querySelectorAll("[data-pick-ar]").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      menu.classList.add("hidden");
      const chosen = list[Number(btn.dataset.pickAr)];
      if (chosen) {
        if (closeNp) setNowPlayingOpen(false);
        navigate({ type: "artist", id: chosen.id });
      }
    });
  });
  return true;
}

let activeAutoLoadObserver = null;
function attachAutoLoadMore(sentinelEl, onLoadMore) {
  if (activeAutoLoadObserver) {
    activeAutoLoadObserver.disconnect();
    activeAutoLoadObserver = null;
  }
  if (!sentinelEl || typeof IntersectionObserver === "undefined") return;
  let busy = false;
  const root = document.getElementById("mainContent") || null;
  activeAutoLoadObserver = new IntersectionObserver(
    async (entries) => {
      if (busy) return;
      if (entries.some((en) => en.isIntersecting)) {
        busy = true;
        try { await onLoadMore(); } catch (e) {}
        busy = false;
      }
    },
    { root, rootMargin: "360px 0px" }
  );
  activeAutoLoadObserver.observe(sentinelEl);
}

function bindRecentTrackCards(main) {
  main.querySelectorAll("[data-rt-idx]").forEach((card) => {
    const idx = Number(card.dataset.rtIdx);
    const tr = state.recentTracks[idx];
    const waveBtn = card.querySelector("[data-rt-wave]");
    const playBtn = card.querySelector("[data-rt-play]");
    const titleEl = card.querySelector(".card-title");
    const subEl = card.querySelector(".card-sub");

    if (waveBtn) {
      waveBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const tid = waveBtn.dataset.rtWave || (tr && tr.id);
        const ttl = waveBtn.dataset.rtTitle || (tr && tr.title) || "";
        if (tid) startTrackWave(tid, ttl);
      });
    }
    if (playBtn) {
      playBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        state.waveActive = false;
        state.waveLabel = "Недавно слушали";
        playQueue(state.recentTracks, idx);
      });
    }
    if (titleEl && tr && tr.releaseId) {
      titleEl.style.cursor = "pointer";
      titleEl.title = "Открыть альбом";
      titleEl.addEventListener("click", (e) => {
        e.stopPropagation();
        navigate({ type: "release", id: tr.releaseId });
      });
    }
    if (subEl && tr && getArtistsListForItem(tr).length) {
      subEl.style.cursor = "pointer";
      subEl.title = "Перейти к исполнителю";
      subEl.addEventListener("click", (e) => {
        e.stopPropagation();
        openArtistOrPicker(e, tr, false);
      });
    }
    card.addEventListener("click", (e) => {
      if (e.target.closest("[data-rt-wave]") || e.target.closest("[data-rt-play]")) return;
      state.waveActive = false;
      state.waveLabel = "Недавно слушали";
      playQueue(state.recentTracks, idx);
    });
  });
}

function bindHomeRecsEvents(main) {
  main.querySelectorAll("[data-mw-id]").forEach((card) => {
    card.addEventListener("click", () => {
      navigate({ type: "mix", id: card.dataset.mwId });
    });
  });
  main.querySelectorAll("[data-aw-open]").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.dataset.awWave) {
        e.stopPropagation();
        state.waveMode = "balanced";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveSeedArtistId = e.target.dataset.awWave;
        state.waveSeedTrackId = null;
        state.waveLabel = `Волна по артисту · ${e.target.dataset.awName}`;
        startWave(true);
      } else if (e.target.dataset.awOnly) {
        e.stopPropagation();
        state.waveMode = "artist_only";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveSeedArtistId = e.target.dataset.awOnly;
        state.waveSeedTrackId = null;
        state.waveLabel = `Только ${e.target.dataset.awName}`;
        startWave(true);
      } else {
        navigate({ type: "artist", id: card.dataset.awOpen });
      }
    });
  });

  main.querySelectorAll("[data-mix-id]").forEach((card) => {
    card.addEventListener("click", () => {
      const mid = card.dataset.mixId;
      const m = (state.dailyMixes || []).find((x) => x.id === mid);
      if (m && m.isWave && m.seedArtistId) {
        state.waveMode = m.mode || "balanced";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveLanguage = "any";
        state.waveEra = "any";
        state.waveSeedArtistId = m.seedArtistId;
        state.waveSeedArtistIds = null;
        state.waveSeedQueries = null;
        state.waveSeedTrackId = null;
        state.waveLabel = m.title || "Волна по артисту";
        startWave(true);
        return;
      }
      navigate({ type: "mix", id: mid });
    });
  });

  bindRecentTrackCards(main);

  main.querySelectorAll("[data-home-rel]").forEach((card) => {
    const arEl = card.querySelector("[data-rel-ar-idx]");
    if (arEl) {
      arEl.addEventListener("click", (e) => {
        e.stopPropagation();
        const rel = state.newReleases[Number(arEl.dataset.relArIdx)];
        if (rel && openArtistOrPicker(e, rel, false)) return;
        if (rel && rel.artists) navigate({ type: "search", query: rel.artists });
      });
    }
    card.addEventListener("click", (e) => {
      if (e.target.closest("[data-rel-ar-idx]")) return;
      navigate({ type: "release", id: card.dataset.homeRel });
    });
  });
}

function renderHome(main) {
  const isWavePlaying = state.waveActive && state.playing;
  const moods = [
    ["any", "Любое"],
    ["energetic", "Бодрое"],
    ["calm", "Спокойное"],
    ["sad", "Грустное"],
    ["dark", "Мрачное / Ночное"],
    ["romantic", "Романтичное"],
    ["aggressive", "Агрессивное"],
    ["dreamy", "Мечтательное"],
    ["euphoria", "Эйфория"],
    ["nostalgia", "Ностальгия"],
  ];
  const activities = [
    ["any", "Любое"],
    ["workout", "Тренировка"],
    ["road", "В дороге"],
    ["walk", "Прогулка"],
    ["focus", "Фокус / Работа"],
    ["chill", "Отдых"],
    ["party", "Вечеринка"],
    ["sleep", "Перед сном"],
    ["gaming", "Игры / Фонк"],
  ];
  const modes = [
    ["balanced", "Моя волна"],
    ["recent_added", "Недавно добавленное"],
    ["recent_listened", "Недавно слушал"],
    ["discovery", "Новые открытия"],
    ["familiar", "Любимое"],
    ["forgotten", "Забытое любимое"],
    ["popular", "Популярное"],
  ];
  const genres = [
    ["any", "Любой"],
    ["underground", "Фонк / Андеграунд"],
    ["emo", "Эмо-рэп / Cloud"],
    ["hyperpop", "Гиперпоп / Глитч"],
    ["jpop", "Японский / Аниме"],
    ["lofi", "Лоу-фай / Чилл"],
    ["hiphop", "Хип-хоп / Трэп"],
    ["rock", "Рок / Пост-панк"],
    ["metal", "Метал / Хардкор"],
    ["electronic", "Электроника"],
    ["pop", "Поп / Инди"],
  ];
  const languages = [
    ["any", "Любой"],
    ["russian", "Русский"],
    ["foreign", "Иностранный (EN)"],
    ["japanese", "Японский (JP)"],
    ["instrumental", "Без слов / Инструментал"],
  ];

  const activeTags = [];
  const findLbl = (arr, k) => (arr.find((x) => x[0] === k) || ["", ""])[1];
  if (state.waveMode !== "balanced") activeTags.push(findLbl(modes, state.waveMode));
  if (state.waveMood !== "any") activeTags.push(findLbl(moods, state.waveMood));
  if (state.waveActivity !== "any") activeTags.push(findLbl(activities, state.waveActivity));
  if (state.waveGenre !== "any") activeTags.push(findLbl(genres, state.waveGenre));
  if (state.waveLanguage !== "any") activeTags.push(findLbl(languages, state.waveLanguage));
  const waveSubText = activeTags.length ? `Активно: ${activeTags.join(" · ")}` : "Бесконечный поток под твой вкус и настроение";

  main.innerHTML = `
    <section class="sila-hero">
      <canvas class="wave-canvas" id="waveCanvas"></canvas>
      <div class="sila-center">
        <button class="sila-orb-btn ${isWavePlaying ? "pulsing" : ""}" id="btnHeroWave">${isWavePlaying ? "⏸" : "▶"}</button>
        <div class="sila-title">Сила Звука</div>
        <div class="sila-sub">${esc(waveSubText)}</div>
      </div>

      <div class="sila-quick-bar">
        <button class="chip ${state.waveMode === "balanced" && state.waveMood === "any" && state.waveActivity === "any" && state.waveGenre === "any" && state.waveLanguage === "any" ? "active" : ""}" data-qpreset="default">✦ Моя волна</button>
        <button class="chip ${state.djMode ? "active" : ""}" id="btnHeroDjMode">${SVG_DJ} DJ-сет (микс)</button>
        <button class="chip ${state.waveMode === "recent_added" ? "active" : ""}" data-wmode="recent_added">Недавно добавленное</button>
        <button class="chip ${state.waveMode === "recent_listened" ? "active" : ""}" data-wmode="recent_listened">Недавно слушал</button>
        <button class="chip ${state.waveMood === "sad" ? "active" : ""}" data-wmood="sad">Грустное</button>
        <button class="chip ${state.waveMood === "dark" ? "active" : ""}" data-wmood="dark">Мрачное</button>
        <button class="chip ${state.waveMode === "discovery" ? "active" : ""}" data-wmode="discovery">Открытия</button>
        <button class="tune-btn ${state.wavePanelOpen ? "open" : ""}" id="btnToggleWavePanel">Настроить ${state.wavePanelOpen ? "⌃" : "⌄"}</button>
      </div>

      <div class="wave-panel ${state.wavePanelOpen ? "" : "hidden"}" id="wavePanel">
        <div class="wave-group-card">
          <div class="wave-row-label">Настроение</div>
          <div class="wave-chips">
            ${moods.map(([k, lbl]) => `<button class="chip ${state.waveMood === k ? "active" : ""}" data-wmood="${k}">${lbl}</button>`).join("")}
          </div>
        </div>
        <div class="wave-group-card">
          <div class="wave-row-label">Занятие</div>
          <div class="wave-chips">
            ${activities.map(([k, lbl]) => `<button class="chip ${state.waveActivity === k ? "active" : ""}" data-wact="${k}">${lbl}</button>`).join("")}
          </div>
        </div>
        <div class="wave-group-card">
          <div class="wave-row-label">Характер / Источник</div>
          <div class="wave-chips">
            ${modes.map(([k, lbl]) => `<button class="chip ${state.waveMode === k ? "active" : ""}" data-wmode="${k}">${lbl}</button>`).join("")}
          </div>
        </div>
        <div class="wave-group-card">
          <div class="wave-row-label">Жанр / Вайб</div>
          <div class="wave-chips">
            ${genres.map(([k, lbl]) => `<button class="chip ${state.waveGenre === k ? "active" : ""}" data-wgenre="${k}">${lbl}</button>`).join("")}
          </div>
        </div>
        <div class="wave-group-card" style="grid-column:1/-1;">
          <div class="wave-row-label">Язык</div>
          <div class="wave-chips">
            ${languages.map(([k, lbl]) => `<button class="chip ${state.waveLanguage === k ? "active" : ""}" data-wlang="${k}">${lbl}</button>`).join("")}
          </div>
        </div>
      </div>
    </section>

    ${renderPromptWaveCardHtml("home")}

    ${renderSynthesisBoxHtml("home")}

    ${
      state.recentArtists.length
        ? `<h2 class="section-title">Волна по артистам</h2>
           <div class="artist-wave-strip">
             ${state.recentArtists
               .map(
                 (ar) => `
               <div class="artist-wave-card" data-aw-open="${esc(ar.id)}">
                 <div class="aw-avatar" style="${ar.image ? `background-image:url('${esc(ar.image)}')` : ""}">
                   <div class="aw-overlay">
                     <button class="aw-mini-btn primary" data-aw-wave="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Волна по артисту (+ похожие)">◉</button>
                     <button class="aw-mini-btn" data-aw-only="${esc(ar.id)}" data-aw-name="${esc(ar.title)}" title="Только треки этого артиста">▶</button>
                   </div>
                 </div>
                 <div class="aw-name">${esc(ar.title)}</div>
                 <div class="aw-sub">◉ волна · ▶ треки</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.dailyMixes.length
        ? `<h2 class="section-title">Персональные рекомендации</h2>
           <div class="mixes-grid">
             ${state.dailyMixes
               .map(
                 (m) => `
               <div class="mix-card" data-mix-id="${esc(m.id)}">
                 <div class="mix-thumb" style="${m.cover ? `background-image:url('${esc(m.cover)}')` : ""}"></div>
                 <div class="mix-meta">
                   <div class="mix-title">${esc(m.title)}</div>
                   <div class="mix-sub">${esc(m.subtitle)}</div>
                 </div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.recentTracks.length
        ? `<h2 class="section-title">Недавно слушали</h2>
           <div class="recent-strip">
             ${state.recentTracks
               .map(
                 (tr, idx) => `
               <div class="recent-card" data-rt-idx="${idx}">
                 <div class="recent-cover" style="${tr.cover ? `background-image:url('${esc(tr.cover)}')` : ""}">
                   <button class="recent-wave-btn" data-rt-wave="${esc(tr.id)}" data-rt-title="${esc(tr.title)}" title="Волна по треку">◉</button>
                   <button class="card-play-fab" data-rt-play="${idx}">▶</button>
                 </div>
                 <div class="card-title">${esc(tr.title)}</div>
                 <div class="card-sub">${esc(tr.artists)}</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${
      state.newReleases.length
        ? `<h2 class="section-title">Свежие релизы твоих артистов</h2>
           <div class="recent-strip">
             ${state.newReleases
               .map(
                 (r, idx) => `
               <div class="recent-card" data-home-rel="${esc(r.id)}">
                 <div class="recent-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div>
                 <div class="card-title">${esc(r.title)}</div>
                 <div class="card-sub"><span class="card-sub-artist" data-rel-ar-idx="${idx}" title="Перейти к исполнителю">${esc(r.artists)}</span>${r.date ? " · " + esc(r.date.slice(0, 4)) : ""}</div>
               </div>`
               )
               .join("")}
           </div>`
        : ""
    }

    <h2 class="section-title section-link-title" id="openAllPlaylistsHead">Твои плейлисты ›</h2>
    <div class="playlists-strip">
      <div class="media-card" id="cardLikes">
        <div class="card-cover" style="${state.likesCover ? `background-image:url('${esc(state.likesCover)}')` : "background:linear-gradient(135deg,#7d4745,#a68b72);display:flex;align-items:center;justify-content:center;font-size:48px;color:#fffaf4;"}">
          ${state.likesCover ? "" : "♥"}
          <button class="card-play-fab" data-play-likes="1">▶</button>
        </div>
        <div class="card-title">Любимое</div>
        <div class="card-sub">${state.likesCount} треков</div>
      </div>
      ${state.playlists
        .map(
          (pl) => `
        <div class="media-card" data-open-pl="${esc(pl.id)}">
          <div class="card-cover" style="${pl.cover ? `background-image:url('${esc(pl.cover)}')` : ""}">
            <button class="card-play-fab" data-play-pl="${esc(pl.id)}">▶</button>
          </div>
          <div class="card-title">${esc(pl.title)}</div>
          <div class="card-sub">${pl.trackCount} треков</div>
        </div>`
        )
        .join("")}
    </div>

    <div class="section-head">
      <h2 class="section-title" style="margin:0;">Лента открытий</h2>
      <span style="font-size:13px;color:var(--text-dim);">Листай вниз — треки подгружаются бесконечно</span>
    </div>
    <div class="feed-list" id="homeFeedList"></div>
    <div class="loading-state" id="homeFeedLoader">Загружаю ленту...</div>
  `;

  startWaveCanvas();
  mountInfiniteFeed(main, document.getElementById("homeFeedList"), document.getElementById("homeFeedLoader"), "home");

  const allPlHead = document.getElementById("openAllPlaylistsHead");
  if (allPlHead) allPlHead.addEventListener("click", () => navigate({ type: "playlists" }));

  bindPromptWaveCard(main, "home", () => renderHome(main));
  bindSynthesisBox(main, "home");

  document.getElementById("btnHeroWave").addEventListener("click", () => {
    if (state.waveActive && state.currentTrack) togglePlayPause();
    else startWave();
  });

  const heroDj = document.getElementById("btnHeroDjMode");
  if (heroDj) {
    heroDj.addEventListener("click", () => {
      toggleDjMode();
      if (!state.playing) startWave();
      else renderHome(main);
    });
  }

  document.getElementById("btnToggleWavePanel").addEventListener("click", () => {
    state.wavePanelOpen = !state.wavePanelOpen;
    renderHome(main);
  });

  main.querySelectorAll("[data-qpreset='default']").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveMode = "balanced";
      state.waveMood = "any";
      state.waveActivity = "any";
      state.waveGenre = "any";
      state.waveLanguage = "any";
      startWave();
    });
  });

  main.querySelectorAll("[data-wlang]").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveLanguage = b.dataset.wlang;
      if (state.waveMode === "playlist") state.waveMode = "balanced";
      startWave();
    });
  });

  main.querySelectorAll("[data-wmood]").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveMood = b.dataset.wmood;
      if (state.waveMode === "playlist") state.waveMode = "balanced";
      startWave();
    });
  });
  main.querySelectorAll("[data-wact]").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveActivity = b.dataset.wact;
      if (state.waveMode === "playlist") state.waveMode = "balanced";
      startWave();
    });
  });
  main.querySelectorAll("[data-wmode]").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveMode = b.dataset.wmode;
      startWave();
    });
  });
  main.querySelectorAll("[data-wgenre]").forEach((b) => {
    b.addEventListener("click", () => {
      state.waveGenre = b.dataset.wgenre;
      if (state.waveMode === "playlist") state.waveMode = "balanced";
      startWave();
    });
  });

  document.getElementById("cardLikes").addEventListener("click", (e) => {
    if (e.target.dataset.playLikes) { e.stopPropagation(); playLikesFromStart(); }
    else navigate({ type: "likes" });
  });
  main.querySelectorAll("[data-aw-open]").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.dataset.awWave) {
        e.stopPropagation();
        state.waveMode = "balanced";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveSeedArtistId = e.target.dataset.awWave;
        state.waveSeedTrackId = null;
        state.waveLabel = `Волна по артисту · ${e.target.dataset.awName}`;
        startWave(true);
      } else if (e.target.dataset.awOnly) {
        e.stopPropagation();
        state.waveMode = "artist_only";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveSeedArtistId = e.target.dataset.awOnly;
        state.waveSeedTrackId = null;
        state.waveLabel = `Только ${e.target.dataset.awName}`;
        startWave(true);
      } else {
        navigate({ type: "artist", id: card.dataset.awOpen });
      }
    });
  });

  main.querySelectorAll("[data-mix-id]").forEach((card) => {
    card.addEventListener("click", () => {
      const mid = card.dataset.mixId;
      const m = (state.dailyMixes || []).find((x) => x.id === mid);
      if (m && m.isWave && m.seedArtistId) {
        state.waveMode = m.mode || "balanced";
        state.waveMood = "any";
        state.waveActivity = "any";
        state.waveGenre = "any";
        state.waveLanguage = "any";
        state.waveEra = "any";
        state.waveSeedArtistId = m.seedArtistId;
        state.waveSeedArtistIds = null;
        state.waveSeedQueries = null;
        state.waveSeedTrackId = null;
        state.waveLabel = m.title || "Волна по артисту";
        startWave(true);
        return;
      }
      navigate({ type: "mix", id: mid });
    });
  });

  bindRecentTrackCards(main);

  main.querySelectorAll("[data-home-rel]").forEach((card) => {
    const arEl = card.querySelector("[data-rel-ar-idx]");
    if (arEl) {
      arEl.addEventListener("click", (e) => {
        e.stopPropagation();
        const rel = state.newReleases[Number(arEl.dataset.relArIdx)];
        if (rel && openArtistOrPicker(e, rel, false)) return;
        if (rel && rel.artists) navigate({ type: "search", query: rel.artists });
      });
    }
    card.addEventListener("click", (e) => {
      if (e.target.closest("[data-rel-ar-idx]")) return;
      navigate({ type: "release", id: card.dataset.homeRel });
    });
  });

  main.querySelectorAll("[data-open-pl]").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.dataset.playPl) { e.stopPropagation(); playPlaylistFromStart(e.target.dataset.playPl); }
      else navigate({ type: "playlist", id: card.dataset.openPl });
    });
  });
}

const EQ_FREQS = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000];
const EQ_LABELS = ["60", "170", "310", "600", "1k", "3k", "6k", "12k", "14k", "16k"];
const EQ_PRESETS = {
  yandex_mine: { name: "by 666:ユキ", preamp: -12, gains: [12, 7.5, 1, 0, 0, -2.5, -3.5, 1, 2, 4.5] },
  flat: { name: "Ровный", preamp: 0, gains: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] },
  bass: { name: "Bass Boost", preamp: -6, gains: [7.5, 5.5, 3, 1, 0, 0, 0, 1, 1, 1] },
  phonk: { name: "Фонк", preamp: -7, gains: [8.5, 6, 2, -1, 0, 2, 3, 4, 3, 3] },
  rock: { name: "Рок", preamp: -4, gains: [4, 3, 1, -1, -1, 2, 4, 4, 3, 2] },
  night: { name: "Ночной", preamp: -2, gains: [3, 2, 0, -1, -2, -2, -3, -3, -2, -2] },
};

let audioCtx = null;
let deckGainA = null;
let deckGainB = null;
let preampNode = null;
let analyserNode = null;
let analyserData = null;
let eqFilters = [];

function getDeckGain(el) {
  return el === audioA ? deckGainA : deckGainB;
}

function ensureWebAudioEQ() {
  if (audioCtx) return;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AC();
    const srcA = audioCtx.createMediaElementSource(audioA);
    const srcB = audioCtx.createMediaElementSource(audioB);
    deckGainA = audioCtx.createGain();
    deckGainB = audioCtx.createGain();
    deckGainA.gain.value = 1;
    deckGainB.gain.value = 0;

    preampNode = audioCtx.createGain();
    analyserNode = audioCtx.createAnalyser();
    analyserNode.fftSize = 128;
    analyserData = new Uint8Array(analyserNode.frequencyBinCount);
    const limiter = audioCtx.createDynamicsCompressor();
    limiter.threshold.value = -1;
    limiter.knee.value = 6;
    limiter.ratio.value = 12;

    srcA.connect(deckGainA);
    srcB.connect(deckGainB);
    deckGainA.connect(preampNode);
    deckGainB.connect(preampNode);
    let prev = preampNode;

    eqFilters = EQ_FREQS.map((freq) => {
      const f = audioCtx.createBiquadFilter();
      f.type = "peaking";
      f.frequency.value = freq;
      f.Q.value = 1.41;
      f.gain.value = 0;
      prev.connect(f);
      prev = f;
      return f;
    });
    prev.connect(limiter);
    limiter.connect(analyserNode);
    analyserNode.connect(audioCtx.destination);
    applyEqNodes();
  } catch (e) {
    console.warn("WebAudio EQ init failed:", e);
  }
}

function getAudioBands() {
  if (!analyserNode || !analyserData || audio.paused) return { bass: 0, mid: 0, high: 0 };
  analyserNode.getByteFrequencyData(analyserData);
  let bSum = 0, mSum = 0, hSum = 0;
  for (let i = 0; i < 6; i++) bSum += analyserData[i];
  for (let i = 6; i < 20; i++) mSum += analyserData[i];
  for (let i = 20; i < 48; i++) hSum += analyserData[i];
  return {
    bass: bSum / (6 * 255),
    mid: mSum / (14 * 255),
    high: hSum / (28 * 255),
  };
}

function getBassEnergy() {
  return getAudioBands().bass;
}

function applyEqNodes() {
  const eq = state.config.eq || { enabled: false, preset: "yandex_mine", preamp: -12, gains: EQ_PRESETS.yandex_mine.gains };
  const btn = document.getElementById("btnEq");
  if (btn) btn.classList.toggle("active", !!eq.enabled);
  if (!audioCtx || !preampNode || !eqFilters.length) return;
  if (eq.enabled) {
    const db = Number(eq.preamp || 0);
    preampNode.gain.value = Math.pow(10, db / 20);
    eqFilters.forEach((f, idx) => {
      f.gain.value = Number((eq.gains && eq.gains[idx]) || 0);
    });
  } else {
    preampNode.gain.value = 1.0;
    eqFilters.forEach((f) => { f.gain.value = 0; });
  }
}

function buildTrackRowsHtml(tracks, startIdx = 0, opts = {}) {
  const editable = !!opts.editable;
  return tracks
    .map((tr, i) => {
      const isPlaying = state.currentTrack && state.currentTrack.id === tr.id;
      const isSelected = state.selectedTrackIds.has(tr.id);
      const artistId = tr.artistIds && tr.artistIds[0] ? tr.artistIds[0] : "";
      return `
      <div class="track-row ${isPlaying ? "playing" : ""} ${isSelected ? "selected" : ""} ${editable ? "has-remove" : ""}" ${editable ? 'data-draggable="1"' : ""} data-tidx="${startIdx + i}" data-tid="${esc(tr.id)}">
        <div class="tr-num-wrap">
          <span class="tr-num tr-num-text">${isPlaying && state.playing ? "▶" : startIdx + i + 1}</span>
          <input type="checkbox" class="tr-check" data-check-tid="${esc(tr.id)}" ${isSelected ? "checked" : ""} title="Выбрать трек (Shift/Ctrl для нескольких)" />
        </div>
        <div class="tr-cover" style="${tr.cover ? `background-image:url('${esc(tr.cover)}')` : ""}"></div>
        <div class="tr-main">
          <div class="tr-title">${tr.releaseId ? `<span class="tr-title-link" data-release-id="${esc(tr.releaseId)}" title="Открыть альбом / релиз">${esc(tr.title)}</span>` : esc(tr.title)}</div>
          <div class="tr-artist"><span class="tr-artist-link" data-artist-id="${esc(artistId)}">${esc(tr.artists)}</span></div>
        </div>
        <div>${tr.hasFlac ? '<span class="flac-badge">FLAC</span>' : ""}</div>
        <button class="icon-btn heart-btn ${tr.liked ? "liked" : ""}" data-like-tid="${esc(tr.id)}" title="Нравится">${tr.liked ? "♥" : "♡"}</button>
        <button class="icon-btn" data-more-tidx="${startIdx + i}" title="Ещё действия">⋯</button>
        <div class="tr-dur">${fmtTime(tr.duration)}</div>
      </div>`;
    })
    .join("");
}

let suppressClickAfterDragUntil = 0;

function flashDroppedRows(container, ids) {
  if (!container || !ids || !ids.length) return;
  const idSet = new Set(ids.map(String));
  container.querySelectorAll(".track-row, .queue-item").forEach((r) => {
    if (idSet.has(String(r.dataset.tid || r.dataset.qtid || ""))) {
      r.classList.remove("just-dropped");
      void r.offsetWidth;
      r.classList.add("just-dropped");
    }
  });
}

/**
 * Universal buttery-smooth pointer-based drag-and-drop for playlists, likes, and queues.
 * Zero HTML5 drag glitches, zero phantom :hover, live rAF target recalculation while auto-scrolling!
 */
function attachSmoothListDrag(container, cfg) {
  const {
    rowSelector = ".track-row",
    idxAttr = "tidx",
    scrollEl = document.getElementById("mainContent"),
    getItem,
    isMultiSelected,
    getMultiCount,
    markDraggingRows,
    onDropAt,
  } = cfg;

  let active = null; // { srcIdx, srcRow, startX, startY, curX, curY, started, ghostEl, activeDropRow, activeDropAfter, rafId, lastTs }

  function clearDropLine() {
    if (active && active.activeDropRow) {
      active.activeDropRow.classList.remove("drag-over-top", "drag-over-bottom");
      active.activeDropRow = null;
    }
  }

  function findTargetRowAt(clientY) {
    const rows = container.querySelectorAll(rowSelector);
    if (!rows.length) return null;
    let bestRow = null;
    let bestAfter = false;
    let minDist = Infinity;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const rect = r.getBoundingClientRect();
      if (rect.height <= 0) continue;
      if (clientY >= rect.top && clientY <= rect.bottom) {
        return { row: r, after: (clientY - rect.top) > rect.height / 2 };
      }
      const dist = clientY < rect.top ? rect.top - clientY : clientY - rect.bottom;
      if (dist < minDist) {
        minDist = dist;
        bestRow = r;
        bestAfter = clientY > rect.bottom;
      }
    }
    return bestRow ? { row: bestRow, after: bestAfter } : null;
  }

  function updateDropTarget() {
    if (!active || !active.started) return;
    const hit = findTargetRowAt(active.curY);
    if (!hit) {
      clearDropLine();
      return;
    }
    if (active.activeDropRow !== hit.row || active.activeDropAfter !== hit.after) {
      clearDropLine();
      active.activeDropRow = hit.row;
      active.activeDropAfter = hit.after;
      hit.row.classList.add(hit.after ? "drag-over-bottom" : "drag-over-top");
    }
  }

  function frameStep(ts) {
    if (!active || !active.started) return;
    const dt = active.lastTs ? Math.min(40, Math.max(4, ts - active.lastTs)) / 16.67 : 1;
    active.lastTs = ts;

    if (scrollEl) {
      const rect = scrollEl.getBoundingClientRect();
      const edgeZone = Math.min(155, Math.max(85, rect.height * 0.24));
      let speed = 0;
      if (active.curY > rect.bottom - edgeZone) {
        const ratio = Math.min(1.6, Math.max(0, (active.curY - (rect.bottom - edgeZone)) / edgeZone));
        speed = 2.6 + ratio * ratio * 15.5;
      } else if (active.curY < rect.top + edgeZone) {
        const ratio = Math.min(1.6, Math.max(0, ((rect.top + edgeZone) - active.curY) / edgeZone));
        speed = -(2.6 + ratio * ratio * 15.5);
      }
      if (speed !== 0) {
        scrollEl.scrollTop += speed * dt;
      }
    }

    updateDropTarget();
    active.rafId = requestAnimationFrame(frameStep);
  }

  function cleanup() {
    if (!active) return;
    if (active.rafId) cancelAnimationFrame(active.rafId);
    clearDropLine();
    document.body.classList.remove("is-dragging-track");
    container.querySelectorAll(".dragging").forEach((el) => el.classList.remove("dragging"));
    if (active.ghostEl) active.ghostEl.remove();
    window.removeEventListener("mousemove", onMove, true);
    window.removeEventListener("mouseup", onUp, true);
    window.removeEventListener("keydown", onKey, true);
    active = null;
  }

  function onKey(e) {
    if (e.key === "Escape") {
      e.preventDefault();
      cleanup();
    }
  }

  function onMove(e) {
    if (!active) return;
    active.curX = e.clientX;
    active.curY = e.clientY;
    if (!active.started) {
      if (Math.hypot(active.curX - active.startX, active.curY - active.startY) < 6) return;
      active.started = true;
      document.body.classList.add("is-dragging-track");
      const item = getItem ? getItem(active.srcIdx) : null;
      const multi = isMultiSelected ? isMultiSelected(active.srcIdx, active.srcRow) : false;
      if (markDraggingRows) markDraggingRows(active.srcRow, multi);
      else active.srcRow.classList.add("dragging");

      const ghost = document.createElement("div");
      ghost.className = "drag-ghost-pill";
      const covStyle = item && item.cover ? `background-image:url('${esc(item.cover)}')` : "";
      const cnt = multi && getMultiCount ? getMultiCount() : 0;
      ghost.innerHTML = `<div class="dg-cov" style="${covStyle}"></div><div class="dg-txt">${esc(item ? item.title : "Трек")}</div>${cnt > 1 ? `<div class="dg-cnt">${cnt}</div>` : ""}`;
      document.body.appendChild(ghost);
      active.ghostEl = ghost;
      active.lastTs = 0;
      active.rafId = requestAnimationFrame(frameStep);
    }
    e.preventDefault();
    if (active.ghostEl) {
      const gx = Math.min(window.innerWidth - 220, Math.max(8, active.curX + 14));
      const gy = Math.min(window.innerHeight - 48, Math.max(8, active.curY - 22));
      active.ghostEl.style.transform = `translate3d(${gx}px, ${gy}px, 0)`;
    }
    updateDropTarget();
  }

  function onUp(e) {
    if (!active) return;
    const wasStarted = active.started;
    const srcIdx = active.srcIdx;
    const dropRow = active.activeDropRow;
    const dropAfter = active.activeDropAfter;
    cleanup();
    if (wasStarted) {
      suppressClickAfterDragUntil = Date.now() + 180;
      e.preventDefault();
      if (dropRow) {
        const targetIdx = Number(dropRow.dataset[idxAttr]);
        if (!isNaN(targetIdx) && onDropAt) onDropAt(srcIdx, targetIdx, dropAfter);
      }
    }
  }

  return function bindRowDragStart(row) {
    row.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      if (e.target.closest("button, input, a, .tr-title-link, .tr-artist-link, .icon-btn")) return;
      const srcIdx = Number(row.dataset[idxAttr]);
      if (isNaN(srcIdx)) return;
      cleanup();
      active = {
        srcIdx,
        srcRow: row,
        startX: e.clientX,
        startY: e.clientY,
        curX: e.clientX,
        curY: e.clientY,
        started: false,
        ghostEl: null,
        activeDropRow: null,
        activeDropAfter: false,
        rafId: null,
        lastTs: 0,
      };
      window.addEventListener("mousemove", onMove, true);
      window.addEventListener("mouseup", onUp, true);
      window.addEventListener("keydown", onKey, true);
    });
  };
}

function reorderQueueItem(fromIdx, toIdx) {
  if (fromIdx === toIdx || fromIdx < 0 || toIdx < 0 || fromIdx >= state.queue.length || toIdx >= state.queue.length) return;
  const curId = state.currentTrack ? state.currentTrack.id : null;
  const curIdx = state.queueIdx;
  const [moved] = state.queue.splice(fromIdx, 1);
  state.queue.splice(toIdx, 0, moved);
  if (fromIdx === curIdx) {
    state.queueIdx = toIdx;
  } else if (fromIdx < curIdx && toIdx >= curIdx) {
    state.queueIdx = curIdx - 1;
  } else if (fromIdx > curIdx && toIdx <= curIdx) {
    state.queueIdx = curIdx + 1;
  } else if (curId && state.queue[state.queueIdx]?.id !== curId) {
    const found = state.queue.findIndex((t) => t.id === curId);
    if (found >= 0) state.queueIdx = found;
  }
  saveLocalSession();
  if (state.drawerOpen && state.drawerTab === "queue") {
    const db = document.getElementById("drawerBody");
    const sc = db ? db.scrollTop : 0;
    renderDrawer().then(() => {
      if (db) {
        db.scrollTop = sc;
        flashDroppedRows(db, [moved.id]);
      }
    });
  }
  if (state.nowPlayingOpen && state.nowPlayingTab === "queue") {
    const box = document.getElementById("npLyricsContainer");
    const sc = box ? box.scrollTop : 0;
    renderNowPlaying().then(() => {
      if (box) {
        box.scrollTop = sc;
        flashDroppedRows(box, [moved.id]);
      }
    });
  }
}

function bindTrackRowEvents(container, tracksRef, sourceLabel = "Плейлист", opts = {}) {
  state.bulkRemoveHandler = opts.onRemoveMany || null;
  state.bulkRemoveLabel = opts.removeLabel || "✕ Удалить из плейлиста";
  updateBulkBar();

  const bindRowDrag = opts.onReorder
    ? attachSmoothListDrag(container, {
        rowSelector: ".track-row",
        idxAttr: "tidx",
        scrollEl: document.getElementById("mainContent"),
        getItem: (i) => tracksRef[i],
        isMultiSelected: (i) => {
          const t = tracksRef[i];
          return !!(t && state.selectedTrackIds.has(t.id) && state.selectedTrackIds.size > 1 && opts.onReorderMany);
        },
        getMultiCount: () => state.selectedTrackIds.size,
        markDraggingRows: (srcRow, multi) => {
          if (multi) container.querySelectorAll(".track-row.selected").forEach((r) => r.classList.add("dragging"));
          else srcRow.classList.add("dragging");
        },
        onDropAt: (srcIdx, targetIdx, dropAfter) => {
          const dragTid = tracksRef[srcIdx] ? tracksRef[srcIdx].id : null;
          if (dragTid && state.selectedTrackIds.has(dragTid) && state.selectedTrackIds.size > 1 && opts.onReorderMany) {
            const insIdx = dropAfter ? Math.min(tracksRef.length, targetIdx + 1) : targetIdx;
            opts.onReorderMany(Array.from(state.selectedTrackIds), insIdx);
          } else {
            let toIdx = dropAfter ? targetIdx + 1 : targetIdx;
            if (srcIdx < toIdx) toIdx -= 1;
            toIdx = Math.max(0, Math.min(tracksRef.length - 1, toIdx));
            if (srcIdx !== toIdx) opts.onReorder(srcIdx, toIdx);
          }
        },
      })
    : null;

  function syncRowSelections() {
    container.querySelectorAll(".track-row").forEach((r) => {
      const sel = state.selectedTrackIds.has(r.dataset.tid);
      r.classList.toggle("selected", sel);
      const cb = r.querySelector(".tr-check");
      if (cb) cb.checked = sel;
    });
    updateBulkBar();
  }

  function toggleRowSelection(idx, tid, shiftKey) {
    if (shiftKey && state.lastSelectedIdx >= 0) {
      const a = Math.min(state.lastSelectedIdx, idx);
      const b = Math.max(state.lastSelectedIdx, idx);
      for (let i = a; i <= b; i++) {
        if (tracksRef[i]) state.selectedTrackIds.add(tracksRef[i].id);
      }
    } else {
      if (state.selectedTrackIds.has(tid)) state.selectedTrackIds.delete(tid);
      else state.selectedTrackIds.add(tid);
      state.lastSelectedIdx = idx;
    }
    syncRowSelections();
  }

  function bindSingleRow(row) {
    const idx = Number(row.dataset.tidx);
    const tid = row.dataset.tid;

    row.addEventListener("click", (e) => {
      if (Date.now() < suppressClickAfterDragUntil) { e.preventDefault(); e.stopPropagation(); return; }
      if (e.target.classList.contains("tr-check")) {
        e.stopPropagation();
        toggleRowSelection(idx, tid, e.shiftKey);
        return;
      }
      if (e.target.dataset.likeTid) { e.stopPropagation(); toggleLike(e.target.dataset.likeTid, e.target); return; }
      if (e.target.dataset.waveTid) { e.stopPropagation(); startTrackWave(e.target.dataset.waveTid, e.target.dataset.waveTitle); return; }
      if (e.target.dataset.addTid) { e.stopPropagation(); openAddToPlaylistModal([e.target.dataset.addTid]); return; }
      if (e.target.dataset.removeTid && opts.onRemove) { e.stopPropagation(); opts.onRemove(e.target.dataset.removeTid); return; }
      if (e.target.dataset.moreTidx !== undefined) {
        e.stopPropagation();
        const tr = tracksRef[Number(e.target.dataset.moreTidx)];
        if (tr) openTrackContextMenu(e.clientX, e.clientY, tr, opts.onRemove);
        return;
      }
      if (e.target.dataset.releaseId) { e.stopPropagation(); navigate({ type: "release", id: e.target.dataset.releaseId }); return; }
      if (e.target.dataset.artistId || e.target.classList.contains("tr-artist-link")) {
        e.stopPropagation();
        const tr = tracksRef[idx];
        if (tr && openArtistOrPicker(e, tr, false)) return;
        if (e.target.dataset.artistId) navigate({ type: "artist", id: e.target.dataset.artistId });
        return;
      }
      if (e.ctrlKey || e.metaKey || e.shiftKey) {
        e.preventDefault();
        toggleRowSelection(idx, tid, e.shiftKey);
        return;
      }
      state.waveActive = false;
      state.waveSourceView = opts.sourceView || null;
      state.waveLabel = sourceLabel;
      playQueue(tracksRef, idx);
    });

    row.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      const tr = tracksRef[idx];
      if (tr) openTrackContextMenu(e.clientX, e.clientY, tr, opts.onRemove);
    });

    if (bindRowDrag) bindRowDrag(row);
  }

  container.querySelectorAll(".track-row").forEach(bindSingleRow);

  // Seamless pagination append without destroying existing DOM nodes (keeps active drag alive!)
  container._appendTrackRows = (chunk, startIdx, editable) => {
    if (!chunk || !chunk.length) return;
    const tmp = document.createElement("div");
    tmp.innerHTML = buildTrackRowsHtml(chunk, startIdx, { editable });
    const frag = document.createDocumentFragment();
    const newRows = Array.from(tmp.children);
    newRows.forEach((r) => {
      bindSingleRow(r);
      frag.appendChild(r);
    });
    container.appendChild(frag);
  };
}

async function renderLikes(main, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю Любимое...</div>`;
  try {
    const data = await apiGet("/api/likes?offset=0&limit=100");
    if (myGen !== state.viewGen) return;
    let loadedTracks = data.tracks || [];
    const total = data.total || loadedTracks.length;
    state.likesCount = total;
    state.likesCover = data.cover || null;
    document.getElementById("likesCountBadge").textContent = total;

    const likesBg = state.likesCover || (loadedTracks[0] && loadedTracks[0].cover) || "";
    main.innerHTML = `
      <div class="artist-hero">
        ${likesBg ? `<div class="artist-hero-bg" style="background-image:url('${esc(likesBg)}')"></div>` : `<div class="artist-hero-bg" style="background:linear-gradient(135deg,#7d4745,#a68b72);"></div>`}
        <div class="detail-header">
          <div class="detail-cover ${state.likesCover ? "" : "likes-cover"}" style="${state.likesCover ? `background-image:url('${esc(state.likesCover)}')` : ""}">
            ${state.likesCover ? "" : "♥"}
            <div class="cover-overlay" id="changeCoverBtn">
              <span>Сменить обложку</span>
              ${state.likesCover ? '<button class="cover-reset-btn" id="resetCoverBtn">Сбросить</button>' : ""}
            </div>
          </div>
          <div class="detail-info">
            <div class="detail-type">Коллекция</div>
            <div class="detail-title">Любимое</div>
            <div class="detail-meta">${total} треков</div>
            <div class="detail-actions">
              <button class="primary-btn" id="btnPlayAll">▶ Слушать</button>
              <button class="secondary-btn" id="btnTrailerLikes">ılı Трейлер</button>
              <button class="secondary-btn" id="btnShuffleAll">⇄ Перемешать</button>
              <button class="secondary-btn" id="btnWaveFromLikes">◉ Сила Звука</button>
              <input class="filter-input" id="localFilter" placeholder="Фильтр по трекам..." />
            </div>
          </div>
        </div>
      </div>
      <div class="track-list" id="trackListBox"></div>
      <div class="load-more-wrap" id="loadMoreWrap"></div>
    `;

    const listBox = document.getElementById("trackListBox");
    const moreWrap = document.getElementById("loadMoreWrap");

    function paint(filterStr = "") {
      const q = filterStr.trim().toLowerCase();
      const shown = q ? loadedTracks.filter((t) => (t.title + " " + t.artists).toLowerCase().includes(q)) : loadedTracks;
      const canDrag = !q;
      listBox.innerHTML = buildTrackRowsHtml(shown, 0, { editable: canDrag });
      bindTrackRowEvents(listBox, shown, "Любимое", {
        sourceView: { type: "likes" },
        removeLabel: "✕ Убрать из Любимого",
        onRemoveMany: async (tids) => {
          try {
            await apiPost("/api/unlike-many", { trackIds: tids });
            const remSet = new Set(tids);
            loadedTracks = loadedTracks.filter((t) => !remSet.has(t.id));
            state.likesCount = Math.max(0, state.likesCount - tids.length);
            document.getElementById("likesCountBadge").textContent = state.likesCount;
            clearSelection();
            paint(document.getElementById("localFilter").value);
            showToast(`Убрано из Любимого: ${tids.length}`);
          } catch (e) {
            showToast("Не удалось убрать треки из Любимого");
          }
        },
        onReorder: canDrag
          ? async (fromIdx, toIdx) => {
              const endIdx = toIdx + 1;
              if (endIdx > 35) {
                showToast("Перетаскивание в Любимом работает для топ-35 (ниже — ПКМ → ↑ Поднять наверх)");
                return;
              }
              const savedScroll = main.scrollTop;
              const [moved] = loadedTracks.splice(fromIdx, 1);
              loadedTracks.splice(toIdx, 0, moved);
              paint("");
              main.scrollTop = savedScroll;
              if (moved) flashDroppedRows(listBox, [moved.id]);
              showToast("Сохраняю порядок в Любимом...");
              try {
                await apiPost("/api/likes/reorder", { prefixIds: loadedTracks.slice(0, endIdx).map((t) => t.id) });
                showToast("Порядок в Любимом сохранён в Звуке!");
              } catch (e) {
                showToast("Ошибка перемещения: " + e.message);
              }
            }
          : null,
        onReorderMany: canDrag
          ? async (selIds, targetIdx) => {
              const selSet = new Set(selIds);
              const targetTrack = loadedTracks[targetIdx];
              const moving = loadedTracks.filter((t) => selSet.has(t.id));
              const remaining = loadedTracks.filter((t) => !selSet.has(t.id));
              let insertAt = targetTrack ? remaining.findIndex((t) => t.id === targetTrack.id) : remaining.length;
              if (insertAt < 0) insertAt = Math.min(targetIdx, remaining.length);
              const endIdx = insertAt + moving.length;
              if (endIdx > 35) {
                showToast("Массовое перемещение в Любимом работает для топ-35 позиций");
                return;
              }
              const savedScroll = main.scrollTop;
              remaining.splice(insertAt, 0, ...moving);
              loadedTracks = remaining;
              paint("");
              main.scrollTop = savedScroll;
              flashDroppedRows(listBox, moving.map((t) => t.id));
              showToast("Сохраняю порядок в Любимом...");
              try {
                await apiPost("/api/likes/reorder", { prefixIds: loadedTracks.slice(0, endIdx).map((t) => t.id) });
                showToast("Порядок в Любимом сохранён в Звуке!");
              } catch (e) {
                showToast("Ошибка перемещения: " + e.message);
              }
            }
          : null,
      });
      if (!q && loadedTracks.length < total) {
        moreWrap.innerHTML = `<button class="secondary-btn" id="btnLoadMore">Загружаю ещё (${loadedTracks.length} / ${total})...</button>`;
        const doLoadMoreLikes = async () => {
          if (myGen !== state.viewGen || loadedTracks.length >= total) return;
          const next = await apiGet(`/api/likes?offset=${loadedTracks.length}&limit=120`);
          if (myGen !== state.viewGen) return;
          const chunk = next.tracks || [];
          if (!chunk.length) return;
          const prevLen = loadedTracks.length;
          loadedTracks.push(...chunk);
          const curFilter = (document.getElementById("localFilter")?.value || "").trim();
          if (!curFilter && listBox._appendTrackRows) {
            listBox._appendTrackRows(chunk, prevLen, true);
            const btnM2 = document.getElementById("btnLoadMore");
            if (loadedTracks.length < total && btnM2) {
              btnM2.textContent = `Загружаю ещё (${loadedTracks.length} / ${total})...`;
            } else {
              if (activeAutoLoadObserver) { activeAutoLoadObserver.disconnect(); activeAutoLoadObserver = null; }
              moreWrap.innerHTML = "";
            }
          } else {
            paint(curFilter);
          }
        };
        const btnM = document.getElementById("btnLoadMore");
        btnM.addEventListener("click", doLoadMoreLikes);
        attachAutoLoadMore(btnM, doLoadMoreLikes);
      } else {
        if (activeAutoLoadObserver) { activeAutoLoadObserver.disconnect(); activeAutoLoadObserver = null; }
        moreWrap.innerHTML = "";
      }
    }
    paint();

    document.getElementById("localFilter").addEventListener("input", (e) => paint(e.target.value));
    document.getElementById("btnPlayAll").addEventListener("click", () => { state.waveActive = false; state.waveSourceView = { type: "likes" }; state.waveLabel = "Любимое"; playQueue(loadedTracks, 0); });
    document.getElementById("btnTrailerLikes").addEventListener("click", () => openTrailerPopup(loadedTracks.slice(0, 12), "Любимое", state.likesCover || (loadedTracks[0] && loadedTracks[0].cover), () => { state.waveActive = false; state.waveSourceView = { type: "likes" }; state.waveLabel = "Любимое"; playQueue(loadedTracks, 0); }));
    document.getElementById("btnShuffleAll").addEventListener("click", () => {
      state.waveActive = false; state.waveSourceView = { type: "likes" }; state.waveLabel = "Любимое";
      playQueue([...loadedTracks].sort(() => Math.random() - 0.5), 0);
    });
    document.getElementById("btnWaveFromLikes").addEventListener("click", () => { state.waveMode = "balanced"; startWave(); });
    bindCoverChange("likes", () => renderLikes(main));
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function renderPlaylist(main, pid, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю плейлист...</div>`;
  try {
    const data = await apiGet(`/api/playlist/${encodeURIComponent(pid)}?offset=0&limit=70`);
    if (myGen !== state.viewGen) return;
    let loadedTracks = data.tracks || [];
    const total = data.total || loadedTracks.length;

    const totalDur = loadedTracks.reduce((s, t) => s + (t.duration || 0), 0);
    const isPinned = getPinnedPlaylists().includes(String(pid));

    const plBg = data.cover || (loadedTracks[0] && loadedTracks[0].cover) || "";
    main.innerHTML = `
      <div class="artist-hero">
        ${plBg ? `<div class="artist-hero-bg" style="background-image:url('${esc(plBg)}')"></div>` : ""}
        <div class="detail-header">
          <div class="detail-cover" style="${data.cover ? `background-image:url('${esc(data.cover)}')` : ""}">
            <div class="cover-overlay" id="changeCoverBtn">
              <span>Сменить обложку</span>
              ${data.hasCustomCover ? '<button class="cover-reset-btn" id="resetCoverBtn">Сбросить</button>' : ""}
            </div>
          </div>
          <div class="detail-info">
            <div class="detail-type">Плейлист</div>
            <div class="detail-title">${esc(data.title)}</div>
            <div class="detail-meta">${total} треков${totalDur ? " · " + fmtDurationStats(totalDur) : ""}</div>
            ${data.tags && data.tags.length ? `<div class="detail-tags" id="plTagsWrap">${data.tags.map((t, i) => `<button class="fc-tag" data-tag-idx="${i}">${esc(t.label)}</button>`).join("")}</div>` : ""}
            <div class="detail-actions">
              <button class="primary-btn" id="btnPlayAll">▶ Слушать</button>
              <button class="secondary-btn" id="btnTrailerPl" title="Трейлер: 15-сек хайлайты треков">ılı Трейлер</button>
              <button class="secondary-btn" id="btnShuffleAll">⇄ Перемешать</button>
              <button class="secondary-btn" id="btnWavePl">◉ Волна</button>
              <button class="secondary-btn" id="btnPinPl" title="Закрепить сверху">${SVG_PIN}${isPinned ? " Закреплён" : ""}</button>
              <button class="secondary-btn" id="btnMorePl" title="Меню плейлиста">⋯</button>
            </div>
          </div>
        </div>
      </div>
      <div class="playlist-toolbar">
        <select class="sort-select" id="plSortSelect" title="Предпросмотр сортировки (сохраняется только по кнопке)">
          <option value="">Сортировка...</option>
          <option value="vibe">✦ По вайбу и плавности (ИИ)</option>
          <option value="title">По названию (А–Я)</option>
          <option value="title_desc">По названию (Я–А)</option>
          <option value="artist">По артисту (А–Я)</option>
          <option value="album">По альбому (А–Я)</option>
          <option value="date_new">По дате выхода (сначала новые)</option>
          <option value="date_old">По дате выхода (сначала старые)</option>
          <option value="duration">По длительности (сначала короткие)</option>
          <option value="duration_desc">По длительности (сначала длинные)</option>
          <option value="reverse">Развернуть порядок</option>
        </select>
        ${data.hasOriginalOrder ? `<button class="secondary-btn" id="btnRestoreOrigSort" style="padding:7px 14px;font-size:12.5px;" title="Вернуть самый первый сохранённый порядок плейлиста">↺ Исходный порядок</button>` : ""}
        <input class="filter-input" id="localFilter" placeholder="Фильтр по трекам..." />
      </div>
      <div class="sort-preview-bar hidden" id="plSortPreviewBar">
        <span id="plSortPreviewText">Предпросмотр сортировки — изменения ещё не сохранены</span>
        <div class="sort-preview-actions">
          <button class="primary-btn" id="btnSaveSortOrder" style="padding:6px 14px;font-size:12.5px;">✓ Сохранить порядок</button>
          <button class="secondary-btn" id="btnCancelSortOrder" style="padding:6px 14px;font-size:12.5px;">✕ Отменить</button>
        </div>
      </div>
      <div class="track-list" id="trackListBox"></div>
      <div class="load-more-wrap" id="loadMoreWrap"></div>
    `;

    const listBox = document.getElementById("trackListBox");
    const moreWrap = document.getElementById("loadMoreWrap");

    let loadAllPromise = null;
    async function ensureAllLoaded() {
      if (loadedTracks.length >= total) return;
      if (loadAllPromise) return loadAllPromise;
      loadAllPromise = (async () => {
        try {
          while (loadedTracks.length < total) {
            const next = await apiGet(`/api/playlist/${encodeURIComponent(pid)}?offset=${loadedTracks.length}&limit=200`);
            const chunk = next.tracks || [];
            if (!chunk.length) break;
            const seen = new Set(loadedTracks.map((t) => t.id));
            const fresh = chunk.filter((t) => !seen.has(t.id));
            if (!fresh.length) break;
            const prevLen = loadedTracks.length;
            loadedTracks.push(...fresh);
            const curFilter = (document.getElementById("localFilter")?.value || "").trim();
            if (myGen === state.viewGen && !curFilter && listBox._appendTrackRows) {
              listBox._appendTrackRows(fresh, prevLen, true);
            }
          }
          if (myGen === state.viewGen && loadedTracks.length >= total) {
            if (activeAutoLoadObserver) { activeAutoLoadObserver.disconnect(); activeAutoLoadObserver = null; }
            moreWrap.innerHTML = "";
          }
        } finally {
          loadAllPromise = null;
        }
      })();
      return loadAllPromise;
    }

    let saveQueueTimer = null;
    async function saveOrderToZvuk() {
      try {
        await apiPost("/api/playlist/reorder", { playlistId: pid, trackIds: loadedTracks.map((t) => t.id) });
        showToast("Порядок треков сохранён в Звуке");
      } catch (e) {
        showToast("Ошибка сохранения порядка");
      }
    }
    function scheduleSaveOrder() {
      clearTimeout(saveQueueTimer);
      saveQueueTimer = setTimeout(async () => {
        await ensureAllLoaded();
        await saveOrderToZvuk();
      }, 280);
    }

    function paint(filterStr = "") {
      const q = filterStr.trim().toLowerCase();
      const shown = q ? loadedTracks.filter((t) => (t.title + " " + t.artists).toLowerCase().includes(q)) : loadedTracks;
      const canDrag = !q;
      listBox.innerHTML = buildTrackRowsHtml(shown, 0, { editable: true });
      bindTrackRowEvents(listBox, shown, data.title, {
        sourceView: { type: "playlist", id: pid },
        onRemove: async (tid) => {
          try {
            await apiPost("/api/playlist/remove", { playlistId: pid, trackId: tid });
            loadedTracks = loadedTracks.filter((t) => t.id !== tid);
            state.selectedTrackIds.delete(tid);
            paint(document.getElementById("localFilter").value);
            loadLibraryMeta();
            showToast("Трек удалён из плейлиста");
          } catch (e) {
            showToast("Не удалось удалить трек");
          }
        },
        onRemoveMany: async (tids) => {
          try {
            await apiPost("/api/playlist/remove", { playlistId: pid, trackIds: tids });
            const remSet = new Set(tids);
            loadedTracks = loadedTracks.filter((t) => !remSet.has(t.id));
            clearSelection();
            paint(document.getElementById("localFilter").value);
            loadLibraryMeta();
            showToast(`Удалено треков: ${tids.length}`);
          } catch (e) {
            showToast("Не удалось удалить треки");
          }
        },
        onReorder: canDrag
          ? (fromIdx, toIdx) => {
              const savedScroll = main.scrollTop;
              const [moved] = loadedTracks.splice(fromIdx, 1);
              loadedTracks.splice(toIdx, 0, moved);
              paint("");
              main.scrollTop = savedScroll;
              if (moved) flashDroppedRows(listBox, [moved.id]);
              scheduleSaveOrder();
            }
          : null,
        onReorderMany: canDrag
          ? (selIds, targetIdx) => {
              const savedScroll = main.scrollTop;
              const selSet = new Set(selIds);
              const targetTrack = loadedTracks[targetIdx];
              const moving = loadedTracks.filter((t) => selSet.has(t.id));
              const remaining = loadedTracks.filter((t) => !selSet.has(t.id));
              let insertAt = targetTrack ? remaining.findIndex((t) => t.id === targetTrack.id) : remaining.length;
              if (insertAt < 0) insertAt = Math.min(targetIdx, remaining.length);
              remaining.splice(insertAt, 0, ...moving);
              loadedTracks = remaining;
              paint("");
              main.scrollTop = savedScroll;
              flashDroppedRows(listBox, moving.map((t) => t.id));
              scheduleSaveOrder();
            }
          : null,
      });
      if (!q && loadedTracks.length < total) {
        moreWrap.innerHTML = `<button class="secondary-btn" id="btnLoadMore">Загружаю ещё (${loadedTracks.length} / ${total})...</button>`;
        const doLoadMorePl = async () => {
          if (myGen !== state.viewGen || loadedTracks.length >= total) return;
          const next = await apiGet(`/api/playlist/${encodeURIComponent(pid)}?offset=${loadedTracks.length}&limit=150`);
          if (myGen !== state.viewGen) return;
          const chunk = next.tracks || [];
          if (!chunk.length) return;
          const seen = new Set(loadedTracks.map((t) => t.id));
          const fresh = chunk.filter((t) => !seen.has(t.id));
          if (!fresh.length) return;
          const prevLen = loadedTracks.length;
          loadedTracks.push(...fresh);
          const curFilter = (document.getElementById("localFilter")?.value || "").trim();
          if (!curFilter && listBox._appendTrackRows) {
            listBox._appendTrackRows(fresh, prevLen, true);
            const btnM2 = document.getElementById("btnLoadMore");
            if (loadedTracks.length < total && btnM2) {
              btnM2.textContent = `Загружаю ещё (${loadedTracks.length} / ${total})...`;
            } else {
              if (activeAutoLoadObserver) { activeAutoLoadObserver.disconnect(); activeAutoLoadObserver = null; }
              moreWrap.innerHTML = "";
            }
          } else {
            paint(curFilter);
          }
        };
        const btnM = document.getElementById("btnLoadMore");
        btnM.addEventListener("click", doLoadMorePl);
        attachAutoLoadMore(btnM, doLoadMorePl);
      } else {
        if (activeAutoLoadObserver) { activeAutoLoadObserver.disconnect(); activeAutoLoadObserver = null; }
        moreWrap.innerHTML = "";
      }
    }
    paint();

    let orderBeforePreview = null;
    const previewBar = document.getElementById("plSortPreviewBar");
    const previewText = document.getElementById("plSortPreviewText");

    function showSortPreview(label) {
      previewText.textContent = `${label} — порядок не сохранён (если уйдёшь со страницы, всё останется как было)`;
      previewBar.classList.remove("hidden");
    }
    function hideSortPreview() {
      orderBeforePreview = null;
      previewBar.classList.add("hidden");
    }

    document.getElementById("btnSaveSortOrder").addEventListener("click", async () => {
      await saveOrderToZvuk();
      hideSortPreview();
    });
    document.getElementById("btnCancelSortOrder").addEventListener("click", () => {
      if (orderBeforePreview) {
        loadedTracks = orderBeforePreview;
        paint(document.getElementById("localFilter").value);
      }
      hideSortPreview();
      showToast("Предпросмотр сортировки отменён");
    });

    const origBtn = document.getElementById("btnRestoreOrigSort");
    if (origBtn) {
      origBtn.addEventListener("click", async () => {
        try {
          await ensureAllLoaded();
          if (!orderBeforePreview) orderBeforePreview = [...loadedTracks];
          const res = await apiPost("/api/playlist/restore-original", { playlistId: pid, preview: true });
          if (res && res.tracks && res.tracks.length) {
            loadedTracks = res.tracks;
            paint(document.getElementById("localFilter").value);
            showSortPreview("↺ Предпросмотр исходного порядка");
          }
        } catch (err) {
          showToast("Не удалось загрузить исходный порядок: " + err.message);
        }
      });
    }

    const sortLabels = {
      vibe: "✦ По вайбу и плавности",
      title: "По названию (А–Я)",
      title_desc: "По названию (Я–А)",
      artist: "По артисту",
      album: "По альбому",
      date_new: "По дате (сначала новые)",
      date_old: "По дате (сначала старые)",
      duration: "По длительности (сначала короткие)",
      duration_desc: "По длительности (сначала длинные)",
      reverse: "Развёрнутый порядок",
    };

    document.getElementById("plSortSelect").addEventListener("change", async (e) => {
      const mode = e.target.value;
      if (!mode) return;
      e.target.value = "";
      await ensureAllLoaded();
      if (!orderBeforePreview) orderBeforePreview = [...loadedTracks];

  if (mode === "vibe") {
        // Analyze real audio features (energy, brightness, BPM, intro/outro) using the DJ analyzer!
        const toAnalyze = loadedTracks.slice(0, 45);
        const needCount = toAnalyze.filter((t) => !state.djAnalysisCache[t.id] || state.djAnalysisCache[t.id].energy === undefined).length;
        if (needCount > 0) {
          showToast(`Анализирую звучание треков для плавных переходов (0/${needCount})...`);
          let doneN = 0;
          const batchSize = 5;
          for (let i = 0; i < toAnalyze.length; i += batchSize) {
            const chunk = toAnalyze.slice(i, i + batchSize).filter((t) => !state.djAnalysisCache[t.id] || state.djAnalysisCache[t.id].energy === undefined);
            if (!chunk.length) continue;
            await Promise.all(chunk.map((t) => analyzeTrackForDj(t).catch(() => null)));
            doneN += chunk.length;
            showToast(`Анализирую звучание треков (${Math.min(doneN, needCount)}/${needCount})...`);
          }
        }
        const audioFeatures = {};
        for (const t of loadedTracks) {
          const af = state.djAnalysisCache[t.id];
          if (af && af.energy !== undefined) {
            audioFeatures[t.id] = {
              energy: af.energy,
              brightness: af.brightness,
              bpm: af.bpm,
              introEnergy: af.introEnergy,
              outroEnergy: af.outroEnergy,
              dropSec: af.dropSec,
              outroSec: af.outroSec,
            };
          }
        }
        showToast("Выстраиваю идеальную плавность переходов (ИИ + аудио-анализ)...");
        try {
          const sr = await apiPost("/api/playlist/sort-vibe", { playlistId: pid, preview: true, audioFeatures });
          if (sr && sr.tracks && sr.tracks.length) {
            loadedTracks = sr.tracks;
          }
          paint(document.getElementById("localFilter").value);
          showSortPreview(sr && sr.aiUsed ? `✦ Предпросмотр ИИ + Аудио (${sr.aiModel})` : "✦ Предпросмотр по вайбу и звучанию");
        } catch (err) {
          showToast("Ошибка сортировки: " + err.message);
        }
        return;
      }
      if (mode === "title") loadedTracks.sort((a, b) => (a.title || "").localeCompare(b.title || "", "ru"));
      else if (mode === "title_desc") loadedTracks.sort((a, b) => (b.title || "").localeCompare(a.title || "", "ru"));
      else if (mode === "artist") loadedTracks.sort((a, b) => (a.artists || "").localeCompare(b.artists || "", "ru"));
      else if (mode === "album") loadedTracks.sort((a, b) => (a.album || "").localeCompare(b.album || "", "ru"));
      else if (mode === "date_new" || mode === "date_old") {
        loadedTracks.sort((a, b) => {
          const da = String(a.releaseDate || "").trim();
          const db = String(b.releaseDate || "").trim();
          if (!da && !db) return 0;
          if (!da) return 1;
          if (!db) return -1;
          return mode === "date_new" ? db.localeCompare(da) : da.localeCompare(db);
        });
      }
      else if (mode === "duration") loadedTracks.sort((a, b) => Number(a.duration || 0) - Number(b.duration || 0));
      else if (mode === "duration_desc") loadedTracks.sort((a, b) => Number(b.duration || 0) - Number(a.duration || 0));
      else if (mode === "reverse") loadedTracks.reverse();
      paint(document.getElementById("localFilter").value);
      showSortPreview(`Предпросмотр: ${sortLabels[mode] || mode}`);
    });

    document.getElementById("localFilter").addEventListener("input", (e) => paint(e.target.value));
    document.getElementById("btnPlayAll").addEventListener("click", () => { state.waveActive = false; state.waveSourceView = { type: "playlist", id: pid }; state.waveLabel = data.title; playQueue(loadedTracks, 0); });
    document.getElementById("btnTrailerPl").addEventListener("click", () => openTrailerPopup(loadedTracks.slice(0, 12), data.title, data.cover, () => { state.waveActive = false; state.waveSourceView = { type: "playlist", id: pid }; state.waveLabel = data.title; playQueue(loadedTracks, 0); }));
    document.getElementById("btnShuffleAll").addEventListener("click", () => {
      state.waveActive = false; state.waveSourceView = { type: "playlist", id: pid }; state.waveLabel = data.title;
      playQueue([...loadedTracks].sort(() => Math.random() - 0.5), 0);
    });
    document.getElementById("btnWavePl").addEventListener("click", () => {
      state.waveMode = "playlist";
      state.wavePlaylistId = pid;
      state.waveLabel = `Волна · ${data.title}`;
      startWave();
    });
    document.getElementById("btnPinPl").addEventListener("click", (e) => {
      togglePinPlaylist(pid);
      e.currentTarget.innerHTML = `${SVG_PIN}${getPinnedPlaylists().includes(String(pid)) ? " Закреплён" : ""}`;
    });
    document.getElementById("btnMorePl").addEventListener("click", (e) => {
      e.stopPropagation();
      openPlaylistContextMenu(e.clientX, e.clientY, { id: pid, title: data.title, trackCount: total });
    });
    const ptWrap = document.getElementById("plTagsWrap");
    if (ptWrap && data.tags) bindTagsEvents(ptWrap, data.tags, { tracks: loadedTracks.slice(0, 6), title: data.title });
    bindCoverChange(pid, async () => { await loadLibraryMeta(); renderPlaylist(main, pid); });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

function bindCoverChange(key, onDone) {
  const btn = document.getElementById("changeCoverBtn");
  const reset = document.getElementById("resetCoverBtn");
  if (reset) {
    reset.addEventListener("click", async (e) => {
      e.stopPropagation();
      await apiPost("/api/cover", { id: key, remove: true });
      showToast("Обложка сброшена");
      onDone();
    });
  }
  if (btn) {
    btn.addEventListener("click", async () => {
      const fp = await window.zvukApp.pickCoverImage();
      if (!fp) return;
      await apiPost("/api/cover", { id: key, filePath: fp });
      showToast("Своя обложка установлена!");
      onDone();
    });
  }
}

async function renderSearch(main, query, myGen = state.viewGen) {
  if (!query) {
    const hist = getSearchHistory();
    const browseTiles = [
      { title: "Фонк / Андеграунд", sub: "Тяжёлый бас и андеграунд", bg: "linear-gradient(135deg,#2b1f24,#141214)", genre: "underground", mood: "aggressive" },
      { title: "Эмо-рэп / Cloud", sub: "Глубокий и атмосферный звук", bg: "linear-gradient(135deg,#25212c,#131217)", genre: "emo", mood: "sad" },
      { title: "Гиперпоп / Глитч", sub: "Быстрые биты и энергия", bg: "linear-gradient(135deg,#2e251d,#151210)", genre: "hyperpop", mood: "energetic" },
      { title: "Японский / Аниме", sub: "Токио, J-Pop и Камакура", bg: "linear-gradient(135deg,#2a2121,#141111)", genre: "jpop", language: "japanese" },
      { title: "Ночной чилл", sub: "Спокойно и без суеты", bg: "linear-gradient(135deg,#1d2428,#101315)", mood: "calm", activity: "sleep" },
      { title: "Игры / Катка", sub: "Для Valorant, CS и фокуса", bg: "linear-gradient(135deg,#26241d,#141310)", activity: "gaming", mood: "aggressive" },
      { title: "Новые открытия", sub: "То, чего нет в Любимом", bg: "linear-gradient(135deg,#232924,#111412)", mode: "discovery" },
      { title: "Недавно добавленное", sub: "Твои свежие лайки", bg: "linear-gradient(135deg,#2b2520,#141210)", mode: "recent_added" },
      { title: "В дороге", sub: "Идеально в наушниках или авто", bg: "linear-gradient(135deg,#212529,#111315)", activity: "road" },
      { title: "Русский вайб", sub: "Треки на русском языке", bg: "linear-gradient(135deg,#292124,#141112)", language: "russian" },
    ];
    main.innerHTML = `
      <h2 class="section-title">Поиск</h2>
      <div class="search-hero-bar">
        <span style="font-size:18px;color:var(--text-dim);">⌕</span>
        <input type="text" id="pageSearchInput" placeholder="Что хочешь послушать? Трек, артист, альбом..." autocomplete="off" />
        <button class="primary-btn" id="pageSearchBtn" style="padding:8px 18px;">Найти</button>
      </div>

      ${
        hist.length
          ? `<div class="search-hist-head">
               <span style="font-size:13.5px;color:var(--text-dim);font-weight:600;">Недавние запросы</span>
               <button class="secondary-btn" id="btnClearSearchHist" style="padding:5px 12px;font-size:12px;">Очистить</button>
             </div>
             <div class="search-hist-list" style="margin-bottom:26px;">
               ${hist
                 .map(
                   (q) => `
                 <div class="search-hist-chip" data-hq="${esc(q)}">
                   <span>⌕ ${esc(q)}</span>
                   <button class="search-hist-del" data-hdel="${esc(q)}" title="Удалить">✕</button>
                 </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }

      ${renderPromptWaveCardHtml("search")}

      <h3 class="section-title" style="font-size:19px;">Обзор по жанрам и ситуациям</h3>
      <div class="browse-grid">
        ${browseTiles
          .map(
            (b, i) => `
          <div class="browse-tile" style="background:${b.bg};" data-btile="${i}">
            <div class="browse-tile-title">${esc(b.title)}</div>
            <div class="browse-tile-sub">${esc(b.sub)}</div>
          </div>`
          )
          .join("")}
      </div>

      ${
        state.recentArtists.length
          ? `<h3 class="section-title" style="font-size:19px;">Часто ищешь и слушаешь</h3>
             <div class="artist-wave-strip">
               ${state.recentArtists.slice(0, 10).map((ar) => `<div class="artist-wave-card" data-s-ar="${esc(ar.id)}"><div class="aw-avatar" style="${ar.image ? `background-image:url('${esc(ar.image)}')` : ""}"></div><div class="aw-name">${esc(ar.title)}</div></div>`).join("")}
             </div>`
          : ""
      }
    `;

    const psInp = document.getElementById("pageSearchInput");
    const psBtn = document.getElementById("pageSearchBtn");
    const runPageSearch = () => {
      const q = psInp.value.trim();
      document.getElementById("globalSearch").value = q;
      if (q) navigate({ type: "search", query: q });
    };
    psBtn.addEventListener("click", runPageSearch);
    psInp.addEventListener("keydown", (e) => { if (e.key === "Enter") runPageSearch(); });
    psInp.addEventListener("input", () => { document.getElementById("globalSearch").value = psInp.value; });
    psInp.focus();

    bindPromptWaveCard(main, "search", () => renderSearch(main, ""));

    main.querySelectorAll("[data-btile]").forEach((el) => {
      el.addEventListener("click", () => {
        const b = browseTiles[Number(el.dataset.btile)];
        state.waveMode = b.mode || "balanced";
        state.waveMood = b.mood || "any";
        state.waveActivity = b.activity || "any";
        state.waveGenre = b.genre || "any";
        state.waveLanguage = b.language || "any";
        state.waveSeedArtistId = null;
        state.waveSeedTrackId = null;
        state.waveLabel = b.title;
        startWave(true);
      });
    });

    main.querySelectorAll("[data-s-ar]").forEach((el) => el.addEventListener("click", () => navigate({ type: "artist", id: el.dataset.sAr })));

    const clearBtn = document.getElementById("btnClearSearchHist");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        localStorage.removeItem("zvuk_search_history");
        renderSearch(main, "");
      });
    }
    main.querySelectorAll("[data-hq]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.dataset.hdel) {
          e.stopPropagation();
          removeSearchQuery(e.target.dataset.hdel);
          renderSearch(main, "");
          return;
        }
        const q = el.dataset.hq;
        document.getElementById("globalSearch").value = q;
        navigate({ type: "search", query: q });
      });
    });
    return;
  }
  saveSearchQuery(query);
  main.innerHTML = `<div class="loading-state">Ищу «${esc(query)}»...</div>`;
  try {
    const data = await apiGet(`/api/search?q=${encodeURIComponent(query)}`);
    if (myGen !== state.viewGen) return;
    const tracks = [...(data.tracks || [])];
    const artists = [...(data.artists || [])];
    const releases = [...(data.releases || [])];
    const playlists = [...(data.playlists || [])];
    const cursors = { ...(data.cursors || {}) };
    const totals = { ...(data.totals || {}) };
    let artistsExpanded = false;
    let releasesExpanded = false;
    let playlistsExpanded = false;

    main.innerHTML = `
      <div class="search-hero-bar">
        <span style="font-size:18px;color:var(--text-dim);">⌕</span>
        <input type="text" id="pageSearchResInput" value="${esc(query)}" placeholder="Трек, артист, альбом, плейлист..." autocomplete="off" />
        <button class="primary-btn" id="pageSearchResBtn" style="padding:8px 18px;">Найти</button>
      </div>
      <h2 class="section-title">Результаты по «${esc(query)}»</h2>
      <div id="searchArtistsSec"></div>
      <div id="searchTracksSec"></div>
      <div id="searchReleasesSec"></div>
      <div id="searchPlaylistsSec"></div>
      ${!tracks.length && !artists.length && !releases.length && !playlists.length ? '<div class="loading-state">Ничего не найдено</div>' : ""}
    `;

    const rInp = document.getElementById("pageSearchResInput");
    const rBtn = document.getElementById("pageSearchResBtn");
    const runResSearch = () => {
      const nq = rInp.value.trim();
      document.getElementById("globalSearch").value = nq;
      navigate({ type: "search", query: nq });
    };
    rBtn.addEventListener("click", runResSearch);
    rInp.addEventListener("keydown", (e) => { if (e.key === "Enter") runResSearch(); });

    async function loadMoreSearch(kind, btn) {
      if (!cursors[kind]) return;
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Загружаю...";
      try {
        const res = await apiGet(`/api/search/more?q=${encodeURIComponent(query)}&kind=${kind}&cursor=${encodeURIComponent(cursors[kind])}&limit=30`);
        if (myGen !== state.viewGen) return;
        const arr = res.items || [];
        const target = kind === "tracks" ? tracks : kind === "artists" ? artists : kind === "releases" ? releases : playlists;
        const seen = new Set(target.map((x) => String(x.id)));
        for (const it of arr) {
          if (it && !seen.has(String(it.id))) {
            seen.add(String(it.id));
            target.push(it);
          }
        }
        cursors[kind] = res.hasMore ? (res.cursor || "") : "";
        if (res.total != null) totals[kind] = res.total;
        if (kind === "artists") { artistsExpanded = true; paintArtists(); }
        else if (kind === "tracks") paintTracks();
        else if (kind === "releases") { releasesExpanded = true; paintReleases(); }
        else if (kind === "playlists") { playlistsExpanded = true; paintPlaylists(); }
      } catch (err) {
        btn.disabled = false;
        btn.textContent = orig;
        showToast("Не удалось загрузить ещё");
      }
    }

    function paintArtists() {
      const sec = document.getElementById("searchArtistsSec");
      if (!artists.length) { sec.innerHTML = ""; return; }
      const shown = artistsExpanded ? artists : artists.slice(0, 8);
      const canExpandLocal = !artistsExpanded && artists.length > 8;
      const canLoadMore = !!cursors.artists;
      const totTxt = totals.artists ? ` (${artists.length} из ${totals.artists})` : ` (${artists.length})`;
      sec.innerHTML = `
        <div class="search-section-head">
          <h3 class="section-title">Исполнители${totTxt}</h3>
          ${canExpandLocal ? `<button class="secondary-btn" id="btnExpandArtists" style="padding:5px 12px;font-size:12px;">Развернуть (${artists.length})</button>` : (artistsExpanded && artists.length > 8 ? `<button class="secondary-btn" id="btnCollapseArtists" style="padding:5px 12px;font-size:12px;">Свернуть</button>` : "")}
        </div>
        <div class="cards-grid">${shown.map((a) => `<div class="media-card" data-open-artist="${esc(a.id)}"><div class="card-cover round" style="${a.image ? `background-image:url('${esc(a.image)}')` : ""}"></div><div class="card-title" style="text-align:center;">${esc(a.title)}</div></div>`).join("")}</div>
        ${(artistsExpanded || artists.length <= 8) && canLoadMore ? `<div class="search-more-wrap"><button class="secondary-btn" id="btnMoreArtists">Показать ещё исполнителей</button></div>` : ""}
      `;
      sec.querySelectorAll("[data-open-artist]").forEach((el) => el.addEventListener("click", () => navigate({ type: "artist", id: el.dataset.openArtist })));
      const expBtn = document.getElementById("btnExpandArtists");
      if (expBtn) expBtn.addEventListener("click", () => { artistsExpanded = true; paintArtists(); });
      const colBtn = document.getElementById("btnCollapseArtists");
      if (colBtn) colBtn.addEventListener("click", () => { artistsExpanded = false; paintArtists(); });
      const moreBtn = document.getElementById("btnMoreArtists");
      if (moreBtn) moreBtn.addEventListener("click", () => loadMoreSearch("artists", moreBtn));
    }

    function paintTracks() {
      const sec = document.getElementById("searchTracksSec");
      if (!tracks.length) { sec.innerHTML = ""; return; }
      const totTxt = totals.tracks ? ` (${tracks.length} из ${totals.tracks})` : ` (${tracks.length})`;
      sec.innerHTML = `
        <div class="search-section-head">
          <h3 class="section-title">Треки${totTxt}</h3>
        </div>
        <div class="track-list" id="searchTracks"></div>
        ${cursors.tracks ? `<div class="search-more-wrap"><button class="secondary-btn" id="btnMoreTracks">Показать ещё треки (+30)</button></div>` : ""}
      `;
      const box = document.getElementById("searchTracks");
      box.innerHTML = buildTrackRowsHtml(tracks, 0);
      bindTrackRowEvents(box, tracks, `Поиск · ${query}`);
      const moreBtn = document.getElementById("btnMoreTracks");
      if (moreBtn) {
        const doMore = () => loadMoreSearch("tracks", moreBtn);
        moreBtn.addEventListener("click", doMore);
        attachAutoLoadMore(moreBtn, doMore);
      }
    }

    function paintReleases() {
      const sec = document.getElementById("searchReleasesSec");
      if (!releases.length) { sec.innerHTML = ""; return; }
      const shown = releasesExpanded ? releases : releases.slice(0, 8);
      const canExpandLocal = !releasesExpanded && releases.length > 8;
      const totTxt = totals.releases ? ` (${releases.length} из ${totals.releases})` : ` (${releases.length})`;
      sec.innerHTML = `
        <div class="search-section-head">
          <h3 class="section-title">Альбомы${totTxt}</h3>
          ${canExpandLocal ? `<button class="secondary-btn" id="btnExpandReleases" style="padding:5px 12px;font-size:12px;">Развернуть (${releases.length})</button>` : (releasesExpanded && releases.length > 8 ? `<button class="secondary-btn" id="btnCollapseReleases" style="padding:5px 12px;font-size:12px;">Свернуть</button>` : "")}
        </div>
        <div class="cards-grid">${shown.map((r) => `<div class="media-card" data-open-rel="${esc(r.id)}"><div class="card-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div><div class="card-title">${esc(r.title)}</div><div class="card-sub">${esc(r.artists)}</div></div>`).join("")}</div>
        ${(releasesExpanded || releases.length <= 8) && cursors.releases ? `<div class="search-more-wrap"><button class="secondary-btn" id="btnMoreReleases">Показать ещё альбомы</button></div>` : ""}
      `;
      sec.querySelectorAll("[data-open-rel]").forEach((el) => el.addEventListener("click", () => navigate({ type: "release", id: el.dataset.openRel })));
      const expBtn = document.getElementById("btnExpandReleases");
      if (expBtn) expBtn.addEventListener("click", () => { releasesExpanded = true; paintReleases(); });
      const colBtn = document.getElementById("btnCollapseReleases");
      if (colBtn) colBtn.addEventListener("click", () => { releasesExpanded = false; paintReleases(); });
      const moreBtn = document.getElementById("btnMoreReleases");
      if (moreBtn) moreBtn.addEventListener("click", () => loadMoreSearch("releases", moreBtn));
    }

    function paintPlaylists() {
      const sec = document.getElementById("searchPlaylistsSec");
      if (!playlists.length) { sec.innerHTML = ""; return; }
      const shown = playlistsExpanded ? playlists : playlists.slice(0, 8);
      const canExpandLocal = !playlistsExpanded && playlists.length > 8;
      const totTxt = totals.playlists ? ` (${playlists.length} из ${totals.playlists})` : ` (${playlists.length})`;
      sec.innerHTML = `
        <div class="search-section-head">
          <h3 class="section-title">Плейлисты пользователей${totTxt}</h3>
          ${canExpandLocal ? `<button class="secondary-btn" id="btnExpandPlaylists" style="padding:5px 12px;font-size:12px;">Развернуть (${playlists.length})</button>` : (playlistsExpanded && playlists.length > 8 ? `<button class="secondary-btn" id="btnCollapsePlaylists" style="padding:5px 12px;font-size:12px;">Свернуть</button>` : "")}
        </div>
        <div class="cards-grid">${shown.map((p) => `<div class="media-card" data-open-pubpl="${esc(p.id)}"><div class="card-cover" style="${p.cover ? `background-image:url('${esc(p.cover)}')` : ""}"></div><div class="card-title">${esc(p.title)}</div><div class="card-sub">${p.trackCount ? p.trackCount + " треков" : "Плейлист"}</div></div>`).join("")}</div>
        ${(playlistsExpanded || playlists.length <= 8) && cursors.playlists ? `<div class="search-more-wrap"><button class="secondary-btn" id="btnMorePlaylists">Показать ещё плейлисты</button></div>` : ""}
      `;
      sec.querySelectorAll("[data-open-pubpl]").forEach((el) => el.addEventListener("click", () => navigate({ type: "playlist", id: el.dataset.openPubpl })));
      const expBtn = document.getElementById("btnExpandPlaylists");
      if (expBtn) expBtn.addEventListener("click", () => { playlistsExpanded = true; paintPlaylists(); });
      const colBtn = document.getElementById("btnCollapsePlaylists");
      if (colBtn) colBtn.addEventListener("click", () => { playlistsExpanded = false; paintPlaylists(); });
      const moreBtn = document.getElementById("btnMorePlaylists");
      if (moreBtn) moreBtn.addEventListener("click", () => loadMoreSearch("playlists", moreBtn));
    }

    paintArtists();
    paintTracks();
    paintReleases();
    paintPlaylists();
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function copyImageToClipboard(imgUrl) {
  if (!imgUrl) return;
  try {
    const resp = await fetch(imgUrl);
    const blob = await resp.blob();
    const bmp = await createImageBitmap(blob);
    const cvs = document.createElement("canvas");
    cvs.width = bmp.width;
    cvs.height = bmp.height;
    cvs.getContext("2d").drawImage(bmp, 0, 0);
    const pngBlob = await new Promise((resolve) => cvs.toBlob(resolve, "image/png"));
    if (pngBlob && navigator.clipboard && typeof ClipboardItem !== "undefined") {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": pngBlob })]);
      showToast("Фото скопировано в буфер обмена");
      return;
    }
  } catch (e) {}
  try {
    await navigator.clipboard.writeText(imgUrl);
    showToast("Ссылка на фото скопирована");
  } catch (e) {
    showToast("Не удалось скопировать фото");
  }
}

async function saveImageFile(imgUrl, name = "artist") {
  if (!imgUrl) return;
  const safe = String(name || "photo").replace(/[\\/:*?"<>|]+/g, "_").trim() || "photo";
  try {
    const resp = await fetch(imgUrl);
    const blob = await resp.blob();
    const ext = (blob.type || "").includes("png") ? "png" : (blob.type || "").includes("webp") ? "webp" : "jpg";
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = `${safe}.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objUrl), 4000);
    showToast(`Сохранено: ${safe}.${ext}`);
  } catch (e) {
    window.zvukApp.openExternal(imgUrl);
  }
}

let currentLightboxImg = { url: "", title: "" };
function openImageLightbox(url, title = "Фото") {
  if (!url) return;
  const hiRes = String(url).replace(/size=\d+x\d+/i, "size=1200x1200");
  currentLightboxImg = { url: hiRes, title };
  document.getElementById("lightboxTitle").textContent = title;
  document.getElementById("lightboxImg").src = hiRes;
  document.getElementById("imageLightboxModal").classList.remove("hidden");
}

function openImageContextMenu(x, y, url, title) {
  const menu = document.getElementById("ctxMenu");
  if (!menu || !url) return;
  const hiRes = String(url).replace(/size=\d+x\d+/i, "size=1200x1200");
  showMenuAt(menu, [
    { label: "⤢ Открыть фото", fn: () => openImageLightbox(hiRes, title) },
    { label: "⧉ Копировать изображение", fn: () => copyImageToClipboard(hiRes) },
    { label: "⬇ Сохранить изображение...", fn: () => saveImageFile(hiRes, title) },
    { label: "Открыть в браузере ↗", fn: () => window.zvukApp.openExternal(hiRes) },
  ], x, y);
}

async function renderArtist(main, aid, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю исполнителя...</div>`;
  try {
    const ar = await apiGet(`/api/artist/${encodeURIComponent(aid)}`);
    if (myGen !== state.viewGen) return;
    const tracks = ar.tracks || [];
    const releases = ar.releases || [];
    const related = ar.related || [];
    let tracksExpanded = false;
    let releasesExpanded = false;
    let releaseFilter = "all";

    main.innerHTML = `
      <div class="artist-hero">
        ${ar.image ? `<div class="artist-hero-bg" style="background-image:url('${esc(ar.image)}')"></div>` : ""}
        <div class="detail-header">
          <div class="detail-cover ${ar.image ? "artist-avatar-clickable" : ""}" id="artistAvatarCover" style="border-radius:50%;${ar.image ? `background-image:url('${esc(ar.image)}')` : ""}" title="${ar.image ? "Нажми, чтобы открыть фото (ПКМ — скопировать/сохранить)" : ""}"></div>
          <div class="detail-info">
            <div class="detail-type">Исполнитель</div>
            <div class="detail-title">${esc(ar.title)}</div>
            <div class="detail-actions">
              <button class="primary-btn" id="btnPlayArtist">▶ Треки артиста</button>
              <button class="secondary-btn" id="btnTrailerArtist">ılı Трейлер</button>
              <button class="secondary-btn" id="btnWaveArtist">◉ Волна по артисту (+ похожие)</button>
              <button class="secondary-btn" id="btnLikeArtist">${ar.liked ? "♥ В коллекции" : "♡ Подписаться"}</button>
            </div>
          </div>
        </div>
      </div>
      <div class="section-head">
        <h3 class="section-title" style="font-size:19px;margin:0;">Популярные треки (${tracks.length})</h3>
        ${tracks.length > 6 ? `<button class="secondary-btn" id="btnToggleArtistTracks">Показать все (${tracks.length})</button>` : ""}
      </div>
      <div class="track-list" id="artistTracks"></div>

      ${
        releases.length
          ? `<div class="section-head" style="margin-top:28px;">
               <h3 class="section-title section-link-title" id="artistReleasesHead" style="font-size:19px;margin:0;">Релизы (${releases.length}) ›</h3>
               <button class="secondary-btn" id="btnOpenAllReleases" style="padding:6px 14px;font-size:12.5px;">Все релизы ›</button>
             </div>
             <div class="cards-grid" id="artistReleasesGrid"></div>`
          : ""
      }
      <div id="artistClipsSection"></div>
      ${renderFactsHtml(ar.facts, { artistId: aid })}
      ${
        ar.description
          ? `<div class="artist-bio-box">
               <div class="info-label">Об артисте</div>
               <div class="info-bio-text">${esc(ar.description)}</div>
             </div>`
          : ""
      }
      ${related.length ? `<h3 class="section-title" style="font-size:19px;margin-top:24px;">Похожие исполнители</h3><div class="cards-grid">${related.map((ra) => `<div class="media-card" data-open-artist="${esc(ra.id)}"><div class="card-cover round" style="${ra.image ? `background-image:url('${esc(ra.image)}')` : ""}"></div><div class="card-title" style="text-align:center;">${esc(ra.title)}</div></div>`).join("")}</div>` : ""}
    `;

    function paintArtistTracks() {
      const box = document.getElementById("artistTracks");
      const visible = tracksExpanded ? tracks : tracks.slice(0, 6);
      box.innerHTML = buildTrackRowsHtml(visible, 0);
      bindTrackRowEvents(box, tracks, ar.title, { sourceView: { type: "artist", id: aid } });
      const tBtn = document.getElementById("btnToggleArtistTracks");
      if (tBtn) tBtn.textContent = tracksExpanded ? "Свернуть" : `Показать все (${tracks.length})`;
    }
    paintArtistTracks();

    const toggleTracksBtn = document.getElementById("btnToggleArtistTracks");
    if (toggleTracksBtn) {
      toggleTracksBtn.addEventListener("click", () => {
        tracksExpanded = !tracksExpanded;
        paintArtistTracks();
      });
    }

    function paintArtistReleases() {
      const grid = document.getElementById("artistReleasesGrid");
      if (!grid) return;
      const shown = releases.slice(0, 8);
      grid.innerHTML = shown
        .map(
          (r) => `
        <div class="media-card" data-open-rel="${esc(r.id)}">
          <div class="card-cover" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div>
          <div class="card-title">${esc(r.title)}</div>
          <div class="card-sub">${esc(r.date)}${r.type ? " · " + esc(r.type) : ""}</div>
        </div>`
        )
        .join("");
      grid.querySelectorAll("[data-open-rel]").forEach((el) => el.addEventListener("click", () => navigate({ type: "release", id: el.dataset.openRel })));
    }
    paintArtistReleases();

    const relHead = document.getElementById("artistReleasesHead");
    if (relHead) relHead.addEventListener("click", () => navigate({ type: "artist-releases", artist: ar }));
    const openAllRelBtn = document.getElementById("btnOpenAllReleases");
    if (openAllRelBtn) openAllRelBtn.addEventListener("click", () => navigate({ type: "artist-releases", artist: ar }));

    const artAva = document.getElementById("artistAvatarCover");
    if (artAva && ar.image) {
      artAva.addEventListener("click", () => openImageLightbox(ar.image, ar.title));
      artAva.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        openImageContextMenu(e.clientX, e.clientY, ar.image, ar.title);
      });
    }

    bindFactsEvents(main, ar.facts, { artistId: aid });

    // Asynchronously load official YouTube clips for this artist
    apiGet(`/api/artist-clips?name=${encodeURIComponent(ar.title)}`)
      .then((res) => {
        if (state.currentView.type !== "artist" || state.currentView.id !== aid) return;
        const clips = (res && res.clips) || [];
        const sec = document.getElementById("artistClipsSection");
        if (!sec || !clips.length) return;
        sec.innerHTML = `
          <h3 class="section-title" style="font-size:19px;margin-top:24px;">Клипы на YouTube</h3>
          <div class="clips-strip">
            ${clips
              .map(
                (c, i) => `
              <div class="clip-card" data-clip-idx="${i}">
                <div class="clip-thumb" style="background-image:url('${esc(c.thumb)}')">
                  ${c.embeddable === false ? `<div class="clip-ext-badge">YouTube ↗</div>` : ""}
                  <div class="clip-play-badge">${c.embeddable === false ? "↗" : "▶"}</div>
                  ${c.duration ? `<div class="clip-dur">${esc(c.duration)}</div>` : ""}
                </div>
                <div class="clip-meta">
                  <div class="clip-title">${esc(c.title)}</div>
                  <div class="clip-chan">${esc(c.channel || "YouTube")}</div>
                </div>
              </div>`
              )
              .join("")}
          </div>`;
        sec.querySelectorAll("[data-clip-idx]").forEach((card) => {
          card.addEventListener("click", () => {
            const c = clips[Number(card.dataset.clipIdx)];
            if (!c) return;
            if (c.embeddable === false) {
              showToast("YouTube запретил встраивание этого клипа — открываю в браузере");
              window.zvukApp.openExternal(c.url || `https://www.youtube.com/watch?v=${c.videoId}`);
            } else {
              openClipModal(c);
            }
          });
        });
      })
      .catch(() => {});
    let arLiked = !!ar.liked;
    const likeArBtn = document.getElementById("btnLikeArtist");
    if (likeArBtn) {
      likeArBtn.addEventListener("click", async () => {
        arLiked = !arLiked;
        await apiPost("/api/artist/like", { artistId: aid, liked: arLiked });
        likeArBtn.textContent = arLiked ? "♥ В коллекции" : "♡ Подписаться";
        showToast(arLiked ? `Подписка на ${ar.title}` : `Отписка от ${ar.title}`);
      });
    }
    const trArBtn = document.getElementById("btnTrailerArtist");
    if (trArBtn) {
      trArBtn.addEventListener("click", () => openTrailerPopup(tracks.slice(0, 10), ar.title, ar.image, () => { state.waveActive = false; state.waveLabel = ar.title; playQueue(tracks, 0); }));
    }
    document.getElementById("btnPlayArtist").addEventListener("click", () => {
      state.waveMode = "artist_only";
      state.waveMood = "any";
      state.waveActivity = "any";
      state.waveGenre = "any";
      state.waveSeedArtistId = aid;
      state.waveSeedTrackId = null;
      state.waveLabel = `Только ${ar.title}`;
      startWave(true);
    });
    document.getElementById("btnWaveArtist").addEventListener("click", () => {
      state.waveMode = "balanced";
      state.waveMood = "any";
      state.waveActivity = "any";
      state.waveGenre = "any";
      state.waveSeedArtistId = aid;
      state.waveSeedTrackId = null;
      state.waveLabel = `Волна по артисту · ${ar.title}`;
      startWave(true);
    });
    main.querySelectorAll("[data-open-artist]").forEach((el) => el.addEventListener("click", () => navigate({ type: "artist", id: el.dataset.openArtist })));
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

async function renderRelease(main, rid, myGen = state.viewGen) {
  main.innerHTML = `<div class="loading-state">Загружаю альбом...</div>`;
  try {
    const rel = await apiGet(`/api/release/${encodeURIComponent(rid)}`);
    if (myGen !== state.viewGen) return;
    const tracks = rel.tracks || [];
    main.innerHTML = `
      <div class="artist-hero">
        ${rel.cover ? `<div class="artist-hero-bg" style="background-image:url('${esc(rel.cover)}')"></div>` : ""}
        <div class="detail-header">
          <div class="detail-cover" style="${rel.cover ? `background-image:url('${esc(rel.cover)}')` : ""}"></div>
          <div class="detail-info">
            <div class="detail-type">Альбом ${rel.date ? "· " + esc(rel.date) : ""}</div>
            <div class="detail-title">${esc(rel.title)}</div>
            <div class="detail-meta"><span class="artist-inline-link" id="relArtistLink" title="Перейти к исполнителю">${esc(rel.artists)}</span> · ${tracks.length} треков</div>
            <div class="detail-actions">
              <button class="primary-btn" id="btnPlayRel">▶ Слушать</button>
              <button class="secondary-btn" id="btnLikeRel">${rel.liked ? "♥ В коллекции" : "♡ Сохранить альбом"}</button>
            </div>
          </div>
        </div>
      </div>
      <div class="track-list" id="relTracks"></div>
    `;
    const relArtEl = document.getElementById("relArtistLink");
    if (relArtEl) {
      relArtEl.addEventListener("click", (e) => {
        e.stopPropagation();
        openArtistOrPicker(e, rel, false);
      });
    }
    const box = document.getElementById("relTracks");
    box.innerHTML = buildTrackRowsHtml(tracks, 0);
    bindTrackRowEvents(box, tracks, rel.title, { sourceView: { type: "release", id: rid } });
    document.getElementById("btnPlayRel").addEventListener("click", () => { state.waveActive = false; state.waveSourceView = { type: "release", id: rid }; state.waveLabel = rel.title; playQueue(tracks, 0); });
    let relLiked = !!rel.liked;
    document.getElementById("btnLikeRel").addEventListener("click", async (e) => {
      relLiked = !relLiked;
      await apiPost("/api/release/like", { releaseId: rid, liked: relLiked });
      e.currentTarget.textContent = relLiked ? "♥ В коллекции" : "♡ Сохранить альбом";
      showToast(relLiked ? "Альбом добавлен в коллекцию" : "Альбом убран из коллекции");
    });
  } catch (e) {
    main.innerHTML = `<div class="loading-state">Ошибка: ${esc(e.message)}</div>`;
  }
}

function setPromptWaveLoadingUI(loadingText = "") {
  document.querySelectorAll("[data-pw-box]").forEach((box) => {
    box.classList.toggle("is-loading", !!loadingText);
    const stEl = box.querySelector("[data-pw-status]");
    if (stEl) {
      stEl.textContent = loadingText;
      stEl.classList.toggle("hidden", !loadingText);
    }
  });
}

async function startPromptWave(promptText) {
  if (!isAiReady()) {
    showToast("Для Нейро-волны установи локальную ИИ-модель в настройках");
    openSettingsModal(true);
    return;
  }
  savePromptHistory(promptText);
  const myWaveGen = ++state.waveGen;
  setPromptWaveLoadingUI(`✦ Подбираю волну «${promptText}»...`);
  showToast(`Настраиваю волну: «${promptText}»...`);
  try {
    const res = await apiPost("/api/prompt-wave", { prompt: promptText, count: 25 });
    if (myWaveGen !== state.waveGen) return;
    setPromptWaveLoadingUI("");
    const tracks = res.tracks || [];
    if (!tracks.length) { showToast("Не удалось подобрать треки"); return; }
    const p = res.params || {};
    state.waveActive = true;
    state.waveSourceView = null;
    state.waveMode = p.mode || "balanced";
    state.waveMood = p.mood || "any";
    state.waveActivity = p.activity || "any";
    state.waveGenre = p.genre || "any";
    state.waveLanguage = p.language || "any";
    state.waveSeedArtistId = null;
    state.waveSeedArtistIds = Array.isArray(p.seedArtistIds) && p.seedArtistIds.length ? p.seedArtistIds : null;
    state.waveSeedQueries = Array.isArray(p.seedQueries) && p.seedQueries.length ? p.seedQueries : null;
    state.waveSeedTrackId = null;
    state.wavePlayedIds = new Set(tracks.map((t) => t.id));
    state.waveLabel = res.aiModel ? `✦ ${res.aiModel} · ${promptText}` : `Волна · ${promptText}`;
    if (res.aiModel) showToast(`✦ Подобрано моделью ${res.aiModel}`);
    playQueue(tracks, 0);
  } catch (e) {
    if (myWaveGen === state.waveGen) setPromptWaveLoadingUI("");
    showToast("Ошибка волны: " + e.message);
  }
}

function startTrackWave(tid, title = "") {
  state.waveMode = "balanced";
  state.waveMood = "any";
  state.waveActivity = "any";
  state.waveGenre = "any";
  state.waveLanguage = "any";
  state.waveEra = "any";
  state.waveSeedArtistId = null;
  state.waveSeedArtistIds = null;
  state.waveSeedQueries = null;
  state.waveSeedTrackId = tid;
  state.waveLabel = title ? `Волна · ${title}` : "Волна по треку";
  startWave(true);
}

// Сила Звука Wave Engine
async function startWave(keepSeed = false) {
  const myWaveGen = ++state.waveGen;
  showToast("Настраиваю Силу Звука...");
  state.waveActive = true;
  state.waveSourceView = null;
  state.wavePlayedIds = new Set();
  if (state.waveMode !== "playlist") state.wavePlaylistId = null;
  if (!keepSeed) {
    state.waveSeedArtistId = null;
    state.waveSeedArtistIds = null;
    state.waveSeedQueries = null;
    state.waveSeedTrackId = null;
    state.waveLabel = "Сила Звука";
  }
  if (state.currentView.type === "home") renderHome(document.getElementById("mainContent"));

  try {
    const res = await apiPost("/api/wave", {
      mode: state.waveMode,
      mood: state.waveMood,
      activity: state.waveActivity,
      genre: state.waveGenre,
      language: state.waveLanguage,
      era: state.waveEra,
      playlistId: state.wavePlaylistId,
      seedArtistId: state.waveSeedArtistId,
      seedArtistIds: state.waveSeedArtistIds,
      seedQueries: state.waveSeedQueries,
      seedTrackId: state.waveSeedTrackId,
      excludeIds: [],
      count: 25,
    });
    if (myWaveGen !== state.waveGen) return;
    const tracks = res.tracks || [];
    if (!tracks.length) { showToast("Не удалось подобрать треки"); return; }
    tracks.forEach((t) => state.wavePlayedIds.add(t.id));
    playQueue(tracks, 0);
  } catch (e) {
    if (myWaveGen !== state.waveGen) return;
    showToast("Ошибка волны: " + e.message);
  }
}

async function maybeRefillWave() {
  if (!state.waveActive || state.waveFetching || state.queue.length - state.queueIdx > 5) return;
  state.waveFetching = true;
  try {
    const res = await apiPost("/api/wave", {
      mode: state.waveMode,
      mood: state.waveMood,
      activity: state.waveActivity,
      genre: state.waveGenre,
      language: state.waveLanguage,
      era: state.waveEra,
      playlistId: state.wavePlaylistId,
      seedArtistId: state.waveSeedArtistId,
      seedArtistIds: state.waveSeedArtistIds,
      seedQueries: state.waveSeedQueries,
      seedTrackId: state.waveSeedTrackId,
      excludeIds: Array.from(state.wavePlayedIds).slice(-200),
      count: 20,
    });
    const fresh = (res.tracks || []).filter((t) => !state.wavePlayedIds.has(t.id));
    fresh.forEach((t) => state.wavePlayedIds.add(t.id));
    state.queue = state.queue.concat(fresh);
    if (state.drawerOpen && state.drawerTab === "queue") renderDrawer();
  } catch (e) {}
  state.waveFetching = false;
}

async function playPlaylistFromStart(pid) {
  const data = await apiGet(`/api/playlist/${encodeURIComponent(pid)}?offset=0&limit=150`);
  if (data.tracks && data.tracks.length) {
    state.waveActive = false; state.waveSourceView = { type: "playlist", id: pid }; state.waveLabel = data.title;
    playQueue(data.tracks, 0);
  }
}

async function playLikesFromStart() {
  const data = await apiGet("/api/likes?offset=0&limit=100");
  if (data.tracks && data.tracks.length) {
    state.waveActive = false; state.waveSourceView = { type: "likes" }; state.waveLabel = "Любимое";
    playQueue(data.tracks, 0);
  }
}

function saveLocalSession() {
  try {
    if (!state.queue.length || state.queueIdx < 0) return;
    localStorage.setItem(
      "zvuk_last_session",
      JSON.stringify({
        updatedAt: Date.now(),
        queue: state.queue.slice(0, 50),
        queueIdx: Math.min(state.queueIdx, 49),
        waveLabel: state.waveLabel || "Звук",
      })
    );
  } catch (e) {}
}

async function syncFromPhone(showFeedback = false) {
  try {
    const sync = await apiGet("/api/sync-history");
    const phoneTracks = sync.tracks || [];
    const phoneTs = sync.latestTimestamp ? Date.parse(sync.latestTimestamp) : 0;
    let localSess = null;
    try { localSess = JSON.parse(localStorage.getItem("zvuk_last_session") || "null"); } catch (e) {}

    if (showFeedback && phoneTracks.length) {
      state.queue = phoneTracks;
      state.queueIdx = 0;
      state.currentTrack = phoneTracks[0];
      state.waveLabel = "Синхронизировано с телефоном";
      const qPref = state.config.quality || "flac";
      audio.src = `${API}/api/audio/${encodeURIComponent(state.currentTrack.id)}?quality=${encodeURIComponent(qPref)}`;
      updatePlayerUI();
      if (state.drawerOpen) renderDrawer();
      if (state.nowPlayingOpen) renderNowPlaying();
      showToast(`Подтянуто с телефона: ${state.currentTrack.title}`);
      return;
    }

    if (!state.currentTrack) {
      if (phoneTracks.length && (!localSess || phoneTs > (localSess.updatedAt || 0))) {
        state.queue = phoneTracks;
        state.queueIdx = 0;
        state.currentTrack = phoneTracks[0];
        state.waveLabel = "Недавнее с телефона";
      } else if (localSess && localSess.queue && localSess.queue.length) {
        state.queue = localSess.queue;
        state.queueIdx = localSess.queueIdx || 0;
        state.currentTrack = state.queue[state.queueIdx];
        state.waveLabel = localSess.waveLabel || "Звук";
      }
      if (state.currentTrack) {
        const qPref = state.config.quality || "flac";
        audio.src = `${API}/api/audio/${encodeURIComponent(state.currentTrack.id)}?quality=${encodeURIComponent(qPref)}`;
        updatePlayerUI();
      }
    }
  } catch (e) {}
}

function playQueue(tracks, idx = 0) {
  state.queue = [...tracks];
  state.queueIdx = idx;
  loadAndPlayTrack(state.queue[idx]);
}

function cancelActiveCrossfade() {
  clearTimeout(crossfadeCleanupTimer);
  crossfading = false;
  const inactive = audio === audioA ? audioB : audioA;
  inactive.pause();
  inactive.currentTime = 0;
  if (audioCtx && deckGainA && deckGainB) {
    const now = audioCtx.currentTime;
    getDeckGain(audio).gain.cancelScheduledValues(now);
    getDeckGain(audio).gain.setValueAtTime(1, now);
    getDeckGain(inactive).gain.cancelScheduledValues(now);
    getDeckGain(inactive).gain.setValueAtTime(0, now);
  }
}

function computeNextIndex() {
  if (!state.queue.length) return -1;
  if (state.repeat === "one") return state.queueIdx;
  let nextIdx = state.queueIdx + 1;
  if (state.shuffle && state.queue.length > 1) return Math.floor(Math.random() * state.queue.length);
  if (nextIdx >= state.queue.length) {
    if (state.repeat === "all") return 0;
    return -1;
  }
  return nextIdx;
}

// Standalone Trailer / Fragment Popup (does NOT touch main queue!)
const trailerState = {
  open: false,
  tracks: [],
  idx: 0,
  startSec: 0,
  endSec: 15,
  wasMainPlaying: false,
  onPlayFull: null,
};

function closeTrailerPopup() {
  trailerState.open = false;
  trailerAudio.pause();
  trailerAudio.src = "";
  document.getElementById("trailerPopup").classList.add("hidden");
  if (trailerState.wasMainPlaying && state.currentTrack) {
    audio.play().catch(() => {});
  }
  trailerState.wasMainPlaying = false;
}

function playTrailerTrackAt(idx) {
  if (!trailerState.open || idx < 0 || idx >= trailerState.tracks.length) {
    closeTrailerPopup();
    return;
  }
  trailerState.idx = idx;
  const tr = trailerState.tracks[idx];
  const dur = tr.duration || 180;
  const start = dur > 40 ? Math.floor(dur * 0.34) : 0;
  const end = Math.min(dur, start + 15);
  trailerState.startSec = start;
  trailerState.endSec = end;

  document.getElementById("trailerRangeText").textContent = `Фрагмент: ${fmtTime(start)} — ${fmtTime(end)}`;
  document.getElementById("trailerTotalText").textContent = `из ${fmtTime(dur)}`;
  const seg = document.getElementById("trailerBarSeg");
  seg.style.left = `${(start / Math.max(1, dur)) * 100}%`;
  seg.style.width = `${((end - start) / Math.max(1, dur)) * 100}%`;
  document.getElementById("trailerBarPlayhead").style.left = `${(start / Math.max(1, dur)) * 100}%`;

  document.querySelectorAll(".trailer-row").forEach((r, i) => r.classList.toggle("active", i === idx));

  const qPref = state.config.quality || "flac";
  trailerAudio.pause();
  trailerAudio.src = tr.localUrl ? tr.localUrl : `${API}/api/audio/${encodeURIComponent(tr.id)}?quality=${encodeURIComponent(qPref)}`;
  trailerAudio.volume = state.config.volume ?? 0.85;
  trailerAudio.load();
  const onReady = () => {
    trailerAudio.removeEventListener("canplay", onReady);
    if (!trailerState.open || trailerState.idx !== idx) return;
    const realDur = trailerAudio.duration || dur;
    trailerState.startSec = realDur > 40 ? Math.floor(realDur * 0.34) : 0;
    trailerState.endSec = Math.min(realDur, trailerState.startSec + 15);
    trailerAudio.currentTime = trailerState.startSec;
    document.getElementById("trailerRangeText").textContent = `Фрагмент: ${fmtTime(trailerState.startSec)} — ${fmtTime(trailerState.endSec)}`;
    document.getElementById("trailerTotalText").textContent = `из ${fmtTime(realDur)}`;
    seg.style.left = `${(trailerState.startSec / Math.max(1, realDur)) * 100}%`;
    seg.style.width = `${((trailerState.endSec - trailerState.startSec) / Math.max(1, realDur)) * 100}%`;
    document.getElementById("trailerBarPlayhead").style.left = `${(trailerState.startSec / Math.max(1, realDur)) * 100}%`;
    trailerAudio.play().catch(() => {});
    document.getElementById("trailerPlayPauseBtn").textContent = "⏸";
  };
  trailerAudio.addEventListener("canplay", onReady);
}

function openTrailerPopup(tracks, title, cover, onPlayFull = null) {
  if (!tracks || !tracks.length) return;
  if (!trailerState.open) {
    trailerState.wasMainPlaying = !audio.paused && !!state.currentTrack;
    if (trailerState.wasMainPlaying) audio.pause();
  }
  trailerState.open = true;
  trailerState.tracks = tracks;
  trailerState.onPlayFull = onPlayFull;

  document.getElementById("trailerTitle").textContent = title || "Трейлер";
  document.getElementById("trailerCover").style.backgroundImage = cover ? `url('${cover}')` : "";
  const listEl = document.getElementById("trailerList");
  if (tracks.length <= 1) {
    listEl.innerHTML = "";
    listEl.style.display = "none";
  } else {
    listEl.style.display = "";
    listEl.innerHTML = tracks
      .map(
        (t, i) => `
      <div class="trailer-row" data-tr-idx="${i}">
        <div class="q-cover" style="${t.cover ? `background-image:url('${esc(t.cover)}')` : ""}"></div>
        <div class="q-meta"><div class="q-title">${esc(t.title)}</div><div class="q-art">${esc(t.artists)}</div></div>
        <button class="icon-btn small heart-btn ${t.liked ? "liked" : ""}" data-like-tid="${esc(t.id)}">${t.liked ? "♥" : "♡"}</button>
        <span style="font-size:11.5px;color:var(--text-dim);font-variant-numeric:tabular-nums;">0:15</span>
      </div>`
      )
      .join("");
    listEl.querySelectorAll(".trailer-row").forEach((r) => {
      r.addEventListener("click", (e) => {
        if (e.target.dataset.likeTid) { e.stopPropagation(); toggleLike(e.target.dataset.likeTid, e.target); return; }
        playTrailerTrackAt(Number(r.dataset.trIdx));
      });
    });
  }

  document.getElementById("trailerPopup").classList.remove("hidden");
  playTrailerTrackAt(0);
}

trailerAudio.addEventListener("timeupdate", () => {
  if (!trailerState.open) return;
  const dur = trailerAudio.duration || 1;
  const cur = trailerAudio.currentTime || 0;
  document.getElementById("trailerBarPlayhead").style.left = `${Math.min(100, (cur / dur) * 100)}%`;
  if (cur >= trailerState.endSec) {
    if (trailerState.idx + 1 < trailerState.tracks.length) playTrailerTrackAt(trailerState.idx + 1);
    else closeTrailerPopup();
  }
});
document.querySelector(".trailer-bar").addEventListener("click", (e) => {
  if (!trailerAudio.duration) return;
  const rect = e.currentTarget.getBoundingClientRect();
  const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  trailerAudio.currentTime = pct * trailerAudio.duration;
});
document.getElementById("trailerCloseBtn").addEventListener("click", closeTrailerPopup);
document.getElementById("trailerPlayPauseBtn").addEventListener("click", () => {
  if (trailerAudio.paused) { trailerAudio.play().catch(() => {}); document.getElementById("trailerPlayPauseBtn").textContent = "⏸"; }
  else { trailerAudio.pause(); document.getElementById("trailerPlayPauseBtn").textContent = "▶"; }
});
document.getElementById("trailerPlayFullBtn").addEventListener("click", () => {
  const fn = trailerState.onPlayFull;
  trailerState.wasMainPlaying = false;
  closeTrailerPopup();
  if (fn) fn();
});

// Adaptive DSP Energy / Drop Analyzer for DJ-Set Mode
function loadSavedAudioFeatures() {
  try {
    const raw = JSON.parse(localStorage.getItem("zvuk_audio_features_v1") || "{}");
    if (raw && typeof raw === "object") Object.assign(state.djAnalysisCache, raw);
  } catch (e) {}
}
function persistAudioFeatures() {
  try {
    const keys = Object.keys(state.djAnalysisCache);
    if (keys.length > 600) {
      for (const k of keys.slice(0, keys.length - 600)) delete state.djAnalysisCache[k];
    }
    localStorage.setItem("zvuk_audio_features_v1", JSON.stringify(state.djAnalysisCache));
  } catch (e) {}
}
loadSavedAudioFeatures();

async function analyzeTrackForDj(tr) {
  if (!tr || !tr.id) return null;
  const cached = state.djAnalysisCache[tr.id];
  if (cached && cached.energy !== undefined) return cached;
  try {
    const url = tr.localUrl ? tr.localUrl : `${API}/api/audio/${encodeURIComponent(tr.id)}?quality=mid`;
    const resp = await fetch(url);
    if (!resp.ok) return null;
    const buf = await resp.arrayBuffer();
    const AC = window.AudioContext || window.webkitAudioContext;
    const tmpCtx = new AC();
    const audioBuf = await tmpCtx.decodeAudioData(buf);
    const ch = audioBuf.getChannelData(0);
    const sr = audioBuf.sampleRate;
    const dur = Math.floor(audioBuf.duration);
    const rms = [];
    let peak = 0.001;
    let zcTotal = 0;
    let zcSamples = 0;
    for (let s = 0; s < dur; s++) {
      const start = s * sr;
      const end = Math.min(ch.length, start + sr);
      let sum = 0;
      let prevV = ch[start] || 0;
      for (let i = start; i < end; i += 8) {
        const v = ch[i];
        sum += v * v;
        if ((v >= 0 && prevV < 0) || (v < 0 && prevV >= 0)) zcTotal++;
        prevV = v;
        zcSamples++;
      }
      const val = Math.sqrt(sum / Math.max(1, (end - start) / 8));
      rms.push(val);
      if (val > peak) peak = val;
    }

    // Estimate BPM via fast energy-onset autocorrelation on middle section (step = 20ms)
    let bpm = 120;
    try {
      const midStart = Math.floor(ch.length * 0.2);
      const midLen = Math.min(ch.length - midStart, sr * 32);
      const win = Math.max(256, Math.floor(sr * 0.02)); // 50 Hz envelope
      const frames = Math.floor(midLen / win);
      if (frames > 200) {
        const env = new Float32Array(frames);
        for (let f = 0; f < frames; f++) {
          let s2 = 0;
          const off = midStart + f * win;
          for (let j = 0; j < win; j += 16) s2 += Math.abs(ch[off + j]);
          env[f] = s2;
        }
        // Onset novelty (positive diff)
        const nov = new Float32Array(frames);
        for (let f = 1; f < frames; f++) nov[f] = Math.max(0, env[f] - env[f - 1]);
        let bestLag = 25, bestScore = -1;
        // Lag 16..48 frames at 50Hz => 62.5..187.5 BPM
        for (let lag = 16; lag <= 46; lag++) {
          let sc = 0;
          for (let f = lag; f < frames; f++) sc += nov[f] * nov[f - lag];
          if (sc > bestScore) { bestScore = sc; bestLag = lag; }
        }
        bpm = Math.round(3000 / bestLag);
        if (bpm < 72) bpm *= 2;
        if (bpm > 175) bpm = Math.round(bpm / 2);
      }
    } catch (e) {}

    tmpCtx.close().catch(() => {});

    // Compute acoustic telemetry (0..100 scale) for DJ transitions & AI Vibe Sorting!
    const sortedRms = [...rms].sort((a, b) => a - b);
    const p80Rms = sortedRms[Math.floor(sortedRms.length * 0.8)] || peak;
    const energy = Math.max(5, Math.min(100, Math.round(p80Rms * 310)));
    const zcrRate = zcTotal / Math.max(1, zcSamples);
    const brightness = Math.max(5, Math.min(100, Math.round(zcrRate * 260)));
    const introSlice = rms.slice(0, Math.min(12, rms.length));
    const outroSlice = rms.slice(Math.max(0, rms.length - 14));
    const avgArr = (a) => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0;
    const introEnergy = Math.max(5, Math.min(100, Math.round(avgArr(introSlice) * 310)));
    const outroEnergy = Math.max(5, Math.min(100, Math.round(avgArr(outroSlice) * 310)));

    // Find exact drop (first strong energy surge after quiet intro, between 6s and 42% of track)
    let dropSec = Math.min(Math.floor(dur * 0.18), 25);
    const searchEnd = Math.min(dur - 15, Math.floor(dur * 0.42));
    for (let s = 6; s < searchEnd; s++) {
      if (rms[s] >= peak * 0.72) { dropSec = Math.max(0, s - 1); break; }
    }
    // Find exact outro (where energy drops below 45% of peak in last 35% of track)
    let outroSec = Math.max(dropSec + 20, dur - 14);
    const outroStart = Math.floor(dur * 0.65);
    for (let s = outroStart; s < dur - 7; s++) {
      if (rms[s] < peak * 0.45 && rms[s + 1] < peak * 0.45) { outroSec = s; break; }
    }
    const res = { dropSec, outroSec, duration: dur, energy, brightness, bpm, introEnergy, outroEnergy };
    state.djAnalysisCache[tr.id] = res;
    persistAudioFeatures();
    return res;
  } catch (e) {
    return null;
  }
}

function toggleDjMode() {
  state.djMode = !state.djMode;
  const btn = document.getElementById("btnDjMode");
  if (btn) btn.classList.toggle("active", state.djMode);
  if (state.djMode && state.currentTrack) {
    analyzeTrackForDj(state.currentTrack);
    const ni = computeNextIndex();
    if (ni >= 0) analyzeTrackForDj(state.queue[ni]);
  }
  showToast(state.djMode ? "DJ-сет: адаптивный анализ дропов и бесшовные переходы включены!" : "DJ-сет выключен");
}

async function performCrossfade(nextIdx, fadeSec, useDjDrop = false) {
  const nextTr = state.queue[nextIdx];
  if (!nextTr) return;
  crossfading = true;
  ensureWebAudioEQ();
  if (audioCtx && audioCtx.state === "suspended") audioCtx.resume().catch(() => {});

  const oldDeck = audio;
  const newDeck = audio === audioA ? audioB : audioA;
  const oldGain = getDeckGain(oldDeck);
  const newGain = getDeckGain(newDeck);

  const qPref = state.config.quality || "flac";
  newDeck.src = nextTr.localUrl ? nextTr.localUrl : `${API}/api/audio/${encodeURIComponent(nextTr.id)}?quality=${encodeURIComponent(qPref)}`;
  newDeck.volume = state.config.volume ?? 0.85;
  newDeck.muted = oldDeck.muted;

  if (useDjDrop) {
    const cachedDj = state.djAnalysisCache[nextTr.id];
    const seekMid = () => {
      const d = newDeck.duration || nextTr.duration || 0;
      const target = cachedDj ? cachedDj.dropSec : Math.floor(d * 0.2);
      if (d > 35 && target > 0 && target < d - 15) newDeck.currentTime = target;
      newDeck.removeEventListener("loadedmetadata", seekMid);
    };
    newDeck.addEventListener("loadedmetadata", seekMid);
  }

  try {
    if (audioCtx && oldGain && newGain) {
      const now = audioCtx.currentTime;
      oldGain.gain.cancelScheduledValues(now);
      oldGain.gain.setValueAtTime(oldGain.gain.value, now);
      oldGain.gain.linearRampToValueAtTime(0.0001, now + fadeSec);
      newGain.gain.cancelScheduledValues(now);
      newGain.gain.setValueAtTime(0.0001, now);
      newGain.gain.linearRampToValueAtTime(1, now + fadeSec);
    }
    await newDeck.play();
    audio = newDeck;
    state.queueIdx = nextIdx;
    state.currentTrack = nextTr;
    state.activeLyricIdx = -1;
    state.nowPlayingCentered = false;
    state.playing = true;
    recordTrackPlayStat(nextTr);
    saveLocalSession();
    updatePlayerUI();
    highlightPlayingRows();
    if (state.drawerOpen) renderDrawer();
    if (state.nowPlayingOpen) renderNowPlaying();
    syncPresence();
    maybeRefillWave();

    if (state.djMode) {
      analyzeTrackForDj(nextTr);
      const afterIdx = computeNextIndex();
      if (afterIdx >= 0) analyzeTrackForDj(state.queue[afterIdx]);
    }

    crossfadeCleanupTimer = setTimeout(() => {
      oldDeck.pause();
      oldDeck.removeAttribute("src");
      oldDeck.load();
      crossfading = false;
    }, fadeSec * 1000 + 180);
  } catch (e) {
    crossfading = false;
  }
}

async function loadAndPlayTrack(tr) {
  if (!tr) return;
  if (trailerState.open) closeTrailerPopup();
  cancelActiveCrossfade();
  const gen = ++state.playGen;
  state.currentTrack = tr;
  state.activeLyricIdx = -1;
  state.activeLyricText = "";
  state.lyricsManualPauseUntil = 0;
  state.nowPlayingCentered = false;
  recordTrackPlayStat(tr);
  saveLocalSession();
  updatePlayerUI();
  highlightPlayingRows();
  if (state.drawerOpen) renderDrawer();
  if (state.nowPlayingOpen) renderNowPlaying();

  try {
    ensureWebAudioEQ();
    if (audioCtx && audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    const qPref = state.config.quality || "flac";
    audio.src = tr.localUrl ? tr.localUrl : `${API}/api/audio/${encodeURIComponent(tr.id)}?quality=${encodeURIComponent(qPref)}`;
    audio.volume = state.config.volume ?? 0.85;
    await audio.play();
    if (gen !== state.playGen) return;
    state.playing = true;
    document.getElementById("btnQuality").textContent = qPref.toUpperCase();
    updatePlayerUI();
    syncPresence();
    if (state.config.discordRpc !== false && state.config.discordLyrics !== false && !state.lyricsCache[tr.id]) {
      fetchLyricsForTrack(tr.id).then(() => {
        if (state.currentTrack && state.currentTrack.id === tr.id) syncLyricsHighlight(true);
      });
    }
    maybeRefillWave();
    if (state.djMode) {
      analyzeTrackForDj(tr);
      const ni = computeNextIndex();
      if (ni >= 0) analyzeTrackForDj(state.queue[ni]);
    }
  } catch (e) {
    if (gen !== state.playGen || e.name === "AbortError") return;
    showToast(`Не удалось воспроизвести «${tr.title}»`);
    setTimeout(() => { if (gen === state.playGen) playNext(); }, 700);
  }
}

function togglePlayPause() {
  if (!state.currentTrack) { startWave(); return; }
  if (audio.paused) audio.play().catch(() => {});
  else audio.pause();
}

async function continueWaveAfterTrack(tr) {
  if (!tr || !tr.id) return;
  const myWaveGen = ++state.waveGen;
  state.waveActive = true;
  state.waveSourceView = null;
  state.waveMode = "balanced";
  state.waveMood = "any";
  state.waveActivity = "any";
  state.waveGenre = "any";
  state.waveLanguage = "any";
  state.waveEra = "any";
  state.waveSeedArtistId = null;
  state.waveSeedArtistIds = null;
  state.waveSeedQueries = null;
  state.waveSeedTrackId = tr.id;
  state.waveLabel = `Волна · ${tr.title}`;
  state.wavePlayedIds = new Set([tr.id]);
  showToast(`Продолжаю волну по треку «${tr.title}»...`);
  try {
    const res = await apiPost("/api/wave", {
      mode: "balanced",
      seedTrackId: tr.id,
      excludeIds: [tr.id],
      count: 25,
    });
    if (myWaveGen !== state.waveGen) return;
    const tracks = (res.tracks || []).filter((t) => String(t.id) !== String(tr.id));
    if (!tracks.length) return;
    tracks.forEach((t) => state.wavePlayedIds.add(t.id));
    state.queue = state.queue.concat(tracks);
    state.queueIdx = state.queue.length - tracks.length;
    loadAndPlayTrack(state.queue[state.queueIdx]);
  } catch (e) {}
}

function playNext() {
  if (!state.queue.length) return;
  if (state.repeat === "one") { audio.currentTime = 0; audio.play().catch(() => {}); return; }
  let nextIdx = state.queueIdx + 1;
  if (state.shuffle && state.queue.length > 1) nextIdx = Math.floor(Math.random() * state.queue.length);
  else if (nextIdx >= state.queue.length) {
    if (state.repeat === "all") nextIdx = 0;
    else if (state.waveActive) { maybeRefillWave(); return; }
    else if (state.config.autoContinueWave !== false && state.currentTrack) {
      continueWaveAfterTrack(state.currentTrack);
      return;
    }
    else return;
  }
  state.queueIdx = nextIdx;
  loadAndPlayTrack(state.queue[nextIdx]);
}

function playPrev() {
  if (!state.queue.length) return;
  if (audio.currentTime > 3) { audio.currentTime = 0; return; }
  state.queueIdx = state.queueIdx > 0 ? state.queueIdx - 1 : state.queue.length - 1;
  loadAndPlayTrack(state.queue[state.queueIdx]);
}

function updatePlayerUI() {
  const tr = state.currentTrack;
  document.getElementById("btnPlayPause").textContent = state.playing ? "⏸" : "▶";
  const npOv = document.getElementById("nowPlayingOverlay");
  if (npOv) npOv.classList.toggle("is-playing", !!(state.playing && !audio.paused));
  const heroBtn = document.getElementById("btnHeroWave");
  if (heroBtn) {
    heroBtn.textContent = state.waveActive && state.playing ? "⏸" : "▶";
    heroBtn.classList.toggle("pulsing", state.waveActive && state.playing);
  }
  if (!tr) return;
  document.getElementById("playerTitle").textContent = tr.title;
  document.getElementById("playerArtist").textContent = tr.artists;
  document.getElementById("playerCover").style.backgroundImage = tr.cover ? `url('${tr.cover}')` : "";
  const likeBtn = document.getElementById("playerLikeBtn");
  likeBtn.textContent = tr.liked ? "♥" : "♡";
  likeBtn.classList.toggle("liked", !!tr.liked);
}

function highlightPlayingRows() {
  document.querySelectorAll(".track-row").forEach((r) => {
    r.classList.toggle("playing", !!(state.currentTrack && r.dataset.tid === state.currentTrack.id));
  });
}

function syncPresence(lyricOnly = false) {
  const tr = state.currentTrack;
  const showLyricsInDc = state.config.discordLyrics !== false;
  window.zvukApp.updatePresence(
    tr
      ? {
          title: tr.title,
          artists: tr.artists,
          album: tr.album,
          cover: tr.cover,
          duration: audio.duration || tr.duration || 0,
          currentTime: audio.currentTime || 0,
          playing: !audio.paused,
          lyricLine: showLyricsInDc && !audio.paused ? (state.activeLyricText || "") : "",
          lyricOnly: !!lyricOnly,
        }
      : null
  );
}

async function toggleLike(tid, btnEl) {
  const tr = state.queue.find((t) => t.id === tid) || (state.currentTrack && state.currentTrack.id === tid ? state.currentTrack : null);
  const currentlyLiked = btnEl ? btnEl.classList.contains("liked") : !!(tr && tr.liked);
  const nextLiked = !currentlyLiked;
  try {
    await apiPost(nextLiked ? "/api/like" : "/api/unlike", { trackId: tid });
    if (tr) tr.liked = nextLiked;
    if (state.currentTrack && state.currentTrack.id === tid) { state.currentTrack.liked = nextLiked; updatePlayerUI(); }
    document.querySelectorAll(`[data-like-tid="${tid}"]`).forEach((b) => {
      b.classList.toggle("liked", nextLiked);
      b.textContent = nextLiked ? "♥" : "♡";
    });
    state.likesCount += nextLiked ? 1 : -1;
    document.getElementById("likesCountBadge").textContent = state.likesCount;
    showToast(nextLiked ? "Добавлено в Любимое" : "Убрано из Любимого");
  } catch (e) { showToast("Ошибка лайка"); }
}

// Synchronized Karaoke Lyrics Engine
async function fetchLyricsForTrack(tid) {
  if (state.lyricsCache[tid]) return state.lyricsCache[tid];
  try {
    const data = await apiGet(`/api/lyrics/${encodeURIComponent(tid)}`);
    state.lyricsCache[tid] = data;
    return data;
  } catch (e) {
    const empty = { type: "none", lines: [], raw: "" };
    state.lyricsCache[tid] = empty;
    return empty;
  }
}

let previewLyricsTrack = null;
async function openTrackLyricsPreview(tr) {
  if (!tr || !tr.id) return;
  const isCurrent = !!(state.currentTrack && String(state.currentTrack.id) === String(tr.id));
  showToast(`Ищу текст «${tr.title}»...`);
  const lyr = await fetchLyricsForTrack(tr.id);
  const hasLyr = !!(lyr && lyr.lines && lyr.lines.length);
  if (!hasLyr) {
    showToast(`У трека «${tr.title}» нет текста`);
    return;
  }
  const toastEl = document.getElementById("toast");
  if (toastEl) toastEl.classList.add("hidden");

  if (isCurrent) {
    state.nowPlayingTab = "lyrics";
    state.nowPlayingPreferredTab = "lyrics";
    state.nowPlayingCentered = false;
    setNowPlayingOpen(true);
    renderNowPlaying();
    return;
  }

  // Non-destructive Read-Only Preview Modal — NEVER interrupts currently playing track!
  previewLyricsTrack = tr;
  document.getElementById("lpCover").style.backgroundImage = tr.cover ? `url('${tr.cover}')` : "";
  document.getElementById("lpTitle").textContent = tr.title || "Текст песни";
  document.getElementById("lpArtist").textContent = tr.artists || "";
  const fullText = lyr.lines.map((ln) => ln.text || "").join("\n").trim();
  const lpBody = document.getElementById("lpBody");
  lpBody.textContent = fullText;
  lpBody.oncontextmenu = (ev) => {
    ev.preventDefault();
    openLyricsCopyMenu(ev.clientX, ev.clientY, "", fullText, tr);
  };
  document.getElementById("lyricsPreviewModal").classList.remove("hidden");
}

function openLyricsCopyMenu(x, y, lineText, fullText, targetTrack = null) {
  const menu = document.getElementById("ctxMenu");
  if (!menu) return;
  menu.classList.remove("artist-picker-menu");
  const sel = window.getSelection ? window.getSelection().toString().trim() : "";
  const items = [];
  if (sel) {
    items.push({ label: "⧉ Скопировать выделенное", fn: () => copyTextToClipboard(sel, "Выделенный фрагмент скопирован") });
  }
  if (lineText && lineText.trim() && lineText.trim() !== "♪") {
    items.push({ label: "⧉ Скопировать эту строчку", fn: () => copyTextToClipboard(lineText.trim(), "Строчка скопирована") });
  }
  items.push({ label: "⧉ Скопировать весь текст", fn: () => copyTextToClipboard(fullText, "Весь текст песни скопирован") });
  const trForAi = targetTrack || state.currentTrack;
  if (isAiReady() && trForAi && fullText && fullText.length > 30) {
    items.push({
      label: "✦ Объяснить смысл текста (ИИ)",
      fn: async () => {
        const tr = trForAi;
        showToast("✦ Анализирую смысл и настроение текста...");
        try {
          const res = await apiPost("/api/lyrics-explain", {
            artist: tr.artists,
            title: tr.title,
            lyrics: sel || fullText.slice(0, 520),
          });
          if (res && res.explanation) {
            const toastEl = document.getElementById("toast");
            if (toastEl) toastEl.classList.add("hidden");
            const oldPop = document.getElementById("lyricsExplainPop");
            if (oldPop) oldPop.remove();
            const pop = document.createElement("div");
            pop.id = "lyricsExplainPop";
            pop.className = "lyrics-explain-pop";
            pop.innerHTML = `<div class="le-head"><span>✦ Смысл и атмосфера · ${esc(res.model || "ИИ")}</span><button class="icon-btn small" id="closeLyricsExplain">✕</button></div><div class="le-body">${esc(res.explanation)}</div>`;
            document.body.appendChild(pop);
            document.getElementById("closeLyricsExplain").addEventListener("click", () => pop.remove());
          } else {
            showToast("Не удалось разобрать текст");
          }
        } catch (e) {
          showToast("Ошибка ИИ: " + e.message);
        }
      },
    });
  }
  menu.innerHTML = items.map((it, i) => `<button class="ctx-item" data-lctx="${i}">${esc(it.label)}</button>`).join("");
  menu.classList.remove("hidden");
  const mw = 230, mh = 12 + items.length * 38;
  menu.style.left = Math.max(8, Math.min(x, window.innerWidth - mw - 12)) + "px";
  menu.style.top = Math.max(8, Math.min(y, window.innerHeight - mh - 12)) + "px";
  menu.querySelectorAll("[data-lctx]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      menu.classList.add("hidden");
      items[Number(btn.dataset.lctx)].fn();
    });
  });
}

function getLyricsResumeBtnFor(container) {
  if (!container) return null;
  if (container.id === "npLyricsContainer") return document.getElementById("npLyricsResumeBtn");
  if (container.id === "drawerBody") return document.getElementById("drawerLyricsResumeBtn");
  return container.parentElement ? container.parentElement.querySelector("[data-lyrics-resume]") : null;
}

function renderLyricsInto(container, lyrData) {
  const resumeBtn = getLyricsResumeBtnFor(container);
  if (resumeBtn) resumeBtn.classList.add("hidden");
  if (!lyrData || !lyrData.lines || !lyrData.lines.length) {
    container.innerHTML = `<div class="loading-state">Текст для этого трека не найден</div>`;
    return;
  }
  const isSynced = lyrData.type === "synced";
  const fullLyricsText = lyrData.lines.map((ln) => ln.text || "").join("\n").trim();
  container.classList.toggle("plain-mode", !isSynced);

  if (!isSynced) {
    container.innerHTML =
      `<div class="lyrics-plain-note"><span>Текст без синхронизации по времени</span></div>` +
      lyrData.lines
        .map((ln) => `<div class="lyric-line plain-line" style="user-select:text;">${esc(ln.text || "\u00A0")}</div>`)
        .join("");
    container.querySelectorAll(".lyric-line").forEach((el) => {
      el.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        openLyricsCopyMenu(e.clientX, e.clientY, el.textContent, fullLyricsText);
      });
    });
    container.scrollTop = 0;
    return;
  }

  container.innerHTML = lyrData.lines
    .map((ln, idx) => `<div class="lyric-line synced-line" data-lidx="${idx}" data-ltime="${ln.time !== null ? ln.time : ""}">${esc(ln.text || "♪")}</div>`)
    .join("");
  container.querySelectorAll(".lyric-line").forEach((el) => {
    el.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      openLyricsCopyMenu(e.clientX, e.clientY, el.textContent, fullLyricsText);
    });
  });

  if (!container.dataset.lyricsScrollBound) {
    container.dataset.lyricsScrollBound = "1";
    const onManualScroll = () => {
      if (container.querySelector(".lyric-line.synced-line")) {
        state.lyricsManualPauseUntil = Date.now() + 6500;
        const rb = getLyricsResumeBtnFor(container);
        if (rb) rb.classList.remove("hidden");
      }
    };
    container.addEventListener("wheel", onManualScroll, { passive: true });
    container.addEventListener("touchmove", onManualScroll, { passive: true });
    container.addEventListener("mousedown", (e) => {
      if (container.querySelector(".lyric-line.synced-line") && e.offsetX >= container.clientWidth - 18) {
        onManualScroll();
      }
    });
  }
  if (resumeBtn && !resumeBtn.dataset.resumeBound) {
    resumeBtn.dataset.resumeBound = "1";
    resumeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.lyricsManualPauseUntil = 0;
      resumeBtn.classList.add("hidden");
      syncLyricsHighlight(true);
    });
  }
  container.querySelectorAll(".lyric-line").forEach((el) => {
    el.addEventListener("click", () => {
      const tm = parseFloat(el.dataset.ltime);
      if (!isNaN(tm)) {
        state.lyricsManualPauseUntil = 0;
        if (resumeBtn) resumeBtn.classList.add("hidden");
        audio.currentTime = tm;
        if (audio.paused) audio.play().catch(() => {});
        syncLyricsHighlight(true);
        syncPresence();
      }
    });
  });
  syncLyricsHighlight(true);
}

function syncLyricsHighlight(force = false) {
  const tr = state.currentTrack;
  if (!tr) return;
  const lyr = state.lyricsCache[tr.id];
  if (!lyr || lyr.type !== "synced" || !lyr.lines || !lyr.lines.length) return;

  const cur = audio.currentTime || 0;
  let activeIdx = -1;

  for (let i = 0; i < lyr.lines.length; i++) {
    if (lyr.lines[i].time !== null && cur >= lyr.lines[i].time) {
      activeIdx = i;
    } else if (lyr.lines[i].time !== null && cur < lyr.lines[i].time) {
      break;
    }
  }

  const changed = activeIdx !== state.activeLyricIdx;
  if (!force && !changed) return;
  state.activeLyricIdx = activeIdx;

  // Update live Discord lyric line when synced line changes
  const nextLineText = activeIdx >= 0 && lyr.lines[activeIdx] ? String(lyr.lines[activeIdx].text || "").trim() : "";
  if (nextLineText !== state.activeLyricText) {
    state.activeLyricText = nextLineText;
    if (state.config.discordRpc !== false && state.config.discordLyrics !== false && !audio.paused) {
      syncPresence(true);
    }
  }

  const manualPaused = !force && Date.now() < (state.lyricsManualPauseUntil || 0);

  const containers = [];
  if (state.drawerOpen && state.drawerTab === "lyrics") containers.push(document.getElementById("drawerBody"));
  if (state.nowPlayingOpen && state.nowPlayingTab === "lyrics") containers.push(document.getElementById("npLyricsContainer"));

  for (const box of containers) {
    const lines = box.querySelectorAll(".lyric-line.synced-line");
    lines.forEach((el, idx) => {
      el.classList.toggle("active", idx === activeIdx);
      el.classList.toggle("past", idx < activeIdx);
    });
    const rb = getLyricsResumeBtnFor(box);
    if (!manualPaused) {
      if (rb) rb.classList.add("hidden");
      if (activeIdx >= 0 && lines[activeIdx]) {
        const line = lines[activeIdx];
        const lineRect = line.getBoundingClientRect();
        const boxRect = box.getBoundingClientRect();
        const targetTop = box.scrollTop + (lineRect.top - boxRect.top) - box.clientHeight / 2 + lineRect.height / 2;
        box.scrollTo({ top: Math.max(0, targetTop), behavior: "smooth" });
      }
    }
  }
}

async function fetchTrackInfo(tid) {
  if (state.trackInfoCache[tid]) return state.trackInfoCache[tid];
  try {
    const data = await apiGet(`/api/track-info/${encodeURIComponent(tid)}`);
    state.trackInfoCache[tid] = data;
    return data;
  } catch (e) {
    return null;
  }
}

// Drawer & Fullscreen Now Playing
function openDrawer(tab) {
  if (state.nowPlayingOpen) {
    if (!state.nowPlayingCentered && state.nowPlayingTab === tab) {
      // Clicking the already-active drawer button toggles back to centered cover without jumping/re-animating
      state.nowPlayingCentered = true;
    } else {
      state.nowPlayingTab = tab;
      state.nowPlayingPreferredTab = tab;
      state.nowPlayingCentered = (tab === "lyrics" && !state.nowPlayingHasLyrics);
    }
    renderNowPlaying();
    return;
  }
  if (state.drawerOpen && state.drawerTab === tab) {
    state.drawerOpen = false;
    document.getElementById("rightDrawer").classList.add("hidden");
    return;
  }
  state.drawerOpen = true;
  state.drawerTab = tab;
  document.getElementById("rightDrawer").classList.remove("hidden");
  document.querySelectorAll(".drawer-tab").forEach((b) => b.classList.toggle("active", b.dataset.drawer === tab));
  renderDrawer();
}

async function renderDrawer() {
  const body = document.getElementById("drawerBody");
  const drResume = document.getElementById("drawerLyricsResumeBtn");
  if (state.drawerTab === "queue") {
    if (drResume) drResume.classList.add("hidden");
    const syncBar = `<div style="display:flex;justify-content:flex-end;margin-bottom:8px;"><button class="secondary-btn" id="btnDrawerSync" style="padding:5px 12px;font-size:12px;">↻ Синхр. с телефоном</button></div>`;
    if (!state.queue.length) {
      body.innerHTML = syncBar + `<div class="loading-state">Очередь пуста</div>`;
    } else {
      body.innerHTML =
        syncBar +
        state.queue
          .map(
            (t, idx) => `
          <div class="queue-item ${idx === state.queueIdx ? "active" : ""}" data-draggable="1" data-qidx="${idx}" data-qtid="${esc(t.id)}">
            <div class="q-cover" style="${t.cover ? `background-image:url('${esc(t.cover)}')` : ""}"></div>
            <div class="q-meta"><div class="q-title">${esc(t.title)}</div><div class="q-art">${esc(t.artists)}</div></div>
            <div class="q-actions">
              <button class="icon-btn small heart-btn ${t.liked ? "liked" : ""}" data-like-tid="${esc(t.id)}" title="${t.liked ? "В Любимом" : "Добавить в Любимое"}">${t.liked ? "♥" : "♡"}</button>
              <button class="icon-btn small" data-qadd="${esc(t.id)}" title="Добавить в плейлист">+</button>
            </div>
          </div>`
          )
          .join("");
      const bindDrawerDrag = attachSmoothListDrag(body, {
        rowSelector: ".queue-item",
        idxAttr: "qidx",
        scrollEl: body,
        getItem: (i) => state.queue[i],
        onDropAt: (srcIdx, targetIdx, dropAfter) => {
          let toIdx = dropAfter ? targetIdx + 1 : targetIdx;
          if (srcIdx < toIdx) toIdx -= 1;
          toIdx = Math.max(0, Math.min(state.queue.length - 1, toIdx));
          reorderQueueItem(srcIdx, toIdx);
        },
      });
      body.querySelectorAll(".queue-item").forEach((el) => {
        el.addEventListener("click", (e) => {
          if (Date.now() < suppressClickAfterDragUntil) { e.preventDefault(); e.stopPropagation(); return; }
          if (e.target.dataset.likeTid) { e.stopPropagation(); toggleLike(e.target.dataset.likeTid, e.target); return; }
          if (e.target.dataset.qadd) { e.stopPropagation(); openAddToPlaylistModal([e.target.dataset.qadd]); return; }
          state.queueIdx = Number(el.dataset.qidx);
          loadAndPlayTrack(state.queue[state.queueIdx]);
        });
        el.addEventListener("contextmenu", (e) => {
          e.preventDefault();
          const trQ = state.queue[Number(el.dataset.qidx)];
          if (trQ) openTrackContextMenu(e.clientX, e.clientY, trQ);
        });
        bindDrawerDrag(el);
      });
    }
    const sBtn = document.getElementById("btnDrawerSync");
    if (sBtn) sBtn.addEventListener("click", () => syncFromPhone(true));
  } else {
    const tr = state.currentTrack;
    if (!tr) { body.innerHTML = `<div class="loading-state">Включи трек, чтобы увидеть текст</div>`; return; }
    body.innerHTML = `<div class="loading-state">Загружаю текст...</div>`;
    const lyr = await fetchLyricsForTrack(tr.id);
    if (state.currentTrack && state.currentTrack.id === tr.id && state.drawerOpen && state.drawerTab === "lyrics") {
      renderLyricsInto(body, lyr);
    }
  }
}

async function openNowPlaying() {
  if (!state.currentTrack) { showToast("Сначала включи трек"); return; }
  const opening = !state.nowPlayingOpen;
  if (opening) {
    state.nowPlayingTab = "lyrics";
    state.nowPlayingPreferredTab = "lyrics";
    state.nowPlayingCentered = false;
  }
  setNowPlayingOpen(opening);
  if (state.nowPlayingOpen) renderNowPlaying();
}

async function renderNowPlaying() {
  const tr = state.currentTrack;
  if (!tr) return;
  const myNpGen = ++state.npRenderGen;
  const badge = document.getElementById("npSourceBadge");
  badge.textContent = state.waveLabel || "Звук";
  badge.classList.toggle("clickable", !!state.waveSourceView);
  badge.title = state.waveSourceView ? "Перейти к источнику" : "";
  document.getElementById("npTitle").textContent = tr.title;
  document.getElementById("npArtist").textContent = tr.artists;
  document.getElementById("npCover").style.backgroundImage = tr.cover ? `url('${tr.cover}')` : "";
  document.getElementById("npBg").style.backgroundImage = tr.cover ? `url('${tr.cover}')` : "";

  const npBody = document.getElementById("npBody");
  const tabLyrics = document.getElementById("npTabLyrics");
  const box = document.getElementById("npLyricsContainer");

  const lyr = state.lyricsCache[tr.id] || await fetchLyricsForTrack(tr.id);
  if (myNpGen !== state.npRenderGen || !state.currentTrack || state.currentTrack.id !== tr.id || !state.nowPlayingOpen) return;

  const hasLyrics = !!(lyr && lyr.lines && lyr.lines.length);
  state.nowPlayingHasLyrics = hasLyrics;
  tabLyrics.classList.remove("hidden");
  tabLyrics.textContent = hasLyrics ? "Текст" : "Обложка";

  state.nowPlayingTab = state.nowPlayingPreferredTab;
  const showCentered = state.nowPlayingCentered || (state.nowPlayingTab === "lyrics" && !hasLyrics);
  // Visually highlight active tab ONLY when right panel is expanded; none active = centered cover!
  document.querySelectorAll(".np-tab").forEach((b) => {
    const isAct = !showCentered && b.dataset.nptab === state.nowPlayingTab;
    b.classList.toggle("active", isAct);
  });

  const npResume = document.getElementById("npLyricsResumeBtn");
  if (npResume) npResume.classList.add("hidden");
  if (showCentered) {
    state.npLastPanelMode = "centered";
    npBody.classList.add("centered");
    return;
  }
  npBody.classList.remove("centered");

  const nextPanelMode = `${state.nowPlayingTab}:${tr.id}`;
  const shouldAnim = state.npLastPanelMode !== nextPanelMode && !state.npLastPanelMode.startsWith(`${state.nowPlayingTab}:`);
  const prevScrollTop = state.nowPlayingTab === "queue" && state.npLastPanelMode.startsWith("queue:") ? box.scrollTop : 0;
  state.npLastPanelMode = nextPanelMode;

  box.classList.remove("queue-mode", "plain-mode", "info-mode");
  if (shouldAnim) {
    box.classList.remove("np-panel-anim");
    void box.offsetWidth;
    box.classList.add("np-panel-anim");
  } else {
    box.classList.remove("np-panel-anim");
  }

  if (state.nowPlayingTab === "queue") {
    box.classList.add("queue-mode");
    if (!state.queue.length) {
      box.innerHTML = `<div class="loading-state">Очередь пуста</div>`;
      return;
    }
    box.innerHTML = state.queue
      .map(
        (t, idx) => `
      <div class="queue-item ${idx === state.queueIdx ? "active" : ""}" data-draggable="1" data-npqidx="${idx}" data-qtid="${esc(t.id)}">
        <div class="q-cover" style="${t.cover ? `background-image:url('${esc(t.cover)}')` : ""}"></div>
        <div class="q-meta"><div class="q-title">${esc(t.title)}</div><div class="q-art">${esc(t.artists)}</div></div>
        <div class="q-actions">
          <button class="icon-btn small heart-btn ${t.liked ? "liked" : ""}" data-like-tid="${esc(t.id)}" title="${t.liked ? "В Любимом" : "Добавить в Любимое"}">${t.liked ? "♥" : "♡"}</button>
          <button class="icon-btn small" data-qadd="${esc(t.id)}" title="Добавить в плейлист">+</button>
        </div>
      </div>`
      )
      .join("");
    if (prevScrollTop > 0) box.scrollTop = prevScrollTop;
    const bindNpQDrag = attachSmoothListDrag(box, {
      rowSelector: ".queue-item",
      idxAttr: "npqidx",
      scrollEl: box,
      getItem: (i) => state.queue[i],
      onDropAt: (srcIdx, targetIdx, dropAfter) => {
        let toIdx = dropAfter ? targetIdx + 1 : targetIdx;
        if (srcIdx < toIdx) toIdx -= 1;
        toIdx = Math.max(0, Math.min(state.queue.length - 1, toIdx));
        reorderQueueItem(srcIdx, toIdx);
      },
    });
    box.querySelectorAll(".queue-item").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (Date.now() < suppressClickAfterDragUntil) { e.preventDefault(); e.stopPropagation(); return; }
        if (e.target.dataset.likeTid) { e.stopPropagation(); toggleLike(e.target.dataset.likeTid, e.target); return; }
        if (e.target.dataset.qadd) { e.stopPropagation(); openAddToPlaylistModal([e.target.dataset.qadd]); return; }
        state.queueIdx = Number(el.dataset.npqidx);
        loadAndPlayTrack(state.queue[state.queueIdx]);
      });
      el.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        const trQ = state.queue[Number(el.dataset.npqidx)];
        if (trQ) openTrackContextMenu(e.clientX, e.clientY, trQ);
      });
      bindNpQDrag(el);
    });
    return;
  }

  if (state.nowPlayingTab === "info") {
    box.classList.add("info-mode");
    box.innerHTML = `<div class="loading-state">Загружаю факты об артисте и треке...</div>`;
    const info = await fetchTrackInfo(tr.id);
    if (!state.currentTrack || state.currentTrack.id !== tr.id || !state.nowPlayingOpen || state.nowPlayingTab !== "info") return;
    if (!info) {
      box.innerHTML = `<div class="loading-state">Информация не найдена</div>`;
      return;
    }
    box.innerHTML = `
      ${
        info.artistId
          ? `<div class="np-info-card">
               <div class="info-label">Об артисте</div>
               <div class="np-artist-row">
                 <div class="np-artist-ava" style="${info.artistImage ? `background-image:url('${esc(info.artistImage)}')` : ""}"></div>
                 <div style="flex:1;min-width:0;">
                   <div style="font-size:18px;font-weight:800;cursor:pointer;" id="npOpenArtistName">${esc(info.artistName)}</div>
                   <div style="font-size:12.5px;color:var(--text-dim);">Нажми, чтобы открыть карточку</div>
                 </div>
                 <button class="secondary-btn" id="npLikeArtistBtn">${info.artistLiked ? "♥ В коллекции" : "♡ Подписаться"}</button>
               </div>
               <button class="primary-btn" id="npWaveArtistBtn" style="width:100%;">◉ Поток по артисту · ${esc(info.artistName)}</button>
             </div>`
          : ""
      }
      ${renderFactsHtml(info.facts, { artistId: info.artistId })}
      ${
        info.similarTracks && info.similarTracks.length
          ? `<div class="np-info-card">
               <div class="info-label">Похожие треки</div>
               ${info.similarTracks
                 .map(
                   (st, i) => `
                 <div class="queue-item" data-np-sim="${i}">
                   <div class="q-cover" style="${st.cover ? `background-image:url('${esc(st.cover)}')` : ""}"></div>
                   <div class="q-meta"><div class="q-title" data-sim-rel="${i}" title="Открыть альбом" style="cursor:pointer;">${esc(st.title)}</div><div class="q-art" data-sim-art="${i}" title="Открыть исполнителя" style="cursor:pointer;">${esc(st.artists)}</div></div>
                 </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }
      <div class="np-info-card">
        <div class="info-label">О треке</div>
        <div class="info-facts-grid">
          ${info.album ? `<div class="info-fact-item"><div class="info-fact-k">Альбом / Релиз</div><div class="info-fact-v">${esc(info.album)}</div></div>` : ""}
          ${info.releaseDate ? `<div class="info-fact-item"><div class="info-fact-k">Дата выхода</div><div class="info-fact-v">${esc(info.releaseDate)}</div></div>` : ""}
          <div class="info-fact-item"><div class="info-fact-k">Качество</div><div class="info-fact-v">${info.hasFlac ? "FLAC HiFi" : "320 kbps"}</div></div>
          ${info.credits ? `<div class="info-fact-item"><div class="info-fact-k">Авторы / Credits</div><div class="info-fact-v">${esc(info.credits)}</div></div>` : ""}
        </div>
      </div>
      ${
        info.relatedArtists && info.relatedArtists.length
          ? `<div class="np-info-card">
               <div class="info-label">Похожие артисты</div>
               <div class="artist-wave-strip" style="margin-bottom:0;">
                 ${info.relatedArtists
                   .map(
                     (ra) => `
                   <div class="artist-wave-card" data-np-ra="${esc(ra.id)}">
                     <div class="aw-avatar" style="width:74px;height:74px;${ra.image ? `background-image:url('${esc(ra.image)}')` : ""}"></div>
                     <div class="aw-name">${esc(ra.title)}</div>
                   </div>`
                   )
                   .join("")}
               </div>
             </div>`
          : ""
      }
    `;
    bindFactsEvents(box, info.facts, { artistId: info.artistId });
    // Non-blocking background AI facts enrichment (so "Об артисте" opens in <300ms!)
    if (info.artistId && info.hasAiEngine && !state.aiFactsLoaded[info.artistId]) {
      state.aiFactsLoaded[info.artistId] = true;
      const aidBg = info.artistId;
      const tidBg = tr.id;
      apiPost("/api/artist-more-facts", {
        artistId: aidBg,
        existing: (info.facts || []).map((x) => x.text),
      })
        .then((res) => {
          const fresh = (res && res.facts) || [];
          if (!fresh.length) return;
          info.facts = (info.facts || []).concat(fresh);
          if (state.currentTrack && state.currentTrack.id === tidBg && state.nowPlayingOpen && state.nowPlayingTab === "info") {
            const strip = box.querySelector(".facts-strip");
            if (strip) {
              const startIdx = info.facts.length - fresh.length;
              fresh.forEach((f, i) => strip.insertAdjacentHTML("beforeend", renderFactCardHtml(f, startIdx + i)));
              bindFactsEvents(box, info.facts, { artistId: aidBg });
            }
          }
        })
        .catch(() => {});
    }
    const openAr = document.getElementById("npOpenArtistName");
    if (openAr) openAr.addEventListener("click", () => { setNowPlayingOpen(false); navigate({ type: "artist", id: info.artistId }); });
    const waveAr = document.getElementById("npWaveArtistBtn");
    if (waveAr) waveAr.addEventListener("click", () => {
      state.waveMode = "balanced"; state.waveMood = "any"; state.waveActivity = "any"; state.waveGenre = "any";
      state.waveSeedArtistId = info.artistId; state.waveSeedTrackId = null;
      state.waveLabel = `Волна по артисту · ${info.artistName}`;
      startWave(true);
    });
    const likeAr = document.getElementById("npLikeArtistBtn");
    if (likeAr) {
      let liked = !!info.artistLiked;
      likeAr.addEventListener("click", async () => {
        liked = !liked;
        info.artistLiked = liked;
        await apiPost("/api/artist/like", { artistId: info.artistId, liked });
        likeAr.textContent = liked ? "♥ В коллекции" : "♡ Подписаться";
      });
    }
    box.querySelectorAll("[data-np-sim]").forEach((el) => {
      el.addEventListener("click", (e) => {
        const idx = Number(el.dataset.npSim);
        const st = info.similarTracks[idx];
        if (!st) return;
        if (e.target.dataset.simRel !== undefined && st.releaseId) {
          e.stopPropagation();
          setNowPlayingOpen(false);
          navigate({ type: "release", id: st.releaseId });
          return;
        }
        if (e.target.dataset.simArt !== undefined) {
          e.stopPropagation();
          if (openArtistOrPicker(e, st, true)) return;
          if (st.artistIds && st.artistIds[0]) {
            setNowPlayingOpen(false);
            navigate({ type: "artist", id: st.artistIds[0] });
          }
          return;
        }
        state.waveActive = false;
        state.waveSourceView = null;
        state.waveLabel = info.artistName || "Похожие треки";
        playQueue(info.similarTracks, idx);
      });
    });
    box.querySelectorAll("[data-np-ra]").forEach((el) => {
      el.addEventListener("click", () => { setNowPlayingOpen(false); navigate({ type: "artist", id: el.dataset.npRa }); });
    });
    return;
  }

  renderLyricsInto(box, lyr);
}

function openAddToPlaylistModal(tids) {
  state.addTrackIds = Array.isArray(tids) ? tids : [tids];
  const list = document.getElementById("addModalList");
  list.innerHTML = state.playlists
    .map((pl) => `<button class="modal-list-item" data-target-pid="${esc(pl.id)}">${esc(pl.title)} (${pl.trackCount})</button>`)
    .join("");
  list.querySelectorAll(".modal-list-item").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await apiPost("/api/playlist/add", { playlistId: btn.dataset.targetPid, trackIds: state.addTrackIds });
      document.getElementById("addModal").classList.add("hidden");
      showToast(state.addTrackIds.length > 1 ? `Добавлено треков: ${res.added ?? state.addTrackIds.length}` : "Трек добавлен в плейлист");
      clearSelection();
      loadLibraryMeta();
    });
  });
  document.getElementById("addModal").classList.remove("hidden");
}

function updateDiscordIndicator(status) {
  const dot = document.getElementById("discordDot");
  const line = document.getElementById("rpcStatusLine");
  if (dot) {
    dot.classList.toggle("ok", !!status.connected);
    dot.title = `Discord RPC: ${status.message}`;
  }
  if (line) {
    line.textContent = `${status.connected ? "🟢" : "🔴"} ${status.message}`;
  }
}

async function loadLibraryMeta() {
  const data = await apiGet("/api/playlists");
  state.playlists = data.playlists || [];
  state.likesCount = data.likesCount || 0;
  state.likesCover = data.likesCover || null;
  renderSidebarPlaylists();
}

async function boot() {
  try {
    state.config = await apiGet("/api/config");
    document.body.classList.toggle("theme-light", state.config.theme === "light");
    updateAiStatusPill();
    if (!state.config.eq) {
      state.config.eq = { enabled: false, preset: "yandex_mine", preamp: -12, gains: [...EQ_PRESETS.yandex_mine.gains] };
    }
    document.getElementById("volumeSlider").value = state.config.volume ?? 0.85;
    audio.volume = state.config.volume ?? 0.85;
    document.getElementById("btnQuality").textContent = (state.config.quality || "flac").toUpperCase();
    applyEqNodes();

    const [dStatus, prof, _lib, recs] = await Promise.all([
      window.zvukApp.getDiscordStatus().catch(() => ({ connected: false, message: "" })),
      apiGet("/api/profile"),
      loadLibraryMeta(),
      apiGet("/api/home-recommendations").catch(() => ({})),
    ]);
    updateDiscordIndicator(dStatus);
    if (prof && prof.isRegistered === false) {
      showToast("Обнаружен гостевой токен — войди в свой аккаунт через Сбер ID");
      renderLoginView(document.getElementById("mainContent"));
      return;
    }
    state.profile = prof;
    const pill = document.getElementById("userPill");
    pill.innerHTML = `${prof.avatar ? `<span class="user-pill-ava" style="background-image:url('${esc(prof.avatar)}')"></span>` : ""}<span>${esc(prof.name || "Звук")}</span>`;
    state.recentArtists = (recs && recs.recentArtists) || [];
    state.similarArtists = (recs && recs.similarArtists) || [];
    state.recentTracks = (recs && recs.recentTracks) || [];
    state.dailyMixes = (recs && recs.dailyMixes) || [];
    state.moodWaves = (recs && recs.moodWaves) || [];
    state.newReleases = (recs && recs.newReleases) || [];
    syncFromPhone(false);
    navigate({ type: "home" });
    setTimeout(() => runStartupUpdateCheck(), 2500);
    setTimeout(() => maybeShowWelcomeModal(), 900);
  } catch (e) {
    renderLoginView(document.getElementById("mainContent"));
  } finally {
    const splash = document.getElementById("splashScreen");
    if (splash) {
      splash.classList.add("fade-out");
      setTimeout(() => splash.remove(), 460);
    }
  }
}

// Event Wiring
document.getElementById("btnMin").addEventListener("click", () => window.zvukApp.windowControl("minimize"));
document.getElementById("btnMax").addEventListener("click", () => window.zvukApp.windowControl("maximize"));
document.getElementById("btnClose").addEventListener("click", () => window.zvukApp.windowControl("close"));
document.getElementById("brandHome").addEventListener("click", () => navigate({ type: "home" }));
document.getElementById("userPill").addEventListener("click", () => navigate({ type: "profile" }));
document.getElementById("btnDjMode").addEventListener("click", toggleDjMode);
document.getElementById("discordDot").addEventListener("click", () => document.getElementById("btnSettings").click());

document.getElementById("btnBack").addEventListener("click", () => {
  if (state.historyIdx > 0) { state.historyIdx--; navigate(state.history[state.historyIdx], false); }
});
document.getElementById("btnForward").addEventListener("click", () => {
  if (state.historyIdx < state.history.length - 1) { state.historyIdx++; navigate(state.history[state.historyIdx], false); }
});
document.querySelectorAll(".nav-item").forEach((btn) => btn.addEventListener("click", () => navigate({ type: btn.dataset.view })));
let qsTimer = null;
const qsDrop = document.getElementById("quickSearchDrop");
document.getElementById("globalSearch").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    qsDrop.classList.add("hidden");
    navigate({ type: "search", query: e.target.value.trim() });
  } else if (e.key === "Escape") {
    qsDrop.classList.add("hidden");
  }
});
document.getElementById("globalSearch").addEventListener("input", (e) => {
  const val = e.target.value.trim();
  clearTimeout(qsTimer);
  if (!val) {
    qsDrop.classList.add("hidden");
    if (state.currentView.type === "search") navigate({ type: "search", query: "" }, false);
    return;
  }
  if (val.length < 2) { qsDrop.classList.add("hidden"); return; }
  qsTimer = setTimeout(async () => {
    try {
      const res = await apiGet(`/api/quick-search?q=${encodeURIComponent(val)}`);
      const artists = res.artists || [];
      const tracks = res.tracks || [];
      const releases = res.releases || [];
      if (!artists.length && !tracks.length && !releases.length) { qsDrop.classList.add("hidden"); return; }
      qsDrop.innerHTML = `
        ${artists.length ? `<div class="qs-sec">Артисты</div>${artists.map((a) => `<div class="qs-item" data-qs-ar="${esc(a.id)}"><div class="qs-thumb round" style="${a.image ? `background-image:url('${esc(a.image)}')` : ""}"></div><div class="qs-meta"><div class="qs-title">${esc(a.title)}</div><div class="qs-sub">Исполнитель</div></div></div>`).join("")}` : ""}
        ${tracks.length ? `<div class="qs-sec">Треки</div>${tracks.map((t, i) => `<div class="qs-item" data-qs-tr="${i}"><div class="qs-thumb" style="${t.cover ? `background-image:url('${esc(t.cover)}')` : ""}"></div><div class="qs-meta"><div class="qs-title">${esc(t.title)}</div><div class="qs-sub">${esc(t.artists)}</div></div></div>`).join("")}` : ""}
        ${releases.length ? `<div class="qs-sec">Альбомы</div>${releases.map((r) => `<div class="qs-item" data-qs-rel="${esc(r.id)}"><div class="qs-thumb" style="${r.image ? `background-image:url('${esc(r.image)}')` : ""}"></div><div class="qs-meta"><div class="qs-title">${esc(r.title)}</div><div class="qs-sub">${esc(r.artists)}</div></div></div>`).join("")}` : ""}
      `;
      qsDrop.classList.remove("hidden");
      qsDrop.querySelectorAll("[data-qs-ar]").forEach((el) => el.addEventListener("click", () => { qsDrop.classList.add("hidden"); navigate({ type: "artist", id: el.dataset.qsAr }); }));
      qsDrop.querySelectorAll("[data-qs-rel]").forEach((el) => el.addEventListener("click", () => { qsDrop.classList.add("hidden"); navigate({ type: "release", id: el.dataset.qsRel }); }));
      qsDrop.querySelectorAll("[data-qs-tr]").forEach((el) => el.addEventListener("click", () => {
        qsDrop.classList.add("hidden");
        state.waveActive = false; state.waveLabel = "Быстрый поиск";
        playQueue(tracks, Number(el.dataset.qsTr));
      }));
    } catch (e) {}
  }, 240);
});

document.getElementById("btnPlayPause").addEventListener("click", togglePlayPause);
document.getElementById("btnNext").addEventListener("click", playNext);
document.getElementById("btnPrev").addEventListener("click", playPrev);
document.getElementById("playerCover").addEventListener("click", openNowPlaying);
document.getElementById("btnFullPlayer").addEventListener("click", openNowPlaying);
document.getElementById("btnExpandNowPlaying").addEventListener("click", openNowPlaying);
function copyCurrentTrackText() {
  const tr = state.currentTrack;
  if (!tr) return;
  const txt = `${tr.artists} — ${tr.title}`;
  navigator.clipboard.writeText(txt).catch(() => {});
  showToast(`Скопировано: ${txt}`);
}

document.getElementById("closeNowPlaying").addEventListener("click", () => {
  setNowPlayingOpen(false);
});
document.getElementById("npCover").addEventListener("click", () => {
  state.nowPlayingCentered = !state.nowPlayingCentered;
  renderNowPlaying();
});
document.getElementById("npCopyBtn").addEventListener("click", copyCurrentTrackText);
document.getElementById("playerCopyBtn").addEventListener("click", copyCurrentTrackText);
function openCurrentTrackMenu(e) {
  e.preventDefault();
  e.stopPropagation();
  if (!state.currentTrack) return;
  openTrackContextMenu(e.clientX, e.clientY, state.currentTrack);
}
document.getElementById("playerMoreBtn").addEventListener("click", openCurrentTrackMenu);
document.getElementById("npMoreBtn").addEventListener("click", openCurrentTrackMenu);
document.getElementById("npCover").addEventListener("contextmenu", openCurrentTrackMenu);
document.querySelector(".player-track").addEventListener("contextmenu", openCurrentTrackMenu);
async function openCurrentTrackArtist(e) {
  if (e && typeof e.stopPropagation === "function") e.stopPropagation();
  if (window.getSelection && window.getSelection().toString()) return;
  const tr = state.currentTrack;
  if (!tr) return;
  const existing = getArtistsListForItem(tr);
  const looksMulti = String(tr.artists || "").includes(",");
  if (existing.length > 1 || (existing.length === 1 && !looksMulti)) {
    openArtistOrPicker(e, tr, true);
    return;
  }
  if (tr.id) {
    const info = await fetchTrackInfo(tr.id);
    if (info && info.artistsList && info.artistsList.length) {
      tr.artistsList = info.artistsList;
      openArtistOrPicker(e, tr, true);
      return;
    }
    if (info && info.artistId) {
      setNowPlayingOpen(false);
      navigate({ type: "artist", id: info.artistId });
      return;
    }
  }
  if (existing.length) openArtistOrPicker(e, tr, true);
}

async function openCurrentTrackRelease() {
  if (window.getSelection && window.getSelection().toString()) return;
  const tr = state.currentTrack;
  if (!tr) return;
  let rid = tr.releaseId;
  if (!rid && tr.id) {
    const info = await fetchTrackInfo(tr.id);
    if (info && info.releaseId) rid = info.releaseId;
  }
  if (rid) {
    setNowPlayingOpen(false);
    navigate({ type: "release", id: rid });
  }
}

let activeClipUrl = "";
let clipVolTimers = [];
function sendClipVolume(iframe) {
  try {
    if (!iframe || !iframe.contentWindow) return;
    // Scale gently (max 50%) so YouTube clips never blast at 100% loudness!
    const appVol = typeof state.config.volume === "number" ? state.config.volume : 0.6;
    const ytVol = Math.max(10, Math.min(50, Math.round(appVol * 55)));
    iframe.contentWindow.postMessage(JSON.stringify({ event: "command", func: "setVolume", args: [ytVol] }), "*");
  } catch (e) {}
}
function openClipModal(clip) {
  if (!clip || !clip.videoId) return;
  if (!audio.paused) audio.pause();
  clipVolTimers.forEach((t) => clearTimeout(t));
  clipVolTimers = [];
  activeClipUrl = clip.url || `https://www.youtube.com/watch?v=${clip.videoId}`;
  document.getElementById("clipModalTitle").textContent = clip.title || "Клип";
  const iframe = document.getElementById("clipIframe");
  iframe.onload = () => {
    sendClipVolume(iframe);
    clipVolTimers.push(setTimeout(() => sendClipVolume(iframe), 500));
    clipVolTimers.push(setTimeout(() => sendClipVolume(iframe), 1400));
  };
  iframe.src = `https://www.youtube.com/embed/${encodeURIComponent(clip.videoId)}?autoplay=1&rel=0&modestbranding=1&enablejsapi=1`;
  document.getElementById("clipModal").classList.remove("hidden");
}
function closeClipModal() {
  clipVolTimers.forEach((t) => clearTimeout(t));
  clipVolTimers = [];
  document.getElementById("clipModal").classList.add("hidden");
  document.getElementById("clipIframe").src = "";
}
document.getElementById("closeClipModal").addEventListener("click", closeClipModal);
document.getElementById("clipModal").addEventListener("click", (e) => {
  if (e.target.id === "clipModal") closeClipModal();
});
document.getElementById("btnOpenClipExt").addEventListener("click", () => {
  if (activeClipUrl) window.zvukApp.openExternal(activeClipUrl);
});

document.getElementById("npSourceBadge").addEventListener("click", () => {
  if (!state.waveSourceView) return;
  setNowPlayingOpen(false);
  navigate(state.waveSourceView);
});
document.getElementById("npTitle").style.cursor = "pointer";
document.getElementById("npTitle").title = "Открыть альбом";
document.getElementById("npTitle").addEventListener("click", openCurrentTrackRelease);
document.getElementById("npArtist").addEventListener("click", openCurrentTrackArtist);
document.getElementById("playerTitle").style.cursor = "pointer";
document.getElementById("playerTitle").title = "Открыть альбом";
document.getElementById("playerTitle").addEventListener("click", openCurrentTrackRelease);
document.querySelectorAll(".np-tab").forEach((b) => {
  b.addEventListener("click", () => {
    const targetTab = b.dataset.nptab;
    if (!state.nowPlayingCentered && state.nowPlayingTab === targetTab) {
      // Clicking ANY currently open tab collapses to centered track cover!
      state.nowPlayingCentered = true;
    } else {
      state.nowPlayingTab = targetTab;
      state.nowPlayingPreferredTab = targetTab;
      state.nowPlayingCentered = (targetTab === "lyrics" && !state.nowPlayingHasLyrics);
    }
    renderNowPlaying();
  });
});

document.getElementById("bulkAddBtn").addEventListener("click", () => {
  if (state.selectedTrackIds.size) openAddToPlaylistModal(Array.from(state.selectedTrackIds));
});
document.getElementById("bulkRemoveBtn").addEventListener("click", () => {
  if (state.selectedTrackIds.size && state.bulkRemoveHandler) {
    state.bulkRemoveHandler(Array.from(state.selectedTrackIds));
  }
});
document.getElementById("bulkClearBtn").addEventListener("click", clearSelection);
document.getElementById("playerLikeBtn").addEventListener("click", () => {
  if (state.currentTrack) toggleLike(state.currentTrack.id, document.getElementById("playerLikeBtn"));
});
document.getElementById("playerTrackWaveBtn").addEventListener("click", () => {
  if (state.currentTrack) startTrackWave(state.currentTrack.id, state.currentTrack.title);
  else showToast("Сначала включи трек");
});
function getCustomEqPresets() {
  return Array.isArray(state.config.customEqPresets) ? state.config.customEqPresets : [];
}

function renderEqModal() {
  const eq = state.config.eq || { enabled: false, preset: "yandex_mine", preamp: -12, gains: [...EQ_PRESETS.yandex_mine.gains] };
  document.getElementById("eqEnabledToggle").checked = !!eq.enabled;
  document.getElementById("eqPreampSlider").value = eq.preamp ?? 0;
  document.getElementById("eqPreampVal").textContent = `${eq.preamp > 0 ? "+" : ""}${eq.preamp} dB`;

  const customList = getCustomEqPresets();
  const pBar = document.getElementById("eqPresetsBar");
  const builtInHtml = Object.entries(EQ_PRESETS)
    .map(([key, p]) => `<button type="button" class="chip ${eq.preset === key ? "active" : ""}" data-eqpreset="${key}">${esc(p.name)}</button>`)
    .join("");
  const customHtml = customList
    .map(
      (cp) =>
        `<span class="chip eq-chip-wrap ${eq.preset === cp.id ? "active" : ""}" data-eqcustom="${esc(cp.id)}"><span>${esc(cp.name)}</span><button type="button" class="chip-del-x" data-eqdel="${esc(cp.id)}" title="Удалить пресет">✕</button></span>`
    )
    .join("");
  pBar.innerHTML = builtInHtml + customHtml;

  pBar.querySelectorAll("[data-eqpreset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.eqpreset;
      const pr = EQ_PRESETS[k];
      state.config.eq = { enabled: true, preset: k, preamp: pr.preamp, gains: [...pr.gains] };
      ensureWebAudioEQ();
      applyEqNodes();
      renderEqModal();
      apiPost("/api/config", { eq: state.config.eq }).catch(() => {});
      showToast(`Эквалайзер: ${pr.name}`);
    });
  });

  pBar.querySelectorAll("[data-eqcustom]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest("[data-eqdel]")) return;
      const cp = customList.find((x) => x.id === el.dataset.eqcustom);
      if (!cp) return;
      state.config.eq = { enabled: true, preset: cp.id, preamp: Number(cp.preamp || 0), gains: [...(cp.gains || EQ_PRESETS.flat.gains)] };
      ensureWebAudioEQ();
      applyEqNodes();
      renderEqModal();
      apiPost("/api/config", { eq: state.config.eq }).catch(() => {});
      showToast(`Эквалайзер: ${cp.name}`);
    });
  });

  pBar.querySelectorAll("[data-eqdel]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const delId = btn.dataset.eqdel;
      const nextCustom = getCustomEqPresets().filter((x) => x.id !== delId);
      state.config.customEqPresets = nextCustom;
      if (state.config.eq && state.config.eq.preset === delId) state.config.eq.preset = "custom";
      renderEqModal();
      apiPost("/api/config", { customEqPresets: nextCustom, eq: state.config.eq }).catch(() => {});
      showToast("Пресет удалён");
    });
  });

  const sBox = document.getElementById("eqSliders");
  sBox.innerHTML = EQ_LABELS.map((lbl, idx) => {
    const val = (eq.gains && eq.gains[idx]) || 0;
    return `
      <div class="eq-band">
        <div class="eq-band-db" id="eqDb${idx}">${val > 0 ? "+" : ""}${val}</div>
        <div class="eq-band-slider-wrap">
          <input type="range" min="-12" max="12" step="0.5" value="${val}" data-eqband="${idx}" />
        </div>
        <div class="eq-band-hz">${lbl}</div>
      </div>`;
  }).join("");

  sBox.querySelectorAll("[data-eqband]").forEach((inp) => {
    inp.addEventListener("input", () => {
      const idx = Number(inp.dataset.eqband);
      const val = Number(inp.value);
      state.config.eq.gains[idx] = val;
      state.config.eq.preset = "custom";
      state.config.eq.enabled = true;
      document.getElementById(`eqDb${idx}`).textContent = `${val > 0 ? "+" : ""}${val}`;
      document.getElementById("eqEnabledToggle").checked = true;
      ensureWebAudioEQ();
      applyEqNodes();
    });
    inp.addEventListener("change", () => {
      apiPost("/api/config", { eq: state.config.eq }).catch(() => {});
    });
  });
}

document.getElementById("btnEq").addEventListener("click", () => {
  renderEqModal();
  document.getElementById("eqModal").classList.remove("hidden");
});
document.getElementById("closeEqModal").addEventListener("click", () => {
  document.getElementById("eqModal").classList.add("hidden");
});
document.getElementById("eqEnabledToggle").addEventListener("change", (e) => {
  state.config.eq.enabled = e.target.checked;
  ensureWebAudioEQ();
  applyEqNodes();
  apiPost("/api/config", { eq: state.config.eq }).catch(() => {});
});
document.getElementById("eqPreampSlider").addEventListener("input", (e) => {
  const v = Number(e.target.value);
  state.config.eq.preamp = v;
  document.getElementById("eqPreampVal").textContent = `${v > 0 ? "+" : ""}${v} dB`;
  ensureWebAudioEQ();
  applyEqNodes();
});
document.getElementById("eqPreampSlider").addEventListener("change", () => {
  apiPost("/api/config", { eq: state.config.eq }).catch(() => {});
});
document.getElementById("btnSaveCustomEq").addEventListener("click", () => {
  const inp = document.getElementById("eqCustomNameInput");
  const name = (inp ? inp.value : "").trim();
  if (!name) {
    showToast("Введи название пресета");
    if (inp) inp.focus();
    return;
  }
  const eq = state.config.eq || { enabled: true, preamp: 0, gains: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] };
  const list = getCustomEqPresets().filter((x) => x.name.toLowerCase() !== name.toLowerCase());
  const id = "user_" + Date.now();
  list.push({ id, name, preamp: Number(eq.preamp || 0), gains: [...(eq.gains || EQ_PRESETS.flat.gains)] });
  state.config.customEqPresets = list;
  state.config.eq = { enabled: true, preset: id, preamp: Number(eq.preamp || 0), gains: [...(eq.gains || EQ_PRESETS.flat.gains)] };
  if (inp) inp.value = "";
  ensureWebAudioEQ();
  applyEqNodes();
  renderEqModal();
  apiPost("/api/config", { customEqPresets: list, eq: state.config.eq }).catch(() => {});
  showToast(`Пресет «${name}» сохранён!`);
});
document.getElementById("eqModal").addEventListener("click", (e) => {
  if (e.target.id === "eqModal") document.getElementById("eqModal").classList.add("hidden");
});

document.getElementById("btnSleepTimer").addEventListener("click", () => {
  document.getElementById("sleepModal").classList.remove("hidden");
});
document.getElementById("closeSleepModal").addEventListener("click", () => {
  document.getElementById("sleepModal").classList.add("hidden");
});
document.getElementById("sleepModal").addEventListener("click", (e) => {
  if (e.target.id === "sleepModal") document.getElementById("sleepModal").classList.add("hidden");
});
document.querySelectorAll("[data-sleep]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const v = btn.dataset.sleep;
    clearTimeout(state.sleepTimerId);
    state.sleepTimerId = null;
    state.sleepEndOfTrack = false;
    const hint = document.getElementById("sleepStatusHint");
    if (v === "0") {
      if (hint) hint.textContent = "Выключен";
      showToast("Таймер сна выключен");
    } else if (v === "end") {
      state.sleepEndOfTrack = true;
      if (hint) hint.textContent = "Пауза в конце трека";
      showToast("Пауза в конце текущего трека");
    } else {
      const mins = Number(v);
      if (hint) hint.textContent = `Активен: через ${mins} мин`;
      state.sleepTimerId = setTimeout(() => {
        audio.pause();
        if (hint) hint.textContent = "Выключен";
        showToast("Таймер сна: воспроизведение остановлено");
      }, mins * 60 * 1000);
      showToast(`Таймер сна: ${mins} мин`);
    }
    document.getElementById("sleepModal").classList.add("hidden");
  });
});
document.getElementById("playerArtist").addEventListener("click", openCurrentTrackArtist);
document.getElementById("btnShuffle").addEventListener("click", (e) => {
  state.shuffle = !state.shuffle;
  e.currentTarget.classList.toggle("active", state.shuffle);
});
document.getElementById("btnRepeat").addEventListener("click", (e) => {
  const order = ["off", "all", "one"];
  state.repeat = order[(order.indexOf(state.repeat) + 1) % order.length];
  e.currentTarget.classList.toggle("active", state.repeat !== "off");
  e.currentTarget.textContent = state.repeat === "one" ? "↻1" : "↻";
});
document.getElementById("btnQuality").addEventListener("click", async () => {
  const order = ["mid", "high", "flac"];
  const labels = { mid: "MID (128 kbps)", high: "HIGH (320 kbps)", flac: "FLAC (HiFi)" };
  const next = order[(order.indexOf(state.config.quality || "flac") + 1) % order.length];
  state.config.quality = next;
  document.getElementById("btnQuality").textContent = next.toUpperCase();
  await apiPost("/api/config", { quality: next });
  showToast(`Качество: ${labels[next] || next.toUpperCase()}`);
});
document.getElementById("btnQueue").addEventListener("click", () => openDrawer("queue"));
document.getElementById("btnCloseDrawer").addEventListener("click", () => {
  state.drawerOpen = false;
  document.getElementById("rightDrawer").classList.add("hidden");
});
document.querySelectorAll(".drawer-tab").forEach((b) => {
  b.addEventListener("click", () => {
    state.drawerTab = b.dataset.drawer;
    document.querySelectorAll(".drawer-tab").forEach((x) => x.classList.toggle("active", x === b));
    renderDrawer();
  });
});

const volSlider = document.getElementById("volumeSlider");
volSlider.addEventListener("input", () => {
  const v = Number(volSlider.value);
  audioA.volume = v;
  audioB.volume = v;
  state.config.volume = v;
});
volSlider.addEventListener("change", () => apiPost("/api/config", { volume: audio.volume }).catch(() => {}));
document.getElementById("btnMute").addEventListener("click", () => {
  const m = !audio.muted;
  audioA.muted = m;
  audioB.muted = m;
  document.getElementById("btnMute").textContent = m ? "🔇" : "🔊";
});
document.getElementById("seekWrap").addEventListener("click", (e) => {
  if (!audio.duration) return;
  const rect = e.currentTarget.getBoundingClientRect();
  audio.currentTime = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)) * audio.duration;
  syncLyricsHighlight(true);
  syncPresence();
});

function bindDeckEvents(deck) {
  deck.addEventListener("play", () => {
    if (deck !== audio) return;
    state.playing = true; updatePlayerUI(); highlightPlayingRows(); syncPresence();
  });
  deck.addEventListener("pause", () => {
    if (deck !== audio) return;
    state.playing = false; updatePlayerUI(); highlightPlayingRows(); syncPresence();
  });
  deck.addEventListener("ended", () => {
    if (deck !== audio) return;
    if (state.sleepEndOfTrack) {
      state.sleepEndOfTrack = false;
      const hint = document.getElementById("sleepStatusHint");
      if (hint) hint.textContent = "Выключен";
      showToast("Таймер сна: конец трека");
      return;
    }
    playNext();
  });
  deck.addEventListener("timeupdate", () => {
    if (deck !== audio) return;
    const cur = deck.currentTime || 0;
    const dur = deck.duration || (state.currentTrack ? state.currentTrack.duration : 0) || 0;
    document.getElementById("timeDisplay").textContent = `${fmtTime(cur)} / ${fmtTime(dur)}`;
    document.getElementById("seekFill").style.width = `${dur > 0 ? Math.min(100, (cur / dur) * 100) : 0}%`;
    syncLyricsHighlight();

    const cf = state.djMode ? 6 : Number(state.config.crossfadeSec || 0);
    if (cf > 0 && !crossfading && state.repeat !== "one" && !state.sleepEndOfTrack && dur > cf + 10) {
      let shouldTrigger = false;
      if (state.djMode) {
        const djInfo = state.currentTrack && state.djAnalysisCache[state.currentTrack.id];
        const outroAt = djInfo ? djInfo.outroSec : Math.max(20, dur - Math.max(14, Math.floor(dur * 0.2)));
        shouldTrigger = cur >= outroAt && cur < dur - 0.5;
      } else {
        const rem = dur - cur;
        shouldTrigger = rem > 0.2 && rem <= cf;
      }
      if (shouldTrigger) {
        const nextIdx = computeNextIndex();
        if (nextIdx >= 0) performCrossfade(nextIdx, cf, state.djMode);
      }
    }
  });
}
bindDeckEvents(audioA);
bindDeckEvents(audioB);

window.zvukApp.onMediaAction((action) => {
  if (action === "play-pause") togglePlayPause();
  else if (action === "pause") audio.pause();
  else if (action === "next") playNext();
  else if (action === "prev") playPrev();
});
window.zvukApp.onDiscordStatus(updateDiscordIndicator);

function openPlaylistContextMenu(x, y, pl) {
  const menu = document.getElementById("ctxMenu");
  const isPinned = getPinnedPlaylists().includes(String(pl.id));
  const items = [
    { label: "▶ Слушать плейлист", fn: () => playPlaylistFromStart(pl.id) },
    {
      label: "ılı Трейлер плейлиста",
      fn: async () => {
        const d = await apiGet(`/api/playlist/${encodeURIComponent(pl.id)}?offset=0&limit=30`);
        openTrailerPopup((d.tracks || []).slice(0, 12), pl.title, d.cover || pl.cover, () => playPlaylistFromStart(pl.id));
      },
    },
    {
      label: "≡ Добавить в очередь",
      fn: async () => {
        const d = await apiGet(`/api/playlist/${encodeURIComponent(pl.id)}?offset=0&limit=100`);
        const trs = d.tracks || [];
        if (!trs.length) return;
        if (!state.queue.length) playQueue(trs, 0);
        else {
          state.queue = state.queue.concat(trs);
          if (state.drawerOpen && state.drawerTab === "queue") renderDrawer();
          showToast(`Добавлено в очередь: ${trs.length} треков`);
        }
      },
    },
    { sep: true },
    { label: isPinned ? "Открепить" : "Закрепить сверху", icon: SVG_PIN, fn: () => togglePinPlaylist(pl.id) },
    {
      label: "⧉ Сделать копию плейлиста",
      fn: async () => {
        showToast("Создаю копию плейлиста...");
        const res = await apiPost("/api/playlist/copy", { playlistId: pl.id });
        showToast(`Создана копия: «${res.title}»`);
        await loadLibraryMeta();
      },
    },
    {
      label: "♥ Добавить в коллекцию",
      fn: async () => { await apiPost("/api/playlist/like", { playlistId: pl.id, liked: true }); showToast("Плейлист добавлен в коллекцию"); },
    },
    {
      label: "♡ Убрать из коллекции",
      fn: async () => { await apiPost("/api/playlist/like", { playlistId: pl.id, liked: false }); showToast("Плейлист убран из коллекции"); },
    },
    { sep: true },
    {
      label: "✎ Переименовать",
      fn: async () => {
        const n = prompt("Новое название плейлиста:", pl.title);
        if (!n || !n.trim()) return;
        await apiPost("/api/playlist/rename", { playlistId: pl.id, name: n.trim() });
        showToast("Плейлист переименован");
        await loadLibraryMeta();
        if (state.currentView.type === "playlist" && state.currentView.id === pl.id) renderPlaylist(document.getElementById("mainContent"), pl.id);
      },
    },
    {
      label: "Удалить плейлист",
      icon: SVG_TRASH,
      fn: async () => {
        if (!confirm(`Удалить плейлист «${pl.title}» из Звука?`)) return;
        await apiPost("/api/playlist/delete", { playlistId: pl.id });
        showToast("Плейлист удалён");
        await loadLibraryMeta();
        if (state.currentView.type === "playlist" && state.currentView.id === pl.id) navigate({ type: "home" });
      },
    },
  ];
  showMenuAt(menu, items, x, y);
}

function showMenuAt(menu, items, x, y) {
  menu.classList.remove("artist-picker-menu");
  menu.innerHTML = items
    .map((it, idx) => (it.sep ? `<div class="ctx-sep"></div>` : `<button class="ctx-item" data-ctxidx="${idx}">${it.icon ? it.icon + " " : ""}${esc(it.label)}</button>`))
    .join("");
  menu.classList.remove("hidden");

  const mw = 240, mh = items.length * 34;
  const left = Math.min(x, window.innerWidth - mw - 12);
  const top = Math.min(y, window.innerHeight - mh - 90);
  menu.style.left = `${Math.max(8, left)}px`;
  menu.style.top = `${Math.max(54, top)}px`;

  menu.querySelectorAll("[data-ctxidx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      menu.classList.add("hidden");
      items[Number(btn.dataset.ctxidx)].fn();
    });
  });
}

function openTrackContextMenu(x, y, tr, onRemove = null) {
  const menu = document.getElementById("ctxMenu");
  const items = [
    { label: tr.liked ? "♥ Убрать из Любимого" : "♡ Нравится", fn: () => toggleLike(tr.id, null) },
    ...(state.currentView.type === "likes"
      ? [{
          label: "↑ Поднять в самый верх Любимого",
          fn: async () => {
            showToast("Поднимаю трек наверх Любимого...");
            try {
              await apiPost("/api/likes/reorder", { prefixIds: [tr.id] });
              showToast(`«${tr.title}» теперь #1 в Любимом!`);
              renderLikes(document.getElementById("mainContent"));
            } catch (e) {
              showToast("Не удалось поднять трек");
            }
          },
        }]
      : []),
    {
      label: "ılı Трейлер трека (фрагмент)",
      fn: () => openTrailerPopup([tr], tr.title, tr.cover, () => { state.waveActive = false; state.waveLabel = tr.artists; playQueue([tr], 0); }),
    },
    { label: "◉ Волна по этому треку", fn: () => startTrackWave(tr.id, tr.title) },
    { label: "⬇ Скачать (FLAC / офлайн)", fn: () => downloadTrackAction(tr) },
    { sep: true },
    {
      label: "▶ Играть следующим",
      fn: () => {
        if (!state.queue.length) { playQueue([tr], 0); return; }
        state.queue.splice(state.queueIdx + 1, 0, tr);
        if (state.drawerOpen && state.drawerTab === "queue") renderDrawer();
        showToast(`Следующим: ${tr.title}`);
      },
    },
    {
      label: "≡ Добавить в конец очереди",
      fn: () => {
        if (!state.queue.length) { playQueue([tr], 0); return; }
        state.queue.push(tr);
        if (state.drawerOpen && state.drawerTab === "queue") renderDrawer();
        showToast(`В очереди: ${tr.title}`);
      },
    },
    { label: "Не нравится (скрыть)", icon: SVG_DISLIKE, fn: () => hideTrackAction(tr.id) },
    { label: "+ Добавить в плейлист...", fn: () => openAddToPlaylistModal([tr.id]) },
    { sep: true },
    {
      label: "♫ Показать текст песни",
      fn: () => openTrackLyricsPreview(tr),
    },
    {
      label: "ⓘ О треке и артисте",
      fn: () => {
        if (state.currentTrack && String(state.currentTrack.id) === String(tr.id)) {
          state.nowPlayingTab = "info"; state.nowPlayingPreferredTab = "info"; state.nowPlayingCentered = false;
          setNowPlayingOpen(true); renderNowPlaying();
        } else if (tr.artistIds && tr.artistIds[0]) {
          navigate({ type: "artist", id: tr.artistIds[0] });
        } else if (tr.releaseId) {
          navigate({ type: "release", id: tr.releaseId });
        } else {
          showToast("Информация доступна для текущего трека или на странице артиста");
        }
      },
    },
    ...(tr.artistIds && tr.artistIds[0] ? [{ label: `Перейти к артисту (${tr.artists.split(",")[0]})`, fn: () => navigate({ type: "artist", id: tr.artistIds[0] }) }] : []),
    ...(tr.releaseId ? [{ label: "Перейти к альбому", fn: () => navigate({ type: "release", id: tr.releaseId }) }] : []),
    { sep: true },
    {
      label: "Скопировать «Артист — Трек»",
      fn: () => {
        navigator.clipboard.writeText(`${tr.artists} — ${tr.title}`).catch(() => {});
        showToast("Скопировано в буфер обмена");
      },
    },
    { label: "Открыть на zvuk.com", fn: () => window.zvukApp.openExternal(`https://zvuk.com/track/${tr.id}`) },
  ];
  if (onRemove) {
    items.push({ sep: true }, { label: "✕ Удалить из плейлиста", fn: () => onRemove(tr.id) });
  }
  showMenuAt(menu, items, x, y);
}

document.addEventListener("click", (e) => {
  const m = document.getElementById("ctxMenu");
  if (m) m.classList.add("hidden");
  if (qsDrop && !e.target.closest(".titlebar-search")) qsDrop.classList.add("hidden");
  if (!e.target.closest(".synth-search-wrap")) {
    document.querySelectorAll(".synth-drop").forEach((d) => d.classList.add("hidden"));
  }
});

document.addEventListener("keydown", (e) => {
  if (e.code === "Escape") {
    document.querySelectorAll(".synth-drop").forEach((d) => d.classList.add("hidden"));
    if (qsDrop) qsDrop.classList.add("hidden");
    const lb = document.getElementById("imageLightboxModal");
    if (lb && !lb.classList.contains("hidden")) { lb.classList.add("hidden"); return; }
    const lpm = document.getElementById("lyricsPreviewModal");
    if (lpm && !lpm.classList.contains("hidden")) { lpm.classList.add("hidden"); return; }
    const wm = document.getElementById("welcomeModal");
    if (wm && !wm.classList.contains("hidden")) { dismissWelcomeModal(); return; }
  }
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (e.code === "Space") {
    e.preventDefault();
    togglePlayPause();
  } else if (e.code === "Escape") {
    const settingsModal = document.getElementById("settingsModal");
    if (settingsModal && !settingsModal.classList.contains("hidden")) {
      stopOllamaPolling();
      settingsModal.classList.add("hidden");
    } else if (state.nowPlayingOpen) {
      setNowPlayingOpen(false);
    } else if (state.selectedTrackIds.size) {
      clearSelection();
    }
  } else if (e.code === "ArrowRight" && audio.duration) {
    audio.currentTime = Math.min(audio.duration, audio.currentTime + 5);
    syncLyricsHighlight(true);
  } else if (e.code === "ArrowLeft" && audio.duration) {
    audio.currentTime = Math.max(0, audio.currentTime - 5);
    syncLyricsHighlight(true);
  } else if (e.code === "ArrowUp") {
    e.preventDefault();
    audio.volume = Math.min(1, +(audio.volume + 0.05).toFixed(2));
    volSlider.value = audio.volume;
    state.config.volume = audio.volume;
  } else if (e.code === "ArrowDown") {
    e.preventDefault();
    audio.volume = Math.max(0, +(audio.volume - 0.05).toFixed(2));
    volSlider.value = audio.volume;
    state.config.volume = audio.volume;
  } else if (e.code === "KeyL" && state.currentTrack) {
    toggleLike(state.currentTrack.id, document.getElementById("playerLikeBtn"));
  } else if (e.code === "KeyM") {
    document.getElementById("btnMute").click();
  } else if (e.code === "KeyF") {
    e.preventDefault();
    document.getElementById("globalSearch").focus();
  }
});

// Modals
document.getElementById("closeAddModal").addEventListener("click", () => document.getElementById("addModal").classList.add("hidden"));
document.getElementById("btnNewPlaylist").addEventListener("click", () => {
  document.getElementById("newPlaylistName").value = "";
  document.getElementById("createModal").classList.remove("hidden");
  document.getElementById("newPlaylistName").focus();
});
document.getElementById("closeCreateModal").addEventListener("click", () => document.getElementById("createModal").classList.add("hidden"));
document.getElementById("confirmCreatePlaylist").addEventListener("click", async () => {
  const name = document.getElementById("newPlaylistName").value.trim();
  if (!name) return;
  await apiPost("/api/playlist/create", { name });
  document.getElementById("createModal").classList.add("hidden");
  showToast(`Плейлист «${name}» создан`);
  await loadLibraryMeta();
  if (state.currentView.type === "home") renderHome(document.getElementById("mainContent"));
});

let modalTheme = "dark";
let modalQuality = "flac";
let modalAiProvider = "builtin";

let ollamaPollTimer = null;

function stopOllamaPolling() {
  if (ollamaPollTimer) { clearInterval(ollamaPollTimer); ollamaPollTimer = null; }
}

async function refreshOllamaManager() {
  const mgr = document.getElementById("ollamaManager");
  if (!mgr || modalAiProvider !== "ollama") return;
  try {
    const st = await apiGet("/api/ollama/status");
    const badge = document.getElementById("ollamaStatusBadge");
    const instBtn = document.getElementById("btnInstallOllama");
    const progWrap = document.getElementById("ollamaProgWrap");
    const listEl = document.getElementById("ollamaModelsList");

    if (st.installed) {
      badge.textContent = st.running ? "🟢 Встроенный ИИ-движок готов (без консолей)" : "🟡 Движок готов — скачай модель ниже";
      instBtn.classList.add("hidden");
    } else {
      badge.textContent = "⚪ Движок llama-cpp не установлен";
      instBtn.classList.add("hidden");
    }

    const pull = st.pull || {};
    if (pull.active) {
      progWrap.classList.remove("hidden");
      const sizeStr = pull.totalMb ? ` (${pull.completedMb} / ${pull.totalMb} МБ)` : "";
      document.getElementById("ollamaProgLabel").textContent = `${pull.model}: ${pull.status || "скачивание..."}${sizeStr}`;
      document.getElementById("ollamaProgPct").textContent = `${pull.percent || 0}%`;
      document.getElementById("ollamaProgFill").style.width = `${pull.percent || 0}%`;
      if (!ollamaPollTimer) ollamaPollTimer = setInterval(refreshOllamaManager, 800);
    } else {
      if (pull.error) {
        progWrap.classList.remove("hidden");
        document.getElementById("ollamaProgLabel").textContent = `Ошибка: ${pull.error}`;
        document.getElementById("ollamaProgPct").textContent = "";
      } else {
        progWrap.classList.add("hidden");
      }
      stopOllamaPolling();
      if (st.activeModel && document.getElementById("setLlmModel").value !== st.activeModel) {
        document.getElementById("setLlmModel").value = st.activeModel;
        state.config.localLlmModel = st.activeModel;
      }
    }

    const installedMap = new Map((st.models || []).map((m) => [m.name, m]));
    const activeName = document.getElementById("setLlmModel").value.trim() || st.activeModel || "";
    const rows = [];
    const seen = new Set();
    for (const rec of (st.recommended || [])) {
      seen.add(rec.name);
      const inst = installedMap.get(rec.name);
      rows.push({
        name: rec.name,
        title: rec.title || rec.name,
        size: inst ? `${(inst.sizeMb / 1024).toFixed(1)} ГБ` : rec.size,
        desc: rec.desc,
        featured: !!rec.featured,
        badge: rec.badge || "",
        installed: !!inst,
      });
    }
    for (const m of (st.models || [])) {
      if (!seen.has(m.name)) {
        rows.push({ name: m.name, title: m.name, size: `${(m.sizeMb / 1024).toFixed(1)} ГБ`, desc: "Установленная локальная модель", featured: false, badge: "", installed: true });
      }
    }

    listEl.innerHTML = rows
      .map((r) => {
        const isAct = r.installed && activeName === r.name;
        return `
        <div class="ollama-model-row ${isAct ? "active-model" : ""} ${r.featured ? "featured-model" : ""}">
          <div class="ollama-model-meta">
            ${r.badge ? `<div class="ollama-featured-badge">${esc(r.badge)}</div>` : ""}
            <div class="ollama-model-name">${esc(r.title)} <span style="font-weight:500;color:var(--text-dim);font-size:11.5px;">· ${esc(r.size)}</span></div>
            <div class="ollama-model-desc">${esc(r.desc)}</div>
          </div>
          <div class="ollama-model-btns">
            ${
              r.installed
                ? `${isAct ? `<span class="chip active" style="padding:4px 10px;font-size:11.5px;">✓ Активна</span>` : `<button type="button" class="secondary-btn" data-ol-use="${esc(r.name)}" style="padding:4px 10px;font-size:11.5px;">Выбрать</button>`}
                   <button type="button" class="secondary-btn danger-btn" data-ol-del="${esc(r.name)}" style="padding:4px 9px;font-size:11.5px;" title="Удалить модель с диска">✕</button>`
                : `<button type="button" class="primary-btn" data-ol-pull="${esc(r.name)}" ${pull.active || !st.installed ? "disabled" : ""} style="padding:5px 12px;font-size:11.5px;">⬇ Скачать</button>`
            }
          </div>
        </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-ol-pull]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const m = btn.dataset.olPull;
        await apiPost("/api/ollama/pull", { model: m });
        showToast(`Скачиваю ${m}...`);
        refreshOllamaManager();
      });
    });
    listEl.querySelectorAll("[data-ol-use]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const m = btn.dataset.olUse;
        document.getElementById("setLlmModel").value = m;
        state.config.localLlmModel = m;
        state.config.aiProvider = "ollama";
        await apiPost("/api/config", { aiProvider: "ollama", localLlmUrl: "http://127.0.0.1:11434", localLlmModel: m });
        showToast(`Активная нейросеть: ${m}`);
        refreshOllamaManager();
      });
    });
    listEl.querySelectorAll("[data-ol-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const m = btn.dataset.olDel;
        if (!confirm(`Удалить локальную модель ${m} с диска?`)) return;
        await apiPost("/api/ollama/delete", { model: m });
        if (document.getElementById("setLlmModel").value === m) document.getElementById("setLlmModel").value = "";
        showToast(`Модель ${m} удалена`);
        refreshOllamaManager();
      });
    });
  } catch (e) {}
}

function paintSettingsChips() {
  document.querySelectorAll("[data-set-theme]").forEach((b) => b.classList.toggle("active", b.dataset.setTheme === modalTheme));
  document.querySelectorAll("[data-set-qual]").forEach((b) => b.classList.toggle("active", b.dataset.setQual === modalQuality));
  document.querySelectorAll("[data-set-ai]").forEach((b) => b.classList.toggle("active", b.dataset.setAi === modalAiProvider));
  document.getElementById("aiExtraFields").style.display = modalAiProvider === "builtin" ? "none" : "flex";
  const bHint = document.getElementById("aiBuiltinHint");
  if (bHint) bHint.classList.toggle("hidden", modalAiProvider !== "builtin");
  document.getElementById("ollamaManager").style.display = modalAiProvider === "ollama" ? "flex" : "none";
  document.getElementById("aiUrlModelRow").style.display = modalAiProvider === "ollama" ? "none" : "flex";
  document.getElementById("setAiApiKey").style.display = (modalAiProvider === "gemini" || modalAiProvider === "openai") ? "" : "none";
  document.getElementById("setLlmUrl").style.display = modalAiProvider === "gemini" ? "none" : "";
  if (modalAiProvider === "ollama") refreshOllamaManager();
  else stopOllamaPolling();
}

async function openSettingsModal(focusAi = false) {
  document.getElementById("setToken").value = state.config.token || "";
  modalTheme = state.config.theme || "dark";
  modalQuality = state.config.quality || "flac";
  modalAiProvider = focusAi && (state.config.aiProvider || "builtin") === "builtin" ? "ollama" : (state.config.aiProvider || "builtin");
  document.getElementById("setDiscordRpc").checked = state.config.discordRpc !== false;
  const dcLyrEl = document.getElementById("setDiscordLyrics");
  if (dcLyrEl) dcLyrEl.checked = state.config.discordLyrics !== false;
  document.getElementById("setDiscordClientId").value = state.config.discordClientId || "";
  document.getElementById("setMinimizeTray").checked = state.config.minimizeToTray !== false;
  const autoContEl = document.getElementById("setAutoContinueWave");
  if (autoContEl) autoContEl.checked = state.config.autoContinueWave !== false;
  document.getElementById("setLlmUrl").value = state.config.localLlmUrl || "http://127.0.0.1:11434";
  document.getElementById("setLlmModel").value = state.config.localLlmModel || "";
  document.getElementById("setAiApiKey").value = state.config.aiApiKey || "";
  const aiSynEl = document.getElementById("setAiSynthesis");
  if (aiSynEl) aiSynEl.checked = state.config.aiSynthesis !== false;
  document.getElementById("aiTestResult").textContent = "";
  const cf = Number(state.config.crossfadeSec || 0);
  document.getElementById("setCrossfade").value = cf;
  document.getElementById("setCrossfadeVal").textContent = cf > 0 ? `${cf} сек` : "Выкл";
  document.getElementById("setGithubRepo").value = state.config.githubRepo || "";
  document.getElementById("setAutoDownloadUpd").checked = state.config.autoDownloadUpdates !== false;
  refreshUpdateUI();
  paintSettingsChips();
  const st = await window.zvukApp.getDiscordStatus().catch(() => ({ connected: false, message: "" }));
  updateDiscordIndicator(st);
  document.getElementById("settingsModal").classList.remove("hidden");
  if (focusAi) {
    const aiSec = document.getElementById("settingsAiSection");
    if (aiSec) setTimeout(() => aiSec.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
  }
}

function dismissWelcomeModal() {
  const wm = document.getElementById("welcomeModal");
  if (wm) wm.classList.add("hidden");
  state.config.welcomeSeen = true;
  try { localStorage.setItem("zvuk_welcome_seen", "1"); } catch (e) {}
  apiPost("/api/config", { welcomeSeen: true }).catch(() => {});
}

function maybeShowWelcomeModal() {
  if (state.config.welcomeSeen || localStorage.getItem("zvuk_welcome_seen") === "1") return;
  const wm = document.getElementById("welcomeModal");
  if (wm) wm.classList.remove("hidden");
}

document.getElementById("aiStatusPill").addEventListener("click", () => openSettingsModal(true));
document.getElementById("welcomeStartBtn").addEventListener("click", dismissWelcomeModal);
document.getElementById("welcomeSetupAiBtn").addEventListener("click", () => {
  dismissWelcomeModal();
  openSettingsModal(true);
});
document.getElementById("welcomeModal").addEventListener("click", (e) => {
  if (e.target.id === "welcomeModal") dismissWelcomeModal();
});
document.getElementById("closeLightboxBtn").addEventListener("click", () => document.getElementById("imageLightboxModal").classList.add("hidden"));
document.getElementById("closeLyricsPreview").addEventListener("click", () => document.getElementById("lyricsPreviewModal").classList.add("hidden"));
document.getElementById("lyricsPreviewModal").addEventListener("click", (e) => {
  if (e.target.id === "lyricsPreviewModal") document.getElementById("lyricsPreviewModal").classList.add("hidden");
});
document.getElementById("lpPlayBtn").addEventListener("click", () => {
  document.getElementById("lyricsPreviewModal").classList.add("hidden");
  if (previewLyricsTrack) {
    state.waveActive = false;
    state.waveLabel = previewLyricsTrack.artists || "Трек";
    playQueue([previewLyricsTrack], 0);
  }
});
document.getElementById("imageLightboxModal").addEventListener("click", (e) => {
  if (e.target.id === "imageLightboxModal") document.getElementById("imageLightboxModal").classList.add("hidden");
});
document.getElementById("lightboxCopyBtn").addEventListener("click", () => copyImageToClipboard(currentLightboxImg.url));
document.getElementById("lightboxSaveBtn").addEventListener("click", () => saveImageFile(currentLightboxImg.url, currentLightboxImg.title));
document.getElementById("lightboxImg").addEventListener("contextmenu", (e) => {
  e.preventDefault();
  openImageContextMenu(e.clientX, e.clientY, currentLightboxImg.url, currentLightboxImg.title);
});
document.getElementById("btnOpenRepoLink").addEventListener("click", () => {
  const repo = (state.config.githubRepo || "yukicxz/zvuk-desktop").trim().replace(/^https?:\/\/github\.com\//i, "").replace(/\/+$/, "") || "yukicxz/zvuk-desktop";
  window.zvukApp.openExternal(`https://github.com/${repo}`);
});

document.querySelectorAll("[data-set-theme]").forEach((b) => {
  b.addEventListener("click", () => {
    modalTheme = b.dataset.setTheme;
    state.config.theme = modalTheme;
    document.body.classList.toggle("theme-light", modalTheme === "light");
    paintSettingsChips();
    apiPost("/api/config", { theme: modalTheme }).catch(() => {});
  });
});
document.querySelectorAll("[data-set-qual]").forEach((b) => {
  b.addEventListener("click", () => { modalQuality = b.dataset.setQual; paintSettingsChips(); });
});
document.querySelectorAll("[data-set-ai]").forEach((b) => {
  b.addEventListener("click", () => { modalAiProvider = b.dataset.setAi; paintSettingsChips(); });
});

document.getElementById("btnSettings").addEventListener("click", () => openSettingsModal(false));
document.getElementById("btnInstallOllama").addEventListener("click", async () => {
  await apiPost("/api/ollama/install", {});
  showToast("Запущена установка Ollama...");
  refreshOllamaManager();
});
document.getElementById("btnTestAi").addEventListener("click", async () => {
  const out = document.getElementById("aiTestResult");
  out.textContent = "Проверяю...";
  try {
    await apiPost("/api/config", {
      aiProvider: modalAiProvider,
      localLlmUrl: document.getElementById("setLlmUrl").value.trim(),
      localLlmModel: document.getElementById("setLlmModel").value.trim(),
      aiApiKey: document.getElementById("setAiApiKey").value.trim(),
    });
    const res = await apiPost("/api/ai/test", {});
    out.textContent = res.ok ? `✓ ${res.reply}` : "Не отвечает (проверь URL/модель)";
  } catch (e) {
    out.textContent = "Ошибка подключения";
  }
});
document.getElementById("setCrossfade").addEventListener("input", (e) => {
  const v = Number(e.target.value);
  document.getElementById("setCrossfadeVal").textContent = v > 0 ? `${v} сек` : "Выкл";
});
document.getElementById("btnOpenDiscordDev").addEventListener("click", () => {
  window.zvukApp.openExternal("https://discord.com/developers/applications");
});
function closeSettingsModal() {
  stopOllamaPolling();
  document.getElementById("settingsModal").classList.add("hidden");
}
document.getElementById("closeSettingsModal").addEventListener("click", closeSettingsModal);
{
  const settingsBackdrop = document.getElementById("settingsModal");
  let settingsMouseDownOnBackdrop = false;
  settingsBackdrop.addEventListener("mousedown", (e) => {
    settingsMouseDownOnBackdrop = (e.target === settingsBackdrop);
  });
  settingsBackdrop.addEventListener("click", (e) => {
    if (e.target === settingsBackdrop && settingsMouseDownOnBackdrop) {
      closeSettingsModal();
    }
    settingsMouseDownOnBackdrop = false;
  });
}
document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
  const payload = {
    token: document.getElementById("setToken").value.trim(),
    theme: modalTheme,
    quality: modalQuality,
    discordRpc: document.getElementById("setDiscordRpc").checked,
    discordLyrics: document.getElementById("setDiscordLyrics") ? document.getElementById("setDiscordLyrics").checked : true,
    discordClientId: document.getElementById("setDiscordClientId").value.trim(),
    minimizeToTray: document.getElementById("setMinimizeTray").checked,
    autoContinueWave: document.getElementById("setAutoContinueWave") ? document.getElementById("setAutoContinueWave").checked : true,
    aiProvider: modalAiProvider,
    localLlmUrl: document.getElementById("setLlmUrl").value.trim(),
    localLlmModel: document.getElementById("setLlmModel").value.trim(),
    aiApiKey: document.getElementById("setAiApiKey").value.trim(),
    aiSynthesis: document.getElementById("setAiSynthesis") ? document.getElementById("setAiSynthesis").checked : true,
    crossfadeSec: Number(document.getElementById("setCrossfade").value || 0),
    githubRepo: document.getElementById("setGithubRepo").value.trim(),
    autoDownloadUpdates: document.getElementById("setAutoDownloadUpd").checked,
  };
  try {
    const res = await apiPost("/api/config", payload);
    state.config = res.config;
    updateAiStatusPill();
    window.zvukApp.updateAppSettings({
      discordRpc: payload.discordRpc,
      discordClientId: payload.discordClientId,
      minimizeToTray: payload.minimizeToTray,
    });
    document.getElementById("btnQuality").textContent = payload.quality.toUpperCase();
    closeSettingsModal();
    syncPresence();
    if (["home", "search", "artist", "profile"].includes(state.currentView.type)) {
      renderCurrentView(document.getElementById("mainContent")?.scrollTop || 0);
    }
    showToast("Настройки сохранены");
  } catch (e) {
    showToast("Ошибка: " + e.message);
  }
});

// Auto-Updater UI & Background Polling
let updatePollTimer = null;
let updateBannerDismissed = false;
let latestReleaseUrl = "";

function stopUpdatePolling() {
  if (updatePollTimer) { clearInterval(updatePollTimer); updatePollTimer = null; }
}

function paintUpdateState(st) {
  if (!st) return;
  latestReleaseUrl = st.releaseUrl || "";
  const verBadge = document.getElementById("appVersionBadge");
  if (verBadge && st.currentVersion) verBadge.textContent = `v${st.currentVersion}`;
  const repoInp = document.getElementById("setGithubRepo");
  if (repoInp && !repoInp.value && st.repo) repoInp.value = st.repo;

  const statusTxt = document.getElementById("updateStatusText");
  const dlBtn = document.getElementById("btnDownloadUpdate");
  const applyBtn = document.getElementById("btnApplyUpdate");
  const setProgWrap = document.getElementById("updSetProgWrap");
  const setProgLbl = document.getElementById("updSetProgLabel");
  const setProgPct = document.getElementById("updSetProgPct");
  const setProgFill = document.getElementById("updSetProgFill");

  const banner = document.getElementById("updateBanner");
  const bTitle = document.getElementById("updBannerTitle");
  const bSub = document.getElementById("updBannerSub");
  const bBarWrap = document.getElementById("updBannerBarWrap");
  const bBarFill = document.getElementById("updBannerBarFill");
  const bDl = document.getElementById("updBannerDownload");
  const bInst = document.getElementById("updBannerInstall");
  const bRel = document.getElementById("updBannerRelease");

  if (dlBtn) dlBtn.classList.toggle("hidden", st.state !== "available");
  if (applyBtn) applyBtn.classList.toggle("hidden", st.state !== "ready");
  if (setProgWrap) setProgWrap.classList.toggle("hidden", st.state !== "downloading");

  if (st.state === "not_configured") {
    if (statusTxt) statusTxt.textContent = "Укажи GitHub-репозиторий (owner/repo), чтобы проверять обновления";
  } else if (st.state === "checking") {
    if (statusTxt) statusTxt.textContent = "Проверяю новые релизы на GitHub...";
  } else if (st.state === "up_to_date") {
    if (statusTxt) statusTxt.textContent = st.error || `Установлена последняя версия (v${st.currentVersion})`;
  } else if (st.state === "available") {
    if (statusTxt) statusTxt.textContent = `Доступна новая версия v${st.latestVersion} (у тебя v${st.currentVersion})`;
  } else if (st.state === "downloading") {
    const sizeInfo = st.totalMb ? ` (${st.downloadedMb} / ${st.totalMb} МБ)` : st.downloadedMb ? ` (${st.downloadedMb} МБ)` : "";
    if (statusTxt) statusTxt.textContent = `Загружаю обновление v${st.latestVersion}${sizeInfo}...`;
    if (setProgLbl) setProgLbl.textContent = `Загрузка v${st.latestVersion}${sizeInfo}`;
    if (setProgPct) setProgPct.textContent = `${st.percent || 0}%`;
    if (setProgFill) setProgFill.style.width = `${st.percent || 0}%`;
  } else if (st.state === "ready") {
    if (statusTxt) statusTxt.textContent = `Обновление v${st.latestVersion} загружено и готово к установке!`;
  } else if (st.state === "error") {
    if (statusTxt) statusTxt.textContent = st.error || "Не удалось проверить обновления";
  }

  // Floating background banner (shown only when available / downloading / ready)
  const showBanner = !updateBannerDismissed && ["available", "downloading", "ready"].includes(st.state);
  if (banner) {
    banner.classList.toggle("hidden", !showBanner);
    if (showBanner) {
      bBarWrap.classList.toggle("hidden", st.state !== "downloading");
      bDl.classList.toggle("hidden", st.state !== "available");
      bInst.classList.toggle("hidden", st.state !== "ready");
      bRel.classList.toggle("hidden", !latestReleaseUrl);
      if (st.state === "available") {
        bTitle.textContent = `Доступно обновление v${st.latestVersion}`;
        bSub.textContent = st.releaseName || "Новая версия Звук Desktop готова к загрузке";
      } else if (st.state === "downloading") {
        bTitle.textContent = `Загрузка обновления v${st.latestVersion} · ${st.percent || 0}%`;
        bSub.textContent = st.totalMb ? `${st.downloadedMb} / ${st.totalMb} МБ` : "Идёт загрузка...";
        bBarFill.style.width = `${st.percent || 0}%`;
      } else if (st.state === "ready") {
        bTitle.textContent = `Обновление v${st.latestVersion} готово!`;
        bSub.textContent = "Нажми «Установить», чтобы обновиться (данные и модели сохранятся)";
      }
    }
  }

  if (st.state === "downloading") {
    if (!updatePollTimer) updatePollTimer = setInterval(refreshUpdateUI, 600);
  } else {
    stopUpdatePolling();
  }
}

async function refreshUpdateUI() {
  try {
    const st = await apiGet("/api/update/status");
    paintUpdateState(st);
  } catch (e) {}
}

async function runStartupUpdateCheck() {
  try {
    const ver = await window.zvukApp.getAppVersion();
    const verBadge = document.getElementById("appVersionBadge");
    if (verBadge && ver) verBadge.textContent = `v${ver}`;
    const autoDl = state.config.autoDownloadUpdates !== false;
    const st = await apiPost("/api/update/check", { autoDownload: autoDl });
    paintUpdateState(st);
  } catch (e) {}
}

async function triggerUpdateDownload() {
  updateBannerDismissed = false;
  const st = await apiPost("/api/update/download", {});
  paintUpdateState(st);
  if (!updatePollTimer) updatePollTimer = setInterval(refreshUpdateUI, 600);
}

async function triggerUpdateApply() {
  showToast("Устанавливаю обновление...");
  try {
    const res = await apiPost("/api/update/apply", {});
    if (res.action === "installer" && res.path) {
      showToast("Запускаю установщик обновления...");
      if (window.zvukApp.runInstaller) await window.zvukApp.runInstaller(res.path);
      else await window.zvukApp.openPath(res.path);
    } else if (res.action === "relaunch") {
      showToast("Обновление установлено! Перезапускаю...");
      setTimeout(() => window.zvukApp.relaunchApp(), 900);
    }
  } catch (e) {
    showToast("Ошибка установки: " + e.message);
  }
}

document.getElementById("btnCheckUpdate").addEventListener("click", async () => {
  updateBannerDismissed = false;
  const repo = document.getElementById("setGithubRepo").value.trim();
  const autoDl = document.getElementById("setAutoDownloadUpd").checked;
  document.getElementById("updateStatusText").textContent = "Проверяю обновления на GitHub...";
  try {
    const st = await apiPost("/api/update/check", { repo, autoDownload: autoDl });
    paintUpdateState(st);
    if (st.state === "up_to_date") showToast(`У тебя последняя версия v${st.currentVersion}`);
    else if (st.state === "available" || st.state === "downloading") showToast(`Найдено обновление v${st.latestVersion}!`);
  } catch (e) {
    document.getElementById("updateStatusText").textContent = "Ошибка проверки обновлений";
  }
});
document.getElementById("btnDownloadUpdate").addEventListener("click", triggerUpdateDownload);
document.getElementById("btnApplyUpdate").addEventListener("click", triggerUpdateApply);
document.getElementById("updBannerDownload").addEventListener("click", triggerUpdateDownload);
document.getElementById("updBannerInstall").addEventListener("click", triggerUpdateApply);
document.getElementById("updBannerRelease").addEventListener("click", () => {
  if (latestReleaseUrl) window.zvukApp.openExternal(latestReleaseUrl);
});
document.getElementById("updBannerClose").addEventListener("click", () => {
  updateBannerDismissed = true;
  document.getElementById("updateBanner").classList.add("hidden");
});

boot();
