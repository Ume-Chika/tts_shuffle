"""Colab 出力セル内で完結するオンデマンド配信型 A vs B トーナメント UI。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable

from src.colab_keep_ui import encode_preview_uri


def build_tournament_html(
    items: list[dict[str, Any]],
    select_cb: str = "tts_shuffle.select_master",
    audio_cb: str = "tts_shuffle.get_audio",
    on_demand: bool = True,
    preview_sec: int = 6,
) -> str:
    """ブラインド A vs B トーナメント HTML を生成（on_demand=True で音声埋め込みゼロ）。"""
    ids_json = json.dumps([it["id"] for it in items], ensure_ascii=False)
    preloaded = {} if on_demand else {it["id"]: encode_preview_uri(it["wav_path"]) for it in items}
    cache_json = json.dumps(preloaded, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="UTF-8"><style>
  .ts-wrap {{ font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans",sans-serif; background:#111318; color:#e8ecf1; padding:18px; border-radius:12px; max-width:820px; }}
  .ts-top {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; font-size:0.9rem; color:#9aa4b2; }}
  .ts-bar {{ background:#1f2533; height:7px; border-radius:999px; overflow:hidden; margin-bottom:14px; }}
  .ts-fill {{ background:#5b9bff; height:100%; width:0%; transition:width .25s; }}
  .ts-pair {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:12px; }}
  .ts-card {{ background:#1a1f29; border:1px solid #2b3344; border-radius:10px; padding:14px; }}
  .ts-card h3 {{ margin:0 0 8px; font-size:1rem; display:flex; justify-content:space-between; }}
  .ts-card audio {{ width:100%; height:36px; margin-bottom:8px; }}
  .ts-row {{ display:flex; gap:8px; flex-wrap:wrap; }}
  .ts-btn {{ flex:1; padding:9px 10px; border:none; border-radius:7px; font-weight:600; cursor:pointer; background:#2d6cdf; color:#fff; font-size:0.88rem; }}
  .ts-btn:hover {{ background:#3b7cf0; }}
  .ts-sub {{ background:#262e3f; color:#cfd8e8; flex:0 0 auto; }}
  .ts-ok {{ background:#1f7a4c; }}
  .ts-msg {{ margin-top:10px; padding:10px 12px; border-radius:8px; background:#16241d; border:1px solid #2b5c42; color:#b8f0d0; font-size:0.88rem; display:none; }}
</style></head><body>
<div class="ts-wrap">
  <div class="ts-top"><strong id="ts-title">A vs B 聴き比べ</strong><span id="ts-step"></span></div>
  <div class="ts-bar"><div class="ts-fill" id="ts-fill"></div></div>
  <div id="ts-arena">
    <div class="ts-pair">
      <div class="ts-card">
        <h3>候補 A <span id="ts-la" style="color:#8c96a6;font-size:0.8rem"></span></h3>
        <audio id="ts-aa" controls></audio>
        <div class="ts-row">
          <button class="ts-btn ts-sub" onclick="tsPreview('A')">▶ 先頭{preview_sec}秒</button>
          <button class="ts-btn" onclick="tsPick('A')">A が好み</button>
          <button class="ts-btn ts-ok" onclick="tsLock('A')">即決定</button>
        </div>
      </div>
      <div class="ts-card">
        <h3>候補 B <span id="ts-lb" style="color:#8c96a6;font-size:0.8rem"></span></h3>
        <audio id="ts-ab" controls></audio>
        <div class="ts-row">
          <button class="ts-btn ts-sub" onclick="tsPreview('B')">▶ 先頭{preview_sec}秒</button>
          <button class="ts-btn" onclick="tsPick('B')">B が好み</button>
          <button class="ts-btn ts-ok" onclick="tsLock('B')">即決定</button>
        </div>
      </div>
    </div>
    <div class="ts-row">
      <button class="ts-btn ts-sub" onclick="tsUndo()">← 1試合戻る</button>
      <button class="ts-btn ts-sub" onclick="tsReset()">やり直す</button>
    </div>
  </div>
  <div class="ts-msg" id="ts-msg"></div>
</div>
<script>
const TS_IDS = {ids_json};
const TS_CACHE = {cache_json};
const TS_TOTAL = Math.max(1, TS_IDS.length - 1);
let tsHist = [];
let tsTimer = null;
const aa = document.getElementById("ts-aa"), ab = document.getElementById("ts-ab");
aa.addEventListener("play", () => ab.pause());
ab.addEventListener("play", () => aa.pause());

function tsStopAll() {{ clearTimeout(tsTimer); aa.pause(); ab.pause(); }}
async function tsLoadUri(id) {{
  if (TS_CACHE[id]) return TS_CACHE[id];
  if (window.google && google.colab && google.colab.kernel) {{
    const res = await google.colab.kernel.invokeFunction("{audio_cb}", [id], {{}});
    const uri = res && res.data && res.data["application/json"] ? res.data["application/json"].uri : "";
    if (uri) TS_CACHE[id] = uri;
    return uri;
  }}
  return "";
}}
function tsPreview(side) {{
  tsStopAll();
  const el = side === "A" ? aa : ab;
  el.currentTime = 0; el.play();
  tsTimer = setTimeout(() => el.pause(), {preview_sec * 1000});
}}
function tsState() {{
  let pool = [...TS_IDS], idx = 0, round = 1;
  while (pool.length > 1) {{
    const next = [];
    for (let i = 0; i < pool.length; i += 2) {{
      if (i + 1 >= pool.length) {{ next.push(pool[i]); continue; }}
      const rec = tsHist[idx++];
      if (!rec) return {{ done: false, a: pool[i], b: pool[i+1], step: idx, round }};
      next.push(rec);
    }}
    pool = next; round++;
  }}
  return {{ done: true, winner: pool[0] }};
}}
function tsNotify(winnerId) {{
  const msg = document.getElementById("ts-msg");
  msg.style.display = "block";
  msg.textContent = `参照音声を確定中: ${{winnerId}} ...`;
  if (window.google && google.colab && google.colab.kernel) {{
    google.colab.kernel.invokeFunction("{select_cb}", [winnerId], {{}})
      .then(() => {{ msg.textContent = `確定しました: ${{winnerId}}。参照音声を保存済みです。次のセルへ進めます。`; }})
      .catch(err => {{ msg.textContent = `確定: ${{winnerId}} / 保存エラー: ${{err}}`; }});
  }} else {{
    msg.textContent = `確定しました: ${{winnerId}} / ローカルプレビュー`;
  }}
}}
async function tsRender() {{
  tsStopAll();
  const st = tsState();
  if (st.done) {{
    document.getElementById("ts-arena").style.display = "none";
    document.getElementById("ts-fill").style.width = "100%";
    document.getElementById("ts-step").textContent = "完了";
    tsNotify(st.winner);
    return;
  }}
  document.getElementById("ts-arena").style.display = "block";
  document.getElementById("ts-msg").style.display = "none";
  document.getElementById("ts-step").textContent = `第 ${{st.step}} / ${{TS_TOTAL}} 試合（R${{st.round}}）読み込み中...`;
  document.getElementById("ts-fill").style.width = `${{((st.step - 1) / TS_TOTAL) * 100}}%`;
  document.getElementById("ts-la").textContent = st.a;
  document.getElementById("ts-lb").textContent = st.b;
  const [ua, ub] = await Promise.all([tsLoadUri(st.a), tsLoadUri(st.b)]);
  aa.src = ua; ab.src = ub;
  document.getElementById("ts-step").textContent = `第 ${{st.step}} / ${{TS_TOTAL}} 試合（R${{st.round}}）`;
}}
function tsPick(side) {{
  const st = tsState(); if (st.done) return;
  tsHist.push(side === "A" ? st.a : st.b);
  tsRender();
}}
function tsLock(side) {{
  const st = tsState(); if (st.done) return;
  const win = side === "A" ? st.a : st.b;
  tsStopAll();
  document.getElementById("ts-arena").style.display = "none";
  document.getElementById("ts-fill").style.width = "100%";
  document.getElementById("ts-step").textContent = "即決定";
  tsNotify(win);
}}
function tsUndo() {{ if (tsHist.length) {{ tsHist.pop(); tsRender(); }} }}
function tsReset() {{ tsHist = []; tsRender(); }}
tsRender();
</script></body></html>"""


def render_colab_tournament(
    meta: dict[str, Any],
    save_dir: str | Path = "/content/reference_voices",
    reference_name: str = "reference_voice",
    on_select: Callable[[Path, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Colab 上でオンデマンド型トーナメントUIを表示し、確定結果を参照音声WAVで保存する。"""
    from IPython.display import HTML, JSON, display

    state: dict[str, Any] = {"selected_id": None, "reference_wav": None}
    items_by_id = {it["id"]: it for it in meta["items"]}
    dest_dir = Path(save_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    select_cb = "tts_shuffle.select_reference"
    audio_cb = "tts_shuffle.get_audio"

    def _on_get_audio(vid: str) -> Any:
        item = items_by_id.get(vid)
        uri = encode_preview_uri(item["wav_path"]) if item else ""
        return JSON({"id": vid, "uri": uri})

    def _on_select(winner_id: str) -> None:
        item = items_by_id[winner_id]
        dst_wav = dest_dir / f"{reference_name}.wav"
        dst_meta = dest_dir / f"{reference_name}.json"
        shutil.copy2(item["wav_path"], dst_wav)
        dst_meta.write_text(
            json.dumps(
                {
                    **item,
                    "voice_caption": item.get("voice_caption") or meta.get("voice_caption"),
                    "style_caption": item.get("style_caption") or meta.get("style_caption"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        state["selected_id"] = winner_id
        state["reference_wav"] = str(dst_wav)
        print(f"[reference] 保存完了: {dst_wav} / 元ID: {winner_id}")
        if on_select:
            on_select(dst_wav, item)

    is_colab = False
    try:
        from google.colab import output  # type: ignore

        output.register_callback(audio_cb, _on_get_audio)
        output.register_callback(select_cb, _on_select)
        is_colab = True
    except ImportError:
        pass

    display(HTML(build_tournament_html(meta["items"], select_cb=select_cb, audio_cb=audio_cb, on_demand=is_colab)))
    return state
