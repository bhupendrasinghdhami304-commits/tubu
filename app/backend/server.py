#!/usr/bin/env python3
"""TuBu local backend: chat (Ollama), proactive girlfriend scheduler, voice calls, WS push.

Run: pythonw server.py   (listens on 127.0.0.1:8787)
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import sys
import time
import uuid
import wave
import io
import tempfile
from collections import deque
from datetime import datetime

import aiohttp
from aiohttp import web, WSMsgType

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
RENDERER_DIR = os.path.join(APP_DIR, "renderer")
DATA_DIR = os.environ.get("TUBU_DATA") or os.path.join(os.path.dirname(APP_DIR), "data")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
MEMORY_FILE = os.path.join(DATA_DIR, "memory.json")
BANK_FILE = os.path.join(DATA_DIR, "message_bank.json")

HOST = "127.0.0.1"
PORT = 8787
OLLAMA = "http://127.0.0.1:11434"
MODEL = os.environ.get("TUBU_MODEL", "tubu")
NUM_CTX = 4096
MAX_BUBBLES = 5

CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
CALL_OPENERS = [
    "heyy baby... hi",
    "ohh u actually called... hi baby",
    "hellooo... k ho?",
    "hii... finally u called me",
    "hey u... i was waiting for this call",
]
CALL_ENDINGS = [
    "ok ok... bye baby... call me again ok?",
    "hmm... ok bye... text me after",
    "bye bye... miss u already",
]

# ----------------------------------------------------------------------------- state

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


history: list[dict] = load_json(HISTORY_FILE, [])
state: dict = load_json(STATE_FILE, {})
settings: dict = {"proactive": True, "quiet_hours": "01:30-08:00", **load_json(SETTINGS_FILE, {})}
memory: dict = {"facts": [], **load_json(MEMORY_FILE, {})}
bank: dict = load_json(BANK_FILE, {"categories": {}}).get("categories", {})

ws_clients: set[web.WebSocketResponse] = set()
audios: dict[str, bytes] = {}
recent_sent: deque = deque(maxlen=120)

boot_ts = time.time()
in_call = False
call_task: asyncio.Task | None = None
reply_lock = asyncio.Lock()
typing_state = {"on": False, "label": ""}
chat_busy = False


def now() -> float:
    return time.time()


def init_state():
    state.setdefault("last_user_ts", 0.0)
    state.setdefault("last_her_ts", 0.0)
    state.setdefault("busy_until", 0.0)
    state.setdefault("after_busy_pending", False)
    state.setdefault("stage", 0)
    state.setdefault("next_action_ts", 0.0)
    state.setdefault("user_msgs_today", 0)
    state.setdefault("day_key", datetime.now().strftime("%Y-%m-%d"))
    state.setdefault("attention_day", "")
    state.setdefault("proactive_count", 0)


init_state()


def save_state():
    save_json(STATE_FILE, state)


def save_history():
    global history
    history = history[-600:]
    save_json(HISTORY_FILE, history)


def add_history(role: str, text: str, kind: str = "chat", ts: float | None = None) -> dict:
    msg = {"id": uuid.uuid4().hex[:12], "role": role, "text": text, "ts": ts or now(), "kind": kind, "read": True}
    history.append(msg)
    if len(history) > 600:
        del history[:-600]
    return msg


# ----------------------------------------------------------------------------- websocket

async def broadcast(event: dict):
    dead = []
    data = json.dumps(event, ensure_ascii=False)
    for ws in list(ws_clients):
        try:
            await ws.send_str(data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


async def set_typing(on: bool, label: str = "TuBu is typing…"):
    if typing_state["on"] == on and typing_state["label"] == label:
        return
    typing_state["on"], typing_state["label"] = on, label
    await broadcast({"type": "typing", "on": on, "label": label})


# ----------------------------------------------------------------------------- ollama

async def ollama_status() -> dict:
    out = {"ollama": False, "model": False, "version": None}
    try:
        timeout = aiohttp.ClientTimeout(total=2)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.get(OLLAMA + "/api/version") as r:
                out["version"] = (await r.json()).get("version")
                out["ollama"] = True
            async with s.get(OLLAMA + "/api/tags") as r:
                tags = await r.json()
                names = [m.get("name", "") for m in tags.get("models", [])]
                out["model"] = any(n == MODEL or n == MODEL + ":latest" for n in names)
    except Exception:
        pass
    return out


async def model_generate(messages: list[dict], temperature: float | None = None, label: str | None = None) -> str:
    """Full (non-UI-streamed) generation; returns raw assistant text."""
    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": True,
        "think": False,
        "keep_alive": "30m",
        "options": {"num_ctx": NUM_CTX, "temperature": 0.7 if temperature is None else temperature,
                    "top_p": 0.9, "top_k": 40, "repeat_penalty": 1.06, "presence_penalty": 0.1},
    }
    content = ""
    timeout = aiohttp.ClientTimeout(total=600, sock_read=300)
    async with aiohttp.ClientSession(timeout=timeout) as s:
        async with s.post(OLLAMA + "/api/chat", json=payload) as r:
            if r.status != 200:
                detail = (await r.text())[:300]
                raise RuntimeError(f"ollama http {r.status}: {detail}")
            async for raw in r.content:
                line = raw.strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line.decode("utf-8", "replace"))
                except Exception:
                    continue
                if chunk.get("error"):
                    raise RuntimeError(str(chunk["error"]))
                msg = chunk.get("message") or {}
                piece = msg.get("content")
                if piece:
                    content += piece
                if chunk.get("done"):
                    break
    return content


def clean_bubbles(raw: str) -> list[str]:
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    raw = raw.replace("<|im_end|>", "").replace("<|im_start|>", "")
    raw = raw.replace("**", "").replace("`", "")
    out = []
    for ln in raw.splitlines():
        ln = ln.strip().strip('"').strip()
        ln = re.sub(r"^(?:tutu|tubu|assistant|tuber)\s*:\s*", "", ln, flags=re.I)
        ln = re.sub(r"^[-*•]\s+", "", ln)
        if not ln:
            continue
        if CJK_RE.search(ln):
            continue
        if len(ln) > 420:
            ln = ln[:420].rsplit(" ", 1)[0]
        out.append(ln)
        if len(out) >= MAX_BUBBLES:
            break
    return out


def build_prompt_messages(limit_chars: int = 3200, include_memory: bool = False) -> list[dict]:
    msgs = [{"role": "user" if m["role"] == "user" else "assistant", "content": m["text"]} for m in history[-40:]]
    # trim oldest until under char budget (keep most recent)
    total, kept = 0, []
    for m in reversed(msgs):
        total += len(m["content"])
        if kept and total > limit_chars:
            break
        kept.append(m)
    kept.reverse()
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    # the prompt must end with the user's message(s): her own bubbles that were delivered
    # late (while he was typing more messages) would otherwise sit at the end -> template error
    while kept and kept[-1]["role"] != "user":
        kept.pop()
    if include_memory:
        facts = [f.strip() for f in memory.get("facts", []) if f and f.strip()]
        if facts and random.random() < 1.0:
            sys_note = "things u remember about him: " + "; ".join(facts) + "."
            kept.insert(0, {"role": "system", "content": sys_note})
    return kept


async def generate_bubbles(max_retries: int = 2, **kwargs) -> list[str]:
    last_raw = ""
    for attempt in range(max_retries + 1):
        try:
            raw = await model_generate(build_prompt_messages(**kwargs), temperature=(0.7 if attempt == 0 else 0.55))
        except Exception as e:
            raise
        last_raw = raw
        if not CJK_RE.search(raw):
            bubbles = clean_bubbles(raw)
            if bubbles:
                return bubbles
        await asyncio.sleep(0.2)
    bubbles = clean_bubbles(last_raw)
    return bubbles or ["hmm...", "sorry baby... ek chhin mero dimaag le gardaena lol"]


# ----------------------------------------------------------------------------- chat reply

BUSY_RE = re.compile(
    r"\b(busy|exam|exams|study|studying|studies|class|classes|kaam|work|working|meeting|padh|padhai|"
    r"padhna|padhchu|padhdai|test|assignment|homework|project|presentation|gym|game|games|playing|"
    r"outside|bahaar|bahira|bhar|family|guests|puja|temple|travel|bato|traveling|sleep|sleeping|"
    r"sutna|sutdai|sutyo|busy chhu|busy chu|talk later|pachi|paxi|baad ma|bad ma|brb|later)\b",
    re.I,
)
SHORT_BUSY_RE = re.compile(r"^\s*(brb|busy|1 min|2 min|5 min|wait|ek chhin|10 min|hold on|one sec|sec)\b", re.I)
DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(sec|secs|second|seconds|min|mins|minute|minutes|hour|hours|hr|hrs|ghanta|ghantaa)\b", re.I)


def detect_busy(text: str):
    """Return (is_busy, seconds_or_None)."""
    low = text.lower().strip()
    duration = None
    m = DURATION_RE.search(low)
    if m:
        val = float(m.group(1))
        unit = m.group(2).lower()
        if unit.startswith("sec"):
            duration = val
        elif unit.startswith("min"):
            duration = val * 60
        else:
            duration = val * 3600
    if not (BUSY_RE.search(low) or SHORT_BUSY_RE.search(low)):
        return False, None
    # "i'm free now / done / sakiyo" should not count as busy
    if re.search(r"\b(free|done|sakiyo|finished|aaye|back|aaipuge|aako)\b", low) and not re.search(r"\b(busy|exam|class|kaam|work|padh|study)\b", low):
        return False, None
    if "talk later" in low or "pachi" in low or "paxi" in low or "baad ma" in low or "bad ma" in low or "later" in low:
        return True, duration
    return True, duration


def register_user_activity(text: str):
    t = now()
    state["last_user_ts"] = t
    day_key = datetime.now().strftime("%Y-%m-%d")
    if state.get("day_key") != day_key:
        state["day_key"] = day_key
        state["user_msgs_today"] = 0
    state["user_msgs_today"] = int(state.get("user_msgs_today", 0)) + 1
    state["stage"] = 0
    state["next_action_ts"] = t + random.uniform(240, 540)
    is_busy, dur = detect_busy(text)
    if is_busy:
        if dur is None:
            if re.search(r"exam|class|study|padh|assignment|test", text, re.I):
                dur = random.uniform(1800, 4500)      # 30-75 min
            else:
                dur = random.uniform(900, 2400)       # 15-40 min
        dur = max(300, min(dur, 6 * 3600))
        state["busy_until"] = t + dur + random.uniform(20, 120)
        state["after_busy_pending"] = True
        state["busy_seconds"] = dur
    else:
        state["busy_until"] = 0.0
        state["after_busy_pending"] = False


def human_delay(text: str) -> float:
    return max(0.7, min(3.2, 0.55 + len(text) * 0.035))


async def deliver_bubbles(bubbles: list[str], kind: str = "chat"):
    for i, b in enumerate(bubbles):
        await set_typing(True, "TuBu is typing…")
        await asyncio.sleep(human_delay(b))
        await set_typing(False)
        msg = add_history("her", b, kind=kind)
        state["last_her_ts"] = now()
        state["last_proactive_ts"] = state["last_her_ts"]
        await broadcast({"type": "bubble", "message": msg})
        save_history()
        if i < len(bubbles) - 1:
            await asyncio.sleep(random.uniform(0.25, 0.8))


async def handle_reply():
    global chat_busy
    async with reply_lock:
        chat_busy = True
        try:
            bubbles = await generate_bubbles()
            await deliver_bubbles(bubbles, kind="chat")
        except Exception as e:
            await set_typing(False)
            await broadcast({"type": "error", "text": f"model error: {e}"})
            add_history("her", "(model error... ollama ok?)", kind="chat")
        finally:
            chat_busy = False
            save_state()


# ----------------------------------------------------------------------------- proactive scheduler

def in_quiet_hours(ts: float) -> bool:
    qh = settings.get("quiet_hours", "01:30-08:00")
    try:
        a, b = qh.split("-")
        ah, am = map(int, a.split(":"))
        bh, bm = map(int, b.split(":"))
        cur = datetime.fromtimestamp(ts)
        mins = cur.hour * 60 + cur.minute
        start, end = ah * 60 + am, bh * 60 + bm
        if start <= end:
            return start <= mins < end
        return mins >= start or mins < end
    except Exception:
        return False


def bank_pick(cat: str, n: int = 1, avoid_window: int = 110) -> list[str]:
    pool = bank.get(cat) or []
    if not pool:
        return []
    picks, tries = [], 0
    while len(picks) < n and tries < 30:
        tries += 1
        c = random.choice(pool)
        if c in recent_sent or c in picks:
            continue
        picks.append(c)
    for p in picks:
        recent_sent.append(p)
    return picks


def proactive_category(ts: float, stage: int) -> list[str]:
    """Return bank categories to compose one proactive drop (1-3 bubbles)."""
    hour = datetime.fromtimestamp(ts).hour
    if stage == 1:
        return ["angry_ignored_1"] + (["idle_checkin"] if random.random() < 0.35 else [])
    if stage == 2:
        return ["angry_ignored_2"] + (["angry_ignored_1"] if random.random() < 0.3 else [])
    if stage == 3:
        if random.random() < 0.6:
            return ["angry_ignored_3"]
        return ["sad_ignored"] + (["angry_ignored_1"] if random.random() < 0.4 else [])
    # stage 0 or 4+ (first / cool-down drops)
    if stage >= 4:
        return random.choice([["sad_ignored"], ["angry_ignored_2"], ["thoughts_sweet"], ["miss_you"], ["idle_checkin"]])
    if 5 <= hour < 11 and random.random() < 0.45:
        return ["morning"] + (["miss_you"] if random.random() < 0.5 else [])
    if hour >= 21 or hour < 2:
        if random.random() < 0.35:
            return ["night"] + (["miss_you"] if random.random() < 0.4 else [])
    choices = [
        (["idle_checkin"], 30), (["miss_you"], 16), (["thoughts_sweet"], 14), (["random_thought"], 12),
        (["topic_starter"], 10), (["flirty_shy"], 6), (["caring"], 8), (["bored"], 6), (["jealousy"], 4),
        (["happy"], 4), (["nepali_mix"], 10), (["idle_checkin", "miss_you"], 8),
        (["random_thought", "thoughts_sweet"], 6), (["nepali_mix", "idle_checkin"], 5),
    ]
    cats, weights = zip(*[(c, w) for c, w in choices])
    first = random.choices(cats, weights=weights, k=1)[0]
    out = list(first)
    if random.random() < 0.45 and len(out) < 2:
        extra = random.choice(["miss_you", "thoughts_sweet", "idle_checkin", "caring", "flirty_shy"])
        if extra not in out:
            out.append(extra)
    return out


async def send_proactive(stage: int, cats: list[str] | None = None):
    global chat_busy
    cats = cats or proactive_category(now(), stage)
    bubbles = []
    for i, c in enumerate(cats):
        bubbles.extend(bank_pick(c, 1))
    bubbles = [b for b in bubbles if b][:3]
    if not bubbles:
        return
    async with reply_lock:
        chat_busy = True
        try:
            await deliver_bubbles(bubbles, kind="proactive")
            state["proactive_count"] = int(state.get("proactive_count", 0)) + 1
        finally:
            chat_busy = False
            save_state()


async def scheduler_loop():
    await asyncio.sleep(3)
    while True:
        try:
            await scheduler_tick()
        except Exception as e:
            print("scheduler error:", repr(e), flush=True)
        await asyncio.sleep(2.5)


def next_stage_delay(stage_after: int) -> float:
    if stage_after == 1:
        return random.uniform(80, 160)
    if stage_after == 2:
        return random.uniform(110, 210)
    if stage_after == 3:
        return random.uniform(160, 320)
    if stage_after == 4:
        return random.uniform(420, 900)
    return random.uniform(600, 1500)


async def scheduler_tick():
    if not settings.get("proactive", True) or in_call or chat_busy or reply_lock.locked():
        return
    t = now()
    day_key = datetime.now().strftime("%Y-%m-%d")
    if state.get("day_key") != day_key:
        state["day_key"] = day_key
        state["user_msgs_today"] = 0
        state["attention_day"] = ""

    last_user = float(state.get("last_user_ts", 0) or 0)
    last_her = float(state.get("last_her_ts", 0) or 0)
    active_recently = (t - last_user) < 15 * 60 or (t - last_her) < 10 * 60

    if in_quiet_hours(t) and not active_recently:
        return

    stage = int(state.get("stage", 0))
    busy_until = float(state.get("busy_until", 0) or 0)
    next_ts = float(state.get("next_action_ts", 0) or 0)

    # ---- busy mode: wait, then check in
    if busy_until > t:
        return
    if state.get("after_busy_pending") and busy_until > 0 and t >= busy_until:
        state["busy_until"] = 0.0
        state["after_busy_pending"] = False
        state["stage"] = 1
        state["next_action_ts"] = t + random.uniform(90, 180)
        await send_proactive(0, [random.choice(["after_busy", "after_busy", "after_busy", "miss_you"])] +
                             ([random.choice(["idle_checkin", "after_busy"])] if random.random() < 0.5 else []))
        save_state()
        return

    # ---- daily attention check in the evening
    hour = datetime.fromtimestamp(t).hour
    if (20 <= hour < 22 and state.get("attention_day") != day_key and stage == 0
            and (t - last_user) > 40 * 60 and last_user > 0):
        state["attention_day"] = day_key
        if int(state.get("user_msgs_today", 0)) < 6:
            cat = "sad_ignored" if random.random() < 0.5 else "angry_ignored_2"
            follow = "angry_ignored_1" if cat != "angry_ignored_2" else "idle_checkin"
            await send_proactive(0, [cat, follow])
        else:
            await send_proactive(0, [random.choice(["thoughts_sweet", "miss_you"]), "flirty_shy"])
        state["stage"] = 1
        state["next_action_ts"] = t + random.uniform(120, 240)
        save_state()
        return

    # ---- stage 0: idle chat -> start a conversation on her own
    if stage == 0:
        idle_since = max(last_user, last_her, boot_ts)
        idle = t - idle_since
        # first drop after boot: quicker if he hasn't texted in a while / first run
        if last_user == 0 and last_her == 0:
            threshold = random.uniform(8, 16)
        elif t - boot_ts < 240 and (t - last_user) > 10 * 60:
            threshold = random.uniform(10, 25)
        elif (t - last_user) < 2 * 3600:
            threshold = random.uniform(240, 540)      # 4-9 min after last user msg
        else:
            threshold = random.uniform(600, 1500)     # 10-25 min if he's been gone longer
        if idle >= threshold:
            if last_user == 0 and last_her == 0:
                # very first message ever: friendly opener instead of a random (maybe jealous/angry) drop
                cats = [random.choice(["idle_checkin", "miss_you", "flirty_shy", "nepali_mix"])]
                if random.random() < 0.5:
                    cats.append(random.choice(["miss_you", "thoughts_sweet", "caring"]))
                await send_proactive(0, cats)
            else:
                await send_proactive(0)
            state["stage"] = 1
            state["next_action_ts"] = t + next_stage_delay(1)
            save_state()
        return

    # ---- stage 1..4: he hasn't replied -> escalate, then cool down and loop
    if next_ts <= 0:
        state["next_action_ts"] = t + next_stage_delay(stage)
        save_state()
        return
    if t >= next_ts:
        await send_proactive(stage)
        ns = 4 if stage >= 4 else stage + 1
        state["stage"] = ns
        state["next_action_ts"] = t + next_stage_delay(ns if ns > 1 else 1)
        save_state()


# ----------------------------------------------------------------------------- voice call

def wav_duration(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 22050)
    except Exception:
        return 2.0


async def call_broadcast(state_name: str, text: str | None = None, audio_url: str | None = None):
    ev = {"type": "call_state", "state": state_name, "text": text, "audio_url": audio_url}
    await broadcast(ev)


async def tts_and_speak(text: str) -> bool:
    """Synthesize + broadcast speaking state + wait for playback. Returns False if call ended."""
    if not in_call:
        return False
    try:
        import voice
        wav = await asyncio.get_running_loop().run_in_executor(None, voice.synthesize_to_wav_bytes, text)
    except Exception as e:
        await broadcast({"type": "error", "text": f"tts error: {e}"})
        await asyncio.sleep(1.0)
        return in_call
    aid = uuid.uuid4().hex[:10]
    audios[aid] = wav
    if len(audios) > 12:
        for k in list(audios.keys())[:-12]:
            audios.pop(k, None)
    msg = add_history("her", text, kind="call")
    save_history()
    await call_broadcast("speaking", text=text, audio_url=f"/api/audio/{aid}.wav")
    await broadcast({"type": "bubble", "message": msg})
    dur = wav_duration(wav)
    # UI also gets the bubble; wait for audio to finish
    await asyncio.sleep(min(dur + 0.5, 40))
    return in_call


CALL_REPLY_STYLE = (
    "call mode: the next line is what she says out loud on a voice call. "
)


async def call_generate(user_text: str) -> str:
    """Generate one spoken line for call mode (1-2 short sentences, single line)."""
    msgs = build_prompt_messages(limit_chars=1800, include_memory=False)[-12:]
    # add a gentle steering as a system note only for call length (not personality)
    msgs = [{"role": "system", "content": "voice call... say it out loud like a real call, short, 1 or 2 sentences, one line"}] + msgs
    raw = ""
    for attempt in range(2):
        try:
            raw = await model_generate(msgs, temperature=0.7 if attempt == 0 else 0.55)
        except Exception:
            raise
        if not CJK_RE.search(raw):
            break
    lines = [l.strip() for l in raw.splitlines() if l.strip() and not CJK_RE.search(l)]
    line = " ".join(lines[:2]).strip().strip('"')
    line = re.sub(r"\s+", " ", line)
    if len(line) > 260:
        line = line[:260].rsplit(" ", 1)[0]
    return line


async def run_call(typed_continue: bool = False):
    """Voice-call loop: greet -> listen -> transcribe -> reply -> speak -> ... (silence fillers)."""
    global in_call
    loop = asyncio.get_running_loop()
    try:
        import voice
    except Exception as e:
        await call_broadcast("ended")
        await broadcast({"type": "error", "text": f"voice module unavailable: {e}"})
        in_call = False
        return

    if not typed_continue:
        await asyncio.sleep(0.6)
        opener = random.choice(CALL_OPENERS)
        await call_broadcast("thinking", text="connecting…")
        await tts_and_speak(opener)
    silence_fillers = 0
    mic_ok = await loop.run_in_executor(None, voice.mic_available)
    announced_no_mic = False
    while in_call:
        if not mic_ok:
            if not announced_no_mic:
                announced_no_mic = True
                await call_broadcast("listening", text="(no microphone — type in the call box)")
            await asyncio.sleep(0.5)
            continue

        # ---- listen
        await call_broadcast("listening", text=None)
        speech_events = asyncio.Queue()

        def on_ev(ev):
            try:
                loop.call_soon_threadsafe(speech_events.put_nowait, ev)
            except Exception:
                pass

        async def pump_events():
            while True:
                ev = await speech_events.get()
                if ev.get("type") == "speech_start":
                    await call_broadcast("listening", text="…")

        pump = asyncio.create_task(pump_events())
        try:
            wav_path = await loop.run_in_executor(
                None, lambda: voice.record_utterance(max_seconds=15.0, silence_sec=0.9, start_timeout=11.0, on_event=on_ev))
        except TimeoutError:
            wav_path = None
        except Exception as e:
            wav_path = None
            await broadcast({"type": "error", "text": f"mic error: {e}"})
            mic_ok = False
        finally:
            pump.cancel()
        if not in_call:
            break

        if not wav_path:
            # silence -> she fills it like a real bored girlfriend
            silence_fillers += 1
            if silence_fillers >= 4:
                bye = random.choice(CALL_ENDINGS)
                await tts_and_speak(bye)
                break
            filler = bank_pick("call_fillers", 1) or ["uhhh... hello?"]
            await tts_and_speak(filler[0])
            continue
        silence_fillers = 0

        # ---- transcribe
        await call_broadcast("thinking", text="…")
        try:
            heard = await loop.run_in_executor(None, voice.transcribe_file, wav_path)
        except Exception:
            heard = ""
        try:
            os.remove(wav_path)
        except Exception:
            pass
        heard = (heard or "").strip()
        if not heard or len(heard) < 2:
            await tts_and_speak(random.choice(["hmm? k bhaneko?", "uhh... k?"]))
            continue
        umsg = add_history("user", heard, kind="call")
        register_user_activity(heard)
        save_history()
        await broadcast({"type": "user_msg", "message": umsg})

        # ---- reply
        try:
            line = await call_generate(heard)
        except Exception as e:
            line = "hmm... sorry baby... mero dimaag le gardaena lol"
            await broadcast({"type": "error", "text": f"model error: {e}"})
        if not line:
            line = "hmm... k bhanne..."
        await tts_and_speak(line)

    in_call = False
    await call_broadcast("ended")
    save_state()


# ----------------------------------------------------------------------------- http handlers

async def index(request):
    return web.FileResponse(os.path.join(RENDERER_DIR, "index.html"), headers={"Cache-Control": "no-store"})


async def notify_page(request):
    return web.FileResponse(os.path.join(RENDERER_DIR, "notify.html"), headers={"Cache-Control": "no-store"})


async def api_health(request):
    st = await ollama_status()
    return web.json_response({"ok": True, "model_name": MODEL, **st, "in_call": in_call, "boot_ts": boot_ts})


async def api_state(request):
    return web.json_response({
        "settings": settings, "memory": memory, "in_call": in_call,
        "history_count": len(history), "state": {k: state.get(k) for k in ("stage", "busy_until", "last_user_ts", "last_her_ts", "proactive_count")},
    })


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=2 * 1024 * 1024)
    await ws.prepare(request)
    ws_clients.add(ws)
    try:
        await ws.send_str(json.dumps({"type": "history", "messages": history[-300:]}, ensure_ascii=False))
        await ws.send_str(json.dumps({"type": "settings", "settings": settings}, ensure_ascii=False))
        await ws.send_str(json.dumps({"type": "typing", "on": typing_state["on"], "label": typing_state["label"]}, ensure_ascii=False))
        if in_call:
            await ws.send_str(json.dumps({"type": "call_state", "state": "listening", "text": None, "audio_url": None}))
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except Exception:
                    continue
                if data.get("type") == "ping":
                    await ws.send_str('{"type":"pong"}')
    finally:
        ws_clients.discard(ws)
    return ws


async def api_send(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "bad json"}, status=400)
    text = str(data.get("text") or "").strip()
    if not text:
        return web.json_response({"error": "empty"}, status=400)
    text = text[:1500]
    msg = add_history("user", text, kind="chat")
    register_user_activity(text)
    save_history()
    save_state()
    await broadcast({"type": "user_msg", "message": msg})
    asyncio.create_task(handle_reply())
    return web.json_response({"ok": True})


async def api_new_chat(request):
    global history
    history = []
    save_history()
    state["stage"] = 0
    state["next_action_ts"] = now() + random.uniform(240, 540)
    save_state()
    await broadcast({"type": "history", "messages": []})
    return web.json_response({"ok": True})


async def api_settings(request):
    try:
        data = await request.json()
    except Exception:
        data = {}
    if "proactive" in data:
        settings["proactive"] = bool(data["proactive"])
        if settings["proactive"]:
            state["next_action_ts"] = now() + random.uniform(180, 420)
        save_state()
    if "quiet_hours" in data and isinstance(data["quiet_hours"], str):
        settings["quiet_hours"] = data["quiet_hours"]
    save_json(SETTINGS_FILE, settings)
    await broadcast({"type": "settings", "settings": settings})
    return web.json_response({"ok": True, "settings": settings})


async def api_memory(request):
    global memory
    if request.method == "POST":
        try:
            data = await request.json()
            if isinstance(data.get("facts"), list):
                memory["facts"] = [str(x)[:300] for x in data["facts"] if str(x).strip()]
                save_json(MEMORY_FILE, memory)
        except Exception:
            pass
    return web.json_response({"ok": True, "memory": memory})


async def api_call_start(request):
    global in_call, call_task
    if in_call:
        return web.json_response({"ok": True, "already": True})
    in_call = True
    call_task = asyncio.create_task(run_call())
    return web.json_response({"ok": True})


async def api_call_stop(request):
    global in_call
    in_call = False
    await call_broadcast("ended")
    return web.json_response({"ok": True})


async def api_call_say(request):
    """Typed line inside call mode: behaves as if the user spoke (no mic needed)."""
    global in_call, call_task
    try:
        data = await request.json()
    except Exception:
        data = {}
    text = str(data.get("text") or "").strip()[:500]
    if not text:
        return web.json_response({"error": "empty"}, status=400)
    was_in_call = in_call
    if call_task and not call_task.done():
        call_task.cancel()
        try:
            await call_task
        except BaseException:
            pass
    in_call = True
    call_task = asyncio.create_task(run_typed_call(text, first=not was_in_call))
    return web.json_response({"ok": True})


async def run_typed_call(user_text: str, first: bool = False):
    """Call mode driven by typed text (used for testing / when mic is unavailable)."""
    global in_call, call_task
    in_call = True
    try:
        if first:
            await asyncio.sleep(0.5)
            opener = random.choice(CALL_OPENERS)
            await call_broadcast("thinking", text="connecting…")
            await tts_and_speak(opener)
        await call_broadcast("thinking", text="…")
        umsg = add_history("user", user_text, kind="call")
        register_user_activity(user_text)
        save_history()
        await broadcast({"type": "user_msg", "message": umsg})
        try:
            line = await call_generate(user_text)
        except Exception as e:
            line = "hmm... sorry baby... k bhaneko?"
            await broadcast({"type": "error", "text": f"model error: {e}"})
        await tts_and_speak(line)
        # after speaking, restart mic loop if mic exists, else idle-listening
        if in_call:
            call_task = asyncio.create_task(run_call(typed_continue=True))
    except asyncio.CancelledError:
        pass


async def api_audio(request):
    aid = request.match_info.get("aid", "")
    data = audios.get(aid)
    if not data:
        return web.Response(status=404)
    return web.Response(body=data, content_type="audio/wav", headers={"Cache-Control": "no-store"})


# ----------------------------------------------------------------------------- app factory

def make_app():
    app = web.Application(client_max_size=4 * 1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_get("/notify.html", notify_page)
    app.router.add_static("/static/", RENDERER_DIR, show_index=False)
    app.router.add_get("/api/health", api_health)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/api/send", api_send)
    app.router.add_post("/api/new_chat", api_new_chat)
    app.router.add_post("/api/settings", api_settings)
    app.router.add_get("/api/memory", api_memory)
    app.router.add_post("/api/memory", api_memory)
    app.router.add_post("/api/call/start", api_call_start)
    app.router.add_post("/api/call/stop", api_call_stop)
    app.router.add_post("/api/call/say", api_call_say)
    app.router.add_get("/api/audio/{aid}.wav", api_audio)
    return app


async def on_startup(app):
    asyncio.create_task(scheduler_loop())


if __name__ == "__main__":
    webapp = make_app()
    webapp.on_startup.append(on_startup)
    web.run_app(webapp, host=HOST, port=PORT, print=None, access_log=None)
