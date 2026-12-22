#!/usr/bin/env python3
"""Parse data_part*.txt (TuBu chat DSL) -> train.jsonl / val.jsonl with validation."""
import glob
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")

FORBIDDEN_HINDI = [
    r"\bhaan\b", r"\bkya\b", r"\byaar\b", r"\bbhai\b", r"\baccha\b", r"\bkaise\b",
    r"\bmujhe\b", r"\btum\b", r"\bkaro\b", r"\bnahi\b", r"\bmera\b", r"\btera\b",
    r"\bbas kar\b", r"\bkyun\b", r"\bkuch\b", r"\bhum\b", r"\baap\b", r"\bbaat\b", r"\bcheez\b",
    r"\bbohot\b", r"\bbahut\b", r"\bsuno\b", r"\bdekho\b", r"\bbatao\b", r"\bjaan\b", r"\bshayari\b",
]
CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")


def parse_file(path):
    convs = []
    with open(path, "r", encoding="utf-8-sig") as f:
        raw = f.read()
    blocks = re.split(r"^\s*===\s*$", raw, flags=re.M)
    for bi, block in enumerate(blocks):
        if not block.strip():
            continue
        conv, cur_role, cur_lines = [], None, []

        def flush():
            nonlocal cur_role, cur_lines
            if cur_role is None:
                return
            content = "\n".join(x for x in cur_lines if x.strip()).strip()
            if content:
                if conv and conv[-1]["role"] == cur_role:
                    conv[-1]["content"] += "\n" + content
                else:
                    conv.append({"role": cur_role, "content": content})
            cur_role, cur_lines = None, []

        for line in block.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("U:"):
                flush()
                cur_role = "user"
                cur_lines = [s[2:].strip()]
            elif s.startswith("A:"):
                if cur_role != "assistant":
                    flush()
                    cur_role = "assistant"
                cur_lines.append(s[2:].strip())
            else:
                raise ValueError(f"{os.path.basename(path)} block {bi}: bad line: {line!r}")
        flush()
        if not conv:
            continue
        if conv[0]["role"] != "user":
            raise ValueError(f"{os.path.basename(path)} block {bi}: must start with U")
        if conv[-1]["role"] != "assistant":
            raise ValueError(f"{os.path.basename(path)} block {bi}: must end with A")
        # merge consecutive same-role turns (defensive)
        merged = []
        for m in conv:
            if merged and merged[-1]["role"] == m["role"]:
                merged[-1]["content"] += "\n" + m["content"]
            else:
                merged.append(dict(m))
        convs.append({"messages": merged, "src": os.path.basename(path)})
    return convs


def main():
    files = sorted(glob.glob(os.path.join(HERE, "data_part*.txt")))
    all_convs, seen = [], set()
    for p in files:
        convs = parse_file(p)
        for c in convs:
            key = json.dumps(c["messages"], ensure_ascii=False, sort_keys=True)
            if key in seen:
                print("dup skipped:", c["messages"][0]["content"][:40])
                continue
            seen.add(key)
            all_convs.append(c)
    print("files:", [os.path.basename(f) for f in files])
    print("unique conversations:", len(all_convs))

    problems = []
    turn_count = sum(len(c["messages"]) for c in all_convs)
    a_turns = 0
    bubbles = 0
    chars = 0
    nepali_hits = 0
    name_hits = 0
    a_chars = 0
    bubble_lens = []
    for c in all_convs:
        for m in c["messages"]:
            text = m["content"]
            if CJK_RE.search(text):
                problems.append(("CJK", text[:60]))
            for pat in FORBIDDEN_HINDI:
                if re.search(pat, text, re.I):
                    problems.append(("hindi:" + pat, text[:80]))
            chars += len(text)
            if m["role"] == "assistant":
                a_turns += 1
                a_chars += len(text)
                bl = [b.strip() for b in text.split("\n") if b.strip()]
                bubbles += len(bl)
                bubble_lens.extend(len(b) for b in bl)
                if re.search(r"\b(baby|babe|sweetheart|honey)\b", text, re.I):
                    name_hits += 1
                if re.search(r"\b(ho|hoina|haa|kina|khai|la|hus|huss|sanchi|ramro|kasto|baby|momo)\b", text, re.I):
                    nepali_hits += 1
                if len(text) > 420:
                    problems.append(("long", text[:60]))
    print(f"total turns: {turn_count}, assistant turns: {a_turns}, bubbles: {bubbles}")
    print(f"avg bubbles per assistant turn: {bubbles / a_turns:.2f}, avg bubble chars: {sum(bubble_lens)/len(bubble_lens):.1f}, max bubble: {max(bubble_lens)}")
    print(f"assistant turns using a pet name: {name_hits}/{a_turns} ({100*name_hits/a_turns:.0f}%)")
    print(f"assistant turns with nepali-flavored words: {nepali_hits}/{a_turns} ({100*nepali_hits/a_turns:.0f}%)")
    print("problems:", len(problems))
    for p in problems[:25]:
        print("  !", p)

    # deterministic split: ~8% validation
    train, val = [], []
    for c in all_convs:
        h = int(hashlib.md5(json.dumps(c["messages"], ensure_ascii=False).encode()).hexdigest()[:8], 16)
        (val if h % 12 == 0 else train).append(c["messages"])
    out_dir = HERE
    os.makedirs(out_dir, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("val.jsonl", val)):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({"messages": r}, ensure_ascii=False) + "\n")
    print(f"wrote {len(train)} train / {len(val)} val -> {out_dir}")
    # rough token estimate: ~4 chars/token
    print(f"est. tokens per epoch (train): ~{int(sum(len(m['content']) for c in train for m in c) / 3.6)}")


if __name__ == "__main__":
    main()
