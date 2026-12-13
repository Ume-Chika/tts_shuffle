"""Irodori-TTS v5 参照音声ガチャのプリセット定義と生成ロジック。"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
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


@dataclass(frozen=True)
class VoicePreset:
    key: str
    label: str
    voice_caption: str
    style_caption: str
    cfg_scale_voice: float = 3.0


PRESETS: dict[str, VoicePreset] = {
    "honwaka_heroine": VoicePreset(
        key="honwaka_heroine",
        label="ほんわか・ヒロイン寄り（日本語・おすすめ）",
        voice_caption="可愛らしく柔らかな響きを持つ、やや高めの若い女性の声。耳当たりの良い、優しく落ち着いた質感。",
        style_caption="感情の起伏を抑えた、穏やかでほんわかとした静かな語り口。一定のペースで優しく話す。",
    ),
    "clear_narrator": VoicePreset(
        key="clear_narrator",
        label="ほんわか・クリア朗読寄り（日本語・安定）",
        voice_caption="可愛らしく柔らかな響きを持つ、やや高めの若い女性の声。濁りのないクリアでなめらかな質感、耳当たりの良い落ち着いた音色。",
        style_caption="感情の起伏を抑えた、穏やかでほんわかとした静かな語り口。一定のゆっくりしたペースで、力を抜いて優しく話す。",
    ),
    "studio_intellectual": VoicePreset(
        key="studio_intellectual",
        label="知的・スタジオクリア寄り（英語指定）",
        voice_caption="A calm, gentle young adult female voice with a clear, smooth mid-high pitch, soft resonance, lightly breathy texture, and clean studio-like clarity.",
        style_caption="Quiet, composed, soothing and flat-toned delivery at a slow, steady pace, avoiding cheerful or energetic inflection.",
    ),
    "calm_deep_male": VoicePreset(
        key="calm_deep_male",
        label="落ち着いた低音男性（重厚・静か）",
        voice_caption="温かみのある深い響きと、滑らかで重厚な低音域を持つ大人の男性の声。濁りのない落ち着いた質感。",
        style_caption="静かに冷静さを保つように、一定のゆっくりしたテンポで淡々と穏やかに語りかける。",
    ),
}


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


def run_gacha(
    runtime: Any,
    preset_key: str,
    count: int = 8,
    out_dir: str | Path = "/content/gacha_out",
    seed_base: int = 1001,
    custom_voice_caption: str = "",
    custom_style_caption: str = "",
    text: str = DEFAULT_NEUTRAL_TEXT,
) -> dict[str, Any]:
    """指定プリセットで参照音声を count 本生成し、メタデータを保存する。"""
    from irodori_tts.inference_runtime import SamplingRequest, save_wav

    preset = PRESETS[preset_key]
    voice_caption = custom_voice_caption.strip() or preset.voice_caption
    style_caption = custom_style_caption.strip() or preset.style_caption

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    items: list[dict[str, Any]] = []
    for i in range(count):
        vid = f"voice_{i + 1:02d}"
        seed = seed_base + i * 17
        ts = time.time()
        req = SamplingRequest(
            text=text,
            voice_caption=voice_caption,
            style_caption=style_caption,
            cfg_scale_voice=preset.cfg_scale_voice,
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

        item = {
            "id": vid,
            "wav_path": str(wav_file),
            "preset": preset_key,
            "seed": seed,
            "duration_sec": dur,
            "gen_sec": elapsed,
            "sample_rate": sr,
        }
        items.append(item)
        print(f"[gacha] {vid} ({i + 1}/{count}): {dur}s (生成 {elapsed}s)")

    meta = {
        "preset": asdict(preset),
        "voice_caption": voice_caption,
        "style_caption": style_caption,
        "text": text,
        "items": items,
    }
    meta_path = out_path / "gacha_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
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
            text=text,
            ref_wav=str(ref_wav),
            style_caption=style,
            cfg_scale_speaker=cfg_spk,
            seed=2026,
        )
        res = runtime.synthesize(req)
        wav_file = out_path / f"{cid}.wav"
        save_wav(str(wav_file), res.audio, res.sample_rate)
        outputs.append({"id": cid, "title": title, "wav_path": str(wav_file)})
    return outputs
