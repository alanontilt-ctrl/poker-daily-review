"""Macro player-pool behavioral tendency extractor (separated by 50/100 vs 100/200).

Extracts compact, pure-statistics behavioral vectors from parsed hands (`Pot <= 1200BB`)
and aggregates them strictly at the player-pool level — NO individual hand analysis.
Supports full-year 2026 backfills (`data/pool_2026/month_2026-MM.json`) as well as
ongoing daily scrapes (`data/hands_YYYY-MM-DD.json`).
"""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any

from scripts.hand_facts import compute_hand_facts
from scripts.knowledge_loader import load_player_db

DEFAULT_MAX_POT_BB = 1200.0


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den * 100.0, 1)


def _bucket_bet_pct(pct_val: float) -> str:
    if pct_val < 40.0:
        return "<40%"
    if pct_val <= 75.0:
        return "40-75%"
    if pct_val <= 105.0:
        return "75-105%"
    return ">105%"


def _bucket_open_bb(open_bb: float) -> str:
    if open_bb < 2.5:
        return "<2.5bb"
    if open_bb <= 3.5:
        return "2.5-3.5bb"
    if open_bb <= 5.0:
        return "3.5-5bb"
    return ">5bb"


def _bucket_pot_bb(pot_bb: float) -> str:
    if pot_bb < 30.0:
        return "<30BB"
    if pot_bb < 60.0:
        return "30-60BB"
    if pot_bb < 100.0:
        return "60-100BB"
    if pot_bb < 300.0:
        return "100-300BB"
    return "300-1200BB"


def extract_pool_feature(
    hand: dict[str, Any],
    date_str: str,
    player_db: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract a minimal, compact behavioral feature dict for one hand (no hand text stored)."""
    bb = float(hand.get("bb") or 0.0)
    pot_bb = float(hand.get("pot_bb") or 0.0)
    facts = compute_hand_facts(hand, player_db=player_db)
    streets_raw = list(hand.get("streets") or [])
    players = list(hand.get("players") or [])

    has_limp = False
    has_straddle = False
    has_cold_call = False
    raises_pre: list[tuple[int, float]] = []
    last_pre_aggressor: int | None = None
    open_size_bb: float | None = None
    active_seats: set[int] = {p["seat"] for p in players}
    flop_seats: set[int] = set()

    flop_seen = False
    turn_seen = False
    river_seen = False
    cbet_opp = False
    cbet_done = False
    cbet_size_pct: float | None = None
    cbet_f = 0
    cbet_c = 0
    cbet_r = 0

    turn_b_opp = False
    turn_b_done = False
    river_b_opp = False
    river_b_done = False

    donk_streets: list[str] = []
    xr_streets: list[str] = []
    bet_sizes: dict[str, list[float]] = {"Flop": [], "Turn": [], "River": []}
    responses: dict[str, list[str]] = {"Flop": [], "Turn": [], "River": []}
    checked_streets: list[str] = []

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
        checked_seats: set[int] = set()
        pre_agg_checked = False

        if st_key == "f" and last_pre_aggressor in active_seats:
            cbet_opp = True
        elif st_key == "t" and cbet_done and last_pre_aggressor in active_seats:
            turn_b_opp = True
        elif st_key == "r" and turn_b_done and last_pre_aggressor in active_seats:
            river_b_opp = True

        for ev in events:
            s = int(ev.get("seat") or 0)
            code = str(ev.get("code") or "").lower()
            amt = float(ev.get("amount") or 0.0)
            pot_before = float(ev.get("pot_before") or 0.0)

            if code in {"x", "ch", "check"}:
                checked_seats.add(s)
                if s == last_pre_aggressor:
                    pre_agg_checked = True
            elif code in {"b", "ba", "ai"} and not bet_occurred:
                bet_occurred = True
                first_bettor = s
                bet_pct = round(amt / pot_before * 100.0, 1) if (pot_before > 0 and amt > 0) else None
                if bet_pct is not None and bet_pct <= 500.0:
                    bet_sizes[st_lbl].append(bet_pct)

                if st_key == "f":
                    if s == last_pre_aggressor:
                        cbet_done = True
                        cbet_size_pct = bet_pct
                    elif last_pre_aggressor in active_seats and not pre_agg_checked:
                        donk_streets.append("Flop")
                elif st_key == "t":
                    if s == last_pre_aggressor and cbet_done:
                        turn_b_done = True
                    elif last_pre_aggressor in active_seats and cbet_done and not pre_agg_checked:
                        donk_streets.append("Turn")
                elif st_key == "r":
                    if s == last_pre_aggressor and turn_b_done:
                        river_b_done = True
            elif code in {"r", "ra", "b", "ba", "ai"} and bet_occurred:
                responses[st_lbl].append("r")
                if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                    cbet_r += 1
                raised_after_bet = True
                if s in checked_seats:
                    xr_streets.append(st_lbl)
            elif code in {"c", "ca"} and bet_occurred:
                responses[st_lbl].append("c")
                if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                    cbet_c += 1
            elif code == "f":
                active_seats.discard(s)
                if bet_occurred:
                    responses[st_lbl].append("f")
                    if st_key == "f" and first_bettor == last_pre_aggressor and not raised_after_bet and s != first_bettor:
                        cbet_f += 1

        if not bet_occurred:
            checked_streets.append(st_lbl)
        if len(active_seats) < 2 and not ended_by_fold:
            ended_by_fold = True
            fold_street = st_lbl

    archetypes: list[str] = []
    for vn in facts.get("villain_note_meaning") or []:
        m = str(vn.get("meaning") or "")
        if "偏紧/谨慎" in m:
            archetypes.append("偏紧/谨慎")
        if "跟注站" in m:
            archetypes.append("跟注站")
        if "情绪化/上头" in m:
            archetypes.append("情绪化/上头")
        if "松凶/高侵略" in m:
            archetypes.append("松凶/激进")
        if "娱乐玩家" in m:
            archetypes.append("娱乐/松鱼")
        if "常客玩家" in m:
            archetypes.append("常客(Reg)")

    pot_type_base = (facts.get("pot_type") or "").split("·")[0].strip() or "未知"

    # Compact keys so full-year JSON stays tiny and fast to load
    return {
        "hid": int(hand["hid"]),
        "d": date_str,
        "m": date_str[:7],
        "tk": str(hand.get("stakes_key") or ""),
        "pbb": round(pot_bb, 1),
        "es": facts.get("effective_stack_bb"),
        "esb": facts.get("stack_depth_bucket") or "未知",
        "pt": pot_type_base,
        "fp": len(flop_seats),
        "op": open_size_bb,
        "lmp": 1 if has_limp else 0,
        "str": 1 if has_straddle else 0,
        "cc": 1 if has_cold_call else 0,
        "nr": len(raises_pre),
        "sf": 1 if flop_seen else 0,
        "st": 1 if turn_seen else 0,
        "sr": 1 if river_seen else 0,
        "co": 1 if cbet_opp else 0,
        "cd": 1 if cbet_done else 0,
        "cs": cbet_size_pct,
        "cf": [cbet_f, cbet_c, cbet_r],
        "tbo": 1 if turn_b_opp else 0,
        "tbd": 1 if turn_b_done else 0,
        "rbo": 1 if river_b_opp else 0,
        "rbd": 1 if river_b_done else 0,
        "dk": donk_streets,
        "xr": xr_streets,
        "bs": bet_sizes,
        "rs": responses,
        "ch": len(checked_streets),
        "ef": 1 if ended_by_fold else 0,
        "es_st": fold_street if ended_by_fold else last_street,
        "sd": facts.get("showdown_short") or "",
        "ar": sorted(set(archetypes)),
    }


def _summarize_subset(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute a complete set of macro player-pool statistics for a homogeneous stakes group."""
    n = len(features)
    if n == 0:
        return {"sample_count": 0}

    pot_bbs = [float(f["pbb"]) for f in features]
    eff_stacks = [float(f["es"]) for f in features if f.get("es") is not None]
    stack_buckets = dict(Counter(f.get("esb") or "未知" for f in features))
    pot_buckets = dict(Counter(_bucket_pot_bb(float(f["pbb"])) for f in features))
    monthly_counts = dict(sorted(Counter(f.get("m") or "" for f in features if f.get("m")).items()))

    open_sizes = [float(f["op"]) for f in features if f.get("op") is not None and 0 < float(f["op"]) <= 25.0]
    open_buckets = dict(Counter(_bucket_open_bb(x) for x in open_sizes))
    limp_n = sum(int(f.get("lmp") or 0) for f in features)
    straddle_n = sum(int(f.get("str") or 0) for f in features)
    cold_call_n = sum(int(f.get("cc") or 0) for f in features)
    has_3bet_n = sum(1 for f in features if int(f.get("nr") or 0) >= 2)
    has_4bet_n = sum(1 for f in features if int(f.get("nr") or 0) >= 3)
    pot_type_counts = dict(Counter(f.get("pt") or "未知" for f in features))

    flop_fs = [f for f in features if int(f.get("sf") or 0) == 1]
    flop_n = len(flop_fs)
    hu_n = sum(1 for f in flop_fs if int(f.get("fp") or 0) == 2)
    multiway_n = sum(1 for f in flop_fs if int(f.get("fp") or 0) >= 3)
    avg_fp = round(sum(int(f.get("fp") or 0) for f in flop_fs) / flop_n, 2) if flop_n > 0 else None

    cbet_opp_n = sum(int(f.get("co") or 0) for f in features)
    cbet_done_n = sum(int(f.get("cd") or 0) for f in features)
    cbet_sizes = [
        float(f["cs"])
        for f in features
        if int(f.get("cd") or 0) == 1 and f.get("cs") is not None and 0 < float(f["cs"]) <= 500.0
    ]
    cbet_buckets = dict(Counter(_bucket_bet_pct(x) for x in cbet_sizes))

    cbet_f = sum(int((f.get("cf") or [0, 0, 0])[0]) for f in features)
    cbet_c = sum(int((f.get("cf") or [0, 0, 0])[1]) for f in features)
    cbet_r = sum(int((f.get("cf") or [0, 0, 0])[2]) for f in features)
    cbet_resp_tot = cbet_f + cbet_c + cbet_r

    tbo = sum(int(f.get("tbo") or 0) for f in features)
    tbd = sum(int(f.get("tbd") or 0) for f in features)
    rbo = sum(int(f.get("rbo") or 0) for f in features)
    rbd = sum(int(f.get("rbd") or 0) for f in features)

    donk_n = sum(1 for f in flop_fs if f.get("dk"))
    donk_by_st = dict(Counter(st for f in features for st in (f.get("dk") or [])))
    xr_n = sum(1 for f in flop_fs if f.get("xr"))
    xr_by_st = dict(Counter(st for f in features for st in (f.get("xr") or [])))
    checked_2plus = sum(1 for f in flop_fs if int(f.get("ch") or 0) >= 2)

    bet_sizing_by_street: dict[str, dict[str, Any]] = {}
    response_by_street: dict[str, dict[str, Any]] = {}
    for st_lbl in ("Flop", "Turn", "River"):
        vals = [
            float(v)
            for f in features
            for v in ((f.get("bs") or {}).get(st_lbl) or [])
            if 0 < float(v) <= 500.0
        ]
        if vals:
            bet_sizing_by_street[st_lbl] = {
                "count": len(vals),
                "median_pct_pot": round(statistics.median(vals), 1),
                "mean_pct_pot": round(sum(vals) / len(vals), 1),
                "buckets": dict(Counter(_bucket_bet_pct(v) for v in vals)),
            }
        resps = [r for f in features for r in ((f.get("rs") or {}).get(st_lbl) or [])]
        if resps:
            rc = Counter(resps)
            tot_r = len(resps)
            response_by_street[st_lbl] = {
                "decisions": tot_r,
                "fold_pct": _pct(rc["f"], tot_r),
                "call_pct": _pct(rc["c"], tot_r),
                "raise_pct": _pct(rc["r"], tot_r),
            }

    endings = Counter()
    for f in features:
        if int(f.get("ef") or 0) == 1:
            endings[f"{f.get('es_st') or '未知'}弃牌结束"] += 1
        else:
            endings[f.get("sd") or "摊牌"] += 1

    archetypes = dict(Counter(a for f in features for a in (f.get("ar") or [])))

    return {
        "sample_count": n,
        "avg_pot_bb": round(sum(pot_bbs) / n, 1),
        "median_pot_bb": round(statistics.median(pot_bbs), 1),
        "max_pot_bb": round(max(pot_bbs), 1),
        "avg_eff_stack_bb": round(sum(eff_stacks) / len(eff_stacks), 1) if eff_stacks else None,
        "median_eff_stack_bb": round(statistics.median(eff_stacks), 1) if eff_stacks else None,
        "stack_depth_buckets": stack_buckets,
        "pot_size_buckets": pot_buckets,
        "monthly_counts": monthly_counts,
        "preflop": {
            "limp_hands": limp_n,
            "limp_rate_pct": _pct(limp_n, n),
            "straddle_hands": straddle_n,
            "straddle_rate_pct": _pct(straddle_n, n),
            "cold_call_hands": cold_call_n,
            "cold_call_rate_pct": _pct(cold_call_n, n),
            "three_bet_pot_rate_pct": _pct(has_3bet_n, n),
            "four_bet_plus_rate_pct": _pct(has_4bet_n, n),
            "open_size_samples": len(open_sizes),
            "median_open_bb": round(statistics.median(open_sizes), 2) if open_sizes else None,
            "mean_open_bb": round(sum(open_sizes) / len(open_sizes), 2) if open_sizes else None,
            "open_size_buckets": open_buckets,
            "pot_type_counts": pot_type_counts,
        },
        "postflop": {
            "saw_flop_hands": flop_n,
            "saw_flop_rate_pct": _pct(flop_n, n),
            "hu_flop_hands": hu_n,
            "multiway_flop_hands": multiway_n,
            "multiway_rate_pct": _pct(multiway_n, flop_n),
            "avg_flop_players": avg_fp,
            "cbet_opportunities": cbet_opp_n,
            "cbet_done": cbet_done_n,
            "cbet_rate_pct": _pct(cbet_done_n, cbet_opp_n),
            "cbet_median_pct_pot": round(statistics.median(cbet_sizes), 1) if cbet_sizes else None,
            "cbet_mean_pct_pot": round(sum(cbet_sizes) / len(cbet_sizes), 1) if cbet_sizes else None,
            "cbet_size_buckets": cbet_buckets,
            "vs_cbet_decisions": cbet_resp_tot,
            "fold_to_cbet_pct": _pct(cbet_f, cbet_resp_tot),
            "call_cbet_pct": _pct(cbet_c, cbet_resp_tot),
            "raise_cbet_pct": _pct(cbet_r, cbet_resp_tot),
            "turn_double_barrel_opp": tbo,
            "turn_double_barrel_done": tbd,
            "turn_double_barrel_pct": _pct(tbd, tbo),
            "river_triple_barrel_opp": rbo,
            "river_triple_barrel_done": rbd,
            "river_triple_barrel_pct": _pct(rbd, rbo),
            "donk_bet_hands": donk_n,
            "donk_bet_rate_pct": _pct(donk_n, flop_n),
            "donk_by_street": donk_by_st,
            "check_raise_hands": xr_n,
            "check_raise_rate_pct": _pct(xr_n, flop_n),
            "check_raise_by_street": xr_by_st,
            "checked_down_2plus_streets": checked_2plus,
            "checked_down_rate_pct": _pct(checked_2plus, flop_n),
            "bet_sizing_by_street": bet_sizing_by_street,
            "response_by_street": response_by_street,
        },
        "endings": dict(endings),
        "archetypes": archetypes,
    }


def summarize_stake_pool(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize a stake level with overall macro stats + small-pot (<100BB) vs big-pot (100-1200BB) split."""
    overall = _summarize_subset(features)
    small = _summarize_subset([f for f in features if float(f.get("pbb") or 0) < 100.0])
    big = _summarize_subset([f for f in features if 100.0 <= float(f.get("pbb") or 0) <= DEFAULT_MAX_POT_BB])
    return {
        "overall": overall,
        "small_pots_under_100bb": small,
        "big_pots_100_to_1200bb": big,
    }


def extract_features_from_day_data(
    day_data: dict[str, Any],
    max_pot_bb: float = DEFAULT_MAX_POT_BB,
) -> dict[str, list[dict[str, Any]]]:
    """Extract pool feature lists for 50/100 and 100/200 from a daily `hands_YYYY-MM-DD.json` dict."""
    date_str = str(day_data.get("date") or "")
    hands_by_tier = day_data.get("hands") or {}
    player_db = load_player_db()
    out: dict[str, list[dict[str, Any]]] = {"50_100": [], "100_200": []}
    for tier in ("50_100", "100_200"):
        for h in hands_by_tier.get(tier) or []:
            gt = str(h.get("game_type") or "").lower()
            if "tournament" in gt or "omaha" in gt or "plo" in gt:
                continue
            pbb = float(h.get("pot_bb") or 0.0)
            if 0 < pbb <= max_pot_bb:
                out[tier].append(extract_pool_feature(h, date_str, player_db=player_db))
    return out
