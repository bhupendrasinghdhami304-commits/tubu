#!/usr/bin/env python3
"""LoRA fine-tune of Huihui-Qwen3.5-0.8B-abliterated into TuBu (CPU, float32).

Loss is applied to every assistant turn (all bubbles + <|im_end|>), masked out for user turns.
The final assistant turn uses the exact generation prompt (think-mode disabled) so the
trained behaviour matches what the model sees at chat time.
"""
import argparse
import json
import math
import os
import random
import sys
import time

import torch

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("TUBU_BASE_MODEL", os.path.join(REPO_ROOT, "models", "base-0.8b-abliterated"))
DATA_DIR = os.environ.get("TUBU_DATA", os.path.join(REPO_ROOT, "data"))
WORK_DIR = os.environ.get("TUBU_WORK", os.path.join(REPO_ROOT, "work"))
ADAPTER_DIR = os.path.join(WORK_DIR, "lora-tubu")
LOG_PATH = os.path.join(WORK_DIR, "train_log.txt")

THINK_PREFIX = "<|im_start|>assistant\n<think>\n\n</think>\n\n"
HIST_PREFIX = "<|im_start|>assistant\n"
USER_WRAP = "<|im_start|>user\n{}<|im_end|>\n"
END = "<|im_end|>\n"


def log(msg, also_file=True):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    if also_file:
        os.makedirs(WORK_DIR, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def build_parts(msgs):
    parts = []  # (text, is_train)
    for idx, m in enumerate(msgs):
        if m["role"] == "user":
            parts.append((USER_WRAP.format(m["content"]), False))
        else:
            parts.append((THINK_PREFIX if idx == len(msgs) - 1 else HIST_PREFIX, False))
            parts.append((m["content"] + END, True))
    return parts


def encode_parts(parts, tokenizer):
    full = "".join(t for t, _ in parts)
    enc = tokenizer(full, add_special_tokens=False, return_offsets_mapping=True)
    ids, offsets = enc["input_ids"], enc["offset_mapping"]
    spans, pos = [], 0
    for t, train in parts:
        if train:
            spans.append((pos, pos + len(t)))
        pos += len(t)
    labels = []
    for (s, e), tid in zip(offsets, ids):
        labels.append(tid if any(a <= s < b for a, b in spans) else -100)
    return full, ids, labels


def load_examples(tokenizer, path, max_len):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line)["messages"])

    examples, skipped = [], 0
    for msgs in rows:
        full, ids, labels = encode_parts(build_parts(msgs), tokenizer)
        if len(ids) > max_len:
            skipped += 1
            continue
        if any(l != -100 for l in labels):
            examples.append({"input_ids": ids, "labels": labels})
    return examples, skipped


def verify_encoding(tokenizer, path):
    """Make sure our piece-wise text equals apply_chat_template output exactly."""
    ok_all = True
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(l)["messages"] for l in f if l.strip()][:50]
    for msgs in rows:
        ref = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False)
        ours = "".join(t for t, _ in build_parts(msgs))
        if ref != ours:
            ok_all = False
            print("MISMATCH:\n ref:", repr(ref[:200]), "\n ours:", repr(ours[:200]))
            break
    print(f"text check vs chat template (50 samples): {'OK' if ok_all else 'MISMATCH'}")
    return ok_all


def make_collate(pad_id):
    def collate(batch):
        maxlen = max(len(x["input_ids"]) for x in batch)
        input_ids = torch.full((len(batch), maxlen), pad_id, dtype=torch.long)
        labels = torch.full((len(batch), maxlen), -100, dtype=torch.long)
        attn = torch.zeros((len(batch), maxlen), dtype=torch.long)
        for i, x in enumerate(batch):
            n = len(x["input_ids"])
            input_ids[i, :n] = torch.tensor(x["input_ids"], dtype=torch.long)
            labels[i, :n] = torch.tensor(x["labels"], dtype=torch.long)
            attn[i, :n] = 1
        return {"input_ids": input_ids, "attention_mask": attn, "labels": labels}
    return collate


def build_batches(examples, batch_size, seed):
    order = list(range(len(examples)))
    rnd = random.Random(seed)
    rnd.shuffle(order)
    batches = []
    for i in range(0, len(order), batch_size):
        idx = order[i:i + batch_size]
        # sort by length to reduce padding
        idx.sort(key=lambda j: len(examples[j]["input_ids"]))
        batches.append([examples[j] for j in idx])
    return batches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--alpha", type=int, default=64)
    ap.add_argument("--batch-size", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--max-len", type=int, default=448)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--bench", type=int, default=0, help="only run N steps to measure speed then exit")
    ap.add_argument("--warmup-steps", type=int, default=6)
    ap.add_argument("--save-every", type=int, default=0, help="save adapter every N optimizer steps (0=epoch only)")
    ap.add_argument("--no-gc", action="store_true", help="disable gradient checkpointing (faster, more RAM)")
    ap.add_argument("--adapter-init", default="", help="path to an existing PEFT adapter dir to continue training from")
    ap.add_argument("--out-dir", default="", help="where to save the adapter (default WORK_DIR/lora-tubu)")
    args = ap.parse_args()

    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    random.seed(args.seed)

    from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
    from peft import LoraConfig, get_peft_model

    log(f"=== TuBu LoRA training: epochs={args.epochs} lr={args.lr} rank={args.rank} bs={args.batch_size}x{args.grad_accum} threads={args.threads} ===", also_file=not args.bench)

    tok = AutoTokenizer.from_pretrained(BASE)
    train_path = os.path.join(DATA_DIR, "train.jsonl")
    val_path = os.path.join(DATA_DIR, "val.jsonl")
    verify_encoding(tok, train_path)

    t0 = time.time()
    train_ex, sk = load_examples(tok, train_path, args.max_len)
    val_ex, skv = load_examples(tok, val_path, args.max_len)
    lens = sorted(len(x["input_ids"]) for x in train_ex)
    log(f"data: train={len(train_ex)} (skipped>{args.max_len}: {sk}) val={len(val_ex)} (skipped {skv}) | tokens/epoch={sum(lens)} avg={sum(lens)//len(lens)} p50={lens[len(lens)//2]} max={lens[-1]} | load {time.time()-t0:.1f}s", also_file=not args.bench)

    t0 = time.time()
    model = Qwen3_5ForConditionalGeneration.from_pretrained(BASE, dtype=torch.float32, low_cpu_mem_usage=True)
    log(f"model loaded in {time.time()-t0:.1f}s, params={sum(p.numel() for p in model.parameters())/1e6:.1f}M", also_file=not args.bench)

    # sanity: forward kwargs accepted?
    targets = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj",
               "in_proj_qkv", "in_proj_z", "in_proj_a", "in_proj_b", "out_proj", "in_proj"]
    lora_cfg = LoraConfig(r=args.rank, lora_alpha=args.alpha, lora_dropout=0.05, bias="none",
                          task_type="CAUSAL_LM", target_modules=targets,
                          exclude_modules=["vision_tower", "visual", "multi_modal_projector"])
    model = get_peft_model(model, lora_cfg)
    out_dir = args.out_dir or ADAPTER_DIR
    if args.adapter_init:
        from safetensors.torch import load_file
        from peft import set_peft_model_state_dict
        sd = load_file(os.path.join(args.adapter_init, "adapter_model.safetensors"))
        res = set_peft_model_state_dict(model, sd)
        log(f"resumed adapter weights from {args.adapter_init}: loaded {len(sd)} tensors, unexpected={len(getattr(res, 'unexpected_keys', []))}", also_file=not args.bench)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    log(f"LoRA: r={args.rank} alpha={args.alpha} trainable={trainable/1e6:.2f}M / total={total/1e6:.1f}M ({100*trainable/total:.2f}%)", also_file=not args.bench)

    model.config.use_cache = False
    if not args.no_gc and hasattr(model, "gradient_checkpointing_enable"):
        try:
            model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        except Exception as e:
            log("gradient checkpointing enable failed: " + repr(e), also_file=False)
    model.train()

    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    collate = make_collate(pad_id)

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr, weight_decay=0.01, betas=(0.9, 0.95))
    steps_per_epoch = math.ceil(len(train_ex) / (args.batch_size * args.grad_accum))
    total_steps = steps_per_epoch * args.epochs
    warmup = min(args.warmup_steps, max(1, total_steps // 10))

    def lr_lambda(step):
        if step < warmup:
            return step / max(1, warmup)
        prog = (step - warmup) / max(1, total_steps - warmup)
        return 0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, prog)))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_lambda)

    def evaluate():
        model.eval()
        losses, ntok = 0.0, 0
        with torch.no_grad():
            for i in range(0, len(val_ex), 2):
                b = collate(val_ex[i:i + 2])
                out = model(**b)
                n = int((b["labels"] != -100).sum())
                losses += out.loss.item() * n
                ntok += n
        model.train()
        return losses / max(1, ntok)

    opt.zero_grad(set_to_none=True)
    global_step = 0
    stop = False
    best_val = None
    run_t0 = time.time()
    window_tokens, window_t0 = 0, time.time()
    for epoch in range(1, args.epochs + 1):
        batches = build_batches(train_ex, args.batch_size, args.seed + epoch)
        ep_t0, ep_tokens, ep_loss, ep_steps = time.time(), 0, 0.0, 0
        for bi, batch in enumerate(batches):
            b = collate(batch)
            out = model(**b)
            loss = out.loss / args.grad_accum
            loss.backward()
            ep_loss += out.loss.item()
            ep_tokens += int(b["attention_mask"].sum())
            window_tokens += int(b["attention_mask"].sum())
            ep_steps += 1
            if (bi + 1) % args.grad_accum == 0 or bi == len(batches) - 1:
                torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
                opt.step()
                sched.step()
                opt.zero_grad(set_to_none=True)
                global_step += 1
                if global_step % 5 == 0 or args.bench:
                    now = time.time()
                    tps = window_tokens / max(1e-6, now - window_t0)
                    log(f"ep {epoch} step {global_step}/{total_steps} loss={ep_loss/max(1,ep_steps):.4f} lr={sched.get_last_lr()[0]:.2e} tok/s={tps:.1f} elapsed={now-run_t0:.0f}s", also_file=not args.bench)
                    window_tokens, window_t0 = 0, time.time()
                if args.bench and global_step >= args.bench:
                    log(f"BENCH: {args.bench} optimizer steps in {time.time()-run_t0:.1f}s -> {(time.time()-run_t0)/args.bench:.2f}s/step, ~{window_tokens/ max(1e-6, time.time()-window_t0):.1f} tok/s (last window)", also_file=False)
                    stop = True
                    break
                if args.save_every and global_step % args.save_every == 0:
                    os.makedirs(out_dir, exist_ok=True)
                    model.save_pretrained(out_dir)
                    with open(os.path.join(WORK_DIR, "trainer_state.json"), "w") as f:
                        json.dump({"epoch": epoch, "step": global_step, "total_steps": total_steps}, f)
                    log(f"saved adapter checkpoint at step {global_step}", also_file=False)
        if stop:
            break
        val = evaluate()
        best_val = val if best_val is None else min(best_val, val)
        log(f"--- epoch {epoch} done: train_loss={ep_loss/max(1,ep_steps):.4f} val_loss={val:.4f} time={time.time()-ep_t0:.0f}s tokens={ep_tokens} ({ep_tokens/max(1,time.time()-ep_t0):.1f} tok/s) ---", also_file=not args.bench)
        if not args.bench:
            os.makedirs(out_dir, exist_ok=True)
            model.save_pretrained(out_dir)
            with open(os.path.join(WORK_DIR, "trainer_state.json"), "w") as f:
                json.dump({"epoch": epoch, "step": global_step, "total_steps": total_steps, "val_loss": val}, f)
            log(f"adapter saved -> {out_dir}", also_file=False)

    if not args.bench:
        model.save_pretrained(out_dir)
        log(f"TRAINING DONE: best_val_loss={best_val:.4f} total_time={time.time()-run_t0:.0f}s adapter={out_dir}")


if __name__ == "__main__":
    main()
