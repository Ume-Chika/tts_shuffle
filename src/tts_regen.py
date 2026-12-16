"""Partial regeneration runner for src/tts_job.py outputs (regenerate failed/edited or --ids items only)."""
from __future__ import annotations

import argparse, json, os, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.tts_job import _load_runtime, _run_stage
from src.tts_job_io import concat_audio, resolve_path, validate_job, write_html


def select_targets(job: dict[str, Any], prev_map: dict[str, dict[str, Any]], out_dir: Path,
                   explicit_ids: list[str] | None) -> tuple[list[dict[str, Any]], str | None]:
    defaults = job.get("defaults") or {}
    text_items = [it for it in job["items"] if it.get("text") is not None]
    by_id = {it["id"]: it for it in text_items}
    if explicit_ids:
        bad = [i for i in explicit_ids if i not in by_id]
        if bad:
            return [], f"ERROR: unknown text item id(s): {','.join(bad)} -> specify valid 'text' item ids from job.json"
        return [by_id[i] for i in explicit_ids], None
    targets = []
    for it in text_items:
        prev = prev_map.get(it["id"])
        eff_style = it.get("style_caption", defaults.get("style_caption"))
        changed = (prev is None) or (not (out_dir / prev.get("wav", "")).exists()) or (prev.get("text") != it["text"]) or (prev.get("style_caption") != eff_style)
        if changed or (prev.get("qa_passed") is False):
            targets.append(it)
    return targets, None


def main() -> int:
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TQDM_DISABLE", "1")
    ap = argparse.ArgumentParser(description="Regenerate only failed/edited or specified --ids items and re-concat.")
    ap.add_argument("job_json", help="Path to job JSON file")
    ap.add_argument("--ids", help="Comma-separated item IDs to force-regenerate (omit to auto-pick failed/edited)")
    ap.add_argument("--max-retries", type=int, help="Override qa.max_retries for this regeneration run")
    args = ap.parse_args()

    job_path = resolve_path(args.job_json)
    if not job_path.exists():
        print(f"ERROR: job file not found ({args.job_json}) -> pass an existing JSON file path", file=sys.stderr)
        return 2
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if args.max_retries is not None:
        job.setdefault("qa", {})["max_retries"] = args.max_retries
    errs = validate_job(job)
    if errs:
        print("\n".join(errs[:20]), file=sys.stderr)
        return 2

    out_dir = resolve_path(job["out_dir"])
    man_path = out_dir / "manifest.json"
    if not man_path.exists():
        print(f"ERROR: manifest.json not found in {job['out_dir']} -> run src/tts_job.py first", file=sys.stderr)
        return 2
    prev_manifest: list[dict[str, Any]] = json.loads(man_path.read_text(encoding="utf-8"))
    prev_map = {r["id"]: r for r in prev_manifest if "id" in r}

    explicit = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else None
    targets, err = select_targets(job, prev_map, out_dir, explicit)
    if err:
        print(err, file=sys.stderr)
        return 2
    if not targets:
        print(f"OK: out_dir={job['out_dir']} regenerated=0 (all items passed and unchanged)")
        return 0

    abs_ok = [r["qa_metrics"] for r in prev_manifest if not any(not x.startswith("rel_utmos") for x in r.get("qa_reasons", [])) and "utmos_v1" in (r.get("qa_metrics") or {})]
    if len(abs_ok) >= 5:
        va, vw = sorted(m["utmos_v1"] for m in abs_ok), sorted(m.get("utmos_min_win", m["utmos_v1"]) for m in abs_ok)
        sp_meds = (va[len(va) // 2], vw[len(vw) // 2])
    else:
        sp_meds = None
    seed_base = {it["id"]: int((prev_map.get(it["id"]) or {}).get("attempts_total", 0)) for it in targets}

    rt, req_cls, dev = _load_runtime(job.get("model", "Aratako/Irodori-TTS-v5-Small-MF"))
    new_res = _run_stage(targets, job, rt, req_cls, dev, out_dir, speaker_medians=sp_meds, seed_base=seed_base)

    manifest = []
    for idx, it in enumerate(job["items"]):
        if it.get("silence_ms") is not None:
            manifest.append({"id": it.get("id") or f"_silence_{idx}", "source": "silence", "silence_ms": int(it["silence_ms"]),
                             "dur_sec": round(it["silence_ms"] / 1000.0, 3), "add_out": it.get("add_out", True), "qa_skipped": True})
        elif it["id"] in new_res:
            rec = new_res[it["id"]]
            if it.get("pause_after_ms") is not None: rec["pause_after_ms"] = it["pause_after_ms"]
            manifest.append(rec)
        else:
            rec = prev_map[it["id"]]
            if it.get("pause_after_ms") is not None: rec["pause_after_ms"] = it["pause_after_ms"]
            manifest.append(rec)

    concat_str = ""
    if job.get("concat"):
        cdur = concat_audio(out_dir, manifest, job["concat"], int((job.get("defaults") or {}).get("pause_after_ms", 0)))
        concat_str = f" concat={job['concat']}({cdur}s)"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if job.get("html"):
        write_html(out_dir, manifest)

    qa_rows = [r for r in manifest if "qa_passed" in r]
    fb_rows = [r for r in qa_rows if r.get("best_fallback")]
    qa_str = f" qa_passed={sum(r['qa_passed'] for r in qa_rows)}/{len(qa_rows)}" + (f" best_fallback={len(fb_rows)}" if fb_rows else "") if qa_rows else ""
    print(f"OK: out_dir={job['out_dir']} regenerated={len(targets)}{qa_str}{concat_str}")
    for r in fb_rows[:10]:
        cer = (r.get("qa_metrics", {}).get("asr") or {}).get("cer", 0.0)
        print(f"WARN: id={r['id']} try={r['attempt']}/{r['attempts_total']} u={r.get('best_score', 0.0):.2f} cer={cer:.3f} reasons={','.join(r.get('qa_reasons', []))} -> {r.get('action_hint', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
