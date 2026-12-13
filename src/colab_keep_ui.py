"""Colab 出力セル内で生成バッチを試聴し、キープ箱（上限20本）へ追加・ZIP退避する UI。"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

MAX_KEEP = 20


def ensure_preview_mp3(wav_path: str | Path) -> Path:
    """試聴用の軽量モノラル MP3 (64kbps) をキャッシュ生成して返す。"""
    src = Path(wav_path)
    mp3 = src.with_suffix(".preview.mp3")
    if mp3.exists():
        return mp3
    if shutil.which("ffmpeg"):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "1", "-b:a", "64k", str(mp3)],
            capture_output=True,
        )
        if proc.returncode == 0 and mp3.exists():
            return mp3
    return src


def encode_preview_uri(wav_path: str | Path) -> str:
    """軽量プレビュー音声を base64 Data URI にして返す。"""
    p = ensure_preview_mp3(wav_path)
    mime = "audio/mpeg" if p.suffix == ".mp3" else "audio/wav"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def load_keep_pool(keep_dir: str | Path = "/content/keep_pool") -> list[dict[str, Any]]:
    index_file = Path(keep_dir) / "keep_pool.json"
    if not index_file.exists():
        return []
    return json.loads(index_file.read_text(encoding="utf-8"))


def save_keep_pool(items: list[dict[str, Any]], keep_dir: str | Path = "/content/keep_pool") -> None:
    dest = Path(keep_dir)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "keep_pool.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def export_keep_zip(keep_dir: str | Path = "/content/keep_pool", zip_path: str | Path = "/content/keep_pool_backup.zip") -> Path:
    """キープ箱の無圧縮 WAV とメタデータを ZIP にまとめる。"""
    src = Path(keep_dir)
    out = Path(zip_path)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(src.glob("*")):
            if f.is_file() and not f.name.endswith(".preview.mp3"):
                zf.write(f, arcname=f.name)
    return out


def import_keep_zip(zip_path: str | Path, keep_dir: str | Path = "/content/keep_pool") -> list[dict[str, Any]]:
    """バックアップ ZIP からキープ箱を復元し、wav_path を現在ディレクトリへ補正する。"""
    dest = Path(keep_dir)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest)
    items = load_keep_pool(dest)
    for it in items:
        it["wav_path"] = str(dest / f"{it['id']}.wav")
        if Path(it["wav_path"]).exists():
            ensure_preview_mp3(it["wav_path"])
    items = items[:MAX_KEEP]
    save_keep_pool(items, dest)
    return items


def build_keep_picker_html(
    items: list[dict[str, Any]],
    current_keep_count: int = 0,
    callback_name: str = "tts_shuffle.add_to_keep",
    preview_sec: int = 6,
) -> str:
    payload = [{"id": it["id"], "uri": encode_preview_uri(it["wav_path"])} for it in items]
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
  <div class="kp-head"><strong>今回生成した音声からキープを選ぶ</strong><span id="kp-cnt">キープ数: {current_keep_count} / {MAX_KEEP} 本</span></div>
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
    <div class="kp-row"><strong>候補 #${{idx + 1}}</strong><span style="font-size:0.75rem;color:#8c96a6;">${{it.id}}</span></div>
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
  msg.textContent = `キープ箱へ保存中...`;
  if (window.google && google.colab && google.colab.kernel) {{
    google.colab.kernel.invokeFunction("{callback_name}", [ids], {{}})
      .then((res) => {{
        const d = res && res.data && res.data["application/json"] ? res.data["application/json"] : {{}};
        document.getElementById("kp-cnt").textContent = `キープ数: ${{d.total ?? "?"}} / {MAX_KEEP} 本`;
        msg.textContent = d.skipped_cap
          ? `${{d.added}} 本追加しました。上限 {MAX_KEEP} 本に達したため一部スキップしています。セル5へ進んでください。`
          : `${{d.added}} 本を追加しました。合計 ${{d.total}} / {MAX_KEEP} 本です。`;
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
    from IPython.display import HTML, JSON, display

    dest = Path(keep_dir)
    dest.mkdir(parents=True, exist_ok=True)
    items_by_id = {it["id"]: it for it in batch_meta["items"]}
    cb_name = "tts_shuffle.add_to_keep"

    def _on_add(selected_ids: list[str]) -> Any:
        pool = load_keep_pool(dest)
        existing = {x["id"] for x in pool}
        added, skipped_cap = 0, False
        for vid in selected_ids:
            if vid in existing or vid not in items_by_id:
                continue
            if len(pool) >= MAX_KEEP:
                skipped_cap = True
                break
            src = items_by_id[vid]
            dst_wav = dest / f"{vid}.wav"
            shutil.copy2(src["wav_path"], dst_wav)
            ensure_preview_mp3(dst_wav)
            pool.append({**src, "wav_path": str(dst_wav)})
            existing.add(vid)
            added += 1
        save_keep_pool(pool, dest)
        print(f"[keep] {added} 本追加 / キープ数 {len(pool)} / {MAX_KEEP} 本")
        return JSON({"added": added, "total": len(pool), "skipped_cap": skipped_cap})

    try:
        from google.colab import output  # type: ignore

        output.register_callback(cb_name, _on_add)
    except ImportError:
        pass

    current = load_keep_pool(dest)
    display(HTML(build_keep_picker_html(batch_meta["items"], len(current), callback_name=cb_name)))
    return current
