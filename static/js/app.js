/**
 * Health Quest: What's the Matter? — Real-time Frontend Client
 */

const SESSION_KEY = "healthquest_session_v1";
const DICE_FACES = ["⚀", "⚁", "⚂", "⚃", "⚄", "⚅"];

// Map 24 tile indices to 7x7 grid perimeter (1-indexed [col, row])
const TILE_GRID_POS = [
  // Top row (0..6)
  [1, 1], [2, 1], [3, 1], [4, 1], [5, 1], [6, 1], [7, 1],
  // Right col (7..12)
  [7, 2], [7, 3], [7, 4], [7, 5], [7, 6], [7, 7],
  // Bottom row (13..18)
  [6, 7], [5, 7], [4, 7], [3, 7], [2, 7], [1, 7],
  // Left col (19..23)
  [1, 6], [1, 5], [1, 4], [1, 3], [1, 2],
];

const app = {
  meta: null,
  ws: null,
  state: null,
  session: null, // { code, player_id, token }
  selectedCreateAvatar: "dr_mint",
  selectedJoinAvatar: "cat_medic",
  renderedBoard: false,
  lastQuestionKey: null,
  lastFeedbackKey: null,
  lastTargetKey: null,
  lastQuarantineKey: null,
  scrambleSelected: [], // array of { idx, word }
  reconnectTimer: null,
};

// ==================== UTILITIES ====================
const $ = (id) => document.getElementById(id);

function showToast(msg, type = "info") {
  const container = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s";
    setTimeout(() => el.remove(), 260);
  }, 3200);
}

function formatClock(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function switchView(viewId) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  $(viewId).classList.add("active");
}

function saveSession(session) {
  app.session = session;
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

function clearSession() {
  app.session = null;
  localStorage.removeItem(SESSION_KEY);
}

function loadSavedSession() {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function spawnReaction(playerName, emoji) {
  const layer = $("reaction-layer");
  const el = document.createElement("div");
  el.className = "float-reaction";
  el.style.left = `${15 + Math.random() * 70}%`;
  el.textContent = `${emoji} ${playerName}`;
  layer.appendChild(el);
  setTimeout(() => el.remove(), 2400);
}

function triggerResultFX(isSuccess, delta = 0) {
  const flash = $("fx-flash");
  const burst = $("fx-burst");
  if (flash) {
    flash.className = "fx-flash";
    void flash.offsetWidth; // restart animation
    flash.classList.add(isSuccess ? "fx-correct" : "fx-wrong");
  }
  if (!burst) return;

  // Floating score popup (+30 / -15)
  if (delta !== 0) {
    const pop = document.createElement("div");
    pop.className = `fx-score-pop ${delta > 0 ? "pos" : "neg"}`;
    pop.textContent = delta > 0 ? `+${delta} ✨` : `${delta}`;
    burst.appendChild(pop);
    setTimeout(() => pop.remove(), 1300);
  }

  // Celebratory confetti/star burst for correct answers, warning X burst for wrong
  const symbols = isSuccess
    ? ["✨", "⭐", "🎉", "💚", "🌟", "🩺"]
    : ["❌", "💥", "😣"];
  const count = isSuccess ? 14 : 6;
  for (let i = 0; i < count; i++) {
    const p = document.createElement("span");
    p.className = "fx-particle";
    p.textContent = symbols[i % symbols.length];
    const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.4;
    const dist = 70 + Math.random() * 115;
    p.style.setProperty("--dx", `${Math.round(Math.cos(angle) * dist)}px`);
    p.style.setProperty("--dy", `${Math.round(Math.sin(angle) * dist - 20)}px`);
    p.style.setProperty("--rot", `${Math.round((Math.random() - 0.5) * 280)}deg`);
    burst.appendChild(p);
    setTimeout(() => p.remove(), 1100);
  }
}

function openMobileDrawer(drawerId) {
  closeMobileDrawers();
  const el = $(drawerId);
  if (!el) return;
  el.classList.add("open");
  $("drawer-backdrop")?.classList.remove("hidden");
  $("nav-btn-rank")?.classList.toggle("active", drawerId === "drawer-leaderboard");
  $("nav-btn-log")?.classList.toggle("active", drawerId === "drawer-log");
}

function closeMobileDrawers() {
  document.querySelectorAll(".mobile-drawer").forEach((d) => d.classList.remove("open"));
  $("drawer-backdrop")?.classList.add("hidden");
  document.querySelectorAll(".mnav-btn").forEach((b) => b.classList.remove("active"));
}

function syncAudioUI() {
  const sfxOn = window.soundManager.sfxEnabled;
  const ttsOn = window.soundManager.ttsEnabled;
  $("btn-toggle-sfx").classList.toggle("muted", !sfxOn);
  $("btn-toggle-sfx").textContent = sfxOn ? "🔊" : "🔇";
  $("btn-toggle-tts").classList.toggle("muted", !ttsOn);
  if ($("opt-toggle-sfx")) {
    $("opt-toggle-sfx").textContent = sfxOn ? "🔊 เสียงเอฟเฟกต์: เปิด" : "🔇 เสียงเอฟเฟกต์: ปิด";
  }
  if ($("opt-toggle-tts")) {
    $("opt-toggle-tts").textContent = ttsOn ? "🗣️ เสียงอ่านภาษาอังกฤษ: เปิด" : "🔇 เสียงอ่านภาษาอังกฤษ: ปิด";
  }
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ==================== INITIALIZATION ====================
async function init() {
  try {
    const res = await fetch("/api/meta");
    app.meta = await res.json();
  } catch (err) {
    showToast("ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้", "error");
    return;
  }

  renderAvatarPicker("create-avatars", app.selectedCreateAvatar, (id) => {
    app.selectedCreateAvatar = id;
  });
  renderAvatarPicker("join-avatars", app.selectedJoinAvatar, (id) => {
    app.selectedJoinAvatar = id;
  });
  renderVocabGuide();

  // Classroom LAN tip (local only) vs online production origin (Railway)
  const isLocal = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
  const port = window.location.port ? `:${window.location.port}` : "";
  if (isLocal && app.meta.lan_ip && app.meta.lan_ip !== "127.0.0.1") {
    $("lan-tip").textContent = `📡 เล่นผ่าน Wi-Fi ห้องเรียนได้ที่: http://${app.meta.lan_ip}${port}`;
  } else if (!isLocal) {
    $("lan-tip").textContent = `🌐 ออนไลน์พร้อมเล่น Real-time: ${window.location.origin}`;
  }

  // Prefill room code from ?room=XXXX
  const params = new URLSearchParams(window.location.search);
  const urlRoom = params.get("room");
  if (urlRoom) {
    $("join-code").value = urlRoom.toUpperCase();
    $("join-name").focus();
  }

  // Offer reconnect if previous session exists
  const saved = loadSavedSession();
  if (saved && saved.code && saved.token) {
    $("reconnect-code").textContent = saved.code;
    $("reconnect-banner").classList.remove("hidden");
  }

  bindEvents();
}

function renderAvatarPicker(containerId, selectedId, onSelect) {
  const container = $(containerId);
  if (!container || !app.meta) return;
  container.innerHTML = "";
  app.meta.avatars.forEach((av) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `avatar-opt ${av.id === selectedId ? "selected" : ""}`;
    btn.innerHTML = `<span class="av-emoji">${av.emoji}</span><span class="av-name">${escapeHtml(av.name)}</span>`;
    btn.addEventListener("click", () => {
      container.querySelectorAll(".avatar-opt").forEach((b) => b.classList.remove("selected"));
      btn.classList.add("selected");
      onSelect(av.id);
    });
    container.appendChild(btn);
  });
}

function renderVocabGuide() {
  const grid = $("guide-vocab-grid");
  if (!grid || !app.meta) return;
  grid.innerHTML = "";
  app.meta.vocab_reference.forEach((item) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "vocab-card";
    card.innerHTML = `
      <div class="v-top"><span>${item.emoji} ${escapeHtml(item.word)}</span><span>🔊</span></div>
      <div class="v-thai">${escapeHtml(item.thai)}</div>
      <div class="v-pat">${escapeHtml(item.pattern)}</div>
    `;
    card.addEventListener("click", () => {
      window.soundManager.speak(item.word, true);
    });
    grid.appendChild(card);
  });
}

// ==================== EVENT BINDINGS ====================
function bindEvents() {
  // Home Modals & Mobile Tabs
  $("btn-open-guide").addEventListener("click", () => $("modal-guide").classList.remove("hidden"));
  $("btn-game-guide").addEventListener("click", () => $("modal-guide").classList.remove("hidden"));
  $("btn-close-guide").addEventListener("click", () => $("modal-guide").classList.add("hidden"));
  $("btn-open-rules").addEventListener("click", () => $("modal-rules").classList.remove("hidden"));
  $("btn-close-rules").addEventListener("click", () => $("modal-rules").classList.add("hidden"));

  document.querySelectorAll("[data-home-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.homeTab;
      document.querySelectorAll("[data-home-tab]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      $("home-grid").classList.toggle("show-join", target === "join");
      $("home-grid").classList.toggle("show-create", target === "create");
      window.soundManager.play("click");
    });
  });

  // Mobile Bottom Nav, Drawers & Options Modal
  $("nav-btn-rank").addEventListener("click", () => {
    const isOpen = $("drawer-leaderboard").classList.contains("open");
    if (isOpen) closeMobileDrawers();
    else openMobileDrawer("drawer-leaderboard");
  });
  $("nav-btn-log").addEventListener("click", () => {
    const isOpen = $("drawer-log").classList.contains("open");
    if (isOpen) closeMobileDrawers();
    else openMobileDrawer("drawer-log");
  });
  $("nav-btn-guide").addEventListener("click", () => {
    closeMobileDrawers();
    $("modal-guide").classList.remove("hidden");
  });
  const openOptionsModal = () => {
    closeMobileDrawers();
    syncAudioUI();
    $("modal-options").classList.remove("hidden");
  };
  $("nav-btn-options").addEventListener("click", openOptionsModal);
  $("btn-mobile-options").addEventListener("click", openOptionsModal);
  $("btn-close-options").addEventListener("click", () => $("modal-options").classList.add("hidden"));
  $("drawer-backdrop").addEventListener("click", closeMobileDrawers);
  document.querySelectorAll("[data-close-drawer]").forEach((btn) => {
    btn.addEventListener("click", closeMobileDrawers);
  });

  $("opt-toggle-sfx").addEventListener("click", () => {
    window.soundManager.sfxEnabled = !window.soundManager.sfxEnabled;
    syncAudioUI();
    if (window.soundManager.sfxEnabled) window.soundManager.play("click");
  });
  $("opt-toggle-tts").addEventListener("click", () => {
    window.soundManager.ttsEnabled = !window.soundManager.ttsEnabled;
    syncAudioUI();
  });
  $("opt-open-rules").addEventListener("click", () => {
    $("modal-options").classList.add("hidden");
    $("modal-rules").classList.remove("hidden");
  });
  $("opt-open-guide").addEventListener("click", () => {
    $("modal-options").classList.add("hidden");
    $("modal-guide").classList.remove("hidden");
  });
  $("opt-host-pause").addEventListener("click", () => {
    $("modal-options").classList.add("hidden");
    sendAction({ action: "toggle_pause" });
  });
  $("opt-host-end").addEventListener("click", () => {
    $("modal-options").classList.add("hidden");
    if (confirm("ต้องการจบเกมและสรุปผลคะแนนตอนนี้เลยหรือไม่?")) {
      sendAction({ action: "end_game" });
    }
  });

  $("btn-mobile-react-toggle").addEventListener("click", () => {
    $("mobile-react-tray").classList.toggle("hidden");
  });

  // Reconnect
  $("btn-reconnect").addEventListener("click", async () => {
    const saved = loadSavedSession();
    if (!saved) return;
    try {
      const res = await fetch("/api/rooms/join", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: saved.code, name: "Reconnect", token: saved.token }),
      });
      if (!res.ok) {
        const err = await res.json();
        clearSession();
        $("reconnect-banner").classList.add("hidden");
        showToast(err.detail || "ห้องเดิมสิ้นสุดไปแล้ว", "error");
        return;
      }
      const data = await res.json();
      saveSession({ code: data.code, player_id: data.player_id, token: data.token });
      connectWebSocket();
    } catch {
      showToast("เชื่อมต่อห้องเดิมไม่สำเร็จ", "error");
    }
  });

  $("btn-clear-session").addEventListener("click", () => {
    clearSession();
    $("reconnect-banner").classList.add("hidden");
  });

  // Create Room
  $("form-create").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("create-name").value.trim();
    const duration_minutes = Number($("create-duration").value || 30);
    const host_as_spectator = $("create-spectator").checked;
    if (!name) return;

    try {
      const res = await fetch("/api/rooms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          avatar_id: app.selectedCreateAvatar,
          duration_minutes,
          host_as_spectator,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.detail || "สร้างห้องไม่สำเร็จ", "error");
        return;
      }
      saveSession({ code: data.code, player_id: data.player_id, token: data.token });
      connectWebSocket();
    } catch {
      showToast("เกิดข้อผิดพลาดในการสร้างห้อง", "error");
    }
  });

  // Join Room
  $("form-join").addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = $("join-code").value.trim().toUpperCase();
    const name = $("join-name").value.trim();
    if (!code || !name) return;

    try {
      const res = await fetch("/api/rooms/join", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code,
          name,
          avatar_id: app.selectedJoinAvatar,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.detail || "เข้าร่วมห้องไม่สำเร็จ", "error");
        return;
      }
      saveSession({ code: data.code, player_id: data.player_id, token: data.token });
      connectWebSocket();
    } catch {
      showToast("ไม่สามารถเชื่อมต่อห้องได้", "error");
    }
  });

  // Lobby Controls
  $("btn-leave-lobby").addEventListener("click", () => {
    disconnectAndGoHome();
  });

  $("btn-copy-code").addEventListener("click", () => {
    if (!app.state) return;
    navigator.clipboard?.writeText(app.state.code);
    showToast(`คัดลอกรหัสห้อง ${app.state.code} แล้ว`, "success");
  });

  $("btn-copy-link").addEventListener("click", () => {
    if (!app.state) return;
    const url = buildJoinUrl(app.state.code);
    navigator.clipboard?.writeText(url);
    showToast("คัดลอกลิงก์เชิญเพื่อนแล้ว!", "success");
  });

  $("lobby-duration").addEventListener("change", (e) => {
    sendAction({ action: "update_settings", duration_minutes: Number(e.target.value) });
  });

  $("btn-start-game").addEventListener("click", () => {
    sendAction({ action: "start_game" });
  });

  // Game HUD Controls
  $("btn-toggle-sfx").addEventListener("click", () => {
    window.soundManager.sfxEnabled = !window.soundManager.sfxEnabled;
    syncAudioUI();
    if (window.soundManager.sfxEnabled) window.soundManager.play("click");
  });

  $("btn-toggle-tts").addEventListener("click", () => {
    window.soundManager.ttsEnabled = !window.soundManager.ttsEnabled;
    syncAudioUI();
  });

  $("btn-pause-game").addEventListener("click", () => {
    sendAction({ action: "toggle_pause" });
  });

  $("btn-end-game").addEventListener("click", () => {
    if (confirm("ต้องการจบเกมและสรุปผลคะแนนตอนนี้เลยหรือไม่?")) {
      sendAction({ action: "end_game" });
    }
  });

  // Dice Roll (Desktop + Mobile thumb button)
  const triggerRoll = () => {
    $("btn-roll-dice").disabled = true;
    $("btn-roll-dice-mobile").disabled = true;
    $("dice-box").classList.add("rolling");
    sendAction({ action: "roll_dice" });
  };
  $("btn-roll-dice").addEventListener("click", triggerRoll);
  $("btn-roll-dice-mobile").addEventListener("click", triggerRoll);

  // Reactions
  document.querySelectorAll(".react-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      window.soundManager.play("click");
      sendAction({ action: "reaction", emoji: btn.dataset.emoji });
      $("mobile-react-tray")?.classList.add("hidden");
    });
  });

  // Quarantine choices
  document.querySelectorAll("[data-qchoice]").forEach((btn) => {
    btn.addEventListener("click", () => {
      sendAction({ action: "quarantine_choice", choice: btn.dataset.qchoice });
    });
  });

  // Scramble buttons
  $("btn-scramble-clear").addEventListener("click", () => {
    app.scrambleSelected = [];
    renderScrambleUI();
  });

  $("btn-scramble-submit").addEventListener("click", () => {
    const sentence = app.scrambleSelected.map((x) => x.word).join(" ");
    if (!sentence) {
      showToast("กรุณาแตะเลือกคำเพื่อเรียงประโยคก่อนส่ง", "error");
      return;
    }
    sendAction({ action: "submit_answer", answer: sentence });
  });

  // Feedback continue
  $("btn-fb-continue").addEventListener("click", () => {
    sendAction({ action: "continue_feedback" });
  });

  // Summary Controls
  $("btn-play-again").addEventListener("click", () => {
    sendAction({ action: "play_again" });
  });

  $("btn-summary-home").addEventListener("click", () => {
    disconnectAndGoHome();
  });
}

function buildJoinUrl(code) {
  const host =
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1") &&
    app.meta?.lan_ip &&
    app.meta.lan_ip !== "127.0.0.1"
      ? `${app.meta.lan_ip}${window.location.port ? `:${window.location.port}` : ""}`
      : window.location.host;
  return `${window.location.protocol}//${host}/?room=${code}`;
}

// ==================== WEBSOCKET ====================
function connectWebSocket() {
  if (!app.session) return;
  if (app.ws) {
    try { app.ws.close(); } catch {}
  }

  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${window.location.host}/ws/${app.session.code}/${app.session.player_id}?token=${encodeURIComponent(app.session.token)}`;
  const ws = new WebSocket(url);
  app.ws = ws;

  ws.onopen = () => {
    if (app.reconnectTimer) {
      clearTimeout(app.reconnectTimer);
      app.reconnectTimer = null;
    }
    if (app.pingTimer) clearInterval(app.pingTimer);
    // Keepalive heartbeat every 20s so cloud proxies (Railway) don't drop idle lobby sockets
    app.pingTimer = setInterval(() => {
      if (app.ws && app.ws.readyState === WebSocket.OPEN) {
        app.ws.send(JSON.stringify({ action: "ping" }));
      }
    }, 20000);
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "error") {
      showToast(msg.message, "error");
      return;
    }
    if (msg.type === "state") {
      app.state = msg.state;
      handleServerEvents(msg.events || []);
      renderApp();
    }
  };

  ws.onclose = (ev) => {
    if (app.pingTimer) {
      clearInterval(app.pingTimer);
      app.pingTimer = null;
    }
    if (ev.code === 4001 || ev.code === 4002) {
      clearSession();
      showToast(ev.code === 4002 ? "คุณถูกนำออกจากห้อง" : "เซสชันห้องหมดอายุแล้ว", "error");
      switchView("view-home");
      return;
    }
    // Auto-reconnect if still in active session
    if (app.session && !app.reconnectTimer) {
      app.reconnectTimer = setTimeout(() => {
        app.reconnectTimer = null;
        if (app.session) connectWebSocket();
      }, 1800);
    }
  };
}

function sendAction(payload) {
  if (app.ws && app.ws.readyState === WebSocket.OPEN) {
    app.ws.send(JSON.stringify(payload));
  }
}

function disconnectAndGoHome() {
  clearSession();
  if (app.ws) {
    try { app.ws.close(); } catch {}
    app.ws = null;
  }
  app.state = null;
  $("reconnect-banner").classList.add("hidden");
  switchView("view-home");
}

function handleServerEvents(events) {
  events.forEach((ev) => {
    if (ev.type === "sound") {
      window.soundManager.play(ev.sound);
    } else if (ev.type === "dice_rolled") {
      animateDiceRoll(ev.dice);
    } else if (ev.type === "fever_started") {
      showToast("🔥 FEVER TIME! คะแนน + และ - คูณ 2 เท่าทุกช่อง!", "error");
    } else if (ev.type === "reaction") {
      spawnReaction(ev.player_name, ev.emoji);
    }
  });
}

function animateDiceRoll(finalVal) {
  const box = $("dice-box");
  const face = $("dice-face");
  if (!box || !face) return;
  box.classList.add("rolling");
  let ticks = 0;
  const iv = setInterval(() => {
    face.textContent = DICE_FACES[Math.floor(Math.random() * 6)];
    ticks += 1;
    if (ticks >= 7) {
      clearInterval(iv);
      box.classList.remove("rolling");
      face.textContent = DICE_FACES[Math.max(0, Math.min(5, finalVal - 1))];
    }
  }, 60);
}

// ==================== MASTER RENDER ====================
function renderApp() {
  const st = app.state;
  if (!st) return;

  if (st.phase === "lobby") {
    hideAllGameplayModals();
    switchView("view-lobby");
    renderLobby(st);
  } else if (st.phase === "finished") {
    hideAllGameplayModals();
    switchView("view-summary");
    renderSummary(st);
  } else {
    switchView("view-game");
    renderGameArena(st);
  }
}

function hideAllGameplayModals() {
  $("modal-question").classList.add("hidden");
  $("modal-quarantine").classList.add("hidden");
  $("modal-target").classList.add("hidden");
  $("modal-feedback").classList.add("hidden");
}

// ==================== LOBBY RENDER ====================
function renderLobby(st) {
  const isHost = st.viewer_id === st.host_id;
  $("lobby-room-code").textContent = st.code;
  $("lobby-lan-url").textContent = `ลิงก์เข้าห้อง: ${buildJoinUrl(st.code)}`;
  $("lobby-player-count").textContent = String(st.players.length);

  const specBadge = $("lobby-spectator-badge");
  if (st.spectators.length > 0) {
    specBadge.textContent = `👁️ ผู้ควบคุม/ผู้ชม: ${st.spectators.map((s) => s.name).join(", ")}`;
    specBadge.classList.remove("hidden");
  } else {
    specBadge.classList.add("hidden");
  }

  $("host-lobby-controls").classList.toggle("hidden", !isHost);
  $("guest-lobby-wait").classList.toggle("hidden", isHost);
  if (isHost) {
    $("lobby-duration").value = String(Math.round(st.duration_seconds / 60));
    $("btn-start-game").disabled = st.players.length < 1;
  }

  // Player slots (6 slots)
  const list = $("lobby-player-list");
  list.innerHTML = "";
  for (let i = 0; i < st.max_players; i++) {
    const p = st.players[i];
    const slot = document.createElement("div");
    if (p) {
      slot.className = "player-slot";
      const meTag = p.id === st.viewer_id ? " (คุณ)" : "";
      const hostTag = p.is_host ? " 👑" : "";
      const kickBtn =
        isHost && !p.is_host
          ? `<button class="btn btn-ghost btn-xs" data-kick="${p.id}" title="นำออกจากห้อง">✕</button>`
          : "";
      slot.innerHTML = `
        <div class="player-slot-left">
          <div class="slot-avatar" style="background:${p.avatar_color}">${p.avatar_emoji}</div>
          <div>
            <div class="slot-name">${escapeHtml(p.name)}${meTag}${hostTag}</div>
            <div class="slot-meta">${p.connected ? "🟢 พร้อมเล่น" : "⚪ ออฟไลน์"}</div>
          </div>
        </div>
        ${kickBtn}
      `;
      slot.querySelector("[data-kick]")?.addEventListener("click", () => {
        sendAction({ action: "kick_player", target_id: p.id });
      });
    } else {
      slot.className = "player-slot empty";
      slot.textContent = `ว่าง — ผู้เล่นคนที่ ${i + 1}`;
    }
    list.appendChild(slot);
  }

  // Avatar switcher for active player in lobby
  const me = st.players.find((p) => p.id === st.viewer_id);
  $("lobby-my-avatar-wrap").classList.toggle("hidden", !me);
  if (me) {
    renderAvatarPicker("lobby-avatars", me.avatar_id, (avId) => {
      sendAction({ action: "change_avatar", avatar_id: avId });
    });
  }
}

// ==================== GAME ARENA RENDER ====================
function ensureBoardBuilt(tiles) {
  if (app.renderedBoard) return;
  const board = $("game-board");
  tiles.forEach((tile) => {
    const [col, row] = TILE_GRID_POS[tile.index];
    const el = document.createElement("div");
    el.className = `tile tile-${tile.type}`;
    el.id = `tile-${tile.index}`;
    el.style.gridColumn = String(col);
    el.style.gridRow = String(row);
    el.innerHTML = `
      <span class="tile-num">${tile.index + 1}</span>
      <div class="tile-icon">${tile.icon}</div>
      <div class="tile-name">${escapeHtml(tile.name)}</div>
      <div class="tile-sub">${escapeHtml(tile.subtitle)}</div>
      <div class="tile-tokens" id="tile-tokens-${tile.index}"></div>
    `;
    el.addEventListener("click", () => {
      showToast(`ช่อง ${tile.index + 1}: ${tile.icon} ${tile.name} (${tile.subtitle})`);
    });
    board.appendChild(el);
  });
  app.renderedBoard = true;
}

function renderGameArena(st) {
  ensureBoardBuilt(st.board_tiles);

  const isHost = st.viewer_id === st.host_id;
  const currentPlayer = st.players.find((p) => p.id === st.current_player_id);
  const myPlayer = st.players.find((p) => p.id === st.viewer_id);
  const isMyTurn = st.viewer_id === st.current_player_id;

  // HUD
  $("hud-room-code").textContent = `ห้อง ${st.code}`;
  $("hud-round").textContent = `รอบที่ ${st.round_number}`;
  $("hud-clock").textContent = formatClock(st.remaining_seconds);
  $("hud-timer-box").classList.toggle("fever", st.fever_time);
  $("hud-fever-tag").classList.toggle("hidden", !st.fever_time);
  $("hud-paused-tag").classList.toggle("hidden", !st.paused);

  $("btn-pause-game").classList.toggle("hidden", !isHost);
  $("btn-end-game").classList.toggle("hidden", !isHost);
  $("opt-host-divider").classList.toggle("hidden", !isHost);
  $("opt-host-pause").classList.toggle("hidden", !isHost);
  $("opt-host-end").classList.toggle("hidden", !isHost);
  if (isHost) {
    $("btn-pause-game").textContent = st.paused ? "▶️ เล่นต่อ" : "⏸️ พัก";
    $("opt-host-pause").textContent = st.paused ? "▶️ เล่นเกมต่อ" : "⏸️ พักเกมชั่วคราว";
  }

  if (myPlayer) {
    const scoreStr = `${myPlayer.score >= 0 ? "+" : ""}${myPlayer.score}`;
    const myRank = st.leaderboard.findIndex((p) => p.id === myPlayer.id) + 1;
    $("my-score-pill").classList.remove("hidden");
    $("my-score-pill").textContent = `คะแนนคุณ: ${scoreStr}`;
    $("mobile-my-summary").textContent = `${myPlayer.avatar_emoji} อันดับ #${myRank} • คะแนน ${scoreStr}`;
    $("nav-rank-label").textContent = `อันดับ #${myRank}`;
  } else {
    $("my-score-pill").classList.add("hidden");
    $("mobile-my-summary").textContent = "👁️ โหมดครูผู้ชม";
    $("nav-rank-label").textContent = "อันดับ";
  }

  // Board tokens & active highlight
  for (let i = 0; i < st.board_tiles.length; i++) {
    const slot = $(`tile-tokens-${i}`);
    if (slot) slot.innerHTML = "";
    $(`tile-${i}`)?.classList.remove("active-tile");
  }

  st.players.forEach((p) => {
    const slot = $(`tile-tokens-${p.position}`);
    if (!slot) return;
    const tok = document.createElement("span");
    tok.className = `token ${p.id === st.current_player_id ? "is-turn" : ""}`;
    tok.style.background = p.avatar_color;
    tok.title = `${p.name} (${p.score} คะแนน)`;
    tok.textContent = p.avatar_emoji;
    slot.appendChild(tok);
    if (p.id === st.current_player_id) {
      $(`tile-${p.position}`)?.classList.add("active-tile");
    }
  });

  // Center Hub
  if (currentPlayer) {
    $("turn-avatar").textContent = currentPlayer.avatar_emoji;
    $("turn-avatar").style.background = currentPlayer.avatar_color;
    $("turn-name").textContent = `${currentPlayer.name}${isMyTurn ? " (ตาคุณ!)" : ""}`;

    const buffRow = $("turn-status-badges");
    buffRow.innerHTML = "";
    if (st.fever_time) buffRow.innerHTML += `<span class="pill pill-danger">🔥 Fever x2</span>`;
    if (currentPlayer.double_next) buffRow.innerHTML += `<span class="pill pill-warning">⚡ Double x2</span>`;
    if (currentPlayer.shield > 0) buffRow.innerHTML += `<span class="pill pill-purple">🛡️ โล่ x${currentPlayer.shield}</span>`;
    if (currentPlayer.quarantined) buffRow.innerHTML += `<span class="pill pill-danger">🏥 พักฟื้น</span>`;
  }

  $("phase-timer-text").textContent = `${st.phase_timer}s`;
  if (st.last_dice && !$("dice-box").classList.contains("rolling")) {
    $("dice-face").textContent = DICE_FACES[st.last_dice - 1] || "🎲";
  }

  const canRoll = isMyTurn && st.phase === "rolling" && !st.paused;
  $("btn-roll-dice").disabled = !canRoll;
  $("btn-roll-dice-mobile").disabled = !canRoll;
  if (st.paused) {
    $("turn-hint").textContent = "⏸️ ครูพักเกมชั่วคราว...";
    $("btn-roll-dice-mobile").textContent = "⏸️ ครูพักเกมชั่วคราว";
  } else if (canRoll) {
    $("turn-hint").textContent = "🎯 ถึงตาคุณแล้ว! ทอยลูกเต๋าเลย";
    $("btn-roll-dice-mobile").textContent = "🎲 ถึงตาคุณแล้ว — กดทอยลูกเต๋า!";
  } else if (currentPlayer) {
    const phaseLabel = {
      rolling: `กำลังรอ ${currentPlayer.name} ทอยลูกเต๋า...`,
      question: `${currentPlayer.name} กำลังตอบคำถาม...`,
      duel: "🚨 Emergency Duel กำลังดวลกันทั้งห้อง!",
      pharmacy_target: `${currentPlayer.name} กำลังเลือกเป้าหมายการ์ด...`,
      quarantine_choice: `${currentPlayer.name} กำลังเลือกวิธีออกจากห้องพักฟื้น...`,
      feedback: "กำลังแสดงผลลัพธ์...",
    };
    $("turn-hint").textContent = phaseLabel[st.phase] || "";
    $("btn-roll-dice-mobile").textContent = `⏳ รอตาของ ${currentPlayer.name}`;
  }

  // Leaderboard
  const lb = $("leaderboard-list");
  lb.innerHTML = "";
  const medals = ["🥇", "🥈", "🥉"];
  st.leaderboard.forEach((p, idx) => {
    const item = document.createElement("div");
    item.className = `lb-item ${p.id === st.current_player_id ? "is-current" : ""} ${p.id === st.viewer_id ? "is-me" : ""}`;
    const badges = [];
    if (p.shield > 0) badges.push(`🛡️x${p.shield}`);
    if (p.double_next) badges.push("⚡x2");
    if (p.quarantined) badges.push("🏥");
    if (p.streak >= 2) badges.push(`🔥${p.streak}`);
    if (!p.connected) badges.push("⚪หลุด");

    const scoreClass = p.score > 0 ? "pos" : p.score < 0 ? "neg" : "";
    const scoreText = p.score > 0 ? `+${p.score}` : String(p.score);
    item.innerHTML = `
      <div class="lb-left">
        <span class="lb-rank">${medals[idx] || idx + 1}</span>
        <span class="lb-avatar" style="background:${p.avatar_color}">${p.avatar_emoji}</span>
        <div class="lb-info">
          <div class="lb-name">${escapeHtml(p.name)}${p.id === st.viewer_id ? " (คุณ)" : ""}</div>
          <div class="lb-badges">${badges.join(" ") || `ช่อง ${p.position + 1} • ถูก ${p.correct_count}`}</div>
        </div>
      </div>
      <span class="lb-score ${scoreClass}">${scoreText}</span>
    `;
    lb.appendChild(item);
  });

  // Activity Log
  const logBox = $("activity-log");
  logBox.innerHTML = "";
  [...st.logs].reverse().forEach((entry) => {
    const div = document.createElement("div");
    div.className = `log-item ${entry.kind || "info"}`;
    div.textContent = entry.text;
    logBox.appendChild(div);
  });

  // Render active phase modal
  renderPhaseModals(st, currentPlayer, isMyTurn, isHost);
}

function renderPhaseModals(st, currentPlayer, isMyTurn, isHost) {
  const showQ = (st.phase === "question" || st.phase === "duel") && st.active_question;
  const showQuarantine = st.phase === "quarantine_choice";
  const showTarget = st.phase === "pharmacy_target" && st.active_card;
  const showFeedback = st.phase === "feedback" && st.feedback;

  $("modal-question").classList.toggle("hidden", !showQ);
  $("modal-quarantine").classList.toggle("hidden", !showQuarantine);
  $("modal-target").classList.toggle("hidden", !showTarget);
  $("modal-feedback").classList.toggle("hidden", !showFeedback);

  if (showQ || showQuarantine || showTarget || showFeedback) {
    closeMobileDrawers();
  }

  // 1. Question / Duel Modal
  if (showQ) {
    const q = st.active_question;
    const ctx = st.active_question_context || {};
    const maxSec = st.phase === "duel" ? 14 : 30;
    const pct = Math.max(0, Math.min(100, (st.phase_timer / maxSec) * 100));
    $("q-timer").textContent = `${st.phase_timer}s`;
    $("q-progress").style.width = `${pct}%`;

    const isDuel = st.phase === "duel";
    const iSubmittedDuel = isDuel && st.duel_submitted_ids.includes(st.viewer_id);
    const isSpectator = !st.players.some((p) => p.id === st.viewer_id);
    const canAnswer = isDuel ? (!isSpectator && !iSubmittedDuel) : isMyTurn;

    const qKey = `${st.phase}_${q.id}_${ctx.tile_type || ""}_${st.round_number}_${st.current_player_id}`;
    if (app.lastQuestionKey !== qKey) {
      app.lastQuestionKey = qKey;
      app.scrambleSelected = [];

      const mult = st.fever_time ? 2 : 1;
      const winPts = (ctx.points_win || 20) * mult * (!isDuel && currentPlayer?.double_next ? 2 : 1);
      const losePts = (ctx.points_lose || -10) * mult;

      $("q-badge").textContent = ctx.title || "คำถามภาษาอังกฤษ ม.3";
      $("q-stakes").textContent = isDuel
        ? `ไวสุด +${30 * mult} / ถูก +${10 * mult} / ผิด ${-5 * mult}`
        : `ถูก +${winPts} / ผิด ${losePts}`;
      $("q-emoji").textContent = q.emoji || "🩺";
      $("q-prompt").textContent = q.prompt;

      const speakBtn = $("btn-q-speak");
      speakBtn.classList.toggle("hidden", !q.speak_text);
      speakBtn.onclick = () => window.soundManager.speak(q.speak_text, true);
      if (q.speak_text) {
        window.soundManager.speak(q.speak_text, false);
      }

      const ownerBanner = $("q-owner-banner");
      ownerBanner.className = `q-owner-banner ${isDuel ? "duel" : ""}`;
      if (isDuel) {
        ownerBanner.textContent = "🚨 ทุกคนในห้องรีบกดคำตอบให้ไวที่สุด!";
      } else if (isMyTurn) {
        ownerBanner.textContent = "🎯 ตาของคุณตอบคำถามนี้!";
      } else {
        ownerBanner.textContent = `👀 กำลังรอ ${currentPlayer?.name || "เพื่อน"} ตอบคำถาม (อ่านโจทย์ไปพร้อมกันเลย!)`;
      }

      if (q.format === "mcq") {
        $("q-mcq-area").classList.remove("hidden");
        $("q-scramble-area").classList.add("hidden");
        const mcqGrid = $("q-mcq-area");
        mcqGrid.innerHTML = "";
        const letters = ["A", "B", "C", "D"];
        (q.options || []).forEach((opt, i) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "mcq-btn";
          btn.disabled = !canAnswer;
          btn.innerHTML = `<span class="opt-letter">${letters[i]}</span><span>${escapeHtml(opt)}</span>`;
          btn.addEventListener("click", () => {
            mcqGrid.querySelectorAll("button").forEach((b) => (b.disabled = true));
            sendAction({ action: "submit_answer", answer: opt });
          });
          mcqGrid.appendChild(btn);
        });
      } else {
        $("q-mcq-area").classList.add("hidden");
        $("q-scramble-area").classList.remove("hidden");
        renderScrambleUI();
      }
    }

    // Update live duel submission counter & disable buttons if already submitted
    const duelStatus = $("q-duel-status");
    if (isDuel) {
      duelStatus.classList.remove("hidden");
      const connectedCount = st.players.filter((p) => p.connected).length;
      duelStatus.textContent = iSubmittedDuel
        ? `✅ ส่งคำตอบแล้ว! รอเพื่อนคนอื่น (${st.duel_submitted_ids.length}/${connectedCount})`
        : `⚡ ตอบแล้ว ${st.duel_submitted_ids.length}/${connectedCount} คน — รีบกดเลย!`;
      if (iSubmittedDuel) {
        $("q-mcq-area").querySelectorAll("button").forEach((b) => (b.disabled = true));
      }
    } else {
      duelStatus.classList.add("hidden");
    }
  } else {
    app.lastQuestionKey = null;
  }

  // 2. Quarantine Choice Modal
  if (showQuarantine) {
    $("quarantine-timer").textContent = `${st.phase_timer}s`;
    $("quarantine-title").textContent = isMyTurn
      ? "🏥 คุณอยู่ในห้องพักฟื้น! เลือกวิธีออก:"
      : `🏥 ${currentPlayer?.name} กำลังเลือกวิธีออกจากห้องพักฟื้น...`;
    $("quarantine-desc").textContent = isMyTurn
      ? "เลือกตอบคำถามกู้ชีพเพื่อรับคะแนนและทอยเต๋าต่อทันที หรือจ่ายค่ารักษา หรือนอนพัก 1 ตา"
      : "กรุณารอสักครู่...";
    $("quarantine-actions").querySelectorAll("button").forEach((b) => {
      b.disabled = !isMyTurn;
    });
  }

  // 3. Pharmacy Target Modal
  if (showTarget) {
    $("target-timer").textContent = `${st.phase_timer}s`;
    const card = st.active_card;
    const tKey = `${card.id}_${st.current_player_id}_${st.round_number}`;
    if (app.lastTargetKey !== tKey) {
      app.lastTargetKey = tKey;
      $("target-card-title").textContent = card.title;
      $("target-card-desc").textContent = isMyTurn
        ? card.description
        : `${currentPlayer?.name} จั่วได้การ์ดนี้และกำลังเลือกเป้าหมาย...`;

      const list = $("target-player-list");
      list.innerHTML = "";
      st.players
        .filter((p) => p.id !== st.current_player_id)
        .forEach((p) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "target-btn";
          btn.disabled = !isMyTurn;
          btn.innerHTML = `
            <span>${p.avatar_emoji} ${escapeHtml(p.name)} ${p.shield > 0 ? "🛡️" : ""}</span>
            <span class="pill pill-info">${p.score} คะแนน (ช่อง ${p.position + 1})</span>
          `;
          btn.addEventListener("click", () => {
            list.querySelectorAll("button").forEach((b) => (b.disabled = true));
            sendAction({ action: "choose_target", target_id: p.id });
          });
          list.appendChild(btn);
        });
    }
  } else {
    app.lastTargetKey = null;
  }

  // 4. Feedback Modal
  if (showFeedback) {
    const fb = st.feedback;
    $("fb-timer").textContent = `${st.phase_timer}s`;
    const fbKey = fb.id || `${fb.title}_${fb.subtitle}_${st.current_player_id}`;
    if (app.lastFeedbackKey !== fbKey) {
      app.lastFeedbackKey = fbKey;
      closeMobileDrawers();
      const card = $("feedback-card");
      card.classList.remove("fx-pop-win", "fx-shake-fail");
      void card.offsetWidth;
      card.classList.toggle("is-fail", !fb.is_success);
      card.classList.add(fb.is_success ? "fx-pop-win" : "fx-shake-fail");

      $("fb-big-icon").textContent = fb.is_success ? (fb.delta > 0 ? "🎉" : "✅") : "❌";
      $("fb-badge").className = `pill ${fb.is_success ? "pill-success" : "pill-danger"}`;
      $("fb-badge").textContent = fb.is_success ? "✨ ถูกต้อง / เยี่ยมมาก!" : "💡 ลองจำไว้นะ!";
      $("fb-title").textContent = fb.title;
      $("fb-subtitle").textContent = fb.subtitle;

      triggerResultFX(fb.is_success, fb.delta || 0);

      const expEl = $("fb-explanation");
      if (fb.explanation) {
        expEl.textContent = `📘 คำอธิบาย: ${fb.explanation}`;
        expEl.classList.remove("hidden");
      } else {
        expEl.classList.add("hidden");
      }

      const speakBtn = $("btn-fb-speak");
      if (fb.speak_text) {
        speakBtn.classList.remove("hidden");
        speakBtn.onclick = () => window.soundManager.speak(fb.speak_text, true);
        if (fb.correct_answer) {
          window.soundManager.speak(fb.speak_text, false);
        }
      } else {
        speakBtn.classList.add("hidden");
      }

      $("btn-fb-continue").classList.toggle("hidden", !(isMyTurn || isHost));
    }
  } else {
    app.lastFeedbackKey = null;
  }
}

function renderScrambleUI() {
  const st = app.state;
  if (!st || !st.active_question) return;
  const words = st.active_question.words || [];
  const isMyTurn = st.viewer_id === st.current_player_id;

  const ansBox = $("scramble-answer-box");
  ansBox.innerHTML = "";
  if (app.scrambleSelected.length === 0) {
    ansBox.innerHTML = `<span class="muted-note">แตะคำด้านล่างเพื่อสร้างประโยค...</span>`;
  } else {
    app.scrambleSelected.forEach((item, pos) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "word-chip selected-chip";
      chip.textContent = item.word;
      chip.disabled = !isMyTurn;
      chip.addEventListener("click", () => {
        app.scrambleSelected.splice(pos, 1);
        renderScrambleUI();
      });
      ansBox.appendChild(chip);
    });
  }

  const usedIndices = new Set(app.scrambleSelected.map((x) => x.idx));
  const bank = $("scramble-word-bank");
  bank.innerHTML = "";
  words.forEach((w, idx) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = `word-chip ${usedIndices.has(idx) ? "used" : ""}`;
    chip.textContent = w;
    chip.disabled = !isMyTurn || usedIndices.has(idx);
    chip.addEventListener("click", () => {
      window.soundManager.play("click");
      app.scrambleSelected.push({ idx, word: w });
      renderScrambleUI();
    });
    bank.appendChild(chip);
  });

  $("btn-scramble-clear").disabled = !isMyTurn;
  $("btn-scramble-submit").disabled = !isMyTurn || app.scrambleSelected.length !== words.length;
}

// ==================== SUMMARY RENDER ====================
function renderSummary(st) {
  const sum = st.summary;
  if (!sum) return;
  const isHost = st.viewer_id === st.host_id;
  $("btn-play-again").classList.toggle("hidden", !isHost);

  // Top 3 Podium
  const podium = $("summary-podium");
  podium.innerHTML = "";
  const medals = ["🥇 แชมป์อันดับ 1", "🥈 อันดับ 2", "🥉 อันดับ 3"];
  sum.rankings.slice(0, 3).forEach((p, idx) => {
    const card = document.createElement("div");
    card.className = `podium-card rank-${idx + 1}`;
    card.innerHTML = `
      <div class="podium-medal">${medals[idx]}</div>
      <div class="podium-avatar">${p.avatar_emoji}</div>
      <div class="podium-name">${escapeHtml(p.name)}</div>
      <div class="podium-score">${p.score >= 0 ? "+" : ""}${p.score} คะแนน</div>
      <div class="muted-note">ตอบถูก ${p.correct_count} | ผิด ${p.wrong_count} | วนครบ ${p.laps} รอบ</div>
    `;
    podium.appendChild(card);
  });

  // Awards
  const awardsEl = $("summary-awards");
  awardsEl.innerHTML = "";
  sum.awards.forEach((aw) => {
    const chip = document.createElement("div");
    chip.className = "award-chip";
    chip.innerHTML = `<strong>${escapeHtml(aw.badge)}:</strong> ${escapeHtml(aw.winner)} (${escapeHtml(aw.detail)})`;
    awardsEl.appendChild(chip);
  });

  // Full table
  const table = $("summary-table");
  table.innerHTML = "";
  sum.rankings.forEach((p, idx) => {
    const total = p.correct_count + p.wrong_count;
    const acc = total > 0 ? Math.round((p.correct_count / total) * 100) : 0;
    const row = document.createElement("div");
    row.className = "sum-row";
    row.innerHTML = `
      <div><strong>#${idx + 1} ${p.avatar_emoji} ${escapeHtml(p.name)}</strong> <span class="muted-note">(แม่นยำ ${acc}%)</span></div>
      <div><strong>${p.score >= 0 ? "+" : ""}${p.score}</strong> คะแนน</div>
    `;
    table.appendChild(row);
  });

  // Mistake Review
  const mBox = $("summary-mistakes");
  mBox.innerHTML = "";
  if (sum.top_mistakes.length === 0) {
    mBox.innerHTML = `<div class="muted-note">🎉 ยอดเยี่ยมมาก! ไม่มีข้อที่ตอบผิดในรอบนี้เลย</div>`;
  } else {
    sum.top_mistakes.forEach((m) => {
      const div = document.createElement("div");
      div.className = "mistake-item";
      div.innerHTML = `
        <div class="m-prompt">${escapeHtml(m.prompt)} <span class="pill pill-danger">ผิด ${m.misses} ครั้ง</span></div>
        <div class="m-ans">✅ เฉลย: ${escapeHtml(m.answer)}</div>
        <div class="m-exp">${escapeHtml(m.explanation)}</div>
      `;
      mBox.appendChild(div);
    });
  }
}

document.addEventListener("DOMContentLoaded", init);
