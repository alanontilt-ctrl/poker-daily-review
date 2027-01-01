"""Deterministic poker hand facts & Texas Hold'em evaluator.

Pre-computes objective, code-verified fields so the LLM reviewer never hallucinates
effective stack depths, Flop SPR, pot sizes before actions, board textures, kicker
rankings, beating hand categories, or showdown status.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from typing import Any

RANK_VAL = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8,
    "9": 9, "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14,
}
VAL_RANK = {v: k for k, v in RANK_VAL.items()}
SUIT_ZH = {"s": "黑桃♠", "h": "红桃♥", "d": "方块♦", "c": "梅花♣"}
SUIT_SYM = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}


def _fmt_num(val: float | int) -> str:
    if isinstance(val, float) and not val.is_integer():
        return f"{val:,.1f}"
    return f"{int(round(val)):,}"


def _pretty_card(card: str) -> str:
    if len(card) != 2:
        return card
    return f"{card[0].upper()}{SUIT_SYM.get(card[1].lower(), card[1])}"


def _parse_card(card: str) -> tuple[int, str] | None:
    if not card or len(card) != 2:
        return None
    r = RANK_VAL.get(card[0].upper())
    s = card[1].lower()
    if r is None or s not in SUIT_SYM:
        return None
    return (r, s)


def _eval_5cards(cards5: tuple[tuple[int, str], ...]) -> tuple[int, tuple[int, ...]]:
    """Standard 5-card poker hand evaluator.

    Category ranks:
      8: Straight Flush
      7: Four of a Kind
      6: Full House
      5: Flush
      4: Straight
      3: Three of a Kind
      2: Two Pair
      1: One Pair
      0: High Card
    """
    ranks = sorted((c[0] for c in cards5), reverse=True)
    suits = [c[1] for c in cards5]
    is_flush = len(set(suits)) == 1

    unique_ranks = sorted(set(ranks), reverse=True)
    is_straight = False
    straight_high = 0
    if len(unique_ranks) == 5:
        if unique_ranks[0] - unique_ranks[4] == 4:
            is_straight = True
            straight_high = unique_ranks[0]
        elif unique_ranks == [14, 5, 4, 3, 2]:
            is_straight = True
            straight_high = 5

    counts = Counter(ranks)
    groups = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    pattern = tuple(g[1] for g in groups)
    ordered_ranks = tuple(g[0] for g in groups)

    if is_straight and is_flush:
        return (8, (straight_high,))
    if pattern == (4, 1):
        return (7, ordered_ranks)
    if pattern == (3, 2):
        return (6, ordered_ranks)
    if is_flush:
        return (5, tuple(ranks))
    if is_straight:
        return (4, (straight_high,))
    if pattern == (3, 1, 1):
        return (3, ordered_ranks)
    if pattern == (2, 2, 1):
        return (2, ordered_ranks)
    if pattern == (2, 1, 1, 1):
        return (1, ordered_ranks)
    return (0, tuple(ranks))


def _best_nlh_hand(cards: list[tuple[int, str]]) -> tuple[int, tuple[int, ...]] | None:
    if len(cards) < 5:
        return None
    best: tuple[int, tuple[int, ...]] | None = None
    for comb in itertools.combinations(cards, 5):
        score = _eval_5cards(comb)
        if best is None or score > best:
            best = score
    return best


def analyze_board_texture(board_cards: list[str]) -> dict[str, Any]:
    """Deterministically compute objective board texture facts."""
    parsed = [c for c in (_parse_card(x) for x in board_cards) if c is not None]
    if not parsed:
        return {
            "cards": [],
            "summary": "翻前结束（未发出公共牌）",
            "is_paired": False,
            "flush_possible": False,
            "flush_suit": None,
            "four_flush": False,
            "straight_possible": False,
            "four_straight": False,
            "straight_combos_examples": [],
        }

    ranks = sorted([r for r, _ in parsed], reverse=True)
    rank_counts = Counter(ranks)
    suit_counts = Counter(s for _, s in parsed)

    # Pairedness
    pairs = sorted([r for r, cnt in rank_counts.items() if cnt == 2], reverse=True)
    trips = sorted([r for r, cnt in rank_counts.items() if cnt == 3], reverse=True)
    quads = sorted([r for r, cnt in rank_counts.items() if cnt == 4], reverse=True)
    is_paired = bool(pairs or trips or quads)
    if quads:
        pair_txt = f"公共牌四条 {VAL_RANK[quads[0]]}"
    elif trips and pairs:
        pair_txt = f"公共牌自带葫芦（{VAL_RANK[trips[0]]} 三条 + {VAL_RANK[pairs[0]]} 对子）"
    elif trips:
        pair_txt = f"公共牌三条 {VAL_RANK[trips[0]]}"
    elif len(pairs) >= 2:
        pair_txt = f"双公对面（{VAL_RANK[pairs[0]]} 对 + {VAL_RANK[pairs[1]]} 对）"
    elif len(pairs) == 1:
        pair_txt = f"公对面（对 {VAL_RANK[pairs[0]]}）"
    else:
        pair_txt = "无公对"

    # Suit texture
    top_suit, top_suit_cnt = suit_counts.most_common(1)[0]
    flush_possible = top_suit_cnt >= 3
    four_flush = top_suit_cnt >= 4
    if top_suit_cnt >= 5:
        suit_txt = f"五张同花面（公共牌已成 {SUIT_ZH[top_suit]} 同花）"
    elif top_suit_cnt == 4:
        suit_txt = f"四张同花面（{SUIT_ZH[top_suit]} 已有4张，单张同花色即成花）"
    elif top_suit_cnt == 3:
        suit_txt = f"三张同花面（{SUIT_ZH[top_suit]} 已有3张，存在成花可能）"
    elif top_suit_cnt == 2:
        two_suits = [SUIT_ZH[s] for s, cnt in suit_counts.items() if cnt == 2]
        suit_txt = f"双花听牌面（{'/'.join(two_suits)} 听花，尚无成花）"
    else:
        suit_txt = "彩虹面（无同花听牌）"

    # Straight possibilities (windows A-5 .. T-A)
    board_rank_set = set(ranks)
    windows = [
        [14, 2, 3, 4, 5],
        [2, 3, 4, 5, 6],
        [3, 4, 5, 6, 7],
        [4, 5, 6, 7, 8],
        [5, 6, 7, 8, 9],
        [6, 7, 8, 9, 10],
        [7, 8, 9, 10, 11],
        [8, 9, 10, 11, 12],
        [9, 10, 11, 12, 13],
        [10, 11, 12, 13, 14],
    ]
    straight_examples: list[str] = []
    one_card_straights: list[str] = []
    for w in reversed(windows):
        present = [r for r in w if r in board_rank_set]
        missing = [r for r in w if r not in board_rank_set]
        if len(present) >= 4:
            if len(missing) == 1:
                one_card_straights.append(VAL_RANK[missing[0]])
            elif len(missing) == 0:
                one_card_straights.append("牌面自带顺子")
        elif len(present) == 3 and len(missing) == 2:
            combo = f"{VAL_RANK[max(missing)]}{VAL_RANK[min(missing)]}"
            if combo not in straight_examples:
                straight_examples.append(combo)

    four_straight = bool(one_card_straights)
    straight_possible = bool(four_straight or straight_examples)
    if four_straight:
        st_txt = f"四连张成顺面（单张 {'/'.join(dict.fromkeys(one_card_straights))} 即可成顺）"
    elif straight_examples:
        st_txt = f"存在两张成顺可能（如 {', '.join(straight_examples[:4])}）"
    else:
        st_txt = "无现成顺子可能"

    high_txt = f"{VAL_RANK[ranks[0]]}高面"
    summary = f"{high_txt} · {pair_txt} · {suit_txt} · {st_txt}"
    return {
        "cards": [_pretty_card(x) for x in board_cards],
        "summary": summary,
        "is_paired": is_paired,
        "flush_possible": flush_possible,
        "flush_suit": top_suit if flush_possible else None,
        "four_flush": four_flush,
        "straight_possible": straight_possible,
        "four_straight": four_straight,
        "straight_combos_examples": straight_examples[:5],
    }


def evaluate_hero_hand(
    hero_cards: list[str],
    board_cards: list[str],
    game_name: str,
) -> dict[str, Any]:
    """Deterministically evaluate Hero's exact hand category, kicker accuracy,
    flush/blocker facts, and objective list of beating hand categories.
    """
    if not hero_cards:
        return {
            "category": "未知（未记录 Hero 底牌）",
            "kicker_verified": "无",
            "blockers_and_draws": [],
            "beating_hand_categories": [],
        }

    if "PLO" in game_name.upper() or len(hero_cards) != 2:
        return {
            "category": f"{game_name} 底牌 {' '.join(_pretty_card(c) for c in hero_cards)}（奥马哈须严格使用2张手牌+3张公共牌）",
            "kicker_verified": "非德州两张牌结构",
            "blockers_and_draws": [],
            "beating_hand_categories": ["需结合奥马哈两张底牌规则核验成花/顺子/葫芦"],
        }

    if len(board_cards) < 3:
        h_parsed = [c for c in (_parse_card(x) for x in hero_cards) if c is not None]
        if len(h_parsed) == 2:
            (r1, s1), (r2, s2) = sorted(h_parsed, key=lambda x: x[0], reverse=True)
            if r1 == r2:
                cat = f"翻前口袋对子 {VAL_RANK[r1]}{VAL_RANK[r2]}"
            else:
                suited = "同花" if s1 == s2 else "杂色"
                cat = f"翻前 {VAL_RANK[r1]}{VAL_RANK[r2]}（{suited}）"
        else:
            cat = "翻前结束"
        return {
            "category": cat,
            "kicker_verified": "翻前无公共牌",
            "blockers_and_draws": [],
            "beating_hand_categories": [],
        }

    h_parsed = [c for c in (_parse_card(x) for x in hero_cards) if c is not None]
    b_parsed = [c for c in (_parse_card(x) for x in board_cards) if c is not None]
    if len(h_parsed) < 2:
        raw_disp = " ".join(_pretty_card(c) for c in hero_cards)
        return {
            "category": f"底牌信息不完整（记录为 {raw_disp}，含未知占位符）",
            "kicker_verified": "底牌不完整，无法校验踢脚",
            "blockers_and_draws": [],
            "beating_hand_categories": ["底牌信息不完整，无法确定完整牌力排序"],
        }
    if len(b_parsed) < 3:
        return {
            "category": "公共牌信息不完整",
            "kicker_verified": "无",
            "blockers_and_draws": [],
            "beating_hand_categories": [],
        }
    score = _best_nlh_hand(h_parsed + b_parsed)
    if score is None:
        return {
            "category": "牌数不足",
            "kicker_verified": "无",
            "blockers_and_draws": [],
            "beating_hand_categories": [],
        }

    cat_id, tb = score
    h_ranks = sorted([r for r, _ in h_parsed], reverse=True)
    h_suits = [s for _, s in h_parsed]
    b_ranks = sorted([r for r, _ in b_parsed], reverse=True)
    b_rank_counts = Counter(b_ranks)
    b_suit_counts = Counter(s for _, s in b_parsed)
    is_pocket_pair = h_ranks[0] == h_ranks[1]

    board_info = analyze_board_texture(board_cards)
    kicker_note = "不适用"

    if cat_id == 8:
        cat_label = f"同花顺（{VAL_RANK[tb[0]]}高）"
    elif cat_id == 7:
        cat_label = f"四条 {VAL_RANK[tb[0]]}"
    elif cat_id == 6:
        cat_label = f"葫芦（{VAL_RANK[tb[0]]} 满 {VAL_RANK[tb[1]]}）"
    elif cat_id == 5:
        cat_label = f"同花（{VAL_RANK[tb[0]]}高同花）"
    elif cat_id == 4:
        cat_label = f"顺子（{VAL_RANK[tb[0]]}高顺）"
    elif cat_id == 3:
        trip_r = tb[0]
        if is_pocket_pair and h_ranks[0] == trip_r:
            cat_label = f"暗三（Set {VAL_RANK[trip_r]}）"
            kicker_note = "手持口袋对击中暗三"
        elif b_rank_counts[trip_r] == 2:
            kicker_r = h_ranks[1] if h_ranks[0] == trip_r else h_ranks[0]
            max_avail_k = max(r for r in range(14, 1, -1) if r != trip_r)
            if kicker_r == max_avail_k:
                kicker_note = f"踢脚 {VAL_RANK[kicker_r]} 为理论顶踢脚（不存在更大单张踢脚）"
                cat_label = f"明三条 {VAL_RANK[trip_r]} 顶踢脚（踢脚 {VAL_RANK[kicker_r]}）"
            else:
                kicker_note = f"踢脚 {VAL_RANK[kicker_r]} 非顶踢脚（存在 {VAL_RANK[max_avail_k]} 等更大踢脚）"
                cat_label = f"明三条 {VAL_RANK[trip_r]}（踢脚 {VAL_RANK[kicker_r]}，非顶踢脚）"
        else:
            cat_label = f"公共牌三条 {VAL_RANK[trip_r]}（仅高牌踢脚）"
    elif cat_id == 2:
        hi_p, lo_p = tb[0], tb[1]
        if not is_pocket_pair and h_ranks[0] in b_rank_counts and h_ranks[1] in b_rank_counts:
            cat_label = f"真两对（{VAL_RANK[hi_p]} 与 {VAL_RANK[lo_p]} 两对）"
        elif is_pocket_pair:
            cat_label = f"口袋对 {VAL_RANK[h_ranks[0]]} 搭配公共牌公对（两对）"
        else:
            cat_label = f"单张配对搭配公共牌公对（{VAL_RANK[hi_p]} 与 {VAL_RANK[lo_p]} 两对）"
    elif cat_id == 1:
        pair_r = tb[0]
        unique_b = sorted(set(b_ranks), reverse=True)
        if b_rank_counts[pair_r] >= 2:
            cat_label = f"公共牌公对 {VAL_RANK[pair_r]}（手牌未成对，高牌 {VAL_RANK[h_ranks[0]]} 踢脚）"
        elif is_pocket_pair:
            if pair_r > unique_b[0]:
                cat_label = f"超对（Overpair {VAL_RANK[pair_r]}{VAL_RANK[pair_r]}）"
            elif len(unique_b) >= 2 and pair_r > unique_b[1]:
                cat_label = f"次高口袋对（{VAL_RANK[pair_r]}{VAL_RANK[pair_r]}，低于牌面顶牌 {VAL_RANK[unique_b[0]]}）"
            else:
                cat_label = f"中低口袋对（{VAL_RANK[pair_r]}{VAL_RANK[pair_r]}）"
        else:
            kicker_r = h_ranks[1] if h_ranks[0] == pair_r else h_ranks[0]
            if pair_r == unique_b[0]:
                # STRICT KICKER VERIFICATION: top kicker ONLY if no higher non-pair card exists!
                max_avail_k = max(r for r in range(14, 1, -1) if r != pair_r)
                if kicker_r == max_avail_k:
                    kicker_note = f"顶踢脚已校验（牌面顶牌 {VAL_RANK[pair_r]}，理论最大踢脚为 {VAL_RANK[max_avail_k]}）"
                    cat_label = f"顶对顶踢脚（顶对 {VAL_RANK[pair_r]}，踢脚 {VAL_RANK[kicker_r]}）"
                else:
                    kicker_note = f"非顶踢脚（踢脚 {VAL_RANK[kicker_r]} 小于可能存在的 {VAL_RANK[max_avail_k]} 踢脚）"
                    cat_label = f"顶对（顶对 {VAL_RANK[pair_r]}，踢脚 {VAL_RANK[kicker_r]}，非顶踢脚）"
            elif len(unique_b) >= 2 and pair_r == unique_b[1]:
                cat_label = f"中对（中对 {VAL_RANK[pair_r]}，踢脚 {VAL_RANK[kicker_r]}）"
            else:
                cat_label = f"底对（底对 {VAL_RANK[pair_r]}，踢脚 {VAL_RANK[kicker_r]}）"
    else:
        cat_label = f"高牌（{VAL_RANK[h_ranks[0]]} 高）"

    # Blockers & draws
    blockers: list[str] = []
    for suit, cnt in b_suit_counts.items():
        if cnt >= 2:
            hero_of_suit = [r for r, s in h_parsed if s == suit]
            if cnt >= 3 and len(hero_of_suit) == 1 and cat_id < 5:
                r_hi = hero_of_suit[0]
                blockers.append(
                    f"持有单张 {SUIT_ZH[suit]} {VAL_RANK[r_hi]}（阻断部分 {SUIT_ZH[suit]} 同花，但自身未成同花）"
                )
            elif cnt >= 3 and len(hero_of_suit) == 0:
                blockers.append(f"无 {SUIT_ZH[suit]} 花色（不阻断对手 {SUIT_ZH[suit]} 同花）")
            elif cnt == 2 and len(hero_of_suit) == 2 and len(board_cards) < 5:
                blockers.append(f"持有 {SUIT_ZH[suit]} 同花听牌（4张同花）")
            elif cnt == 3 and len(hero_of_suit) == 1 and len(board_cards) < 5:
                blockers.append(f"持有 {SUIT_ZH[suit]} 单张同花听牌")

    # Objective beating hand categories (strictly stronger than Hero's exact hand on this board)
    beating: list[str] = []
    if board_info["is_paired"] and cat_id < 7:
        beating.append("四条（若对手持有与公对相同的口袋对）")
    if board_info["is_paired"] and cat_id < 6:
        beating.append("葫芦（公共牌已成对，任何暗三或匹配公对的两对组合）")
    if board_info["flush_possible"] and cat_id < 5:
        fs = board_info["flush_suit"]
        beating.append(f"{SUIT_ZH.get(fs or '', '')}同花（牌面已有3张及以上同花）")
    elif board_info["flush_possible"] and cat_id == 5 and tb[0] < 14:
        beating.append("更高高张的同花")
    if board_info["straight_possible"] and cat_id < 4:
        ex = f"（如 {', '.join(board_info['straight_combos_examples'][:3])}）" if board_info["straight_combos_examples"] else ""
        beating.append(f"顺子{ex}")
    elif board_info["straight_possible"] and cat_id == 4:
        beating.append("更高端顺子（若存在更高连张组合）")
    if cat_id < 3:
        beating.append("暗三 / 明三条")
    elif cat_id == 3:
        beating.append("更大暗三 / 更大踢脚三条")
    if cat_id < 2:
        beating.append("两对（公共牌组合出的任意两对）")
    elif cat_id == 2:
        beating.append("更大两对")
    if cat_id == 1:
        beating.append("更大超对或更大踢脚的顶对")
    if cat_id == 0:
        beating.append("任意成对或更大高牌")

    return {
        "category": cat_label,
        "kicker_verified": kicker_note,
        "blockers_and_draws": blockers,
        "beating_hand_categories": beating,
    }


def interpret_villain_notes(players: list[dict[str, Any]], hero_seat: int | None) -> list[dict[str, str]]:
    """Map opponent nickname/note keywords to strict, consistent behavioral meanings."""
    rules = [
        (r"(nit|omc|tight|rock|紧|谨慎|保守|不支付)", "偏紧/谨慎型备注：范围通常较强，面对重注弃牌率偏高、不易轻率支付（讨论剥削时应关注价值注尺度是否过重或是否存在诈唬空间，不得反向假定其不弃牌）。"),
        (r"(calling\s*station|station|\bcs\b|跟注站|支付|爱跟)", "跟注站型备注：弃牌率偏低、倾向用边缘成牌支付（适合薄价值下注、慎用多街纯诈唬）。"),
        (r"(tilt|上头|情绪)", "情绪化/上头型备注：可能出现入池过宽、过度挤压或非理性激进下注（需结合具体牌面与尺度验证其激进偏向）。"),
        (r"(maniac|lag|aggro|疯|松凶|激进)", "松凶/高侵略性备注：开池、3-bet 或翻后加注/诈唬频率可能高于均衡。"),
        (r"(fish|whale|rec|鱼|老板|娱乐)", "娱乐玩家备注：翻前入池范围偏宽，翻后尺度或弃牌/跟注频率可能显著偏离求解器均衡。"),
        (r"(try\s*hard|\breg\b|pro|常客|职业)", "常客玩家备注：更熟悉常规尺度与位置博弈，可能会主动利用范围优势施压或攻击弱范围。"),
    ]
    notes: list[dict[str, str]] = []
    for p in players:
        if p.get("seat") == hero_seat:
            continue
        raw_name = str(p.get("name") or "").strip()
        pos = str(p.get("pos") or "")
        if not raw_name or raw_name.lower() == pos.lower():
            continue
        matched: list[str] = []
        low = raw_name.lower()
        for pattern, meaning in rules:
            if re.search(pattern, low):
                matched.append(meaning)
        notes.append(
            {
                "player": p.get("label") or f"{pos} ({raw_name})",
                "raw_note": raw_name,
                "meaning": " ".join(matched)
                if matched
                else "无明确行为特征备注（仅为玩家昵称，严禁凭空臆测其打法倾向）。",
            }
        )
    return notes


def compute_hand_facts(hand: dict[str, Any]) -> dict[str, Any]:
    """Compute the full code-verified structured facts object for any parsed hand dict."""
    bb = int(round(hand.get("bb") or 0))
    sb = int(round(hand.get("sb") or 0))
    bbante = int(round(hand.get("bbante") or 0))
    players = list(hand.get("players") or [])
    streets = list(hand.get("streets") or [])
    board = list(hand.get("board") or [])
    seat_map = {p["seat"]: p for p in players}

    # Focal player (Hero)
    hero = next((p for p in players if p.get("is_hero") and p.get("cards")), None)
    if hero is None:
        hero = next((p for p in players if p.get("cards")), None)
    if hero is None:
        hero = next((p for p in players if p.get("is_hero")), None)
    hero_seat = hero["seat"] if hero else None

    # Track per-street contributions, folds, preflop investment, showdown reveals
    preflop_invested: dict[int, int] = {}
    total_invested: dict[int, int] = {}
    voluntary_seats: set[int] = set()
    active_seats: set[int] = {p["seat"] for p in players}
    flop_seats: set[int] = set()
    shown_seats: set[int] = set()
    mucked_seats: set[int] = set()
    has_straddle = False
    flop_start_pot = 0

    streets_structured: list[dict[str, Any]] = []
    for st in streets:
        st_key = str(st.get("key") or "pre")
        if st_key == "f":
            flop_seats = set(active_seats)
            flop_start_pot = int(round(st.get("pot_start") or 0))

        st_contrib: dict[int, int] = {}
        st_actions_desc: list[str] = []
        for ev in st.get("events") or []:
            s = int(ev.get("seat") or 0)
            code = str(ev.get("code") or "").lower()
            amt = int(round(ev.get("amount") or 0))
            if code in {"str", "straddle"}:
                has_straddle = True
            if code in {"c", "ca", "r", "ra", "b", "ba", "ai", "str", "straddle"}:
                voluntary_seats.add(s)
            if code == "f":
                active_seats.discard(s)
            elif code == "show":
                shown_seats.add(s)
            elif code == "muck":
                mucked_seats.add(s)

            if code in {"ante", "bba"}:
                total_invested[s] = total_invested.get(s, 0) + amt
                if st_key == "pre":
                    preflop_invested[s] = preflop_invested.get(s, 0) + amt
            elif code in {"sb", "bb", "tb", "str", "straddle", "c", "ca", "b", "ba", "r", "ra", "ai"}:
                prev = st_contrib.get(s, 0)
                delta = max(0, amt - prev)
                st_contrib[s] = max(prev, amt)
                total_invested[s] = total_invested.get(s, 0) + delta
                if st_key == "pre":
                    preflop_invested[s] = preflop_invested.get(s, 0) + delta

            ev_txt = str(ev.get("text") or "").strip()
            if ev_txt:
                st_actions_desc.append(ev_txt)

        if st_key in {"pre", "f", "t", "r"}:
            st_pot_start = int(round(st.get("pot_start") or 0))
            st_pot_end = int(round(st.get("pot_end") or 0))
            streets_structured.append(
                {
                    "street": {"pre": "Preflop", "f": "Flop", "t": "Turn", "r": "River"}[st_key],
                    "board": [_pretty_card(c) for c in (st.get("board") or [])],
                    "start_pot": st_pot_start,
                    "start_pot_text": f"{_fmt_num(st_pot_start)} ({round(st_pot_start / bb, 1)}bb)" if bb > 0 else _fmt_num(st_pot_start),
                    "end_pot": st_pot_end,
                    "end_pot_text": f"{_fmt_num(st_pot_end)} ({round(st_pot_end / bb, 1)}bb)" if bb > 0 else _fmt_num(st_pot_end),
                    "actions": st_actions_desc,
                }
            )

    # Exact Effective Stack calculation (strict Constraint #2: never cite deeper stack alone!)
    key_seats = flop_seats if len(flop_seats) >= 2 else (voluntary_seats if len(voluntary_seats) >= 2 else set(seat_map.keys()))
    known_key_stacks = {
        s: int(round(seat_map[s].get("stack") or 0))
        for s in key_seats
        if s in seat_map and int(round(seat_map[s].get("stack") or 0)) > 0
    }

    eff_stack_chips: int | None = None
    eff_stack_bb: float | None = None
    eff_stack_detail = "未知（未记录双方筹码）"
    stack_depth_bucket = "未知"

    if len(known_key_stacks) >= 2:
        if hero_seat in known_key_stacks:
            hero_st = known_key_stacks[hero_seat]
            opp_stacks = [v for s, v in known_key_stacks.items() if s != hero_seat]
            max_opp = max(opp_stacks)
            min_opp = min(opp_stacks)
            eff_stack_chips = min(hero_st, max_opp)
            eff_stack_bb = round(eff_stack_chips / bb, 1) if bb > 0 else None
            if min_opp < eff_stack_chips and bb > 0:
                eff_stack_detail = (
                    f"{_fmt_num(eff_stack_chips)} ({eff_stack_bb} BB，对覆盖对手；"
                    f"对短码对手有效筹码为 {_fmt_num(min_opp)} / {round(min_opp / bb, 1)} BB)"
                )
            else:
                eff_stack_detail = f"{_fmt_num(eff_stack_chips)} ({eff_stack_bb} BB)"
        else:
            eff_stack_chips = min(known_key_stacks.values())
            eff_stack_bb = round(eff_stack_chips / bb, 1) if bb > 0 else None
            eff_stack_detail = f"{_fmt_num(eff_stack_chips)} ({eff_stack_bb} BB)"
    elif len(known_key_stacks) == 1:
        only_s, only_v = next(iter(known_key_stacks.items()))
        only_lbl = seat_map[only_s].get("label") or f"Seat {only_s}"
        bb_note = f"{round(only_v / bb, 1)} BB" if bb > 0 else _fmt_num(only_v)
        eff_stack_detail = f"未知（仅记录 {only_lbl} 单方筹码 {bb_note}，缺失对手筹码，无法确认有效筹码）"

    if eff_stack_bb is not None:
        if eff_stack_bb < 50:
            stack_depth_bucket = "偏浅 (<50bb)"
        elif eff_stack_bb <= 120:
            stack_depth_bucket = "中常规 (50-120bb)"
        else:
            stack_depth_bucket = "深筹 (>120bb)"

    # Exact Flop SPR (effective remaining stack at start of Flop / Flop start_pot)
    flop_spr: float | None = None
    flop_spr_text = "未知（翻前结束或筹码缺失）"
    if flop_start_pot > 0 and len(known_key_stacks) >= 2:
        rem_map = {
            s: max(0, st_chips - preflop_invested.get(s, 0))
            for s, st_chips in known_key_stacks.items()
            if s in flop_seats
        }
        if len(rem_map) >= 2:
            if hero_seat in rem_map:
                eff_flop_rem = min(rem_map[hero_seat], max(v for s, v in rem_map.items() if s != hero_seat))
            else:
                eff_flop_rem = min(rem_map.values())
            flop_spr = round(eff_flop_rem / flop_start_pot, 2)
            flop_spr_text = f"{flop_spr}（翻牌前有效后手 {_fmt_num(eff_flop_rem)} / 翻牌起始底池 {_fmt_num(flop_start_pot)}）"
    elif not flop_seats:
        flop_spr_text = "不适用（翻前结束）"

    # Strict Showdown Type (Constraint #2: ONLY '完整摊牌' if BOTH sides revealed cards!)
    is_decision = bool(hand.get("is_decision_point"))
    winners = hand.get("winners") or []
    revealed_at_sd = {
        s
        for s in active_seats
        if s in shown_seats or (len(active_seats) >= 2 and bool(seat_map.get(s, {}).get("cards")) and s not in mucked_seats)
    }
    if is_decision:
        showdown_type = "未完结决策点（记录停在下注处，无摊牌结果）"
        showdown_short = "未完结决策点"
    elif len(active_seats) < 2:
        showdown_type = "弃牌结束（未到摊牌）"
        showdown_short = "弃牌结束"
    elif len(revealed_at_sd) >= 2:
        showdown_type = "完整摊牌（双方均亮牌）"
        showdown_short = "完整摊牌"
    elif len(revealed_at_sd) == 1 or len(shown_seats) == 1:
        showdown_type = "单方亮牌（对手盖牌，非完整摊牌）"
        showdown_short = "单方亮牌"
    else:
        showdown_type = "摊牌信息不完整（未亮出双方底牌）"
        showdown_short = "摊牌未知"

    # Board texture facts (final board + per-street changes)
    final_board_facts = analyze_board_texture(board)
    board_by_street = {}
    if len(board) >= 3:
        board_by_street["Flop"] = analyze_board_texture(board[:3])["summary"]
    if len(board) >= 4:
        board_by_street["Turn"] = analyze_board_texture(board[:4])["summary"]
    if len(board) >= 5:
        board_by_street["River"] = final_board_facts["summary"]

    # Hero exact hand evaluation
    hero_eval = evaluate_hero_hand(
        list(hero.get("cards") or []) if hero else [],
        board,
        str(hand.get("game_name") or "NL Holdem"),
    )

    # Stake & rules context
    stake_context = {
        "stakes": f"{sb}/{bb}",
        "game_format": f"{hand.get('game_type') or 'NL Holdem Cash Game'} · {hand.get('seats') or 9}人桌（实际{hand.get('active_players') or len(players)}人在座）",
        "currency": "未知（PokerBankrollTracker 公开页面未标注币种）",
        "rake": "未知（页面未记录抽水比例与封顶）",
        "ante": f"BB Ante {bbante}" if bbante > 0 else "无记录（默认无 Ante 或未知）",
        "straddle": "存在 Straddle" if has_straddle else "无记录",
    }

    villain_notes = interpret_villain_notes(players, hero_seat)

    return {
        "hid": hand.get("hid"),
        "hero_label": hero.get("label") if hero else "未知",
        "hero_cards_pretty": [_pretty_card(c) for c in (hero.get("cards") or [])] if hero else [],
        "effective_stack_bb": eff_stack_bb,
        "effective_stack_display": f"{eff_stack_bb} BB · {stack_depth_bucket}" if eff_stack_bb is not None else eff_stack_detail,
        "effective_stack_detail": eff_stack_detail,
        "stack_depth_bucket": stack_depth_bucket,
        "flop_spr": flop_spr,
        "flop_spr_display": str(flop_spr) if flop_spr is not None else ("不适用" if not flop_seats else "未知"),
        "flop_spr_text": flop_spr_text,
        "showdown_type": showdown_type,
        "showdown_short": showdown_short,
        "stake_context": stake_context,
        "villain_note_meaning": villain_notes,
        "board_texture_facts": {
            "final_board": final_board_facts,
            "by_street": board_by_street,
        },
        "hero_hand_category": hero_eval,
        "streets": streets_structured,
        "final_pot": int(round(hand.get("pot") or 0)),
        "final_pot_bb": hand.get("pot_bb"),
        "winners": winners,
    }
