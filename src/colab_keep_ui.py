"""Colab 出力セル内で生成バッチを試聴し、キープ箱へ追加する UI。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from src.colab_tournament_ui import encode_audio_data_uri


def load_keep_pool(keep_dir: str | Path = "/content/keep_pool") -> list[dict[str, Any]]:
    """キープ箱に保存されている音声メタデータ一覧を返す。"""
    index_file = Path(keep_dir) / "keep_pool.json"
    if not index_file.exists():
        return []
    return json.loads(index_file.read_text(encoding="utf-8"))


def save_keep_pool(items: list[dict[str, Any]], keep_dir: str | Path = "/content/keep_pool") -> None:
    """キープ箱のメタデータ一覧を保存する。"""
    dest = Path(keep_dir)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "keep_pool.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def build_keep_picker_html(
    items: list[dict[str, Any]],
    current_keep_count: int = 0,
    callback_name: str = "tts_shuffle.add_to_keep",
    preview_sec: int = 6,
) -> str:
    """生成バッチからキープ対象をチェックして保存する HTML を返す。"""
    payload = [
        {"id": it["id"], "seed": it.get("seed", ""), "uri": encode_audio_data_uri(it["wav_path"])}
        for it in items
    ]
    data_json = json.dumps(payload, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="UTF-8"><style>
  .kp-wrap {{ font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans",sans-serif; background:#111318; color:#e8ecf1; padding:16px; border-radius:12px; max-width:860px; }}
  .kp-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; font-size:0.9rem; color:#9aa4b2; }}
  .kp-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:10px; margin-bottom:12px; }}
  .kp-card {{ background:#1a1f29; border:1px solid #2b3344; border-radius:10px; padding:12px; }}
  .kp-card.on {{ border-color:#4c8dff; background:#1b2538; }}
  .kp-card audio {{ width:100%; height:34px; margin:6px 0 8px; }}
  .kp-row {{ display:flex; justify-content:space-between; align-items:center; gap:8px; }}
  .kp-btn {{ padding:7px 12px; border:none; border-radius:7px; font-weight:600; cursor:pointer; background:#2d6cdf; color:#fff; font-size:0.85rem; }}
  .kp-sub {{ background:#262e3f; color:#cfd8e8; }}
  .kp-chk {{ display:flex; align-items:center; gap:6px; font-size:0.86rem; cursor:pointer; user-select:none; }}
  .kp-msg {{ margin-top:10px; padding:9px 12px; border-radius:8px; background:#16241d; border:1px solid #2b5c42; color:#b8f0d0; font-size:0.86rem; display:none; }}
</style></head><body>
<div class="kp-wrap">
  <div class="kp-head"><strong>今回生成した音声からキープを選ぶ</strong><span id="kp-cnt">現在のキープ数: {current_keep_count} 本</span></div>
  <div class="kp-grid" id="kp-grid"></div>
  <div class="kp-row">
    <button class="kp-btn" onclick="kpSave()">チェックした音声をキープ箱に保存</button>
    <span style="font-size:0.8rem;color:#8c96a6;">保存後、セル2〜4を繰り返すか、セル5のトーナメントへ進めます</span>
  </div>
  <div class="kp-msg" id="kp-msg"></div>
</div>
<script>
const KP_DATA = {data_json};
const KP_SEL = new Set();
let kpTimer = null;
const grid = document.getElementById("kp-grid");

KP_DATA.forEach((it, idx) => {{
  const card = document.createElement("div");
  card.className = "kp-card";
  card.id = "kp_c_" + it.id;
  card.innerHTML = `
    <div class="kp-row"><strong>#${{idx + 1}} (${{it.id}})</strong><span style="font-size:0.75rem;color:#8c96a6;">seed: ${{it.seed}}</span></div>
    <audio id="kp_a_${{it.id}}" controls src="${{it.uri}}"></audio>
    <div class="kp-row">
      <button class="kp-btn kp-sub" onclick="kpPrev('${{it.id}}')">▶ 先頭{preview_sec}秒</button>
      <label class="kp-chk"><input type="checkbox" onchange="kpToggle('${{it.id}}', this.checked)">キープする</label>
    </div>`;
  grid.appendChild(card);
}});

document.addEventListener("play", (e) => {{
  if (e.target.tagName === "AUDIO") {{
    document.querySelectorAll("audio").forEach((a) => {{ if (a !== e.target) a.pause(); }});
  }}
}}, true);

function kpPrev(id) {{
  clearTimeout(kpTimer);
  document.querySelectorAll("audio").forEach((a) => a.pause());
  const el = document.getElementById("kp_a_" + id);
  el.currentTime = 0; el.play();
  kpTimer = setTimeout(() => el.pause(), {preview_sec * 1000});
}}
function kpToggle(id, on) {{
  if (on) KP_SEL.add(id); else KP_SEL.delete(id);
  document.getElementById("kp_c_" + id).classList.toggle("on", on);
}}
function kpSave() {{
  const ids = [...KP_SEL];
  const msg = document.getElementById("kp-msg");
  msg.style.display = "block";
  if (!ids.length) {{ msg.textContent = "キープする音声にチェックを入れてください。"; return; }}
  msg.textContent = `キープ箱へ保存中 (${{ids.length}} 本)...`;
  if (window.google && google.colab && google.colab.kernel) {{
    google.colab.kernel.invokeFunction("{callback_name}", [ids], {{}})
      .then((res) => {{
        const total = res && res.data && res.data["application/json"] ? res.data["application/json"].total : "?";
        document.getElementById("kp-cnt").textContent = `現在のキープ数: ${{total}} 本`;
        msg.textContent = `${{ids.length}} 本をキープ箱へ追加しました（合計 ${{total}} 本）。セル2〜4で追加生成するか、セル5へ進めます。`;
      }})
      .catch(err => {{ msg.textContent = `保存エラー: ${{err}}`; }});
  }} else {{
    msg.textContent = `ローカルプレビュー: ${{ids.join(", ")}} を選択`;
  }}
}}
</script></body></html>"""


def render_keep_picker(
    batch_meta: dict[str, Any],
    keep_dir: str | Path = "/content/keep_pool",
) -> list[dict[str, Any]]:
    """Colab 上でキープ選択UIを表示し、選択された音声を keep_dir へコピー保存する。"""
    from IPython.display import HTML, JSON, display

    dest = Path(keep_dir)
    dest.mkdir(parents=True, exist_ok=True)
    items_by_id = {it["id"]: it for it in batch_meta["items"]}
    cb_name = "tts_shuffle.add_to_keep"

    def _on_add(selected_ids: list[str]) -> Any:
        pool = load_keep_pool(dest)
        existing = {x["id"] for x in pool}
        added = 0
        for vid in selected_ids:
            if vid in existing or vid not in items_by_id:
                continue
            src = items_by_id[vid]
            dst_wav = dest / f"{vid}.wav"
            shutil.copy2(src["wav_path"], dst_wav)
            entry = {**src, "wav_path": str(dst_wav)}
            pool.append(entry)
            existing.add(vid)
            added += 1
        save_keep_pool(pool, dest)
        print(f"[keep] {added} 本追加（キープ箱 合計 {len(pool)} 本）")
        return JSON({"added": added, "total": len(pool)})

    try:
        from google.colab import output  # type: ignore

        output.register_callback(cb_name, _on_add)
    except ImportError:
        pass

    current = load_keep_pool(dest)
    display(HTML(build_keep_picker_html(batch_meta["items"], len(current), callback_name=cb_name)))
    return current
