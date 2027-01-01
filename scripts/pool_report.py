"""Standalone 2026 Separate-Stakes Player Pool Tendency Report generator (`docs/pool_2026.html`).

Aggregates all 2026 (plus optionally ongoing daily) 50/100 and 100/200 public hands
(`Pot <= 1200BB`) from `data/pool_2026/month_2026-*.json` (falling back to daily
`data/hands_2026-*.json` where monthly files don't exist yet) and renders a pure
macro-statistics player-pool dashboard — strictly separated into:
  1. 50/100 玩家池倾向规律
  2. 100/200 玩家池倾向规律
  3. 50/100 vs 100/200 核心指标横向对比

ZERO individual hand reviews or Hand-ID walkthroughs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.ai_reviewer import generate_pool_tendency_report
from scripts.hand_parser import TZ_CST
from scripts.pool_analyzer import DEFAULT_MAX_POT_BB, extract_features_from_day_data, summarize_stake_pool


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _fmt_pct(val: Any) -> str:
    return "—" if val is None else f"{val}%"


def _fmt_val(val: Any, suffix: str = "") -> str:
    return "—" if val is None else f"{val}{suffix}"


def load_2026_pool_features(
    data_dir: Path,
    max_pot_bb: float = DEFAULT_MAX_POT_BB,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Load deduplicated 2026 feature vectors for 50/100 and 100/200."""
    pool_dir = data_dir / "pool_2026"
    seen_hids: dict[str, set[int]] = {"50_100": set(), "100_200": set()}
    features: dict[str, list[dict[str, Any]]] = {"50_100": [], "100_200": []}
    months_covered: set[str] = set()

    # 1. Load monthly backfill files (`data/pool_2026/month_2026-MM.json`)
    if pool_dir.exists():
        for mf in sorted(pool_dir.glob("month_2026-*.json")):
            try:
                obj = json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                continue
            m_label = str(obj.get("month") or mf.stem.replace("month_", ""))
            if obj.get("completed") or obj.get("scanned_ids", 0) > 0:
                months_covered.add(m_label)
            for tier in ("50_100", "100_200"):
                for feat in obj.get(tier) or []:
                    pbb = float(feat.get("pbb") or 0.0)
                    hid = int(feat.get("hid") or 0)
                    if 0 < pbb <= max_pot_bb and hid not in seen_hids[tier]:
                        seen_hids[tier].add(hid)
                        features[tier].append(feat)

    # 2. Merge any 2026 daily files (`data/hands_2026-*.json`) so recent days are always included
    for hf in sorted(data_dir.glob("hands_2026-*.json")):
        try:
            day_data = json.loads(hf.read_text(encoding="utf-8"))
        except Exception:
            continue
        date_str = str(day_data.get("date") or "")
        if date_str.startswith("2026-"):
            months_covered.add(date_str[:7])
        extracted = extract_features_from_day_data(day_data, max_pot_bb=max_pot_bb)
        for tier in ("50_100", "100_200"):
            for feat in extracted[tier]:
                hid = int(feat.get("hid") or 0)
                if hid not in seen_hids[tier]:
                    seen_hids[tier].add(hid)
                    features[tier].append(feat)

    # Load progress metadata if present
    progress_path = pool_dir / "progress.json"
    progress = json.loads(progress_path.read_text(encoding="utf-8")) if progress_path.exists() else {}
    meta = {
        "months_covered": sorted(months_covered),
        "completed_months": sorted(progress.get("completed_months") or []),
        "total_scanned_ids": int(progress.get("total_scanned_ids") or 0),
        "total_target_ids": int(progress.get("total_target_ids") or 0),
        "oversized_skipped": int(progress.get("oversized_skipped") or 0),
        "private_skipped": int(progress.get("private_skipped") or 0),
        "status": progress.get("status") or ("partial" if len(months_covered) < 12 else "completed"),
        "updated_at": dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
    }
    return (features, meta)


def _render_bar_rows(counts: dict[str, int], order: list[str] | None = None, accent: str = "#2563eb") -> str:
    if not counts:
        return '<div class="muted" style="font-size:12.5px">暂无数据</div>'
    tot = sum(counts.values()) or 1
    keys = [k for k in (order or []) if k in counts] + [k for k in counts if k not in (order or [])]
    if not order:
        keys = sorted(counts.keys(), key=lambda k: counts[k], reverse=True)
    rows = []
    for k in keys:
        v = counts[k]
        pct = round(v / tot * 100.0, 1)
        rows.append(
            f"""
            <div class="bar-row">
              <div class="bar-lbl">{_esc(k)}</div>
              <div class="bar-track"><div class="bar-fill" style="width:{min(100, pct)}%;background:{accent}"></div></div>
              <div class="bar-val mono">{v} <span class="muted">({pct}%)</span></div>
            </div>
            """
        )
    return "".join(rows)


def _render_monthly_chart(monthly_counts: dict[str, int], accent: str) -> str:
    all_months = [f"2026-{m:02d}" for m in range(1, 13)]
    max_v = max([monthly_counts.get(m, 0) for m in all_months] + [1])
    cols = []
    for m in all_months:
        v = monthly_counts.get(m, 0)
        h_pct = max(4, round(v / max_v * 100)) if v > 0 else 2
        op = "1" if v > 0 else "0.22"
        cols.append(
            f"""
            <div class="m-col" title="{m}: {v} 手">
              <div class="m-num mono">{v if v > 0 else ''}</div>
              <div class="m-bar-wrap"><div class="m-bar" style="height:{h_pct}%;background:{accent};opacity:{op}"></div></div>
              <div class="m-lbl mono">{m[5:]}月</div>
            </div>
            """
        )
    return '<div class="m-chart">' + "".join(cols) + "</div>"


def _render_street_table(post: dict[str, Any]) -> str:
    sizing = post.get("bet_sizing_by_street") or {}
    resp = post.get("response_by_street") or {}
    rows = []
    for st_en, st_zh in (("Flop", "翻牌 Flop"), ("Turn", "转牌 Turn"), ("River", "河牌 River")):
        s = sizing.get(st_en) or {}
        r = resp.get(st_en) or {}
        bk = s.get("buckets") or {}
        bk_str = " / ".join(f"{k}:{bk[k]}" for k in ("<40%", "40-75%", "75-105%", ">105%") if bk.get(k)) or "—"
        rows.append(
            f"""
            <tr>
              <td><strong>{st_zh}</strong></td>
              <td class="mono">{s.get('count', 0)}</td>
              <td class="mono">{_fmt_pct(s.get('median_pct_pot'))}</td>
              <td class="mono">{_fmt_pct(s.get('mean_pct_pot'))}</td>
              <td class="mono" style="font-size:11.5px">{_esc(bk_str)}</td>
              <td class="mono">{r.get('decisions', 0)}</td>
              <td class="mono">{_fmt_pct(r.get('fold_pct'))}</td>
              <td class="mono">{_fmt_pct(r.get('call_pct'))}</td>
              <td class="mono">{_fmt_pct(r.get('raise_pct'))}</td>
            </tr>
            """
        )
    return f"""
      <div class="tbl-wrap">
        <table class="stat-tbl">
          <thead>
            <tr>
              <th>街道</th><th>首注次数</th><th>中位尺度</th><th>均值尺度</th><th>尺度分档 (&lt;40 / 40-75 / 75-105 / &gt;105%)</th>
              <th>面对下注决策</th><th>弃牌率</th><th>跟注率</th><th>加注率</th>
            </tr>
          </thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
    """


def _render_stake_section(
    sec_id: str,
    stakes_title: str,
    accent: str,
    badge_cls: str,
    stake_summary: dict[str, Any],
    ai_stake: dict[str, Any] | None,
) -> str:
    ov = stake_summary.get("overall") or {}
    sm = stake_summary.get("small_pots_under_100bb") or {}
    bg = stake_summary.get("big_pots_100_to_1200bb") or {}
    n = int(ov.get("sample_count") or 0)

    if n == 0:
        return f"""
        <section id="{sec_id}" class="section-wrap">
          <div class="sec-title-bar">
            <h2>{stakes_title} 玩家池倾向规律</h2>
            <span class="badge {badge_cls}">暂无样本</span>
          </div>
          <div class="card muted">当前尚未采集到该级别 2026 手牌数据，请运行 2026 年度玩家池回溯任务。</div>
        </section>
        """

    pre = ov.get("preflop") or {}
    post = ov.get("postflop") or {}
    sm_pre = sm.get("preflop") or {}
    sm_post = sm.get("postflop") or {}
    bg_pre = bg.get("preflop") or {}
    bg_post = bg.get("postflop") or {}

    ai_html = ""
    if isinstance(ai_stake, dict) and ai_stake.get("profile_headline"):
        tend_cards = []
        for t in ai_stake.get("key_tendencies") or []:
            tend_cards.append(
                f"""
                <div class="tend-card">
                  <div class="tend-head"><span class="badge {badge_cls}">{_esc(t.get('dimension'))}</span></div>
                  <div class="tend-sec">
                    <div class="tend-lbl">宏观统计现象</div>
                    <p>{_esc(t.get('statistical_finding'))}</p>
                  </div>
                  <div class="tend-sec strat-sec">
                    <div class="tend-lbl">🎯 群体剥削方向（宏观策略）</div>
                    <p>{_esc(t.get('exploitative_strategy'))}</p>
                  </div>
                  <div class="caveat-line"><strong>适用前提与偏差边界：</strong>{_esc(t.get('caveat'))}</div>
                </div>
                """
            )
        ai_html = f"""
          <div class="ai-lead" style="border-left-color:{accent}">
            <div class="tend-lbl" style="color:{accent}">🧠 {stakes_title} 玩家池宏观定性（不涉及单一手牌）</div>
            <p>{_esc(ai_stake.get('profile_headline'))}</p>
          </div>
          <div class="tend-grid">{''.join(tend_cards)}</div>
        """

    return f"""
    <section id="{sec_id}" class="section-wrap">
      <div class="sec-title-bar">
        <h2>📌 {stakes_title} 玩家池倾向规律（2026 全年 · ≤1200BB）</h2>
        <span class="badge {badge_cls}">总样本 {n:,} 手 · 小底池(&lt;100BB) {sm.get('sample_count', 0):,} · 大底池(100-1200BB) {bg.get('sample_count', 0):,}</span>
      </div>

      <div class="card" style="border-top:4px solid {accent}">
        <div class="kpi-grid">
          <div class="kpi"><div class="kpi-k">总样本量</div><div class="kpi-v">{n:,} 手</div><div class="kpi-sub">中位底池 {_fmt_val(ov.get('median_pot_bb'), ' BB')} · 均值 {_fmt_val(ov.get('avg_pot_bb'), ' BB')}</div></div>
          <div class="kpi"><div class="kpi-k">中位有效筹码</div><div class="kpi-v">{_fmt_val(ov.get('median_eff_stack_bb'), ' BB')}</div><div class="kpi-sub">均值 {_fmt_val(ov.get('avg_eff_stack_bb'), ' BB')}</div></div>
          <div class="kpi"><div class="kpi-k">翻前开池中位尺度</div><div class="kpi-v">{_fmt_val(pre.get('median_open_bb'), ' BB')}</div><div class="kpi-sub">均值 {_fmt_val(pre.get('mean_open_bb'), ' BB')}（{pre.get('open_size_samples', 0)} 手）</div></div>
          <div class="kpi"><div class="kpi-k">Limp / 冷跟 / 3BP+</div><div class="kpi-v" style="font-size:16px">{_fmt_pct(pre.get('limp_rate_pct'))} / {_fmt_pct(pre.get('cold_call_rate_pct'))} / {_fmt_pct(pre.get('three_bet_pot_rate_pct'))}</div><div class="kpi-sub">Straddle {_fmt_pct(pre.get('straddle_rate_pct'))} · 4BP+ {_fmt_pct(pre.get('four_bet_plus_rate_pct'))}</div></div>
          <div class="kpi"><div class="kpi-k">翻牌多人底池率</div><div class="kpi-v">{_fmt_pct(post.get('multiway_rate_pct'))}</div><div class="kpi-sub">见翻牌 {post.get('saw_flop_hands', 0):,} 手 · 均 {_fmt_val(post.get('avg_flop_players'))} 人</div></div>
          <div class="kpi"><div class="kpi-k">Flop C-bet 频率 &amp; 尺度</div><div class="kpi-v">{_fmt_pct(post.get('cbet_rate_pct'))}</div><div class="kpi-sub">中位 {_fmt_pct(post.get('cbet_median_pct_pot'))} 池（{post.get('cbet_done', 0)}/{post.get('cbet_opportunities', 0)}）</div></div>
          <div class="kpi"><div class="kpi-k">面对 C-bet 弃 / 跟 / 加</div><div class="kpi-v" style="font-size:15px">{_fmt_pct(post.get('fold_to_cbet_pct'))} / {_fmt_pct(post.get('call_cbet_pct'))} / {_fmt_pct(post.get('raise_cbet_pct'))}</div><div class="kpi-sub">{post.get('vs_cbet_decisions', 0):,} 次面对 C-bet 决策</div></div>
          <div class="kpi"><div class="kpi-k">二枪 / 三枪 / XR / Donk</div><div class="kpi-v" style="font-size:14.5px">{_fmt_pct(post.get('turn_double_barrel_pct'))} / {_fmt_pct(post.get('river_triple_barrel_pct'))} / {_fmt_pct(post.get('check_raise_rate_pct'))} / {_fmt_pct(post.get('donk_bet_rate_pct'))}</div><div class="kpi-sub">≥2街过牌控池 {_fmt_pct(post.get('checked_down_rate_pct'))}</div></div>
        </div>

        {ai_html}

        <h3 class="sub-h">📊 逐街下注尺度 &amp; 面对下注群体反应</h3>
        {_render_street_table(post)}

        <div class="dist-grid">
          <div class="dist-box">
            <h4>翻前底池类型结构</h4>
            {_render_bar_rows(pre.get('pot_type_counts') or {}, accent=accent)}
          </div>
          <div class="dist-box">
            <h4>底池规模分布（BB）</h4>
            {_render_bar_rows(ov.get('pot_size_buckets') or {}, order=['<30BB', '30-60BB', '60-100BB', '100-300BB', '300-1200BB'], accent=accent)}
          </div>
          <div class="dist-box">
            <h4>翻前开池尺度分布</h4>
            {_render_bar_rows(pre.get('open_size_buckets') or {}, order=['<2.5bb', '2.5-3.5bb', '3.5-5bb', '>5bb'], accent=accent)}
          </div>
          <div class="dist-box">
            <h4>翻牌 C-bet 尺度分档</h4>
            {_render_bar_rows(post.get('cbet_size_buckets') or {}, order=['<40%', '40-75%', '75-105%', '>105%'], accent=accent)}
          </div>
          <div class="dist-box">
            <h4>终局分布（弃牌街道 vs 摊牌）</h4>
            {_render_bar_rows(ov.get('endings') or {}, accent=accent)}
          </div>
          <div class="dist-box">
            <h4>有效筹码深度分布</h4>
            {_render_bar_rows(ov.get('stack_depth_buckets') or {}, order=['偏浅 (<50bb)', '中常规 (50-120bb)', '深筹 (>120bb)', '未知'], accent=accent)}
          </div>
        </div>

        <h3 class="sub-h">⚖️ 同级别小底池 (&lt;100BB) vs 大底池 (100–1200BB) 群体行为对照</h3>
        <div class="tbl-wrap">
          <table class="stat-tbl">
            <thead>
              <tr><th>指标</th><th>全部 ({n:,} 手)</th><th>小底池 &lt;100BB ({sm.get('sample_count', 0):,} 手)</th><th>大底池 100–1200BB ({bg.get('sample_count', 0):,} 手)</th></tr>
            </thead>
            <tbody>
              <tr><td>翻前 Limp 率</td><td class="mono">{_fmt_pct(pre.get('limp_rate_pct'))}</td><td class="mono">{_fmt_pct(sm_pre.get('limp_rate_pct'))}</td><td class="mono">{_fmt_pct(bg_pre.get('limp_rate_pct'))}</td></tr>
              <tr><td>翻前冷跟率 / 3BP+ 率</td><td class="mono">{_fmt_pct(pre.get('cold_call_rate_pct'))} / {_fmt_pct(pre.get('three_bet_pot_rate_pct'))}</td><td class="mono">{_fmt_pct(sm_pre.get('cold_call_rate_pct'))} / {_fmt_pct(sm_pre.get('three_bet_pot_rate_pct'))}</td><td class="mono">{_fmt_pct(bg_pre.get('cold_call_rate_pct'))} / {_fmt_pct(bg_pre.get('three_bet_pot_rate_pct'))}</td></tr>
              <tr><td>翻牌多人底池率</td><td class="mono">{_fmt_pct(post.get('multiway_rate_pct'))}</td><td class="mono">{_fmt_pct(sm_post.get('multiway_rate_pct'))}</td><td class="mono">{_fmt_pct(bg_post.get('multiway_rate_pct'))}</td></tr>
              <tr><td>Flop C-bet 率 / 中位尺度</td><td class="mono">{_fmt_pct(post.get('cbet_rate_pct'))} / {_fmt_pct(post.get('cbet_median_pct_pot'))}</td><td class="mono">{_fmt_pct(sm_post.get('cbet_rate_pct'))} / {_fmt_pct(sm_post.get('cbet_median_pct_pot'))}</td><td class="mono">{_fmt_pct(bg_post.get('cbet_rate_pct'))} / {_fmt_pct(bg_post.get('cbet_median_pct_pot'))}</td></tr>
              <tr><td>面对 C-bet 弃 / 跟 / 加</td><td class="mono">{_fmt_pct(post.get('fold_to_cbet_pct'))} / {_fmt_pct(post.get('call_cbet_pct'))} / {_fmt_pct(post.get('raise_cbet_pct'))}</td><td class="mono">{_fmt_pct(sm_post.get('fold_to_cbet_pct'))} / {_fmt_pct(sm_post.get('call_cbet_pct'))} / {_fmt_pct(sm_post.get('raise_cbet_pct'))}</td><td class="mono">{_fmt_pct(bg_post.get('fold_to_cbet_pct'))} / {_fmt_pct(bg_post.get('call_cbet_pct'))} / {_fmt_pct(bg_post.get('raise_cbet_pct'))}</td></tr>
              <tr><td>Turn 二枪率 / 中位尺度</td><td class="mono">{_fmt_pct(post.get('turn_double_barrel_pct'))} / {_fmt_pct((post.get('bet_sizing_by_street') or {}).get('Turn', {}).get('median_pct_pot'))}</td><td class="mono">{_fmt_pct(sm_post.get('turn_double_barrel_pct'))} / {_fmt_pct((sm_post.get('bet_sizing_by_street') or {}).get('Turn', {}).get('median_pct_pot'))}</td><td class="mono">{_fmt_pct(bg_post.get('turn_double_barrel_pct'))} / {_fmt_pct((bg_post.get('bet_sizing_by_street') or {}).get('Turn', {}).get('median_pct_pot'))}</td></tr>
              <tr><td>过牌加注 / Donk / ≥2街过牌</td><td class="mono">{_fmt_pct(post.get('check_raise_rate_pct'))} / {_fmt_pct(post.get('donk_bet_rate_pct'))} / {_fmt_pct(post.get('checked_down_rate_pct'))}</td><td class="mono">{_fmt_pct(sm_post.get('check_raise_rate_pct'))} / {_fmt_pct(sm_post.get('donk_bet_rate_pct'))} / {_fmt_pct(sm_post.get('checked_down_rate_pct'))}</td><td class="mono">{_fmt_pct(bg_post.get('check_raise_rate_pct'))} / {_fmt_pct(bg_post.get('donk_bet_rate_pct'))} / {_fmt_pct(bg_post.get('checked_down_rate_pct'))}</td></tr>
            </tbody>
          </table>
        </div>

        <h3 class="sub-h">📅 2026 按月采样手数分布（{stakes_title}）</h3>
        {_render_monthly_chart(ov.get('monthly_counts') or {}, accent=accent)}
      </div>
    </section>
    """


def build_pool_2026_page(
    data_dir: Path,
    docs_dir: Path,
    generate_ai: bool = False,
    max_pot_bb: float = DEFAULT_MAX_POT_BB,
) -> dict[str, Any]:
    features, meta = load_2026_pool_features(data_dir, max_pot_bb=max_pot_bb)
    s50 = summarize_stake_pool(features["50_100"])
    s100 = summarize_stake_pool(features["100_200"])

    ov50 = s50["overall"]
    ov100 = s100["overall"]
    n50 = int(ov50.get("sample_count") or 0)
    n100 = int(ov100.get("sample_count") or 0)
    months_str = (
        f"{meta['months_covered'][0]} ~ {meta['months_covered'][-1]}（已覆盖 {len(meta['months_covered'])}/12 个月）"
        if meta["months_covered"]
        else "2026 全年（等待抓取）"
    )

    pool_dir = data_dir / "pool_2026"
    pool_dir.mkdir(parents=True, exist_ok=True)
    summary_cache = pool_dir / "pool_2026_summary.json"
    ai_report = json.loads(summary_cache.read_text(encoding="utf-8")) if summary_cache.exists() else None

    if generate_ai and (n50 > 0 or n100 > 0):
        print(f"[POOL-REPORT] 调用 Claude Sonnet 5.6 生成 2026 分级别宏观玩家池规律（50/100: {n50} 手, 100/200: {n100} 手）...")
        new_ai = generate_pool_tendency_report(s50, s100, f"2026 年 ({months_str})")
        if new_ai:
            new_ai["generated_at"] = meta["updated_at"]
            summary_cache.write_text(json.dumps(new_ai, ensure_ascii=False, indent=2), encoding="utf-8")
            ai_report = new_ai

    # Persist machine-readable aggregated stats JSON (zero individual hand text)
    stats_out = {
        "period": months_str,
        "max_pot_bb": max_pot_bb,
        "meta": meta,
        "stakes_50_100": s50,
        "stakes_100_200": s100,
    }
    (pool_dir / "aggregated_stats.json").write_text(json.dumps(stats_out, ensure_ascii=False, indent=2), encoding="utf-8")

    # Cross-stakes comparison table
    p50_pre, p50_post = ov50.get("preflop") or {}, ov50.get("postflop") or {}
    p100_pre, p100_post = ov100.get("preflop") or {}, ov100.get("postflop") or {}
    cmp_rows = [
        ("样本手数（≤1200BB）", f"{n50:,}", f"{n100:,}"),
        ("中位底池 / 均值底池", f"{_fmt_val(ov50.get('median_pot_bb'), ' BB')} / {_fmt_val(ov50.get('avg_pot_bb'), ' BB')}", f"{_fmt_val(ov100.get('median_pot_bb'), ' BB')} / {_fmt_val(ov100.get('avg_pot_bb'), ' BB')}"),
        ("中位有效筹码", _fmt_val(ov50.get("median_eff_stack_bb"), " BB"), _fmt_val(ov100.get("median_eff_stack_bb"), " BB")),
        ("翻前开池中位尺度", _fmt_val(p50_pre.get("median_open_bb"), " BB"), _fmt_val(p100_pre.get("median_open_bb"), " BB")),
        ("翻前 Limp 率", _fmt_pct(p50_pre.get("limp_rate_pct")), _fmt_pct(p100_pre.get("limp_rate_pct"))),
        ("翻前冷跟率", _fmt_pct(p50_pre.get("cold_call_rate_pct")), _fmt_pct(p100_pre.get("cold_call_rate_pct"))),
        ("3-Bet+ 底池占比", _fmt_pct(p50_pre.get("three_bet_pot_rate_pct")), _fmt_pct(p100_pre.get("three_bet_pot_rate_pct"))),
        ("翻牌多人底池率 / 均入翻人数", f"{_fmt_pct(p50_post.get('multiway_rate_pct'))} / {_fmt_val(p50_post.get('avg_flop_players'))}", f"{_fmt_pct(p100_post.get('multiway_rate_pct'))} / {_fmt_val(p100_post.get('avg_flop_players'))}"),
        ("Flop C-bet 频率 / 中位尺度", f"{_fmt_pct(p50_post.get('cbet_rate_pct'))} / {_fmt_pct(p50_post.get('cbet_median_pct_pot'))}", f"{_fmt_pct(p100_post.get('cbet_rate_pct'))} / {_fmt_pct(p100_post.get('cbet_median_pct_pot'))}"),
        ("面对 C-bet 弃 / 跟 / 加", f"{_fmt_pct(p50_post.get('fold_to_cbet_pct'))} / {_fmt_pct(p50_post.get('call_cbet_pct'))} / {_fmt_pct(p50_post.get('raise_cbet_pct'))}", f"{_fmt_pct(p100_post.get('fold_to_cbet_pct'))} / {_fmt_pct(p100_post.get('call_cbet_pct'))} / {_fmt_pct(p100_post.get('raise_cbet_pct'))}"),
        ("Turn 第二枪频率 / 中位尺度", f"{_fmt_pct(p50_post.get('turn_double_barrel_pct'))} / {_fmt_pct((p50_post.get('bet_sizing_by_street') or {}).get('Turn', {}).get('median_pct_pot'))}", f"{_fmt_pct(p100_post.get('turn_double_barrel_pct'))} / {_fmt_pct((p100_post.get('bet_sizing_by_street') or {}).get('Turn', {}).get('median_pct_pot'))}"),
        ("River 第三枪频率 / 中位尺度", f"{_fmt_pct(p50_post.get('river_triple_barrel_pct'))} / {_fmt_pct((p50_post.get('bet_sizing_by_street') or {}).get('River', {}).get('median_pct_pot'))}", f"{_fmt_pct(p100_post.get('river_triple_barrel_pct'))} / {_fmt_pct((p100_post.get('bet_sizing_by_street') or {}).get('River', {}).get('median_pct_pot'))}"),
        ("过牌加注率 / Donk 下注率", f"{_fmt_pct(p50_post.get('check_raise_rate_pct'))} / {_fmt_pct(p50_post.get('donk_bet_rate_pct'))}", f"{_fmt_pct(p100_post.get('check_raise_rate_pct'))} / {_fmt_pct(p100_post.get('donk_bet_rate_pct'))}"),
        ("≥2 条街过牌控池率", _fmt_pct(p50_post.get("checked_down_rate_pct")), _fmt_pct(p100_post.get("checked_down_rate_pct"))),
    ]
    cmp_tr = "".join(
        f"<tr><td><strong>{_esc(k)}</strong></td><td class='mono'>{_esc(v50)}</td><td class='mono'>{_esc(v100)}</td></tr>"
        for k, v50, v100 in cmp_rows
    )

    exec_html = ""
    cross_ai_html = ""
    caveats_html = ""
    if isinstance(ai_report, dict):
        m_badge = _esc(ai_report.get("model") or "AI")
        think_tag = " · 🧠 深度思考" if ai_report.get("thinking_used") else ""
        exec_html = f"""
        <section class="card lead-card">
          <div class="sec-head">
            <h2>🧭 2026 年度玩家池核心总览（纯群体统计 · 不分析单一手牌）</h2>
            <span class="badge badge-teal">{m_badge}{think_tag}</span>
          </div>
          <p class="lead-text">{_esc(ai_report.get('executive_summary'))}</p>
          <div class="muted" style="font-size:12px;margin-top:8px">AI 研判更新时间：{_esc(ai_report.get('generated_at') or '')}</div>
        </section>
        """
        diffs = ai_report.get("cross_stakes_differences") or []
        if diffs:
            d_cards = []
            for d in diffs:
                d_cards.append(
                    f"""
                    <div class="tend-card">
                      <div class="tend-head"><span class="badge badge-purple">{_esc(d.get('aspect'))}</span></div>
                      <p style="margin:0;font-size:13px;color:#1e293b">{_esc(d.get('comparison'))}</p>
                      <div class="tend-sec strat-sec">
                        <div class="tend-lbl">实战调整要点</div>
                        <p>{_esc(d.get('strategic_takeaway'))}</p>
                      </div>
                    </div>
                    """
                )
            cross_ai_html = f'<div class="tend-grid" style="margin-top:14px">{"".join(d_cards)}</div>'

        cavs = ai_report.get("methodology_caveats") or []
        if cavs:
            li = "".join(f"<li>{_esc(c)}</li>" for c in cavs)
            caveats_html = f"""
            <section class="card">
              <h2 style="margin:0 0 8px;font-size:16px">⚠️ 统计口径与样本偏差说明</h2>
              <ul style="margin:0;padding-left:20px;font-size:13px;color:#475569">{li}</ul>
            </section>
            """

    sec_50 = _render_stake_section(
        "sec-50-100",
        "50/100 级别",
        "#2563eb",
        "badge-blue",
        s50,
        (ai_report or {}).get("pool_50_100"),
    )
    sec_100 = _render_stake_section(
        "sec-100-200",
        "100/200 级别",
        "#0f766e",
        "badge-teal",
        s100,
        (ai_report or {}).get("pool_100_200"),
    )

    progress_note = (
        f"已完成全部 12/12 个月回溯（共扫描 {meta['total_scanned_ids']:,} 个 Hand-ID）"
        if len(meta["completed_months"]) >= 12
        else (
            f"2026 回溯进行中：已完成 {len(meta['completed_months'])}/12 个月"
            f"（累计扫描 {meta['total_scanned_ids']:,} / {meta['total_target_ids']:,} 个 Hand-ID）"
            if meta["total_target_ids"] > 0
            else f"当前已收录月份：{months_str}"
        )
    )

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>2026 分级别玩家池倾向规律（50/100 · 100/200）</title>
  <style>
    :root {{ --bg:#f8fafc; --card:#fff; --border:#e2e8f0; --text:#0f172a; --muted:#64748b; --blue:#2563eb; --teal:#0f766e; --purple:#7c3aed; --shadow:0 1px 3px rgba(15,23,42,.06); }}
    * {{ box-sizing:border-box; }}
    html {{ scroll-behavior:smooth; }}
    body {{ margin:0; padding:24px 16px 72px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; line-height:1.6; }}
    a {{ color:var(--blue); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
    .wrap {{ max-width:1180px; margin:0 auto; }}
    .top-nav {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:12px; font-size:13px; }}
    .quick-nav {{ display:flex; gap:12px; flex-wrap:wrap; align-items:center; }}
    .hero {{ background:linear-gradient(135deg,#0f172a 0%,#1e3a8a 52%,#115e59 100%); color:#fff; border-radius:18px; padding:26px 28px; margin-bottom:18px; box-shadow:0 8px 24px rgba(15,23,42,.12); }}
    .hero h1 {{ margin:0 0 6px; font-size:24px; }}
    .hero p {{ margin:0; color:#cbd5e1; font-size:14px; }}
    .stats-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:10px; margin-top:16px; }}
    .stat-box {{ background:rgba(255,255,255,.1); border:1px solid rgba(255,255,255,.16); border-radius:12px; padding:10px 14px; }}
    .stat-k {{ font-size:11.5px; color:#cbd5e1; font-weight:600; }}
    .stat-v {{ font-size:21px; font-weight:800; margin-top:2px; color:#fff; }}
    .card {{ background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px 24px; box-shadow:var(--shadow); margin-bottom:20px; }}
    .lead-card {{ border-left:4px solid var(--blue); }}
    .lead-text {{ font-size:15px; margin:8px 0 0; color:#0f172a; line-height:1.75; }}
    .section-wrap {{ margin-bottom:26px; }}
    .sec-head, .sec-title-bar {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:12px; }}
    .sec-head h2, .sec-title-bar h2 {{ margin:0; font-size:19px; }}
    .sub-h {{ margin:20px 0 10px; font-size:14.5px; color:#334155; }}
    .badge {{ display:inline-flex; align-items:center; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:700; background:#f1f5f9; color:#334155; }}
    .badge-blue {{ background:#dbeafe; color:#1d4ed8; }}
    .badge-teal {{ background:#ccfbf1; color:#115e59; }}
    .badge-purple {{ background:#ede9fe; color:#6d28d9; }}
    .btn {{ border:1px solid var(--border); background:#fff; color:var(--text); border-radius:8px; padding:4px 10px; font-size:12px; font-weight:600; display:inline-flex; align-items:center; gap:4px; }}
    .btn:hover {{ background:#f8fafc; text-decoration:none; }}
    .kpi-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:10px; margin-bottom:16px; }}
    .kpi {{ background:#f8fafc; border:1px solid var(--border); border-radius:12px; padding:11px 13px; }}
    .kpi-k {{ font-size:11.5px; color:var(--muted); font-weight:700; }}
    .kpi-v {{ font-size:19px; font-weight:800; color:#0f172a; margin:3px 0 2px; }}
    .kpi-sub {{ font-size:11.5px; color:#475569; }}
    .ai-lead {{ background:#f8fafc; border:1px solid var(--border); border-left:4px solid var(--blue); border-radius:12px; padding:12px 14px; margin:12px 0; }}
    .ai-lead p {{ margin:4px 0 0; font-size:14px; color:#0f172a; }}
    .tend-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(330px,1fr)); gap:12px; margin:12px 0 16px; }}
    .tend-card {{ background:#fff; border:1px solid var(--border); border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:8px; }}
    .tend-head {{ display:flex; align-items:center; gap:6px; }}
    .tend-sec {{ background:#f8fafc; border-radius:9px; padding:9px 11px; }}
    .strat-sec {{ background:#f0fdfa; border:1px solid #ccfbf1; }}
    .tend-lbl {{ font-size:11.5px; font-weight:700; color:#475569; margin-bottom:3px; }}
    .strat-sec .tend-lbl {{ color:#0f766e; }}
    .tend-sec p {{ margin:0; font-size:13px; color:#1e293b; }}
    .caveat-line {{ font-size:11.5px; color:#64748b; background:#f8fafc; border-left:3px solid #cbd5e1; padding:5px 8px; border-radius:6px; }}
    .tbl-wrap {{ overflow-x:auto; }}
    .stat-tbl {{ width:100%; border-collapse:collapse; font-size:13px; }}
    .stat-tbl th {{ text-align:left; background:#f8fafc; color:var(--muted); padding:9px 10px; border-bottom:1px solid var(--border); font-size:11.5px; }}
    .stat-tbl td {{ padding:9px 10px; border-bottom:1px solid #f1f5f9; }}
    .dist-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:12px; margin:14px 0; }}
    .dist-box {{ background:#f8fafc; border:1px solid var(--border); border-radius:12px; padding:12px 14px; }}
    .dist-box h4 {{ margin:0 0 8px; font-size:13px; color:#334155; }}
    .bar-row {{ display:grid; grid-template-columns:130px 1fr 84px; gap:8px; align-items:center; margin-bottom:6px; font-size:12px; }}
    .bar-lbl {{ color:#334155; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
    .bar-track {{ height:8px; background:#e2e8f0; border-radius:999px; overflow:hidden; }}
    .bar-fill {{ height:100%; border-radius:999px; }}
    .bar-val {{ text-align:right; font-size:11.5px; color:#0f172a; }}
    .m-chart {{ display:grid; grid-template-columns:repeat(12,1fr); gap:6px; align-items:end; height:128px; padding:12px 10px 6px; background:#f8fafc; border:1px solid var(--border); border-radius:12px; }}
    .m-col {{ display:flex; flex-direction:column; align-items:center; height:100%; justify-content:flex-end; gap:3px; }}
    .m-num {{ font-size:10.5px; color:#334155; min-height:14px; }}
    .m-bar-wrap {{ flex:1; width:100%; display:flex; align-items:flex-end; justify-content:center; }}
    .m-bar {{ width:72%; max-width:34px; border-radius:5px 5px 0 0; min-height:3px; }}
    .m-lbl {{ font-size:11px; color:var(--muted); }}
    .mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
    .muted {{ color:var(--muted); }}
    .footer {{ text-align:center; color:var(--muted); font-size:12.5px; margin-top:20px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <nav class="top-nav">
      <a href="index.html">← 返回每日牌谱目录</a>
      <div class="quick-nav">
        <a href="#sec-50-100">🔵 50/100 玩家池</a>
        <a href="#sec-100-200">🟢 100/200 玩家池</a>
        <a href="#sec-compare">⚖️ 跨级别对比</a>
        <a class="btn" href="weekly.html">📊 每周 100–1200BB 周报 →</a>
      </div>
    </nav>

    <header class="hero">
      <h1>🌊 2026 年度分级别玩家池倾向规律（50/100 · 100/200）</h1>
      <p>纯宏观玩家池行为统计（<strong>严格不分析任何单一手牌</strong>，自动剔除 <strong>&gt;{max_pot_bb:g} BB</strong> 异常底池） · {_esc(progress_note)}</p>
      <div class="stats-grid">
        <div class="stat-box"><div class="stat-k">50/100 样本手数</div><div class="stat-v">{n50:,}</div></div>
        <div class="stat-box"><div class="stat-k">100/200 样本手数</div><div class="stat-v">{n100:,}</div></div>
        <div class="stat-box"><div class="stat-k">已覆盖 2026 月份</div><div class="stat-v">{len(meta['months_covered'])} / 12</div></div>
        <div class="stat-box"><div class="stat-k">已过滤 &gt;{max_pot_bb:g}BB</div><div class="stat-v">{meta['oversized_skipped']:,}</div></div>
      </div>
    </header>

    {exec_html}
    {sec_50}
    {sec_100}

    <section id="sec-compare" class="section-wrap">
      <div class="sec-title-bar">
        <h2>⚖️ 50/100 vs 100/200 核心玩家池指标横向对比</h2>
        <span class="muted" style="font-size:13px">50/100 ({n50:,} 手) vs 100/200 ({n100:,} 手)</span>
      </div>
      <div class="card">
        <div class="tbl-wrap">
          <table class="stat-tbl">
            <thead>
              <tr><th>行为维度</th><th style="color:#1d4ed8">50/100 级别</th><th style="color:#0f766e">100/200 级别</th></tr>
            </thead>
            <tbody>{cmp_tr}</tbody>
          </table>
        </div>
        {cross_ai_html}
      </div>
    </section>

    {caveats_html}

    <footer class="footer">统计更新时间：{_esc(meta['updated_at'])} · 数据源：PokerBankrollTracker 2026 公开牌局（≤{max_pot_bb:g}BB）</footer>
  </div>
</body>
</html>
"""
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "pool_2026.html").write_text(page_html, encoding="utf-8")
    print(f"[POOL-REPORT] 已生成 {docs_dir / 'pool_2026.html'}（50/100={n50}, 100/200={n100}）")
    return stats_out


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 2026 分级别玩家池倾向规律页 (docs/pool_2026.html)")
    parser.add_argument("--generate-ai", action="store_true", help="调用 Claude Sonnet 5.6 生成分级别宏观玩家池规律")
    parser.add_argument("--max-pot-bb", type=float, default=DEFAULT_MAX_POT_BB, help="最大底池 BB 上限（默认 1200）")
    args = parser.parse_args()

    data_dir = ROOT_DIR / "data"
    docs_dir = ROOT_DIR / "docs"
    build_pool_2026_page(data_dir, docs_dir, generate_ai=args.generate_ai, max_pot_bb=args.max_pot_bb)

    manifest_path = data_dir / "manifest.json"
    if manifest_path.exists():
        from scripts.site_builder import build_index_html

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        (docs_dir / "index.html").write_text(build_index_html(manifest, data_dir=data_dir), encoding="utf-8")


if __name__ == "__main__":
    main()
