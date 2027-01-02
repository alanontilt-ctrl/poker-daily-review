"""HoldemSolver (NLHE Solver v1.1.0) 9-Max Cash Tree Setup & Pio `.txt` Range Exporter.

Generates ready-to-use HoldemSolver parameters & standard weighted Pio `.txt`
starting ranges calibrated for **9-Max NLH Cash Game, 5% Rake, 5 BB Cap
(No-Flop-No-Drop)** for every player reaching the flop.

All ranges follow standard PioSOLVER / HoldemSolver weighted notation
(e.g. `AA,KK,AKs,A5s:0.5,...`) accepted directly by HoldemSolver's range editor
and `.txt` import.
"""

from __future__ import annotations

from typing import Any

from scripts.hand_facts import POSTFLOP_ORDER, compute_hand_facts

DEFAULT_RAKE_PCT = 5.0
DEFAULT_RAKE_CAP_BB = 5.0

# ---------------------------------------------------------------------------
# 9-Max Cash (5% Rake, 5BB Cap, No-Flop-No-Drop) Calibrated Pio Range Library
# High 5% / 5BB cap rake significantly tightens preflop flats & low suited trash.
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

# Tight cold-call ranges reflecting high 5% / 5BB cap rake (3-bet-or-fold biased outside BB)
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


def count_pio_combos(range_str: str) -> tuple[float, float]:
    """Return (weighted_combos, pct_of_1326) for a Pio `.txt` weighted range string."""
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
    """Map a player's detected preflop role to (human_role_label, pio_range_str)."""
    p = _norm_pos(pos)
    op = _norm_pos(opener_pos or "UTG")
    vs_ep = op in {"UTG", "UTG1", "UTG2", "LJ"}

    if role_key == "open":
        return (f"{p} Open (RFI)", RFI_RANGES_9MAX.get(p, RFI_RANGES_9MAX["HJ"]))
    if role_key == "iso":
        return (f"{p} ISO 隔离加注", ISO_RAISE_RANGE)
    if role_key == "limp":
        return (f"{p} Limp 平跟入池", LIMP_RANGE)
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
    # Fallback (e.g., BB check in limped pot)
    return (f"{p} 过牌/防守范围", COLD_CALL_RANGES["BB_VS_LP"] if p == "BB" else LIMP_RANGE)


def _detect_preflop_roles(hand: dict[str, Any]) -> tuple[set[int], dict[int, tuple[str, str | None]], dict[int, int]]:
    """Walk preflop events to find players reaching the flop, their roles, and preflop chips invested."""
    players = list(hand.get("players") or [])
    seat_map = {p["seat"]: p for p in players}
    active: set[int] = {p["seat"] for p in players}
    pre_contrib: dict[int, int] = {}
    pre_events: list[dict[str, Any]] = []
    for st in hand.get("streets") or []:
        if st.get("key") == "pre":
            pre_events = list(st.get("events") or [])
            break

    limpers: set[int] = set()
    raisers: list[int] = []
    callers_after_r1: set[int] = set()
    roles: dict[int, tuple[str, str | None]] = {}
    opener_pos: str | None = None
    last_3b_pos: str | None = None

    for ev in pre_events:
        s = int(ev.get("seat") or 0)
        code = str(ev.get("code") or "").lower()
        amt = int(round(ev.get("amount") or 0))
        pos = _norm_pos(str(seat_map.get(s, {}).get("pos") or ""))

        if code in {"ante", "bba"}:
            pre_contrib[s] = pre_contrib.get(s, 0) + amt
        elif code in {"sb", "bb", "tb", "str", "straddle"}:
            pre_contrib[s] = max(pre_contrib.get(s, 0), amt)
        elif code == "f":
            active.discard(s)
        elif code in {"c", "ca"}:
            pre_contrib[s] = max(pre_contrib.get(s, 0), amt)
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
            pre_contrib[s] = max(pre_contrib.get(s, 0), amt)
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
    return (active, roles, pre_contrib)


def _recommended_tree_sizings(spr: float | None, n_players: int) -> dict[str, str]:
    """Recommend RAM-friendly HoldemSolver Local tree bet sizings based on SPR & player count."""
    if n_players >= 3:
        # Multiway 3+ player trees grow exponentially in RAM -> keep 2 clean sizings per street
        return {
            "mode_note": f"{n_players}人多人底池（HoldemSolver 必须用 Local 模式；精简至每街 2 尺度控制内存）",
            "flop_bet": "33%, 66% | Raise: 50%, All-in",
            "turn_bet": "50%, 100% | Raise: 75%, All-in",
            "river_bet": "50%, 100%, All-in | Raise: All-in",
            "accuracy": "Flop 0.2% / Turn 0.1% / River 0.05% of pot",
        }
    if spr is not None and spr <= 3.0:
        return {
            "mode_note": f"低 SPR 单挑（SPR {spr}，Local 树极快收敛，可直接开高精 0.1% 误差）",
            "flop_bet": "25%, 50%, All-in | Raise: 50%, All-in",
            "turn_bet": "33%, 75%, All-in | Raise: All-in",
            "river_bet": "33%, 75%, All-in | Raise: All-in",
            "accuracy": "Flop 0.15% / Turn 0.1% / River 0.05% of pot",
        }
    if spr is not None and spr >= 9.0:
        return {
            "mode_note": f"深筹单挑（SPR {spr}，含超池尺度以贴合线下 50/100·100/200 深筹结构）",
            "flop_bet": "33%, 75% | Raise: 50%, 100%",
            "turn_bet": "50%, 100%, 150% | Raise: 75%, All-in",
            "river_bet": "50%, 100%, 150%, All-in | Raise: 100%, All-in",
            "accuracy": "Flop 0.2% / Turn 0.1% / River 0.05% of pot",
        }
    return {
        "mode_note": "常规单挑（含 5% 抽水 + 5BB Cap，需在 HoldemSolver 选 Local 模式而非 Neural）",
        "flop_bet": "33%, 66%, 100% | Raise: 50%, All-in",
        "turn_bet": "50%, 75%, 125% | Raise: 75%, All-in",
        "river_bet": "33%, 75%, 125%, All-in | Raise: 100%, All-in",
        "accuracy": "Flop 0.2% / Turn 0.1% / River 0.05% of pot",
    }


def build_holdemsolver_spec(
    hand: dict[str, Any],
    facts: dict[str, Any] | None = None,
    rake_pct: float = DEFAULT_RAKE_PCT,
    rake_cap_bb: float = DEFAULT_RAKE_CAP_BB,
) -> dict[str, Any]:
    """Build complete HoldemSolver 9-max Cash (5% rake, 5BB cap) setup + Pio ranges for one hand."""
    f = facts or compute_hand_facts(hand)
    hid = int(hand["hid"])
    sb = int(round(hand.get("sb") or 0))
    bb = int(round(hand.get("bb") or 0))
    bbante = int(round(hand.get("bbante") or 0))
    rake_cap_chips = int(round(bb * rake_cap_bb)) if bb > 0 else 0

    players = list(hand.get("players") or [])
    seat_map = {p["seat"]: p for p in players}
    active_flop_seats, roles_map, pre_contrib = _detect_preflop_roles(hand)

    # Sort flop-entering players in exact postflop acting order (SB -> BB -> UTG ... -> BTN)
    ordered_seats = sorted(
        active_flop_seats,
        key=lambda s: POSTFLOP_ORDER.get(_norm_pos(str(seat_map.get(s, {}).get("pos") or "")), 5),
    )

    board_cards = list(hand.get("board") or [])
    flop_str = "".join(board_cards[:3])
    turn_str = "".join(board_cards[:4]) if len(board_cards) >= 4 else ""
    river_str = "".join(board_cards[:5]) if len(board_cards) >= 5 else ""

    flop_street = next((st for st in (f.get("streets") or []) if st.get("street") == "Flop"), None)
    flop_pot_chips = int(flop_street["start_pot"]) if flop_street else int(round(hand.get("pot") or 0))
    flop_pot_bb = round(flop_pot_chips / bb, 1) if bb > 0 else 0.0

    spr_flop = (f.get("spr_by_street") or {}).get("Flop") or {}
    eff_rem_chips = spr_flop.get("effective_remaining")
    eff_rem_bb = round(eff_rem_chips / bb, 1) if (eff_rem_chips is not None and bb > 0) else None
    flop_spr_val = f.get("flop_spr")

    player_specs: list[dict[str, Any]] = []
    for s in ordered_seats:
        p = seat_map.get(s, {})
        pos = _norm_pos(str(p.get("pos") or f"S{s}"))
        role_key, ref_pos = roles_map.get(s, ("open", None))
        role_lbl, pio_rng = _pick_range_for_role(role_key, pos, ref_pos)
        combos, pct = count_pio_combos(pio_rng)
        init_stack = int(round(p.get("stack") or 0))
        inv = pre_contrib.get(s, 0)
        rem_chips = max(0, init_stack - inv) if init_stack > 0 else 0
        rem_bb = round(rem_chips / bb, 1) if (rem_chips > 0 and bb > 0) else None
        role_slug = role_key.replace(" ", "_")
        player_specs.append(
            {
                "seat": s,
                "pos": pos,
                "label": p.get("label") or pos,
                "is_hero": bool(p.get("is_hero")),
                "role_label": role_lbl,
                "init_stack_bb": p.get("stack_bb"),
                "flop_rem_chips": rem_chips,
                "flop_rem_bb": rem_bb,
                "pio_range": pio_rng,
                "combos": combos,
                "pct": pct,
                "filename": f"hand_{hid}_{pos}_{role_slug}_9max_5r5cap_pio.txt",
            }
        )

    sizings = _recommended_tree_sizings(flop_spr_val, max(2, len(player_specs)))

    # Human-readable copyable setup block for fast entry into D:\NLHE Solver
    lines = [
        f"=== HoldemSolver (NLHE Solver) 9-Max Cash 建树参数 | Hand #{hid} ===",
        f"游戏格式: 9-Max NLH Cash Game ({sb}/{bb}" + (f", BB Ante {bbante}" if bbante else "") + ")",
        f"抽水配置: Rake {rake_pct:g}% | Cap {rake_cap_bb:g} BB ({rake_cap_chips:,} 筹码) | No-Flop-No-Drop",
        f"引擎模式: Local CPU（注意：Neural 不支持 9人桌或抽水，务必选 Local）",
        f"底池类型: {f.get('pot_type') or ''}",
        f"有效筹码: {f.get('effective_stack_display') or '未知'}",
    ]
    if flop_str:
        lines.append(
            f"翻牌起点: Board [{flop_str}]"
            + (f" -> Turn [{turn_str}]" if turn_str else "")
            + (f" -> River [{river_str}]" if river_str else "")
        )
        lines.append(
            f"翻牌初底池: {flop_pot_chips:,} ({flop_pot_bb} BB)"
            + (f" | 有效后手: {eff_rem_chips:,} ({eff_rem_bb} BB)" if eff_rem_chips is not None else "")
            + (f" | Flop SPR: {flop_spr_val}" if flop_spr_val is not None else "")
        )
    else:
        lines.append("牌局停在翻前：请在 HoldemSolver Preflop 树中设置 9-Max + 5% Rake + 5BB Cap。")

    lines.append("")
    lines.append("【入翻玩家顺位、后手与 9-Max 5%/5BB Cap 预设范围 (Pio 格式)】")
    for ps in player_specs:
        hero_m = " ★Hero" if ps["is_hero"] else ""
        rem_s = f"{ps['flop_rem_chips']:,} ({ps['flop_rem_bb']} BB)" if ps["flop_rem_bb"] is not None else "未知(请按有效筹码填)"
        lines.append(f"- {ps['label']}{hero_m} | 角色: {ps['role_label']} | 翻牌后手: {rem_s} | {ps['combos']} combos ({ps['pct']}%)")
        lines.append(f"  Range: {ps['pio_range']}")

    lines.append("")
    lines.append("【推荐下注树设置】")
    lines.append(f"- 说明: {sizings['mode_note']}")
    lines.append(f"- Flop : {sizings['flop_bet']}")
    lines.append(f"- Turn : {sizings['turn_bet']}")
    lines.append(f"- River: {sizings['river_bet']}")
    lines.append(f"- 目标精度: {sizings['accuracy']}")

    return {
        "hid": hid,
        "stakes": f"{sb}/{bb}",
        "rake_pct": rake_pct,
        "rake_cap_bb": rake_cap_bb,
        "rake_cap_chips": rake_cap_chips,
        "pot_type": f.get("pot_type") or "",
        "eff_stack_display": f.get("effective_stack_display") or "未知",
        "flop_board": flop_str,
        "turn_board": turn_str,
        "river_board": river_str,
        "flop_pot_chips": flop_pot_chips,
        "flop_pot_bb": flop_pot_bb,
        "eff_rem_chips": eff_rem_chips,
        "eff_rem_bb": eff_rem_bb,
        "flop_spr": flop_spr_val,
        "players": player_specs,
        "sizings": sizings,
        "setup_text": "\n".join(lines),
    }


HOLDEMSOLVER_MODAL_CSS = """
.btn-hs {
  background: #ede9fe; color: #5b21b6; border-color: #c4b5fd;
}
.btn-hs:hover { background: #ddd6fe; border-color: #a78bfa; color: #4c1d95; }
.hs-backdrop {
  position: fixed; inset: 0; z-index: 1000;
  background: rgba(15, 23, 42, .58); backdrop-filter: blur(3px);
  display: none; align-items: center; justify-content: center; padding: 16px;
}
.hs-backdrop.open { display: flex; }
.hs-modal {
  background: #fff; color: #0f172a; border-radius: 16px;
  max-width: 860px; width: 100%; max-height: 88vh; overflow-y: auto;
  box-shadow: 0 24px 55px rgba(15, 23, 42, .32); border: 1px solid #cbd5e1;
}
.hs-head {
  position: sticky; top: 0; z-index: 2;
  background: linear-gradient(135deg, #0f172a 0%, #312e81 100%); color: #fff;
  padding: 16px 20px; display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
}
.hs-head h3 { margin: 0 0 4px; font-size: 16.5px; }
.hs-head-sub { font-size: 12px; color: #c7d2fe; display: flex; flex-wrap: wrap; gap: 8px; }
.hs-close {
  background: rgba(255,255,255,.15); color: #fff; border: 1px solid rgba(255,255,255,.25);
  border-radius: 8px; padding: 4px 10px; font-size: 14px; font-weight: 700; cursor: pointer;
}
.hs-close:hover { background: rgba(255,255,255,.25); }
.hs-body { padding: 16px 20px 20px; }
.hs-meta-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px; margin-bottom: 12px;
}
.hs-kv {
  background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px 10px;
}
.hs-k { font-size: 11px; color: #64748b; font-weight: 700; }
.hs-v { font-size: 13.5px; font-weight: 800; color: #0f172a; margin-top: 2px; }
.hs-toolbar {
  display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px;
  padding-bottom: 12px; border-bottom: 1px solid #e2e8f0;
}
.hs-sec-h { margin: 0 0 8px; font-size: 13px; font-weight: 800; color: #334155; }
.hs-player-card {
  background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px;
  padding: 11px 13px; margin-bottom: 10px;
}
.hs-player-card.hero { border-color: #818cf8; background: #eef2ff; }
.hs-p-top {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
  margin-bottom: 6px;
}
.hs-p-title { font-size: 13.5px; font-weight: 800; color: #0f172a; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.hs-p-btns { display: flex; flex-wrap: wrap; gap: 6px; }
.hs-range-box {
  background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 7px 9px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px;
  color: #1e293b; word-break: break-all; line-height: 1.45;
}
.hs-sizing-box {
  background: #f0fdfa; border: 1px solid #99f6e4; border-radius: 12px;
  padding: 11px 14px; margin-top: 12px; font-size: 12.5px; color: #134e4a;
}
.hs-sizing-box div { margin-bottom: 3px; }
"""

HOLDEMSOLVER_MODAL_HTML = """
<div class="hs-backdrop" id="hsModal" role="dialog" aria-modal="true" aria-label="HoldemSolver 9-Max 本地建树参数">
  <div class="hs-modal">
    <div class="hs-head">
      <div>
        <h3 id="hsTitle">🧮 HoldemSolver 9-Max 本地建树参数</h3>
        <div class="hs-head-sub" id="hsSub">9-Max Cash · Rake 5% · Cap 5 BB · No-Flop-No-Drop · Local 模式</div>
      </div>
      <button type="button" class="hs-close" id="hsCloseBtn">✕ 关闭</button>
    </div>
    <div class="hs-body" id="hsBody"></div>
  </div>
</div>
"""

HOLDEMSOLVER_MODAL_JS = """
  (function() {
    const hsEl = document.getElementById('hsStore');
    const modal = document.getElementById('hsModal');
    if (!hsEl || !modal) return;
    const HS_STORE = JSON.parse(hsEl.textContent || '{}');
    const titleEl = document.getElementById('hsTitle');
    const subEl = document.getElementById('hsSub');
    const bodyEl = document.getElementById('hsBody');

    function hsEsc(s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
    }
    function hsToast(msg) {
      const t = document.getElementById('toast');
      if (!t) return;
      t.textContent = msg; t.classList.add('show');
      clearTimeout(window.__toastT);
      window.__toastT = setTimeout(() => t.classList.remove('show'), 3600);
    }
    function hsDownload(filename, content) {
      const blob = new Blob([content + '\\n'], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    async function hsCopy(text, okMsg) {
      try {
        await navigator.clipboard.writeText(text);
        hsToast(okMsg);
      } catch (_) {
        hsToast('剪贴板复制失败，请使用旁边的「下载 .txt」按钮');
      }
    }

    function openHS(key) {
      const spec = HS_STORE[String(key)];
      if (!spec) { hsToast('未找到该手牌的 HoldemSolver 参数'); return; }
      titleEl.textContent = `🧮 HoldemSolver 9-Max 本地建树 · Hand #${spec.hid}`;
      subEl.innerHTML =
        `<span>级别 ${hsEsc(spec.stakes)}</span>` +
        `<span>· 抽水 ${spec.rake_pct}% / Cap ${spec.rake_cap_bb} BB (${Number(spec.rake_cap_chips || 0).toLocaleString()})</span>` +
        `<span>· No-Flop-No-Drop</span>` +
        `<span>· 请在 HoldemSolver 桌面端选 Local 模式</span>`;

      const boardHtml = spec.flop_board
        ? `${hsEsc(spec.flop_board)}` + (spec.turn_board ? ` → ${hsEsc(spec.turn_board)}` : '') + (spec.river_board ? ` → ${hsEsc(spec.river_board)}` : '')
        : '翻前结束';
      const remStr = spec.eff_rem_bb != null ? `${Number(spec.eff_rem_chips).toLocaleString()} (${spec.eff_rem_bb} BB)` : hsEsc(spec.eff_stack_display);
      const potStr = `${Number(spec.flop_pot_chips || 0).toLocaleString()} (${spec.flop_pot_bb} BB)`;

      let pHtml = '';
      (spec.players || []).forEach((p, idx) => {
        const heroBadge = p.is_hero ? '<span class="badge badge-purple">★ Hero</span>' : '';
        const remP = p.flop_rem_bb != null ? `${Number(p.flop_rem_chips).toLocaleString()} (${p.flop_rem_bb} BB)` : '按有效筹码填';
        pHtml += `
          <div class="hs-player-card ${p.is_hero ? 'hero' : ''}">
            <div class="hs-p-top">
              <div class="hs-p-title">
                <span>${hsEsc(p.label)}</span>${heroBadge}
                <span class="badge">${hsEsc(p.role_label)}</span>
                <span class="muted" style="font-size:12px;font-weight:600">后手 ${hsEsc(remP)} · ${p.combos} combos (${p.pct}%)</span>
              </div>
              <div class="hs-p-btns">
                <button type="button" class="btn btn-sm btn-primary hs-copy-rng" data-pi="${idx}">📋 复制 Pio 范围</button>
                <button type="button" class="btn btn-sm hs-dl-rng" data-pi="${idx}">⬇️ 下载 .txt</button>
              </div>
            </div>
            <div class="hs-range-box">${hsEsc(p.pio_range)}</div>
          </div>`;
      });

      const sz = spec.sizings || {};
      bodyEl.innerHTML = `
        <div class="hs-meta-grid">
          <div class="hs-kv"><div class="hs-k">抽水设置（9-Max Cash）</div><div class="hs-v">${spec.rake_pct}% · Cap ${spec.rake_cap_bb}BB (${Number(spec.rake_cap_chips || 0).toLocaleString()})</div></div>
          <div class="hs-kv"><div class="hs-k">公共牌 Board</div><div class="hs-v mono">${boardHtml}</div></div>
          <div class="hs-kv"><div class="hs-k">翻牌初底池</div><div class="hs-v mono">${potStr}</div></div>
          <div class="hs-kv"><div class="hs-k">翻牌有效后手 / SPR</div><div class="hs-v mono">${remStr}${spec.flop_spr != null ? ' · SPR ' + spec.flop_spr : ''}</div></div>
        </div>
        <div class="hs-toolbar">
          <button type="button" class="btn btn-sm btn-primary" id="hsCopyAll">📋 复制完整建树参数</button>
          <button type="button" class="btn btn-sm" id="hsDlAll">⬇️ 下载完整建树清单 .txt</button>
          ${spec.flop_board ? `<button type="button" class="btn btn-sm" id="hsCopyBoard">🃏 复制 Flop (${hsEsc(spec.flop_board)})</button>` : ''}
          ${spec.river_board ? `<button type="button" class="btn btn-sm" id="hsCopyRiver">🃏 复制全牌面 (${hsEsc(spec.river_board)})</button>` : ''}
          <button type="button" class="btn btn-sm" id="hsDlAllRanges">📦 批量下载全部位置 Pio .txt</button>
        </div>
        <h4 class="hs-sec-h">入翻玩家与 9-Max (5%抽水 · 5BB Cap) 预设起始范围（按翻后行动顺位，直接粘贴进 HoldemSolver Range 框）</h4>
        ${pHtml || '<div class="muted">无入翻玩家范围</div>'}
        <div class="hs-sizing-box">
          <div><strong>🌳 推荐 HoldemSolver Local 下注树：</strong>${hsEsc(sz.mode_note || '')}</div>
          <div><strong>Flop：</strong>${hsEsc(sz.flop_bet || '')}</div>
          <div><strong>Turn：</strong>${hsEsc(sz.turn_bet || '')}</div>
          <div><strong>River：</strong>${hsEsc(sz.river_bet || '')}</div>
          <div><strong>建议求解精度：</strong>${hsEsc(sz.accuracy || '')}</div>
        </div>
      `;

      bodyEl.querySelector('#hsCopyAll').addEventListener('click', () => hsCopy(spec.setup_text, `已复制 Hand #${spec.hid} 完整 HoldemSolver 建树参数`));
      bodyEl.querySelector('#hsDlAll').addEventListener('click', () => {
        hsDownload(`hand_${spec.hid}_holdemsolver_9max_5r5cap.txt`, spec.setup_text);
        hsToast(`已下载 hand_${spec.hid}_holdemsolver_9max_5r5cap.txt`);
      });
      const cb = bodyEl.querySelector('#hsCopyBoard');
      if (cb) cb.addEventListener('click', () => hsCopy(spec.flop_board, `已复制 Flop 牌面：${spec.flop_board}`));
      const cr = bodyEl.querySelector('#hsCopyRiver');
      if (cr) cr.addEventListener('click', () => hsCopy(spec.river_board, `已复制全牌面：${spec.river_board}`));
      bodyEl.querySelector('#hsDlAllRanges').addEventListener('click', () => {
        (spec.players || []).forEach((p, i) => setTimeout(() => hsDownload(p.filename, p.pio_range), i * 180));
        hsToast(`已开始下载 ${(spec.players || []).length} 个位置的 Pio .txt 范围文件`);
      });
      bodyEl.querySelectorAll('.hs-copy-rng').forEach(btn => {
        btn.addEventListener('click', () => {
          const p = spec.players[Number(btn.dataset.pi)];
          hsCopy(p.pio_range, `已复制 ${p.label} (${p.role_label}) Pio 范围，可直接粘贴进 HoldemSolver`);
        });
      });
      bodyEl.querySelectorAll('.hs-dl-rng').forEach(btn => {
        btn.addEventListener('click', () => {
          const p = spec.players[Number(btn.dataset.pi)];
          hsDownload(p.filename, p.pio_range);
          hsToast(`已下载 ${p.filename}`);
        });
      });

      modal.classList.add('open');
    }

    document.querySelectorAll('.open-hs-btn').forEach(btn => {
      btn.addEventListener('click', () => openHS(btn.dataset.hsKey));
    });
    document.getElementById('hsCloseBtn').addEventListener('click', () => modal.classList.remove('open'));
    modal.addEventListener('click', e => { if (e.target === modal) modal.classList.remove('open'); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') modal.classList.remove('open'); });
  })();
"""

