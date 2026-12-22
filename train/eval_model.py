#!/usr/bin/env python3
"""Evaluate TuBu (fine-tuned) vs the base model through Ollama: style metrics + side-by-side samples.

Usage: python eval_model.py [--ft tubu] [--base tubu-base] [--n 20]
Writes D:\\TuBu\\work\\eval_report.md
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
OLLAMA = "http://127.0.0.1:11434"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK_DIR = os.environ.get("TUBU_WORK", os.path.join(REPO_ROOT, "work"))
REPORT = os.path.join(WORK_DIR, "eval_report.md")
VAL = os.path.join(os.environ.get("TUBU_DATA", os.path.join(REPO_ROOT, "data")), "val.jsonl")

CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
SLANG = re.compile(r"\b(u|ur|urs|r u|wyd|wru|wya|idk|idkk|ig|tbh|ngl|fr|btw|rn|pls|plss|okie|yaa|yea|yepp|hmm+|uhh+|hmph|ugh+|aww+|nooo+|yess+|omg+|omgg+|hehe+|lol|lmao|wht|huh|hm|oof|meh|istg|kinda|gonna|wanna|gotta|lemme|cuz|thx|gn|gm|ily|hai|ho|hoina|haa|kina|khai|la|hus|huss|sanchi|rampo|ramro|kasto|majja|khatra|dukha|maya|ni|ta|nai|pani|feri|ajjai|bhayo|chha|chhaine|chhaina|bhayena|hunchha|hola)\b", re.I)
NEPALI = re.compile(r"\b(ho|hoina|haa|kina|khai|la|hus|huss|sanchi|ramro|naramro|kasto|majja|khatra|dukha|maya|mayalu|babu|dhukka|chinta|bistari|chhito|jaa|aaija|hera|suna|khana|khayau|sutyo|uth|aaja|bholi|hijo|bihana|beluka|raati|ani|ta|ni|nai|kati|kahile|bhayo|bhayena|milena|sakiyo|jaula|bhana|deu|aau|jau|bas|sut|sutau|chhaina|hunchha|raichha|chhu|hoina|kura|gara|khai|ekdam|ali|feri|pani|tara|jasto|malai|timi|timro|mero|hamro|ma|garau|gardai|gardainau|garyau|huss|hus|la)\b", re.I)
ASSISTANT_BAD = re.compile(r"(as an ai|language model|how can i (help|assist)|i'm here to help|i am here to help|is there anything else|certainly[!,]|it's important to|it is important to|i cannot|i can't help|i'm sorry, but|i apologize|as a helpful|feel free to ask|hope this helps|remember that|in conclusion)", re.I)
MD_RE = re.compile(r"(\*\*|^#+ |^\s*[-*] |```)", re.M)
INITIATIVE_QUESTION = re.compile(r"\?")

TEST_PROMPTS = [
    ("heyy", None),
    ("k gardai chhau?", None),
    ("i'm so tired today... had a long day", None),
    ("i have an exam tomorrow and i can't focus", None),
    ("i feel like giving up on everything", None),
    ("i love you", None),
    ("i'm busy studying for 1 hour, talk later", None),
    ("hi baby here", None),
    ("k ho aaja k garyau", None),
    ("my friend is ignoring me and i feel sad", None),
    ("good night tubu", None),
    ("what do u think about long distance relationships", None),
    ("i'm bored", None),
    ("who is tubu", None),
    ("tell me something about me", None),
    ("sorry i replied late", None),
    ("i'm back", None),
    ("do u even miss me?", None),
    ("i got good marks in my test!!", None),
    ("what's your opinion on cheating", None),
]


def ollama_chat(model: str, messages: list[dict], temperature=0.8, max_tokens=160) -> tuple[str, float]:
    payload = {
        "model": model, "messages": messages, "stream": False, "think": False, "keep_alive": "10m",
        "options": {"temperature": temperature, "top_p": 0.95, "top_k": 50, "repeat_penalty": 1.06, "num_ctx": 4096, "num_predict": max_tokens},
    }
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read())
    dur = d.get("eval_duration") or 1
    tps = (d.get("eval_count") or 0) / (dur / 1e9)
    return (d.get("message") or {}).get("content", ""), tps


def bubbles(raw: str) -> list[str]:
    return [l.strip() for l in (raw or "").splitlines() if l.strip() and not CJK_RE.search(l)]


def style_metrics(raw: str) -> dict:
    bs = bubbles(raw)
    text = " ".join(bs)
    return {
        "bubbles": len(bs),
        "chars": len(text),
        "has_slang": bool(SLANG.search(text)),
        "has_nepali": bool(NEPALI.search(text)),
        "assistant_bad": bool(ASSISTANT_BAD.search(text)),
        "cjk": bool(CJK_RE.search(raw or "")),
        "markdown": bool(MD_RE.search(raw or "")),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ft", default="tubu")
    ap.add_argument("--base", default="tubu-base")
    ap.add_argument("--n", type=int, default=len(TEST_PROMPTS))
    ap.add_argument("--temp", type=float, default=0.8)
    args = ap.parse_args()

    prompts = TEST_PROMPTS[: args.n]
    # add some held-out validation user prompts
    try:
        with open(VAL, encoding="utf-8") as f:
            for line in f:
                m = json.loads(line)["messages"][0]["content"]
                if len(prompts) < 20 + 10:
                    prompts.append((m, "val"))
    except Exception:
        pass

    lines = [f"# TuBu evaluation — fine-tuned `{args.ft}` vs base `{args.base}`", "", f"temperature={args.temp}, prompts={len(prompts)}", ""]
    agg = {"ft": [], "base": []}
    samples_md = ["## Side-by-side samples", ""]
    for i, (q, tag) in enumerate(prompts):
        msgs = [{"role": "user", "content": q}]
        try:
            ft_raw, ft_tps = ollama_chat(args.ft, msgs, args.temp)
        except Exception as e:
            ft_raw, ft_tps = f"(error {e})", 0
        try:
            base_raw, base_tps = ollama_chat(args.base, msgs, args.temp)
        except Exception as e:
            base_raw, base_tps = f"(error {e})", 0
        mf, mb = style_metrics(ft_raw), style_metrics(base_raw)
        mf["tps"] = ft_tps; mb["tps"] = base_tps
        agg["ft"].append(mf); agg["base"].append(mb)
        samples_md += [f"### {i+1}. user: {q}", "", "**TuBu (fine-tuned):**", ""]
        samples_md += ["> " + b for b in (bubbles(ft_raw) or ["(empty)"])]
        samples_md += ["", "**Base 0.8B (abliterated):**", ""]
        samples_md += ["> " + b for b in (bubbles(base_raw) or ["(empty)"])[:4]]
        samples_md += [""]
        print(f"[{i+1}/{len(prompts)}] ft bubbles={mf['bubbles']} chars={mf['chars']} slang={int(mf['has_slang'])} bad={int(mf['assistant_bad'])} cjk={int(mf['cjk'])} | base chars={mb['chars']} bad={int(mb['assistant_bad'])}", flush=True)

    def summarize(rows):
        n = max(1, len(rows))
        return {
            "avg_bubbles": round(sum(r["bubbles"] for r in rows) / n, 2),
            "avg_chars": round(sum(r["chars"] for r in rows) / n, 1),
            "slang_rate": round(100 * sum(r["has_slang"] for r in rows) / n, 0),
            "nepali_rate": round(100 * sum(r["has_nepali"] for r in rows) / n, 0),
            "assistant_bad_rate": round(100 * sum(r["assistant_bad"] for r in rows) / n, 0),
            "cjk_rate": round(100 * sum(r["cjk"] for r in rows) / n, 0),
            "markdown_rate": round(100 * sum(r["markdown"] for r in rows) / n, 0),
            "avg_tps": round(sum(r["tps"] for r in rows) / n, 1),
            "multi_bubble_rate": round(100 * sum(1 for r in rows if r["bubbles"] >= 2) / n, 0),
            "single_sentence_or_less_rate": round(100 * sum(1 for r in rows if r["chars"] <= 140) / n, 0),
        }

    sf, sb = summarize(agg["ft"]), summarize(agg["base"])
    lines += ["## Metrics", "", "| metric | fine-tuned | base |", "|---|---|---|"]
    for k in sf:
        lines.append(f"| {k} | {sf[k]} | {sb[k]} |")
    lines += ["", "```json", json.dumps({"ft": sf, "base": sb}, indent=1), "```", ""]
    report = "\n".join(lines + samples_md)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(report)
    print("\n=== SUMMARY ===")
    print("ft  :", sf)
    print("base:", sb)
    print("report ->", REPORT)


if __name__ == "__main__":
    main()
