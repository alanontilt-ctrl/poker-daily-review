"""Weekly 100-1200BB AI Poker Report + Small-Pot (<100BB) Pool Tendencies generator (`docs/weekly.html`).

Collects:
  1. All 50/100 and 100/200 hands with `min_pot_bb <= Pot <= max_pot_bb` (default 100-1200 BB)
     over the past N days (default 7), numbered sequentially `[01]`, `[02]`, ...
  2. Aggregated daily small-pot (`<100 BB`) player pool statistics extracted during daily
     scraping (`data/pool_stats_<date>.json`, computed on the fly if missing).

Synthesizes a magazine-style weekly report with Claude Sonnet 5.6 (Extended Thinking)
where every `[01]` big-pot reference and small-pot `#Hand-ID` evidence citation is a
clickable jump link straight to its full card/timeline and official replayer.

Standalone usage (called by `.github/workflows/weekly_report.yml`):
  python3 -u scripts/weekly_report.py --days 7 --min-pot-bb 100 --max-pot-bb 1200 --generate-summary
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.ai_reviewer import generate_weekly_synthesis
from scripts.hand_facts import compute_hand_facts
from scripts.hand_parser import TZ_CST, to_pokerstars_hh
from scripts.knowledge_loader import get_knowledge_stats, load_player_db
from scripts.pool_analyzer import aggregate_weekly_pool_stats

REPO_WEB_BASE = "https://github.com/alanontilt-ctrl/poker-daily-review/edit/main"
SUIT_META = {"s": ("♠", "black"), "c": ("♣", "black"), "h": ("♥", "red"), "d": ("♦", "red")}


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _json_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _fmt_pct(val: Any) -> str:
    if val is None:
        return "—"
    return f"{val}%"


def _render_cards_html(cards_raw: list[str], empty_text: str = "-") -> str:
    if not cards_raw:
        return f'<span class="muted">{_esc(empty_text)}</span>'
    parts = []
    for c in cards_raw:
        if len(c) == 2:
            r = c[0].upper()
            sym, col = SUIT_META.get(c[1].lower(), (c[1], "black"))
            parts.append(f'<span class="card-chip {col}">{_esc(r)}{sym}</span>')
        else:
            parts.append(f'<span class="card-chip black">{_esc(c)}</span>')
    return '<span class="cards-wrap">' + "".join(parts) + "</span>"


REF_TOKEN_RE = re.compile(r"\[(\d{1,3})\]|#?(\b\d{6,7}\b)")


def _linkify_refs(
    text: str,
    idx_map: dict[str, dict[str, Any]],
    hid_map: dict[int, dict[str, Any]],
    small_hid_map: dict[int, dict[str, Any]] | None = None,
) -> str:
    """Single-pass replacement turning `[01]` or `#814329` into clickable badges
    without ever double-matching inside emitted HTML attributes.
    """
    escaped = _esc(text)
    small_map = small_hid_map or {}

    def repl(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            key = f"{int(m.group(1)):02d}"
            rec = idx_map.get(key)
            if rec:
                code = rec["index"]
                tip = f"定位至 [{code}] #{rec['hid']} · {rec['stakes_label']} · {rec['pot_bb']}BB"
                return (
                    f'<a class="ref-pill" href="#idx-{code}" data-jump="{code}" title="{_esc(tip)}">'
                    f'[{code}] <span class="ref-hid">#{rec["hid"]}</span></a>'
                )
        elif m.group(2) is not None:
            hid_i = int(m.group(2))
            rec = hid_map.get(hid_i)
            if rec:
                code = rec["index"]
                tip = f"定位至 [{code}] #{rec['hid']} · {rec['stakes_label']} · {rec['pot_bb']}BB"
                return (
                    f'<a class="ref-pill" href="#idx-{code}" data-jump="{code}" title="{_esc(tip)}">'
                    f'[{code}] <span class="ref-hid">#{rec["hid"]}</span></a>'
                )
            srec = small_map.get(hid_i)
            if srec:
                tip = f"小底池样本 #{hid_i} · {srec['stakes']} · {srec['pot_bb']}BB（打开当日牌谱）"
                return (
                    f'<a class="ref-pill small-ref" href="{_esc(srec["day_page_href"])}" '
                    f'title="{_esc(tip)}">#{hid_i} <span class="ref-hid">{srec["pot_bb"]}BB</span></a>'
                )
        return m.group(0)

    return REF_TOKEN_RE.sub(repl, escaped)


def _render_small_pot_section(
    small_pot_pool: dict[str, Any],
    weekly_summary: dict[str, Any] | None,
    idx_map: dict[str, dict[str, Any]],
    hid_map: dict[int, dict[str, Any]],
    small_hid_map: dict[int, dict[str, Any]],
    min_pot_bb: float,
) -> str:
    metrics = small_pot_pool.get("metrics") or {}
    samples = small_pot_pool.get("samples") or []
    n_small = int(metrics.get("sample_count") or 0)

    if n_small == 0:
        return f"""
        <section id="sec-pool" class="section-wrap">
          <div class="sec-title-bar">
            <h2>🌊 本周小底池 (&lt;{min_pot_bb:g}BB) 玩家池倾向规律</h2>
            <span class="muted" style="font-size:13px">暂无小底池样本</span>
          </div>
          <div class="section-card muted">当前周期内 50/100 与 100/200 暂无 &lt;{min_pot_bb:g}BB 小底池记录。</div>
        </section>
        """

    pre = metrics.get("preflop") or {}
    post = metrics.get("postflop") or {}
    by_stakes = metrics.get("by_stakes") or {}
    endings = metrics.get("endings") or {}

    stakes_order = ["50/100", "100/200"] + [k for k in by_stakes if k not in {"50/100", "100/200"}]
    stakes_str = " · ".join(f"{k}: {by_stakes[k]}手" for k in stakes_order if k in by_stakes)
    open_med = f"{pre['median_open_bb']} BB" if pre.get("median_open_bb") is not None else "—"
    cbet_med = f"中位 {post['cbet_median_pct_pot']}% 池" if post.get("cbet_median_pct_pot") is not None else ""
    vs_cbet_str = (
        f"弃 {_fmt_pct(post.get('fold_to_cbet_pct'))} / 跟 {_fmt_pct(post.get('call_cbet_pct'))} / 加 {_fmt_pct(post.get('raise_cbet_pct'))}"
        if (post.get("vs_cbet_decisions") or 0) > 0
        else "样本不足"
    )
    endings_pills = "".join(
        f'<span class="badge">{_esc(k)}: {v}</span>'
        for k, v in sorted(endings.items(), key=lambda kv: kv[1], reverse=True)
    )

    quant_html = f"""
      <div class="pool-kpi-grid">
        <div class="pool-kpi">
          <div class="pool-kpi-k">小底池样本（&lt;{min_pot_bb:g}BB）</div>
          <div class="pool-kpi-v">{n_small} 手</div>
          <div class="pool-kpi-sub">{_esc(stakes_str)} · 均池 {metrics.get('avg_pot_bb', '—')} BB</div>
        </div>
        <div class="pool-kpi">
          <div class="pool-kpi-k">翻前开池尺度 / Limp / 冷跟</div>
          <div class="pool-kpi-v">{_esc(open_med)}</div>
          <div class="pool-kpi-sub">Limp {_fmt_pct(pre.get('limp_rate_pct'))} · 冷跟 {_fmt_pct(pre.get('cold_call_rate_pct'))}</div>
        </div>
        <div class="pool-kpi">
          <div class="pool-kpi-k">翻牌多人底池率</div>
          <div class="pool-kpi-v">{_fmt_pct(post.get('multiway_rate_pct'))}</div>
          <div class="pool-kpi-sub">见翻牌 {post.get('saw_flop_hands', 0)} 手 · 均 {post.get('avg_flop_players', '—')} 人入翻</div>
        </div>
        <div class="pool-kpi">
          <div class="pool-kpi-k">翻牌 C-bet 频率</div>
          <div class="pool-kpi-v">{_fmt_pct(post.get('cbet_rate_pct'))}</div>
          <div class="pool-kpi-sub">{post.get('cbet_done', 0)}/{post.get('cbet_opportunities', 0)} 次 · {_esc(cbet_med)}</div>
        </div>
        <div class="pool-kpi">
          <div class="pool-kpi-k">面对 C-bet 池子反应</div>
          <div class="pool-kpi-v" style="font-size:14.5px">{_esc(vs_cbet_str)}</div>
          <div class="pool-kpi-sub">基于 {post.get('vs_cbet_decisions', 0)} 次直接面对 C-bet 决策</div>
        </div>
        <div class="pool-kpi">
          <div class="pool-kpi-k">过牌加注 / 领打 / 控池</div>
          <div class="pool-kpi-v" style="font-size:15px">XR {_fmt_pct(post.get('check_raise_rate_pct'))} · Donk {_fmt_pct(post.get('donk_bet_rate_pct'))}</div>
          <div class="pool-kpi-sub">≥2条街过牌控池 {_fmt_pct(post.get('checked_down_rate_pct'))}</div>
        </div>
      </div>
      <div class="pool-endings-bar">
        <span class="muted" style="font-size:12px;font-weight:700">终局分布：</span>
        {endings_pills}
      </div>
    """

    ai_pool = (weekly_summary or {}).get("small_pot_pool_insights")
    ai_block = ""
    if isinstance(ai_pool, dict) and ai_pool.get("pool_summary"):
        t_cards: list[str] = []
        for t in ai_pool.get("tendencies") or []:
            ev_pills: list[str] = []
            for h_id in t.get("evidence_hids") or []:
                try:
                    hi = int(h_id)
                except Exception:
                    continue
                srec = small_hid_map.get(hi)
                if srec:
                    ev_pills.append(
                        f'<a class="ref-pill small-ref" href="{_esc(srec["day_page_href"])}" '
                        f'title="打开 {srec["date"]} {srec["stakes"]} #{hi} ({srec["pot_bb"]}BB)">'
                        f'#{hi} <span class="ref-hid">{srec["stakes"]} · {srec["pot_bb"]}BB</span></a>'
                    )
            ev_row = (
                f'<div class="theme-refs"><span class="muted" style="font-size:12px">证据样本：</span>{" ".join(ev_pills)}</div>'
                if ev_pills
                else ""
            )
            t_cards.append(
                f"""
                <div class="pool-tend-card">
                  <div class="pool-tend-head">
                    <span class="badge badge-blue">{_esc(t.get('dimension'))}</span>
                  </div>
                  <p class="pool-tend-obs">{_linkify_refs(str(t.get('observation') or ''), idx_map, hid_map, small_hid_map)}</p>
                  {ev_row}
                  <div class="theme-sec drill-sec">
                    <div class="theme-lbl">🎯 待验证剥削思路</div>
                    <p>{_linkify_refs(str(t.get('exploitative_adjustment') or ''), idx_map, hid_map, small_hid_map)}</p>
                  </div>
                  <div class="pool-caveat"><strong>样本与偏差边界：</strong>{_esc(t.get('caveat'))}</div>
                </div>
                """
            )

        ai_block = f"""
          <div class="pool-summary-box">
            <div class="theme-lbl" style="color:#1d4ed8">🧠 Claude 玩家池倾向提炼</div>
            <p>{_linkify_refs(str(ai_pool.get('pool_summary') or ''), idx_map, hid_map, small_hid_map)}</p>
          </div>
          <div class="pool-tend-grid">{''.join(t_cards)}</div>
        """

    # Auditable collapsible table of all small-pot samples
    sample_rows = []
    for s in samples:
        tags_str = "".join(f'<span class="mini-tag">{_esc(tg)}</span>' for tg in (s.get("line_tags") or [])[:4])
        sample_rows.append(
            f"""
            <tr>
              <td class="mono">{_esc(s['date'])}</td>
              <td><span class="badge badge-dark">{_esc(s['stakes'])}</span></td>
              <td class="mono"><strong>#{s['hid']}</strong></td>
              <td class="mono">{s['pot_bb']} BB</td>
              <td>{_esc(s.get('pot_type'))}</td>
              <td>{tags_str}</td>
              <td>
                <a class="btn btn-sm" href="{_esc(s['day_page_href'])}">当日牌谱</a>
                <a class="btn btn-sm btn-blue" href="{_esc(s['replayer_url'])}" target="_blank" rel="noopener">回放 ↗</a>
              </td>
            </tr>
            """
        )

    samples_details = f"""
      <details class="pool-details">
        <summary>展开全部 {n_small} 手小底池 (&lt;{min_pot_bb:g}BB) 原始统计样本清单</summary>
        <div class="pool-table-wrap">
          <table class="pool-table">
            <thead>
              <tr><th>日期</th><th>级别</th><th>Hand-ID</th><th>底池</th><th>底池结构</th><th>行动特征标签</th><th>链接</th></tr>
            </thead>
            <tbody>{''.join(sample_rows)}</tbody>
          </table>
        </div>
      </details>
    """

    return f"""
    <section id="sec-pool" class="section-wrap">
      <div class="sec-title-bar">
        <h2>🌊 本周小底池 (&lt;{min_pot_bb:g}BB) 玩家池倾向规律</h2>
        <span class="muted" style="font-size:13px">每日零成本抓牌自动提取 · 周报汇总 {n_small} 手小底池</span>
      </div>
      <div class="section-card pool-card">
        {quant_html}
        {ai_block}
        {samples_details}
      </div>
    </section>
    """


def build_weekly_report(
    data_dir: Path,
    docs_dir: Path,
    manifest: dict[str, Any],
    days_limit: int = 7,
    min_pot_bb: float = 100.0,
    max_pot_bb: float = 1200.0,
    generate_summary: bool = False,
) -> dict[str, Any] | None:
    days = (manifest.get("days") or [])[: max(1, days_limit)]
    if not days:
        return None

    date_list = [d["date"] for d in days]
    player_db = load_player_db()
    kb_stats = get_knowledge_stats()

    # 1. Collect 100-1200BB big-pot hands (strictly enforcing pot_bb <= max_pot_bb)
    raw_records: list[dict[str, Any]] = []
    oversized_excluded = 0
    for d in days:
        date_str = d["date"]
        oversized_excluded += int(d.get("oversized_skipped") or 0)
        hands_path = data_dir / f"hands_{date_str}.json"
        if not hands_path.exists():
            continue
        day_data = json.loads(hands_path.read_text(encoding="utf-8"))
        hands_by_tier = day_data.get("hands") or {}

        for tier, stakes_lbl in (("50_100", "50/100"), ("100_200", "100/200")):
            for h in hands_by_tier.get(tier) or []:
                pot_bb = float(h.get("pot_bb") or 0.0)
                if pot_bb > max_pot_bb:
                    oversized_excluded += 1
                    continue
                if pot_bb < min_pot_bb:
                    continue
                hid = int(h["hid"])
                facts = compute_hand_facts(h, player_db=player_db)
                spr_parts = [f"{k} {v['spr']}" for k, v in (facts.get("spr_by_street") or {}).items()]
                street_actions = [
                    {
                        "street": st["street"],
                        "board": st["board"],
                        "start_pot": st["start_pot_text"],
                        "actions": st["actions"],
                    }
                    for st in (facts.get("streets") or [])
                ]
                raw_records.append(
                    {
                        "hid": hid,
                        "date": date_str,
                        "time": h.get("time") or "",
                        "tier": tier,
                        "stakes_label": stakes_lbl,
                        "game_type": h.get("game_type") or "NL Holdem Cash Game",
                        "seats": int(h.get("seats") or 9),
                        "pot": int(round(h.get("pot") or 0)),
                        "pot_bb": pot_bb,
                        "eff_stack_bb": facts.get("effective_stack_bb"),
                        "eff_stack_display": facts.get("effective_stack_display") or "未知",
                        "stack_depth_bucket": facts.get("stack_depth_bucket") or "未知",
                        "flop_spr": facts.get("flop_spr"),
                        "spr_summary": " / ".join(spr_parts) if spr_parts else (facts.get("flop_spr_display") or "未知"),
                        "pot_type": facts.get("pot_type") or "",
                        "hero_rel_pos": facts.get("hero_relative_position") or "",
                        "hero_label": facts.get("hero_label") or "",
                        "hero_cards_raw": list(h.get("hero_cards") or []),
                        "hero_cards": facts.get("hero_cards_pretty") or [],
                        "hero_hand_cat": facts["hero_hand_category"]["category"],
                        "kicker_verified": facts["hero_hand_category"]["kicker_verified"],
                        "beating_cats": facts["hero_hand_category"]["beating_hand_categories"],
                        "board_raw": list(h.get("board") or []),
                        "board": facts["board_texture_facts"]["final_board"]["cards"],
                        "board_summary": facts["board_texture_facts"]["final_board"]["summary"],
                        "showdown_type": facts.get("showdown_type") or "",
                        "showdown_short": facts.get("showdown_short") or "",
                        "pot_audit": facts.get("pot_audit") or "",
                        "villain_notes": facts.get("villain_note_meaning") or [],
                        "street_actions": street_actions,
                        "summary_text": h.get("summary_text") or "",
                        "pokerstars_hh": to_pokerstars_hh(h),
                        "day_page_href": f"poker_{tier}_{date_str}.html#hand-{hid}",
                        "replayer_url": h.get("url") or f"https://pokerbankrolltracker.net/replayer/{hid}",
                    }
                )

    raw_records.sort(key=lambda r: (r["pot_bb"], r["date"], r["hid"]), reverse=True)
    for i, rec in enumerate(raw_records, start=1):
        rec["index"] = f"{i:02d}"

    idx_map = {r["index"]: r for r in raw_records}
    hid_map = {r["hid"]: r for r in raw_records}

    # 2. Aggregate daily small-pot (<100BB) player pool stats
    small_pot_pool = aggregate_weekly_pool_stats(data_dir, date_list, small_pot_max_bb=min_pot_bb)
    small_samples = small_pot_pool.get("samples") or []
    small_hid_map = {int(s["hid"]): s for s in small_samples}
    n_small_pots = len(small_samples)

    period_label = f"{days[-1]['date']} ~ {days[0]['date']}" if len(days) > 1 else days[0]["date"]
    cnt_100_200 = sum(1 for r in raw_records if r["tier"] == "100_200")
    cnt_50_100 = sum(1 for r in raw_records if r["tier"] == "50_100")
    max_pot_seen = raw_records[0]["pot_bb"] if raw_records else 0

    summary_path = data_dir / "weekly_summary.json"
    weekly_summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else None
    if generate_summary:
        print(
            f"[WEEKLY] 正在调用 Claude Sonnet 5.6（深度思考）总结 {period_label}："
            f"{len(raw_records)} 手 {min_pot_bb:g}-{max_pot_bb:g}BB 大底池 + {n_small_pots} 手 <{min_pot_bb:g}BB 小底池玩家池规律..."
        )
        new_sum = generate_weekly_synthesis(
            raw_records,
            period_label,
            min_pot_bb=min_pot_bb,
            max_pot_bb=max_pot_bb,
            small_pot_pool=small_pot_pool,
        )
        if new_sum:
            new_sum["generated_at"] = dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8")
            new_sum["total_100bb"] = len(raw_records)
            new_sum["count_100_200"] = cnt_100_200
            new_sum["count_50_100"] = cnt_50_100
            new_sum["small_pot_count"] = n_small_pots
            new_sum["oversized_excluded"] = oversized_excluded
            summary_path.write_text(json.dumps(new_sum, ensure_ascii=False, indent=2), encoding="utf-8")
            weekly_summary = new_sum

    # Small-pot player pool tendencies HTML section (always rendered with deterministic quant metrics + AI insights)
    pool_section_html = _render_small_pot_section(
        small_pot_pool,
        weekly_summary,
        idx_map,
        hid_map,
        small_hid_map,
        min_pot_bb=min_pot_bb,
    )

    # Big-pot AI synthesis sections
    if weekly_summary:
        lead_html = _linkify_refs(str(weekly_summary.get("period_headline") or ""), idx_map, hid_map, small_hid_map)

        top_cards: list[str] = []
        for item in weekly_summary.get("top_study_hands") or []:
            hid_i = int(item.get("hid") or 0)
            raw_idx = str(item.get("index") or "").strip().lstrip("#")
            rec = hid_map.get(hid_i) or (idx_map.get(f"{int(raw_idx):02d}") if raw_idx.isdigit() else None)
            if rec:
                code = rec["index"]
                tag_txt = str(item.get("focus_tag") or rec["pot_type"].split("·")[0].strip())
                top_cards.append(
                    f"""
                    <div class="top-hand-card">
                      <div class="top-hand-left">
                        <a class="num-badge" href="#idx-{code}" data-jump="{code}">{code}</a>
                      </div>
                      <div class="top-hand-body">
                        <div class="top-hand-meta">
                          <span class="badge badge-dark">{_esc(rec['stakes_label'])}</span>
                          <span class="badge">{_esc(rec['date'])}</span>
                          <span class="mono muted">#{rec['hid']}</span>
                          <span class="badge badge-teal">{_esc(tag_txt)}</span>
                          <span class="mono pot-inline">Pot {rec['pot_bb']} BB</span>
                        </div>
                        <div class="top-hand-cards">
                          <span class="muted" style="font-size:12px">{_esc(rec['hero_label'])}：</span>
                          {_render_cards_html(rec['hero_cards_raw'])}
                          <span class="muted" style="font-size:12px;margin-left:8px">牌面：</span>
                          {_render_cards_html(rec['board_raw'], '翻前结束')}
                        </div>
                        <p class="top-hand-why">{_linkify_refs(str(item.get('why_study') or ''), idx_map, hid_map, small_hid_map)}</p>
                        <div class="top-hand-btns">
                          <a class="btn btn-sm btn-primary" href="#idx-{code}" data-jump="{code}">↓ 展开 [{code}] 完整牌谱</a>
                          <button type="button" class="btn btn-sm copy-hh-btn" data-idx="{code}">📋 复制 HH</button>
                          <button type="button" class="btn btn-sm dl-hh-btn" data-idx="{code}">⬇️ .txt</button>
                          <a class="btn btn-sm" href="{_esc(rec['replayer_url'])}" target="_blank" rel="noopener">官方回放 ↗</a>
                        </div>
                      </div>
                    </div>
                    """
                )

        theme_cards: list[str] = []
        for t_i, t in enumerate(weekly_summary.get("recurring_themes") or [], start=1):
            pills = []
            for raw_k in t.get("hand_indices") or []:
                s_k = re.sub(r"[^0-9]", "", str(raw_k))
                if not s_k:
                    continue
                key = f"{int(s_k):02d}"
                rec = idx_map.get(key)
                if rec:
                    pills.append(
                        f'<a class="ref-pill" href="#idx-{key}" data-jump="{key}" '
                        f'title="{_esc(rec["stakes_label"])} · {rec["pot_bb"]}BB · #{rec["hid"]}">'
                        f'[{key}] <span class="ref-hid">#{rec["hid"]}</span></a>'
                    )
            pills_row = (
                f'<div class="theme-refs"><span class="muted" style="font-size:12px">涉及编号：</span>{" ".join(pills)}</div>'
                if pills
                else ""
            )
            theme_cards.append(
                f"""
                <div class="theme-card">
                  <div class="theme-head">
                    <span class="theme-no">专题 {t_i:02d}</span>
                    <h3>{_esc(t.get('theme'))}</h3>
                  </div>
                  {pills_row}
                  <div class="theme-sec">
                    <div class="theme-lbl">客观共性现象</div>
                    <p>{_linkify_refs(str(t.get('pattern') or ''), idx_map, hid_map, small_hid_map)}</p>
                  </div>
                  <div class="theme-sec drill-sec">
                    <div class="theme-lbl">⚡ GTO Wizard 核验训练方法</div>
                    <p>{_linkify_refs(str(t.get('solver_drill') or ''), idx_map, hid_map, small_hid_map)}</p>
                  </div>
                </div>
                """
            )

        kb_li = "".join(
            f"<li>{_linkify_refs(str(s), idx_map, hid_map, small_hid_map)}</li>"
            for s in (weekly_summary.get("knowledge_base_suggestions") or [])
        )

        model_badge = _esc(weekly_summary.get("model") or "AI")
        think_tag = " · 🧠 深度思考" if weekly_summary.get("thinking_used") else ""
        gen_at = _esc(weekly_summary.get("generated_at") or "")
        synthesis_html = f"""
        <section class="section-card lead-card">
          <div class="sec-head">
            <h2>📌 本期周报导语（{_esc(weekly_summary.get('period') or period_label)}）</h2>
            <span class="badge badge-teal">{model_badge}{think_tag}</span>
          </div>
          <p class="lead-text">{lead_html}</p>
          <div class="muted" style="font-size:12px;margin-top:8px">周报生成时间：{gen_at} · 范围：{min_pot_bb:g}–{max_pot_bb:g} BB 大底池（已剔除 &gt;{max_pot_bb:g}BB）+ &lt;{min_pot_bb:g}BB 玩家池倾向 · 点击任意 <span class="ref-pill" style="pointer-events:none">[编号]</span> 直达下方完整牌谱</div>
        </section>

        {pool_section_html}

        <section id="sec-top" class="section-wrap">
          <div class="sec-title-bar">
            <h2>🎯 本周重点复核大底池（{min_pot_bb:g}–{max_pot_bb:g} BB · 按推荐优先级）</h2>
            <span class="muted" style="font-size:13px">共 {len(top_cards)} 手精选节点</span>
          </div>
          <div class="top-grid">{''.join(top_cards)}</div>
        </section>

        <section id="sec-themes" class="section-wrap">
          <div class="sec-title-bar">
            <h2>🧩 本周大底池高频共性专题 &amp; GTO Wizard 训练处方</h2>
            <span class="muted" style="font-size:13px">共 {len(theme_cards)} 个专题</span>
          </div>
          <div class="themes-grid">{''.join(theme_cards)}</div>
        </section>

        <section class="section-card">
          <div class="sec-head">
            <h2>📚 数据核对提醒 &amp; 知识库沉淀建议</h2>
            <div style="display:flex;gap:6px;flex-wrap:wrap">
              <a class="btn btn-sm" href="{REPO_WEB_BASE}/knowledge/player_db.json" target="_blank" rel="noopener">✏️ 熟人档案 ({kb_stats['player_profiles']})</a>
              <a class="btn btn-sm" href="{REPO_WEB_BASE}/knowledge/solver_lessons.json" target="_blank" rel="noopener">✏️ GTO 经验 ({kb_stats['solver_lessons']})</a>
              <a class="btn btn-sm" href="{REPO_WEB_BASE}/knowledge/pool_profile.md" target="_blank" rel="noopener">✏️ 牌池背景</a>
            </div>
          </div>
          <ul class="kb-list">{kb_li}</ul>
        </section>
        """
    else:
        synthesis_html = f"""
        <section class="section-card">
          <h2>📌 本期 {min_pot_bb:g}–{max_pot_bb:g} BB 深度周报尚未生成</h2>
          <p class="muted">每周一北京时间 08:00 会自动调用 Claude Sonnet 5.6 生成周报；你也可以在 GitHub Actions 里手动运行 <code>Weekly 100+BB AI Poker Report</code> 立即生成。</p>
        </section>
        {pool_section_html}
        """

    # Complete numbered 100-1200BB hand index ([01] .. [N])
    hh_store: dict[str, str] = {}
    index_cards_html: list[str] = []
    for r in raw_records:
        code = r["index"]
        hh_store[code] = r["pokerstars_hh"]
        beating_str = " / ".join(r["beating_cats"]) or "无"
        search_blob = " ".join(
            [
                code,
                str(r["hid"]),
                r["date"],
                r["stakes_label"],
                r["pot_type"],
                r["hero_label"],
                r["hero_hand_cat"],
                r["showdown_short"],
                r["board_summary"],
            ]
        ).lower()
        index_cards_html.append(
            f"""
            <article id="idx-{code}" class="idx-card" data-idx="{code}" data-stakes="{_esc(r['stakes_label'])}" data-potbb="{r['pot_bb']}" data-search="{_esc(search_blob)}">
              <div class="idx-head">
                <div class="idx-left">
                  <span class="num-badge">{code}</span>
                  <div>
                    <div class="idx-line1">
                      <span class="badge badge-dark">{_esc(r['stakes_label'])}</span>
                      <span class="mono"><strong>#{r['hid']}</strong></span>
                      <span class="muted mono" style="font-size:12px">{_esc(r['date'])} {_esc(r['time'])}</span>
                      <span class="badge badge-teal">{_esc(r['showdown_short'])}</span>
                    </div>
                    <div class="idx-line2">
                      {_esc(r['pot_type'])} · {_esc(r['hero_rel_pos'])} · 有效筹码 <strong>{_esc(r['eff_stack_display'])}</strong> · SPR {_esc(r['spr_summary'])}
                    </div>
                  </div>
                </div>
                <div class="idx-mid">
                  <div class="mini-col">
                    <span class="mini-lbl">焦点底牌 ({_esc(r['hero_label'])})</span>
                    {_render_cards_html(r['hero_cards_raw'])}
                  </div>
                  <div class="mini-col">
                    <span class="mini-lbl">公共牌</span>
                    {_render_cards_html(r['board_raw'], '翻前结束')}
                  </div>
                  <div class="mini-col">
                    <span class="mini-lbl">底池 Pot</span>
                    <span class="mono" style="font-weight:800;font-size:14px">{r['pot']:,} <span class="muted" style="font-weight:600">({r['pot_bb']} BB)</span></span>
                  </div>
                </div>
                <div class="idx-actions">
                  <button type="button" class="btn btn-sm toggle-idx-btn">展开行动线</button>
                  <button type="button" class="btn btn-sm copy-hh-btn" data-idx="{code}">📋 复制 HH</button>
                  <button type="button" class="btn btn-sm dl-hh-btn" data-idx="{code}">⬇️ .txt</button>
                  <a class="btn btn-sm btn-blue" href="{_esc(r['replayer_url'])}" target="_blank" rel="noopener">官方回放 ↗</a>
                </div>
              </div>
              <div class="idx-body">
                <div class="fact-strip">
                  <div><strong>代码校验牌力：</strong>{_esc(r['hero_hand_cat'])}（{_esc(r['kicker_verified'])}）</div>
                  <div><strong>牌面特征：</strong>{_esc(r['board_summary'])}</div>
                  <div><strong>可能击败牌力：</strong>{_esc(beating_str)}</div>
                  <div><strong>底池核对：</strong>{_esc(r['pot_audit'])} · <a href="{_esc(r['day_page_href'])}">打开当日页面位置 ↗</a></div>
                </div>
                <pre class="timeline-pre">{_esc(r['summary_text'])}</pre>
              </div>
            </article>
            """
        )

    index_section_inner = (
        "\n".join(index_cards_html)
        if index_cards_html
        else f'<div class="section-card muted" style="text-align:center">当前周期内暂无 {min_pot_bb:g}–{max_pot_bb:g} BB 的 50/100 或 100/200 牌谱。</div>'
    )

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>每周 {min_pot_bb:g}–{max_pot_bb:g}BB 大底池 &amp; 小底池玩家池周报 ({_esc(period_label)})</title>
  <style>
    :root {{ --bg:#f8fafc; --card:#fff; --border:#e2e8f0; --text:#0f172a; --muted:#64748b; --teal:#0f766e; --blue:#2563eb; --purple:#7c3aed; --shadow:0 1px 3px rgba(15,23,42,.06); }}
    * {{ box-sizing:border-box; }}
    html {{ scroll-behavior:smooth; }}
    body {{ margin:0; padding:24px 16px 72px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; line-height:1.6; }}
    a {{ color:var(--blue); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
    .wrap {{ max-width:1160px; margin:0 auto; }}
    .top-nav {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:12px; font-size:13px; }}
    .quick-nav {{ display:flex; gap:12px; flex-wrap:wrap; }}
    .hero {{ background:linear-gradient(135deg,#0f172a 0%,#134e4a 100%); color:#fff; border-radius:18px; padding:26px 28px; margin-bottom:18px; box-shadow:0 8px 24px rgba(15,23,42,.12); }}
    .hero h1 {{ margin:0 0 6px; font-size:24px; letter-spacing:-.01em; }}
    .hero p {{ margin:0; color:#cbd5e1; font-size:14px; }}
    .stats-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; margin-top:16px; }}
    .stat-box {{ background:rgba(255,255,255,.1); border:1px solid rgba(255,255,255,.16); border-radius:12px; padding:10px 14px; }}
    .stat-k {{ font-size:11.5px; color:#cbd5e1; font-weight:600; }}
    .stat-v {{ font-size:21px; font-weight:800; margin-top:2px; color:#fff; }}
    .section-card {{ background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px 24px; box-shadow:var(--shadow); margin-bottom:18px; }}
    .lead-card {{ border-left:4px solid var(--teal); }}
    .pool-card {{ border-top:4px solid var(--blue); }}
    .lead-text {{ font-size:15px; color:#0f172a; margin:10px 0 0; line-height:1.75; }}
    .section-wrap {{ margin-bottom:24px; }}
    .sec-head, .sec-title-bar {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:12px; }}
    .sec-head h2, .sec-title-bar h2 {{ margin:0; font-size:18px; }}
    .badge {{ display:inline-flex; align-items:center; padding:2px 9px; border-radius:999px; font-size:11.5px; font-weight:700; background:#f1f5f9; color:#334155; }}
    .badge-dark {{ background:#0f172a; color:#fff; }}
    .badge-teal {{ background:#ccfbf1; color:#115e59; }}
    .badge-blue {{ background:#dbeafe; color:#1d4ed8; }}
    .ref-pill {{
      display:inline-flex; align-items:center; gap:3px; padding:1px 7px; margin:0 2px;
      border-radius:6px; background:#eff6ff; color:#1d4ed8; border:1px solid #bfdbfe;
      font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; font-weight:700;
      vertical-align:baseline;
    }}
    .ref-pill:hover {{ background:#dbeafe; text-decoration:none; }}
    .ref-pill.small-ref {{ background:#f5f3ff; color:#6d28d9; border-color:#ddd6fe; }}
    .ref-pill.small-ref:hover {{ background:#ede9fe; }}
    .ref-hid {{ font-weight:500; opacity:.82; font-size:11px; }}
    .num-badge {{
      display:inline-flex; align-items:center; justify-content:center;
      min-width:38px; height:38px; border-radius:10px; background:#0f766e; color:#fff;
      font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:15px; font-weight:800;
      flex-shrink:0;
    }}
    .num-badge:hover {{ background:#115e59; text-decoration:none; }}
    .pool-kpi-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:10px; margin-bottom:12px; }}
    .pool-kpi {{ background:#f8fafc; border:1px solid var(--border); border-radius:12px; padding:10px 12px; }}
    .pool-kpi-k {{ font-size:11.5px; color:var(--muted); font-weight:700; }}
    .pool-kpi-v {{ font-size:19px; font-weight:800; color:#0f172a; margin:2px 0; }}
    .pool-kpi-sub {{ font-size:11.5px; color:#475569; }}
    .pool-endings-bar {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin-bottom:14px; padding-bottom:12px; border-bottom:1px solid #f1f5f9; }}
    .pool-summary-box {{ background:#eff6ff; border:1px solid #bfdbfe; border-radius:12px; padding:12px 14px; margin-bottom:14px; }}
    .pool-summary-box p {{ margin:4px 0 0; font-size:13.5px; color:#0f172a; }}
    .pool-tend-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:12px; margin-bottom:14px; }}
    .pool-tend-card {{ background:#fff; border:1px solid var(--border); border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:8px; }}
    .pool-tend-head {{ display:flex; align-items:center; gap:6px; }}
    .pool-tend-obs {{ margin:0; font-size:13px; color:#1e293b; }}
    .pool-caveat {{ font-size:12px; color:#64748b; background:#f8fafc; border-left:3px solid #cbd5e1; padding:6px 9px; border-radius:6px; }}
    .pool-details {{ margin-top:8px; }}
    .pool-details summary {{ cursor:pointer; font-size:13px; font-weight:700; color:#334155; }}
    .pool-table-wrap {{ overflow-x:auto; margin-top:10px; }}
    .pool-table {{ width:100%; border-collapse:collapse; font-size:12.5px; }}
    .pool-table th {{ text-align:left; background:#f8fafc; color:var(--muted); padding:8px 10px; border-bottom:1px solid var(--border); font-size:11.5px; }}
    .pool-table td {{ padding:8px 10px; border-bottom:1px solid #f1f5f9; vertical-align:middle; }}
    .mini-tag {{ display:inline-block; font-size:11px; padding:1px 6px; border-radius:5px; background:#f1f5f9; color:#334155; margin:1px 3px 1px 0; font-weight:600; }}
    .top-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(460px,1fr)); gap:14px; }}
    @media (max-width:600px) {{ .top-grid {{ grid-template-columns:1fr; }} }}
    .top-hand-card {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:16px; box-shadow:var(--shadow); display:flex; gap:14px; }}
    .top-hand-body {{ flex:1; min-width:0; }}
    .top-hand-meta {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin-bottom:6px; }}
    .pot-inline {{ font-weight:800; color:#0f766e; font-size:13px; margin-left:auto; }}
    .top-hand-cards {{ display:flex; flex-wrap:wrap; align-items:center; gap:4px; margin-bottom:8px; }}
    .top-hand-why {{ margin:0 0 10px; font-size:13.5px; color:#1e293b; }}
    .top-hand-btns {{ display:flex; flex-wrap:wrap; gap:6px; }}
    .themes-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); gap:14px; }}
    .theme-card {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:16px 18px; box-shadow:var(--shadow); display:flex; flex-direction:column; gap:10px; }}
    .theme-head {{ display:flex; align-items:center; gap:8px; }}
    .theme-no {{ font-size:11.5px; font-weight:800; padding:2px 8px; border-radius:6px; background:#0f172a; color:#fff; flex-shrink:0; }}
    .theme-head h3 {{ margin:0; font-size:15px; }}
    .theme-refs {{ display:flex; flex-wrap:wrap; align-items:center; gap:4px; }}
    .theme-sec {{ background:#f8fafc; border-radius:10px; padding:10px 12px; }}
    .drill-sec {{ background:#f0fdfa; border:1px solid #ccfbf1; }}
    .theme-lbl {{ font-size:11.5px; font-weight:700; color:#475569; margin-bottom:4px; }}
    .drill-sec .theme-lbl {{ color:#0f766e; }}
    .theme-sec p {{ margin:0; font-size:13px; color:#1e293b; }}
    .kb-list {{ margin:8px 0 0; padding-left:20px; font-size:13.5px; color:#1e293b; }}
    .kb-list li {{ margin-bottom:6px; }}
    .cards-wrap {{ display:inline-flex; gap:3px; flex-wrap:wrap; align-items:center; }}
    .card-chip {{ display:inline-flex; align-items:center; justify-content:center; min-width:25px; padding:1px 5px; border-radius:5px; font-size:12px; font-weight:700; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; background:#f8fafc; border:1px solid #cbd5e1; }}
    .card-chip.red {{ color:#dc2626; border-color:#fecaca; background:#fff5f5; }}
    .card-chip.black {{ color:#0f172a; }}
    .btn {{ border:1px solid var(--border); background:#fff; color:var(--text); border-radius:8px; padding:5px 10px; font-size:12.5px; font-weight:600; cursor:pointer; display:inline-flex; align-items:center; gap:4px; }}
    .btn:hover {{ background:#f8fafc; text-decoration:none; }}
    .btn-sm {{ padding:4px 9px; font-size:12px; }}
    .btn-primary {{ background:var(--teal); color:#fff; border-color:var(--teal); }}
    .btn-primary:hover {{ background:#115e59; color:#fff; }}
    .btn-blue {{ background:var(--blue); color:#fff; border-color:var(--blue); }}
    .btn-blue:hover {{ background:#1d4ed8; color:#fff; }}
    .btn.active {{ background:#0f172a; color:#fff; border-color:#0f172a; }}
    .filter-bar {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:12px 14px; margin-bottom:12px; display:flex; flex-wrap:wrap; align-items:center; gap:8px; }}
    .search-inp {{ flex:1; min-width:200px; border:1px solid #cbd5e1; border-radius:8px; padding:6px 10px; font-size:13px; }}
    .idx-card {{ background:#fff; border:1px solid var(--border); border-radius:14px; box-shadow:var(--shadow); margin-bottom:10px; overflow:hidden; transition:box-shadow .25s ease,border-color .25s ease; }}
    .idx-card.flash {{ border-color:#0f766e; box-shadow:0 0 0 3px rgba(15,118,110,.22); }}
    .idx-card.hidden-row {{ display:none; }}
    .idx-head {{ padding:12px 16px; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; }}
    .idx-left {{ display:flex; align-items:center; gap:12px; flex:1; min-width:260px; }}
    .idx-line1 {{ display:flex; flex-wrap:wrap; align-items:center; gap:7px; }}
    .idx-line2 {{ font-size:12px; color:var(--muted); margin-top:2px; }}
    .idx-mid {{ display:flex; flex-wrap:wrap; align-items:center; gap:14px; }}
    .mini-col {{ display:flex; flex-direction:column; gap:2px; }}
    .mini-lbl {{ font-size:11px; color:var(--muted); font-weight:600; }}
    .idx-actions {{ display:flex; flex-wrap:wrap; gap:6px; }}
    .idx-body {{ display:none; border-top:1px solid var(--border); background:#fbfdff; padding:14px 16px; }}
    .idx-card.expanded .idx-body {{ display:block; }}
    .fact-strip {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:6px 14px; font-size:12.5px; color:#334155; background:#fff; border:1px solid var(--border); border-radius:10px; padding:10px 12px; margin-bottom:10px; }}
    .timeline-pre {{ background:#0f172a; color:#e2e8f0; border-radius:10px; padding:12px 14px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; white-space:pre-wrap; line-height:1.55; margin:0; overflow-x:auto; }}
    .mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
    .muted {{ color:var(--muted); }}
    .toast {{ position:fixed; right:20px; bottom:20px; z-index:999; background:#0f172a; color:#fff; padding:10px 16px; border-radius:10px; font-size:13px; font-weight:600; box-shadow:0 10px 25px rgba(15,23,42,.25); opacity:0; transform:translateY(8px); pointer-events:none; transition:all .2s ease; }}
    .toast.show {{ opacity:1; transform:translateY(0); }}
  </style>
</head>
<body>
  <div class="wrap">
    <nav class="top-nav">
      <a href="index.html">← 返回每日牌谱目录</a>
      <div class="quick-nav">
        <a href="#sec-pool">🌊 小底池玩家池规律</a>
        <a href="#sec-top">🎯 重点大底池</a>
        <a href="#sec-themes">🧩 高频专题</a>
        <a href="#sec-index">📑 全部 {len(raw_records)} 手编号索引</a>
      </div>
    </nav>

    <header class="hero">
      <h1>📊 每周 {min_pot_bb:g}–{max_pot_bb:g}BB 大底池 &amp; 小底池玩家池周报</h1>
      <p>统计区间：<strong>{_esc(period_label)}</strong>（近 {len(days)} 天） · 聚焦 <strong>50/100</strong> 与 <strong>100/200</strong> 正常筹码区间（已自动剔除 <strong>&gt;{max_pot_bb:g} BB</strong> 异常超大底池），大底池按底池从大到小编号为 <strong>[01] ~ [{len(raw_records):02d}]</strong>，并汇总全部 <strong>&lt;{min_pot_bb:g} BB</strong> 小底池玩家池行为倾向。</p>
      <div class="stats-grid">
        <div class="stat-box"><div class="stat-k">{min_pot_bb:g}–{max_pot_bb:g}BB 大底池</div><div class="stat-v">{len(raw_records)}</div></div>
        <div class="stat-box"><div class="stat-k">50/100 · 100/200</div><div class="stat-v">{cnt_50_100} · {cnt_100_200}</div></div>
        <div class="stat-box"><div class="stat-k">&lt;{min_pot_bb:g}BB 小底池样本</div><div class="stat-v">{n_small_pots}</div></div>
        <div class="stat-box"><div class="stat-k">本期最大入库底池</div><div class="stat-v">{max_pot_seen:g} BB</div></div>
      </div>
    </header>

    {synthesis_html}

    <section id="sec-index" class="section-wrap">
      <div class="sec-title-bar">
        <h2>📑 本期全部 {min_pot_bb:g}–{max_pot_bb:g} BB 完整牌谱编号索引（01 ~ {len(raw_records):02d}）</h2>
        <span class="muted" id="idxCount" style="font-size:13px">共 {len(raw_records)} 局</span>
      </div>
      <div class="filter-bar">
        <button type="button" class="btn f-stakes active" data-v="all">全部级别</button>
        <button type="button" class="btn f-stakes" data-v="50/100">50/100</button>
        <button type="button" class="btn f-stakes" data-v="100/200">100/200</button>
        <span style="width:1px;height:18px;background:#e2e8f0"></span>
        <button type="button" class="btn f-pot active" data-v="0">全部 ({min_pot_bb:g}–{max_pot_bb:g}BB)</button>
        <button type="button" class="btn f-pot" data-v="200">≥200BB</button>
        <button type="button" class="btn f-pot" data-v="400">≥400BB</button>
        <input type="search" id="qInput" class="search-inp" placeholder="按编号（01）、Hand-ID、底池类型（3BP / Limp-3bet）、玩家名筛选..." />
        <button type="button" class="btn" id="btnToggleAll">全部展开 / 收起</button>
      </div>
      <div id="idxList">{index_section_inner}</div>
    </section>
  </div>

  <div class="toast" id="toast"></div>
  <script type="application/json" id="hhStore">{_json_script(hh_store)}</script>
  <script>
  (function() {{
    const HH = JSON.parse(document.getElementById('hhStore').textContent || '{{}}');
    const cards = Array.from(document.querySelectorAll('.idx-card'));
    let fStakes = 'all', fPot = 0, q = '';

    function showToast(msg) {{
      const t = document.getElementById('toast');
      t.textContent = msg; t.classList.add('show');
      clearTimeout(window.__toastT);
      window.__toastT = setTimeout(() => t.classList.remove('show'), 3200);
    }}
    function jumpTo(code) {{
      const el = document.getElementById('idx-' + code);
      if (!el) return;
      el.classList.remove('hidden-row');
      el.classList.add('expanded', 'flash');
      el.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      setTimeout(() => el.classList.remove('flash'), 1800);
    }}
    function render() {{
      const ql = q.trim().toLowerCase();
      let shown = 0;
      cards.forEach(c => {{
        let ok = true;
        if (fStakes !== 'all' && c.dataset.stakes !== fStakes) ok = false;
        if (Number(c.dataset.potbb) < fPot) ok = false;
        if (ql && !(c.dataset.search || '').includes(ql)) ok = false;
        c.classList.toggle('hidden-row', !ok);
        if (ok) shown++;
      }});
      document.getElementById('idxCount').textContent = `当前显示 ${{shown}} / ${{cards.length}} 局`;
    }}

    document.querySelectorAll('[data-jump]').forEach(a => {{
      a.addEventListener('click', e => {{
        e.preventDefault();
        jumpTo(a.dataset.jump);
      }});
    }});

    cards.forEach(c => {{
      c.querySelector('.toggle-idx-btn').addEventListener('click', () => c.classList.toggle('expanded'));
    }});

    document.querySelectorAll('.copy-hh-btn').forEach(btn => {{
      btn.addEventListener('click', async () => {{
        const code = btn.dataset.idx;
        const text = HH[code] || '';
        try {{
          await navigator.clipboard.writeText(text);
          showToast(`已复制 [${{code}}] 标准 PokerStars HH！在 GTO Wizard「上传」抽屉按 Ctrl+V 粘贴`);
        }} catch (_) {{ showToast('复制失败，请点「⬇️ .txt」下载上传'); }}
      }});
    }});

    document.querySelectorAll('.dl-hh-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        const code = btn.dataset.idx;
        const text = HH[code] || '';
        if (!text) return;
        const blob = new Blob([text + '\\n'], {{ type: 'text/plain;charset=utf-8' }});
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = `weekly_${{code}}_pbt.txt`;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast(`已下载 ${{a.download}}，可在 GTO Wizard「选择文件」导入`);
      }});
    }});

    document.querySelectorAll('.f-stakes').forEach(b => b.addEventListener('click', () => {{ fStakes = b.dataset.v; document.querySelectorAll('.f-stakes').forEach(x => x.classList.toggle('active', x === b)); render(); }}));
    document.querySelectorAll('.f-pot').forEach(b => b.addEventListener('click', () => {{ fPot = Number(b.dataset.v); document.querySelectorAll('.f-pot').forEach(x => x.classList.toggle('active', x === b)); render(); }}));
    document.getElementById('qInput').addEventListener('input', e => {{ q = e.target.value; render(); }});
    document.getElementById('btnToggleAll').addEventListener('click', () => {{
      const anyClosed = cards.some(c => !c.classList.contains('expanded'));
      cards.forEach(c => c.classList.toggle('expanded', anyClosed));
    }});

    render();
    if (location.hash && location.hash.startsWith('#idx-')) {{
      jumpTo(location.hash.replace('#idx-', ''));
    }}
  }})();
  </script>
</body>
</html>
"""
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "weekly.html").write_text(page_html, encoding="utf-8")
    print(
        f"[WEEKLY] 周报页已生成：{docs_dir / 'weekly.html'}"
        f"（{min_pot_bb:g}-{max_pot_bb:g}BB 共 {len(raw_records)} 手，<{min_pot_bb:g}BB 小底池 {n_small_pots} 手）"
    )
    return weekly_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="每周 100-1200BB 大底池 & 小底池玩家池 AI 深度周报生成器")
    parser.add_argument("--days", type=int, default=7, help="统计最近几天（默认 7）")
    parser.add_argument("--min-pot-bb", type=float, default=100.0, help="大底池下限 BB（默认 100）")
    parser.add_argument("--max-pot-bb", type=float, default=1200.0, help="大底池上限 BB（默认 1200，超过忽略）")
    parser.add_argument("--generate-summary", action="store_true", help="调用 AI 重新生成本周深度周报")
    args = parser.parse_args()

    data_dir = ROOT_DIR / "data"
    docs_dir = ROOT_DIR / "docs"
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"找不到 {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    build_weekly_report(
        data_dir,
        docs_dir,
        manifest,
        days_limit=args.days,
        min_pot_bb=args.min_pot_bb,
        max_pot_bb=args.max_pot_bb,
        generate_summary=args.generate_summary,
    )
    from scripts.site_builder import build_index_html

    (docs_dir / "index.html").write_text(build_index_html(manifest, data_dir=data_dir), encoding="utf-8")
    print("[WEEKLY] index.html 周报卡片已同步更新。")


if __name__ == "__main__":
    main()
