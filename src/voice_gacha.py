"""Irodori-TTS v5 参照音声ガチャのプロンプト組み立て・生成・クローン試聴ロジック。"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Any

# こもり・館内放送感を防ぐ 36〜38 秒のニュートラル日常語り固定文
DEFAULT_NEUTRAL_TEXT = (
    "夜が近づくと、窓の外の空は少しずつ深い青色に変わっていきます。"
    "部屋の明かりを少し落として、温かい飲み物を淹れる時間は、一日の終わりを静かに感じさせてくれます。"
    "机の上には読みかけの本と、お気に入りのマグカップが並んでいます。"
    "遠くから聞こえる風の音に耳を傾けながら、今日はゆっくりと羽を伸ばすことにしました。"
    "明日もまた、穏やかで心地よい一日になるといいなと思います。"
)

GENDER_MAP = {"女性": "女性", "男性": "男性", "指定しない": ""}
AGE_MAP = {
    "若い（10〜20代）": "若い",
    "大人（20〜30代）": "大人の",
    "落ち着いた大人（30〜50代）": "落ち着いた大人の",
    "年配": "年配の",
    "直接指定（下の custom_age を使用）": "__CUSTOM__",
    "指定しない": "",
}
PITCH_MAP = {
    "高め": "高めの",
    "やや高め": "やや高めの",
    "中音域": "中音域の",
    "やや低め": "やや低めの",
    "低め": "重厚な低音域の",
    "指定しない": "",
}
IMPRESSION_MAP = {
    "かわいい・ほんわか": "可愛らしく柔らかな響きを持つ、耳当たりの良い質感",
    "クリア・透明感": "澄んだ透明感のある響きを持つ、濁りのないなめらかな質感",
    "知的・クール": "凛として落ち着いたクリアな響きを持つ、洗練された質感",
    "かっこいい・重厚": "温かみのある深い響きと芯のある、滑らかで重厚な質感",
    "温かみ・優しい": "温かみのある穏やかな響きを持つ、柔らかく優しい質感",
    "指定しない": "",
}
BREATH_MAP = {
    "ほんのり息混じり": "わずかに息が混じる優しい音色",
    "ささやき寄り（息多め）": "繊細で息の多い柔らかな音色",
    "クリア（息少なめ）": "輪郭がはっきりしたクリアな音色",
    "指定しない": "",
}
STYLE_MAP = {
    "穏やか・ほんわか": "感情の起伏を抑えた、穏やかでほんわかとした静かな語り口。一定のゆっくりしたペースで優しく話す。",
    "フラットな朗読": "感情の起伏を抑えた、落ち着いた淡々とした朗読。一定のペースで明瞭かつ穏やかに話す。",
    "静かで落ち着いた語り": "静かな部屋で穏やかに語りかけるような、力を抜いた落ち着いた話し方。一定のゆっくりしたペースで話す。",
    "指定しない": "",
}


def build_captions(
    gender: str = "女性",
    age: str = "若い（10〜20代）",
    pitch: str = "やや高め",
    impression: str = "かわいい・ほんわか",
    breathiness: str = "ほんのり息混じり",
    style_tone: str = "穏やか・ほんわか",
    custom_age: str = "",
    custom_voice_override: str = "",
    custom_style_override: str = "",
) -> tuple[str | None, str | None]:
    """フォーム選択値から Irodori-TTS v5 用の voice_caption / style_caption を組み立てる。"""
    if custom_voice_override.strip():
        voice_caption: str | None = custom_voice_override.strip()
    else:
        g = GENDER_MAP.get(gender, "")
        mapped_age = AGE_MAP.get(age, "")
        if mapped_age == "__CUSTOM__":
            a = f"{custom_age.strip()}の" if custom_age.strip() else ""
        else:
            a = mapped_age
        p = PITCH_MAP.get(pitch, "")
        imp = IMPRESSION_MAP.get(impression, "")
        br = BREATH_MAP.get(breathiness, "")

        who = f"{p}{a}{g}の声".strip() if (p or a or g) else ""
        parts = [x for x in (who, imp, br) if x]
        voice_caption = "。".join(parts) + "。" if parts else None

    if custom_style_override.strip():
        style_caption: str | None = custom_style_override.strip()
    else:
        st = STYLE_MAP.get(style_tone, "")
        style_caption = st or None

    return voice_caption, style_caption


def load_runtime(checkpoint: str = "Aratako/Irodori-TTS-v5-Small") -> Any:
    """Irodori-TTS v5 の推論ランタイムを初期化する。"""
    from irodori_tts.inference_runtime import (
        InferenceRuntime,
        RuntimeKey,
        download_hf_checkpoint,
    )

    ckpt_path = download_hf_checkpoint(checkpoint)
    return InferenceRuntime.from_key(
        RuntimeKey(checkpoint=ckpt_path, model_device="cuda", codec_device="cuda")
    )


def _clear_cuda_cache() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def run_gacha(
    runtime: Any,
    voice_caption: str | None,
    style_caption: str | None,
    count: int = 4,
    out_dir: str | Path = "/content/gacha_batch",
    seed_base: int | None = None,
    cfg_scale_voice: float = 3.0,
    text: str = DEFAULT_NEUTRAL_TEXT,
    batch_tag: str = "",
) -> dict[str, Any]:
    """指定キャプションで参照音声を count 本生成し、メタデータを保存する。"""
    from irodori_tts.inference_runtime import SamplingRequest, save_wav

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    tag = batch_tag or time.strftime("%H%M%S")
    base = seed_base if (seed_base is not None and seed_base > 0) else random.randint(1000, 90000)

    items: list[dict[str, Any]] = []
    for i in range(count):
        vid = f"b{tag}_{i + 1:02d}"
        seed = base + i * 17
        ts = time.time()
        req = SamplingRequest(
            text=text,
            voice_caption=voice_caption,
            style_caption=style_caption,
            cfg_scale_voice=cfg_scale_voice,
            seed=seed,
        )
        res = runtime.synthesize(req)
        elapsed = round(time.time() - ts, 2)
        sr = res.sample_rate
        audio = res.audio
        n_samples = audio.shape[-1] if hasattr(audio, "shape") else len(audio)
        dur = round(n_samples / sr, 2)
        wav_file = out_path / f"{vid}.wav"
        save_wav(str(wav_file), audio, sr)
        del res, audio
        _clear_cuda_cache()

        items.append({
            "id": vid,
            "wav_path": str(wav_file),
            "seed": seed,
            "voice_caption": voice_caption,
            "style_caption": style_caption,
            "duration_sec": dur,
            "gen_sec": elapsed,
            "sample_rate": sr,
        })
        print(f"[gacha] {vid} ({i + 1}/{count}): {dur}s (生成 {elapsed}s, seed={seed})")

    meta = {
        "batch_tag": tag,
        "voice_caption": voice_caption,
        "style_caption": style_caption,
        "text": text,
        "items": items,
    }
    (out_path / f"batch_{tag}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return meta


def preview_clone(
    runtime: Any,
    ref_wav: str | Path,
    out_dir: str | Path = "/content/clone_preview",
    cfg_scale_speaker: float = 4.0,
) -> list[dict[str, str]]:
    """選択したマスター参照音声でシャッフル睡眠用の試し聴きを生成する。"""
    from irodori_tts.inference_runtime import SamplingRequest, save_wav

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    cases = [
        ("plain_3words", "素のクローン（3単語）", "鉛筆。カヌー。かぼちゃ。", None, 5.0),
        (
            "sleep_soft",
            "寝落ちトーン（soft+slow）",
            "<soft><slow>[gentle, breathy]おやすみなさい。[soft inhalation]鉛筆。[pause]かぼちゃ。[pause]灯台。</slow></soft>",
            "力を抜いた静かで優しい語り口。ゆっくりと落ち着いたテンポで話す。",
            cfg_scale_speaker,
        ),
    ]
    outputs: list[dict[str, str]] = []
    for cid, title, text, style, cfg_spk in cases:
        req = SamplingRequest(
            text=text, ref_wav=str(ref_wav), style_caption=style, cfg_scale_speaker=cfg_spk, seed=2026
        )
        res = runtime.synthesize(req)
        wav_file = out_path / f"{cid}.wav"
        save_wav(str(wav_file), res.audio, res.sample_rate)
        del res
        _clear_cuda_cache()
        outputs.append({"id": cid, "title": title, "wav_path": str(wav_file)})
    return outputs
