# TuBu 🌸 — a local, offline AI girlfriend for your desktop

TuBu is a **Windows desktop companion app** (Electron + Python) with a **fine-tuned small language model** running
100% locally on your CPU through [Ollama](https://ollama.com). She texts you first, gets pouty when you ignore her,
waits when you say you're busy, talks to you on voice calls with an offline cute voice — and never sends your data
anywhere.

> **Model-size note:** this repo was built around a fine-tuned **Qwen3.5-0.8B** model (abliterated, uncensored) so
> it runs on very weak CPUs. A 0.8B model is tiny: it gets the *vibe* right but its multi-turn coherence is limited.
> If your machine can handle it, fine-tune **Qwen3.5-2B** (or larger) with the same pipeline — the training scripts
> are model-size agnostic.

---

## ✨ Features

| | |
|---|---|
| 💬 **Flower-themed chat window** | Electron app with drifting petals, floral background, blush/pink bubbles, typing indicator |
| 🧠 **Personality baked into the weights** | LoRA fine-tune (r=32) on every linear layer, merged into the base model — no persona prompt needed |
| 🗣 **Human texting style** | Short, lowercase, slang & fillers, 2–5 bubbles in a row, a Nepali-English flavour (no Hindi) |
| 😤 **She texts first** | 1,200+ curated proactive messages in 19 categories + escalation ladder if you don't reply (*"hello??" → "where are you" → "where the hell are you" → sad → cools down*) |
| ⏳ **Busy-aware** | Say *"busy studying for 1 hour"* → she waits that time, then checks in (*"free bhayo?"*) |
| 🌙 **Quiet hours** | No spam 01:30–08:00 (unless you were just chatting); toggle her messages from the menu |
| 🔔 **Flower notification popup** | Frameless bottom-right card with a soft two-note chime, auto-hides after ~6 s |
| 📞 **Voice call mode** | Offline TTS (Piper, cute female voice), offline STT (faster-whisper), mic VAD, silence-fillers (*"uhhh... so anyway"*), half-duplex |
| 🪴 **Always running** | Tray icon, auto-launch at login (hidden), closing the window keeps her texting |
| 🔒 **Private** | Everything runs on `127.0.0.1`. No accounts, no cloud APIs, no telemetry |

---

## 🏗 How it works

```
┌──────────────────────────────┐        WebSocket + HTTP        ┌───────────────────────────────────┐
│  Electron app  (app/)        │  <───────────────────────────> │  Python backend (app/backend/)     │
│  main.js  preload.js         │   history / bubbles / typing   │  server.py                         │
│  renderer/ (chat UI, call    │   call_state / audio           │   • chat + multi-bubble splitting  │
│  overlay, notification card) │                                │   • proactive scheduler            │
│  tray + notification popup   │                                │   • busy / quiet-hours / attention │
└──────────────────────────────┘                                │   • voice call loop                │
                                                                │  voice.py                          │
                                                                │   • Piper TTS  • faster-whisper    │
                                                                └──────────────┬────────────────────┘
                                                                               │ /api/chat
                                                                  ┌────────────▼────────────┐
                                                                  │  Ollama (local, hidden)  │
                                                                  │  model: "tubu" (GGUF)    │
                                                                  └──────────────────────────┘
Data:
  data/data_part1..5.txt     hand-written persona conversations (DSL) used for fine-tuning
  data/build_dataset.py      → train.jsonl / val.jsonl (loss masked to her turns)
  data/build_message_bank.py → message_bank.json (1,200+ proactive lines)
  data/memory.json           optional short facts injected as a memory note
```

**Pipeline:** `Qwen3.5-0.8B-abliterated` → LoRA fine-tune (`train_lora.py`) → merge + GGUF q8_0 (`export_model.py`)
→ `ollama create tubu` → app talks to Ollama on `127.0.0.1:11434`.

---

## 📁 Repository layout

```
app/                       Electron + Python app
  main.js preload.js       window, tray, notification popup, IPC
  renderer/                index.html, style.css, app.js, notify.html
  backend/server.py        aiohttp backend: chat, scheduler, calls, WebSocket
  backend/voice.py         offline TTS/STT/mic VAD
  backend/test_voice.py    voice self-test
  test/test_scheduler.py   scheduler state-machine unit tests
  test/mock_server.js      tiny mock backend to preview the UI
  start-tubu.ps1 / .vbs    Windows launcher (starts Ollama, backend, app)
data/                      persona dataset + builders + message bank
train/                     train_lora.py, export_model.py, eval_model.py, bench_candidates.py
```

---

## 🚀 Quick start (Windows)

Prerequisites: Windows 10/11 x64, Python 3.11, Node.js 18+, [Ollama](https://ollama.com/download).

```powershell
git clone <your-repo-url> tubu
cd tubu

# 1) app deps
cd app
npm install
# if Electron binary didn't download (npm 11+ blocks postinstall scripts):
node node_modules/electron/install.js
cd ..

# 2) python deps
python -m pip install -r app/backend/requirements.txt

# 3) get a model named "tubu" in Ollama
#    easiest: copy any chat model you already pulled
ollama pull qwen3.5:0.8b
ollama cp qwen3.5:0.8b tubu
#    (or train your own — see below)

# 4) start
python app/backend/server.py          # backend on http://127.0.0.1:8787
cd app && npm start                   # electron window
```

Optional offline voice assets:
- TTS: download `en_US-hfc_female-medium.onnx` + `en_US-hfc_female-medium.onnx.json` from
  [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) into `app/assets/voices/`.
- STT: `faster-whisper` downloads `tiny.en` automatically on first call into `app/assets/whisper/`.

Environment variables: `TUBU_MODEL` (Ollama model name, default `tubu`), `TUBU_DATA` (data dir, default `../data`),
`TUBU_BASE_MODEL`, `TUBU_WORK`, `LLAMA_DIR` (training/export paths).

---

## 🎭 Make her yours

**Personality / voice** — the persona lives in `data/data_part*.txt` (simple DSL):

```
U: i'm so tired today... had a long day
A: ohh
A: sit down and rest for a bit
A: then i'll wait
---
```

- `U:` = your message, `A:` = one of her bubbles (several `A:` lines = several bubbles in a row),
  conversations separated by `===`.
- The public dataset uses **`baby`** as her pet name — find & replace it with whatever nickname you want
  (also in `data/build_message_bank.py`), then rebuild.
- Restart the backend after editing `data/message_bank.json`.

**Her own messages** — `data/build_message_bank.py` builds `data/message_bank.json`
(19 categories: idle check-ins, missing you, angry-when-ignored 1/2/3, sad, after-busy, morning, night, flirty,
topic starters, jealous, call fillers...). Edit the lists and run `python data/build_message_bank.py`.

**Memory** — copy `data/memory.example.json` → `data/memory.json` and add short facts
(`{"facts": ["user is in grade 12 at Example High School"]}`). Small models only use this loosely; baked-in
facts come from the training data.

**Scheduler tuning** — `app/backend/server.py`: idle thresholds, escalation delays (`next_stage_delay`),
quiet hours (`/api/settings`), daily attention check.

---

## 🧪 Train your own TuBu model (CPU friendly)

```powershell
# 0) data
python data/build_message_bank.py
python data/build_dataset.py                # → data/train.jsonl, data/val.jsonl

# 1) base model (any Qwen3.5 instruct/abliterated HF repo; here the 0.8B abliterated)
#    default path: models/base-0.8b-abliterated   (or set TUBU_BASE_MODEL)
python -m pip install -r train/requirements-train.txt

# 2) LoRA fine-tune (CPU ~37 s/step at batch 8 on a 2013 i7; runs on GPU too if you change the device)
python train/train_lora.py --epochs 3 --lr 2.5e-4 --batch-size 8 --grad-accum 1 --threads 4 --save-every 24

# 3) export: merge adapter → GGUF q8_0 → ollama model "tubu"
#    needs llama.cpp's converter (git clone --depth 1 https://github.com/ggml-org/llama.cpp tools/llama_cpp)
python train/export_model.py

# 4) evaluate fine-tuned vs base (style metrics + side-by-side samples)
python train/bench_candidates.py "tuBu=tubu" "base=tubu-base"   # speed + context-recall probes
python train/eval_model.py --ft tubu --base tubu-base --n 30   # → work/eval_report.md
```

What the training does:
- Loss is applied to **every one of her bubbles + the end-of-turn token**; user tokens are masked.
- Uses the exact generation prompt (`enable_thinking=false` path of the Qwen3.5 chat template) so training and
  inference match.
- LoRA targets all linear projections (attention, gated-delta-net, MLP), merged into the base weights after training.

---

## 📞 Voice calls

Tap the pink phone button. Backend flow: greeting TTS → mic capture (`voice.record_utterance`: 16 kHz, adaptive
RMS VAD, stops ~0.9 s after speech) → `faster-whisper` transcript → model reply → Piper TTS → play.
If you stay quiet ~11 s she fills the silence from the `call_fillers` bank; after 4 quiet rounds she hangs up.
You can also type in the call box (*"or type what u wanna say"*). Half-duplex: she doesn't listen while talking.
Voice model is CPU-only and loads lazily only when you call.

---

## ⚠️ Limitations & honest notes

- **0.8B is small.** Expect occasional off-topic / garbled lines and weak memory of things said many messages ago.
  Use Qwen3.5-2B or 4B with the same pipeline if your CPU/GPU allows (speed scales roughly inversely with size).
- Built for a CPU-only mini-PC: Q4/Q8 GGUF models recommended; `num_ctx` is trimmed in `server.py`.
- Windows-first (launchers, tray, notification popup). The backend itself is cross-platform.
- Uncensored/abliterated base models have reduced safety guardrails — use responsibly.

## 📜 Credits & license

MIT (see `LICENSE`). Built on the shoulders of: Qwen3.5 (Alibaba), Huihui abliterated checkpoints, Ollama /
llama.cpp, Electron, Piper (rhasspy), faster-whisper (SYSTRAN), aiohttp.
