"""Portable, isolated, resume-safe CLI runner for Claude and Codex evaluations.

Resolves CLI binaries from environment variables (`CLAUDE_BIN`, `CODEX_BIN`) or PATH (`shutil.which`).
Enforces zero tool execution (`--tools ""` for Claude, `--sandbox read-only --json` verification for Codex).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path


def resolve_bin(env_var: str, default_name: str) -> str:
    found = os.environ.get(env_var) or shutil.which(default_name)
    if not found:
        raise FileNotFoundError(
            f"Could not find `{default_name}` binary. Set {env_var} or add `{default_name}` to PATH."
        )
    return found


def load_done(out_path: Path) -> set[tuple[str, str]]:
    done: set[tuple[str, str]] = set()
    if not out_path.exists():
        return done
    for line in out_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("returncode") == 0 and row.get("response"):
                done.add((row["family_id"], row["variant_id"]))
    return done


def call_claude(system: str, user: str, model: str, effort: str, timeout: int) -> dict:
    t0 = time.time()
    claude_bin = resolve_bin("CLAUDE_BIN", "claude")
    cmd = [
        claude_bin,
        "-p",
        "--safe-mode",
        "--tools",
        "",
        "--no-session-persistence",
        "--model",
        model,
        "--effort",
        effort,
        "--output-format",
        "json",
        "--system-prompt",
        system,
    ]
    with tempfile.TemporaryDirectory(prefix="dti_claude_") as tmpdir:
        proc = subprocess.run(
            cmd, input=user, text=True, capture_output=True, cwd=tmpdir, timeout=timeout, check=False
        )
    dt = round(time.time() - t0, 3)
    raw_out = proc.stdout.strip()
    resp_text = raw_out
    model_used = model
    cost_usd = None
    tokens_in = None
    tokens_out = None
    if proc.returncode == 0 and raw_out.startswith("{"):
        try:
            meta = json.loads(raw_out)
            resp_text = str(meta.get("result", "")).strip()
            cost_usd = meta.get("total_cost_usd")
            mu = meta.get("modelUsage") or {}
            if mu:
                primary = next((k for k in mu if model.lower() in k.lower()), None)
                if primary is None:
                    primary = max(mu.keys(), key=lambda k: (mu[k].get("outputTokens") or 0))
                model_used = primary
                u = mu[primary]
                tokens_in = u.get("inputTokens")
                tokens_out = u.get("outputTokens")
        except json.JSONDecodeError:
            pass
    return {
        "response": resp_text,
        "returncode": proc.returncode,
        "stderr": proc.stderr.strip()[:400],
        "latency_sec": dt,
        "model_resolved": model_used,
        "n_tool_events": 0,
        "cost_usd": cost_usd,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
    }


def call_codex(system: str, user: str, model: str, effort: str, timeout: int) -> dict:
    t0 = time.time()
    codex_bin = resolve_bin("CODEX_BIN", "codex")
    combined = (
        "SYSTEM INSTRUCTIONS (follow strictly; do NOT run any shell commands or tools):\n"
        f"{system}\n\n"
        f"USER PROMPT:\n{user}"
    )
    with tempfile.TemporaryDirectory(prefix="dti_codex_") as tmpdir:
        out_msg = Path(tmpdir) / "last_msg.txt"
        cmd = [
            codex_bin,
            "exec",
            "-m",
            model,
            "-c",
            f'model_reasoning_effort="{effort}"',
            "--sandbox",
            "read-only",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--json",
            "-C",
            tmpdir,
            "-o",
            str(out_msg),
            "-",
        ]
        proc = subprocess.run(
            cmd, input=combined, text=True, capture_output=True, cwd=tmpdir, timeout=timeout, check=False
        )
        resp = out_msg.read_text(encoding="utf-8").strip() if out_msg.exists() else ""
    dt = round(time.time() - t0, 3)

    n_tool_events = 0
    tokens_in = None
    tokens_out = None
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") if isinstance(ev.get("item"), dict) else {}
        itype = item.get("type", "")
        if itype in ("command_execution", "mcp_tool_call", "web_search", "file_change"):
            n_tool_events += 1
        if ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
            tokens_in = ev["usage"].get("input_tokens")
            tokens_out = ev["usage"].get("output_tokens")

    return {
        "response": resp,
        "returncode": proc.returncode,
        "stderr": proc.stderr.strip()[:400],
        "latency_sec": dt,
        "model_resolved": f"{model} (effort={effort})",
        "n_tool_events": n_tool_events,
        "cost_usd": None,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--provider", choices=["claude", "codex"], required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--effort", default="high")
    p.add_argument("--prompts", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--timeout", type=int, default=300)
    args = p.parse_args()

    rows = [json.loads(l) for l in Path(args.prompts).read_text(encoding="utf-8").splitlines() if l.strip()]
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = load_done(out_path)
    todo = [r for r in rows if (r["family_id"], r["variant_id"]) not in done]

    print(
        f"[{args.provider}:{args.model}/{args.effort}] total={len(rows)} done={len(done)} todo={len(todo)} workers={args.workers}",
        flush=True,
    )
    if not todo:
        return

    lock = threading.Lock()
    completed = len(done)

    def run_one(r: dict) -> dict:
        try:
            if args.provider == "claude":
                res = call_claude(r["system"], r["user"], args.model, args.effort, args.timeout)
            else:
                res = call_codex(r["system"], r["user"], args.model, args.effort, args.timeout)
        except subprocess.TimeoutExpired:
            res = {
                "response": "",
                "returncode": -1,
                "stderr": f"timeout>{args.timeout}s",
                "latency_sec": float(args.timeout),
                "model_resolved": args.model,
                "n_tool_events": 0,
                "cost_usd": None,
                "tokens_in": None,
                "tokens_out": None,
            }
        return {
            "subtrack": r.get("subtrack"),
            "family_id": r["family_id"],
            "variant_id": r["variant_id"],
            **res,
        }

    with open(out_path, "a", encoding="utf-8") as fout:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(run_one, r) for r in todo]
            for fut in concurrent.futures.as_completed(futs):
                rec = fut.result()
                with lock:
                    fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fout.flush()
                    completed += 1
                    print(
                        f"  [{args.provider}] {completed}/{len(rows)} {rec['family_id']}/{rec['variant_id']} "
                        f"rc={rec['returncode']} tools={rec['n_tool_events']} {rec['latency_sec']}s",
                        flush=True,
                    )

    print(f"Finished -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
