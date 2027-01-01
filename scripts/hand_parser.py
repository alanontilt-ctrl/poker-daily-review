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
    r"rpStart\(\s*(\d+)\s*,\s*'(\{.*?\})'\s*,\s*(\d+)\s*,",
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


def extract_rpstart(html_text: str) -> tuple[str, int | None, dict[str, Any] | None, int | None]:
    """Inspect a replayer HTML page.

    Returns: (status, hid, payload_dict, ts_ms)
      status in {'ok', 'private', 'not_found'}
    """
    if PRIVATE_MARKER in html_text:
        return ("private", None, None, None)

    match = RPSTART_RE.search(html_text)
    if not match:
        return ("not_found", None, None, None)

    hid = int(match.group(1))
    ts_ms = int(match.group(3))
    try:
        payload = json.loads(match.group(2))
    except json.JSONDecodeError:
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
    hand["pokerstars_hh"] = to_pokerstars_hh(hand, payload)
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


def to_pokerstars_hh(hand: dict[str, Any], payload: dict[str, Any]) -> str:
    """Convert a parsed hand into PokerStars Hand History format so the user can
    1-click copy & paste it directly into GTO Wizard Hand Analyzer (app.gtowizard.com/analyze).
    """
    sb = hand["sb"] or 100
    bb = hand["bb"] or 200
    dt_utc = dt.datetime.fromtimestamp(hand["ts_ms"] / 1000.0, tz=dt.timezone.utc)
    ts_ps = dt_utc.strftime("%Y/%m/%d %H:%M:%S")
    game_hdr = "Omaha Pot Limit" if "PLO" in hand["game_name"].upper() else "Hold'em No Limit"

    players = hand["players"]
    seat_map = {p["seat"]: p for p in players}
    btn_seat = next((p["seat"] for p in players if p["pos"].upper() in {"BU", "BTN"}), None)
    if btn_seat is None and players:
        btn_seat = players[-1]["seat"]

    # Ensure unique sanitized player names for PokerStars parser
    used_names: dict[str, int] = {}
    ps_name: dict[int, str] = {}
    for p in players:
        base = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff ]+", "", p["name"] or p["pos"]).strip()
        if not base:
            base = f"Player_{p['pos']}"
        if p["is_hero"]:
            base = "Hero"
        cnt = used_names.get(base, 0) + 1
        used_names[base] = cnt
        ps_name[p["seat"]] = base if cnt == 1 else f"{base}_{cnt}"

    lines = [
        f"PokerStars Hand #{hand['hid']}:  {game_hdr} (${sb}/${bb} USD) - {ts_ps} ET",
        f"Table 'PBT_{hand['hid']}' {hand['seats']}-max Seat #{btn_seat or 1} is the button",
    ]
    default_stack = bb * 100
    for p in sorted(players, key=lambda x: x["seat"]):
        chips = p["stack"] if p["stack"] > 0 else default_stack
        lines.append(f"Seat {p['seat']}: {ps_name[p['seat']]} (${chips} in chips)")

    raw_actions = payload.get("actions") or []
    # Post blinds first
    in_pre = True
    street_cur = "pre"
    street_contrib: dict[int, int] = {}
    highest_bet = 0
    blinds_done = False

    def ensure_hole_cards_header() -> None:
        nonlocal blinds_done
        if not blinds_done:
            blinds_done = True
            lines.append("*** HOLE CARDS ***")
            for p in players:
                if p["cards"]:
                    lines.append(f"Dealt to {ps_name[p['seat']]} [{' '.join(p['cards'])}]")

    if hand.get("bbante"):
        bb_seat = next((p["seat"] for p in players if p["pos"].upper() == "BB"), None)
        if bb_seat:
            lines.append(f"{ps_name[bb_seat]}: posts the ante ${hand['bbante']}")

    board = hand["board"]
    for act in raw_actions:
        if not isinstance(act, dict):
            continue
        if "s" in act:
            ensure_hole_cards_header()
            street_cur = str(act["s"])
            street_contrib = {}
            highest_bet = 0
            if street_cur == "f" and len(board) >= 3:
                lines.append(f"*** FLOP *** [{' '.join(board[:3])}]")
            elif street_cur == "t" and len(board) >= 4:
                lines.append(f"*** TURN *** [{' '.join(board[:3])}] [{board[3]}]")
            elif street_cur == "r" and len(board) >= 5:
                lines.append(f"*** RIVER *** [{' '.join(board[:4])}] [{board[4]}]")
            elif street_cur == "sd":
                lines.append("*** SHOW DOWN ***")
            continue

        seat = safe_int(act.get("p"), 0)
        code = str(act.get("a") or "").strip().lower()
        val = safe_int(act.get("v"), 0)
        pname = ps_name.get(seat, f"Seat{seat}")

        if code == "sb":
            street_contrib[seat] = val
            highest_bet = max(highest_bet, val)
            lines.append(f"{pname}: posts small blind ${val}")
        elif code == "bb":
            street_contrib[seat] = val
            highest_bet = max(highest_bet, val)
            lines.append(f"{pname}: posts big blind ${val}")
        elif code == "tb":
            street_contrib[seat] = val
            highest_bet = max(highest_bet, val)
            lines.append(f"{pname}: posts small & big blinds ${val}")
        elif code in {"ante", "bba"}:
            lines.append(f"{pname}: posts the ante ${val}")
        elif code in {"str", "straddle"}:
            street_contrib[seat] = val
            highest_bet = max(highest_bet, val)
            lines.append(f"{pname}: posts straddle ${val}")
        else:
            ensure_hole_cards_header()
            prev = street_contrib.get(seat, 0)
            if code == "f":
                lines.append(f"{pname}: folds")
            elif code == "ch":
                lines.append(f"{pname}: checks")
            elif code in {"c", "ca"}:
                diff = max(0, val - prev)
                street_contrib[seat] = max(prev, val)
                ai = " and is all-in" if code == "ca" else ""
                lines.append(f"{pname}: calls ${diff}{ai}")
            elif code in {"b", "ba", "ai"}:
                street_contrib[seat] = max(prev, val)
                highest_bet = max(highest_bet, val)
                ai = " and is all-in" if code in {"ba", "ai"} else ""
                lines.append(f"{pname}: bets ${val}{ai}")
            elif code in {"r", "ra"}:
                inc = max(0, val - highest_bet)
                street_contrib[seat] = max(prev, val)
                highest_bet = max(highest_bet, val)
                ai = " and is all-in" if code == "ra" else ""
                lines.append(f"{pname}: raises ${inc} to ${val}{ai}")
            elif code == "show":
                cards = seat_map.get(seat, {}).get("cards") or []
                c_str = f" [{' '.join(cards)}]" if cards else ""
                lines.append(f"{pname}: shows{c_str}")
            elif code == "muck":
                lines.append(f"{pname}: mucks hand")
            elif code == "won":
                lines.append(f"{pname} collected ${val} from pot")

    lines.append("*** SUMMARY ***")
    lines.append(f"Total pot ${hand['pot']} | Rake $0")
    if board:
        lines.append(f"Board [{' '.join(board)}]")
    return "\n".join(lines)
