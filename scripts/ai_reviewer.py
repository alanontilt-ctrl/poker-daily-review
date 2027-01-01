"""AI Poker Hand Reviewer for 50/100 and 100/200 stakes hands.

Supports both:
  1. Gemini Interactions API (`GEMINI_API_KEY`, default model `gemini-helium`,
     automatic fallback to `gemini-3.5-flash-lite`)
  2. OpenAI-compatible API (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL` / `OPENAI_MODEL`,
     compatible with OpenAI, DeepSeek, OpenRouter, SiliconFlow, etc.)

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

SYSTEM_PROMPT = """你是一位精通 GTO Solver（如 GTO Wizard）与线下中高额现金局（50/100、100/200 级别）剥削策略的资深德州扑克/奥马哈教练。
请根据用户提供的完整手牌记录，输出一份**严格基于牌局事实、结构清晰、可直接指导实战**的中文复盘 JSON。

核心要求：
1. **严禁编造信息**：只能使用牌局中明确给出的底牌、公共牌、筹码深度、底池与下注额；未记录筹码时请明确注明“筹码未记录”，不要杜撰。
2. **区分完结牌局与未完结决策点**：如果牌局停在某个下注/加注处未完结（标注了【未完结决策点】），最后一条街的 verdict 请设为 `"决策建议"`，并给出明确的行动建议（Call / Raise / Fold、建议尺度与混合频率思路）。
3. **结合 GTO 与 50/100、100/200 实战**：
   - 分析范围优势、坚果优势、阻断牌（Blockers）、SPR、下注尺度与 MDF。
   - 针对 50/100、100/200 常见线下深筹/多人底池/Limp/常客与娱乐玩家特征给出可落地的剥削调整。
4. **给出 GTO Wizard 查库指引**：在 `gto_wizard_hint` 中告诉玩家应该在 GTO Wizard（app.gtowizard.com）里选择什么筹码深度、位置节点和牌面去核对精确 Solver 频率（若属超深筹或多人 Limp 池，也说明最接近的参考节点）。
5. **严格输出合法 JSON**，不要包裹多余解释文字，字段结构如下：
{
  "headline": "25字以内的一句话核心结论",
  "rating": "评级，如 A / A- / B+ / B / C+ / 决策点",
  "tags": ["3到5个简短中文标签，如：深筹3BP、河牌抓鸡、阻断牌、多人底池"],
  "spot_profile": {
    "focus_player": "焦点玩家位置与底牌，如 UTG (Meer) · A♥A♠",
    "effective_stack_bb": "有效筹码，如 1500 BB 或 未记录",
    "flop_spr": "Flop SPR，如 9.4 或 未知",
    "spot_type": "牌局类型，如 3-Bet Pot · OOP · 完整摊牌"
  },
  "gto_wizard_hint": "在 GTO Wizard 中最推荐核对的节点路径与关注点（1-2句话）",
  "streets": [
    {
      "street": "翻前 Preflop",
      "verdict": "亮点 | 优秀 | 标准 | 可优化 | 偏离 | 漏损 | 决策建议",
      "analysis": "具体到位置、范围、尺度与底池赔率的深度分析（80-160字）"
    }
  ],
  "key_takeaways": [
    "2到3条可直接带回牌桌的核心复盘总结"
  ],
  "exploitative_notes": "针对该级别线下真实对手池的剥削补充建议（60-120字）"
}
"""


DEFAULT_GEMINI_MODEL = "gemini-helium"
FALLBACK_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-4-hydrogen")

REVIEW_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "rating": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "spot_profile": {
            "type": "object",
            "properties": {
                "focus_player": {"type": "string"},
                "effective_stack_bb": {"type": "string"},
                "flop_spr": {"type": "string"},
                "spot_type": {"type": "string"},
            },
            "required": ["focus_player", "effective_stack_bb", "flop_spr", "spot_type"],
        },
        "gto_wizard_hint": {"type": "string"},
        "streets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "street": {"type": "string"},
                    "verdict": {"type": "string"},
                    "analysis": {"type": "string"},
                },
                "required": ["street", "verdict", "analysis"],
            },
        },
        "key_takeaways": {"type": "array", "items": {"type": "string"}},
        "exploitative_notes": {"type": "string"},
    },
    "required": [
        "headline",
        "rating",
        "tags",
        "spot_profile",
        "gto_wizard_hint",
        "streets",
        "key_takeaways",
        "exploitative_notes",
    ],
}


def detect_provider() -> tuple[str | None, dict[str, str]]:
    """Detect configured LLM provider from environment variables."""
    pref = os.environ.get("AI_PROVIDER", "auto").strip().lower()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if pref == "gemini" or (pref == "auto" and gemini_key):
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
            return (
                "gemini",
                {
                    "api_key": gemini_key,
                    "model": model,
                },
            )
    if pref == "openai" or (pref == "auto" and openai_key):
        if openai_key:
            base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
            model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            return (
                "openai",
                {
                    "api_key": openai_key,
                    "base_url": base,
                    "model": model,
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

    # Compatibility fallback if server returns flat outputs list
    for out in data.get("outputs") or []:
        if isinstance(out, dict) and isinstance(out.get("text"), str):
            chunks.append(out["text"])
    return "".join(chunks)


def _call_gemini(user_prompt: str, cfg: dict[str, str], timeout: int = 90) -> dict[str, Any]:
    """Call Gemini v1 Interactions API with structured JSON schema output."""
    url = "https://generativelanguage.googleapis.com/v1/interactions"
    body = {
        "model": cfg["model"],
        "system_instruction": SYSTEM_PROMPT,
        "input": user_prompt,
        "store": False,
        "generation_config": {
            "temperature": 0.35,
        },
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": REVIEW_JSON_SCHEMA,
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


def _call_openai_compat(user_prompt: str, cfg: dict[str, str], timeout: int = 60) -> dict[str, Any]:
    url = f"{cfg['base_url']}/chat/completions"
    body: dict[str, Any] = {
        "model": cfg["model"],
        "temperature": 0.35,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    choices = data.get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    return _extract_json_object(text)


def _normalize_review(raw: dict[str, Any], hand: dict[str, Any], model_label: str) -> dict[str, Any]:
    spot = raw.get("spot_profile") if isinstance(raw.get("spot_profile"), dict) else {}
    streets_in = raw.get("streets") if isinstance(raw.get("streets"), list) else []
    streets_out = []
    for st in streets_in:
        if not isinstance(st, dict):
            continue
        streets_out.append(
            {
                "street": str(st.get("street") or "分析"),
                "verdict": str(st.get("verdict") or "标准"),
                "analysis": str(st.get("analysis") or "").strip(),
            }
        )
    tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()][:6]
    takeaways = [str(k).strip() for k in (raw.get("key_takeaways") or []) if str(k).strip()][:5]

    return {
        "hid": hand["hid"],
        "model": model_label,
        "headline": str(raw.get("headline") or f"Hand #{hand['hid']} 复盘摘要").strip(),
        "rating": str(raw.get("rating") or ("决策点" if hand.get("is_decision_point") else "B")).strip(),
        "tags": tags,
        "spot_profile": {
            "focus_player": str(spot.get("focus_player") or hand.get("hero_label") or "未知"),
            "effective_stack_bb": str(
                spot.get("effective_stack_bb")
                or (f"{hand['eff_stack_bb']} BB" if hand.get("eff_stack_bb") else "未记录")
            ),
            "flop_spr": str(
                spot.get("flop_spr")
                or (str(hand["flop_spr"]) if hand.get("flop_spr") is not None else "未知")
            ),
            "spot_type": str(spot.get("spot_type") or hand.get("game_type") or "Cash Game"),
        },
        "gto_wizard_hint": str(raw.get("gto_wizard_hint") or "").strip(),
        "streets": streets_out,
        "key_takeaways": takeaways,
        "exploitative_notes": str(raw.get("exploitative_notes") or "").strip(),
    }


def review_hand(hand: dict[str, Any], provider: str, cfg: dict[str, str], retries: int = 3) -> dict[str, Any]:
    """Generate a structured AI review for a single hand."""
    stakes_lbl = hand.get("stakes_label") or "100/200"
    user_prompt = (
        f"请对以下 {stakes_lbl} 级别真实牌局做深度 GTO + 实战复盘，并严格按要求输出 JSON：\n\n"
        f"{hand['summary_text']}\n"
    )

    candidate_models = [cfg["model"]]
    if provider == "gemini":
        for fb in FALLBACK_GEMINI_MODELS:
            if fb not in candidate_models:
                candidate_models.append(fb)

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
                # Persist working model back into cfg so subsequent hands don't waste calls
                cfg["model"] = model_name
                return _normalize_review(raw, hand, model_label)
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", "ignore")[:350]
                except Exception:
                    pass
                last_err = RuntimeError(f"HTTP {e.code} ({model_name}): {body}")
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


def review_tier_hands(
    hands: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    stakes_label: str = "100/200",
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Review all hands of a given stakes tier for a day, reusing cached reviews unless force=True."""
    reviews = dict(existing_reviews)
    if not hands:
        return reviews

    provider, cfg = detect_provider()
    if not provider:
        print(
            f"[AI] 未检测到 GEMINI_API_KEY 或 OPENAI_API_KEY，跳过 {stakes_label} 自动 AI 复盘"
            "（将保留已有缓存复盘；在 GitHub Secrets 配置 Key 后即可每日自动生成）。"
        )
        return reviews

    print(f"[AI] 使用 {provider} ({cfg['model']}) 对 {len(hands)} 手 {stakes_label} 牌局生成复盘...")
    for idx, hand in enumerate(hands, start=1):
        key = str(hand["hid"])
        if not force and key in reviews and reviews[key].get("streets"):
            print(f"[AI] [{stakes_label}] ({idx}/{len(hands)}) Hand {key} 已有缓存复盘，跳过。")
            continue
        try:
            print(f"[AI] [{stakes_label}] ({idx}/{len(hands)}) 正在复盘 Hand {key} (Pot {hand['pot']:,})...")
            reviews[key] = review_hand(hand, provider, cfg)
            time.sleep(1.5)
        except Exception as e:
            print(f"[AI] [{stakes_label}] Hand {key} 复盘失败，已跳过：{e}")

    return reviews


def review_100_200_hands(
    hands_100_200: list[dict[str, Any]],
    existing_reviews: dict[str, dict[str, Any]],
    force: bool = False,
) -> dict[str, dict[str, Any]]:
    """Backwards-compatible wrapper for 100/200 reviews."""
    return review_tier_hands(hands_100_200, existing_reviews, stakes_label="100/200", force=force)
