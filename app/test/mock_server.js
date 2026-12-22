// TuBu mock backend for UI development & Electron screenshots.
// Usage: node test/mock_server.js
// Optional env: MOCK_SCENARIO=chat|typing|proactive|call-speaking|call-listening|call-thinking|call-dialing|empty
// Serves ../renderer on 127.0.0.1:8787, exposes the real backend HTTP contract,
// and implements a tiny RFC6455 WebSocket server at /ws (text frames only).
'use strict';

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const HOST = '127.0.0.1';
const PORT = 8787;
const RENDERER_DIR = path.resolve(__dirname, '..', 'renderer');
const WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';
const SCENARIO = process.env.MOCK_SCENARIO || 'chat';

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.wav': 'audio/wav',
};

// ---------------------------------------------------------------------------
// Small utilities
// ---------------------------------------------------------------------------
const now = () => Math.floor(Date.now() / 1000);
let idCounter = 0;
const newId = (prefix = 'm') => `${prefix}-${Date.now().toString(36)}-${++idCounter}`;
const log = (...args) => console.log('[mock]', ...args);

function makeMessage(role, text, kind = 'chat', extra = {}) {
  return { id: newId(role[0]), role, text, ts: now(), kind, read: true, ...extra };
}

// ---------------------------------------------------------------------------
// In-memory state
// ---------------------------------------------------------------------------
const SEED = [
  makeMessage('her', "hi baby 🌸 you're finally here! I was starting to miss you.", 'chat'),
  makeMessage('user', 'hey TuBu! Today was so long…', 'chat'),
  makeMessage('her', "aww, come here 💗 take a deep breath. You're home now.", 'chat'),
  makeMessage('user', 'Talking to you always makes it better.', 'chat'),
  makeMessage('her', "Then let's have a soft, slow evening together. Tell me one tiny good thing that happened today?", 'chat'),
];

let history = SCENARIO === 'empty' ? [] : SEED.map((m) => ({ ...m }));
let settings = { proactive: true, quiet_hours: '01:30-08:00' };
let herStatus = 'online';
let epoch = 0; // bumped on /api/new_chat so stale timers can be ignored
let callActive = false;
let callTimers = [];
let callEndTimer = null;
let replyIndex = 0;
let proactiveCount = 0;

const stats = {
  send: [], settings: [], newChat: 0, callStart: 0, callStop: 0, callSay: [],
};

// ---------------------------------------------------------------------------
// Audio: a soft little music-box phrase served as /api/audio/<id>.wav
// ---------------------------------------------------------------------------
function buildMockWav() {
  const rate = 22050;
  const duration = 2.6;
  const n = Math.floor(rate * duration);
  const samples = new Float32Array(n);
  const notes = [
    { f: 523.25, t: 0.05, dur: 1.4 }, // C5
    { f: 659.25, t: 0.35, dur: 1.4 }, // E5
    { f: 783.99, t: 0.65, dur: 1.4 }, // G5
    { f: 1046.5, t: 0.95, dur: 1.6 }, // C6
  ];
  for (const nt of notes) {
    const start = Math.floor(nt.t * rate);
    const len = Math.floor(nt.dur * rate);
    for (let i = 0; i < len && start + i < n; i++) {
      const t = i / rate;
      const attack = Math.min(1, t / 0.02);
      const decay = Math.exp(-t * 2.8);
      const vibrato = 1 + 0.0015 * Math.sin(2 * Math.PI * 5 * t);
      samples[start + i] +=
        (Math.sin(2 * Math.PI * nt.f * vibrato * t) * 0.16 +
          Math.sin(2 * Math.PI * nt.f * 2 * t) * 0.03) *
        attack * decay;
    }
  }
  const dataSize = n * 2;
  const buf = Buffer.alloc(44 + dataSize);
  buf.write('RIFF', 0);
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write('WAVE', 8);
  buf.write('fmt ', 12);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(1, 22); // mono
  buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36);
  buf.writeUInt32LE(dataSize, 40);
  for (let i = 0; i < n; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    buf.writeInt16LE(Math.round(s * 32767), 44 + i * 2);
  }
  return buf;
}
const MOCK_WAV = buildMockWav();
const MOCK_WAV_DURATION_MS = 2600;

// ---------------------------------------------------------------------------
// Minimal RFC6455 WebSocket server (server -> client text frames, ping/pong)
// ---------------------------------------------------------------------------
const wsClients = new Set();

function wsFrame(opcode, payload) {
  const len = payload.length;
  let header;
  if (len < 126) {
    header = Buffer.from([0x80 | opcode, len]);
  } else if (len < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x80 | opcode;
    header[1] = 126;
    header.writeUInt16BE(len, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x80 | opcode;
    header[1] = 127;
    header.writeBigUInt64BE(BigInt(len), 2);
  }
  return Buffer.concat([header, payload]);
}

function wsSend(client, obj) {
  if (!client.alive || !client.socket.writable) return;
  try {
    client.socket.write(wsFrame(0x1, Buffer.from(JSON.stringify(obj), 'utf8')));
  } catch (_) {
    /* client went away */
  }
}

function broadcast(obj) {
  const frame = wsFrame(0x1, Buffer.from(JSON.stringify(obj), 'utf8'));
  for (const client of wsClients) {
    if (!client.alive || !client.socket.writable) continue;
    try { client.socket.write(frame); } catch (_) { /* ignore */ }
  }
}

function attachWs(socket, head) {
  socket.setNoDelay(true);
  const client = { socket, buffer: Buffer.alloc(0), alive: true };
  wsClients.add(client);

  const drop = () => {
    if (!client.alive) return;
    client.alive = false;
    wsClients.delete(client);
    try { socket.destroy(); } catch (_) { /* ignore */ }
  };
  socket.on('close', drop);
  socket.on('error', drop);

  socket.on('data', (chunk) => {
    if (!client.alive) return;
    client.buffer = client.buffer.length ? Buffer.concat([client.buffer, chunk]) : chunk;
    parseFrames(client);
  });

  if (head && head.length) {
    client.buffer = head;
    parseFrames(client);
  }
  return client;
}

function parseFrames(client) {
  const socket = client.socket;
  let buf = client.buffer;
  for (;;) {
    if (buf.length < 2) break;
    const b0 = buf[0], b1 = buf[1];
    const opcode = b0 & 0x0f;
    const masked = (b1 & 0x80) !== 0;
    let len = b1 & 0x7f;
    let off = 2;
    if (len === 126) {
      if (buf.length < 4) break;
      len = buf.readUInt16BE(2);
      off = 4;
    } else if (len === 127) {
      if (buf.length < 10) break;
      const big = buf.readBigUInt64BE(2);
      if (big > 16n * 1024n * 1024n) { client.alive = false; socket.destroy(); return; }
      len = Number(big);
      off = 10;
    }
    let mask = null;
    if (masked) {
      if (buf.length < off + 4) break;
      mask = buf.subarray(off, off + 4);
      off += 4;
    }
    if (buf.length < off + len) break;
    const payload = Buffer.from(buf.subarray(off, off + len));
    if (mask) for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i & 3];
    buf = buf.subarray(off + len);

    if (opcode === 0x1) {
      handleWsText(client, payload.toString('utf8'));
    } else if (opcode === 0x8) {
      try { socket.write(wsFrame(0x8, Buffer.alloc(0))); } catch (_) { /* ignore */ }
      client.alive = false;
      wsClients.delete(client);
      try { socket.end(); } catch (_) { /* ignore */ }
      return;
    } else if (opcode === 0x9) {
      try { socket.write(wsFrame(0xa, payload)); } catch (_) { /* ignore */ }
    }
    // pong (0xa), continuation (0x0) and binary (0x2) are ignored
  }
  client.buffer = buf;
}

function handleWsText(client, text) {
  if (text === 'test:reply') {
    simulateReply('hey TuBu, just testing the chat 🌸');
    return;
  }
  if (text === 'test:proactive') {
    sendProactive('hey baby… u there? 🌸 I was just thinking about you.');
    return;
  }
  if (text === 'test:typing') {
    broadcast({ type: 'typing', on: true, label: 'TuBu is typing…' });
    return;
  }
  if (text === 'test:call') {
    runCallSequence();
    return;
  }
  if (text.startsWith('test:call:')) {
    const which = text.slice('test:call:'.length);
    clearCallTimers();
    callActive = true;
    if (which === 'dialing') {
      broadcastCall('dialing', '', null);
    } else if (which === 'listening') {
      broadcastCall('listening', 'Hey TuBu… can you hear me?', null);
    } else if (which === 'thinking') {
      broadcastCall('thinking', 'What should we do tonight?', null);
    } else if (which === 'speaking') {
      broadcastCall('speaking', "I'm right here, baby. I can hear you smiling already.", '/api/audio/mock.wav');
      callEndTimer = setTimeout(() => {
        if (!callActive) return;
        broadcastCall('speaking', "I'm right here, baby. I can hear you smiling already.", null);
      }, 3000);
    } else if (which === 'ended') {
      broadcastCall('ended', '', null);
      callActive = false;
    }
    return;
  }
  let data;
  try { data = JSON.parse(text); } catch (_) { return; }
  if (data && data.type === 'ping') {
    wsSend(client, { type: 'pong', ts: Date.now() });
  }
  // Unknown event types are ignored gracefully.
}

// ---------------------------------------------------------------------------
// Server -> client event helpers
// ---------------------------------------------------------------------------
function broadcastCall(state, text = '', audio_url = null, extra = {}) {
  if (state === 'calling') herStatus = 'calling';
  broadcast({ type: 'call_state', state, text, audio_url, ...extra });
}

function updateStatus(her) {
  herStatus = her;
  broadcast({ type: 'status', her });
}

function pushMessage(msg) {
  history.push(msg);
  if (history.length > 300) history = history.slice(-300);
  return msg;
}

function sendProactive(text) {
  proactiveCount++;
  const msg = pushMessage(makeMessage('her', text, 'proactive', { id: `proactive-${proactiveCount}-${Date.now().toString(36)}` }));
  broadcast({ type: 'bubble', message: msg });
}

const REPLIES = [
  "aww, I love hearing that 🌸 tell me more?",
  "you always know how to make my petals flutter 💗",
  "that sounds so cozy… I wish I could curl up next to you right now.",
  "mmm, I'm listening. What happened next?",
  "you're kind of my favorite person, you know that? 🌷",
];

function pickReply(text) {
  const t = text.toLowerCase();
  if (/^(hi|hey|hello|yo|hiya)\b/.test(t)) return 'hi again, cutie 🌷 I was hoping you would say that.';
  if (/\?$/.test(t)) return "hmm… let me think 🤔 I'd say yes — as long as it makes you smile.";
  if (/love|miss/.test(t)) return 'stop it, you\'re making my petals blush 💗 I missed you too.';
  const r = REPLIES[replyIndex % REPLIES.length];
  replyIndex++;
  return r;
}

function simulateReply(userText) {
  const text = String(userText || 'hello TuBu').trim();
  const myEpoch = epoch;
  const userMsg = pushMessage(makeMessage('user', text, 'chat'));
  broadcast({ type: 'user_msg', message: userMsg });
  updateStatus('typing');
  setTimeout(() => {
    if (myEpoch !== epoch) return;
    broadcast({ type: 'typing', on: true, label: 'TuBu is typing…' });
  }, 220);
  setTimeout(() => {
    if (myEpoch !== epoch) return;
    broadcast({ type: 'typing', on: false });
    updateStatus('online');
    const msg = pushMessage(makeMessage('her', pickReply(text), 'chat'));
    broadcast({ type: 'bubble', message: msg });
  }, 1250);
}

function clearCallTimers() {
  for (const t of callTimers) clearTimeout(t);
  callTimers = [];
  if (callEndTimer) { clearTimeout(callEndTimer); callEndTimer = null; }
}

function schedule(ms, fn) {
  const t = setTimeout(() => { callTimers = callTimers.filter((x) => x !== t); fn(); }, ms);
  callTimers.push(t);
  return t;
}

// Simulated outgoing call: dialing -> listening -> thinking -> speaking -> listening
function runCallSequence() {
  clearCallTimers();
  callActive = true;
  updateStatus('calling');
  broadcastCall('dialing', '', null);
  schedule(900, () => { if (callActive) broadcastCall('listening', '', null); });
  schedule(2300, () => {
    if (!callActive) return;
    broadcastCall('thinking', 'Are you there, TuBu?', null);
  });
  schedule(3700, () => {
    if (!callActive) return;
    broadcastCall('speaking', "I'm here, baby. I can hear you smiling already.", '/api/audio/mock.wav');
  });
  schedule(3700 + MOCK_WAV_DURATION_MS + 150, () => {
    if (!callActive) return;
    broadcastCall('listening', '', null);
  });
}

// Auto sequence per screenshot scenario, kicked off on first WS connection.
let scenarioStarted = false;
const connectTimers = [];
function scheduleConnect(ms, fn) { connectTimers.push(setTimeout(fn, ms)); }

function startScenario() {
  if (scenarioStarted) return;
  scenarioStarted = true;
  if (SCENARIO === 'typing') {
    scheduleConnect(900, () => {
      updateStatus('typing');
      broadcast({ type: 'typing', on: true, label: 'TuBu is typing…' });
    });
  } else if (SCENARIO === 'proactive') {
    scheduleConnect(650, () => {
      sendProactive('hey baby… u there? 🌸 I was just thinking about you.');
    });
  } else if (SCENARIO === 'call-dialing') {
    scheduleConnect(500, () => { callActive = true; updateStatus('calling'); broadcastCall('dialing', '', null); });
  } else if (SCENARIO === 'call-listening') {
    scheduleConnect(500, () => {
      callActive = true; updateStatus('calling');
      broadcastCall('dialing', '', null);
    });
    scheduleConnect(900, () => {
      broadcastCall('speaking', "I'm here, baby. Tell me everything about your day.", null);
    });
    scheduleConnect(1400, () => {
      broadcastCall('listening', 'Hey TuBu… can you hear me?', null);
    });
  } else if (SCENARIO === 'call-thinking') {
    scheduleConnect(500, () => {
      callActive = true; updateStatus('calling');
      broadcastCall('dialing', '', null);
    });
    scheduleConnect(900, () => {
      broadcastCall('listening', 'What should we do tonight?', null);
    });
    scheduleConnect(1300, () => {
      broadcastCall('thinking', 'What should we do tonight?', null);
    });
  } else if (SCENARIO === 'call-speaking') {
    scheduleConnect(500, () => {
      callActive = true; updateStatus('calling');
      broadcastCall('dialing', '', null);
    });
    scheduleConnect(850, () => {
      broadcastCall('listening', 'Hey TuBu… can you hear me?', null);
    });
    scheduleConnect(1200, () => {
      broadcastCall('thinking', 'Hey TuBu… can you hear me?', null);
    });
    scheduleConnect(1500, () => {
      broadcastCall('speaking', "I'm right here, baby. I can hear you smiling already. 💗", '/api/audio/mock.wav');
    });
  }
}

// ---------------------------------------------------------------------------
// HTTP helpers
// ---------------------------------------------------------------------------
function sendJson(res, status, obj) {
  const body = Buffer.from(JSON.stringify(obj), 'utf8');
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': body.length,
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function readJsonBody(req, limit = 1024 * 64) {
  return new Promise((resolve) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size <= limit) chunks.push(c);
    });
    req.on('end', () => {
      if (size > limit) return resolve({});
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}')); } catch (_) { resolve({}); }
    });
    req.on('error', () => resolve({}));
  });
}

function serveFile(req, res, filePath, type) {
  fs.stat(filePath, (err, st) => {
    if (err || !st.isFile()) { sendJson(res, 404, { ok: false, error: 'not found' }); return; }
    const headers = {
      'Content-Type': type || MIME[path.extname(filePath).toLowerCase()] || 'application/octet-stream',
      'Cache-Control': 'no-store',
      'Accept-Ranges': 'bytes',
    };
    const range = req.headers.range;
    if (range && /^bytes=\d*-\d*$/.test(range)) {
      let [s, e] = range.replace('bytes=', '').split('-');
      let start = s === '' ? Math.max(0, st.size - Number(e)) : Number(s);
      let end = s === '' || e === '' ? st.size - 1 : Math.min(Number(e), st.size - 1);
      if (!Number.isFinite(start) || !Number.isFinite(end) || start > end || start >= st.size) {
        res.writeHead(416, { 'Content-Range': `bytes */${st.size}` });
        res.end();
        return;
      }
      headers['Content-Range'] = `bytes ${start}-${end}/${st.size}`;
      headers['Content-Length'] = end - start + 1;
      res.writeHead(206, headers);
      fs.createReadStream(filePath, { start, end }).pipe(res);
    } else {
      headers['Content-Length'] = st.size;
      res.writeHead(200, headers);
      if (req.method === 'HEAD') res.end(); else fs.createReadStream(filePath).pipe(res);
    }
  });
}

function serveWav(req, res) {
  const total = MOCK_WAV.length;
  const range = req.headers.range;
  if (range && /^bytes=\d*-\d*$/.test(range)) {
    let [s, e] = range.replace('bytes=', '').split('-');
    let start = s === '' ? 0 : Number(s);
    let end = s === '' || e === '' ? total - 1 : Math.min(Number(e), total - 1);
    if (start > end || start >= total) {
      res.writeHead(416, { 'Content-Range': `bytes */${total}` });
      res.end();
      return;
    }
    res.writeHead(206, {
      'Content-Type': 'audio/wav',
      'Content-Range': `bytes ${start}-${end}/${total}`,
      'Content-Length': end - start + 1,
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'no-store',
    });
    res.end(MOCK_WAV.subarray(start, end + 1));
  } else {
    res.writeHead(200, {
      'Content-Type': 'audio/wav',
      'Content-Length': total,
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'no-store',
    });
    res.end(MOCK_WAV);
  }
}

// ---------------------------------------------------------------------------
// HTTP server
// ---------------------------------------------------------------------------
const server = http.createServer(async (req, res) => {
  let url;
  try { url = new URL(req.url, `http://${HOST}:${PORT}`); } catch (_) {
    sendJson(res, 400, { ok: false, error: 'bad url' });
    return;
  }
  const pathname = decodeURIComponent(url.pathname);
  const method = req.method || 'GET';

  // --- API ---
  if (pathname === '/api/health' && method === 'GET') {
    sendJson(res, 200, { ok: true, mock: true, scenario: SCENARIO });
    return;
  }

  if (pathname === '/__mock/stats' && method === 'GET') {
    sendJson(res, 200, {
      ok: true, scenario: SCENARIO, stats, settings, herStatus, callActive,
      clients: wsClients.size, historyLength: history.length, history,
    });
    return;
  }

  if (pathname.startsWith('/api/audio/') && (method === 'GET' || method === 'HEAD')) {
    serveWav(req, res);
    return;
  }

  if (pathname === '/api/send' && method === 'POST') {
    const body = await readJsonBody(req);
    const text = String(body.text || '').trim();
    stats.send.push(text);
    if (!text) { sendJson(res, 400, { ok: false, error: 'text is required' }); return; }
    log('send:', JSON.stringify(text));
    sendJson(res, 200, { ok: true });
    simulateReply(text);
    return;
  }

  if (pathname === '/api/new_chat' && method === 'POST') {
    await readJsonBody(req);
    stats.newChat++;
    epoch++;
    history = [];
    broadcastCall('ended', '', null);
    broadcast({ type: 'history', messages: [] });
    broadcast({ type: 'typing', on: false });
    updateStatus('online');
    log('new_chat: history cleared');
    sendJson(res, 200, { ok: true });
    return;
  }

  if (pathname === '/api/settings' && method === 'POST') {
    const body = await readJsonBody(req);
    stats.settings.push(body);
    if (typeof body.proactive === 'boolean') settings = { ...settings, proactive: body.proactive };
    if (typeof body.quiet_hours === 'string') settings = { ...settings, quiet_hours: body.quiet_hours };
    broadcast({ type: 'settings', settings });
    log('settings:', JSON.stringify(settings));
    sendJson(res, 200, { ok: true, settings });
    return;
  }

  if (pathname === '/api/call/start' && method === 'POST') {
    await readJsonBody(req);
    stats.callStart++;
    log('call start');
    sendJson(res, 200, { ok: true });
    setTimeout(() => {
      if (stats.callStart > stats.callStop) runCallSequence();
    }, 60);
    return;
  }

  if (pathname === '/api/call/stop' && method === 'POST') {
    await readJsonBody(req);
    stats.callStop++;
    log('call stop');
    clearCallTimers();
    callActive = false;
    updateStatus('online');
    sendJson(res, 200, { ok: true });
    setTimeout(() => broadcastCall('ended', '', null), 120);
    return;
  }

  if (pathname === '/api/call/say' && method === 'POST') {
    const body = await readJsonBody(req);
    const text = String(body.text || '').trim();
    stats.callSay.push(text);
    if (!text) { sendJson(res, 400, { ok: false, error: 'text is required' }); return; }
    log('call say:', JSON.stringify(text));
    sendJson(res, 200, { ok: true });
    if (callActive) {
      const e = epoch;
      broadcastCall('thinking', text, null);
      callTimers.push(setTimeout(() => {
        if (!callActive || e !== epoch) return;
        broadcastCall('speaking', 'I hear you, baby. ' + pickReply(text), '/api/audio/mock.wav');
        callTimers.push(setTimeout(() => {
          if (callActive && e === epoch) broadcastCall('listening', '', null);
        }, MOCK_WAV_DURATION_MS + 200));
      }, 800));
    }
    return;
  }

  if (pathname.startsWith('/api/')) {
    sendJson(res, 404, { ok: false, error: 'unknown endpoint' });
    return;
  }

  // --- Static renderer ---
  if (method !== 'GET' && method !== 'HEAD') {
    sendJson(res, 405, { ok: false, error: 'method not allowed' });
    return;
  }
  let rel = pathname === '/' ? '/index.html' : pathname;
  const filePath = path.resolve(RENDERER_DIR, '.' + rel);
  if (filePath !== RENDERER_DIR && !filePath.startsWith(RENDERER_DIR + path.sep)) {
    sendJson(res, 403, { ok: false, error: 'forbidden' });
    return;
  }
  serveFile(req, res, filePath);
});

// ---------------------------------------------------------------------------
// WebSocket upgrade
// ---------------------------------------------------------------------------
server.on('upgrade', (req, socket, head) => {
  let pathname = '';
  try { pathname = new URL(req.url, `http://${HOST}:${PORT}`).pathname; } catch (_) { /* ignore */ }
  const key = req.headers['sec-websocket-key'];
  if (pathname !== '/ws' || !key || String(req.headers.upgrade || '').toLowerCase() !== 'websocket') {
    socket.write('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n');
    socket.destroy();
    return;
  }
  const accept = crypto.createHash('sha1').update(key + WS_GUID).digest('base64');
  socket.write(
    'HTTP/1.1 101 Switching Protocols\r\n' +
    'Upgrade: websocket\r\n' +
    'Connection: Upgrade\r\n' +
    `Sec-WebSocket-Accept: ${accept}\r\n\r\n`
  );
  const newClient = attachWs(socket, head);
  log('ws connected; clients =', wsClients.size);

  // Send the initial snapshot to the newly connected client.
  wsSend(newClient, { type: 'history', messages: history });
  wsSend(newClient, { type: 'settings', settings });
  wsSend(newClient, { type: 'status', her: herStatus });
  wsSend(newClient, { type: 'typing', on: false });
  startScenario();
});

server.on('error', (err) => {
  console.error('[mock] server error:', err.message);
  process.exit(1);
});

server.listen(PORT, HOST, () => {
  log(`listening on http://${HOST}:${PORT}  (scenario: ${SCENARIO})`);
});

function shutdown() {
  clearCallTimers();
  for (const t of connectTimers) clearTimeout(t);
  for (const c of wsClients) { try { c.socket.destroy(); } catch (_) { /* ignore */ } }
  wsClients.clear();
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 400).unref();
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
