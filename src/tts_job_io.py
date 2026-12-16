"""Validation, best-fallback ranking, action hints, concat, and HTML report for src/tts_job.py."""
from __future__ import annotations

import html, math, re, subprocess, tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_BRACKET_RE = re.compile(r"\[[^\]]*\]|\[|\]")
_ANGLE_PAIR_RE = re.compile(r"<([a-zA-Z0-9_-]+)>(.*?)</\1>", re.DOTALL)
_ANGLE_ANY_RE = re.compile(r"</?[a-zA-Z0-9_-]+>")
_MAX_CHUNK_CHARS, _MAX_TAG_RATIO = 100, 0.5


def resolve_path(p: str) -> Path:
    return Path(p) if Path(p).is_absolute() else (ROOT / p)

def _text_tag_stats(text: str) -> tuple[int, int]:
    plain = _ANGLE_ANY_RE.sub("", text).strip()
    tagged = sum(len(_ANGLE_ANY_RE.sub("", m.group(2)).strip()) for m in _ANGLE_PAIR_RE.finditer(text))
    return len(plain), tagged

def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)

def u_score(m: dict[str, Any]) -> float:
    """聴感品質スコア（全459件実測で最良の 0.85*utmos_v1 + 0.15*utmos_min_win, AUC=0.765）。"""
    u1 = float(m.get("utmos_v1", 0.0))
    return round(0.85 * u1 + 0.15 * float(m.get("utmos_min_win", u1)), 3)

def fallback_key(sc: dict[str, Any]) -> tuple[float, ...]:
    """小さいほど良質: 致命的破綻回避 -> CER最小 -> 聴感品質(u_score)最大。"""
    m, reasons = sc.get("metrics") or {}, sc.get("reasons") or []
    cer = float((m.get("asr") or {}).get("cer", 1.0))
    fatal = int(any(r.startswith(("dsp:", "ecapa:")) for r in reasons) or cer > 0.05)
    return (fatal, round(cer, 4), -u_score(m))

def action_hint(sc: dict[str, Any]) -> str:
    """再生成上限到達時のNG理由から、台本/スタイル見直し等の次行動を1行で返す。"""
    reasons, m = sc.get("reasons") or [], sc.get("metrics") or {}
    if any(r.startswith("asr:") for r in reasons):
        return "revise script (convert kanji/homograph to hiragana or split phrase)"
    if any(r.startswith(("ecapa:", "utmos")) for r in reasons):
        return "revise style_caption (reduce excessive prosody) or shorten chunk"
    if any(r.startswith("dsp:") for r in reasons):
        return "adjust chunk boundary/punctuation and retry"
    return f"listen best fallback (u={u_score(m):.2f}) or increase qa.max_retries"


def validate_job(job: dict[str, Any], check_cuda: bool = False) -> list[str]:
    """Return 'ERROR: <where/why> -> <next action>' messages."""
    errs: list[str] = []
    if not isinstance(job.get("items"), list) or not job["items"]:
        return ["ERROR: items must be a non-empty list -> add at least one item to 'items'"]
    if not job.get("out_dir"):
        errs.append("ERROR: out_dir is missing -> set 'out_dir' (repo-relative path)")
    if job.get("concat") is not None:
        c = str(job["concat"])
        if Path(c).suffix.lower() not in (".wav", ".mp3") or Path(c).name != c:
            errs.append(f"ERROR: concat invalid ({c!r}) -> set a filename ending in .wav or .mp3 (e.g. 'final.mp3')")
    defaults, qa = job.get("defaults") or {}, job.get("qa") or {}
    if defaults.get("seconds") is not None:
        errs.append("ERROR: defaults.seconds is disallowed -> remove 'seconds' (use auto estimation or 'duration_scale')")
    if defaults.get("ref_wav") and not resolve_path(defaults["ref_wav"]).exists():
        errs.append(f"ERROR: defaults.ref_wav not found ({defaults['ref_wav']}) -> provide an existing WAV path")
    dp = defaults.get("pause_after_ms", 0)
    if not _is_int(dp) or dp < 0:
        errs.append(f"ERROR: defaults.pause_after_ms invalid ({dp!r}) -> set a non-negative integer (ms)")
    mr = qa.get("max_retries", 3)
    if not _is_int(mr) or mr < 0:
        errs.append(f"ERROR: qa.max_retries invalid ({mr!r}) -> set a non-negative integer")
    by_id: dict[str, dict[str, Any]] = {}
    for idx, it in enumerate(job["items"]):
        has_text, has_wav, has_sil = it.get("text") is not None, it.get("wav") is not None, it.get("silence_ms") is not None
        iid = it.get("id")
        if has_sil and iid is None:
            iid = f"_silence_{idx}"
        elif not isinstance(iid, str) or not iid.strip():
            errs.append(f"ERROR: items[{idx}] missing string 'id' -> assign a unique non-empty 'id'")
            continue
        if iid in by_id:
            errs.append(f"ERROR: items[{iid}] duplicate id -> make every item 'id' unique")
            continue
        if (int(has_text) + int(has_wav) + int(has_sil)) != 1:
            errs.append(f"ERROR: items[{iid}] must set exactly one of 'text', 'wav', or 'silence_ms' -> choose one item kind")
        if has_sil and (not _is_int(it["silence_ms"]) or it["silence_ms"] <= 0):
            errs.append(f"ERROR: items[{iid}].silence_ms invalid ({it['silence_ms']!r}) -> set a positive integer (ms)")
        if it.get("pause_after_ms") is not None and (not _is_int(it["pause_after_ms"]) or it["pause_after_ms"] < 0):
            errs.append(f"ERROR: items[{iid}].pause_after_ms invalid ({it['pause_after_ms']!r}) -> set a non-negative integer (ms)")
        if has_wav and not resolve_path(it["wav"]).exists():
            errs.append(f"ERROR: items[{iid}].wav not found ({it['wav']}) -> point 'wav' to an existing audio file")
        if has_text:
            raw_t = str(it["text"])
            if it.get("seconds") is not None:
                errs.append(f"ERROR: items[{iid}].seconds is disallowed -> remove 'seconds' (use auto estimation or 'duration_scale')")
            if _BRACKET_RE.search(raw_t):
                errs.append(f"ERROR: items[{iid}].text contains bracket tag [...] -> remove [...] and insert a pre-generated WAV item {{\"id\": \"...\", \"wav\": \"...\"}} instead")
            plain_n, tagged_n = _text_tag_stats(raw_t)
            if plain_n > _MAX_CHUNK_CHARS:
                errs.append(f"ERROR: items[{iid}].text too long ({plain_n} chars > {_MAX_CHUNK_CHARS}) -> split into chunks of <={_MAX_CHUNK_CHARS} chars")
            if plain_n > 0 and (tagged_n / plain_n) >= _MAX_TAG_RATIO:
                errs.append(f"ERROR: items[{iid}].text <> tag coverage {tagged_n}/{plain_n} (>=50%) -> apply <> tags to a short phrase (<50% of chunk)")
            ref_wav = it.get("ref_wav", defaults.get("ref_wav"))
            if ref_wav and not resolve_path(ref_wav).exists():
                errs.append(f"ERROR: items[{iid}].ref_wav not found ({ref_wav}) -> provide an existing WAV path")
        by_id[iid] = it
    return errs


def concat_audio(out_dir: Path, manifest: list[dict[str, Any]], out_name: str, default_pause_ms: int = 0) -> float:
    """manifest の順（add_out!=False）に音声と無音を結合し .wav / .mp3 で書き出す。"""
    import numpy as np, soundfile as sf
    from scipy.signal import resample_poly
    active = [r for r in manifest if r.get("add_out", True)]
    base_sr = next((sf.info(str(out_dir / r["wav"])).samplerate for r in active if r.get("source") != "silence"), 48000)
    fade_n = max(1, int(base_sr * 0.005))
    parts: list[Any] = []
    for i, r in enumerate(active):
        if r.get("source") == "silence":
            parts.append(np.zeros(int(round(base_sr * r["silence_ms"] / 1000.0)), dtype=np.float32))
            continue
        wav, sr = sf.read(str(out_dir / r["wav"]), dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        if sr != base_sr:
            g = math.gcd(base_sr, sr)
            wav = resample_poly(wav, base_sr // g, sr // g).astype(np.float32)
        if len(wav) > fade_n * 2:
            ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
            wav[:fade_n] *= ramp
            wav[-fade_n:] *= ramp[::-1]
        parts.append(wav)
        p_ms = r.get("pause_after_ms", default_pause_ms if i < len(active) - 1 else 0)
        if p_ms > 0:
            parts.append(np.zeros(int(round(base_sr * p_ms / 1000.0)), dtype=np.float32))
    full = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
    peak = float(np.max(np.abs(full))) if len(full) else 0.0
    if peak > 0.95:
        full = full * (0.95 / peak)
    dst = out_dir / out_name
    if dst.suffix.lower() == ".mp3":
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            sf.write(tmp.name, full, base_sr)
            subprocess.run(["ffmpeg", "-y", "-i", tmp.name, "-c:a", "libmp3lame", "-b:a", "192k", str(dst)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        sf.write(str(dst), full, base_sr)
    return round(len(full) / base_sr, 2)


def write_html(out_dir: Path, rows: list[dict[str, Any]]) -> None:
    def _tag(r: dict[str, Any]) -> str:
        if "qa_passed" not in r:
            return ""
        tr = f" try {r['attempt']}/{r.get('attempts_total', r['attempt'])}" if r.get("attempts_total", 1) > 1 else ""
        if r["qa_passed"]:
            return f" [QA:OK{tr}]"
        hint = f" | {html.escape(r['action_hint'])}" if r.get("action_hint") else ""
        return f" [QA:BEST-NG{tr} {html.escape(','.join(r.get('qa_reasons', [])))}{hint}]"

    cards = [
        f"<div class='s'>--- silence {r['dur_sec']}s ---</div>" if r.get("source") == "silence" else
        f"<div class='c'><b>{html.escape(r['id'])}</b> ({r.get('dur_sec', '?')}s{_tag(r)})"
        f"<div class='m'>{html.escape(r.get('text') or 'prebuilt: ' + r.get('orig_wav', ''))}</div>"
        f"<audio controls src='{html.escape(r['wav'])}'></audio></div>"
        for r in rows if r.get("add_out", True)
    ]
    css = "body{font-family:sans-serif;max-width:820px;margin:20px auto;background:#111;color:#eee}.c{background:#1c1c20;border:1px solid #333;border-radius:8px;padding:10px;margin:8px 0}.s{text-align:center;color:#888;font-size:12px;margin:6px 0}.m{font-size:13px;color:#ccc;margin:4px 0}audio{width:100%}"
    (out_dir / "compare.html").write_text(f"<!doctype html><meta charset='utf-8'><style>{css}</style>" + "\n".join(cards), encoding="utf-8")
