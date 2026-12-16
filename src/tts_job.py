"""JSON-driven TTS generation & optional 4-layer QA runner (local MPS/CPU & Colab CUDA)."""
from __future__ import annotations

import argparse, dataclasses, json, os, shutil, sys, tempfile, time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.tts_job_io import action_hint, concat_audio, fallback_key, resolve_path, u_score, validate_job, write_html


def _import_irodori() -> tuple[Any, Any, Any, Any]:
    for cand in (ROOT / "docs_internal/local_irodori/Irodori-TTS", Path("/content/Irodori-TTS")):
        if cand.is_dir() and str(cand) not in sys.path:
            sys.path.insert(0, str(cand))
    from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, SamplingRequest, download_hf_checkpoint
    return InferenceRuntime, RuntimeKey, SamplingRequest, download_hf_checkpoint


def _save_wav(audio: Any, sr: int, path: Path) -> float:
    import numpy as np, soundfile as sf
    arr = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
    arr = ((arr.mean(axis=0) if arr.shape[0] <= 2 else arr.mean(axis=-1)) if arr.ndim > 1 else arr).astype(np.float32)
    peak = float(np.max(np.abs(arr))) if len(arr) else 0.0
    if peak > 0.95:
        arr *= 0.95 / peak
    sf.write(str(path), arr, sr)
    return round(len(arr) / sr, 2)


def _load_runtime(model_id: str) -> tuple[Any, Any, str]:
    import torch
    InferenceRuntime, RuntimeKey, SamplingRequest, download_hf_checkpoint = _import_irodori()
    dev = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
    ckpt = download_hf_checkpoint(model_id)
    try:
        return InferenceRuntime.from_key(RuntimeKey(checkpoint=ckpt, model_device=dev, codec_device=dev)), SamplingRequest, dev
    except Exception:
        return InferenceRuntime.from_key(RuntimeKey(checkpoint=ckpt, model_device=dev, codec_device="cpu")), SamplingRequest, dev


def _build_req(it: dict[str, Any], defaults: dict[str, Any], req_cls: Any, seed_off: int) -> Any:
    valid = {f.name for f in dataclasses.fields(req_cls)}
    kw = {k: v for k, v in {**defaults, **it}.items() if k in valid}
    if kw.get("ref_wav"):
        kw["ref_wav"] = str(resolve_path(kw["ref_wav"]))
    if kw.get("ref_wavs"):
        kw["ref_wavs"] = [str(resolve_path(p)) for p in kw["ref_wavs"]]
    if kw.get("seed") is not None:
        kw["seed"] = int(kw["seed"]) + seed_off
    return req_cls(**kw)


def _run_stage(stage_items: list[dict[str, Any]], job: dict[str, Any], rt: Any, req_cls: Any, dev: str,
               out_dir: Path, speaker_medians: tuple[float, float] | None = None,
               seed_base: dict[str, int] | None = None) -> dict[str, dict[str, Any]]:
    import torch
    defaults, qa = job.get("defaults") or {}, job.get("qa") or {}
    qa_on, mode = bool(qa.get("enabled", True)), qa.get("mode", "sentence")
    by_id = {it["id"]: it for it in stage_items}
    results, best_fb, tries, pending = {}, {}, {}, list(stage_items)
    sp_meds = speaker_medians
    with tempfile.TemporaryDirectory() as tmp:
        for attempt in range((int(qa.get("max_retries", 3)) if qa_on else 0) + 1):
            tdir = Path(tmp) / f"try_{attempt}"
            if qa_on:
                tdir.mkdir()
            cur_recs, cur_wavs, qa_batch = {}, {}, []
            for it in pending:
                iid, add_out = it["id"], it.get("add_out", True)
                wav_name = f"{iid}.wav" if add_out else f"_ref_{iid}.wav"
                dst_wav = (tdir / wav_name) if qa_on else (out_dir / wav_name)
                off = ((seed_base or {}).get(iid, 0) + attempt) * 1000
                t0, req = time.perf_counter(), _build_req(it, defaults, req_cls, off)
                res = rt.synthesize(req)
                if dev == "mps":
                    torch.mps.synchronize()
                dur = _save_wav(res.audio, res.sample_rate, dst_wav)
                tries[iid] = attempt + 1
                rec = {"id": iid, "wav": wav_name, "source": "generated", "add_out": add_out, "text": it["text"],
                       "style_caption": req.style_caption, "seed": req.seed,
                       "attempt": attempt + 1, "attempts_total": attempt + 1,
                       "dur_sec": dur, "gen_sec": round(time.perf_counter() - t0, 2)}
                cur_recs[iid], cur_wavs[iid] = rec, dst_wav
                if qa_on:
                    qa_batch.append({"id": iid, "wav_path": str(dst_wav), "text": it["text"], "yomi": it.get("yomi", "")})
                else:
                    results[iid] = rec
            if not qa_on or not qa_batch:
                break
            from src.audio_qa import score_batch_gpu
            # ponytail: assumes shared speaker ref_wav per stage; group by ref_wav if multi-speaker QA is needed
            ref_wav = str(resolve_path(pending[0].get("ref_wav", defaults["ref_wav"])))
            scored = score_batch_gpu(qa_batch, ref_wav=ref_wav, mode=mode, speaker_medians=sp_meds)
            if sp_meds is None and mode == "sentence":
                abs_ok = [s["metrics"] for s in scored if not any(not x.startswith("rel_utmos") for x in s.get("reasons", [])) and "utmos_v1" in s.get("metrics", {})]
                if len(abs_ok) >= 5:
                    va, vw = sorted(m["utmos_v1"] for m in abs_ok), sorted(m.get("utmos_min_win", m["utmos_v1"]) for m in abs_ok)
                    sp_meds = (va[len(va) // 2], vw[len(vw) // 2])
            pending = []
            for sc in scored:
                iid, rec, tmp_wav = sc["id"], cur_recs[sc["id"]], cur_wavs[sc["id"]]
                rec.update(qa_passed=sc["passed"], qa_reasons=sc["reasons"], qa_metrics=sc["metrics"], best_score=u_score(sc["metrics"]))
                if sc["passed"]:
                    shutil.copy2(tmp_wav, out_dir / rec["wav"])
                    results[iid] = rec
                else:
                    key = fallback_key(sc)
                    if iid not in best_fb or key < best_fb[iid][0]:
                        best_fb[iid] = (key, rec, tmp_wav, sc)
                    pending.append(by_id[iid])
            if not pending:
                break
        if qa_on:
            for it in pending:
                iid, (_, rec, tmp_wav, sc) = it["id"], best_fb[it["id"]]
                shutil.copy2(tmp_wav, out_dir / rec["wav"])
                rec.update(attempts_total=tries[iid], best_fallback=True, action_hint=action_hint(sc))
                results[iid] = rec
    return results


def main() -> int:
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TQDM_DISABLE", "1")
    ap = argparse.ArgumentParser(description="Run JSON-defined TTS generation and optional QA.")
    ap.add_argument("job_json", help="Path to job JSON file")
    ap.add_argument("--validate-only", action="store_true", help="Validate JSON without loading models")
    args = ap.parse_args()
    job_path = resolve_path(args.job_json)
    if not job_path.exists():
        print(f"ERROR: job file not found ({args.job_json}) -> pass an existing JSON file path", file=sys.stderr)
        return 2
    job = json.loads(job_path.read_text(encoding="utf-8"))
    errs = validate_job(job, check_cuda=not args.validate_only)
    if errs:
        print("\n".join(errs[:20]) + (f"\nERROR: {len(errs)} total validation errors -> fix the above and re-run" if len(errs) > 20 else ""), file=sys.stderr)
        return 2
    if args.validate_only:
        print(f"OK: valid job ({len(job['items'])} items)")
        return 0
    out_dir = resolve_path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    text_items = [it for it in job["items"] if it.get("text") is not None]
    gen_results: dict[str, dict[str, Any]] = {}
    if text_items:
        rt, req_cls, dev = _load_runtime(job.get("model", "Aratako/Irodori-TTS-v5-Small-MF"))
        gen_results.update(_run_stage(text_items, job, rt, req_cls, dev, out_dir))
    manifest = []
    for idx, it in enumerate(job["items"]):
        if it.get("silence_ms") is not None:
            manifest.append({"id": it.get("id") or f"_silence_{idx}", "source": "silence", "silence_ms": int(it["silence_ms"]),
                             "dur_sec": round(it["silence_ms"] / 1000.0, 3), "add_out": it.get("add_out", True), "qa_skipped": True})
        elif it.get("wav") is not None:
            src = resolve_path(it["wav"])
            dst = f"{it['id']}{src.suffix or '.wav'}"
            shutil.copy2(src, out_dir / dst)
            rec = {"id": it["id"], "wav": dst, "source": "prebuilt", "orig_wav": it["wav"], "add_out": it.get("add_out", True), "qa_skipped": True}
            if it.get("pause_after_ms") is not None: rec["pause_after_ms"] = it["pause_after_ms"]
            manifest.append(rec)
        else:
            rec = gen_results[it["id"]]
            if it.get("pause_after_ms") is not None: rec["pause_after_ms"] = it["pause_after_ms"]
            manifest.append(rec)
    concat_str = ""
    if job.get("concat"):
        cdur = concat_audio(out_dir, manifest, job["concat"], int((job.get("defaults") or {}).get("pause_after_ms", 0)))
        concat_str = f" concat={job['concat']}({cdur}s)"
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if job.get("html"):
        write_html(out_dir, manifest)
    qa_rows = [r for r in manifest if "qa_passed" in r]
    fb_rows = [r for r in qa_rows if r.get("best_fallback")]
    qa_str = f" qa_passed={sum(r['qa_passed'] for r in qa_rows)}/{len(qa_rows)}" + (f" best_fallback={len(fb_rows)}" if fb_rows else "") if qa_rows else ""
    sil_n = sum(1 for r in manifest if r.get("source") == "silence")
    print(f"OK: out_dir={job['out_dir']} generated={len(text_items)} prebuilt={len(manifest) - len(text_items) - sil_n} silence={sil_n}{qa_str}{concat_str}")
    for r in fb_rows[:10]:
        cer = (r.get("qa_metrics", {}).get("asr") or {}).get("cer", 0.0)
        print(f"WARN: id={r['id']} try={r['attempt']}/{r['attempts_total']} u={r.get('best_score', 0.0):.2f} cer={cer:.3f} reasons={','.join(r.get('qa_reasons', []))} -> {r.get('action_hint', '')}")
    if len(fb_rows) > 10:
        print(f"WARN: +{len(fb_rows) - 10} more best_fallback items -> inspect {job['out_dir']}/manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
