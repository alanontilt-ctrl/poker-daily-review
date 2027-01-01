"""Deterministic small-pot (<100BB) player pool tendency extractor.

Runs during daily scraping with ZERO AI cost and stores structured daily metrics
under `data/pool_stats_<YYYY-MM-DD>.json`. The weekly report aggregates these
daily files across the review window and feeds verified quantitative pool metrics
plus concrete small-pot evidence hands into Claude Sonnet 5.6.
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.hand_facts import compute_hand_facts
from scripts.hand_parser import TZ_CST
from scripts.knowledge_loader import load_player_db

DEFAULT_SMALL_POT_MAX_BB = 100.0


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den * 100.0, 1)


def _bucket_bet_pct(pct_val: float) -> str:
    if pct_val < 40.0:
        return "small_<40%"
    if pct_val <= 75.0:
        return "medium_40_75%"
    if pct_val <= 105.0:
        return "large_75_105%"
    return "overbet_>105%"


def _bucket_open_bb(open_bb: float) -> str:
    if open_bb < 2.5:
        return "<2.5bb"
    if open_bb <= 3.5:
        return "2.5-3.5bb"
    if open_bb <= 5.0:
        return "3.5-5bb"
    return ">5bb"


def _extract_hand_behavior(
    hand: dict[str, Any],
    date_str: str,
    tier: str,
    stakes_lbl: str,
    player_db: dict[str, Any],
) -> dict[str, Any]:
    """Extract deterministic preflop & postflop pool behavioral signals from one small-pot hand."""
    bb = float(hand.get("bb") or 0.0)
    hid = int(hand["hid"])
    pot_bb = float(hand.get("pot_bb") or 0.0)
    facts = compute_hand_facts(hand, player_db=player_db)
    streets_raw = list(hand.get("streets") or [])
    players = list(hand.get("players") or [])
    seat_map = {p["seat"]: p for p in players}

    # Track preflop structure precisely
    has_limp = False
    has_straddle = False
    has_cold_call = False
    raises_pre: list[tuple[int, float]] = []  # (seat, amount_chips)
    last_pre_aggressor: int | None = None
    open_size_bb: float | None = None
    limpers: set[int] = set()
    active_seats: set[int] = {p["seat"] for p in players}
    flop_seats: set[int] = set()

    # Postflop events
    flop_seen = False
    turn_seen = False
    river_seen = False
    cbet_opp = False
    cbet_done = False
    cbet_size_pct: float | None = None
    cbet_faced_fold = 0
    cbet_faced_call = 0
    cbet_faced_raise = 0

    turn_barrel_opp = False
    turn_barrel_done = False
    river_barrel_opp = False
    river_barrel_done = False

    donk_bets: list[str] = []
    check_raises: list[str] = []
    bet_sizes_by_street: dict[str, list[float]] = {"Flop": [], "Turn": [], "River": []}
    fold_vs_bet_by_street: dict[str, list[str]] = {"Flop": [], "Turn": [], "River": []}  # "fold"/"call"/"raise"
    checked_streets: list[str] = []
    line_tags: list[str] = []

    st_name_map = {"pre": "Preflop", "f": "Flop", "t": "Turn", "r": "River"}
    last_street = "Preflop"
    ended_by_fold = False
    fold_street: str | None = None

    for st in streets_raw:
        st_key = str(st.get("key") or "pre")
        st_lbl = st_name_map.get(st_key, "Preflop")
        events = list(st.get("events") or [])

        if st_key == "pre":
            blind_seats: set[int] = set()
            for ev in events:
                s = int(ev.get("seat") or 0)
                code = str(ev.get("code") or "").lower()
                amt = float(ev.get("amount") or 0.0)
                if code in {"sb", "bb", "tb"}:
                    blind_seats.add(s)
                elif code in {"str", "straddle"}:
                    has_straddle = True
                    blind_seats.add(s)
                elif code == "f":
                    active_seats.discard(s)
                elif code in {"c", "ca"}:
                    if not raises_pre:
                        if s not in blind_seats or amt > 0:
                            has_limp = True
                            limpers.add(s)
                    else:
                        if s not in blind_seats and s not in {r[0] for r in raises_pre}:
                            has_cold_call = True
                elif code in {"r", "ra"}:
                    raises_pre.append((s, amt))
                    last_pre_aggressor = s
                    if len(raises_pre) == 1 and bb > 0 and amt > 0:
                        open_size_bb = round(amt / bb, 2)
            if len(active_seats) < 2:
                ended_by_fold = True
                fold_street = "Preflop"
            continue

        if st_key not in {"f", "t", "r"}:
            continue

        last_street = st_lbl
        if st_key == "f":
            flop_seen = True
            flop_seats = set(active_seats)
        elif st_key == "t":
            turn_seen = True
        elif st_key == "r":
            river_seen = True

        bet_occurred = False
        raised_after_bet = False
        first_bettor: int | None = None
        checked_seats_this_street: set[int] = set()
        pre_agg_checked_this_street = False
        # Track if this street is a c-bet / barrel opportunity
        if st_key == "f" and last_pre_aggressor in active_seats:
            cbet_opp = True
        elif st_key == "t" and cbet_done and last_pre_aggressor in active_seats:
            turn_barrel_opp = True
        elif st_key == "r" and turn_barrel_done and last_pre_aggressor in active_seats:
            river_barrel_opp = True

        for ev in events:
            s = int(ev.get("seat") or 0)
            code = str(ev.get("code") or "").lower()
            amt = float(ev.get("amount") or 0.0)
            pot_before = float(ev.get("pot_before") or 0.0)

            if code in {"x", "ch", "check"}:
                checked_seats_this_street.add(s)
                if s == last_pre_aggressor:
                    pre_agg_checked_this_street = True
            elif code in {"b", "ba", "ai"} and not bet_occurred:
                bet_occurred = True
                first_bettor = s
                bet_pct = round(amt / pot_before * 100.0, 1) if (pot_before > 0 and amt > 0) else None
                if bet_pct is not None:
                    bet_sizes_by_street[st_lbl].append(bet_pct)

                if st_key == "f":
                    if s == last_pre_aggressor:
                        cbet_done = True
                        cbet_size_pct = bet_pct
                    elif last_pre_aggressor in active_seats and not pre_agg_checked_this_street:
                        donk_bets.append("Flop")
                elif st_key == "t":
                    if s == last_pre_aggressor and cbet_done:
                        turn_barrel_done = True
                    elif last_pre_aggressor in active_seats and cbet_done and not pre_agg_checked_this_street:
                        donk_bets.append("Turn")
                elif st_key == "r":
                    if s == last_pre_aggressor and turn_barrel_done:
                        river_barrel_done = True
            elif code in {"r", "ra", "b", "ba", "ai"} and bet_occurred:
                # Raise facing a bet
                fold_vs_bet_by_street[st_lbl].append("raise")
                if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                    cbet_faced_raise += 1
                raised_after_bet = True
                if s in checked_seats_this_street:
                    check_raises.append(st_lbl)
            elif code in {"c", "ca"} and bet_occurred:
                fold_vs_bet_by_street[st_lbl].append("call")
                if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                    cbet_faced_call += 1
            elif code == "f":
                active_seats.discard(s)
                if bet_occurred:
                    fold_vs_bet_by_street[st_lbl].append("fold")
                    if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                        cbet_faced_fold += 1

        if not bet_occurred:
            checked_streets.append(st_lbl)
        if len(active_seats) < 2 and not ended_by_fold:
            ended_by_fold = True
            fold_street = st_lbl

    # Human-readable compact behavioral tags for weekly AI & UI
    if has_straddle:
        line_tags.append("Straddle")
    if has_limp:
        line_tags.append("翻前Limp")
    if has_cold_call:
        line_tags.append("翻前冷跟")
    if len(flop_seats) >= 3:
        line_tags.append(f"{len(flop_seats)}人多人池")
    if cbet_done and cbet_size_pct is not None:
        line_tags.append(f"Flop C-bet {round(cbet_size_pct)}%")
    elif cbet_opp and not cbet_done:
        line_tags.append("Flop放弃C-bet")
    for d_st in donk_bets:
        line_tags.append(f"{d_st}领打(Donk)")
    for xr_st in check_raises:
        line_tags.append(f"{xr_st}过牌加注")
    if len(checked_streets) >= 2:
        line_tags.append("多街过牌控池")
    if ended_by_fold and fold_street:
        line_tags.append(f"{fold_street}弃牌结束")
    else:
        line_tags.append(facts["showdown_short"])

    # Villain archetype tags observed in this hand
    archetype_hits: list[str] = []
    for vn in facts.get("villain_note_meaning") or []:
        m = str(vn.get("meaning") or "")
        if "偏紧/谨慎" in m:
            archetype_hits.append("偏紧/谨慎")
        if "跟注站" in m:
            archetype_hits.append("跟注站")
        if "情绪化/上头" in m:
            archetype_hits.append("情绪化/上头")
        if "松凶/高侵略" in m:
            archetype_hits.append("松凶/激进")
        if "娱乐玩家" in m:
            archetype_hits.append("娱乐/松鱼")
        if "常客玩家" in m:
            archetype_hits.append("常客(Reg)")

    return {
        "hid": hid,
        "date": date_str,
        "time": hand.get("time") or "",
        "tier": tier,
        "stakes": stakes_lbl,
        "pot": int(round(hand.get("pot") or 0)),
        "pot_bb": pot_bb,
        "eff_stack_bb": facts.get("effective_stack_bb"),
        "pot_type": facts.get("pot_type") or "",
        "pot_type_base": (facts.get("pot_type") or "").split("·")[0].strip(),
        "flop_players": len(flop_seats),
        "open_size_bb": open_size_bb,
        "has_limp": has_limp,
        "has_straddle": has_straddle,
        "has_cold_call": has_cold_call,
        "num_pre_raises": len(raises_pre),
        "flop_seen": flop_seen,
        "turn_seen": turn_seen,
        "river_seen": river_seen,
        "cbet_opp": cbet_opp,
        "cbet_done": cbet_done,
        "cbet_size_pct": cbet_size_pct,
        "cbet_faced": {
            "fold": cbet_faced_fold,
            "call": cbet_faced_call,
            "raise": cbet_faced_raise,
        },
        "turn_barrel_opp": turn_barrel_opp,
        "turn_barrel_done": turn_barrel_done,
        "river_barrel_opp": river_barrel_opp,
        "river_barrel_done": river_barrel_done,
        "donk_bets": donk_bets,
        "check_raises": check_raises,
        "bet_sizes_by_street": bet_sizes_by_street,
        "fold_vs_bet_by_street": fold_vs_bet_by_street,
        "checked_streets": checked_streets,
        "end_street": fold_street if ended_by_fold else last_street,
        "ended_by_fold": ended_by_fold,
        "showdown_short": facts.get("showdown_short") or "",
        "hero_label": facts.get("hero_label") or "",
        "hero_cards": facts.get("hero_cards_pretty") or [],
        "board": facts["board_texture_facts"]["final_board"]["cards"],
        "board_summary": facts["board_texture_facts"]["final_board"]["summary"],
        "hero_hand_cat": facts["hero_hand_category"]["category"],
        "archetype_hits": sorted(set(archetype_hits)),
        "line_tags": line_tags[:6],
        "day_page_href": f"poker_{tier}_{date_str}.html#hand-{hid}",
        "replayer_url": hand.get("url") or f"https://pokerbankrolltracker.net/replayer/{hid}",
    }


def _summarize_samples(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute exact quantitative player-pool statistics from a list of small-pot records."""
    n = len(samples)
    if n == 0:
        return {
            "sample_count": 0,
            "by_stakes": {},
            "preflop": {},
            "postflop": {},
            "endings": {},
            "archetypes": {},
        }

    by_stakes = dict(Counter(s["stakes"] for s in samples))
    pot_bbs = [float(s["pot_bb"]) for s in samples]
    open_sizes = [float(s["open_size_bb"]) for s in samples if s.get("open_size_bb") is not None]
    open_buckets = dict(Counter(_bucket_open_bb(x) for x in open_sizes))

    limp_n = sum(1 for s in samples if s.get("has_limp"))
    straddle_n = sum(1 for s in samples if s.get("has_straddle"))
    cold_call_n = sum(1 for s in samples if s.get("has_cold_call"))
    pot_type_counts = dict(Counter(s.get("pot_type_base") or "未知" for s in samples))

    flop_samples = [s for s in samples if s.get("flop_seen")]
    flop_n = len(flop_samples)
    multiway_n = sum(1 for s in flop_samples if int(s.get("flop_players") or 0) >= 3)
    hu_flop_n = sum(1 for s in flop_samples if int(s.get("flop_players") or 0) == 2)
    avg_flop_players = (
        round(sum(int(s.get("flop_players") or 0) for s in flop_samples) / flop_n, 2)
        if flop_n > 0
        else None
    )

    cbet_opp_n = sum(1 for s in samples if s.get("cbet_opp"))
    cbet_done_n = sum(1 for s in samples if s.get("cbet_done"))
    cbet_sizes = [float(s["cbet_size_pct"]) for s in samples if s.get("cbet_done") and s.get("cbet_size_pct") is not None]
    cbet_size_buckets = dict(Counter(_bucket_bet_pct(x) for x in cbet_sizes))

    cbet_f = sum(int((s.get("cbet_faced") or {}).get("fold", 0)) for s in samples)
    cbet_c = sum(int((s.get("cbet_faced") or {}).get("call", 0)) for s in samples)
    cbet_r = sum(int((s.get("cbet_faced") or {}).get("raise", 0)) for s in samples)
    cbet_resp_tot = cbet_f + cbet_c + cbet_r

    turn_b_opp = sum(1 for s in samples if s.get("turn_barrel_opp"))
    turn_b_done = sum(1 for s in samples if s.get("turn_barrel_done"))
    river_b_opp = sum(1 for s in samples if s.get("river_barrel_opp"))
    river_b_done = sum(1 for s in samples if s.get("river_barrel_done"))

    donk_n = sum(1 for s in flop_samples if s.get("donk_bets"))
    xr_n = sum(1 for s in flop_samples if s.get("check_raises"))
    xr_streets = dict(Counter(st for s in samples for st in (s.get("check_raises") or [])))
    checked_2plus_n = sum(1 for s in flop_samples if len(s.get("checked_streets") or []) >= 2)

    bet_sizing_by_street: dict[str, dict[str, Any]] = {}
    response_by_street: dict[str, dict[str, Any]] = {}
    for st_lbl in ("Flop", "Turn", "River"):
        vals = [float(v) for s in samples for v in ((s.get("bet_sizes_by_street") or {}).get(st_lbl) or [])]
        if vals:
            bet_sizing_by_street[st_lbl] = {
                "count": len(vals),
                "median_pct_pot": round(statistics.median(vals), 1),
                "mean_pct_pot": round(sum(vals) / len(vals), 1),
                "buckets": dict(Counter(_bucket_bet_pct(v) for v in vals)),
            }
        resps = [r for s in samples for r in ((s.get("fold_vs_bet_by_street") or {}).get(st_lbl) or [])]
        if resps:
            rc = Counter(resps)
            tot_r = len(resps)
            response_by_street[st_lbl] = {
                "decisions": tot_r,
                "fold_pct": _pct(rc["fold"], tot_r),
                "call_pct": _pct(rc["call"], tot_r),
                "raise_pct": _pct(rc["raise"], tot_r),
            }

    endings = Counter()
    for s in samples:
        if s.get("ended_by_fold"):
            endings[f"{s.get('end_street') or '未知'}弃牌结束"] += 1
        else:
            endings[s.get("showdown_short") or "摊牌"] += 1

    archetypes = dict(Counter(a for s in samples for a in (s.get("archetype_hits") or [])))

    return {
        "sample_count": n,
        "by_stakes": by_stakes,
        "avg_pot_bb": round(sum(pot_bbs) / n, 1),
        "median_pot_bb": round(statistics.median(pot_bbs), 1),
        "preflop": {
            "limp_hands": limp_n,
            "limp_rate_pct": _pct(limp_n, n),
            "straddle_hands": straddle_n,
            "cold_call_hands": cold_call_n,
            "cold_call_rate_pct": _pct(cold_call_n, n),
            "open_size_samples": len(open_sizes),
            "median_open_bb": round(statistics.median(open_sizes), 2) if open_sizes else None,
            "mean_open_bb": round(sum(open_sizes) / len(open_sizes), 2) if open_sizes else None,
            "open_size_buckets": open_buckets,
            "pot_type_counts": pot_type_counts,
        },
        "postflop": {
            "saw_flop_hands": flop_n,
            "hu_flop_hands": hu_flop_n,
            "multiway_flop_hands": multiway_n,
            "multiway_rate_pct": _pct(multiway_n, flop_n),
            "avg_flop_players": avg_flop_players,
            "cbet_opportunities": cbet_opp_n,
            "cbet_done": cbet_done_n,
            "cbet_rate_pct": _pct(cbet_done_n, cbet_opp_n),
            "cbet_median_pct_pot": round(statistics.median(cbet_sizes), 1) if cbet_sizes else None,
            "cbet_size_buckets": cbet_size_buckets,
            "vs_cbet_decisions": cbet_resp_tot,
            "fold_to_cbet_pct": _pct(cbet_f, cbet_resp_tot),
            "call_cbet_pct": _pct(cbet_c, cbet_resp_tot),
            "raise_cbet_pct": _pct(cbet_r, cbet_resp_tot),
            "turn_double_barrel_opp": turn_b_opp,
            "turn_double_barrel_done": turn_b_done,
            "turn_double_barrel_pct": _pct(turn_b_done, turn_b_opp),
            "river_triple_barrel_opp": river_b_opp,
            "river_triple_barrel_done": river_b_done,
            "river_triple_barrel_pct": _pct(river_b_done, river_b_opp),
            "donk_bet_hands": donk_n,
            "donk_bet_rate_pct": _pct(donk_n, flop_n),
            "check_raise_hands": xr_n,
            "check_raise_rate_pct": _pct(xr_n, flop_n),
            "check_raise_by_street": xr_streets,
            "checked_down_2plus_streets": checked_2plus_n,
            "checked_down_rate_pct": _pct(checked_2plus_n, flop_n),
            "bet_sizing_by_street": bet_sizing_by_street,
            "response_by_street": response_by_street,
        },
        "endings": dict(endings),
        "archetypes": archetypes,
    }


def analyze_day_small_pots(
    day_data: dict[str, Any],
    small_pot_max_bb: float = DEFAULT_SMALL_POT_MAX_BB,
) -> dict[str, Any]:
    """Extract and summarize all small-pot (<100BB) pool tendencies for a single day."""
    date_str = str(day_data.get("date") or "")
    hands_by_tier = day_data.get("hands") or {}
    player_db = load_player_db()

    samples: list[dict[str, Any]] = []
    for tier, stakes_lbl in (("50_100", "50/100"), ("100_200", "100/200")):
        for h in hands_by_tier.get(tier) or []:
            pot_bb = float(h.get("pot_bb") or 0.0)
            if 0 < pot_bb < small_pot_max_bb:
                samples.append(_extract_hand_behavior(h, date_str, tier, stakes_lbl, player_db))

    samples.sort(key=lambda s: (s["pot_bb"], s["hid"]), reverse=True)
    return {
        "date": date_str,
        "small_pot_max_bb": small_pot_max_bb,
        "generated_at": dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "metrics": _summarize_samples(samples),
        "samples": samples,
    }


def save_day_pool_stats(
    data_dir: Path,
    day_data: dict[str, Any],
    small_pot_max_bb: float = DEFAULT_SMALL_POT_MAX_BB,
) -> dict[str, Any]:
    stats = analyze_day_small_pots(day_data, small_pot_max_bb=small_pot_max_bb)
    out_path = data_dir / f"pool_stats_{stats['date']}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def aggregate_weekly_pool_stats(
    data_dir: Path,
    dates: list[str],
    small_pot_max_bb: float = DEFAULT_SMALL_POT_MAX_BB,
) -> dict[str, Any]:
    """Aggregate daily small-pot pool stats over the selected date window.

    Uses cached `data/pool_stats_<date>.json` when present (matching `small_pot_max_bb`),
    or computes on the fly from `data/hands_<date>.json` so historical dates always work.
    """
    all_samples: list[dict[str, Any]] = []
    dates_included: list[str] = []

    for date_str in dates:
        stats_path = data_dir / f"pool_stats_{date_str}.json"
        day_stats: dict[str, Any] | None = None
        if stats_path.exists():
            try:
                loaded = json.loads(stats_path.read_text(encoding="utf-8"))
                if abs(float(loaded.get("small_pot_max_bb") or 0) - small_pot_max_bb) < 1e-6:
                    day_stats = loaded
            except Exception:
                day_stats = None

        if day_stats is None:
            hands_path = data_dir / f"hands_{date_str}.json"
            if hands_path.exists():
                day_data = json.loads(hands_path.read_text(encoding="utf-8"))
                day_stats = analyze_day_small_pots(day_data, small_pot_max_bb=small_pot_max_bb)

        if day_stats:
            dates_included.append(date_str)
            all_samples.extend(day_stats.get("samples") or [])

    all_samples.sort(key=lambda s: (s.get("date", ""), float(s.get("pot_bb") or 0), int(s.get("hid") or 0)), reverse=True)
    return {
        "dates": dates_included,
        "small_pot_max_bb": small_pot_max_bb,
        "metrics": _summarize_samples(all_samples),
        "samples": all_samples,
    }
