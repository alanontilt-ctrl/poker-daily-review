"""In-Browser Rust/WASM Postflop GTO Solver Presets (9-Max Cash · 5% Rake · 5BB Cap).

Generates compact per-hand initialization specs for the built-in browser solver
(`docs/wasm-solver/solver_ui.js` + `poker_wasm_solver_bg.wasm`), calibrated for
**9-Max NLH Cash Game, 5% Rake, 5 BB Cap (No-Flop-No-Drop)**.
"""

from __future__ import annotations

from typing import Any

from scripts.hand_facts import POSTFLOP_ORDER, RANK_VAL, compute_hand_facts

DEFAULT_RAKE_PCT = 5.0
DEFAULT_RAKE_CAP_BB = 5.0
SOLVER_ASSET_VER = "12"

# ---------------------------------------------------------------------------
# 9-Max Cash (5% Rake, 5BB Cap, No-Flop-No-Drop) Calibrated Pio Range Library
# High 5% / 5BB cap rake tightens preflop flats & low suited trash.
# ---------------------------------------------------------------------------

RFI_RANGES_9MAX: dict[str, str] = {
    "UTG": (
        "AA,KK,QQ,JJ,TT,99,88,77,66:0.5,"
        "AKs,AQs,AJs,ATs,A9s:0.25,A5s:0.5,A4s:0.25,"
        "KQs,KJs,KTs,QJs,QTs:0.5,JTs,T9s:0.5,"
        "AKo,AQo,AJo:0.5,KQo:0.5"
    ),
    "UTG1": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55:0.5,"
        "AKs,AQs,AJs,ATs,A9s:0.5,A5s,A4s:0.5,"
        "KQs,KJs,KTs,K9s:0.25,QJs,QTs,JTs,T9s:0.75,98s:0.25,"
        "AKo,AQo,AJo:0.75,KQo:0.75"
    ),
    "UTG2": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,"
        "AKs,AQs,AJs,ATs,A9s,A8s:0.25,A5s,A4s,A3s:0.5,"
        "KQs,KJs,KTs,K9s:0.5,QJs,QTs,Q9s:0.25,JTs,J9s:0.25,T9s,98s:0.5,87s:0.25,"
        "AKo,AQo,AJo,ATo:0.25,KQo"
    ),
    "LJ": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,44:0.5,"
        "AKs,AQs,AJs,ATs,A9s,A8s:0.5,A7s:0.25,A5s,A4s,A3s,A2s:0.5,"
        "KQs,KJs,KTs,K9s,QJs,QTs,Q9s:0.5,JTs,J9s:0.5,T9s,98s:0.75,87s:0.5,76s:0.25,"
        "AKo,AQo,AJo,ATo:0.75,KQo,KJo:0.5"
    ),
    "HJ": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33:0.5,"
        "AKs,AQs,AJs,ATs,A9s,A8s,A7s:0.5,A6s:0.5,A5s,A4s,A3s,A2s,"
        "KQs,KJs,KTs,K9s,K8s:0.5,QJs,QTs,Q9s,JTs,J9s,T9s,T8s:0.5,98s,87s:0.75,76s:0.5,65s:0.25,"
        "AKo,AQo,AJo,ATo,KQo,KJo,QJo:0.5"
    ),
    "CO": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22,"
        "AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,"
        "KQs,KJs,KTs,K9s,K8s,K7s:0.5,K6s:0.5,QJs,QTs,Q9s,Q8s:0.5,"
        "JTs,J9s,J8s:0.5,T9s,T8s,98s,97s:0.5,87s,76s,65s:0.75,54s:0.5,"
        "AKo,AQo,AJo,ATo,A9o:0.5,KQo,KJo,KTo:0.75,QJo,QTo:0.5,JTo:0.5"
    ),
    "BTN": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22,"
        "AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,"
        "KQs,KJs,KTs,K9s,K8s,K7s,K6s,K5s,K4s:0.75,K3s:0.5,K2s:0.5,"
        "QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,Q5s:0.5,"
        "JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.5,98s,97s,87s,86s:0.5,76s,75s:0.5,65s,54s,"
        "AKo,AQo,AJo,ATo,A9o,A8o,A7o:0.5,A5o:0.5,"
        "KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5"
    ),
    "SB": (
        "AA,KK,QQ,JJ,TT,99,88,77,66,55,44,33,22:0.5,"
        "AKs,AQs,AJs,ATs,A9s,A8s,A7s,A6s,A5s,A4s,A3s,A2s,"
        "KQs,KJs,KTs,K9s,K8s,K7s:0.75,K6s:0.75,K5s:0.5,"
        "QJs,QTs,Q9s,Q8s:0.75,JTs,J9s,J8s:0.5,T9s,T8s:0.75,98s,87s,76s:0.75,65s:0.5,54s:0.5,"
        "AKo,AQo,AJo,ATo,A9o:0.75,A8o:0.5,KQo,KJo,KTo,QJo,QTo:0.5,JTo:0.5"
    ),
}

COLD_CALL_RANGES: dict[str, str] = {
    "EP_MP": (
        "JJ:0.25,TT:0.75,99,88,77,66:0.75,55:0.5,"
        "AQs:0.5,AJs,ATs:0.75,KQs:0.75,KJs:0.75,QJs,JTs,T9s:0.5,"
        "AQo:0.5"
    ),
    "CO": (
        "JJ:0.25,TT:0.75,99,88,77,66,55:0.75,44:0.5,"
        "AQs:0.5,AJs,ATs,A9s:0.5,KQs:0.75,KJs,KTs:0.75,QJs,QTs:0.75,JTs,T9s:0.75,98s:0.5,"
        "AQo:0.75,AJo:0.5,KQo:0.5"
    ),
    "BTN": (
        "TT:0.75,99,88,77,66,55,44,33:0.5,22:0.5,"
        "AQs:0.5,AJs,ATs,A9s,A8s:0.5,A5s:0.25,A4s:0.5,"
        "KQs:0.75,KJs,KTs,K9s:0.75,QJs,QTs,Q9s:0.75,JTs,J9s:0.5,T9s,98s,87s,76s:0.75,65s:0.5,"
        "AQo:0.75,AJo,ATo:0.5,KQo,KJo:0.5,QJo:0.5"
    ),
    "SB": (
        "TT:0.5,99,88,77,66:0.75,55:0.5,"
        "AQs:0.5,AJs:0.75,ATs:0.75,KQs:0.75,KJs:0.75,QJs:0.75,JTs:0.75,T9s:0.5,"
        "AQo:0.5"
    ),
    "BB_VS_EP": (
        "TT:0.5,99,88,77,66,55,44,33,22,"
        "AQs:0.5,AJs,ATs,A9s,A8s,A7s,A6s,A5s:0.5,A4s:0.75,A3s,A2s,"
        "KQs:0.75,KJs,KTs,K9s,K8s:0.5,QJs,QTs,Q9s,Q8s:0.5,"
        "JTs,J9s,J8s:0.5,T9s,T8s:0.75,98s,97s:0.5,87s,76s,65s,54s,"
        "AQo:0.75,AJo,ATo,KQo,KJo:0.75,QJo:0.5"
    ),
    "BB_VS_LP": (
        "99:0.5,88,77,66,55,44,33,22,"
        "AJs:0.5,ATs,A9s,A8s,A7s,A6s,A5s:0.5,A4s:0.5,A3s,A2s,"
        "KQs:0.5,KJs,KTs,K9s,K8s,K7s,K6s,K5s:0.75,K4s:0.5,K3s:0.5,"
        "QJs,QTs,Q9s,Q8s,Q7s:0.75,Q6s:0.5,"
        "JTs,J9s,J8s,J7s:0.5,T9s,T8s,T7s:0.75,98s,97s,87s,86s:0.75,76s,75s:0.5,65s,54s,43s:0.5,"
        "AQo:0.5,AJo,ATo,A9o,A8o:0.75,A7o:0.5,KQo,KJo,KTo,K9o:0.75,QJo,QTo,Q9o:0.5,JTo,J9o:0.5,T9o:0.5"
    ),
}

THREE_BET_RANGES: dict[str, str] = {
    "VS_EP": (
        "AA,KK,QQ,JJ:0.75,TT:0.25,"
        "AKs,AQs:0.5,AJs:0.25,A5s:0.75,A4s:0.5,"
        "KQs:0.5,KJs:0.25,QJs:0.25,JTs:0.25,T9s:0.25,"
        "AKo,AQo:0.5"
    ),
    "VS_LP": (
        "AA,KK,QQ,JJ,TT:0.75,99:0.5,"
        "AKs,AQs,AJs:0.75,ATs:0.5,A5s,A4s,A3s:0.5,A2s:0.5,"
        "KQs,KJs:0.75,KTs:0.5,QJs:0.5,QTs:0.5,JTs:0.5,T9s:0.5,98s:0.25,87s:0.25,"
        "AKo,AQo,AJo:0.5,KQo:0.5"
    ),
    "SQUEEZE": (
        "AA,KK,QQ,JJ,TT:0.75,99:0.25,"
        "AKs,AQs,AJs:0.75,ATs:0.5,A5s,A4s:0.75,"
        "KQs,KJs:0.5,QJs:0.5,JTs:0.25,"
        "AKo,AQo,AJo:0.25,KQo:0.25"
    ),
}

CALL_3BET_RANGES: dict[str, str] = {
    "IP": (
        "QQ:0.5,JJ,TT,99,88,77:0.75,66:0.5,"
        "AKs:0.25,AQs,AJs,ATs,A5s:0.5,A4s:0.5,"
        "KQs,KJs,KTs:0.75,QJs,QTs:0.5,JTs,T9s:0.75,98s:0.5,87s:0.5,"
        "AKo:0.5,AQo:0.75"
    ),
    "OOP": (
        "QQ:0.5,JJ,TT,99,88:0.75,77:0.5,"
        "AKs:0.25,AQs,AJs:0.75,ATs:0.5,A5s:0.5,"
        "KQs,KJs:0.75,QJs:0.75,JTs:0.75,T9s:0.5,"
        "AKo:0.5,AQo:0.5"
    ),
}

FOUR_BET_RANGE = "AA,KK,QQ:0.5,JJ:0.25,AKs:0.75,A5s:0.5,A4s:0.25,KQs:0.25,AKo:0.75,AQo:0.25"
CALL_4BET_RANGE = "AA:0.25,KK:0.25,QQ,JJ,TT:0.75,99:0.25,AKs,AQs:0.75,AJs:0.25,KQs:0.5,AKo:0.5"
LIMP_RANGE = (
    "99:0.25,88:0.5,77,66,55,44,33,22,"
    "A9s:0.5,A8s,A7s,A6s,A5s:0.75,A4s,A3s,A2s,"
    "KTs:0.5,K9s,K8s,K7s:0.75,K6s:0.5,QTs:0.75,Q9s,Q8s:0.75,"
    "JTs:0.5,J9s,J8s:0.75,T9s,T8s,98s,97s:0.5,87s,76s,65s,54s,"
    "ATo:0.5,A9o:0.5,KJo:0.75,KTo:0.75,QJo:0.75,QTo:0.75,JTo"
)
ISO_RAISE_RANGE = (
    "AA,KK,QQ,JJ,TT,99,88,77,66:0.5,"
    "AKs,AQs,AJs,ATs,A9s,A8s:0.5,A5s,A4s,"
    "KQs,KJs,KTs,K9s:0.5,QJs,QTs,JTs,T9s:0.75,98s:0.5,"
    "AKo,AQo,AJo,ATo,KQo,KJo"
)
LIMP_3BET_RANGE = "AA,KK,QQ,JJ:0.5,AKs,AQs:0.5,A5s:0.5,AKo"


def _norm_pos(pos: str) -> str:
    p = (pos or "").strip().upper()
    if p in {"BU", "BTN", "D", "DEALER"}:
        return "BTN"
    if p in {"UTG+1", "UTG1", "EP2"}:
        return "UTG1"
    if p in {"UTG+2", "UTG2", "MP", "MP1"}:
        return "UTG2"
    if p in {"LJ", "MP2"}:
        return "LJ"
    if p in {"HJ", "MP3"}:
        return "HJ"
    if p in {"CO", "SB", "BB", "UTG"}:
        return p
    return "HJ"


def _norm_card(c: str) -> str:
    c = (c or "").strip()
    if len(c) == 2:
        return c[0].upper() + c[1].lower()
    return c


def _hero_hand_class(cards: list[str]) -> str:
    """Convert ['As', 'Kh'] -> 'AKo', ['Tc', 'Td'] -> 'TT', ['9h', '8h'] -> '98s'."""
    if len(cards) < 2:
        return ""
    c1, c2 = _norm_card(cards[0]), _norm_card(cards[1])
    if len(c1) != 2 or len(c2) != 2:
        return ""
    r1, s1 = c1[0], c1[1]
    r2, s2 = c2[0], c2[1]
    v1, v2 = RANK_VAL.get(r1, 0), RANK_VAL.get(r2, 0)
    if v1 == 0 or v2 == 0:
        return ""
    if v1 == v2:
        return f"{r1}{r2}"
    hi, lo = (r1, r2) if v1 > v2 else (r2, r1)
    return f"{hi}{lo}{'s' if s1 == s2 else 'o'}"


def _ensure_hand_in_range(range_str: str, hand_cls: str) -> tuple[str, bool]:
    """Ensure Hero's hand class is represented in the Pio range string."""
    if not hand_cls:
        return (range_str, False)
    target = hand_cls.upper()
    for tok in (range_str or "").split(","):
        base = tok.split(":", 1)[0].strip().upper()
        if base == target:
            return (range_str, False)
    updated = f"{range_str},{hand_cls}" if range_str else hand_cls
    return (updated, True)


def count_pio_combos(range_str: str) -> tuple[float, float]:
    """Return (weighted_combos, pct_of_1326) for a Pio weighted range string."""
    combos = 0.0
    for tok in (range_str or "").split(","):
        t = tok.strip()
        if not t:
            continue
        if ":" in t:
            hand_part, w_part = t.split(":", 1)
            try:
                w = float(w_part)
            except ValueError:
                w = 1.0
        else:
            hand_part, w = t, 1.0
        h = hand_part.strip()
        if len(h) == 2 and h[0] == h[1]:
            combos += 6.0 * w
        elif len(h) == 3 and h[2].lower() == "s":
            combos += 4.0 * w
        elif len(h) == 3 and h[2].lower() == "o":
            combos += 12.0 * w
    return (round(combos, 1), round(combos / 1326.0 * 100.0, 1))


def _pick_range_for_role(role_key: str, pos: str, opener_pos: str | None) -> tuple[str, str]:
    p = _norm_pos(pos)
    op = _norm_pos(opener_pos or "UTG")
    vs_ep = op in {"UTG", "UTG1", "UTG2", "LJ"}

    if role_key == "open":
        return (f"{p} Open (RFI)", RFI_RANGES_9MAX.get(p, RFI_RANGES_9MAX["HJ"]))
    if role_key == "iso":
        return (f"{p} ISO 隔离加注", ISO_RAISE_RANGE)
    if role_key == "limp":
        return (f"{p} Limp 入池", LIMP_RANGE)
    if role_key == "limp_3bet":
        return (f"{p} Limp-3bet", LIMP_3BET_RANGE)
    if role_key == "squeeze":
        return (f"{p} Squeeze 3-Bet", THREE_BET_RANGES["SQUEEZE"])
    if role_key == "three_bet":
        return (
            f"{p} 3-Bet (vs {op})",
            THREE_BET_RANGES["VS_EP"] if vs_ep else THREE_BET_RANGES["VS_LP"],
        )
    if role_key == "call_3bet":
        is_ip = POSTFLOP_ORDER.get(p, 5) > POSTFLOP_ORDER.get(op, 5)
        return (f"{p} 跟注 3-Bet ({'IP' if is_ip else 'OOP'})", CALL_3BET_RANGES["IP" if is_ip else "OOP"])
    if role_key == "four_bet":
        return (f"{p} 4-Bet+", FOUR_BET_RANGE)
    if role_key == "call_4bet":
        return (f"{p} 跟注 4-Bet+", CALL_4BET_RANGE)
    if role_key == "bb_defend":
        return (
            f"BB 防守跟注 (vs {op})",
            COLD_CALL_RANGES["BB_VS_EP"] if vs_ep else COLD_CALL_RANGES["BB_VS_LP"],
        )
    if role_key == "cold_call":
        if p == "BTN":
            return (f"BTN 冷跟 (vs {op})", COLD_CALL_RANGES["BTN"])
        if p == "CO":
            return (f"CO 冷跟 (vs {op})", COLD_CALL_RANGES["CO"])
        if p == "SB":
            return (f"SB 冷跟 (vs {op})", COLD_CALL_RANGES["SB"])
        return (f"{p} 冷跟 (vs {op})", COLD_CALL_RANGES["EP_MP"])
    return (f"{p} 过牌/防守范围", COLD_CALL_RANGES["BB_VS_LP"] if p == "BB" else LIMP_RANGE)


def _detect_preflop_and_postflop_roles(
    hand: dict[str, Any],
) -> tuple[set[int], dict[int, tuple[str, str | None]], dict[int, int]]:
    """Return (flop_seats, preflop_roles, postflop_contrib_by_seat)."""
    players = list(hand.get("players") or [])
    seat_map = {p["seat"]: p for p in players}
    active: set[int] = {p["seat"] for p in players}
    postflop_contrib: dict[int, int] = {p["seat"]: 0 for p in players}

    pre_events: list[dict[str, Any]] = []
    for st in hand.get("streets") or []:
        if st.get("key") == "pre":
            pre_events = list(st.get("events") or [])
        else:
            for ev in st.get("events") or []:
                s = int(ev.get("seat") or 0)
                code = str(ev.get("code") or "").lower()
                amt = int(round(ev.get("amount") or 0))
                if code in {"b", "ba", "r", "ra", "c", "ca"}:
                    postflop_contrib[s] = postflop_contrib.get(s, 0) + max(0, amt)

    limpers: set[int] = set()
    raisers: list[int] = []
    callers_after_r1: set[int] = set()
    roles: dict[int, tuple[str, str | None]] = {}
    opener_pos: str | None = None
    last_3b_pos: str | None = None

    for ev in pre_events:
        s = int(ev.get("seat") or 0)
        code = str(ev.get("code") or "").lower()
        pos = _norm_pos(str(seat_map.get(s, {}).get("pos") or ""))

        if code == "f":
            active.discard(s)
        elif code in {"c", "ca"}:
            n_r = len(raisers)
            if n_r == 0:
                limpers.add(s)
                roles[s] = ("limp", None)
            elif n_r == 1:
                callers_after_r1.add(s)
                roles[s] = ("bb_defend" if pos == "BB" else "cold_call", opener_pos)
            elif n_r == 2:
                roles[s] = ("call_3bet", last_3b_pos)
            else:
                roles[s] = ("call_4bet", last_3b_pos)
        elif code in {"r", "ra"}:
            raisers.append(s)
            n_r = len(raisers)
            if n_r == 1:
                opener_pos = pos
                roles[s] = ("iso" if limpers else "open", None)
            elif n_r == 2:
                last_3b_pos = pos
                if s in limpers:
                    roles[s] = ("limp_3bet", opener_pos)
                elif callers_after_r1:
                    roles[s] = ("squeeze", opener_pos)
                else:
                    roles[s] = ("three_bet", opener_pos)
            else:
                last_3b_pos = pos
                roles[s] = ("four_bet", opener_pos)

    for s in active:
        if s not in roles:
            roles[s] = ("check_bb", opener_pos)
    return (active, roles, postflop_contrib)


def _select_matchup_seats(
    ordered_flop_seats: list[int],
    seat_map: dict[int, dict[str, Any]],
    postflop_contrib: dict[int, int],
) -> tuple[int, int]:
    """Select exact (OOP_seat, IP_seat) pair for 2-player postflop solving."""
    if len(ordered_flop_seats) <= 2:
        if len(ordered_flop_seats) == 2:
            return (ordered_flop_seats[0], ordered_flop_seats[1])
        all_seats = sorted(
            seat_map.keys(),
            key=lambda s: POSTFLOP_ORDER.get(_norm_pos(str(seat_map[s].get("pos") or "")), 5),
        )
        if len(all_seats) >= 2:
            return (all_seats[0], all_seats[-1])
        return (all_seats[0], all_seats[0]) if all_seats else (1, 2)

    hero_seat = next((s for s in ordered_flop_seats if seat_map.get(s, {}).get("is_hero")), None)
    others = [s for s in ordered_flop_seats if s != hero_seat]

    # Prefer villain who showed cards, then highest postflop chip contributor, then latest position
    def villain_score(s: int) -> tuple[int, int, int]:
        p = seat_map.get(s, {})
        has_cards = 1 if (p.get("cards") or []) else 0
        contrib = postflop_contrib.get(s, 0)
        order = POSTFLOP_ORDER.get(_norm_pos(str(p.get("pos") or "")), 5)
        return (has_cards, contrib, order)

    if hero_seat is not None and others:
        main_villain = max(others, key=villain_score)
        pair = [hero_seat, main_villain]
    else:
        top2 = sorted(ordered_flop_seats, key=villain_score, reverse=True)[:2]
        pair = top2

    pair.sort(key=lambda s: POSTFLOP_ORDER.get(_norm_pos(str(seat_map.get(s, {}).get("pos") or "")), 5))
    return (pair[0], pair[1])


def _build_real_line_summary(facts: dict[str, Any]) -> str:
    parts: list[str] = []
    for st in facts.get("streets") or []:
        name = st.get("street") or ""
        if name == "Preflop":
            continue
        acts = st.get("actions") or []
        if not acts:
            continue
        short_acts = [a.split("（", 1)[0].strip() for a in acts[:6]]
        board_txt = f" [{' '.join(st.get('board') or [])}]" if st.get("board") else ""
        parts.append(f"{name}{board_txt}: {' → '.join(short_acts)}")
    return " | ".join(parts)


def _build_real_streets(
    hand: dict[str, Any],
    facts: dict[str, Any],
    seat_map: dict[int, dict[str, Any]],
    bb: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build structured street-by-street real actions + villain showdown cards for rich UI rendering."""
    board_raw = [_norm_card(c) for c in (hand.get("board") or []) if len(c) == 2]
    facts_streets = {st.get("street"): st for st in (facts.get("streets") or [])}
    key_to_meta = {
        "pre": ("pre", "Preflop", "翻前", []),
        "f": ("flop", "Flop", "FLOP", board_raw[:3]),
        "flop": ("flop", "Flop", "FLOP", board_raw[:3]),
        "t": ("turn", "Turn", "TURN", board_raw[3:4]),
        "turn": ("turn", "Turn", "TURN", board_raw[3:4]),
        "r": ("river", "River", "RIVER", board_raw[4:5]),
        "river": ("river", "River", "RIVER", board_raw[4:5]),
    }

    action_meta = {
        "ch": ("check", "过牌"),
        "c": ("call", "跟注"),
        "ca": ("allin", "全下跟注"),
        "b": ("bet", "下注"),
        "ba": ("allin", "全下"),
        "r": ("raise", "加注"),
        "ra": ("allin", "全下加注"),
        "ai": ("allin", "全下"),
        "f": ("fold", "弃牌"),
    }

    real_streets: list[dict[str, Any]] = []
    for st in hand.get("streets") or []:
        raw_key = str(st.get("key") or "").lower()
        if raw_key not in key_to_meta:
            continue
        skey, fact_name, label, new_cards = key_to_meta[raw_key]
        st_fact = facts_streets.get(fact_name) or {}
        pot_chips = st_fact.get("start_pot")
        pot_bb = round(float(pot_chips) / bb, 1) if (pot_chips and bb > 0) else None

        acts_out: list[dict[str, Any]] = []
        for ev in st.get("events") or []:
            code = str(ev.get("code") or "").lower()
            if code not in action_meta:
                continue
            # Keep Preflop compact by omitting routine folds
            if skey == "pre" and code == "f":
                continue
            seat = int(ev.get("seat") or 0)
            p = seat_map.get(seat, {})
            pos = str(p.get("pos") or f"S{seat}").strip()
            is_hero = bool(p.get("is_hero"))
            kind, verb = action_meta[code]
            amt = int(round(ev.get("amount") or 0))
            pot_before = int(round(ev.get("pot_before") or 0))
            amt_bb = round(amt / bb, 1) if (amt > 0 and bb > 0) else None
            pct_pot = (
                int(round(amt / pot_before * 100))
                if (skey != "pre" and code in {"b", "ba", "r", "ra", "ai"} and amt > 0 and pot_before > 0)
                else None
            )
            acts_out.append(
                {
                    "pos": pos,
                    "is_hero": is_hero,
                    "kind": kind,
                    "verb": verb,
                    "amt_bb": amt_bb,
                    "pct_pot": pct_pot,
                }
            )

        if acts_out or new_cards:
            real_streets.append(
                {
                    "key": skey,
                    "label": label,
                    "cards": new_cards,
                    "pot_bb": pot_bb,
                    "actions": acts_out,
                }
            )

    villain_showdown: list[dict[str, Any]] = []
    for p in hand.get("players") or []:
        if p.get("is_hero"):
            continue
        cards = [_norm_card(c) for c in (p.get("cards") or []) if len(c) == 2]
        if len(cards) >= 2:
            villain_showdown.append(
                {
                    "pos": str(p.get("pos") or f"S{p.get('seat', '')}").strip(),
                    "label": str(p.get("label") or p.get("pos") or "").strip(),
                    "cards": cards[:2],
                }
            )

    return (real_streets, villain_showdown)


def build_browser_solver_spec(
    hand: dict[str, Any],
    facts: dict[str, Any] | None = None,
    rake_pct: float = DEFAULT_RAKE_PCT,
    rake_cap_bb: float = DEFAULT_RAKE_CAP_BB,
) -> dict[str, Any]:
    """Build compact JSON spec for in-browser Rust/WASM GTO postflop solving."""
    f = facts or compute_hand_facts(hand)
    hid = int(hand["hid"])
    sb = int(round(hand.get("sb") or 0))
    bb = int(round(hand.get("bb") or 0))

    players = list(hand.get("players") or [])
    seat_map = {p["seat"]: p for p in players}
    flop_seats, roles_map, postflop_contrib = _detect_preflop_and_postflop_roles(hand)

    ordered_flop_seats = sorted(
        flop_seats,
        key=lambda s: POSTFLOP_ORDER.get(_norm_pos(str(seat_map.get(s, {}).get("pos") or "")), 5),
    )

    oop_seat, ip_seat = _select_matchup_seats(ordered_flop_seats, seat_map, postflop_contrib)

    def make_side(seat: int) -> dict[str, Any]:
        p = seat_map.get(seat, {})
        raw_pos = str(p.get("pos") or f"S{seat}").strip()
        norm_pos = _norm_pos(raw_pos)
        role_key, ref_pos = roles_map.get(seat, ("open", None))
        role_lbl, pio_rng = _pick_range_for_role(role_key, norm_pos, ref_pos)
        if raw_pos.upper() != norm_pos.upper() and role_lbl.startswith(norm_pos + " "):
            role_lbl = raw_pos + role_lbl[len(norm_pos):]
        combos, pct = count_pio_combos(pio_rng)
        return {
            "seat": seat,
            "pos": raw_pos,
            "label": p.get("label") or raw_pos,
            "is_hero": bool(p.get("is_hero")),
            "role_label": role_lbl,
            "pio_range": pio_rng,
            "combos": combos,
            "pct": pct,
        }

    oop_info = make_side(oop_seat)
    ip_info = make_side(ip_seat)

    hero_cards_list = [_norm_card(c) for c in (hand.get("hero_cards") or []) if len(c) == 2]
    hero_cards_str = "".join(hero_cards_list[:2])
    hero_cls = _hero_hand_class(hero_cards_list)
    hero_player = 0 if oop_info["is_hero"] else (1 if ip_info["is_hero"] else -1)
    hero_injected = False

    if hero_player == 0 and hero_cls:
        oop_info["pio_range"], hero_injected = _ensure_hand_in_range(oop_info["pio_range"], hero_cls)
        if hero_injected:
            oop_info["combos"], oop_info["pct"] = count_pio_combos(oop_info["pio_range"])
    elif hero_player == 1 and hero_cls:
        ip_info["pio_range"], hero_injected = _ensure_hand_in_range(ip_info["pio_range"], hero_cls)
        if hero_injected:
            ip_info["combos"], ip_info["pct"] = count_pio_combos(ip_info["pio_range"])

    board_raw = [_norm_card(c) for c in (hand.get("board") or []) if len(c) == 2]
    facts_streets = {st.get("street"): st for st in (f.get("streets") or [])}
    spr_map = f.get("spr_by_street") or {}
    eff_stack_bb = f.get("effective_stack_bb")

    def build_street_cfg(st_name: str, need_cards: int) -> dict[str, Any]:
        if len(board_raw) < need_cards:
            return {"available": False, "board": [], "pot_bb": None, "stack_bb": None}
        st_fact = facts_streets.get(st_name) or {}
        pot_chips = st_fact.get("start_pot")
        pot_bb = round(float(pot_chips) / bb, 1) if (pot_chips and bb > 0) else 6.0
        pot_bb = max(1.5, pot_bb)

        spr_entry = spr_map.get(st_name) or {}
        rem_chips = spr_entry.get("effective_remaining")
        if rem_chips is not None and bb > 0:
            stack_bb = round(float(rem_chips) / bb, 1)
            # If already all-in before this street (0 remaining stack), disable solving from this street
            if stack_bb < 0.5 and st_name != "Flop":
                return {"available": False, "board": board_raw[:need_cards], "pot_bb": pot_bb, "stack_bb": 0.0}
            stack_bb = max(1.0, stack_bb)
        elif eff_stack_bb is not None:
            stack_bb = max(1.0, round(float(eff_stack_bb) - pot_bb * 0.5, 1))
        else:
            stack_bb = 95.0

        return {
            "available": True,
            "board": board_raw[:need_cards],
            "pot_bb": pot_bb,
            "stack_bb": stack_bb,
        }

    streets_cfg = {
        "flop": build_street_cfg("Flop", 3),
        "turn": build_street_cfg("Turn", 4),
        "river": build_street_cfg("River", 5),
    }

    real_streets, villain_showdown = _build_real_streets(hand, f, seat_map, bb)

    return {
        "hid": hid,
        "stakes": f"{sb}/{bb}",
        "bb": bb,
        "rake_pct": rake_pct,
        "rake_cap_bb": rake_cap_bb,
        "pot_type": f.get("pot_type") or "",
        "can_solve": bool(streets_cfg["flop"]["available"]),
        "n_flop_players": len(ordered_flop_seats),
        "is_multiway": len(ordered_flop_seats) >= 3,
        "hero_cards": hero_cards_str,
        "hero_player": hero_player,
        "hero_injected": hero_injected,
        "oop": oop_info,
        "ip": ip_info,
        "streets": streets_cfg,
        "real_line_summary": _build_real_line_summary(f),
        "real_streets": real_streets,
        "villain_showdown": villain_showdown,
    }
