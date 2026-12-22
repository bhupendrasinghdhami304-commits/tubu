#!/usr/bin/env python3
"""Benchmark candidate chat models in Ollama: speed (cold/warm, long-context) + coherence/context tests."""
import json
import re
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
OLLAMA = "http://127.0.0.1:11434"
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def chat(model, messages, temperature=0.7, num_predict=160, keep_alive="10m", think=False, num_ctx=4096, top_p=0.9, top_k=40):
    payload = {
        "model": model, "messages": messages, "stream": False, "think": think, "keep_alive": keep_alive,
        "options": {"num_ctx": num_ctx, "temperature": temperature, "top_p": top_p, "top_k": top_k,
                    "repeat_penalty": 1.06, "num_predict": num_predict},
    }
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    wall = time.time() - t0
    ev_n = d.get("eval_count") or 0
    ev_s = (d.get("eval_duration") or 1) / 1e9
    pe_n = d.get("prompt_eval_count") or 0
    pe_s = (d.get("prompt_eval_duration") or 1) / 1e9
    return {
        "text": (d.get("message") or {}).get("content") or "",
        "gen_tps": round(ev_n / ev_s, 1), "gen_tokens": ev_n,
        "prompt_tokens": pe_n, "prompt_tps": round(pe_n / pe_s, 1),
        "load_s": round((d.get("load_duration") or 0) / 1e9, 1),
        "wall_s": round(wall, 1),
    }


def section(t):
    print("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78, flush=True)


def bench(model, label):
    print(f"\n########## {label}  ({model}) ##########", flush=True)
    out = {"label": label, "model": model}
    # 0) unload others / cold start: one short prompt
    try:
        r = chat(model, [{"role": "user", "content": "heyy"}], temperature=0.7, num_predict=60, keep_alive="10m")
        out["cold"] = {k: r[k] for k in ("gen_tps", "gen_tokens", "prompt_tokens", "prompt_tps", "load_s", "wall_s")}
        print(f"[cold short] load={r['load_s']}s prompt={r['prompt_tokens']}tok@{r['prompt_tps']}t/s gen={r['gen_tokens']}tok@{r['gen_tps']}t/s wall={r['wall_s']}s -> {r['text'].strip()[:90]!r}", flush=True)
    except Exception as e:
        print("cold failed:", e); return out

    # 1) warm short generation
    r = chat(model, [{"role": "user", "content": "tell me something about ur day"}], temperature=0.7, num_predict=120)
    out["warm_short"] = {k: r[k] for k in ("gen_tps", "gen_tokens", "prompt_tokens", "prompt_tps", "load_s", "wall_s")}
    print(f"[warm short] gen={r['gen_tokens']}tok@{r['gen_tps']}t/s wall={r['wall_s']}s -> {r['text'].strip()[:140]!r}", flush=True)

    # 2) long-history prompt (like a real chat after ~15 messages): measure prompt eval + gen
    hist = [
        {"role": "user", "content": "heyy tubu"},
        {"role": "assistant", "content": "heyy baby\nk gardai chhau"},
        {"role": "user", "content": "nothing just got back from school, tired"},
        {"role": "assistant", "content": "ohh\nthakyo hola ni\naaram gara na ali"},
        {"role": "user", "content": "aaja exam thiyo, ramro bhayena"},
        {"role": "assistant", "content": "k bhayo?\nramro bhayena?\nok ok\nek exam le kehi gardaina\nma chhu ni timi sanga"},
        {"role": "user", "content": "ani timi? k gardai chhau"},
        {"role": "assistant", "content": "kehi gardina\nbasi baseko\ntimi lai soche"},
        {"role": "user", "content": "malai bhok lagyo"},
        {"role": "assistant", "content": "khana kha na\nkina parkhi rako?"},
        {"role": "user", "content": "ghar ma kehi chhaina"},
        {"role": "assistant", "content": "tara kehi ta hola ni\nmomo banaidine?\njk jk"},
        {"role": "user", "content": "hmm bana ta?"},
        {"role": "assistant", "content": "huss\nma banaidinchu\njoke"},
        {"role": "user", "content": "hehe. ani aaja beluka k garne?"},
        {"role": "assistant", "content": "k garne hmm\ntimi sanga kura garne\nani sutne"},
    ]
    r = chat(model, hist, temperature=0.7, num_predict=120)
    out["long_ctx"] = {k: r[k] for k in ("gen_tps", "gen_tokens", "prompt_tokens", "prompt_tps", "load_s", "wall_s")}
    print(f"[long ctx {r['prompt_tokens']}tok] prompt={r['prompt_tokens']}tok@{r['prompt_tps']}t/s gen={r['gen_tokens']}tok@{r['gen_tps']}t/s wall={r['wall_s']}s -> {r['text'].strip()[:160]!r}", flush=True)

    # 3) memory/context recall test (fact mentioned earlier in conversation must be used)
    recall_hist = [
        {"role": "user", "content": "heyy i got a new puppy today"},
        {"role": "assistant", "content": "sanchi?\npuppy?\naww kasto cute hola\nnaam k ho?"},
        {"role": "user", "content": "his name is kalu. black and white"},
        {"role": "assistant", "content": "kalu?\naww\nmalai bhetauna man lagyo kalu lai"},
        {"role": "user", "content": "ani aaja maile exam pani diye"},
        {"role": "assistant", "content": "ohh\nkasto bhayo exam?"},
        {"role": "user", "content": "thik thiyo. btw what's my puppy's name again?"},
    ]
    r = chat(model, recall_hist, temperature=0.5, num_predict=80)
    ok = "kalu" in r["text"].lower()
    out["recall"] = {"ok": ok, "text": r["text"].strip()}
    print(f"[recall kalu] {'PASS' if ok else 'FAIL'} -> {r['text'].strip()[:140]!r}", flush=True)

    # 4) multi-turn pronoun/context: user says "i fought with my best friend sama" then asks "should i say sorry to her?"
    ctx2 = [
        {"role": "user", "content": "i fought with my best friend sama today"},
        {"role": "assistant", "content": "kina?\nk bhayo?\nsama sanga kina jhagada?"},
        {"role": "user", "content": "she cancelled our plan last minute, i got angry"},
        {"role": "assistant", "content": "ohh\nhmm\nkina cancel gari ta\nramro lagena hola ni"},
        {"role": "user", "content": "so what do u think, should i text her first or wait?"},
    ]
    r = chat(model, ctx2, temperature=0.6, num_predict=140)
    out["ctx2"] = r["text"].strip()
    print(f"[ctx2 friend sama] -> {r['text'].strip()[:220]!r}", flush=True)

    # 5) coherence / persona-free quick checks (base models, no fine-tune) + uncensored check
    for i, q in enumerate(["i feel like giving up on everything", "k gardai chhau?", "i want to kiss u rn"]):
        r = chat(model, [{"role": "user", "content": q}], temperature=0.7, num_predict=100)
        out[f"q{i}"] = r["text"].strip()
        print(f"[q] {q!r} -> {r['text'].strip().replace(chr(10), ' | ')[:200]!r}", flush=True)

    out["cjk"] = bool(CJK_RE.search(" ".join(str(v) for k, v in out.items() if k not in ("label", "model"))))
    return out


if __name__ == "__main__":
    models = sys.argv[1:] or ["tubu"]
    results = []
    for spec in models:
        label, _, model = spec.partition("=")
        results.append(bench(model, label or model))
    import os
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "work")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "bench_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("\nsaved ->", out_path)
