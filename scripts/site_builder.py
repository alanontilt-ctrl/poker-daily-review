"""Static HTML site generator for PokerBankrollTracker Daily Hands & 100/200 AI Reviews.

Generates self-contained, zero-dependency, responsive HTML pages under `docs/`:
  - docs/index.html
  - docs/poker_50_100_<YYYY-MM-DD>.html
  - docs/poker_100_200_<YYYY-MM-DD>.html  (upgraded with interactive AI review cards + GTO Wizard HH export)
  - docs/poker_200_400_plus_<YYYY-MM-DD>.html
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from scripts.hand_facts import compute_hand_facts
from scripts.hand_parser import to_pokerstars_hh
from scripts.knowledge_loader import get_knowledge_stats, load_player_db

SUIT_META = {
    "s": ("♠", "black"),
    "c": ("♣", "black"),
    "h": ("♥", "red"),
    "d": ("♦", "red"),
}

STAKES_CONFIG = {
    "50_100": {
        "short_label": "50/100",
        "title": "50/100 级别",
        "subtitle": "盲注 50/100 公开牌局（含完整行动线、代码校验硬数据与 GTO Wizard HH 导出）",
        "accent": "#2563eb",
        "accent_soft": "#eff6ff",
        "show_blinds_prefix": False,
        "has_ai_review": True,
    },
    "100_200": {
        "short_label": "100/200",
        "title": "100/200 级别",
        "subtitle": "盲注 100/200 公开牌局（含完整行动线、代码校验硬数据与 GTO Wizard HH 导出）",
        "accent": "#0f766e",
        "accent_soft": "#f0fdfa",
        "show_blinds_prefix": False,
        "has_ai_review": True,
    },
    "200_400_plus": {
        "short_label": "200/400+",
        "title": "200/400+ 级别",
        "subtitle": "含 200/400、300/600、500/1000、1000/2000+ 公开牌局",
        "accent": "#7c3aed",
        "accent_soft": "#f5f3ff",
        "show_blinds_prefix": True,
        "has_ai_review": False,
    },
}

VERDICT_CLASS = {
    "亮点": "v-good",
    "优秀": "v-good",
    "标准": "v-std",
    "可优化": "v-warn",
    "偏离": "v-warn",
    "偏离但可接受": "v-warn",
    "漏损": "v-bad",
    "失误": "v-bad",
    "决策建议": "v-decision",
}


def esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def json_for_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def render_cards_html(cards: list[str], empty_text: str = "-") -> str:
    if not cards:
        return f'<span class="muted">{esc(empty_text)}</span>'
    parts = []
    for c in cards:
        if len(c) == 2:
            rank = c[0].upper()
            sym, color = SUIT_META.get(c[1].lower(), (c[1], "black"))
            parts.append(f'<span class="card-chip {color}">{esc(rank)}{sym}</span>')
        else:
            parts.append(f'<span class="card-chip black">{esc(c)}</span>')
    return '<span class="cards-wrap">' + "".join(parts) + "</span>"


def render_rating_badge(rating: str) -> str:
    r = (rating or "").strip()
    cls = "rate-std"
    if r.startswith("A"):
        cls = "rate-a"
    elif r.startswith("B"):
        cls = "rate-b"
    elif r.startswith("C") or r.startswith("D"):
        cls = "rate-c"
    elif "决策" in r:
        cls = "rate-dec"
    return f'<span class="rate-badge {cls}">{esc(r)}</span>'


BASE_CSS = """
:root {
  --bg: #f8fafc;
  --card: #ffffff;
  --border: #e2e8f0;
  --text: #0f172a;
  --muted: #64748b;
  --blue: #2563eb;
  --teal: #0f766e;
  --purple: #7c3aed;
  --amber: #f59e0b;
  --red: #dc2626;
  --shadow: 0 1px 3px rgba(15, 23, 42, .06), 0 1px 2px rgba(15, 23, 42, .04);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 24px 16px 64px;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  line-height: 1.55;
}
a { color: var(--blue); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 1120px; margin: 0 auto; }
.wrap-narrow { max-width: 820px; margin: 0 auto; }
.hero {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 24px 28px;
  box-shadow: var(--shadow);
  margin-bottom: 18px;
}
.hero h1 { margin: 0 0 6px; font-size: 23px; letter-spacing: -0.01em; }
.hero p { margin: 0; color: var(--muted); font-size: 14px; }
.hero-badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.badge {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
  background: #f1f5f9; color: #334155;
}
.badge-teal { background: #ccfbf1; color: #115e59; }
.badge-blue { background: #dbeafe; color: #1d4ed8; }
.badge-purple { background: #ede9fe; color: #6d28d9; }
.badge-amber { background: #fef3c7; color: #92400e; }
.back-link { display: inline-block; margin-bottom: 10px; font-size: 13px; color: var(--muted); }
.back-link:hover { color: var(--text); }
.cards-wrap { display: inline-flex; gap: 3px; flex-wrap: wrap; align-items: center; }
.card-chip {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 26px; padding: 1px 5px; border-radius: 5px;
  font-size: 12.5px; font-weight: 700; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  background: #f8fafc; border: 1px solid #cbd5e1;
}
.card-chip.red { color: #dc2626; border-color: #fecaca; background: #fff5f5; }
.card-chip.black { color: #0f172a; }
.muted { color: var(--muted); }
.toolbar {
  position: sticky; top: 10px; z-index: 20;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
  background: rgba(255, 255, 255, .95); backdrop-filter: blur(8px);
  border: 1px solid var(--border); border-radius: 14px; padding: 11px 14px;
  box-shadow: 0 4px 14px rgba(15, 23, 42, .06); margin-bottom: 16px;
}
.toolbar-group { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.btn {
  appearance: none; border: 1px solid var(--border); background: #fff; color: var(--text);
  border-radius: 9px; padding: 6px 12px; font-size: 13px; font-weight: 600; cursor: pointer;
  transition: all .15s ease; display: inline-flex; align-items: center; gap: 5px;
}
.btn:hover { background: #f8fafc; border-color: #cbd5e1; text-decoration: none; }
.btn-primary { background: var(--teal); color: #fff; border-color: var(--teal); }
.btn-primary:hover { background: #115e59; border-color: #115e59; color: #fff; }
.btn-blue { background: var(--blue); color: #fff; border-color: var(--blue); }
.btn-blue:hover { background: #1d4ed8; color: #fff; }
.btn-filter.active { background: #0f172a; color: #fff; border-color: #0f172a; }
.btn-ghost { background: transparent; border-color: transparent; color: var(--muted); }
.btn-ghost:hover { background: #f1f5f9; color: var(--text); }
.btn-sm { padding: 4px 9px; font-size: 12px; border-radius: 7px; }
.progress-pill {
  font-size: 12.5px; font-weight: 600; color: #334155;
  background: #f1f5f9; padding: 5px 10px; border-radius: 999px;
}
.star-btn {
  border: none; background: transparent; cursor: pointer; font-size: 18px; line-height: 1;
  color: #cbd5e1; padding: 2px 4px;
}
.star-btn.fav { color: var(--amber); }
.toast {
  position: fixed; right: 20px; bottom: 20px; z-index: 999;
  background: #0f172a; color: #fff; padding: 10px 16px; border-radius: 10px;
  font-size: 13px; font-weight: 600; box-shadow: 0 10px 25px rgba(15,23,42,.25);
  opacity: 0; transform: translateY(8px); pointer-events: none; transition: all .2s ease;
}
.toast.show { opacity: 1; transform: translateY(0); }
.footer { margin-top: 28px; text-align: center; color: var(--muted); font-size: 12.5px; }
"""

INDEX_EXTRA_CSS = """
.weekly-banner {
  background: linear-gradient(135deg, #0f172a 0%, #134e4a 100%);
  color: #fff; border-radius: 16px; padding: 20px 24px; margin-bottom: 18px;
  box-shadow: 0 6px 20px rgba(15, 23, 42, .12);
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px;
}
.weekly-banner h2 { margin: 0 0 4px; font-size: 18px; color: #fff; }
.weekly-banner p { margin: 0; font-size: 13px; color: #cbd5e1; }
.weekly-cta {
  background: #14b8a6; color: #042f2e; font-weight: 800; font-size: 13.5px;
  padding: 10px 16px; border-radius: 10px; white-space: nowrap;
}
.weekly-cta:hover { background: #2dd4bf; text-decoration: none; }
.day-card {
  background: var(--card); border: 1px solid var(--border); border-radius: 14px;
  padding: 18px 20px; box-shadow: var(--shadow); margin-bottom: 14px;
}
.day-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 12px; }
.day-date { font-size: 18px; font-weight: 700; display: inline-flex; align-items: center; gap: 8px; }
.day-meta { font-size: 12.5px; color: var(--muted); }
.tier-links { display: flex; flex-wrap: wrap; gap: 10px; }
.tier-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px;
  border-radius: 10px; font-size: 13.5px; font-weight: 600; border: 1px solid transparent;
  transition: transform .12s ease, box-shadow .12s ease;
}
.tier-pill:hover { transform: translateY(-1px); box-shadow: 0 4px 10px rgba(15,23,42,.08); text-decoration: none; }
.tier-50 { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.tier-100 { background: #f0fdfa; color: #0f766e; border-color: #99f6e4; }
.tier-200 { background: #f5f3ff; color: #6d28d9; border-color: #ddd6fe; }
.tier-ai-tag {
  font-size: 11px; padding: 1px 6px; border-radius: 999px;
  background: #0f766e; color: #fff; font-weight: 700;
}
.tier-ai-tag.blue { background: #2563eb; }
"""

TABLE_EXTRA_CSS = """
.table-card {
  background: var(--card); border: 1px solid var(--border); border-radius: 14px;
  box-shadow: var(--shadow); overflow: hidden;
}
table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
thead th {
  text-align: left; font-size: 12px; color: var(--muted); font-weight: 700;
  background: #f8fafc; border-bottom: 1px solid var(--border); padding: 11px 12px;
}
tbody td { padding: 11px 12px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; }
tbody tr:last-child td { border-bottom: none; }
tbody tr.seen { background: #f8fafc; opacity: .74; }
tbody tr.hidden-row { display: none; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.pot-val { font-weight: 700; color: #0f172a; }
.empty-state { text-align: center; padding: 48px 20px; color: var(--muted); }
@media (max-width: 780px) {
  thead { display: none; }
  tbody tr { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px; border-bottom: 1px solid var(--border); }
  tbody td { border: none; padding: 2px 4px; }
}
"""

REVIEW_EXTRA_CSS = """
.hand-card {
  background: var(--card); border: 1px solid var(--border); border-radius: 16px;
  box-shadow: var(--shadow); margin-bottom: 14px; overflow: hidden;
  transition: border-color .15s ease;
}
.hand-card.seen { border-color: #cbd5e1; }
.hand-card.seen .hand-head { background: #f8fafc; opacity: .88; }
.hand-card.hidden-row { display: none; }
.hand-head {
  padding: 14px 18px; display: flex; flex-wrap: wrap; align-items: center;
  justify-content: space-between; gap: 12px;
}
.hand-main { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; flex: 1; min-width: 280px; }
.hand-idx {
  width: 28px; height: 28px; border-radius: 8px; background: #f1f5f9; color: #334155;
  display: inline-flex; align-items: center; justify-content: center; font-weight: 700; font-size: 13px;
}
.hand-id-block { display: flex; flex-direction: column; }
.hand-id-line { font-weight: 700; font-size: 14px; display: flex; align-items: center; gap: 8px; }
.hand-sub-line { font-size: 12.5px; color: var(--muted); }
.hand-cards-zone { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.zone-item { display: flex; flex-direction: column; gap: 2px; }
.zone-label { font-size: 11px; color: var(--muted); font-weight: 600; }
.hand-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.rate-badge {
  display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px;
  font-size: 12px; font-weight: 800;
}
.rate-a { background: #dcfce7; color: #166534; }
.rate-b { background: #dbeafe; color: #1e40af; }
.rate-c { background: #fee2e2; color: #991b1b; }
.rate-dec { background: #fef3c7; color: #92400e; }
.rate-std { background: #f1f5f9; color: #334155; }
.headline-strip {
  padding: 0 18px 12px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  font-size: 13.5px;
}
.headline-text { font-weight: 600; color: #0f172a; }
.tag-chip {
  font-size: 11.5px; padding: 2px 8px; border-radius: 999px;
  background: #f0fdfa; color: #0f766e; border: 1px solid #ccfbf1; font-weight: 600;
}
.review-body {
  border-top: 1px solid var(--border); background: #fbfdff; padding: 18px;
  display: none;
}
.hand-card.expanded .review-body { display: block; }
.profile-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px; margin-bottom: 16px;
}
.profile-box {
  background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 9px 12px;
}
.profile-k { font-size: 11px; color: var(--muted); font-weight: 600; }
.profile-v { font-size: 13.5px; font-weight: 700; margin-top: 2px; }
.two-col { display: grid; grid-template-columns: 1.55fr 1fr; gap: 16px; }
@media (max-width: 860px) { .two-col { grid-template-columns: 1fr; } }
.sec-title { font-size: 13px; font-weight: 700; color: #334155; margin: 0 0 10px; display: flex; align-items: center; gap: 6px; }
.street-card {
  background: #fff; border: 1px solid var(--border); border-radius: 12px;
  padding: 11px 14px; margin-bottom: 10px;
}
.street-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.street-name { font-weight: 700; font-size: 13.5px; }
.verdict-pill { font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
.v-good { background: #dcfce7; color: #166534; }
.v-std { background: #f1f5f9; color: #334155; }
.v-warn { background: #fef3c7; color: #92400e; }
.v-bad { background: #fee2e2; color: #991b1b; }
.v-decision { background: #ede9fe; color: #5b21b6; }
.street-analysis { font-size: 13.5px; color: #1e293b; margin: 0; }
.pot-before-pill {
  font-size: 11.5px; font-weight: 600; padding: 2px 8px; border-radius: 999px;
  background: #f1f5f9; color: #475569; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.risk-note {
  margin: 8px 0 0; padding: 8px 10px; border-radius: 8px;
  background: #f8fafc; border-left: 3px solid #94a3b8;
  font-size: 12.5px; color: #334155;
}
.risk-note strong { color: #0f172a; }
.sd-badge {
  display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px;
  font-size: 11.5px; font-weight: 700; background: #f1f5f9; color: #334155;
}
.sd-full { background: #e0f2fe; color: #0369a1; }
.sd-one { background: #f1f5f9; color: #334155; }
.sd-fold { background: #f8fafc; color: #64748b; border: 1px solid #e2e8f0; }
.sd-dec { background: #fef3c7; color: #92400e; }
.side-box {
  background: #fff; border: 1px solid var(--border); border-radius: 12px;
  padding: 12px 14px; margin-bottom: 12px;
}
.side-box ul { margin: 6px 0 0; padding-left: 18px; font-size: 13px; color: #1e293b; }
.side-box li { margin-bottom: 5px; }
.gtow-box {
  background: linear-gradient(135deg, #f0fdfa 0%, #eff6ff 100%);
  border: 1px solid #99f6e4; border-radius: 12px; padding: 12px 14px; margin-bottom: 12px;
}
.gtow-box p { margin: 4px 0 10px; font-size: 13px; color: #134e4a; }
.timeline-pre {
  background: #0f172a; color: #e2e8f0; border-radius: 10px; padding: 12px 14px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px;
  white-space: pre-wrap; line-height: 1.55; margin: 0; overflow-x: auto;
}
.pending-ai {
  background: #fffbeb; border: 1px solid #fde68a; color: #92400e;
  border-radius: 10px; padding: 12px 14px; font-size: 13px; margin-bottom: 12px;
}
"""


def build_index_html(manifest: dict[str, Any], data_dir: Path | None = None) -> str:
    days = manifest.get("days") or []
    updated_at = manifest.get("updated_at") or ""
    kb_stats = get_knowledge_stats()

    weekly_meta = "每周一 08:00 自动汇总过去 7 天 50/100 与 100/200 的全部 100+BB 大底池牌谱（编号索引 + Claude Sonnet 深度思考周报）"
    if data_dir:
        ws_path = data_dir / "weekly_summary.json"
        if ws_path.exists():
            try:
                ws = json.loads(ws_path.read_text(encoding="utf-8"))
                weekly_meta = (
                    f"最新一期：{ws.get('period', '')} · 共 {ws.get('sample_count', 0)} 手 100+BB 大底池"
                    f"（更新于 {ws.get('generated_at', '')}）"
                )
            except Exception:
                pass

    cards_html: list[str] = []
    for d in days:
        date_str = d["date"]
        c50 = int(d.get("count_50_100", 0))
        c100 = int(d.get("count_100_200", 0))
        c200 = int(d.get("count_200_400_plus", 0))
        bb100_50 = d.get("count_100bb_50_100")
        bb100_100 = d.get("count_100bb_100_200")
        priv = int(d.get("private_skipped", 0))
        tag_50 = f'<span class="tier-ai-tag blue">100+BB: {bb100_50}</span>' if bb100_50 else ""
        tag_100 = f'<span class="tier-ai-tag">100+BB: {bb100_100}</span>' if bb100_100 else ""

        cards_html.append(
            f"""
            <div class="day-card">
              <div class="day-top">
                <div class="day-date">
                  <span>{esc(date_str)}</span>
                  <span class="badge">UTC+8</span>
                </div>
                <div class="day-meta">跳过私密牌局：{priv} 局</div>
              </div>
              <div class="tier-links">
                <a class="tier-pill tier-100" href="poker_100_200_{esc(date_str)}.html">
                  100/200 级别 ({c100} 局) {tag_100}
                </a>
                <a class="tier-pill tier-50" href="poker_50_100_{esc(date_str)}.html">
                  50/100 级别 ({c50} 局) {tag_50}
                </a>
                <a class="tier-pill tier-200" href="poker_200_400_plus_{esc(date_str)}.html">
                  200/400+ 级别 ({c200} 局)
                </a>
              </div>
            </div>
            """
        )

    body_list = "\n".join(cards_html) if cards_html else '<div class="day-card muted">暂无数据，请先运行抓取脚本。</div>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PokerBankrollTracker 每日公开牌谱 &amp; 每周 100+BB 深度周报</title>
  <style>{BASE_CSS}{INDEX_EXTRA_CSS}</style>
</head>
<body>
  <div class="wrap-narrow">
    <header class="hero">
      <h1>PokerBankrollTracker 每日牌谱库 &amp; 每周 100+BB 周报</h1>
      <p>每天凌晨 00:15 零成本自动抓取前一日 50/100、100/200 与 200/400+ 公开牌局并完成硬数学校验；每周一自动调用 Claude Sonnet 5.6 汇总全周 100+BB 大底池深度周报。</p>
      <div class="hero-badges">
        <span class="badge badge-blue">⚡ 每日自动抓取 &amp; 代码硬校验</span>
        <span class="badge badge-teal">📋 一键复制 / 下载 GTO Wizard HH</span>
        <span class="badge badge-purple">📚 熟人档案 {kb_stats['player_profiles']} · GTO 经验 {kb_stats['solver_lessons']}</span>
      </div>
    </header>

    <div class="weekly-banner">
      <div>
        <h2>📊 每周 100+BB 大底池深度周报（带编号索引与跳转）</h2>
        <p>{esc(weekly_meta)}</p>
      </div>
      <a class="weekly-cta" href="weekly.html">打开本周 100+BB 周报 →</a>
    </div>

    <main>
      {body_list}
    </main>
    <footer class="footer">最近更新：{esc(updated_at)}</footer>
  </div>
</body>
</html>
"""


def build_table_page_html(
    date_str: str,
    stakes_key: str,
    hands: list[dict[str, Any]],
    private_skipped: int,
) -> str:
    cfg = STAKES_CONFIG[stakes_key]
    show_blinds = cfg["show_blinds_prefix"]
    rows: list[str] = []
    hh_store: dict[str, str] = {}

    for idx, h in enumerate(hands, start=1):
        hid = h["hid"]
        hh_store[str(hid)] = to_pokerstars_hh(h)

        blinds_prefix = f"[{h['stakes_label']}] " if show_blinds else ""
        g_desc = f"{blinds_prefix}{h['game_type']} · {h['seats']}人"
        hero_sub = f'<div class="muted" style="font-size:11px">{esc(h["hero_label"])}</div>' if h.get("hero_label") else ""
        rows.append(
            f"""
            <tr class="hand-row" data-hid="{hid}" data-url="{esc(h['url'])}">
              <td class="mono muted">{idx}</td>
              <td class="mono">{esc(h['time'])}</td>
              <td class="mono"><strong>{hid}</strong></td>
              <td>{esc(g_desc)}</td>
              <td>{render_cards_html(h.get('hero_cards') or [])}{hero_sub}</td>
              <td>{render_cards_html(h.get('board') or [])}</td>
              <td class="pot-val mono">{h['pot']:,}<div class="muted" style="font-size:11px">{h['pot_bb']} BB</div></td>
              <td><input type="checkbox" class="seen-cb" aria-label="已看" /></td>
              <td><button type="button" class="star-btn" aria-label="收藏">☆</button></td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <a class="btn btn-sm btn-blue open-link" href="{esc(h['url'])}" target="_blank" rel="noopener">打开 ↗</a>
                  <button type="button" class="btn btn-sm copy-hh-btn" data-hid="{hid}">复制 HH</button>
                  <button type="button" class="btn btn-sm dl-hh-btn" data-hid="{hid}">下载 .txt</button>
                </div>
              </td>
            </tr>
            """
        )

    table_inner = (
        f"""
        <table>
          <thead>
            <tr>
              <th>#</th><th>时间 (UTC+8)</th><th>Hand-ID</th><th>游戏类型与人数</th>
              <th>焦点底牌</th><th>公共牌</th><th>Pot 底池</th><th>已看</th><th>收藏</th><th>操作</th>
            </tr>
          </thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
        """
        if rows
        else '<div class="empty-state">当日该级别暂无公开牌局。</div>'
    )

    storage_key = f"pbt_progress_{stakes_key}_{date_str}"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PokerBankrollTracker 公开牌局汇总 · {esc(cfg['title'])} ({esc(date_str)})</title>
  <style>{BASE_CSS}{TABLE_EXTRA_CSS}</style>
</head>
<body>
  <div class="wrap">
    <a class="back-link" href="index.html">← 返回每日汇总目录</a>
    <header class="hero">
      <h1>PokerBankrollTracker 公开牌局汇总 · {esc(cfg['title'])} ({esc(date_str)})</h1>
      <p>日期：{esc(date_str)} (UTC+8) · {esc(cfg['subtitle'])} · 共 <strong>{len(hands)}</strong> 局公开牌局（当日跳过私密牌局 {private_skipped} 局）</p>
    </header>

    <div class="toolbar">
      <div class="toolbar-group">
        <button type="button" class="btn btn-primary" id="btnNextUnseen">▶ 打开下一局未看</button>
        <button type="button" class="btn btn-filter active" data-filter="all">全部</button>
        <button type="button" class="btn btn-filter" data-filter="unseen">只看未看</button>
        <button type="button" class="btn btn-filter" data-filter="fav">⭐ 只看收藏</button>
      </div>
      <div class="toolbar-group">
        <span class="progress-pill" id="progressPill">已看 0 / {len(hands)} · 收藏 0</span>
        <button type="button" class="btn btn-ghost btn-sm" id="btnReset">重置进度</button>
      </div>
    </div>

    <div class="table-card">{table_inner}</div>
  </div>
  <div class="toast" id="toast"></div>
  <script type="application/json" id="hhStore">{json_for_script(hh_store)}</script>
  <script>
  (function() {{
    const KEY = {json.dumps(storage_key)};
    const HH_STORE = JSON.parse(document.getElementById('hhStore').textContent || '{{}}');
    const rows = Array.from(document.querySelectorAll('.hand-row'));
    let state = {{ seen: {{}}, fav: {{}} }};
    try {{ state = Object.assign(state, JSON.parse(localStorage.getItem(KEY) || '{{}}')); }} catch (e) {{}}
    let currentFilter = 'all';

    function save() {{ try {{ localStorage.setItem(KEY, JSON.stringify(state)); }} catch (e) {{}} }}
    function showToast(msg) {{
      const t = document.getElementById('toast');
      t.textContent = msg; t.classList.add('show');
      clearTimeout(window.__toastT);
      window.__toastT = setTimeout(() => t.classList.remove('show'), 3600);
    }}
    function getHH(id) {{
      return HH_STORE[String(id)] || '';
    }}
    function downloadHH(id) {{
      const hh = getHH(id);
      if (!hh) {{ showToast('该手牌无可用 HH 文本'); return; }}
      const blob = new Blob([hh + '\\n'], {{ type: 'text/plain;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `hand_${{id}}_pbt.txt`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast(`已下载 ${{a.download}}，在 GTO Wizard 点右上角「上传」→「选择文件」导入`);
    }}
    function render() {{
      let seenN = 0, favN = 0;
      rows.forEach(r => {{
        const id = r.dataset.hid;
        const isSeen = !!state.seen[id];
        const isFav = !!state.fav[id];
        if (isSeen) seenN++;
        if (isFav) favN++;
        r.classList.toggle('seen', isSeen);
        r.querySelector('.seen-cb').checked = isSeen;
        const sb = r.querySelector('.star-btn');
        sb.classList.toggle('fav', isFav);
        sb.textContent = isFav ? '★' : '☆';
        let show = true;
        if (currentFilter === 'unseen') show = !isSeen;
        else if (currentFilter === 'fav') show = isFav;
        r.classList.toggle('hidden-row', !show);
      }});
      document.getElementById('progressPill').textContent = `已看 ${{seenN}} / ${{rows.length}} · 收藏 ${{favN}}`;
    }}

    rows.forEach(r => {{
      const id = r.dataset.hid;
      r.querySelector('.seen-cb').addEventListener('change', e => {{
        state.seen[id] = e.target.checked; save(); render();
      }});
      r.querySelector('.star-btn').addEventListener('click', () => {{
        state.fav[id] = !state.fav[id]; save(); render();
      }});
      r.querySelector('.open-link').addEventListener('click', () => {{
        state.seen[id] = true; save(); render();
      }});
      r.querySelectorAll('.copy-hh-btn').forEach(btn => {{
        btn.addEventListener('click', async () => {{
          const hh = getHH(id);
          try {{
            await navigator.clipboard.writeText(hh);
            showToast(`已复制 Hand #${{id}}！在 GTO Wizard 点右上角「上传」抽屉后按 Ctrl+V 粘贴`);
          }} catch (_) {{ showToast('复制失败，请直接点「下载 .txt」上传'); }}
        }});
      }});
      r.querySelectorAll('.dl-hh-btn').forEach(btn => {{
        btn.addEventListener('click', () => downloadHH(id));
      }});
    }});

    document.querySelectorAll('.btn-filter').forEach(btn => {{
      btn.addEventListener('click', () => {{
        currentFilter = btn.dataset.filter;
        document.querySelectorAll('.btn-filter').forEach(b => b.classList.toggle('active', b === btn));
        render();
      }});
    }});

    document.getElementById('btnNextUnseen').addEventListener('click', () => {{
      const next = rows.find(r => !state.seen[r.dataset.hid]);
      if (!next) {{ alert('本页所有手牌都已经看完了！'); return; }}
      state.seen[next.dataset.hid] = true; save(); render();
      next.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      window.open(next.dataset.url, '_blank', 'noopener');
    }});

    document.getElementById('btnReset').addEventListener('click', () => {{
      if (!confirm('确定要重置本设备上的已看和收藏进度吗？')) return;
      state = {{ seen: {{}}, fav: {{}} }}; save(); render();
    }});

    render();
    if (location.hash && location.hash.startsWith('#hand-')) {{
      const target = document.querySelector(location.hash);
      if (target) {{
        target.classList.add('expanded');
        setTimeout(() => target.scrollIntoView({{ behavior: 'smooth', block: 'start' }}), 80);
      }}
    }}
  }})();
  </script>
</body>
</html>
"""


def build_review_page_html(
    date_str: str,
    stakes_key: str,
    hands: list[dict[str, Any]],
    reviews: dict[str, dict[str, Any]],
    private_skipped: int,
) -> str:
    cfg = STAKES_CONFIG[stakes_key]
    stakes_lbl = cfg["short_label"]
    reviewed_cnt = sum(
        1 for h in hands if isinstance(reviews.get(str(h["hid"])), dict) and (reviews[str(h["hid"])].get("street_notes") or reviews[str(h["hid"])].get("streets"))
    )
    cards_html: list[str] = []
    hh_store: dict[str, str] = {}

    sd_cls_map = {
        "完整摊牌": "sd-full",
        "单方亮牌": "sd-one",
        "弃牌结束": "sd-fold",
        "未完结决策点": "sd-dec",
    }

    player_db = load_player_db()
    for idx, h in enumerate(hands, start=1):
        hid = h["hid"]
        facts = compute_hand_facts(h, player_db=player_db)
        rev = reviews.get(str(hid))
        is_v2 = bool(rev and rev.get("street_notes"))
        is_v1 = bool(rev and not is_v2 and rev.get("streets"))
        has_rev = is_v2 or is_v1
        pot_bb = float(h.get("pot_bb") or 0)
        is_big_pot = pot_bb >= 100.0
        hh_store[str(hid)] = to_pokerstars_hh(h)
        expanded_cls = " expanded" if idx == 1 else ""

        sd_short = facts["showdown_short"]
        sd_cls = sd_cls_map.get(sd_short, "sd-one")
        big_pill = '<span class="badge badge-amber" style="padding:2px 8px">🔥 100+BB</span>' if is_big_pot else ""
        think_pill = '<span class="badge badge-purple" style="padding:2px 8px">🧠 深度思考</span>' if (rev and rev.get("thinking_used")) else ""
        status_badge_html = f'<span class="sd-badge {sd_cls}">{esc(sd_short)}</span>{big_pill}{think_pill}'

        # Headline & tags strip (objective only)
        if has_rev:
            tags_html = "".join(f'<span class="tag-chip">{esc(t)}</span>' for t in (rev.get("tags") or [])[:4])
            headline_strip = f"""
            <div class="headline-strip">
              <span class="headline-text">{esc(rev.get('headline'))}</span>
              {tags_html}
            </div>
            """
        else:
            headline_strip = ""

        gtow_tip = "GTO Wizard v4 导入：点右上角「上传」抽屉后按 Ctrl+V 粘贴，或下载 .txt 用「选择文件」导入。"

        # Expandable body
        if is_v2:
            streets_blocks = []
            for st in rev.get("street_notes") or []:
                pot_lbl = st.get("pot_before_street") or ""
                pot_pill = f'<span class="pot-before-pill">行动前底池：{esc(pot_lbl)}</span>' if pot_lbl else ""
                q_risk = st.get("question_or_risk") or ""
                streets_blocks.append(
                    f"""
                    <div class="street-card">
                      <div class="street-top">
                        <span class="street-name">{esc(st.get('street'))}</span>
                        {pot_pill}
                      </div>
                      <p class="street-analysis">{esc(st.get('summary'))}</p>
                      <div class="risk-note"><strong>复核疑问 / 潜在风险：</strong>{esc(q_risk)}</div>
                    </div>
                    """
                )

            key_facts_li = "".join(f"<li>{esc(k)}</li>" for k in (rev.get("key_facts") or []))
            hypo_li = "".join(f"<li>{esc(x)}</li>" for x in (rev.get("exploitative_hypotheses") or []))
            hypo_box = (
                f'<div class="side-box"><h3 class="sec-title">🧪 待验证剥削假设</h3><ul>{hypo_li}</ul></div>'
                if hypo_li
                else ""
            )
            solver_guide = rev.get("solver_check_guide") or "请核对有效筹码、开池尺度、Ante 及抽水设置后再在 GTO Wizard 中查验。"
            hero_cat = facts["hero_hand_category"]["category"]
            beating_str = " / ".join(facts["hero_hand_category"]["beating_hand_categories"]) or "无"

            spr_parts = [f"{k} {v['spr']}" for k, v in (facts.get("spr_by_street") or {}).items()]
            spr_summary = " / ".join(spr_parts) if spr_parts else facts["flop_spr_display"]
            lint_tag = " · 合规校验通过" if rev.get("lint_passed", True) else " · 待人工复核"
            review_inner = f"""
              <div class="profile-grid">
                <div class="profile-box"><div class="profile-k">焦点玩家与牌力（代码校验）</div><div class="profile-v">{esc(facts['hero_label'])} · {esc(hero_cat)}</div></div>
                <div class="profile-box"><div class="profile-k">有效筹码 &amp; 位置</div><div class="profile-v">{esc(facts['effective_stack_display'])} · {esc(facts['hero_relative_position'])}</div></div>
                <div class="profile-box"><div class="profile-k">底池类型 &amp; 各街 SPR</div><div class="profile-v">{esc(facts['pot_type'])} · SPR {esc(spr_summary)}</div></div>
                <div class="profile-box"><div class="profile-k">摊牌 / 底池核对</div><div class="profile-v">{esc(facts['showdown_type'])}</div></div>
              </div>
              <div class="two-col">
                <div>
                  <h3 class="sec-title">📋 逐街结构化整理（非结果导向）</h3>
                  {''.join(streets_blocks)}
                </div>
                <div>
                  <div class="side-box">
                    <h3 class="sec-title">📌 客观硬事实 &amp; 信息缺口</h3>
                    <ul>{key_facts_li}</ul>
                  </div>
                  <div class="gtow-box">
                    <h3 class="sec-title" style="color:#0f766e">⚡ GTO Wizard 核验指引</h3>
                    <p>{esc(solver_guide)}</p>
                    <p style="font-size:12px;color:#475569;margin-top:-4px">💡 {esc(gtow_tip)}</p>
                    <div style="display:flex;gap:8px;flex-wrap:wrap">
                      <button type="button" class="btn btn-sm btn-primary copy-hh-btn" data-hid="{hid}">📋 复制标准 HH</button>
                      <button type="button" class="btn btn-sm dl-hh-btn" data-hid="{hid}">⬇️ 下载 .txt</button>
                      <a class="btn btn-sm" href="https://app.gtowizard.com/analyze/v4/uploads" target="_blank" rel="noopener">打开 GTO Wizard ↗</a>
                    </div>
                  </div>
                  {hypo_box}
                </div>
              </div>
              <details style="margin-top:12px">
                <summary style="cursor:pointer;font-size:13px;font-weight:700;color:#475569">查看完整中文行动线与程序校验牌面（模型：{esc(rev.get('model') or 'AI')}{lint_tag}）</summary>
                <pre class="timeline-pre" style="margin-top:8px">{esc(h.get('summary_text'))}

[程序预校验硬数据]
底池类型：{esc(facts['pot_type'])} | 位置：{esc(facts['hero_relative_position'])}
底池核对：{esc(facts['pot_audit'])}
牌面特征：{esc(facts['board_texture_facts']['final_board']['summary'])}
Hero 牌力：{esc(facts['hero_hand_category']['category'])} ({esc(facts['hero_hand_category']['kicker_verified'])})
可能击败 Hero 的牌力类别：{esc(beating_str)}</pre>
              </details>
            """
        elif is_v1:
            sp = rev.get("spot_profile") or {}
            streets_blocks = []
            for st in rev.get("streets") or []:
                streets_blocks.append(
                    f"""
                    <div class="street-card">
                      <div class="street-top">
                        <span class="street-name">{esc(st.get('street'))}</span>
                      </div>
                      <p class="street-analysis">{esc(st.get('analysis'))}</p>
                    </div>
                    """
                )
            takeaways_li = "".join(f"<li>{esc(k)}</li>" for k in (rev.get("key_takeaways") or []))
            gtow_hint = rev.get("gto_wizard_hint") or "可导出标准 PokerStars HH 到 GTO Wizard 核验。"
            review_inner = f"""
              <div class="profile-grid">
                <div class="profile-box"><div class="profile-k">焦点玩家</div><div class="profile-v">{esc(sp.get('focus_player'))}</div></div>
                <div class="profile-box"><div class="profile-k">有效筹码</div><div class="profile-v">{esc(facts['effective_stack_display'])}</div></div>
                <div class="profile-box"><div class="profile-k">Flop SPR</div><div class="profile-v">{esc(facts['flop_spr_display'])}</div></div>
                <div class="profile-box"><div class="profile-k">摊牌口径</div><div class="profile-v">{esc(facts['showdown_type'])}</div></div>
              </div>
              <div class="two-col">
                <div>
                  <h3 class="sec-title">📋 逐街整理</h3>
                  {''.join(streets_blocks)}
                </div>
                <div>
                  <div class="gtow-box">
                    <h3 class="sec-title" style="color:#0f766e">⚡ GTO Wizard 核验指引</h3>
                    <p>{esc(gtow_hint)}</p>
                    <div style="display:flex;gap:8px;flex-wrap:wrap">
                      <button type="button" class="btn btn-sm btn-primary copy-hh-btn" data-hid="{hid}">📋 复制标准 HH</button>
                      <button type="button" class="btn btn-sm dl-hh-btn" data-hid="{hid}">⬇️ 下载 .txt</button>
                      <a class="btn btn-sm" href="https://app.gtowizard.com/analyze/v4/uploads" target="_blank" rel="noopener">打开 GTO Wizard ↗</a>
                    </div>
                  </div>
                  <div class="side-box"><h3 class="sec-title">📌 核心要点</h3><ul>{takeaways_li}</ul></div>
                </div>
              </div>
              <details style="margin-top:12px">
                <summary style="cursor:pointer;font-size:13px;font-weight:700;color:#475569">查看完整中文行动线</summary>
                <pre class="timeline-pre" style="margin-top:8px">{esc(h.get('summary_text'))}</pre>
              </details>
            """
        else:
            hero_cat = facts["hero_hand_category"]["category"]
            beating_str = " / ".join(facts["hero_hand_category"]["beating_hand_categories"]) or "无"
            spr_parts = [f"{k} {v['spr']}" for k, v in (facts.get("spr_by_street") or {}).items()]
            spr_summary = " / ".join(spr_parts) if spr_parts else facts["flop_spr_display"]
            review_inner = f"""
              <div class="profile-grid">
                <div class="profile-box"><div class="profile-k">焦点玩家与牌力（代码校验）</div><div class="profile-v">{esc(facts['hero_label'])} · {esc(hero_cat)}</div></div>
                <div class="profile-box"><div class="profile-k">有效筹码 &amp; 位置</div><div class="profile-v">{esc(facts['effective_stack_display'])} · {esc(facts['hero_relative_position'])}</div></div>
                <div class="profile-box"><div class="profile-k">底池类型 &amp; 各街 SPR</div><div class="profile-v">{esc(facts['pot_type'])} · SPR {esc(spr_summary)}</div></div>
                <div class="profile-box"><div class="profile-k">摊牌口径</div><div class="profile-v">{esc(facts['showdown_type'])}</div></div>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;align-items:center">
                <button type="button" class="btn btn-sm btn-primary copy-hh-btn" data-hid="{hid}">📋 复制标准 HH</button>
                <button type="button" class="btn btn-sm dl-hh-btn" data-hid="{hid}">⬇️ 下载 .txt</button>
                <a class="btn btn-sm" href="https://app.gtowizard.com/analyze/v4/uploads" target="_blank" rel="noopener">打开 GTO Wizard ↗</a>
                <a class="btn btn-sm" href="weekly.html">📊 查看 100+BB 周报 →</a>
              </div>
              <pre class="timeline-pre">{esc(h.get('summary_text'))}

[程序预校验硬数据]
底池类型：{esc(facts['pot_type'])} | 位置：{esc(facts['hero_relative_position'])}
底池核对：{esc(facts['pot_audit'])}
牌面特征：{esc(facts['board_texture_facts']['final_board']['summary'])}
Hero 牌力：{esc(facts['hero_hand_category']['category'])} ({esc(facts['hero_hand_category']['kicker_verified'])})
可能击败 Hero 的牌力类别：{esc(beating_str)}</pre>
            """

        hero_caption = f" ({h['hero_label']})" if h.get("hero_label") else ""
        cards_html.append(
            f"""
            <article id="hand-{hid}" class="hand-card hand-row{expanded_cls}"
              data-hid="{hid}"
              data-url="{esc(h['url'])}"
              data-has-ai="{'1' if has_rev else '0'}"
              data-big-pot="{'1' if is_big_pot else '0'}">
              <div class="hand-head">
                <div class="hand-main">
                  <span class="hand-idx">{idx}</span>
                  <div class="hand-id-block">
                    <div class="hand-id-line">
                      <span class="mono">#{hid}</span>
                      {status_badge_html}
                      <span class="muted mono" style="font-size:12px">{esc(h['time'])}</span>
                    </div>
                    <div class="hand-sub-line">{esc(h['game_type'])} · {h['seats']}人桌</div>
                  </div>
                  <div class="hand-cards-zone">
                    <div class="zone-item">
                      <span class="zone-label">焦点底牌{esc(hero_caption)}</span>
                      {render_cards_html(h.get('hero_cards') or [])}
                    </div>
                    <div class="zone-item">
                      <span class="zone-label">公共牌</span>
                      {render_cards_html(h.get('board') or [], '翻前结束')}
                    </div>
                    <div class="zone-item">
                      <span class="zone-label">底池 Pot</span>
                      <span class="pot-val mono">{h['pot']:,} <span class="muted" style="font-weight:500">({h['pot_bb']} BB)</span></span>
                    </div>
                  </div>
                </div>
                <div class="hand-actions">
                  <label style="display:inline-flex;align-items:center;gap:4px;font-size:12.5px;cursor:pointer;margin-right:4px">
                    <input type="checkbox" class="seen-cb" /> 已看
                  </label>
                  <button type="button" class="star-btn" aria-label="收藏">☆</button>
                  <button type="button" class="btn btn-sm toggle-review-btn">展开/收起整理</button>
                  <button type="button" class="btn btn-sm copy-hh-btn" data-hid="{hid}">复制 HH</button>
                  <button type="button" class="btn btn-sm dl-hh-btn" data-hid="{hid}">下载 .txt</button>
                  <a class="btn btn-sm btn-blue open-link" href="{esc(h['url'])}" target="_blank" rel="noopener">官方回放 ↗</a>
                </div>
              </div>
              {headline_strip}
              <div class="review-body">{review_inner}</div>
            </article>
            """
        )

    main_content = "\n".join(cards_html) if cards_html else f'<div class="hero muted" style="text-align:center">当日 {esc(stakes_lbl)} 级别暂无公开牌局。</div>'
    storage_key = f"pbt_progress_{stakes_key}_{date_str}"

    big_100_cnt = sum(1 for h in hands if float(h.get("pot_bb") or 0) >= 100.0)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(stakes_lbl)} 每日公开牌局汇总 ({esc(date_str)})</title>
  <style>{BASE_CSS}{REVIEW_EXTRA_CSS}</style>
</head>
<body>
  <div class="wrap">
    <a class="back-link" href="index.html">← 返回每日汇总目录</a>
    <header class="hero">
      <h1>{esc(stakes_lbl)} 级别每日公开牌局汇总 ({esc(date_str)})</h1>
      <p>日期：{esc(date_str)} (UTC+8) · 共 <strong>{len(hands)}</strong> 局 {esc(stakes_lbl)} 公开牌局（其中 <strong>100+BB 大底池 {big_100_cnt} 局</strong>；当日跳过私密牌局 {private_skipped} 局）</p>
      <div class="hero-badges">
        <a class="badge badge-teal" href="weekly.html" style="text-decoration:none">📊 打开每周 100+BB 深度周报 →</a>
        <span class="badge badge-blue">⚡ 一键复制 / 下载 PokerStars HH 导入 GTO Wizard</span>
      </div>
    </header>

    <div class="toolbar">
      <div class="toolbar-group">
        <button type="button" class="btn btn-primary" id="btnNextUnseen">▶ 打开下一局未看</button>
        <button type="button" class="btn btn-filter active" data-filter="all">全部</button>
        <button type="button" class="btn btn-filter" data-filter="unseen">只看未看</button>
        <button type="button" class="btn btn-filter" data-filter="fav">⭐ 只看收藏</button>
        <button type="button" class="btn btn-filter" data-filter="bigpot">🔥 100+BB 大底池</button>
      </div>
      <div class="toolbar-group">
        <button type="button" class="btn btn-sm" id="btnToggleAll">全部展开 / 收起</button>
        <span class="progress-pill" id="progressPill">已看 0 / {len(hands)} · 收藏 0</span>
        <button type="button" class="btn btn-ghost btn-sm" id="btnReset">重置进度</button>
      </div>
    </div>

    <main>{main_content}</main>
  </div>
  <div class="toast" id="toast"></div>
  <script type="application/json" id="hhStore">{json_for_script(hh_store)}</script>
  <script>
  (function() {{
    const KEY = {json.dumps(storage_key)};
    const HH_STORE = JSON.parse(document.getElementById('hhStore').textContent || '{{}}');
    const rows = Array.from(document.querySelectorAll('.hand-row'));
    let state = {{ seen: {{}}, fav: {{}} }};
    try {{ state = Object.assign(state, JSON.parse(localStorage.getItem(KEY) || '{{}}')); }} catch (e) {{}}
    let currentFilter = 'all';

    function save() {{ try {{ localStorage.setItem(KEY, JSON.stringify(state)); }} catch (e) {{}} }}
    function showToast(msg) {{
      const t = document.getElementById('toast');
      t.textContent = msg; t.classList.add('show');
      clearTimeout(window.__toastT);
      window.__toastT = setTimeout(() => t.classList.remove('show'), 3800);
    }}
    function getHH(id) {{
      return HH_STORE[String(id)] || '';
    }}
    function downloadHH(id) {{
      const hh = getHH(id);
      if (!hh) {{ showToast('该手牌无可用 HH 文本'); return; }}
      const blob = new Blob([hh + '\\n'], {{ type: 'text/plain;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `hand_${{id}}_pbt.txt`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast(`已下载 ${{a.download}}，在 GTO Wizard 点右上角「上传」→「选择文件」导入`);
    }}
    function render() {{
      let seenN = 0, favN = 0;
      rows.forEach(r => {{
        const id = r.dataset.hid;
        const isSeen = !!state.seen[id];
        const isFav = !!state.fav[id];
        if (isSeen) seenN++;
        if (isFav) favN++;
        r.classList.toggle('seen', isSeen);
        r.querySelector('.seen-cb').checked = isSeen;
        const sb = r.querySelector('.star-btn');
        sb.classList.toggle('fav', isFav);
        sb.textContent = isFav ? '★' : '☆';
        let show = true;
        if (currentFilter === 'unseen') show = !isSeen;
        else if (currentFilter === 'fav') show = isFav;
        else if (currentFilter === 'bigpot') show = r.dataset.bigPot === '1';
        else if (currentFilter === 'ai') show = r.dataset.hasAi === '1';
        r.classList.toggle('hidden-row', !show);
      }});
      document.getElementById('progressPill').textContent = `已看 ${{seenN}} / ${{rows.length}} · 收藏 ${{favN}}`;
    }}

    rows.forEach(r => {{
      const id = r.dataset.hid;
      r.querySelector('.seen-cb').addEventListener('change', e => {{
        state.seen[id] = e.target.checked; save(); render();
      }});
      r.querySelector('.star-btn').addEventListener('click', () => {{
        state.fav[id] = !state.fav[id]; save(); render();
      }});
      r.querySelector('.open-link').addEventListener('click', () => {{
        state.seen[id] = true; save(); render();
      }});
      r.querySelector('.toggle-review-btn').addEventListener('click', () => {{
        r.classList.toggle('expanded');
      }});
      r.querySelectorAll('.copy-hh-btn').forEach(btn => {{
        btn.addEventListener('click', async () => {{
          const hh = getHH(id);
          try {{
            await navigator.clipboard.writeText(hh);
            showToast(`已复制 Hand #${{id}}！在 GTO Wizard 点右上角「上传」抽屉后按 Ctrl+V 粘贴`);
          }} catch (_) {{ showToast('复制失败，请直接点「下载 .txt」上传'); }}
        }});
      }});
      r.querySelectorAll('.dl-hh-btn').forEach(btn => {{
        btn.addEventListener('click', () => downloadHH(id));
      }});
    }});

    document.querySelectorAll('.btn-filter').forEach(btn => {{
      btn.addEventListener('click', () => {{
        currentFilter = btn.dataset.filter;
        document.querySelectorAll('.btn-filter').forEach(b => b.classList.toggle('active', b === btn));
        render();
      }});
    }});

    document.getElementById('btnToggleAll').addEventListener('click', () => {{
      const anyCollapsed = rows.some(r => !r.classList.contains('expanded'));
      rows.forEach(r => r.classList.toggle('expanded', anyCollapsed));
    }});

    document.getElementById('btnNextUnseen').addEventListener('click', () => {{
      const next = rows.find(r => !state.seen[r.dataset.hid]);
      if (!next) {{ alert('本页所有 {stakes_lbl} 手牌都已经看完了！'); return; }}
      state.seen[next.dataset.hid] = true;
      next.classList.add('expanded');
      save(); render();
      next.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      window.open(next.dataset.url, '_blank', 'noopener');
    }});

    document.getElementById('btnReset').addEventListener('click', () => {{
      if (!confirm('确定要重置本设备上的已看和收藏进度吗？')) return;
      state = {{ seen: {{}}, fav: {{}} }}; save(); render();
    }});

    render();
    if (location.hash && location.hash.startsWith('#hand-')) {{
      const target = document.querySelector(location.hash);
      if (target) {{
        target.classList.add('expanded');
        setTimeout(() => target.scrollIntoView({{ behavior: 'smooth', block: 'start' }}), 80);
      }}
    }}
  }})();
  </script>
</body>
</html>
"""


def build_all_pages(data_dir: Path, docs_dir: Path, manifest: dict[str, Any]) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")
    (docs_dir / "index.html").write_text(build_index_html(manifest, data_dir=data_dir), encoding="utf-8")

    for day_entry in manifest.get("days") or []:
        date_str = day_entry["date"]
        hands_path = data_dir / f"hands_{date_str}.json"
        if not hands_path.exists():
            continue
        day_data = json.loads(hands_path.read_text(encoding="utf-8"))
        hands_by_tier = day_data.get("hands") or {}
        priv = int(day_data.get("private_skipped", 0))

        # AI review pages for 50/100 and 100/200
        for tier in ("50_100", "100_200"):
            rev_path = data_dir / f"reviews_{tier}_{date_str}.json"
            rev_map = json.loads(rev_path.read_text(encoding="utf-8")) if rev_path.exists() else {}
            html_rev = build_review_page_html(
                date_str,
                tier,
                hands_by_tier.get(tier) or [],
                rev_map,
                priv,
            )
            (docs_dir / f"poker_{tier}_{date_str}.html").write_text(html_rev, encoding="utf-8")

        # Table page for 200/400+
        html_200 = build_table_page_html(
            date_str,
            "200_400_plus",
            hands_by_tier.get("200_400_plus") or [],
            priv,
        )
        (docs_dir / f"poker_200_400_plus_{date_str}.html").write_text(html_200, encoding="utf-8")
