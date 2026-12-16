# TTS 音声生成手順（エージェント向け）

対象: `docs_internal/run_colab_job.py` / `src/tts_job.py` による JSON 駆動の音声生成・4 層 QA（デフォルト ON）・自動結合（WAV/MP3）。
対象外: 声質探索（`notebooks/01_voice_gacha.ipynb`）、`[]` 非言語素材の単発ガチャ（`notebooks/02_tag_gacha.ipynb`）。4 層 QA 閾値の正本は [audio_qa_filter.md](./audio_qa_filter.md)。

## 1. 実行境界とコマンド

| 条件 | コマンド |
| :--- | :--- |
| **通常（基本はこちら・4 層 QA 常時 ON）** | `.venv/bin/python docs_internal/run_colab_job.py <job.json> [--gpu T4\|L4]` |
| **フォールバック（Colab 不可時・既存 WAV 結合のみ）** | `.venv/bin/python src/tts_job.py <job.json>` |

- 両コマンドとも冒頭（モデル読込・Colab VM 起動前）で自動検証が走り、違反時は `ERROR: <箇所と原因> -> <次行動>` を返して即停止する。
- ローカル `src/tts_job.py` でも 4 層 QA（CPU）は動作するが低速なため、新規生成は原則 Colab GPU を使い、大量生成時は `bfloat16` 対応の `--gpu L4` を優先する。

## 2. ジョブ JSON 雛形（制約の正本: `src/tts_job_io.py`）

```json
{
  "out_dir": "docs_internal/sleep_tracks/sample",
  "concat": "final.mp3",
  "html": true,
  "defaults": {
    "ref_wav": "docs_internal/reference_voices/female_03_intellectual.wav",
    "style_caption": "落ち着いた穏やかなトーンで、ゆっくり丁寧に朗読する。",
    "pause_after_ms": 400
  },
  "qa": { "enabled": true, "mode": "sentence", "max_retries": 9 },
  "items": [
    { "silence_ms": 1500 },
    { "id": "01", "text": "こんばんは。ゆっくり深呼吸しましょう。" },
    { "silence_ms": 2000 },
    { "id": "02", "wav": "docs_internal/reference_voices/sigh.wav" },
    { "id": "03", "text": "おやすみなさい。" }
  ]
}
```

- 基本方針: `style_caption` 固定・タグなしの独立生成を標準とし、再生成効率のため句点区切りで 1〜2 文ずつ分割する。`qa.enabled` はデフォルト `true`（省略可）。試聴確認用には `"html": true`（`compare.html` 出力）を付ける。
- コード強制の初手ミス予告（詳細・修正指示は実行時の `ERROR:` に従う）:
  - `items` は `text` / `wav` / `silence_ms` の 3 択排他。`seconds` は禁止（`duration_scale` を使う）。
  - `text` は 100 文字以内、`[]` タグ禁止（事前生成 `wav` で挿入）、`<>` タグ適用率は 50% 未満。

## 3. 出力判定と部分再生成ループ（`src/tts_regen.py`）

- `OK: ...` のみ（`WARN:` なし）: 全件合格。そのまま完了とする。
- `WARN: id=<id> try=<best>/<total> u=<u> cer=<cer> reasons=<r> -> <次行動>` が出た場合:
  - 原則、十分な試行回数（例: `qa.max_retries: 9` = 最大 10 回）を回しても基準値を下回った箇所だけを対象に、`job.json` の該当アイテムの `text` や `style_caption` を修正する。
  - 部分再生成を実行すると、合格済みアイテムは再利用され、NG・変更箇所（または `--ids` 指定箇所）のみ新シードで再生成＋既存 OK 群の話者中央値を引き継いで QA＋`concat` 自動再結合される：
    - Colab GPU: `.venv/bin/python docs_internal/run_colab_job.py <job.json> --regen [--ids id1,id2]`
    - ローカル（Colab 不可時）: `.venv/bin/python src/tts_regen.py <job.json> [--ids id1,id2] [--max-retries N]`
