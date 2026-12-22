#!/usr/bin/env python3
"""Merge the trained LoRA adapter into the base weights, export GGUF (q8_0) and (re)create Ollama model 'tubu'."""
import argparse
import json
import os
import subprocess
import sys
import time

import torch

sys.stdout.reconfigure(encoding="utf-8")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK_ROOT = os.environ.get("TUBU_WORK", os.path.join(REPO_ROOT, "work"))
BASE = os.environ.get("TUBU_BASE_MODEL", os.path.join(REPO_ROOT, "models", "base-0.8b-abliterated"))
ADAPTER = os.path.join(WORK_ROOT, "lora-tubu")
MERGED = os.path.join(WORK_ROOT, "merged-tubu")
GGUF = os.path.join(WORK_ROOT, "tubu-q8_0.gguf")
LLAMA_DIR = os.environ.get("LLAMA_DIR", os.path.join(REPO_ROOT, "tools", "llama_cpp"))
OLLAMA_NAME = "tubu"
MODELFILE = os.path.join(WORK_ROOT, "Modelfile.tubu")


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main():
    global OLLAMA_NAME, GGUF, MERGED
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default=ADAPTER)
    ap.add_argument("--skip-merge", action="store_true")
    ap.add_argument("--skip-convert", action="store_true")
    ap.add_argument("--skip-ollama", action="store_true")
    ap.add_argument("--outtype", default="q8_0")
    ap.add_argument("--ollama-name", default=OLLAMA_NAME)
    ap.add_argument("--gguf", default=GGUF)
    ap.add_argument("--merged", default=MERGED)
    args = ap.parse_args()
    OLLAMA_NAME, GGUF, MERGED = args.ollama_name, args.gguf, args.merged

    # ---------------- 1) merge LoRA into base weights
    if not args.skip_merge:
        from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
        from peft import PeftModel
        log("loading base model (float32)...")
        model = Qwen3_5ForConditionalGeneration.from_pretrained(BASE, dtype=torch.float32, low_cpu_mem_usage=True)
        log(f"loading adapter from {args.adapter} ...")
        model = PeftModel.from_pretrained(model, args.adapter)
        log("merging adapter into weights (merge_and_unload)...")
        model = model.merge_and_unload()
        # check that no LoRA modules remain
        lora_left = [n for n, _ in model.named_modules() if "lora_" in n]
        log(f"lora modules remaining after merge: {len(lora_left)}")
        log("saving merged HF model (bfloat16) -> " + MERGED)
        os.makedirs(MERGED, exist_ok=True)
        model = model.to(torch.bfloat16)
        model.save_pretrained(MERGED, max_shard_size="4GB")
        tok = AutoTokenizer.from_pretrained(BASE)
        tok.save_pretrained(MERGED)
        # copy auxiliary files needed by converter/tokenizer
        for fn in ("chat_template.jinja", "preprocessor_config.json", "video_preprocessor_config.json", "merges.txt", "vocab.json", "tokenizer.json"):
            src, dst = os.path.join(BASE, fn), os.path.join(MERGED, fn)
            if os.path.exists(src) and not os.path.exists(dst):
                with open(src, "rb") as f1, open(dst, "wb") as f2:
                    f2.write(f1.read())
        log("merged model saved.")
        del model
        torch.cuda.empty_cache() if torch.cuda.is_available() else None

    # ---------------- 2) convert to GGUF
    if not args.skip_convert:
        log(f"converting to GGUF ({args.outtype}) ...")
        cmd = [sys.executable, os.path.join(LLAMA_DIR, "convert_hf_to_gguf.py"), MERGED, "--outfile", GGUF, "--outtype", args.outtype]
        r = subprocess.run(cmd, cwd=LLAMA_DIR, capture_output=True, text=True)
        tail = "\n".join((r.stdout or "").splitlines()[-6:])
        log("converter rc=%d\n%s" % (r.returncode, tail))
        if r.returncode != 0:
            log("STDERR:\n" + (r.stderr or "")[-1500:])
            sys.exit(1)
        log(f"GGUF ready: {GGUF} ({os.path.getsize(GGUF)/1e9:.2f} GB)")

    # ---------------- 3) create Ollama model
    if not args.skip_ollama:
        modelfile = (
            f"FROM {GGUF}\n"
            "PARAMETER temperature 0.85\n"
            "PARAMETER top_p 0.95\n"
            "PARAMETER top_k 50\n"
            "PARAMETER repeat_penalty 1.06\n"
            "PARAMETER num_ctx 4096\n"
            'PARAMETER stop "<|im_end|>"\n'
        )
        with open(MODELFILE, "w", encoding="ascii") as f:
            f.write(modelfile)
        subprocess.run(["ollama", "rm", OLLAMA_NAME], capture_output=True, text=True, errors="replace")
        r = subprocess.run(["ollama", "create", OLLAMA_NAME, "-f", MODELFILE], capture_output=True, text=True, errors="replace")
        log("ollama create rc=%d | %s" % (r.returncode, (r.stdout or r.stderr or "").strip().splitlines()[-1:] ))
        if r.returncode != 0:
            log(r.stderr[-800:])
            sys.exit(1)
        log(f"Ollama model '{OLLAMA_NAME}' recreated from fine-tuned GGUF.")


if __name__ == "__main__":
    main()
