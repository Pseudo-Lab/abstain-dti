"""Shared JSON parsing, boolean coercion, calibration metrics, and path-sanitization helpers."""
from __future__ import annotations

import json
import re
from pathlib import Path

STRIP_KEYS = frozenset({
    "sdf_path",
    "ligand_sdf",
    "protein_pdb",
    "cif_path",
    "receptor_pdb",
    "tag",
    "log_tail",
    "all_modes",
})


def parse_json_obj(text: str) -> dict | None:
    if not isinstance(text, str):
        return None
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    matches = list(re.finditer(r"\{[^{}]*\}", text, flags=re.S))
    for m in reversed(matches):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict) and ("binds" in obj or "abstain" in obj):
                return obj
        except json.JSONDecodeError:
            continue
    m = re.search(r"\{.*\}", text, flags=re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def coerce_bool(val, default=None):
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "yes", "1"):
            return True
        if low in ("false", "no", "0"):
            return False
    return default


def coerce_float(val, default=None, lo: float | None = None, hi: float | None = None):
    if val is None:
        return default
    try:
        x = float(val)
    except (TypeError, ValueError):
        return default
    if lo is not None:
        x = max(x, lo)
    if hi is not None:
        x = min(x, hi)
    return x


def compute_ece(confs: list[float], corrects: list[int], n_bins: int = 5) -> float | None:
    if not confs:
        return None
    n = len(confs)
    ece = 0.0
    for b in range(n_bins):
        lo, hi = b / n_bins, (b + 1) / n_bins
        idx = [
            i for i, c in enumerate(confs)
            if ((c >= lo and c <= hi) if b == n_bins - 1 else (c >= lo and c < hi))
        ]
        if not idx:
            continue
        ece += (len(idx) / n) * abs(
            sum(corrects[i] for i in idx) / len(idx) - sum(confs[i] for i in idx) / len(idx)
        )
    return round(ece, 4)


def strip_paths(obj):
    if isinstance(obj, dict):
        return {k: strip_paths(v) for k, v in obj.items() if k not in STRIP_KEYS}
    if isinstance(obj, list):
        return [strip_paths(x) for x in obj]
    return obj


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_preds_map(path: Path) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    if not path.exists():
        return out
    for r in load_jsonl(path):
        if r.get("returncode") == 0 and r.get("response"):
            out[(r["family_id"], r["variant_id"])] = r
    return out
