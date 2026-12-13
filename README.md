# tts_shuffle

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Ume-Chika/tts_shuffle/blob/main/notebooks/01_voice_gacha.ipynb)

認知シャッフル睡眠法（SDI）向けの音声生成・再生システム（BYOC: Google Colab + Google Drive + 静的PWA）。

## 構成

- `notebooks/01_voice_gacha.ipynb`: Colab GUI で Irodori-TTS v5-Small の参照音声ガチャ〜キープ〜トーナメント選定〜試し聴きまで行うノートブック
- `src/voice_gacha.py`: プロンプト組み立て・参照音声生成・クローン試聴ロジック
- `src/colab_keep_ui.py`: セル内で試聴・キープ箱へ追加する UI
- `src/colab_tournament_ui.py`: キープ箱の音声で A vs B トーナメントを行う UI

## 使い方（参照音声ガチャ）

1. 上記 **Open in Colab** からノートブックを開く（GPU: T4 / L4）。
2. **セル1** で環境セットアップ（Google Drive 連携オフでも試用可能）。
3. **セル2〜4 をループ**: 性別・年齢・声域・雰囲気を選んで数本ずつ生成し、気に入った音声だけキープ箱へ保存。
4. **セル5** でキープ箱に溜まった音声の A vs B トーナメントを行い、マスター参照音声（48kHz WAV）を確定。
5. **セル6** でシャッフル単語の試し聴き（＋任意でPCへ直接ダウンロード）、**セル7** で GPU を解放。

## ライセンス・利用上の注意

- 音声生成エンジンには [Irodori-TTS v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)（MIT License）を使用。
- 第三者の声の無断クローンは行わず、VoiceDesign で新規生成した架空の声または権利許諾のある音声のみを利用してください。
