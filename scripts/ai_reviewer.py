"""Rigorous AI Poker Hand Structured Organizer for 50/100 and 100/200 stakes hands.

Uses code-verified pre-computed hand facts (`scripts/hand_facts.py`) together with the
user's strict non-results-oriented prompt and JSON output schema.

Supports:
  1. OpenRouter (`OPENROUTER_API_KEY`, default model `anthropic/claude-sonnet-5.6`,
     strict JSON Schema structured output + automatic fallback)
  2. Gemini Interactions API (`GEMINI_API_KEY`, default model `gemini-helium`,
     automatic fallback to `gemini-3.5-flash-lite`)
  3. OpenAI-compatible API (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` / `OPENAI_MODEL`,
     compatible with OpenAI, DeepSeek, SiliconFlow, etc.)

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

SYSTEM_PROMPT = """你是一个严谨的德州扑克牌谱结构化整理助手。你的任务不是给玩家打分，也不是吹捧赢牌结果，而是基于程序已校验的牌谱字段，提炼客观事实、识别信息缺口，并提出值得在 GTO Wizard 中核验的决策问题。

【输入约定】
程序会提供结构化牌谱，可能包含：
- effective_stack_bb（有效筹码，决策基准）
- flop_spr（翻牌圈开始时的有效筹码底池比）
- villain_note_meaning（对手备注对应的行为倾向）
- 每条街的 start_pot（行动前底池）和 end_pot（行动后底池）
- board_texture_facts / hero_hand_category / showdown_type（由代码预计算的客观牌面、牌力与摊牌类型）
- stake_context（货币、抽水、Ante 或 Straddle 等规则信息，缺失时标“未知”）

【硬性约束（违反即视为错误）】
1. 严禁结果导向：不得因为 Hero 赢下底池就认定动作正确；不得输出“优秀”“亮点”“完美收割”“标准标准”等情绪化或打分式评价。
2. 筹码与摊牌口径：只能依据 effective_stack_bb 描述筹码深度（如 <50bb 偏浅、50–120bb 中常规、>120bb 深筹），不得引用较深一方的总筹码。仅当双方均亮牌时才可称“完整摊牌”。
3. 底池口径：讨论某条街的下注比例和跟注赔率时，必须引用该街行动前对应的底池（start_pot），严禁把街末底池（end_pot）误当作行动当下底池。
4. 扑克术语严格准确：
   - 价值下注（Value Bet）的目标是让更差的牌跟注支付；逼对手弃掉更差的牌或错过听牌属于保护/诈唬收益，严禁称之为“价值榨取”或“完美收割”。
   - 只有在程序确认或你严格核对公共牌后确实不存在更大踢脚时，才能称“顶踢脚”（例如公共牌含 A 而未见 K 时，AQ 不是顶踢脚）。
   - 必须如实列出可能击败 Hero 的合理成牌类别（如葫芦、顺子、同花等），不要忽略不利阻断牌或公共牌面变化。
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

# Gemini v1 Interactions schema does not need additionalProperties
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


def _clean_api_key(val: str) -> str:
    k = val.strip().strip('"').strip("'")
    if k.lower().startswith("bearer "):
        k = k[7:].strip()
    return k


def detect_provider(is_big_pot: bool = True) -> tuple[str | None, dict[str, Any]]:
    """Detect configured LLM provider from environment variables.

    Dual-model routing:
      - Big pots (>= BIG_POT_BB_THRESHOLD, default 50 BB): flagship model
        (OpenRouter `anthropic/claude-sonnet-5.6` by default).
      - Small pots (< 50 BB): cheap fast model
        (OpenRouter `deepseek/deepseek-chat` by default, ~1/10 cost of Sonnet;
         or Gemini `gemini-3.5-flash-lite` if using Gemini-only).
    """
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
    """Extract final model text from a Gemini v1 Interactions API response."""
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


def _call_gemini(user_prompt: str, cfg: dict[str, str], timeout: int = 90) -> dict[str, Any]:
    """Call Gemini v1 Interactions API with strict JSON schema output."""
    url = "https://generativelanguage.googleapis.com/v1/interactions"
    body = {
        "model": cfg["model"],
        "system_instruction": SYSTEM_PROMPT,
        "input": user_prompt,
        "store": False,
        "generation_config": {
            "temperature": 0.2,
        },
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": GEMINI_REVIEW_JSON_SCHEMA,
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
    cfg: dict[str, str],
    timeout: int = 90,
    use_schema: bool = True,
) -> dict[str, Any]:
    url = f"{cfg['base_url']}/chat/completions"
    is_openrouter = "openrouter.ai" in cfg["base_url"].lower()
    is_claude = "claude" in cfg["model"].lower()

    body: dict[str, Any] = {
        "model": cfg["model"],
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    if use_schema:
        if is_openrouter or is_claude:
            # Anthropic Claude on OpenRouter requires json_schema (not json_object)
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "poker_hand_review",
                    "strict": True,
                    "schema": REVIEW_JSON_SCHEMA,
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
        if e.code == 400 and use_schema:
            # Fallback to prompt-only strict JSON if upstream rejects response_format
            return _call_openai_compat(user_prompt, cfg, timeout=timeout, use_schema=False)
        raise

    choices = data.get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    if not text.strip():
        raise ValueError(f"Empty response from {cfg['model']}: {json.dumps(data)[:300]}")
    return _extract_json_object(text)


def _normalize_review(raw: dict[str, Any], hand: dict[str, Any], model_label: str) -> dict[str, Any]:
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
        "schema_version": 2,
        "hid": hand["hid"],
        "model": model_label,
        "headline": str(raw.get("headline") or f"Hand #{hand['hid']} 牌谱结构化整理").strip(),
        "tags": tags,
        "key_facts": key_facts,
        "street_notes": street_notes,
        "exploitative_hypotheses": hypotheses,
        "solver_check_guide": str(raw.get("solver_check_guide") or "").strip(),
    }


def _build_structured_user_prompt(hand: dict[str, Any]) -> str:
    facts = compute_hand_facts(hand)
    payload = {
        "effective_stack_bb": facts["effective_stack_bb"],
        "effective_stack_detail": facts["effective_stack_detail"],
        "stack_depth_bucket": facts["stack_depth_bucket"],
        "flop_spr": facts["flop_spr"],
        "flop_spr_text": facts["flop_spr_text"],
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
    }
    return (
        "以下是程序已校验的结构化牌谱字段，请严格遵守系统约束并输出指定 JSON：\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}\n"
    )


def review_hand(hand: dict[str, Any], provider: str, cfg: dict[str, Any], retries: int = 3) -> dict[str, Any]:
    """Generate a rigorous structured review for a single hand."""
    user_prompt = _build_structured_user_prompt(hand)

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
                if provider == "gemini":
                    raw = _call_gemini(user_prompt, active_cfg)
                else:
                    raw = _call_openai_compat(user_prompt, active_cfg)
                cfg["model"] = model_name
                _STICKY_MODEL_BY_BUCKET[bucket] = model_name
                return _normalize_review(raw, hand, model_label)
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
    return isinstance(rev, dict) and rev.get("schema_version") == 2 and bool(rev.get("street_notes"))


def review_tier_hands(
    hands: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    stakes_label: str = "100/200",
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Review all hands of a given stakes tier using dual-model routing:
      - Pot >= 50 BB -> Flagship model (Claude Sonnet 5.6 on OpenRouter)
      - Pot <  50 BB -> Cheap model (DeepSeek Chat on OpenRouter / Flash-Lite)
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
        f"[AI] [{stakes_label}] 启动双模型分层整理（阈值 {BIG_POT_BB_THRESHOLD:g} BB）："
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
        provider, cfg = detect_provider(is_big_pot=is_big)
        assert provider is not None
        tier_zh = f"大底池 {pot_bb}BB" if is_big else f"小底池 {pot_bb}BB"
        try:
            print(
                f"[AI] [{stakes_label}] ({idx}/{len(hands)}) [{tier_zh}] "
                f"正在用 {cfg['model']} 整理 Hand {key} (Pot {hand['pot']:,})..."
            )
            reviews[key] = review_hand(hand, provider, cfg)
            time.sleep(0.8)
        except Exception as e:
            print(f"[AI] [{stakes_label}] Hand {key} 整理失败，已跳过：{e}")
            if "HTTP 401" in str(e) or "HTTP 402" in str(e):
                print(f"[AI] [{stakes_label}] 检测到鉴权或余额错误（401/402），提前终止本批 AI 调用，保留已有缓存。")
                break

    return reviews


def review_100_200_hands(
    hands_100_200: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Backwards-compatible wrapper for 100/200 reviews."""
    return review_tier_hands(hands_100_200, existing_reviews, stakes_label="100/200", force=force)
