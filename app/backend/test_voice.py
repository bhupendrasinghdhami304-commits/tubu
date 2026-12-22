#!/usr/bin/env python3
"""Self-test for voice.py: TTS -> WAV -> STT roundtrip + mic availability (must not crash without a mic)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
import voice


def main():
    print("mic available:", voice.mic_available())
    t0 = time.time()
    wav = voice.synthesize_to_wav_bytes("uhhh... hi baby... i missed u today")
    print(f"TTS ok: {len(wav)} bytes in {time.time() - t0:.2f}s")
    t0 = time.time()
    txt = voice.transcribe_wav_bytes(wav)
    print(f"STT roundtrip ({time.time() - t0:.2f}s): {txt!r}")
    assert any(w in txt.lower() for w in ("hi", "missed", "today")), "STT roundtrip failed"
    print("voice self-test OK")


if __name__ == "__main__":
    main()
