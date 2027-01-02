"""Deterministic poker hand facts & Texas Hold'em math engine (v2).

Pre-computes objective, code-verified fields so the LLM focuses 100% on range logic
and tactical reasoning instead of arithmetic:
  - effective_stack_bb & stack_depth_bucket (<50bb / 50-120bb / >120bb)
  - Exact Flop / Turn / River SPR (`spr_by_street`)
  - Exact preflop pot classification (`SRP`, `ISO Pot`, `Limp-3bet`, `3BP`, `4BP`, `Squeeze`, `HU` vs `Multiway`)
  - Exact postflop relative position (`IP`, `OOP`, `Multiway Mid`)
  - Per-action exact math: `pot_before`, `bet_pct_pot`, `required_equity_pct`, `mdf_pct`
  - Pot discrepancy audit (`final_pot` vs cumulative tracked actions)
  - Exact 5-to-7 card Texas Hold'em evaluator with verified top-kicker & top-two-pair beating bounds
  - Exact flush & straight blocker detection
  - Strict showdown_type classification & knowledge-base player profile enrichment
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

# Standard postflop acting order (lower index acts earlier -> OOP; higher index -> IP)
POSTFLOP_ORDER = {
    "SB": 0, "BB": 1, "STR": 2, "UTG": 3, "UTG1": 4, "UTG+1": 4,
    "UTG2": 5, "UTG+2": 5, "EP": 3, "EP1": 4, "EP2": 5,
    "MP": 6, "MP1": 6, "MP2": 7, "LJ": 8, "HJ": 9, "CO": 10, "BU": 11, "BTN": 11,
}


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
    """Standard 5-card poker hand evaluator (0=High Card .. 8=Straight Flush)."""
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
            "is_monotone": False,
            "straight_possible": False,
            "four_straight": False,
            "straight_combos_examples": [],
            "straight_needed_ranks": [],
        }

    ranks = sorted([r for r, _ in parsed], reverse=True)
    rank_counts = Counter(ranks)
    suit_counts = Counter(s for _, s in parsed)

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

    top_suit, top_suit_cnt = suit_counts.most_common(1)[0]
    flush_possible = top_suit_cnt >= 3
    four_flush = top_suit_cnt >= 4
    is_monotone = len(parsed) == 3 and top_suit_cnt == 3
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
    needed_ranks: set[int] = set()
    for w in reversed(windows):
        present = [r for r in w if r in board_rank_set]
        missing = [r for r in w if r not in board_rank_set]
        if len(present) >= 4:
            if len(missing) == 1:
                one_card_straights.append(VAL_RANK[missing[0]])
                needed_ranks.add(missing[0])
            elif len(missing) == 0:
                one_card_straights.append("牌面自带顺子")
        elif len(present) == 3 and len(missing) == 2:
            combo = f"{VAL_RANK[max(missing)]}{VAL_RANK[min(missing)]}"
            if combo not in straight_examples:
                straight_examples.append(combo)
            needed_ranks.update(missing)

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
        "is_monotone": is_monotone,
        "straight_possible": straight_possible,
        "four_straight": four_straight,
        "straight_combos_examples": straight_examples[:5],
        "straight_needed_ranks": sorted(needed_ranks, reverse=True),
    }


def evaluate_hero_hand(
    hero_cards: list[str],
    board_cards: list[str],
    game_name: str,
) -> dict[str, Any]:
    """Deterministically evaluate Hero's exact hand category, verified kicker accuracy,
    flush & straight blockers, and mathematically exact beating hand categories.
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
    b_ranks = sorted([r for r, _ in b_parsed], reverse=True)
    unique_b = sorted(set(b_ranks), reverse=True)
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
            if len(unique_b) >= 2 and (hi_p, lo_p) == (unique_b[0], unique_b[1]):
                cat_label = f"顶两对（{VAL_RANK[hi_p]} 与 {VAL_RANK[lo_p]} 顶两对）"
                kicker_note = "当前牌面最大两对，不存在更大两对"
            else:
                cat_label = f"真两对（{VAL_RANK[hi_p]} 与 {VAL_RANK[lo_p]} 两对）"
        elif is_pocket_pair:
            cat_label = f"口袋对 {VAL_RANK[h_ranks[0]]} 搭配公共牌公对（两对）"
        else:
            cat_label = f"单张配对搭配公共牌公对（{VAL_RANK[hi_p]} 与 {VAL_RANK[lo_p]} 两对）"
    elif cat_id == 1:
        pair_r = tb[0]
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

    # Flush & straight blockers / draws
    blockers: list[str] = []
    for suit, cnt in b_suit_counts.items():
        if cnt >= 2:
            hero_of_suit = sorted([r for r, s in h_parsed if s == suit], reverse=True)
            if cnt >= 3 and len(hero_of_suit) == 1 and cat_id < 5:
                r_hi = hero_of_suit[0]
                nut_note = "（阻断坚果同花组合）" if r_hi == 14 else "（阻断部分同花组合）"
                blockers.append(f"持有单张 {SUIT_ZH[suit]} {VAL_RANK[r_hi]}{nut_note}，自身未成同花")
            elif cnt >= 3 and len(hero_of_suit) == 0:
                blockers.append(f"无 {SUIT_ZH[suit]} 花色（不阻断对手 {SUIT_ZH[suit]} 同花）")
            elif cnt == 2 and len(hero_of_suit) == 2 and len(board_cards) < 5:
                blockers.append(f"持有 {SUIT_ZH[suit]} 同花听牌（4张同花）")
            elif cnt == 3 and len(hero_of_suit) == 1 and len(board_cards) < 5:
                blockers.append(f"持有 {SUIT_ZH[suit]} 单张同花听牌")

    if board_info["straight_possible"] and cat_id < 4:
        st_block = sorted({r for r in h_ranks if r in board_info["straight_needed_ranks"]}, reverse=True)
        if st_block:
            blockers.append(
                f"持有关键顺子阻断牌 {'/'.join(VAL_RANK[r] for r in st_block)}（阻断牌面部分成顺组合）"
            )

    # Mathematically exact beating hand categories (no false '更大两对' when Hero holds max two pair!)
    beating: list[str] = []
    if board_info["is_paired"] and cat_id < 7:
        beating.append("四条（对手持与公对相同的口袋对）")
    if board_info["is_paired"] and cat_id < 6:
        beating.append("葫芦（公共牌已成对，暗三或匹配公对的两对）")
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
        if any(r > tb[0] for r in unique_b) or (b_rank_counts[tb[0]] == 2 and tb[1] < max(r for r in range(14, 1, -1) if r != tb[0])):
            beating.append("更大暗三 / 更大踢脚三条")

    if cat_id < 2:
        beating.append("两对（公共牌组合出的任意两对）")
    elif cat_id == 2:
        hi_p, lo_p = tb[0], tb[1]
        # Verify whether a strictly larger two-pair can even exist on this board!
        has_higher_tp = False
        if board_info["is_paired"]:
            board_pair_r = max(r for r, c in b_rank_counts.items() if c >= 2)
            max_over_p = max([r for r in range(14, 1, -1) if r != board_pair_r], default=0)
            best_possible_tp = (max(max_over_p, board_pair_r), min(max_over_p, board_pair_r))
            if best_possible_tp > (hi_p, lo_p):
                has_higher_tp = True
        elif len(unique_b) >= 2:
            if (unique_b[0], unique_b[1]) > (hi_p, lo_p):
                has_higher_tp = True
        if has_higher_tp:
            beating.append("更大两对")

    if cat_id == 1:
        pair_r = tb[0]
        if is_pocket_pair and pair_r == 14:
            pass  # AA cannot lose to a larger one-pair!
        else:
            beating.append("更大超对或更大踢脚的顶对")
    if cat_id == 0:
        beating.append("任意成对或更大高牌")

    return {
        "category": cat_label,
        "kicker_verified": kicker_note,
        "blockers_and_draws": blockers,
        "beating_hand_categories": beating,
    }


def interpret_villain_notes(
    players: list[dict[str, Any]],
    hero_seat: int | None,
    player_db: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Map opponent nickname/note keywords + persistent `knowledge/player_db.json` profiles."""
    rules = [
        (r"(nit|omc|tight|rock|紧|谨慎|保守|不支付|难支付)", "偏紧/谨慎型备注：范围通常较强，面对重注弃牌率偏高、不易轻率支付（讨论剥削时应关注价值注尺度是否过重或是否存在诈唬空间，不得反向假定其不弃牌）。"),
        (r"(calling\s*station|station|\bcs\b|跟注站|(?<![不难少拒没])支付|(?<![不难少拒没])爱跟)", "跟注站型备注：弃牌率偏低、倾向用边缘成牌支付（适合薄价值下注、慎用多街纯诈唬）。"),
        (r"(tilt|上头|情绪)", "情绪化/上头型备注：可能出现入池过宽、过度挤压或非理性激进下注（需结合具体牌面与尺度验证其激进偏向）。"),
        (r"(maniac|lag|aggro|疯|松凶|激进)", "松凶/高侵略性备注：开池、3-bet 或翻后加注/诈唬频率可能高于均衡。"),
        (r"(fish|whale|rec|鱼|老板|娱乐)", "娱乐玩家备注：翻前入池范围偏宽，翻后尺度或弃牌/跟注频率可能显著偏离求解器均衡。"),
        (r"(try\s*hard|\breg\b|pro|常客|职业)", "常客玩家备注：更熟悉常规尺度与位置博弈，可能会主动利用范围优势施压或攻击弱范围。"),
    ]
    db_players = (player_db or {}).get("players") or {}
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

        # Check user-maintained player_db first
        for db_key, db_entry in db_players.items():
            if not isinstance(db_entry, dict):
                continue
            aliases = [db_key] + list(db_entry.get("aliases") or [])
            if any(a.strip().lower() == low or (len(a.strip()) >= 3 and a.strip().lower() in low) for a in aliases if a):
                tend = str(db_entry.get("tendencies") or "").strip()
                if tend:
                    matched.append(f"[熟人档案 {db_key}] {tend}")
                break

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


def _classify_preflop_pot(pre_events: list[dict[str, Any]], flop_player_cnt: int) -> str:
    """Accurately distinguish SRP / ISO / Limp-3bet / 3BP / Squeeze / 4BP+."""
    limpers: set[int] = set()
    raisers: list[int] = []
    callers_between = False
    for ev in pre_events:
        code = str(ev.get("code") or "").lower()
        seat = int(ev.get("seat") or 0)
        if code in {"r", "ra", "str", "straddle"}:
            if code in {"str", "straddle"}:
                continue
            raisers.append(seat)
        elif code in {"c", "ca"}:
            if not raisers:
                limpers.add(seat)
            elif len(raisers) == 1:
                callers_between = True

    n_raises = len(raisers)
    if n_raises == 0:
        base = "Limped Pot (平跟底池)"
    elif n_raises == 1:
        base = "ISO Pot (隔离加注底池)" if limpers else "SRP (单次加注底池)"
    elif n_raises == 2:
        if raisers[1] in limpers:
            base = "Limp-3bet Pot (溜入再加注3BP，非4BP)"
        elif callers_between:
            base = "Squeeze 3BP (挤压3-Bet底池)"
        else:
            base = "3BP (3-Bet底池)"
    elif n_raises == 3:
        base = "4BP (4-Bet底池)"
    else:
        base = f"{n_raises + 1}BP ({n_raises + 1}-Bet底池)"

    if flop_player_cnt >= 3:
        return f"{base} · {flop_player_cnt}人多人底池"
    if flop_player_cnt == 2:
        return f"{base} · 单挑(HU)"
    return base


def _compute_relative_position(
    hero_seat: int | None,
    postflop_seats: set[int],
    seat_map: dict[int, dict[str, Any]],
) -> str:
    if hero_seat is None or hero_seat not in postflop_seats or len(postflop_seats) < 2:
        return "翻前结束 / 不适用"
    hero_pos = str(seat_map.get(hero_seat, {}).get("pos") or "").upper()
    hero_ord = POSTFLOP_ORDER.get(hero_pos, 5)
    opp_ords = [
        POSTFLOP_ORDER.get(str(seat_map.get(s, {}).get("pos") or "").upper(), 5)
        for s in postflop_seats
        if s != hero_seat
    ]
    if not opp_ords:
        return "不适用"
    if hero_ord > max(opp_ords):
        return "IP（翻后有位置，最后行动）"
    if hero_ord < min(opp_ords):
        return "OOP（翻后无位置，先行动）"
    return "多人夹心位（部分对手在身后）"


def compute_hand_facts(
    hand: dict[str, Any],
    player_db: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the full code-verified structured facts object for any parsed hand dict."""
    bb = int(round(hand.get("bb") or 0))
    sb = int(round(hand.get("sb") or 0))
    bbante = int(round(hand.get("bbante") or 0))
    players = list(hand.get("players") or [])
    streets = list(hand.get("streets") or [])
    board = list(hand.get("board") or [])
    seat_map = {p["seat"]: p for p in players}

    hero = next((p for p in players if p.get("is_hero") and p.get("cards")), None)
    if hero is None:
        hero = next((p for p in players if p.get("cards")), None)
    if hero is None:
        hero = next((p for p in players if p.get("is_hero")), None)
    hero_seat = hero["seat"] if hero else None

    total_invested: dict[int, int] = {}
    invested_before_street: dict[str, dict[int, int]] = {}
    seats_at_street_start: dict[str, set[int]] = {}
    start_pot_by_street: dict[str, int] = {}
    voluntary_seats: set[int] = set()
    active_seats: set[int] = {p["seat"] for p in players}
    shown_seats: set[int] = set()
    mucked_seats: set[int] = set()
    has_straddle = False
    pre_events_raw: list[dict[str, Any]] = []
    running_pot_tracked = bbante if bbante > 0 else 0

    streets_structured: list[dict[str, Any]] = []
    st_name_map = {"pre": "Preflop", "f": "Flop", "t": "Turn", "r": "River"}

    for st in streets:
        st_key = str(st.get("key") or "pre")
        if st_key in st_name_map:
            st_lbl = st_name_map[st_key]
            invested_before_street[st_lbl] = dict(total_invested)
            seats_at_street_start[st_lbl] = set(active_seats)
            start_pot_by_street[st_lbl] = int(round(st.get("pot_start") or 0))

        st_contrib: dict[int, int] = {}
        st_actions_desc: list[str] = []
        st_math_notes: list[dict[str, Any]] = []

        for ev in st.get("events") or []:
            if st_key == "pre":
                pre_events_raw.append(ev)
            s = int(ev.get("seat") or 0)
            code = str(ev.get("code") or "").lower()
            amt = int(round(ev.get("amount") or 0))
            pot_before = int(round(ev.get("pot_before") or 0))
            actor = str(ev.get("actor") or f"Seat {s}")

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

            delta = 0
            if code in {"ante", "bba"}:
                delta = amt
                total_invested[s] = total_invested.get(s, 0) + delta
                running_pot_tracked += delta
            elif code in {"sb", "bb", "tb", "str", "straddle", "c", "ca", "b", "ba", "r", "ra", "ai"}:
                prev = st_contrib.get(s, 0)
                delta = max(0, amt - prev)
                # Opponent's max contribution so far before this action (for exact call-to-win odds)
                opp_max_before = max((v for seat_k, v in st_contrib.items() if seat_k != s), default=0)
                st_contrib[s] = max(prev, amt)
                total_invested[s] = total_invested.get(s, 0) + delta
                running_pot_tracked += delta

                # Exact postflop math for bets, raises, and calls
                if st_key in {"f", "t", "r"} and pot_before > 0:
                    if code in {"b", "ba", "ai"} and amt > 0:
                        bet_pct = round(amt / pot_before * 100, 1)
                        req_eq = round(amt / (pot_before + 2 * amt) * 100, 1)
                        mdf = round(pot_before / (pot_before + amt) * 100, 1)
                        st_math_notes.append(
                            {
                                "actor": actor,
                                "action": f"下注 {_fmt_num(amt)}",
                                "pot_before": pot_before,
                                "bet_pct_pot": f"{bet_pct}%",
                                "opp_required_equity": f"{req_eq}%",
                                "opp_mdf": f"{mdf}%",
                            }
                        )
                    elif code in {"r", "ra"} and amt > 0:
                        pot_after_raise = pot_before + delta
                        to_call = max(0, amt - opp_max_before)
                        req_eq = round(to_call / (pot_after_raise + to_call) * 100, 1) if (pot_after_raise + to_call) > 0 else 0.0
                        pct_vs_pot_before = round(amt / pot_before * 100, 1)
                        st_math_notes.append(
                            {
                                "actor": actor,
                                "action": f"加注至 {_fmt_num(amt)}（对手需补 {_fmt_num(to_call)}）",
                                "pot_before": pot_before,
                                "total_raise_vs_pot_before": f"{pct_vs_pot_before}%",
                                "opp_required_equity": f"{req_eq}%",
                            }
                        )
                    elif code in {"c", "ca"} and delta > 0:
                        req_eq = round(delta / (pot_before + delta) * 100, 1)
                        st_math_notes.append(
                            {
                                "actor": actor,
                                "action": f"跟注补齐 {_fmt_num(delta)}",
                                "pot_before": pot_before,
                                "caller_required_equity": f"{req_eq}%",
                            }
                        )

            ev_txt = str(ev.get("text") or "").strip()
            if ev_txt:
                st_actions_desc.append(ev_txt)

        if st_key in st_name_map:
            st_lbl = st_name_map[st_key]
            st_pot_start = int(round(st.get("pot_start") or 0))
            st_pot_end = int(round(st.get("pot_end") or 0))
            streets_structured.append(
                {
                    "street": st_lbl,
                    "board": [_pretty_card(c) for c in (st.get("board") or [])],
                    "start_pot": st_pot_start,
                    "start_pot_text": f"{_fmt_num(st_pot_start)} ({round(st_pot_start / bb, 1)}bb)" if bb > 0 else _fmt_num(st_pot_start),
                    "end_pot": st_pot_end,
                    "end_pot_text": f"{_fmt_num(st_pot_end)} ({round(st_pot_end / bb, 1)}bb)" if bb > 0 else _fmt_num(st_pot_end),
                    "actions": st_actions_desc,
                    "action_math": st_math_notes,
                }
            )

    flop_seats = seats_at_street_start.get("Flop", set())
    pot_type = _classify_preflop_pot(pre_events_raw, len(flop_seats))
    hero_rel_pos = _compute_relative_position(hero_seat, flop_seats, seat_map)

    # Exact Effective Stack calculation (Constraint #2)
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

    # Exact Per-Street SPR (Flop / Turn / River)
    spr_by_street: dict[str, Any] = {}
    for st_lbl in ("Flop", "Turn", "River"):
        st_pot = start_pot_by_street.get(st_lbl, 0)
        st_seats = seats_at_street_start.get(st_lbl, set())
        inv_map = invested_before_street.get(st_lbl, {})
        if st_pot > 0 and len(known_key_stacks) >= 2:
            rem_map = {
                s: max(0, st_chips - inv_map.get(s, 0))
                for s, st_chips in known_key_stacks.items()
                if s in st_seats
            }
            if len(rem_map) >= 2:
                if hero_seat in rem_map:
                    eff_rem = min(rem_map[hero_seat], max(v for s, v in rem_map.items() if s != hero_seat))
                else:
                    eff_rem = min(rem_map.values())
                spr_val = round(eff_rem / st_pot, 2)
                spr_by_street[st_lbl] = {
                    "spr": spr_val,
                    "effective_remaining": eff_rem,
                    "start_pot": st_pot,
                    "text": f"{spr_val}（有效后手 {_fmt_num(eff_rem)} / 街初底池 {_fmt_num(st_pot)}）",
                }

    flop_spr_obj = spr_by_street.get("Flop")
    flop_spr = flop_spr_obj["spr"] if flop_spr_obj else None
    flop_spr_text = (
        flop_spr_obj["text"]
        if flop_spr_obj
        else ("不适用（翻前结束）" if not flop_seats else "未知（筹码缺失）")
    )

    # Pot audit: detect discrepancy between final reported pot and action sum
    reported_pot = int(round(hand.get("pot") or 0))
    pot_diff = reported_pot - running_pot_tracked
    if reported_pot > 0 and abs(pot_diff) > 0:
        pot_audit = (
            f"存在底池差额：记录终池 {_fmt_num(reported_pot)} 与逐条动作累计 {_fmt_num(running_pot_tracked)} 相差 "
            f"{pot_diff:+,}（可能存在未单独列出的 Ante/死钱或未退回未跟注部分，核验时需留意）"
        )
    else:
        pot_audit = "行动累计与终池一致"

    # Strict Showdown Type (Constraint #2)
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

    final_board_facts = analyze_board_texture(board)
    board_by_street = {}
    if len(board) >= 3:
        board_by_street["Flop"] = analyze_board_texture(board[:3])["summary"]
    if len(board) >= 4:
        board_by_street["Turn"] = analyze_board_texture(board[:4])["summary"]
    if len(board) >= 5:
        board_by_street["River"] = final_board_facts["summary"]

    hero_eval = evaluate_hero_hand(
        list(hero.get("cards") or []) if hero else [],
        board,
        str(hand.get("game_name") or "NL Holdem"),
    )

    stake_context = {
        "stakes": f"{sb}/{bb}",
        "game_format": f"{hand.get('game_type') or 'NL Holdem Cash Game'} · {hand.get('seats') or 9}人桌（实际{hand.get('active_players') or len(players)}人在座）",
        "currency": "未知（PokerBankrollTracker 公开页面未标注币种）",
        "rake": f"页面未记录（用户默认求解基准：9人桌现金 5% 抽水 · 5BB Cap = {_fmt_num(bb * 5) if bb > 0 else '5BB'}，No-Flop-No-Drop）",
        "ante": f"BB Ante {bbante}" if bbante > 0 else "无记录（默认无 Ante 或未知）",
        "straddle": "存在 Straddle" if has_straddle else "无记录",
    }

    villain_notes = interpret_villain_notes(players, hero_seat, player_db=player_db)

    return {
        "hid": hand.get("hid"),
        "stakes": f"{sb}/{bb}",
        "pot_type": pot_type,
        "hero_relative_position": hero_rel_pos,
        "hero_label": hero.get("label") if hero else "未知",
        "hero_cards_pretty": [_pretty_card(c) for c in (hero.get("cards") or [])] if hero else [],
        "effective_stack_bb": eff_stack_bb,
        "effective_stack_display": f"{eff_stack_bb} BB · {stack_depth_bucket}" if eff_stack_bb is not None else eff_stack_detail,
        "effective_stack_detail": eff_stack_detail,
        "stack_depth_bucket": stack_depth_bucket,
        "flop_spr": flop_spr,
        "flop_spr_display": str(flop_spr) if flop_spr is not None else ("不适用" if not flop_seats else "未知"),
        "flop_spr_text": flop_spr_text,
        "spr_by_street": spr_by_street,
        "pot_audit": pot_audit,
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
        "final_pot": reported_pot,
        "final_pot_bb": hand.get("pot_bb"),
        "winners": winners,
    }
