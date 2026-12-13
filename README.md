# tts_shuffle

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Ume-Chika/tts_shuffle/blob/main/notebooks/01_voice_gacha.ipynb)

認知シャッフル睡眠法向けの音声生成・再生システム。Google Colab 上で実行し、ローカル保存で運用します。

## 構成

- `notebooks/01_voice_gacha.ipynb`: Irodori-TTS v5-Small で参照音声を作成・選定・ダウンロードする Colab ノートブック
- `src/voice_gacha.py`: プロンプト組み立て・生成・クローン試聴ロジック
- `src/colab_keep_ui.py`: 生成音声の試聴・キープ箱管理・ZIP バックアップ UI
- `src/colab_tournament_ui.py`: 複数のキープ音声をオンデマンド比較する A vs B トーナメント UI

## 使い方

1. 上記 **Open in Colab** からノートブックを開く。
2. **セル1** で環境セットアップを実行。初回のみ約 1〜2 分、外部権限は不要。
3. **セル2〜4** を繰り返し、気に入った音声をキープ箱に保存。
4. **セル5** で複数のキープ音声を A vs B トーナメントで比較し、参照音声を確定。
5. **セル6** で試し聴きとダウンロードを実行。単体 WAV または複数 ZIP を選択可能。
6. **セル7** で GPU ランタイムを解放。

## ライセンスと利用上の注意

- 音声生成には [Irodori-TTS v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small) / MIT License を使用。
- 同じ声質を安定して再現するため、プロンプトではなく生成した参照音声を保存して使い回す運用を前提としています。
- プロンプトに実在人物・声優・既存キャラクターの名前を入れて似せる行為は行わないでください。
- 生成した音声の権利確認および利用・公開に伴う責任は利用者自身にあります。
