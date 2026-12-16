"""4層TTS音声検品フィルター（DSP・UTMOS v1・ECAPA-TDNN・Whisper + pyopenjtalk）。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_PUNCT_RE = re.compile(r"[。、！？!?\s　・「」…ー、，．,.・'’\"”()（）]")
_TAG_RE = re.compile(r"</?[a-zA-Z0-9_-]+>")


def normalize_raw(text: str) -> str:
    return _PUNCT_RE.sub("", _TAG_RE.sub("", text)).strip()


def edit_distance(a: str, b: str) -> int:
    dp = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, dp[0] = dp[0], i
        for j, cb in enumerate(b, 1):
            cur = dp[j]
            dp[j] = prev if ca == cb else 1 + min(prev, dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


def calc_cer(ref_text: str, hyp_text: str, yomi: str = "", use_g2p: bool = True) -> float:
    """タグ除去後の原文一致を優先し、不一致時は pyopenjtalk かな変換で表記揺れ・同音異字を吸収して CER を算出する。"""
    raw_ref, raw_hyp = normalize_raw(ref_text), normalize_raw(hyp_text)
    if raw_ref and raw_ref == raw_hyp:
        return 0.0
    if not use_g2p:
        return edit_distance(raw_ref, raw_hyp) / max(1, len(raw_ref))
    import pyopenjtalk
    to_kana = lambda s: _PUNCT_RE.sub("", pyopenjtalk.g2p(_TAG_RE.sub("", s), kana=True))
    ref_k, hyp_k = to_kana(yomi or ref_text), to_kana(hyp_text)
    return edit_distance(ref_k, hyp_k) / max(1, len(ref_k))


def extract_dsp(wav: Any, sr: int) -> dict[str, float]:
    """Layer 1: 物理的に白黒つく異常（音割れ・語頭切れ・語尾切れ）のみを高速抽出。"""
    import numpy as np
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype(np.float32)
    dur = len(wav) / sr
    peak = float(np.max(np.abs(wav))) if len(wav) else 0.0
    clip_cnt = int(np.sum(np.abs(wav) >= 0.98))
    n10 = max(1, int(sr * 0.01))
    denom = peak + 1e-8
    head_ratio = float(np.max(np.abs(wav[:n10]))) / denom if len(wav) else 0.0
    tail_ratio = float(np.max(np.abs(wav[-n10:]))) / denom if len(wav) else 0.0
    return {
        "dur_sec": round(dur, 3), "peak_abs": round(peak, 4), "clip_cnt": clip_cnt,
        "head_10ms_ratio": round(head_ratio, 4), "tail_10ms_ratio": round(tail_ratio, 4),
    }


def judge_clip(metrics: dict[str, Any], text: str = "", yomi: str = "", mode: str = "sentence") -> tuple[bool, list[str]]:
    """4層スコアから絶対基準の合否とNG理由を返す（mode引数は互換性維持のため残置）。"""
    del text, yomi, mode
    reasons: list[str] = []
    dsp, asr = metrics.get("dsp", {}), metrics.get("asr", {})
    if dsp.get("peak_abs", 0.0) >= 0.99 or dsp.get("clip_cnt", 0) > 5:
        reasons.append("dsp:clip")
    if dsp.get("head_10ms_ratio", 0.0) >= 0.10:
        reasons.append(f"dsp:head_cut({dsp.get('head_10ms_ratio')})")
    if dsp.get("tail_10ms_ratio", 0.0) >= 0.10:
        reasons.append(f"dsp:tail_cut({dsp.get('tail_10ms_ratio')})")
    if metrics.get("utmos_v1", 5.0) < 2.20:
        reasons.append(f"utmos1:low({metrics.get('utmos_v1')})")
    if metrics.get("utmos_min_win", 5.0) < 2.00:
        reasons.append(f"utmos_win:low({metrics.get('utmos_min_win')})")
    if dsp.get("dur_sec", 9.9) >= 2.5 and metrics.get("sim_ecapa", 1.0) < 0.70:
        reasons.append(f"ecapa:drift({metrics.get('sim_ecapa')})")
    if asr.get("cer", 0.0) > 0.0:
        reasons.append(f"asr:cer({asr.get('cer')})")
    return len(reasons) == 0, reasons


def apply_speaker_relative_gate(results: list[dict[str, Any]],
                                speaker_medians: tuple[float, float] | None = None) -> list[dict[str, Any]]:
    """全体UTMOS・2秒窓最小それぞれで中央値未満（下位50%）を再生成対象にする。"""
    if speaker_medians is None:
        ok = [r["metrics"] for r in results if r.get("passed") and "utmos_v1" in r.get("metrics", {})]
        if len(ok) < 5:
            return results
        v_all = sorted(m["utmos_v1"] for m in ok)
        v_win = sorted(m.get("utmos_min_win", m["utmos_v1"]) for m in ok)
        med_all, med_win = v_all[len(v_all) // 2], v_win[len(v_win) // 2]
    else:
        med_all, med_win = speaker_medians
    fl_whole, fl_win = round(max(2.20, med_all), 3), round(max(2.00, med_win), 3)
    for r in results:
        if not r.get("passed"):
            continue
        u1, uw = r["metrics"].get("utmos_v1", 5.0), r["metrics"].get("utmos_min_win", 5.0)
        if u1 < fl_whole:
            r["passed"] = False
            r["reasons"].append(f"rel_utmos:{u1}<{fl_whole}")
        if uw < fl_win:
            r["passed"] = False
            r["reasons"].append(f"rel_utmos_win:{uw}<{fl_win}")
    return results


def _load_16k(path: str | Path) -> Any:
    import numpy as np, soundfile as sf
    from scipy.signal import resample_poly
    wav, sr = sf.read(str(path), dtype="float32")
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if sr == 48000:
        return resample_poly(wav, 1, 3).astype(np.float32)
    if sr != 16000:
        import torch, torchaudio
        return torchaudio.functional.resample(torch.from_numpy(wav).unsqueeze(0), sr, 16000).squeeze(0).numpy().astype(np.float32)
    return wav


def score_batch_gpu(items: list[dict[str, Any]], ref_wav: str | Path,
                    nisqa_dir: str | Path = "", mode: str = "sentence",
                    use_relative_gate: bool = True,
                    speaker_medians: tuple[float, float] | None = None) -> list[dict[str, Any]]:
    """バッチ単位で4層検品（DSP・UTMOS全体/2秒窓・ECAPA・Whisper）を CUDA/CPU 自動切替で実行する。"""
    del nisqa_dir, mode
    import numpy as np, soundfile as sf, torch
    from faster_whisper import WhisperModel
    from speechbrain.inference.speaker import EncoderClassifier

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    results = [{**it, "metrics": {"dsp": extract_dsp(*sf.read(it["wav_path"], dtype="float32"))}} for it in items]

    utmos = torch.hub.load("tarepan/SpeechMOS:v1.2.0", "utmos22_strong", trust_repo=True).to(dev).eval()
    with torch.no_grad():
        for r in results:
            w16 = _load_16k(r["wav_path"])
            u_all = float(utmos(torch.from_numpy(w16).unsqueeze(0).to(dev), 16000).item())
            r["metrics"]["utmos_v1"] = round(u_all, 3)
            if len(w16) >= 16000 * 3:
                win, hop = 16000 * 2, 16000
                chunks = [w16[s:s + win] for s in range(0, len(w16) - win + 1, hop)]
                batch_t = torch.from_numpy(np.stack(chunks)).to(dev)
                r["metrics"]["utmos_min_win"] = round(float(utmos(batch_t, 16000).min().item()), 3)
            else:
                r["metrics"]["utmos_min_win"] = round(u_all, 3)
    del utmos
    if dev == "cuda":
        torch.cuda.empty_cache()

    ecapa_dir = "/content/ecapa_ckpt" if dev == "cuda" else str(Path.home() / ".cache/tts_shuffle/ecapa_ckpt")
    ecapa = EncoderClassifier.from_hparams("speechbrain/spkrec-ecapa-voxceleb", savedir=ecapa_dir, run_opts={"device": dev})
    with torch.no_grad():
        ref_e = torch.nn.functional.normalize(ecapa.encode_batch(torch.from_numpy(_load_16k(ref_wav)[:16000 * 15]).unsqueeze(0).to(dev)).squeeze(), dim=-1)
        for r in results:
            emb = torch.nn.functional.normalize(ecapa.encode_batch(torch.from_numpy(_load_16k(r["wav_path"])[:16000 * 15]).unsqueeze(0).to(dev)).squeeze(), dim=-1)
            r["metrics"]["sim_ecapa"] = round(float(torch.dot(emb, ref_e).item()), 4)
    del ecapa
    if dev == "cuda":
        torch.cuda.empty_cache()

    asr = WhisperModel("large-v3-turbo", device=dev, compute_type="float16" if dev == "cuda" else "int8")
    for r in results:
        w16 = _load_16k(r["wav_path"])
        try:
            segs = list(asr.transcribe(w16, language="ja", beam_size=3, vad_filter=False)[0])
        except RuntimeError:
            if dev != "cuda":
                raise
            del asr
            torch.cuda.empty_cache()
            asr = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
            segs = list(asr.transcribe(w16, language="ja", beam_size=3, vad_filter=False)[0])
        hyp = "".join(s.text for s in segs).strip()
        r["metrics"]["asr"] = {"hyp": hyp, "cer": round(calc_cer(r["text"], hyp, r.get("yomi", "")), 3)}
        r["passed"], r["reasons"] = judge_clip(r["metrics"])
    del asr
    if dev == "cuda":
        torch.cuda.empty_cache()
    return apply_speaker_relative_gate(results, speaker_medians=speaker_medians) if use_relative_gate else results
