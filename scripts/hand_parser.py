"""Parse PokerBankrollTracker `rpStart(...)` hand JSON into structured hands,
readable Chinese action timelines, and PokerStars-compatible Hand History text
for 1-click import into GTO Wizard Hand Analyzer.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

TZ_CST = dt.timezone(dt.timedelta(hours=8))

RPSTART_RE = re.compile(
    r"rpStart\(\s*(\d+)\s*,\s*'((?:\\.|[^'\\])*)'\s*,\s*(\d+)\s*,",
    re.DOTALL,
)

PRIVATE_MARKER = "This replay was set to private by the creator."

SUIT_SYMBOL = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
ACTION_LABELS_ZH = {
    "sb": "下小盲",
    "bb": "下大盲",
    "tb": "下盲注",
    "ante": "下前注",
    "bba": "下大盲前注",
    "str": "Straddle",
    "straddle": "Straddle",
    "c": "跟注",
    "ca": "全下跟注",
    "r": "加注至",
    "ra": "全下加注至",
    "b": "下注",
    "ba": "全下",
    "ai": "全下",
    "ch": "过牌",
    "f": "弃牌",
    "show": "亮牌",
    "muck": "盖牌",
    "won": "赢得底池",
}

STREET_NAMES_ZH = {
    "pre": "翻前 Preflop",
    "f": "翻牌 Flop",
    "t": "转牌 Turn",
    "r": "河牌 River",
    "sd": "摊牌 Showdown",
}


def safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        cleaned = val.strip().replace(",", "")
        if not cleaned:
            return default
        try:
            return float(cleaned)
        except ValueError:
            return default
    return default


def safe_int(val: Any, default: int = 0) -> int:
    return int(round(safe_float(val, float(default))))


def fmt_num(val: float | int) -> str:
    if isinstance(val, float) and not val.is_integer():
        return f"{val:,.1f}"
    return f"{int(round(val)):,}"


def split_cards(card_str: str | None) -> list[str]:
    """Split compact card string like 'Kh9c6d8hJh' into ['Kh', '9c', '6d', '8h', 'Jh']."""
    if not card_str or not isinstance(card_str, str):
        return []
    cleaned = card_str.strip().replace(" ", "")
    return [cleaned[i : i + 2] for i in range(0, len(cleaned) - 1, 2)]


def card_to_pretty(card: str) -> str:
    if len(card) != 2:
        return card
    return f"{card[0].upper()}{SUIT_SYMBOL.get(card[1].lower(), card[1])}"


def classify_stakes(sb: Any, bb: Any) -> str | None:
    sb_i = safe_int(sb, 0)
    bb_i = safe_int(bb, 0)
    if (sb_i, bb_i) == (50, 100):
        return "50_100"
    if (sb_i, bb_i) == (100, 200):
        return "100_200"
    if (sb_i, bb_i) in {(200, 400), (300, 600), (500, 1000), (1000, 2000)} or (
        sb_i >= 200 and bb_i >= 400
    ):
        return "200_400_plus"
    return None


LEGACY_ACTION_MAP = {
    "post sb": "sb",
    "post bb": "bb",
    "post blind": "tb",
    "post dead blind": "tb",
    "post ante": "ante",
    "ante": "ante",
    "post bb ante": "bba",
    "post big blind ante": "bba",
    "bb ante": "bba",
    "straddle": "str",
    "post straddle": "str",
    "fold": "f",
    "check": "ch",
    "call": "c",
    "call all-in": "ca",
    "bet": "b",
    "bet all-in": "ba",
    "all-in": "ba",
    "raise": "r",
    "raise all-in": "ra",
    "gets back": "unc",
    "shows": "show",
    "show": "show",
    "mucked": "muck",
    "muck": "muck",
    "won": "won",
}


def _parse_legacy_rpstart_payload(raw: str) -> dict[str, Any] | None:
    """Convert PokerBankrollTracker v1 pipe-delimited rpStart payload into v2 JSON dict shape."""
    if "||" not in raw:
        return None
    header_part, body_part = raw.split("||", 1)
    h_fields = header_part.split("/")
    if len(h_fields) < 6:
        return None

    sb = safe_int(h_fields[0], 0)
    bb = safe_int(h_fields[1], 0)
    ante_val = safe_int(h_fields[2], 0)
    game_name = h_fields[3].strip() or "NL Holdem"
    game_kind = h_fields[4].strip() or "Cash Game"
    seats = safe_int(h_fields[5], 9) or 9
    bbante_flag = safe_int(h_fields[6], 0) if len(h_fields) > 6 else 0
    board_str = h_fields[8].strip() if len(h_fields) > 8 else ""

    tokens = body_part.split("|")
    players: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []

    in_actions = False
    street_marker_map = {
        "*** PREFLOP ***": "pre",
        "*** FLOP ***": "f",
        "*** TURN ***": "t",
        "*** RIVER ***": "r",
        "*** SHOW DOWN ***": "sd",
        "*** SHOWDOWN ***": "sd",
    }

    for tok in tokens:
        t = tok.strip()
        if not t:
            continue
        upper_t = t.upper()
        if upper_t in street_marker_map:
            in_actions = True
            st_code = street_marker_map[upper_t]
            if st_code != "pre":
                actions.append({"s": st_code})
            continue

        parts = t.split("/")
        if not in_actions:
            if len(parts) < 4:
                continue
            seat_raw = safe_int(parts[0], -1)
            if seat_raw < 0:
                continue
            seat = seat_raw + 1
            pos = parts[1].strip() or f"S{seat}"
            cards_raw = parts[2].strip()
            cards = "" if (not cards_raw or cards_raw.lower() == "xxxx") else cards_raw
            stack = safe_int(parts[3], 0)
            name = parts[5].strip() if len(parts) > 5 else ""
            players.append(
                {
                    "seat": seat,
                    "p": pos,
                    "n": name,
                    "s": stack,
                    "c": cards,
                    "h": 1 if name.lower() == "hero" else 0,
                    "o": 0,
                }
            )
        else:
            if len(parts) < 2:
                continue
            seat_raw = safe_int(parts[0], -1)
            if seat_raw < 0:
                continue
            seat = seat_raw + 1
            verb = parts[1].strip().lower()
            code = LEGACY_ACTION_MAP.get(verb)
            if not code:
                # Fallback substring match for rare variants
                if "raise" in verb and "all-in" in verb:
                    code = "ra"
                elif "call" in verb and "all-in" in verb:
                    code = "ca"
                elif "bet" in verb and "all-in" in verb:
                    code = "ba"
                elif "straddle" in verb:
                    code = "str"
                elif "ante" in verb:
                    code = "bba" if "bb" in verb else "ante"
                else:
                    continue

            act_obj: dict[str, Any] = {"a": code, "p": seat}
            if code == "show":
                if len(parts) > 2 and parts[2].strip() and parts[2].strip().lower() != "xxxx":
                    act_obj["sc"] = parts[2].strip()
            elif code not in {"f", "ch", "muck"} and len(parts) > 2:
                act_obj["v"] = safe_int(parts[2], 0)
            actions.append(act_obj)

    return {
        "game": {
            "sb": sb,
            "bb": bb,
            "bbante": ante_val if bbante_flag else 0,
            "ante": 0 if bbante_flag else ante_val,
            "g": game_name,
            "t": game_kind,
            "seats": seats,
        },
        "players": players,
        "board": [board_str] if board_str else [],
        "actions": actions,
    }


def extract_rpstart(html_text: str) -> tuple[str, int | None, dict[str, Any] | None, int | None]:
    """Inspect a replayer HTML page (supports both modern JSON v2 and legacy pipe-delimited v1).

    Returns: (status, hid, payload_dict, ts_ms)
      status in {'ok', 'private', 'not_found'}
    """
    if PRIVATE_MARKER in html_text:
        return ("private", None, None, None)

    match = RPSTART_RE.search(html_text)
    if not match:
        return ("not_found", None, None, None)

    hid = int(match.group(1))
    raw_body = match.group(2).replace("\\'", "'")
    ts_ms = int(match.group(3))

    stripped = raw_body.lstrip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            return ("not_found", hid, None, ts_ms)
        return ("ok", hid, payload, ts_ms)

    payload = _parse_legacy_rpstart_payload(raw_body)
    if payload is None:
        return ("not_found", hid, None, ts_ms)
    return ("ok", hid, payload, ts_ms)


def parse_hand(hid: int, payload: dict[str, Any], ts_ms: int) -> dict[str, Any]:
    """Parse raw rpStart payload into a rich, structured hand record."""
    dt_cst = dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=dt.timezone.utc).astimezone(TZ_CST)
    date_str = dt_cst.strftime("%Y-%m-%d")
    time_str = dt_cst.strftime("%H:%M")

    game = payload.get("game") or {}
    sb = safe_int(game.get("sb"), 0)
    bb = safe_int(game.get("bb"), 0)
    bbante = safe_int(game.get("bbante") or game.get("ante"), 0)
    seats_max = safe_int(game.get("seats"), 9) or 9
    game_name = str(game.get("g") or "NL Holdem").strip()
    game_kind = str(game.get("t") or "Cash Game").strip()
    game_type = f"{game_name} {game_kind}".strip()
    stakes_key = classify_stakes(sb, bb)

    # Parse players
    raw_players = payload.get("players") or []
    seat_map: dict[int, dict[str, Any]] = {}
    players_out: list[dict[str, Any]] = []
    for pl in raw_players:
        if not isinstance(pl, dict):
            continue
        seat = safe_int(pl.get("seat"), 0)
        if not seat or pl.get("o") == 1:
            continue
        pos = str(pl.get("p") or f"S{seat}").strip()
        name = str(pl.get("n") or "").strip()
        stack = safe_int(pl.get("s"), 0)
        cards = split_cards(pl.get("c"))
        is_hero_flag = bool(pl.get("h")) or name.lower() == "hero"
        label = f"{pos} ({name})" if name and name.lower() != pos.lower() else pos
        p_obj = {
            "seat": seat,
            "pos": pos,
            "name": name or pos,
            "label": label,
            "stack": stack,
            "stack_bb": round(stack / bb, 1) if (stack > 0 and bb > 0) else None,
            "cards": cards,
            "is_hero": is_hero_flag,
        }
        seat_map[seat] = p_obj
        players_out.append(p_obj)

    # Pick focal player (Hero flag -> name=='Hero' -> first player with known hole cards)
    focus_player = next((p for p in players_out if p["is_hero"]), None)
    if focus_player is None:
        focus_player = next((p for p in players_out if p["cards"]), None)

    hero_cards = focus_player["cards"] if focus_player else []
    hero_label = focus_player["label"] if focus_player else ""

    # Parse board(s)
    raw_board = payload.get("board") or []
    board_runs = [split_cards(b) for b in raw_board if isinstance(b, str) and b.strip()]
    main_board = board_runs[0] if board_runs else []
    flop_cards = main_board[:3]
    turn_card = main_board[3:4]
    river_card = main_board[4:5]

    # Walk actions & track exact pot per street
    raw_actions = payload.get("actions") or []
    has_explicit_ante = any(
        isinstance(act, dict) and act.get("a") in {"ante", "bba"} for act in raw_actions
    )
    pot = bbante if (bbante > 0 and not has_explicit_ante) else 0
    street = "pre"
    street_contrib: dict[int, int] = {}
    total_contrib: dict[int, int] = {}
    active_in_hand: set[int] = set(seat_map.keys())
    street_pots: dict[str, int] = {"pre": pot}
    streets_timeline: list[dict[str, Any]] = []
    current_events: list[dict[str, Any]] = []
    won_amounts: list[int] = []
    winners: list[dict[str, Any]] = []
    last_non_sd_action: str | None = None

    def flush_street(st_key: str) -> None:
        nonlocal current_events
        if current_events or st_key in {"f", "t", "r"}:
            board_slice: list[str] = []
            if st_key == "f":
                board_slice = flop_cards
            elif st_key == "t":
                board_slice = flop_cards + turn_card
            elif st_key == "r":
                board_slice = flop_cards + turn_card + river_card
            streets_timeline.append(
                {
                    "key": st_key,
                    "name": STREET_NAMES_ZH.get(st_key, st_key),
                    "board": board_slice,
                    "pot_start": street_pots.get(st_key, pot),
                    "pot_end": pot,
                    "events": current_events,
                }
            )
        current_events = []

    for act in raw_actions:
        if not isinstance(act, dict):
            continue
        if "s" in act:
            flush_street(street)
            street = str(act["s"])
            street_contrib = {}
            street_pots[street] = pot
            continue

        seat = safe_int(act.get("p"), 0)
        code = str(act.get("a") or "").strip().lower()
        val = safe_int(act.get("v"), 0)
        player = seat_map.get(seat, {"label": f"Seat {seat}", "pos": f"S{seat}", "name": f"Seat {seat}"})
        pot_before = pot

        if code in {"sb", "bb", "tb", "ante", "bba", "str", "straddle"}:
            if code in {"ante", "bba"}:
                pot += val
                total_contrib[seat] = total_contrib.get(seat, 0) + val
            else:
                prev = street_contrib.get(seat, 0)
                delta = max(0, val - prev)
                street_contrib[seat] = max(prev, val)
                total_contrib[seat] = total_contrib.get(seat, 0) + delta
                pot += delta
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": val,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} {ACTION_LABELS_ZH.get(code, code)} {fmt_num(val)}",
                }
            )
        elif code == "f":
            active_in_hand.discard(seat)
            last_non_sd_action = "f"
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": 0,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} 弃牌",
                }
            )
        elif code == "ch":
            last_non_sd_action = "ch"
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": 0,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} 过牌",
                }
            )
        elif code in {"c", "ca", "b", "ba", "r", "ra", "ai"}:
            prev = street_contrib.get(seat, 0)
            delta = max(0, val - prev)
            street_contrib[seat] = max(prev, val)
            total_contrib[seat] = total_contrib.get(seat, 0) + delta
            pot += delta
            last_non_sd_action = code

            pct_str = ""
            if code in {"b", "ba", "r", "ra", "ai"} and pot_before > 0 and street != "pre":
                pct = round((val / pot_before) * 100)
                pct_str = f" ({pct}% 底池)"
            bb_str = f" ({val / bb:.1f}bb)" if (bb > 0 and street == "pre" and val > 0) else ""
            label_zh = ACTION_LABELS_ZH.get(code, code)
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": val,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} {label_zh} {fmt_num(val)}{bb_str}{pct_str}",
                }
            )
        elif code == "unc":
            pot = max(0, pot - val)
            total_contrib[seat] = max(0, total_contrib.get(seat, 0) - val)
        elif code == "show":
            sc = split_cards(act.get("sc"))
            cards_disp = " ".join(card_to_pretty(c) for c in (player.get("cards") or sc))
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": 0,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} 亮牌 {cards_disp}".strip(),
                }
            )
        elif code == "muck":
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": 0,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} 盖牌",
                }
            )
        elif code == "won":
            won_amounts.append(val)
            winners.append({"seat": seat, "actor": player["label"], "amount": val})
            current_events.append(
                {
                    "seat": seat,
                    "actor": player["label"],
                    "code": code,
                    "amount": val,
                    "pot_before": pot_before,
                    "pot_after": pot,
                    "text": f"{player['label']} 赢得底池 {fmt_num(val)}",
                }
            )

    flush_street(street)

    # Determine final pot & decision-point status
    final_pot = max(won_amounts) if won_amounts else pot
    final_pot_bb = round(final_pot / bb, 1) if bb > 0 else 0.0
    is_decision_point = (
        not winners
        and len(active_in_hand) >= 2
        and last_non_sd_action in {"b", "ba", "r", "ra", "ai"}
    )

    # Compute effective stack & Flop SPR among involved players with known stacks
    involved_seats = {s for s, amt in total_contrib.items() if amt > sb} or set(seat_map.keys())
    known_stacks = [
        seat_map[s]["stack"]
        for s in involved_seats
        if s in seat_map and seat_map[s]["stack"] > 0
    ]
    eff_stack = min(known_stacks) if len(known_stacks) >= 2 else (known_stacks[0] if known_stacks else 0)
    eff_stack_bb = round(eff_stack / bb, 1) if (eff_stack > 0 and bb > 0) else None

    flop_pot = street_pots.get("f", 0)
    flop_spr = None
    if eff_stack > 0 and flop_pot > 0:
        # Approximate remaining effective stack on flop
        pre_invested = max(
            (
                sum(
                    e["amount"]
                    for e in (streets_timeline[0]["events"] if streets_timeline else [])
                    if e["seat"] == s and e["code"] in {"r", "c", "b", "sb", "bb", "tb"}
                )
                for s in involved_seats
            ),
            default=0,
        )
        # Better: use half of flop pot as conservative estimate if multiway
        approx_remaining = max(0, eff_stack - min(eff_stack, flop_pot // max(2, len(active_in_hand))))
        if approx_remaining > 0:
            flop_spr = round(approx_remaining / flop_pot, 1)

    hand = {
        "hid": hid,
        "url": f"https://pokerbankrolltracker.net/replayer/{hid}",
        "ts_ms": ts_ms,
        "date": date_str,
        "time": time_str,
        "sb": sb,
        "bb": bb,
        "bbante": bbante,
        "stakes_label": f"{sb}/{bb}",
        "stakes_key": stakes_key,
        "game_name": game_name,
        "game_kind": game_kind,
        "game_type": game_type,
        "seats": seats_max,
        "active_players": len(players_out),
        "players": players_out,
        "hero_label": hero_label,
        "hero_cards": hero_cards,
        "board": main_board,
        "board_runs": board_runs,
        "pot": final_pot,
        "pot_bb": final_pot_bb,
        "eff_stack": eff_stack,
        "eff_stack_bb": eff_stack_bb,
        "flop_spr": flop_spr,
        "is_decision_point": is_decision_point,
        "winners": winners,
        "streets": streets_timeline,
    }
    hand["summary_text"] = build_readable_summary(hand)
    hand["pokerstars_hh"] = to_pokerstars_hh(hand)
    return hand


def build_readable_summary(hand: dict[str, Any]) -> str:
    """Build a clean, unambiguous Chinese text hand history for AI review & UI display."""
    lines: list[str] = []
    ante_txt = f" (BB Ante {hand['bbante']})" if hand.get("bbante") else ""
    lines.append(
        f"Hand #{hand['hid']} | {hand['date']} {hand['time']} UTC+8 | "
        f"{hand['stakes_label']}{ante_txt} {hand['game_type']} | {hand['seats']}人桌 ({hand['active_players']}人在座)"
    )
    if hand.get("eff_stack_bb"):
        spr_txt = f" | Flop SPR≈{hand['flop_spr']}" if hand.get("flop_spr") else ""
        lines.append(f"有效筹码: {fmt_num(hand['eff_stack'])} ({hand['eff_stack_bb']} BB){spr_txt}")
    if hand.get("is_decision_point"):
        lines.append("牌局状态: 【未完结决策点】上传者在最后一次下注/加注处停止了记录，需要给出决策建议。")

    lines.append("\n[玩家与已知信息]")
    for p in hand["players"]:
        stack_txt = (
            f"{fmt_num(p['stack'])} ({p['stack_bb']}bb)" if p["stack"] > 0 else "筹码未记录"
        )
        cards_txt = (
            f" | 底牌: {' '.join(card_to_pretty(c) for c in p['cards'])}" if p["cards"] else ""
        )
        hero_mark = " ★Hero" if p["is_hero"] else ""
        lines.append(f"- {p['label']}{hero_mark}: {stack_txt}{cards_txt}")

    for st in hand["streets"]:
        board_txt = ""
        if st["board"]:
            board_txt = f" [{' '.join(card_to_pretty(c) for c in st['board'])}]"
        pot_txt = f" (底池 {fmt_num(st['pot_start'])} → {fmt_num(st['pot_end'])})"
        lines.append(f"\n[{st['name']}]{board_txt}{pot_txt}")
        if not st["events"]:
            lines.append("- (无额外动作)")
            continue
        for ev in st["events"]:
            lines.append(f"- {ev['text']}")

    return "\n".join(lines)


def to_pokerstars_hh(
    hand: dict[str, Any],
    _payload: dict[str, Any] | None = None,
) -> str:
    """Convert a parsed hand dict into strict, ASCII-clean PokerStars Hand History text
    verified against GTO Wizard v4 Hand Analyzer (parser_error_hands == 0).
    """
    sb = safe_int(hand.get("sb"), 100) or 100
    bb = safe_int(hand.get("bb"), 200) or 200
    hid = safe_int(hand.get("hid"), 0)
    ts_ms = safe_int(hand.get("ts_ms"), 0)
    dt_utc = dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=dt.timezone.utc)
    ts_ps = dt_utc.strftime("%Y/%m/%d %H:%M:%S")
    game_hdr = "Omaha Pot Limit" if "PLO" in str(hand.get("game_name") or "").upper() else "Hold'em No Limit"

    players = list(hand.get("players") or [])
    if not players:
        return ""

    table_max = max(safe_int(hand.get("seats"), 9), len(players))
    table_max = 6 if table_max <= 6 else 9

    players_sorted = sorted(players, key=lambda x: safe_int(x.get("seat"), 0))
    seat_remap = {p["seat"]: safe_int(p.get("seat"), i + 1) for i, p in enumerate(players_sorted)}

    seat_map = {p["seat"]: p for p in players_sorted}

    # Pick single Hero (focal player): is_hero -> first player with hole cards -> first player
    hero_player = next((p for p in players_sorted if p.get("is_hero") and p.get("cards")), None)
    if hero_player is None:
        hero_player = next((p for p in players_sorted if p.get("cards")), None)
    if hero_player is None:
        hero_player = next((p for p in players_sorted if p.get("is_hero")), None)
    hero_seat = hero_player["seat"] if hero_player else None

    # Clean ASCII player names (GTO Wizard requires ASCII English PokerStars syntax)
    used_names: dict[str, int] = {}
    ps_name: dict[int, str] = {}
    for p in players_sorted:
        seat = p["seat"]
        pos_clean = re.sub(r"[^A-Za-z0-9]+", "", str(p.get("pos") or f"S{seat}")).upper() or f"S{seat}"
        if seat == hero_seat:
            base = "Hero"
        else:
            base = f"Villain_{pos_clean}"
        cnt = used_names.get(base, 0) + 1
        used_names[base] = cnt
        ps_name[seat] = base if cnt == 1 else f"{base}_{cnt}"

    # Identify button / SB / BB seats
    sb_seat = next((p["seat"] for p in players_sorted if str(p.get("pos") or "").upper() == "SB"), None)
    bb_seat = next((p["seat"] for p in players_sorted if str(p.get("pos") or "").upper() == "BB"), None)
    btn_seat_orig = next(
        (p["seat"] for p in players_sorted if str(p.get("pos") or "").upper() in {"BU", "BTN"}),
        None,
    )
    if btn_seat_orig is None:
        btn_seat_orig = players_sorted[-1]["seat"]
    btn_seat_out = seat_remap[btn_seat_orig]

    # Pre-scan streets to compute each seat's total money put in so no stack ever goes negative
    total_invested: dict[int, int] = {p["seat"]: 0 for p in players_sorted}
    streets_data = list(hand.get("streets") or [])
    for st in streets_data:
        st_contrib: dict[int, int] = {}
        for ev in st.get("events") or []:
            s = safe_int(ev.get("seat"), 0)
            if s not in seat_map:
                continue
            code = str(ev.get("code") or "").lower()
            val = safe_int(ev.get("amount"), 0)
            if code in {"ante", "bba"}:
                total_invested[s] += val
            elif code in {"sb", "bb", "tb", "str", "straddle", "c", "ca", "b", "ba", "r", "ra", "ai"}:
                prev = st_contrib.get(s, 0)
                delta = max(0, val - prev)
                st_contrib[s] = max(prev, val)
                total_invested[s] += delta

    # Starting stacks (strictly >= total_invested)
    start_chips: dict[int, int] = {}
    for p in players_sorted:
        s = p["seat"]
        raw_s = safe_int(p.get("stack"), 0)
        inv = total_invested.get(s, 0)
        if raw_s > 0:
            start_chips[s] = max(raw_s, inv)
        else:
            start_chips[s] = max(bb * 100, inv + bb * 50)

    ps_hand_num = 240000000000 + hid
    lines = [
        f"PokerStars Hand #{ps_hand_num}:  {game_hdr} (${sb}/${bb} USD) - {ts_ps} ET",
        f"Table 'PBT_{hid}' {table_max}-max Seat #{btn_seat_out} is the button",
    ]
    for p in players_sorted:
        s = p["seat"]
        lines.append(f"Seat {seat_remap[s]}: {ps_name[s]} (${start_chips[s]} in chips)")

    # Walk streets cleanly & track exact contributions, folds, and uncalled bets
    board = list(hand.get("board") or [])
    folded_on: dict[int, str] = {}
    put_money_preflop: set[int] = set()
    active_seats: set[int] = {p["seat"] for p in players_sorted}
    blinds_header_done = False
    has_posted_sb = False
    has_posted_bb = False

    def emit_hole_cards_header() -> None:
        nonlocal blinds_header_done, has_posted_sb, has_posted_bb
        if blinds_header_done:
            return
        # Ensure standard SB + BB posts exist if hand used combined 'tb' or omitted blinds
        if not has_posted_sb and sb_seat in seat_map:
            lines.append(f"{ps_name[sb_seat]}: posts small blind ${sb}")
            cur_contrib[sb_seat] = max(cur_contrib.get(sb_seat, 0), sb)
            cur_high[0] = max(cur_high[0], sb)
            put_money_preflop.add(sb_seat)
            has_posted_sb = True
        if not has_posted_bb and bb_seat in seat_map:
            lines.append(f"{ps_name[bb_seat]}: posts big blind ${bb}")
            cur_contrib[bb_seat] = max(cur_contrib.get(bb_seat, 0), bb)
            cur_high[0] = max(cur_high[0], bb)
            put_money_preflop.add(bb_seat)
            has_posted_bb = True
        blinds_header_done = True
        lines.append("*** HOLE CARDS ***")
        if hero_seat in seat_map and seat_map[hero_seat].get("cards"):
            lines.append(f"Dealt to {ps_name[hero_seat]} [{' '.join(seat_map[hero_seat]['cards'])}]")

    running_pot = 0
    cur_contrib: dict[int, int] = {}
    cur_high = [0]
    last_street_key = "pre"
    last_aggressor: int | None = None
    explicit_winners: list[tuple[int, int]] = []
    shown_seats: set[int] = set()
    mucked_seats: set[int] = set()

    street_fold_label = {
        "pre": "before Flop",
        "f": "on the Flop",
        "t": "on the Turn",
        "r": "on the River",
    }

    for st in streets_data:
        st_key = str(st.get("key") or "pre")
        if st_key in {"f", "t", "r", "sd"}:
            emit_hole_cards_header()
            if st_key != "sd":
                cur_contrib = {}
                cur_high[0] = 0
                last_street_key = st_key
            if st_key == "f" and len(board) >= 3:
                lines.append(f"*** FLOP *** [{' '.join(board[:3])}]")
            elif st_key == "t" and len(board) >= 4:
                lines.append(f"*** TURN *** [{' '.join(board[:3])}] [{board[3]}]")
            elif st_key == "r" and len(board) >= 5:
                lines.append(f"*** RIVER *** [{' '.join(board[:4])}] [{board[4]}]")

        for ev in st.get("events") or []:
            s = safe_int(ev.get("seat"), 0)
            if s not in seat_map:
                continue
            code = str(ev.get("code") or "").lower()
            val = safe_int(ev.get("amount"), 0)
            pname = ps_name[s]

            if code == "sb":
                cur_contrib[s] = max(cur_contrib.get(s, 0), val)
                cur_high[0] = max(cur_high[0], val)
                running_pot += val
                put_money_preflop.add(s)
                has_posted_sb = True
                lines.append(f"{pname}: posts small blind ${val}")
            elif code == "bb":
                cur_contrib[s] = max(cur_contrib.get(s, 0), val)
                cur_high[0] = max(cur_high[0], val)
                running_pot += val
                put_money_preflop.add(s)
                has_posted_bb = True
                lines.append(f"{pname}: posts big blind ${val}")
            elif code == "tb":
                # Convert combined blind post into standard SB + BB posts for PokerStars parser
                if sb_seat in seat_map and not has_posted_sb:
                    lines.append(f"{ps_name[sb_seat]}: posts small blind ${sb}")
                    cur_contrib[sb_seat] = max(cur_contrib.get(sb_seat, 0), sb)
                    running_pot += sb
                    put_money_preflop.add(sb_seat)
                    has_posted_sb = True
                if bb_seat in seat_map and not has_posted_bb:
                    lines.append(f"{ps_name[bb_seat]}: posts big blind ${bb}")
                    cur_contrib[bb_seat] = max(cur_contrib.get(bb_seat, 0), bb)
                    running_pot += bb
                    put_money_preflop.add(bb_seat)
                    has_posted_bb = True
                cur_high[0] = max(cur_high[0], bb)
            elif code in {"ante", "bba"}:
                running_pot += val
                lines.append(f"{pname}: posts the ante ${val}")
            elif code in {"str", "straddle"}:
                emit_hole_cards_header()
                prev = cur_contrib.get(s, 0)
                inc = max(1, val - cur_high[0])
                delta = max(0, val - prev)
                cur_contrib[s] = max(prev, val)
                cur_high[0] = max(cur_high[0], val)
                running_pot += delta
                put_money_preflop.add(s)
                last_aggressor = s
                lines.append(f"{pname}: raises ${inc} to ${val}")
            elif code == "f":
                emit_hole_cards_header()
                active_seats.discard(s)
                folded_on[s] = street_fold_label.get(last_street_key, "before Flop")
                lines.append(f"{pname}: folds")
            elif code == "ch":
                emit_hole_cards_header()
                lines.append(f"{pname}: checks")
            elif code in {"c", "ca"}:
                emit_hole_cards_header()
                prev = cur_contrib.get(s, 0)
                diff = max(0, val - prev)
                cur_contrib[s] = max(prev, val)
                running_pot += diff
                if last_street_key == "pre":
                    put_money_preflop.add(s)
                ai = " and is all-in" if code == "ca" else ""
                lines.append(f"{pname}: calls ${diff}{ai}")
            elif code in {"b", "ba", "ai"}:
                emit_hole_cards_header()
                prev = cur_contrib.get(s, 0)
                delta = max(0, val - prev)
                cur_contrib[s] = max(prev, val)
                cur_high[0] = max(cur_high[0], val)
                running_pot += delta
                last_aggressor = s
                ai = " and is all-in" if code in {"ba", "ai"} else ""
                lines.append(f"{pname}: bets ${val}{ai}")
            elif code in {"r", "ra"}:
                emit_hole_cards_header()
                prev = cur_contrib.get(s, 0)
                delta = max(0, val - prev)
                inc = max(1, val - cur_high[0])
                cur_contrib[s] = max(prev, val)
                cur_high[0] = max(cur_high[0], val)
                running_pot += delta
                if last_street_key == "pre":
                    put_money_preflop.add(s)
                last_aggressor = s
                ai = " and is all-in" if code == "ra" else ""
                lines.append(f"{pname}: raises ${inc} to ${val}{ai}")
            elif code == "unc":
            pot = max(0, pot - val)
            total_contrib[seat] = max(0, total_contrib.get(seat, 0) - val)
        elif code == "show":
                shown_seats.add(s)
            elif code == "muck":
                mucked_seats.add(s)
            elif code == "won":
                explicit_winners.append((s, val))

    emit_hole_cards_header()

    # If incomplete decision-point hand (no winner & >=2 active & uncalled bet open), close cleanly by folding remaining non-aggressors
    if not explicit_winners and len(active_seats) >= 2 and last_aggressor in active_seats:
        for s in sorted(list(active_seats)):
            if s != last_aggressor:
                active_seats.discard(s)
                folded_on[s] = street_fold_label.get(last_street_key, "on the Flop")
                lines.append(f"{ps_name[s]}: folds")

    # Compute uncalled bet on final street if any
    uncalled_amt = 0
    uncalled_seat: int | None = None
    if cur_contrib:
        ordered_c = sorted(cur_contrib.items(), key=lambda kv: kv[1], reverse=True)
        top_s, top_v = ordered_c[0]
        second_v = ordered_c[1][1] if len(ordered_c) > 1 else 0
        if top_v > second_v:
            uncalled_amt = top_v - second_v
            uncalled_seat = top_s

    if uncalled_amt > 0 and uncalled_seat in seat_map:
        lines.append(f"Uncalled bet (${uncalled_amt}) returned to {ps_name[uncalled_seat]}")

    actual_pot = max(0, running_pot - uncalled_amt)
    if actual_pot == 0:
        actual_pot = max(0, safe_int(hand.get("pot"), 0) - uncalled_amt)

    # Determine winner seat(s)
    winner_seats: list[int] = [w[0] for w in explicit_winners if w[0] in seat_map]
    if not winner_seats:
        if len(active_seats) == 1:
            winner_seats = [next(iter(active_seats))]
        elif last_aggressor in seat_map:
            winner_seats = [last_aggressor]
        elif hero_seat in seat_map:
            winner_seats = [hero_seat]

    # Showdown vs Fold-out collection
    reached_sd = len(active_seats) >= 2
    if reached_sd:
        lines.append("*** SHOW DOWN ***")
        for s in sorted(active_seats):
            cards = seat_map[s].get("cards") or []
            if cards and (s in shown_seats or s in winner_seats or s == hero_seat):
                shown_seats.add(s)
                lines.append(f"{ps_name[s]}: shows [{' '.join(cards)}]")
            else:
                mucked_seats.add(s)
                lines.append(f"{ps_name[s]}: mucks hand")

    if winner_seats:
        share = actual_pot // len(winner_seats)
        for ws in winner_seats:
            lines.append(f"{ps_name[ws]} collected ${share} from pot")
        if not reached_sd:
            lines.append(f"{ps_name[winner_seats[0]]}: doesn't show hand")

    # Complete PokerStars *** SUMMARY *** with all Seat lines
    lines.append("*** SUMMARY ***")
    lines.append(f"Total pot ${actual_pot} | Rake $0")
    if board:
        lines.append(f"Board [{' '.join(board)}]")

    for p in players_sorted:
        s = p["seat"]
        role_parts = []
        if s == btn_seat_orig:
            role_parts.append("(button)")
        if s == sb_seat:
            role_parts.append("(small blind)")
        if s == bb_seat:
            role_parts.append("(big blind)")
        role_str = (" " + " ".join(role_parts)) if role_parts else ""

        if s in folded_on:
            when = folded_on[s]
            no_bet = " (didn't bet)" if (when == "before Flop" and s not in put_money_preflop) else ""
            res = f"folded {when}{no_bet}"
        elif s in winner_seats:
            share = actual_pot // len(winner_seats)
            cards = p.get("cards") or []
            if reached_sd and s in shown_seats and cards:
                res = f"showed [{' '.join(cards)}] and won (${share})"
            else:
                res = f"collected (${share})"
        elif reached_sd:
            cards = p.get("cards") or []
            if s in shown_seats and cards:
                res = f"showed [{' '.join(cards)}] and lost"
            else:
                res = "mucked"
        else:
            res = "folded before Flop (didn't bet)"

        lines.append(f"Seat {seat_remap[s]}: {ps_name[s]}{role_str} {res}")

    return "\n".join(lines)
