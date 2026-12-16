# tts_shuffle

- 参照音声ガチャ（`01_voice_gacha.ipynb`）: [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Ume-Chika/tts_shuffle/blob/main/notebooks/01_voice_gacha.ipynb)
- `[]` タグ素材ガチャ（`02_tag_gacha.ipynb`）: [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Ume-Chika/tts_shuffle/blob/main/notebooks/02_tag_gacha.ipynb)

認知シャッフル睡眠法向けの音声生成・再生システム。Google Colab 上で音声を生成し、ローカル保存して運用する。

## 設計方針

- **品質優先**: 生成速度や計算コストより聴感品質を優先する。
- 入眠用音声では、誤読・残響・ノイズ・声質崩れが覚醒要因になる。自動検品で異常を検知したチャンクは採用せず、別シードで再生成して基準を満たした音声のみを使用する。

## 構成

- `notebooks/01_voice_gacha.ipynb`: Irodori-TTS v5-Small で参照音声を作成・選定・ダウンロードする Colab ノートブック
- `notebooks/02_tag_gacha.ipynb`: 固定参照音声から `[]` 非言語タグ素材を生成・試聴・キープ・ダウンロードする Colab ノートブック
- `src/voice_gacha.py`: プロンプト組み立て・生成・クローン試聴ロジック
- `src/colab_keep_ui.py`: 生成音声の試聴・キープ箱管理・ZIP バックアップ UI
- `src/colab_tournament_ui.py`: キープ音声を A vs B で比較するトーナメント UI
- `src/tts_job.py` / `src/tts_job_io.py` / `src/tts_regen.py`: JSON 駆動の汎用音声生成・4層 QA 自動リトライ・部分再生成・無音挿入・結合（WAV/MP3）ランナー
- `src/audio_qa.py`: 4層 TTS 音声検品フィルター（DSP・UTMOS v1・ECAPA-TDNN・Whisper large-v3-turbo + pyopenjtalk）
- `docs/tts_generation_guide.md`: 音声生成手順・ジョブ JSON 仕様・安定生成の設計指針
- `docs/audio_qa_filter.md`: 12手法の検証結果・4層フィルター仕様・再生成フロー
- `corpus/meadow_100.json`: 草原テーマのシャッフル単語リスト（100語）

## 使い方

1. **Open in Colab** からノートブックを開く。
2. **セル1** で環境セットアップを実行する（初回約 1〜2 分、外部権限不要）。
3. **セル2〜4** で音声生成とキープ保存を繰り返す。
4. **セル5** でキープ音声を A vs B トーナメント比較し、参照音声を確定する。
5. **セル6** で試聴・ダウンロードする（単体 WAV / 複数 ZIP）。
6. **セル7** で GPU ランタイムを解放する。

## ライセンスと利用上の注意

- 音声生成には [Irodori-TTS v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)（MIT License）を使用。
- 声質の再現性を保つため、生成した参照音声（48kHz WAV）を保存して再利用する運用を前提とする。
- 生成した WAV は汎用形式のため、他の Irodori-TTS 対応ツールやデモ環境でも再利用できる。
- 実在人物・声優・既存キャラクターの名前をプロンプトに含めないこと。
- 生成音声の権利確認および利用・公開に伴う責任は利用者に帰属する。
