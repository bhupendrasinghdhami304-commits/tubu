(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    messages: $("messages"), input: $("input"), send: $("send"), status: $("statusText"),
    banner: $("banner"), menu: $("menu"), menuBtn: $("menuBtn"), proactiveToggle: $("proactiveToggle"),
    clearBtn: $("clearBtn"), quitBtn: $("quitBtn"), newChatBtn: $("newChatBtn"), callBtn: $("callBtn"),
    overlay: $("callOverlay"), bloom: $("bloom"), callState: $("callState"), callCaption: $("callCaption"),
    callHint: $("callHint"), endCallBtn: $("endCallBtn"), callTypedForm: $("callTypedForm"), callTypedInput: $("callTypedInput"),
  };

  const hasBridge = !!(window.tubu && window.tubu.notify);
  let messages = [];
  let lastRendered = { role: null, ts: 0 };
  let typingOn = false, typingRow = null, typingLabel = "TuBu is typing…";
  let settings = { proactive: true };
  let ws = null, wsOk = false, reconnectTimer = null;
  let bannerTimer = null;
  let callActive = false, callAudio = null, callHideTimer = null, lastUserLine = "";

  // ------------------------------------------------------------ helpers
  const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const fmt = (text) => esc(text)
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<i>$2</i>")
    .replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>')
    .replace(/\n/g, "<br>");
  const nearBottom = () => els.messages.scrollHeight - els.messages.scrollTop - els.messages.clientHeight < 200;
  const scrollBottom = (force) => { if (force || nearBottom()) els.messages.scrollTop = els.messages.scrollHeight; };
  const flowerSvg = (cls) => `<svg class="${cls || ""}"><use href="#fl"/></svg>`;

  function setBanner(text, autoHideMs) {
    clearTimeout(bannerTimer);
    els.banner.textContent = text;
    els.banner.classList.remove("hidden");
    if (autoHideMs) bannerTimer = setTimeout(hideBanner, autoHideMs);
  }
  function hideBanner() { clearTimeout(bannerTimer); els.banner.classList.add("hidden"); }

  // soft two-note ding (only used in plain browser fallback; Electron popup plays its own)
  let actx = null;
  function ding() {
    try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      const t = actx.currentTime;
      [[880, 0], [1174.66, 0.13]].forEach(([f, d]) => {
        const o = actx.createOscillator(), g = actx.createGain();
        o.type = "sine"; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t + d);
        g.gain.exponentialRampToValueAtTime(0.11, t + d + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.55);
        o.connect(g).connect(actx.destination);
        o.start(t + d); o.stop(t + d + 0.6);
      });
    } catch (e) { /* ignore */ }
  }

  function updateStatus() {
    if (callActive) { els.status.textContent = "on a call ♥"; els.status.classList.remove("typing"); return; }
    if (typingOn) { els.status.textContent = "typing…"; els.status.classList.add("typing"); return; }
    els.status.textContent = wsOk ? "online" : "connecting…";
    els.status.classList.remove("typing");
  }

  // ------------------------------------------------------------ rendering
  function welcome() {
    const w = document.createElement("div");
    w.className = "welcome";
    w.innerHTML = `${flowerSvg("big-flower")}<h1>hey… it's TuBu 🌸</h1>` +
      `<p>she's a little shy. say hi first — or wait, she'll probably text u first anyway.</p><div class="chips"></div>`;
    const box = w.querySelector(".chips");
    ["heyy tubu", "k gardai chhau?", "i missed u"].forEach((t) => {
      const b = document.createElement("button");
      b.className = "chip"; b.type = "button"; b.textContent = t;
      b.addEventListener("click", () => send(t));
      box.appendChild(b);
    });
    return w;
  }
  function clearWelcome() { const w = els.messages.querySelector(".welcome"); if (w) w.remove(); }
  function showWelcomeIfEmpty() { if (!messages.length && !els.messages.querySelector(".welcome")) els.messages.appendChild(welcome()); }

  function addRow(m) {
    const isMe = m.role === "user";
    const row = document.createElement("div");
    row.dataset.id = m.id || "";
    const cont = !isMe && lastRendered.role === "her" && Math.abs((m.ts || 0) - lastRendered.ts) < 300;
    row.className = "row " + (isMe ? "me" : "her") + (cont ? " cont" : "");
    if (!isMe) {
      const f = document.createElement("div");
      f.className = "mini-flower"; f.innerHTML = flowerSvg();
      row.appendChild(f);
    }
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    const c = document.createElement("div");
    c.className = "content"; c.innerHTML = fmt(m.text);
    bubble.appendChild(c);
    row.appendChild(bubble);
    els.messages.appendChild(row);
    lastRendered = { role: m.role, ts: m.ts || 0 };
    return row;
  }

  function appendMessage(m) {
    if (!m || !m.id || messages.some((x) => x.id === m.id)) return;
    messages.push(m);
    if (messages.length > 400) messages.shift();
    clearWelcome();
    const stick = nearBottom() || m.role === "user";
    addRow(m);
    if (typingRow) els.messages.appendChild(typingRow);
    scrollBottom(stick);
  }

  function renderAll(list) {
    messages = []; lastRendered = { role: null, ts: 0 };
    if (typingRow) { typingRow.remove(); typingRow = null; }
    els.messages.innerHTML = "";
    (list || []).forEach((m) => {
      if (!m || !m.text) return;
      messages.push(m);
      addRow(m);
    });
    if (!messages.length) showWelcomeIfEmpty();
    if (typingOn) showTyping(typingLabel);
    scrollBottom(true);
  }

  function showTyping(label) {
    typingOn = true;
    typingLabel = label || typingLabel || "TuBu is typing…";
    if (!typingRow) {
      typingRow = document.createElement("div");
      typingRow.className = "row her typing-row";
      typingRow.innerHTML = `<div class="mini-flower">${flowerSvg()}</div>` +
        `<div class="bubble"><span class="tdots"><i></i><i></i><i></i></span><span class="tlabel"></span></div>`;
      els.messages.appendChild(typingRow);
      lastRendered = { role: null, ts: 0 };
    }
    typingRow.querySelector(".tlabel").textContent = typingLabel;
    scrollBottom(false);
    updateStatus();
  }
  function hideTyping() {
    typingOn = false;
    if (typingRow) { typingRow.remove(); typingRow = null; }
    updateStatus();
  }

  // ------------------------------------------------------------ websocket
  function connectWS() {
    try { ws = new WebSocket(`ws://${location.host}/ws`); }
    catch (e) { scheduleReconnect(); return; }
    ws.onopen = () => { wsOk = true; hideBanner(); updateStatus(); };
    ws.onmessage = (ev) => {
      let data; try { data = JSON.parse(ev.data); } catch (e) { return; }
      handleEvent(data);
    };
    ws.onclose = () => { wsOk = false; updateStatus(); scheduleReconnect(); };
    ws.onerror = () => { try { ws.close(); } catch (e) {} };
  }
  function scheduleReconnect() {
    if (reconnectTimer) return;
    setBanner("connecting to TuBu…");
    reconnectTimer = setTimeout(() => { reconnectTimer = null; connectWS(); }, 1800);
  }

  function handleEvent(ev) {
    if (!ev || !ev.type) return;
    switch (ev.type) {
      case "history":
        renderAll(ev.messages || []);
        break;
      case "user_msg":
        if (ev.message && ev.message.kind === "call") lastUserLine = ev.message.text;
        appendMessage(ev.message);
        break;
      case "bubble": {
        const m = ev.message;
        appendMessage(m);
        if (m && m.kind === "proactive") {
          if (hasBridge) window.tubu.notify({ text: m.text });
          else ding();
        }
        break;
      }
      case "typing":
        if (ev.on) showTyping(ev.label || "TuBu is typing…");
        else hideTyping();
        break;
      case "settings":
        settings = ev.settings || settings;
        els.proactiveToggle.checked = !!settings.proactive;
        break;
      case "call_state":
        handleCallState(ev);
        break;
      case "error":
        setBanner(ev.text || "something went wrong", 6500);
        break;
      default:
        break;
    }
  }

  // ------------------------------------------------------------ composer
  function autoGrow() { els.input.style.height = "auto"; els.input.style.height = Math.min(els.input.scrollHeight, 110) + "px"; }
  function refreshSend() { els.send.disabled = !els.input.value.trim(); }

  async function send(text) {
    text = String(text != null ? text : els.input.value).trim();
    if (!text) return;
    els.input.value = ""; autoGrow(); refreshSend();
    try {
      const r = await fetch("/api/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
      if (!r.ok) throw new Error("http " + r.status);
    } catch (e) {
      setBanner("couldn't send… backend not reachable", 5000);
    }
  }

  els.send.addEventListener("click", () => send());
  els.input.addEventListener("input", () => { autoGrow(); refreshSend(); });
  els.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  });

  // ------------------------------------------------------------ menu / buttons
  els.menuBtn.addEventListener("click", (e) => { e.stopPropagation(); els.menu.classList.toggle("hidden"); });
  document.addEventListener("click", (e) => {
    if (!els.menu.classList.contains("hidden") && !els.menu.contains(e.target) && e.target !== els.menuBtn) els.menu.classList.add("hidden");
  });
  els.proactiveToggle.addEventListener("change", async () => {
    try {
      await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ proactive: els.proactiveToggle.checked }) });
    } catch (e) {}
  });
  els.newChatBtn.addEventListener("click", async () => { try { await fetch("/api/new_chat", { method: "POST" }); } catch (e) {} });
  els.clearBtn.addEventListener("click", async () => {
    els.menu.classList.add("hidden");
    try { await fetch("/api/new_chat", { method: "POST" }); } catch (e) {}
  });
  els.quitBtn.addEventListener("click", () => { if (window.tubu && window.tubu.quit) window.tubu.quit(); });

  // ------------------------------------------------------------ calls
  function setBloom(state) { els.bloom.className = "bloom " + (state || ""); }
  function stopCallAudio() {
    if (callAudio) { try { callAudio.pause(); callAudio.src = ""; } catch (e) {} callAudio = null; }
  }
  function endCallUI(msg) {
    stopCallAudio();
    callActive = false;
    setBloom("");
    els.callState.textContent = msg || "call ended";
    clearTimeout(callHideTimer);
    callHideTimer = setTimeout(() => {
      els.overlay.classList.add("hidden");
      els.callCaption.innerHTML = "";
      updateStatus();
    }, 1000);
    updateStatus();
  }
  function handleCallState(ev) {
    const st = ev.state;
    if (st === "ended" || st === "idle") { endCallUI("call ended"); return; }
    callActive = true;
    clearTimeout(callHideTimer);
    els.overlay.classList.remove("hidden");
    setBloom(st);
    const labels = { dialing: "dialing…", listening: "listening…", thinking: "TuBu is thinking…", speaking: "TuBu is speaking…" };
    els.callState.textContent = labels[st] || st;
    if (st === "speaking") {
      if (ev.text) {
        els.callCaption.innerHTML = `<span class="cap-her">${esc(ev.text)}</span>` +
          (lastUserLine ? `<span class="cap-user">${esc(lastUserLine)}</span>` : "");
      }
      if (ev.audio_url) {
        stopCallAudio();
        callAudio = new Audio(ev.audio_url);
        callAudio.play().catch(() => {});
      }
      els.callHint.textContent = "she's talking…";
    } else if (st === "listening") {
      if (ev.text) {
        if (ev.text !== "…") lastUserLine = ev.text;
        els.callCaption.innerHTML = `<span class="cap-user">${esc(ev.text)}</span>`;
      }
      els.callHint.textContent = "just talk — she's listening";
    } else if (st === "thinking") {
      if (ev.text && ev.text !== "…" && ev.text !== "connecting…") {
        lastUserLine = ev.text;
        els.callCaption.innerHTML = `<span class="cap-user">${esc(ev.text)}</span>`;
      }
      els.callHint.textContent = st === "thinking" ? "wait a sec…" : "connecting…";
    }
    updateStatus();
  }

  async function startCall() {
    if (callActive) return;
    callActive = true; lastUserLine = "";
    els.overlay.classList.remove("hidden");
    setBloom("dialing");
    els.callState.textContent = "dialing…";
    els.callHint.textContent = "connecting…";
    els.callCaption.innerHTML = "";
    updateStatus();
    try {
      const r = await fetch("/api/call/start", { method: "POST" });
      if (!r.ok) throw new Error();
    } catch (e) {
      endCallUI("couldn't start the call");
    }
  }
  async function endCall() {
    try { await fetch("/api/call/stop", { method: "POST" }); } catch (e) {}
    endCallUI("call ended");
  }
  els.callBtn.addEventListener("click", startCall);
  els.endCallBtn.addEventListener("click", endCall);
  els.callTypedForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = els.callTypedInput.value.trim();
    if (!v) return;
    els.callTypedInput.value = "";
    try {
      await fetch("/api/call/say", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: v }) });
    } catch (err) { setBanner("couldn't send", 3000); }
  });

  // ------------------------------------------------------------ boot
  renderAll([]);
  refreshSend();
  updateStatus();
  connectWS();
  setTimeout(() => { try { els.input.focus(); } catch (e) {} }, 200);
})();
