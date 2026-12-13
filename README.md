# tts_shuffle

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Ume-Chika/tts_shuffle/blob/main/notebooks/01_voice_gacha.ipynb)

認知シャッフル睡眠法（SDI）向けの音声生成・再生システム（BYOC: Google Colab + Google Drive + 静的PWA）。

## 構成

- `notebooks/01_voice_gacha.ipynb`: Colab GUI で Irodori-TTS v5-Small の参照音声ガチャ〜A vs B トーナメント選定〜試し聴きまで行うノートブック
- `src/voice_gacha.py`: プリセット定義・参照音声生成・クローン試聴ロジック
- `src/colab_tournament_ui.py`: Colab 出力セル内完結の A vs B トーナメント UI

## 使い方（参照音声ガチャ）

1. `notebooks/01_voice_gacha.ipynb` を Google Colab（推奨 GPU: L4 または T4）で開く。
2. **セル1** で環境セットアップと Google Drive 接続を実行（初回約2分）。
3. **セル2** のフォームでプリセットと本数（既定 8 本）を選び、参照音声ガチャを実行（L4 で約1分）。
4. **セル3** のセル内トーナメント（先頭6秒プレビュー＋A vs B 比較）でマスター音声を確定（48kHz WAV が Google Drive へ自動保存）。
5. **セル4** でシャッフル単語のクローン試し聴きを確認し、**セル5** で GPU ランタイムを解放。

## ライセンス・利用上の注意

- 音声生成エンジンには [Irodori-TTS v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)（MIT License）を使用。
- 第三者の声の無断クローンは行わず、VoiceDesign で新規生成した架空の声または権利許諾のある音声のみを利用してください。
