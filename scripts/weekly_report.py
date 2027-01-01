"""Cross-day weekly aggregator & study workbench generator (`docs/weekly.html`).

Aggregates recent 7 days (and all-time) 50/100 & 100/200 hands, renders interactive
cross-day theme filters & search, displays knowledge base status with quick GitHub edit
links, and optionally synthesizes a Claude Sonnet 5.6 Weekly Study Report.
"""

from __future__ import annotations

import datetime as dt
import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.ai_reviewer import generate_weekly_synthesis
from scripts.hand_facts import compute_hand_facts
from scripts.hand_parser import TZ_CST
from scripts.knowledge_loader import get_knowledge_stats, load_player_db

REPO_WEB_BASE = "https://github.com/alanontilt-ctrl/poker-daily-review/edit/main"


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _json_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def build_weekly_report(
    data_dir: Path,
    docs_dir: Path,
    manifest: dict[str, Any],
    force_summary: bool = False,
) -> None:
    days = (manifest.get("days") or [])[:7]
    if not days:
        return

    player_db = load_player_db()
    kb_stats = get_knowledge_stats()

    all_records: list[dict[str, Any]] = []
    tag_counter: Counter[str] = Counter()
    pot_type_counter: Counter[str] = Counter()
    sonnet_cnt = 0
    think_cnt = 0
    big_cnt = 0
    ultra_cnt = 0

    for d in days:
        date_str = d["date"]
        hands_path = data_dir / f"hands_{date_str}.json"
        if not hands_path.exists():
            continue
        day_data = json.loads(hands_path.read_text(encoding="utf-8"))
        hands_by_tier = day_data.get("hands") or {}

        for tier, stakes_lbl in (("100_200", "100/200"), ("50_100", "50/100")):
            rev_path = data_dir / f"reviews_{tier}_{date_str}.json"
            rev_map = json.loads(rev_path.read_text(encoding="utf-8")) if rev_path.exists() else {}
            for h in hands_by_tier.get(tier) or []:
                hid = h["hid"]
                rev = rev_map.get(str(hid)) or {}
                facts = compute_hand_facts(h, player_db=player_db)
                pot_bb = float(h.get("pot_bb") or 0.0)
                model_str = str(rev.get("model") or "")
                is_sonnet = "claude-sonnet" in model_str.lower()
                is_think = bool(rev.get("thinking_used"))
                if is_sonnet:
                    sonnet_cnt += 1
                if is_think:
                    think_cnt += 1
                if pot_bb >= 50.0:
                    big_cnt += 1
                if pot_bb >= 150.0:
                    ultra_cnt += 1

                tags = list(rev.get("tags") or [])[:4]
                for t in tags:
                    tag_counter[t] += 1
                pt_short = str(facts.get("pot_type") or "").split("·")[0].strip()
                if pt_short:
                    pot_type_counter[pt_short] += 1

                top_qs = [
                    f"{st.get('street')}: {st.get('question_or_risk')}"
                    for st in (rev.get("street_notes") or [])
                    if st.get("question_or_risk") and "重点在后街" not in str(st.get("question_or_risk"))
                ][:2]

                all_records.append(
                    {
                        "date": date_str,
                        "tier": tier,
                        "stakes_label": stakes_lbl,
                        "hid": hid,
                        "time": h.get("time") or "",
                        "pot": int(round(h.get("pot") or 0)),
                        "pot_bb": pot_bb,
                        "eff_stack_bb": facts.get("effective_stack_bb"),
                        "pot_type": facts.get("pot_type") or "",
                        "showdown_short": facts.get("showdown_short") or "",
                        "hero_label": facts.get("hero_label") or "",
                        "hero_cards": facts.get("hero_cards_pretty") or [],
                        "board": facts["board_texture_facts"]["final_board"]["cards"],
                        "headline": str(rev.get("headline") or f"Hand #{hid}"),
                        "tags": tags,
                        "model": model_str or "未整理",
                        "is_sonnet": is_sonnet,
                        "thinking_used": is_think,
                        "top_questions": top_qs,
                        "page_href": f"poker_{tier}_{date_str}.html#hand-{hid}",
                        "replayer_url": h.get("url") or f"https://pokerbankrolltracker.net/replayer/{hid}",
                    }
                )

    all_records.sort(key=lambda r: (r["date"], r["pot_bb"]), reverse=True)
    period_label = f"{days[-1]['date']} ~ {days[0]['date']}" if len(days) > 1 else days[0]["date"]

    # Refresh AI weekly synthesis on Sunday, when forced, or when new dates arrived
    summary_path = data_dir / "weekly_summary.json"
    weekly_summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else None
    today_cst = dt.datetime.now(TZ_CST)
    big_records = [r for r in all_records if r["pot_bb"] >= 50.0]
    need_refresh = (
        force_summary
        or (weekly_summary is None and len(big_records) >= 5)
        or (
            today_cst.weekday() == 6
            and (not weekly_summary or weekly_summary.get("period") != period_label)
            and len(big_records) >= 5
        )
    )
    if need_refresh:
        print(f"[WEEKLY] 正在调用 Claude Sonnet 生成跨日高频场景综述（{period_label}）...")
        new_sum = generate_weekly_synthesis(big_records, period_label)
        if new_sum:
            new_sum["generated_at"] = today_cst.strftime("%Y-%m-%d %H:%M:%S UTC+8")
            summary_path.write_text(json.dumps(new_sum, ensure_ascii=False, indent=2), encoding="utf-8")
            weekly_summary = new_sum

    # Render AI Weekly Synthesis HTML block
    if weekly_summary:
        themes_html = "".join(
            f"""
            <div class="theme-card">
              <div class="theme-title">{_esc(t.get('theme'))}</div>
              <p class="theme-p"><strong>高频现象：</strong>{_esc(t.get('pattern'))}</p>
              <p class="theme-p"><strong>GTO Wizard 专项训练：</strong>{_esc(t.get('solver_drill'))}</p>
            </div>
            """
            for t in (weekly_summary.get("recurring_themes") or [])
        )
        top_hands_html = "".join(
            f"""
            <li>
              <a href="poker_{'100_200' if '100/200' in str(h.get('stakes')) else '50_100'}_{_esc(h.get('date'))}.html#hand-{_esc(h.get('hid'))}">
                <strong>[{_esc(h.get('stakes'))} · {_esc(h.get('date'))}] #{_esc(h.get('hid'))}</strong>
              </a>
              — {_esc(h.get('why_study'))}
            </li>
            """
            for h in (weekly_summary.get("top_study_hands") or [])
        )
        kb_sugg_html = "".join(f"<li>{_esc(s)}</li>" for s in (weekly_summary.get("knowledge_base_suggestions") or []))
        synthesis_block = f"""
        <section class="synth-box">
          <div class="synth-head">
            <h2>🧠 近7日高频场景与深度复盘综述（{_esc(weekly_summary.get('period') or period_label)}）</h2>
            <span class="badge badge-teal">{_esc(weekly_summary.get('model') or 'AI')}{' · 深度思考' if weekly_summary.get('thinking_used') else ''}</span>
          </div>
          <p class="synth-lead">{_esc(weekly_summary.get('period_headline'))}</p>
          <div class="themes-grid">{themes_html}</div>
          <div class="two-col" style="margin-top:14px">
            <div class="side-box">
              <h3>🎯 本期最值得进 GTO Wizard 核验的重点牌局</h3>
              <ul>{top_hands_html}</ul>
            </div>
            <div class="side-box">
              <h3>📚 建议沉淀进知识库的规则 / 玩家观察</h3>
              <ul>{kb_sugg_html}</ul>
            </div>
          </div>
        </section>
        """
    else:
        synthesis_block = """
        <section class="synth-box">
          <h2>🧠 近7日高频场景综述</h2>
          <p class="muted">将在积累足够大底池或手动勾选 <code>weekly_summary</code> 后由 Claude Sonnet 自动生成。</p>
        </section>
        """

    top_tags_chips = "".join(
        f'<button type="button" class="tag-filter-chip" data-q="{_esc(tag)}">{_esc(tag)} ({cnt})</button>'
        for tag, cnt in tag_counter.most_common(12)
    )

    weekly_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>近7日高频场景聚合 &amp; 深度周报 ({_esc(period_label)})</title>
  <style>
    :root {{ --bg:#f8fafc; --card:#fff; --border:#e2e8f0; --text:#0f172a; --muted:#64748b; --teal:#0f766e; --blue:#2563eb; --purple:#7c3aed; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; padding:24px 16px 64px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; line-height:1.55; }}
    a {{ color:var(--blue); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
    .wrap {{ max-width:1140px; margin:0 auto; }}
    .back-link {{ display:inline-block; margin-bottom:10px; font-size:13px; color:var(--muted); }}
    .hero, .synth-box, .kb-bar {{ background:var(--card); border:1px solid var(--border); border-radius:16px; padding:20px 24px; box-shadow:0 1px 3px rgba(15,23,42,.06); margin-bottom:16px; }}
    .hero h1 {{ margin:0 0 6px; font-size:22px; }}
    .hero p {{ margin:0; color:var(--muted); font-size:14px; }}
    .stats-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin-top:14px; }}
    .stat-box {{ background:#f8fafc; border:1px solid var(--border); border-radius:12px; padding:10px 14px; }}
    .stat-k {{ font-size:11.5px; color:var(--muted); font-weight:600; }}
    .stat-v {{ font-size:20px; font-weight:800; margin-top:2px; }}
    .kb-bar {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; background:linear-gradient(135deg,#f0fdfa 0%,#eff6ff 100%); border-color:#99f6e4; }}
    .kb-links {{ display:flex; flex-wrap:wrap; gap:8px; }}
    .btn {{ border:1px solid var(--border); background:#fff; color:var(--text); border-radius:8px; padding:6px 11px; font-size:12.5px; font-weight:600; cursor:pointer; display:inline-flex; align-items:center; gap:4px; }}
    .btn:hover {{ background:#f8fafc; text-decoration:none; }}
    .btn.active {{ background:#0f172a; color:#fff; border-color:#0f172a; }}
    .badge {{ display:inline-flex; align-items:center; padding:3px 9px; border-radius:999px; font-size:11.5px; font-weight:700; background:#f1f5f9; color:#334155; }}
    .badge-teal {{ background:#ccfbf1; color:#115e59; }}
    .badge-purple {{ background:#ede9fe; color:#6d28d9; }}
    .synth-head {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; }}
    .synth-head h2 {{ margin:0; font-size:17px; }}
    .synth-lead {{ font-size:14.5px; font-weight:600; color:#0f172a; margin:10px 0 14px; }}
    .themes-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:12px; }}
    .theme-card {{ background:#f8fafc; border:1px solid var(--border); border-radius:12px; padding:12px 14px; }}
    .theme-title {{ font-weight:700; font-size:14px; color:#0f766e; margin-bottom:6px; }}
    .theme-p {{ margin:4px 0; font-size:13px; color:#1e293b; }}
    .two-col {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
    @media (max-width:820px) {{ .two-col {{ grid-template-columns:1fr; }} }}
    .side-box {{ background:#fbfdff; border:1px solid var(--border); border-radius:12px; padding:12px 16px; }}
    .side-box h3 {{ margin:0 0 8px; font-size:13.5px; color:#334155; }}
    .side-box ul {{ margin:0; padding-left:18px; font-size:13px; }}
    .side-box li {{ margin-bottom:6px; }}
    .filter-bar {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:14px; margin-bottom:14px; display:flex; flex-direction:column; gap:10px; }}
    .filter-row {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; }}
    .search-inp {{ flex:1; min-width:220px; border:1px solid #cbd5e1; border-radius:8px; padding:7px 11px; font-size:13px; }}
    .tag-filter-chip {{ border:1px solid #ccfbf1; background:#f0fdfa; color:#0f766e; border-radius:999px; padding:3px 10px; font-size:12px; font-weight:600; cursor:pointer; }}
    .tag-filter-chip:hover {{ background:#ccfbf1; }}
    .list-card {{ background:#fff; border:1px solid var(--border); border-radius:14px; overflow:hidden; }}
    .item-row {{ padding:13px 16px; border-bottom:1px solid #f1f5f9; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; }}
    .item-row:last-child {{ border-bottom:none; }}
    .item-main {{ flex:1; min-width:280px; }}
    .item-top {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:13.5px; font-weight:700; }}
    .item-sub {{ font-size:12.5px; color:var(--muted); margin-top:3px; }}
    .item-q {{ font-size:12.5px; color:#334155; margin-top:5px; background:#f8fafc; padding:5px 9px; border-radius:6px; border-left:3px solid #94a3b8; }}
    .mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
    .muted {{ color:var(--muted); }}
  </style>
</head>
<body>
  <div class="wrap">
    <a class="back-link" href="index.html">← 返回每日汇总目录</a>
    <header class="hero">
      <h1>📊 近 7 日跨天高频场景聚合 &amp; 深度复盘工作台</h1>
      <p>覆盖区间：<strong>{_esc(period_label)}</strong>（共 {len(days)} 天） · 汇总所有 50/100 与 100/200 牌局，支持按底池规模、牌型标签、模型与玩家跨天检索</p>
      <div class="stats-grid">
        <div class="stat-box"><div class="stat-k">总牌局数 (50/100+100/200)</div><div class="stat-v">{len(all_records)}</div></div>
        <div class="stat-box"><div class="stat-k">🔥 ≥50BB 大底池</div><div class="stat-v">{big_cnt}</div></div>
        <div class="stat-box"><div class="stat-k">🧠 ≥150BB 深度思考大池</div><div class="stat-v">{ultra_cnt}</div></div>
        <div class="stat-box"><div class="stat-k">Claude Sonnet 整理</div><div class="stat-v">{sonnet_cnt}</div></div>
      </div>
    </header>

    <div class="kb-bar">
      <div>
        <strong>📚 持续进化知识库已接入：</strong>
        <span class="badge badge-teal">熟人档案 {kb_stats['player_profiles']} 人</span>
        <span class="badge badge-purple">GTO Wizard 纠错经验 {kb_stats['solver_lessons']} 条</span>
        <span class="muted" style="font-size:12.5px;margin-left:6px">在 GitHub 网页直接增补记录，次日 Claude 自动生效</span>
      </div>
      <div class="kb-links">
        <a class="btn" href="{REPO_WEB_BASE}/knowledge/player_db.json" target="_blank" rel="noopener">✏️ 编辑熟人档案</a>
        <a class="btn" href="{REPO_WEB_BASE}/knowledge/solver_lessons.json" target="_blank" rel="noopener">✏️ 追加 GTO 纠错经验</a>
        <a class="btn" href="{REPO_WEB_BASE}/knowledge/pool_profile.md" target="_blank" rel="noopener">✏️ 编辑牌池背景</a>
      </div>
    </div>

    {synthesis_block}

    <div class="filter-bar">
      <div class="filter-row">
        <button type="button" class="btn f-stakes active" data-v="all">全部级别</button>
        <button type="button" class="btn f-stakes" data-v="100/200">100/200</button>
        <button type="button" class="btn f-stakes" data-v="50/100">50/100</button>
        <span style="width:1px;height:18px;background:#e2e8f0"></span>
        <button type="button" class="btn f-pot active" data-v="0">全部底池</button>
        <button type="button" class="btn f-pot" data-v="50">🔥 ≥50BB</button>
        <button type="button" class="btn f-pot" data-v="150">💎 ≥150BB</button>
        <span style="width:1px;height:18px;background:#e2e8f0"></span>
        <button type="button" class="btn f-model active" data-v="all">全部模型</button>
        <button type="button" class="btn f-model" data-v="sonnet">Claude Sonnet</button>
        <button type="button" class="btn f-model" data-v="think">🧠 深度思考</button>
        <input type="search" id="qInput" class="search-inp" placeholder="搜索标签 / 牌局类型 / 玩家名 / Hand-ID（如 3BP、Limp-3bet、河牌、Tilt fish）..." />
      </div>
      <div class="filter-row">
        <span class="muted" style="font-size:12px">高频标签速筛：</span>
        {top_tags_chips}
        <button type="button" class="btn" id="btnClearQ" style="margin-left:auto">清空筛选</button>
      </div>
    </div>

    <div class="muted" id="countLine" style="font-size:13px;margin:0 0 8px 4px"></div>
    <div class="list-card" id="listContainer"></div>
  </div>

  <script type="application/json" id="weeklyData">{_json_script(all_records)}</script>
  <script>
  (function() {{
    const DATA = JSON.parse(document.getElementById('weeklyData').textContent || '[]');
    let fStakes = 'all', fPot = 0, fModel = 'all', q = '';
    const esc = s => String(s || '').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));

    function render() {{
      const ql = q.trim().toLowerCase();
      const filtered = DATA.filter(r => {{
        if (fStakes !== 'all' && r.stakes_label !== fStakes) return false;
        if (r.pot_bb < fPot) return false;
        if (fModel === 'sonnet' && !r.is_sonnet) return false;
        if (fModel === 'think' && !r.thinking_used) return false;
        if (ql) {{
          const hay = [r.hid, r.date, r.stakes_label, r.headline, r.pot_type, r.hero_label, r.showdown_short, (r.tags||[]).join(' '), (r.top_questions||[]).join(' ')].join(' ').toLowerCase();
          if (!hay.includes(ql)) return false;
        }}
        return true;
      }});
      document.getElementById('countLine').textContent = `当前命中 ${{filtered.length}} / ${{DATA.length}} 局牌局（按日期与底池 BB 降序）`;
      const box = document.getElementById('listContainer');
      if (!filtered.length) {{ box.innerHTML = '<div style="padding:36px;text-align:center;color:#64748b">没有符合当前筛选条件的牌局。</div>'; return; }}
      box.innerHTML = filtered.map(r => {{
        const tags = (r.tags || []).map(t => `<span class="badge badge-teal">${{esc(t)}}</span>`).join(' ');
        const thinkPill = r.thinking_used ? '<span class="badge badge-purple">🧠 深度思考</span>' : '';
        const qHtml = (r.top_questions && r.top_questions.length) ? `<div class="item-q">❓ ${{esc(r.top_questions[0])}}</div>` : '';
        return `
          <div class="item-row">
            <div class="item-main">
              <div class="item-top">
                <span class="badge">${{esc(r.date)}} · ${{esc(r.stakes_label)}}</span>
                <span class="mono">#${{r.hid}}</span>
                <span>${{esc(r.headline)}}</span>
                ${{thinkPill}}
                ${{tags}}
              </div>
              <div class="item-sub">
                底池 <strong class="mono">${{r.pot.toLocaleString()}} (${{r.pot_bb}} BB)</strong> · ${{esc(r.pot_type)}} · 有效筹码 ${{r.eff_stack_bb ? r.eff_stack_bb + ' BB' : '未知'}} · 焦点 ${{esc(r.hero_label)}} [${{esc((r.hero_cards||[]).join(' '))}}] · 公共牌 [${{esc((r.board||[]).join(' ') || '翻前结束')}}] · 模型 ${{esc(r.model)}}
              </div>
              ${{qHtml}}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap">
              <a class="btn" href="${{esc(r.page_href)}}">查看详情整理 →</a>
              <a class="btn" href="${{esc(r.replayer_url)}}" target="_blank" rel="noopener">回放 ↗</a>
            </div>
          </div>
        `;
      }}).join('');
    }}

    document.querySelectorAll('.f-stakes').forEach(b => b.addEventListener('click', () => {{ fStakes = b.dataset.v; document.querySelectorAll('.f-stakes').forEach(x => x.classList.toggle('active', x === b)); render(); }}));
    document.querySelectorAll('.f-pot').forEach(b => b.addEventListener('click', () => {{ fPot = Number(b.dataset.v); document.querySelectorAll('.f-pot').forEach(x => x.classList.toggle('active', x === b)); render(); }}));
    document.querySelectorAll('.f-model').forEach(b => b.addEventListener('click', () => {{ fModel = b.dataset.v; document.querySelectorAll('.f-model').forEach(x => x.classList.toggle('active', x === b)); render(); }}));
    const qInp = document.getElementById('qInput');
    qInp.addEventListener('input', () => {{ q = qInp.value; render(); }});
    document.querySelectorAll('.tag-filter-chip').forEach(b => b.addEventListener('click', () => {{ q = b.dataset.q; qInp.value = q; render(); }}));
    document.getElementById('btnClearQ').addEventListener('click', () => {{ fStakes='all'; fPot=0; fModel='all'; q=''; qInp.value=''; document.querySelectorAll('.f-stakes,.f-pot,.f-model').forEach(x => x.classList.toggle('active', x.dataset.v==='all' || x.dataset.v==='0')); render(); }});
    render();
  }})();
  </script>
</body>
</html>
"""
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "weekly.html").write_text(weekly_html, encoding="utf-8")
    print(f"[WEEKLY] 跨日高频场景聚合页已生成：{docs_dir / 'weekly.html'}（汇总 {len(all_records)} 局）")
