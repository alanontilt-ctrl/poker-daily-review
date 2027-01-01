"""Rigorous AI Poker Hand Structured Organizer (v3 — Self-Correcting + Knowledge-Augmented).

Architecture:
  1. Deterministic math & fact pre-computation (`scripts/hand_facts.py`)
  2. Persistent knowledge retrieval (`knowledge/pool_profile.md`, `player_db.json`, `solver_lessons.json`)
  3. 3-tier intelligence routing:
     - Ultra-big pots (>= 150 BB): OpenRouter `anthropic/claude-sonnet-5.6` + Extended Thinking (`reasoning`)
     - Big pots (50..149.9 BB):    OpenRouter `anthropic/claude-sonnet-5.6`
     - Small pots (< 50 BB):       OpenRouter `deepseek/deepseek-chat` (~1/10 cost)
  4. Automated compliance linter + 1-pass self-correction against all 6 hard poker constraints.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from scripts.hand_facts import compute_hand_facts
from scripts.knowledge_loader import (
    load_player_db,
    load_pool_profile,
    retrieve_relevant_lessons,
)

SYSTEM_PROMPT = """你是一个严谨的德州扑克牌谱结构化整理助手。你的任务不是给玩家打分，也不是吹捧赢牌结果，而是基于程序已校验的牌谱字段，提炼客观事实、识别信息缺口，并提出值得在 GTO Wizard 中核验的决策问题。

【输入约定】
程序会提供结构化牌谱，可能包含：
- effective_stack_bb（有效筹码，决策基准）
- flop_spr 及 spr_by_street（翻牌/转牌/河牌圈开始时的有效筹码底池比）
- pot_type / hero_relative_position（精确底池类型如 Limp-3bet/3BP/4BP 及翻后 IP/OOP 位置）
- villain_note_meaning（对手备注及熟人档案对应的行为倾向）
- 每条街的 start_pot（行动前底池）、end_pot（行动后底池）及 action_math（代码已精确算出的下注占底池比例、跟注所需权益、MDF）
- board_texture_facts / hero_hand_category / showdown_type / pot_audit（由代码预计算的客观牌面、牌力、底池核对与摊牌类型）
- stake_context（货币、抽水、Ante 或 Straddle 等规则信息，缺失时标“未知”）
- pool_reference_context / relevant_solver_lessons（本地牌池背景与历史 GTO Wizard 核验经验，仅作为审慎参考，严禁脱离当前牌局硬套）

【硬性约束（违反即视为错误）】
1. 严禁结果导向：不得因为 Hero 赢下底池就认定动作正确；不得输出“优秀”“亮点”“完美收割”“教科书”“标准标准”等情绪化或打分式评价。
2. 筹码与摊牌口径：只能依据 effective_stack_bb 描述筹码深度（如 <50bb 偏浅、50–120bb 中常规、>120bb 深筹），不得引用较深一方的总筹码。仅当双方均亮牌时才可称“完整摊牌”。
3. 底池口径：讨论某条街的下注比例和跟注赔率时，必须引用该街行动前对应的底池（start_pot）及程序算好的 action_math，严禁把街末底池（end_pot）误当作行动当下底池。
4. 扑克术语严格准确：
   - 价值下注（Value Bet）的目标是让更差的牌跟注支付；逼对手弃掉更差的牌或错过听牌属于保护/诈唬收益，严禁称之为“价值榨取”或“完美收割”。
   - 只有在程序确认或你严格核对公共牌后确实不存在更大踢脚时，才能称“顶踢脚”（例如公共牌含 A 而未见 K 时，AQ 不是顶踢脚）。
   - 必须如实列出可能击败 Hero 的合理成牌类别（如葫芦、顺子、同花等），不要忽略不利阻断牌或公共牌面变化；若程序已确认是顶两对无更大两对，不要机械写“更大两对”。
   - 严格区分 Limp-3bet 与 4-Bet 底池，严格以程序给出的 pot_type 为准。
5. 对手备注一致性：严格按 villain_note_meaning 推导剥削方向。若对手“谨慎/不支付/弃牌率高”，只能讨论“如何防止价值下注打太重被弃掉”或“是否存在诈唬机会”，严禁反过来写成“弃牌率不足”。
6. 不编造频率与胜率：没有求解器输出时，不要编造具体 GTO 频率百分比或精确 EV 数值；不确定时直接写“需在求解器中核验”。

【输出格式（严格使用以下 JSON）】
{
  "headline": "不超过24字的客观标题，格式：位置对位 + 有效筹码 + 关键动作线（不带吹捧词）",
  "tags": ["仅使用客观标签，最多4个，如：3BP / 中常规筹码 / IP / 河牌全下 / 单方亮牌"],
  "key_facts": [
    "2-3条硬事实：有效筹码与 Flop SPR、规则/抽水信息是否缺失、牌面听牌完成情况与击败 Hero 的主要牌力类别"
  ],
  "street_notes": [
    {
      "street": "Preflop / Flop / Turn / River",
      "pot_before_street": "该街开始底池",
      "summary": "客观复述关键尺度与范围变化（1-2句，不打分，不使用“完美/优秀”）",
      "question_or_risk": "该街最值得复核的1个疑问或潜在漏洞；若动作高度常规，写“决策相对常规，重点在后街”"
    }
  ],
  "exploitative_hypotheses": [
    "基于已知对手备注提出的1-2条待验证剥削假设（说明成立前提，避免绝对化结论）"
  ],
  "solver_check_guide": "告诉用户在 GTO Wizard 中应该优先设置的条件（注明与预设100bb无Ante/默认抽水的差异，提醒手动修正有效筹码、开池尺度及抽水）"
}
"""

BIG_POT_BB_THRESHOLD = float(os.environ.get("BIG_POT_BB_THRESHOLD", "50").strip() or "50")
DEEP_THINK_BB_THRESHOLD = float(os.environ.get("DEEP_THINK_BB_THRESHOLD", "150").strip() or "150")

DEFAULT_OPENROUTER_MODEL = "anthropic/claude-sonnet-5.6"
FALLBACK_OPENROUTER_MODELS = (
    "anthropic/claude-sonnet-5.5",
    "anthropic/claude-sonnet-4.6",
)
DEFAULT_OPENROUTER_CHEAP_MODEL = "deepseek/deepseek-chat"
FALLBACK_OPENROUTER_CHEAP_MODELS = (
    "anthropic/claude-haiku-4.5",
    "anthropic/claude-3.5-haiku",
)
DEFAULT_GEMINI_MODEL = "gemini-helium"
FALLBACK_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-4-hydrogen")
_STICKY_MODEL_BY_BUCKET: dict[str, str] = {}

BANNED_PRAISE_TERMS = (
    "完美收割",
    "教科书",
    "标准标准",
    "价值榨取",
    "神操作",
    "无懈可击",
    "完美",
    "优秀",
    "亮点",
)

REVIEW_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "headline": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "key_facts": {"type": "array", "items": {"type": "string"}},
        "street_notes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "street": {"type": "string"},
                    "pot_before_street": {"type": "string"},
                    "summary": {"type": "string"},
                    "question_or_risk": {"type": "string"},
                },
                "required": ["street", "pot_before_street", "summary", "question_or_risk"],
            },
        },
        "exploitative_hypotheses": {"type": "array", "items": {"type": "string"}},
        "solver_check_guide": {"type": "string"},
    },
    "required": [
        "headline",
        "tags",
        "key_facts",
        "street_notes",
        "exploitative_hypotheses",
        "solver_check_guide",
    ],
}

GEMINI_REVIEW_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "key_facts": {"type": "array", "items": {"type": "string"}},
        "street_notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "street": {"type": "string"},
                    "pot_before_street": {"type": "string"},
                    "summary": {"type": "string"},
                    "question_or_risk": {"type": "string"},
                },
                "required": ["street", "pot_before_street", "summary", "question_or_risk"],
            },
        },
        "exploitative_hypotheses": {"type": "array", "items": {"type": "string"}},
        "solver_check_guide": {"type": "string"},
    },
    "required": [
        "headline",
        "tags",
        "key_facts",
        "street_notes",
        "exploitative_hypotheses",
        "solver_check_guide",
    ],
}

WEEKLY_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "period_headline": {"type": "string"},
        "recurring_themes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "theme": {"type": "string"},
                    "hand_indices": {"type": "array", "items": {"type": "string"}},
                    "pattern": {"type": "string"},
                    "solver_drill": {"type": "string"},
                },
                "required": ["theme", "hand_indices", "pattern", "solver_drill"],
            },
        },
        "top_study_hands": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "string"},
                    "hid": {"type": "integer"},
                    "date": {"type": "string"},
                    "stakes": {"type": "string"},
                    "focus_tag": {"type": "string"},
                    "why_study": {"type": "string"},
                },
                "required": ["index", "hid", "date", "stakes", "focus_tag", "why_study"],
            },
        },
        "small_pot_pool_insights": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "pool_summary": {"type": "string"},
                "tendencies": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "dimension": {"type": "string"},
                            "observation": {"type": "string"},
                            "evidence_hids": {"type": "array", "items": {"type": "integer"}},
                            "exploitative_adjustment": {"type": "string"},
                            "caveat": {"type": "string"},
                        },
                        "required": [
                            "dimension",
                            "observation",
                            "evidence_hids",
                            "exploitative_adjustment",
                            "caveat",
                        ],
                    },
                },
            },
            "required": ["pool_summary", "tendencies"],
        },
        "knowledge_base_suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "period_headline",
        "recurring_themes",
        "top_study_hands",
        "small_pot_pool_insights",
        "knowledge_base_suggestions",
    ],
}


def _clean_api_key(val: str) -> str:
    k = val.strip().strip('"').strip("'")
    if k.lower().startswith("bearer "):
        k = k[7:].strip()
    return k


def detect_provider(is_big_pot: bool = True) -> tuple[str | None, dict[str, Any]]:
    """Detect configured LLM provider with dual-model big/small pot routing."""
    pref = os.environ.get("AI_PROVIDER", "auto").strip().lower()
    openrouter_key = _clean_api_key(os.environ.get("OPENROUTER_API_KEY", ""))
    openai_key = _clean_api_key(os.environ.get("OPENAI_API_KEY", ""))
    gemini_key = _clean_api_key(os.environ.get("GEMINI_API_KEY", ""))
    tier_tag = "big" if is_big_pot else "small"

    if pref == "openrouter" or (pref == "auto" and openrouter_key):
        if openrouter_key:
            bucket = f"openrouter:{tier_tag}"
            if is_big_pot:
                env_m = os.environ.get("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip() or DEFAULT_OPENROUTER_MODEL
                fallbacks = FALLBACK_OPENROUTER_MODELS
            else:
                env_m = (
                    os.environ.get("OPENROUTER_CHEAP_MODEL", DEFAULT_OPENROUTER_CHEAP_MODEL).strip()
                    or DEFAULT_OPENROUTER_CHEAP_MODEL
                )
                fallbacks = FALLBACK_OPENROUTER_CHEAP_MODELS
            model = _STICKY_MODEL_BY_BUCKET.get(bucket) or env_m
            return (
                "openrouter",
                {
                    "api_key": openrouter_key,
                    "base_url": "https://openrouter.ai/api/v1",
                    "model": model,
                    "bucket": bucket,
                    "fallbacks": list(fallbacks),
                },
            )
    if pref == "openai" or (pref == "auto" and openai_key):
        if openai_key:
            bucket = f"openai:{tier_tag}"
            base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
            if is_big_pot:
                env_m = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            else:
                env_m = (
                    os.environ.get("OPENAI_CHEAP_MODEL", "").strip()
                    or os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
                    or "gpt-4o-mini"
                )
            model = _STICKY_MODEL_BY_BUCKET.get(bucket) or env_m
            return ("openai", {"api_key": openai_key, "base_url": base, "model": model, "bucket": bucket, "fallbacks": []})
    if pref == "gemini" or (pref == "auto" and gemini_key):
        if gemini_key:
            bucket = f"gemini:{tier_tag}"
            if is_big_pot:
                env_m = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
            else:
                env_m = os.environ.get("GEMINI_CHEAP_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
            model = _STICKY_MODEL_BY_BUCKET.get(bucket) or env_m
            return (
                "gemini",
                {
                    "api_key": gemini_key,
                    "model": model,
                    "bucket": bucket,
                    "fallbacks": list(FALLBACK_GEMINI_MODELS),
                },
            )
    return (None, {})


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError(f"LLM output is not valid JSON: {text[:240]}")


def _extract_interaction_text(data: dict[str, Any]) -> str:
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"]
    chunks: list[str] = []
    for step in data.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step.get("type") == "model_output":
            for part in step.get("content") or []:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
    if chunks:
        return "".join(chunks)
    for out in data.get("outputs") or []:
        if isinstance(out, dict) and isinstance(out.get("text"), str):
            chunks.append(out["text"])
    return "".join(chunks)


def _call_gemini(
    user_prompt: str,
    cfg: dict[str, Any],
    system_prompt: str = SYSTEM_PROMPT,
    schema: dict[str, Any] = GEMINI_REVIEW_JSON_SCHEMA,
    timeout: int = 90,
) -> dict[str, Any]:
    url = "https://generativelanguage.googleapis.com/v1/interactions"
    body = {
        "model": cfg["model"],
        "system_instruction": system_prompt,
        "input": user_prompt,
        "store": False,
        "generation_config": {"temperature": 0.2},
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": cfg["api_key"],
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = _extract_interaction_text(data)
    if not text.strip():
        raise ValueError(f"Empty model output from Gemini Interactions API: {json.dumps(data)[:300]}")
    return _extract_json_object(text)


def _call_openai_compat(
    user_prompt: str,
    cfg: dict[str, Any],
    system_prompt: str = SYSTEM_PROMPT,
    schema: dict[str, Any] = REVIEW_JSON_SCHEMA,
    schema_name: str = "poker_hand_review",
    timeout: int = 120,
    use_schema: bool = True,
    use_reasoning: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Call OpenRouter / OpenAI-compatible chat completions.
    Returns `(parsed_json, actually_used_reasoning)`.
    """
    url = f"{cfg['base_url']}/chat/completions"
    is_openrouter = "openrouter.ai" in str(cfg["base_url"]).lower()
    is_claude = "claude" in str(cfg["model"]).lower()

    body: dict[str, Any] = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    enable_think = bool(use_reasoning and is_openrouter and is_claude)
    if enable_think:
        # OpenRouter unified reasoning block for Claude Sonnet 4.6/5.x; omit temperature for clean compatibility
        body["reasoning"] = {"enabled": True, "effort": "medium"}
    else:
        body["temperature"] = 0.2

    if use_schema:
        if is_openrouter or is_claude:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            }
        else:
            body["response_format"] = {"type": "json_object"}

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['api_key']}",
    }
    if is_openrouter:
        headers["HTTP-Referer"] = "https://github.com/alanontilt-ctrl/poker-daily-review"
        headers["X-Title"] = "Poker Daily Review"

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 400 and enable_think:
            # Retry without reasoning block if upstream endpoint rejects reasoning + json_schema
            return _call_openai_compat(
                user_prompt,
                cfg,
                system_prompt=system_prompt,
                schema=schema,
                schema_name=schema_name,
                timeout=timeout,
                use_schema=use_schema,
                use_reasoning=False,
            )
        if e.code == 400 and use_schema:
            return _call_openai_compat(
                user_prompt,
                cfg,
                system_prompt=system_prompt,
                schema=schema,
                schema_name=schema_name,
                timeout=timeout,
                use_schema=False,
                use_reasoning=False,
            )
        raise

    choices = data.get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    if not text.strip():
        raise ValueError(f"Empty response from {cfg['model']}: {json.dumps(data)[:300]}")
    return (_extract_json_object(text), enable_think)


def lint_review_output(review: dict[str, Any], facts: dict[str, Any]) -> list[str]:
    """Deterministic post-generation compliance check against all 6 hard constraints."""
    violations: list[str] = []
    text_parts = [
        str(review.get("headline") or ""),
        " ".join(str(x) for x in (review.get("tags") or [])),
        " ".join(str(x) for x in (review.get("key_facts") or [])),
        " ".join(str(x) for x in (review.get("exploitative_hypotheses") or [])),
        str(review.get("solver_check_guide") or ""),
    ]
    for st in review.get("street_notes") or []:
        if isinstance(st, dict):
            text_parts.append(str(st.get("summary") or ""))
            text_parts.append(str(st.get("question_or_risk") or ""))
    full_text = "\n".join(text_parts)

    # Constraint 1: Banned praise/emotional words
    hit_banned = [w for w in BANNED_PRAISE_TERMS if w in full_text]
    if hit_banned:
        violations.append(f"违反约束1/4：包含禁用情绪化或吹捧词 {', '.join(hit_banned)}")

    # Constraint 2: Showdown integrity
    if facts.get("showdown_short") != "完整摊牌":
        cleaned_sd = re.sub(r"(?:非|并非|不是|不算|并非真正的)完整摊牌", "", full_text)
        if "完整摊牌" in cleaned_sd:
            violations.append(f"违反约束2：本手实际为「{facts.get('showdown_type')}」，严禁称作「完整摊牌」")

    # Constraint 4: Kicker accuracy
    kicker_info = str((facts.get("hero_hand_category") or {}).get("kicker_verified") or "")
    if "非顶踢脚" in kicker_info:
        cleaned_k = re.sub(r"(?:非|不是|并非)顶踢脚", "", full_text)
        if "顶踢脚" in cleaned_k:
            violations.append(f"违反约束4：程序校验结果为「{kicker_info}」，不得称 Hero 为「顶踢脚」")

    # Constraint 4: Limp-3bet mislabeled as 4BP
    pot_type = str(facts.get("pot_type") or "")
    if "Limp-3bet" in pot_type:
        cleaned_4bp = re.sub(r"(?:非|不是|并非)\s*4[\-\s]?[Bb][Ee][Tt]|(?:非|不是)4BP", "", full_text)
        if re.search(r"4BP|4[\-\s]?bet", cleaned_4bp, re.IGNORECASE):
            violations.append("违反约束4：本手程序判定为 Limp-3bet（3-Bet 底池），不得误写成 4BP / 4-bet 底池")

    # Constraint 6: Fabricated GTO solver frequency percentages / EV numbers
    if re.search(r"GTO[^。\n]{0,12}(?:频率|应该|会)[^。\n]{0,8}\d{1,2}%", full_text):
        violations.append("违反约束6：在无求解器输出时疑似编造了具体 GTO 频率百分比，请改为“需在求解器中核验”")

    # Format checks
    if not review.get("street_notes"):
        violations.append("格式缺失：street_notes 不能为空")

    return violations


def _normalize_review(
    raw: dict[str, Any],
    hand: dict[str, Any],
    model_label: str,
    thinking_used: bool = False,
    lint_passed: bool = True,
    lint_repaired: bool = False,
) -> dict[str, Any]:
    tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()][:4]
    key_facts = [str(k).strip() for k in (raw.get("key_facts") or []) if str(k).strip()][:4]
    hypotheses = [str(h).strip() for h in (raw.get("exploitative_hypotheses") or []) if str(h).strip()][:3]

    notes_in = raw.get("street_notes") if isinstance(raw.get("street_notes"), list) else []
    street_notes = []
    for st in notes_in:
        if not isinstance(st, dict):
            continue
        street_notes.append(
            {
                "street": str(st.get("street") or "Preflop").strip(),
                "pot_before_street": str(st.get("pot_before_street") or "").strip(),
                "summary": str(st.get("summary") or "").strip(),
                "question_or_risk": str(st.get("question_or_risk") or "决策相对常规，重点在后街").strip(),
            }
        )

    return {
        "schema_version": 3,
        "hid": hand["hid"],
        "model": model_label,
        "thinking_used": thinking_used,
        "lint_passed": lint_passed,
        "lint_repaired": lint_repaired,
        "headline": str(raw.get("headline") or f"Hand #{hand['hid']} 牌谱结构化整理").strip(),
        "tags": tags,
        "key_facts": key_facts,
        "street_notes": street_notes,
        "exploitative_hypotheses": hypotheses,
        "solver_check_guide": str(raw.get("solver_check_guide") or "").strip(),
    }


def _build_structured_user_prompt(hand: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    player_db = load_player_db()
    facts = compute_hand_facts(hand, player_db=player_db)
    pool_profile = load_pool_profile()
    lessons = retrieve_relevant_lessons(facts, max_items=3)

    payload = {
        "pot_type": facts["pot_type"],
        "hero_relative_position": facts["hero_relative_position"],
        "effective_stack_bb": facts["effective_stack_bb"],
        "effective_stack_detail": facts["effective_stack_detail"],
        "stack_depth_bucket": facts["stack_depth_bucket"],
        "flop_spr": facts["flop_spr"],
        "flop_spr_text": facts["flop_spr_text"],
        "spr_by_street": facts["spr_by_street"],
        "pot_audit": facts["pot_audit"],
        "showdown_type": facts["showdown_type"],
        "stake_context": facts["stake_context"],
        "hero_label": facts["hero_label"],
        "hero_cards": facts["hero_cards_pretty"],
        "hero_hand_category": facts["hero_hand_category"],
        "board_texture_facts": facts["board_texture_facts"],
        "villain_note_meaning": facts["villain_note_meaning"],
        "streets": facts["streets"],
        "final_pot": facts["final_pot"],
        "final_pot_bb": facts["final_pot_bb"],
        "winners": facts["winners"],
        "relevant_solver_lessons": lessons,
    }
    prompt_parts = [
        "以下是程序已校验的结构化牌谱字段（含每步精确底池赔率、MDF、各街 SPR 与牌力边界），请严格遵守系统约束并输出指定 JSON：",
        json.dumps(payload, ensure_ascii=False, indent=2),
    ]
    if pool_profile:
        prompt_parts.append(f"\n【牌池背景参考（仅作假设前提）】\n{pool_profile}")
    return ("\n\n".join(prompt_parts) + "\n", facts)


def _invoke_once(
    user_prompt: str,
    provider: str,
    active_cfg: dict[str, Any],
    use_reasoning: bool = False,
    system_prompt: str = SYSTEM_PROMPT,
    schema: dict[str, Any] = REVIEW_JSON_SCHEMA,
    schema_name: str = "poker_hand_review",
) -> tuple[dict[str, Any], bool]:
    if provider == "gemini":
        gem_schema = GEMINI_REVIEW_JSON_SCHEMA if schema is REVIEW_JSON_SCHEMA else schema
        return (_call_gemini(user_prompt, active_cfg, system_prompt=system_prompt, schema=gem_schema), False)
    return _call_openai_compat(
        user_prompt,
        active_cfg,
        system_prompt=system_prompt,
        schema=schema,
        schema_name=schema_name,
        use_reasoning=use_reasoning,
    )


def review_hand(
    hand: dict[str, Any],
    provider: str,
    cfg: dict[str, Any],
    use_reasoning: bool = False,
    retries: int = 3,
) -> dict[str, Any]:
    """Generate a rigorous structured review with automated compliance lint & self-correction."""
    user_prompt, facts = _build_structured_user_prompt(hand)

    candidate_models = [str(cfg["model"])]
    for fb in cfg.get("fallbacks") or []:
        if fb not in candidate_models:
            candidate_models.append(str(fb))

    bucket = str(cfg.get("bucket") or provider)
    last_err: Exception | None = None
    for model_name in candidate_models:
        active_cfg = dict(cfg, model=model_name)
        model_label = f"{provider}:{model_name}"
        for attempt in range(1, retries + 1):
            try:
                raw, actually_thought = _invoke_once(
                    user_prompt,
                    provider,
                    active_cfg,
                    use_reasoning=use_reasoning,
                )
                cfg["model"] = model_name
                _STICKY_MODEL_BY_BUCKET[bucket] = model_name

                # Automated compliance lint + 1-pass self-correction
                violations = lint_review_output(raw, facts)
                repaired = False
                if violations:
                    print(f"[LINT] Hand {hand['hid']} 触发合规修正：{'; '.join(violations)}")
                    fix_prompt = (
                        f"{user_prompt}\n\n"
                        "【上次草稿未通过合规校验，请逐条修正后重新输出合法 JSON】\n"
                        f"违规项：\n- " + "\n- ".join(violations) + "\n\n"
                        f"上次草稿：\n{json.dumps(raw, ensure_ascii=False, indent=2)}\n"
                    )
                    try:
                        raw_fixed, _ = _invoke_once(fix_prompt, provider, active_cfg, use_reasoning=False)
                        fixed_violations = lint_review_output(raw_fixed, facts)
                        if len(fixed_violations) <= len(violations):
                            raw = raw_fixed
                            violations = fixed_violations
                            repaired = True
                    except Exception as fix_err:
                        print(f"[LINT] Hand {hand['hid']} 自动修正调用失败，保留原稿：{fix_err}")

                return _normalize_review(
                    raw,
                    hand,
                    model_label,
                    thinking_used=actually_thought,
                    lint_passed=(len(violations) == 0),
                    lint_repaired=repaired,
                )
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", "ignore")[:350]
                except Exception:
                    pass
                last_err = RuntimeError(f"HTTP {e.code} ({model_name}): {body}")
                if e.code in {401, 402}:
                    raise last_err
                if e.code == 404:
                    print(f"[AI] Model {model_name} unavailable (HTTP 404), trying fallback if available...")
                    break
                if e.code == 429:
                    wait_s = 6.0 * attempt
                elif e.code in {500, 502, 503, 504}:
                    wait_s = 3.0 * attempt
                else:
                    wait_s = 1.5
                print(
                    f"[AI] Hand {hand['hid']} ({model_name}) attempt {attempt}/{retries} "
                    f"failed ({e.code}), retrying in {wait_s:.1f}s..."
                )
                time.sleep(wait_s)
            except Exception as e:
                last_err = e
                print(f"[AI] Hand {hand['hid']} ({model_name}) attempt {attempt}/{retries} error: {e}")
                time.sleep(2.0 * attempt)

    raise RuntimeError(f"AI review failed for hand {hand['hid']}: {last_err}")


def is_valid_v2_review(rev: Any) -> bool:
    return isinstance(rev, dict) and int(rev.get("schema_version") or 0) >= 2 and bool(rev.get("street_notes"))


def review_tier_hands(
    hands: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    stakes_label: str = "100/200",
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Review all hands of a stakes tier using 3-tier routing:
      - Pot >= 150 BB -> Claude Sonnet 5.6 + Extended Thinking (`reasoning`)
      - 50..149.9 BB  -> Claude Sonnet 5.6
      - Pot <  50 BB  -> DeepSeek Chat (~1/10 cost)
    """
    reviews = dict(existing_reviews)
    if not hands:
        return reviews

    big_provider, big_cfg = detect_provider(is_big_pot=True)
    small_provider, small_cfg = detect_provider(is_big_pot=False)
    if not big_provider:
        print(
            f"[AI] 未检测到 OPENROUTER_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY，跳过 {stakes_label} 自动整理。"
        )
        return reviews

    print(
        f"[AI] [{stakes_label}] 启动三档智能分层（大池 ≥{BIG_POT_BB_THRESHOLD:g}BB / 深度思考 ≥{DEEP_THINK_BB_THRESHOLD:g}BB）："
        f"大底池 -> {big_provider}:{big_cfg['model']} | "
        f"小底池 -> {small_provider}:{small_cfg['model']}（共 {len(hands)} 手）"
    )
    for idx, hand in enumerate(hands, start=1):
        key = str(hand["hid"])
        if not force and is_valid_v2_review(reviews.get(key)):
            print(f"[AI] [{stakes_label}] ({idx}/{len(hands)}) Hand {key} 已有新版缓存，跳过。")
            continue
        pot_bb = float(hand.get("pot_bb") or 0.0)
        is_big = pot_bb >= BIG_POT_BB_THRESHOLD
        use_think = is_big and pot_bb >= DEEP_THINK_BB_THRESHOLD
        provider, cfg = detect_provider(is_big_pot=is_big)
        assert provider is not None
        tier_zh = (
            f"超大池 {pot_bb}BB · 深度思考"
            if use_think
            else (f"大底池 {pot_bb}BB" if is_big else f"小底池 {pot_bb}BB")
        )
        try:
            print(
                f"[AI] [{stakes_label}] ({idx}/{len(hands)}) [{tier_zh}] "
                f"正在用 {cfg['model']} 整理 Hand {key} (Pot {hand['pot']:,})..."
            )
            reviews[key] = review_hand(hand, provider, cfg, use_reasoning=use_think)
            time.sleep(0.8)
        except Exception as e:
            print(f"[AI] [{stakes_label}] Hand {key} 整理失败，已跳过：{e}")
            if "HTTP 401" in str(e) or "HTTP 402" in str(e):
                print(f"[AI] [{stakes_label}] 检测到鉴权或余额错误（401/402），提前终止本批 AI 调用，保留已有缓存。")
                break

    return reviews


def generate_weekly_synthesis(
    records: list[dict[str, Any]],
    period_label: str,
    min_pot_bb: float = 100.0,
    max_pot_bb: float = 1200.0,
    small_pot_pool: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Synthesize a crisp, numbered weekly report for 100-1200BB hands + <100BB pool tendencies."""
    small_samples = list((small_pot_pool or {}).get("samples") or [])
    if not records and not small_samples:
        return None
    provider, cfg = detect_provider(is_big_pot=True)
    if not provider:
        print("[WEEKLY] 未检测到可用 AI API Key，跳过周报 AI 综合总结。")
        return None

    pool_profile = load_pool_profile()
    weekly_sys = (
        f"你是一位严谨的德州扑克研究助手，负责撰写《每周 {min_pot_bb:g}-{max_pot_bb:g}BB 大底池深度复盘 & 小底池玩家池倾向周报》。\n"
        "硬性约束：\n"
        "1. 严禁结果导向与吹捧词（不得出现“优秀/亮点/完美收割/教科书/价值榨取”）。\n"
        "2. 严格依据程序预校验的 effective_stack_bb、start_pot、pot_type（区分 Limp-3bet 与 4BP）、hero_hand_category 与 showdown_type（仅双方亮牌才称完整摊牌）。\n"
        "3. 不编造具体 GTO 频率百分比或 EV 数值；不确定处写“需在求解器中核验”。\n"
        "4. **大底池清晰数字编号引用**：输入的大底池每手牌都有 2 位数字编号 index（如 \"01\"、\"02\"，已剔除超过 "
        f"{max_pot_bb:g}BB 的异常超大底池）。\n"
        "   - 在 recurring_themes 的 hand_indices 数组中填写关联手牌的 2 位编号（如 [\"01\", \"03\", \"07\"]）；\n"
        "   - 在大底池正文中引用具体手牌时，统一使用 `[01]`、`[02]` 这种方括号两位数字编号格式，便于网页自动渲染为可点击跳转徽章；\n"
        "   - 在 top_study_hands 中挑选最值得进 GTO Wizard 核验的 6–10 手核心牌局，准确填写对应的 index（两位字符串）、hid、date、stakes、简短主题标签 focus_tag（≤10字）和复核理由 why_study（2句以内，直指核心决策点）。\n"
        f"5. **小底池 (<{min_pot_bb:g}BB) 玩家池倾向总结（small_pot_pool_insights）**：\n"
        "   - 必须严格基于程序从每日抓牌中预计算的小底池统计指标（preflop / postflop / endings / archetypes）和对应小底池样本（small_pot_samples）提炼 3–5 条客观玩家池倾向（如翻前开池/Limp/冷跟/多人池结构、翻牌 C-bet 频率与尺度偏好、面对下注的弃牌/跟注/过牌加注反应、转河牌持续施压或过牌控池习惯等）。\n"
        "   - 严禁编造未在输入中出现的统计数字或 Hand-ID；每条倾向的 evidence_hids 只能填写 small_pot_samples 里真实存在的整数 hid（最多 5 个），并在 caveat 中如实注明样本量局限或上传手牌选择偏差（例如玩家倾向只上传有波动或有争议的牌）。\n"
        "   - exploitative_adjustment 写待验证的针对性剥削方向及成立前提，避免绝对化。\n"
        "6. 排版精炼客观、重点突出，严格按指定 JSON Schema 输出。"
    )

    compact = []
    for r in records[:45]:
        compact.append(
            {
                "index": r["index"],
                "hid": r["hid"],
                "date": r["date"],
                "stakes": r["stakes_label"],
                "pot_bb": r["pot_bb"],
                "effective_stack_bb": r["eff_stack_bb"],
                "stack_depth_bucket": r["stack_depth_bucket"],
                "flop_spr": r["flop_spr"],
                "pot_type": r["pot_type"],
                "hero_position": r["hero_rel_pos"],
                "hero_label": r["hero_label"],
                "hero_cards": r["hero_cards"],
                "hero_hand_category": r["hero_hand_cat"],
                "board": r["board"],
                "board_summary": r["board_summary"],
                "showdown_type": r["showdown_type"],
                "pot_audit": r["pot_audit"],
                "villain_notes": r["villain_notes"],
                "street_actions": r["street_actions"],
            }
        )

    compact_small = []
    for s in small_samples[:50]:
        compact_small.append(
            {
                "hid": s["hid"],
                "date": s["date"],
                "stakes": s["stakes"],
                "pot_bb": s["pot_bb"],
                "eff_stack_bb": s.get("eff_stack_bb"),
                "pot_type": s.get("pot_type"),
                "flop_players": s.get("flop_players"),
                "open_size_bb": s.get("open_size_bb"),
                "has_limp": s.get("has_limp"),
                "has_cold_call": s.get("has_cold_call"),
                "cbet_done": s.get("cbet_done"),
                "cbet_size_pct": s.get("cbet_size_pct"),
                "donk_bets": s.get("donk_bets"),
                "check_raises": s.get("check_raises"),
                "end_street": s.get("end_street"),
                "ended_by_fold": s.get("ended_by_fold"),
                "showdown_short": s.get("showdown_short"),
                "line_tags": s.get("line_tags"),
                "archetype_hits": s.get("archetype_hits"),
                "hero_cards": s.get("hero_cards"),
                "board": s.get("board"),
            }
        )

    pool_metrics = (small_pot_pool or {}).get("metrics") or {"sample_count": 0}
    user_prompt = (
        f"统计区间：{period_label}（50/100 与 100/200 级别；已剔除 >{max_pot_bb:g} BB 的异常超大底池）。\n\n"
        f"【第一部分：{min_pot_bb:g}–{max_pot_bb:g} BB 大底池牌谱（共 {len(compact)} 手，编号 01 ~ {len(compact):02d}）】\n"
        f"{json.dumps(compact, ensure_ascii=False, indent=2)}\n\n"
        f"【第二部分：<{min_pot_bb:g} BB 小底池玩家池统计指标（程序每日预提取汇总，共 {pool_metrics.get('sample_count', 0)} 手）】\n"
        f"{json.dumps(pool_metrics, ensure_ascii=False, indent=2)}\n\n"
        f"【第二部分附：<{min_pot_bb:g} BB 小底池样本明细（用于证据核对与 evidence_hids 引用，共 {len(compact_small)} 手）】\n"
        f"{json.dumps(compact_small, ensure_ascii=False, indent=2)}\n"
    )
    if pool_profile:
        user_prompt += f"\n【牌池参考背景】\n{pool_profile}\n"

    try:
        raw, thought = _invoke_once(
            user_prompt,
            provider,
            cfg,
            use_reasoning=True,
            system_prompt=weekly_sys,
            schema=WEEKLY_JSON_SCHEMA,
            schema_name="weekly_poker_synthesis",
        )
        raw["model"] = f"{provider}:{cfg['model']}"
        raw["thinking_used"] = thought
        raw["period"] = period_label
        raw["min_pot_bb"] = min_pot_bb
        raw["max_pot_bb"] = max_pot_bb
        raw["sample_count"] = len(compact)
        raw["small_pot_sample_count"] = int(pool_metrics.get("sample_count") or 0)
        return raw
    except Exception as e:
        print(f"[WEEKLY] 周报 AI 综合分析生成失败，已跳过：{e}")
        return None


def review_100_200_hands(
    hands_100_200: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    return review_tier_hands(hands_100_200, existing_reviews, stakes_label="100/200", force=force)
