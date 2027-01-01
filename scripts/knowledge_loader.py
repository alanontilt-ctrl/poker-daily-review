"""Load persistent poker knowledge base (`knowledge/`) and retrieve hand-relevant
GTO Wizard solver lessons & player profiles dynamically.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT_DIR / "knowledge"


def load_pool_profile() -> str:
    path = KNOWLEDGE_DIR / "pool_profile.md"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def load_player_db() -> dict[str, Any]:
    path = KNOWLEDGE_DIR / "player_db.json"
    if not path.exists():
        return {"players": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"players": {}}
    except Exception:
        return {"players": {}}


def load_solver_lessons() -> list[dict[str, Any]]:
    path = KNOWLEDGE_DIR / "solver_lessons.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        lessons = data.get("lessons") if isinstance(data, dict) else []
        return [x for x in lessons if isinstance(x, dict)]
    except Exception:
        return []


def retrieve_relevant_lessons(facts: dict[str, Any], max_items: int = 3) -> list[dict[str, str]]:
    """Score and return the top `max_items` most relevant solver lessons for this hand."""
    lessons = load_solver_lessons()
    if not lessons:
        return []

    haystack_parts = [
        str(facts.get("pot_type") or ""),
        str(facts.get("hero_relative_position") or ""),
        str(facts.get("stack_depth_bucket") or ""),
        str(facts.get("showdown_type") or ""),
        str(facts.get("stakes") or ""),
        str((facts.get("board_texture_facts") or {}).get("final_board", {}).get("summary") or ""),
        str((facts.get("hero_hand_category") or {}).get("category") or ""),
        str((facts.get("hero_hand_category") or {}).get("kicker_verified") or ""),
        " ".join((facts.get("hero_hand_category") or {}).get("blockers_and_draws") or []),
    ]
    if any(st.get("street") == "River" for st in (facts.get("streets") or [])):
        haystack_parts.append("河牌")
    haystack = " ".join(haystack_parts).lower()

    scored: list[tuple[int, dict[str, Any]]] = []
    for item in lessons:
        triggers = [str(t).strip().lower() for t in (item.get("triggers") or []) if str(t).strip()]
        hits = sum(1 for t in triggers if t in haystack)
        if hits > 0:
            scored.append((hits, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    out: list[dict[str, str]] = []
    for _score, item in scored[:max_items]:
        out.append(
            {
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or ""),
                "lesson": str(item.get("lesson") or ""),
                "common_pitfall": str(item.get("common_pitfall") or ""),
            }
        )
    return out


def get_knowledge_stats() -> dict[str, int]:
    players = load_player_db().get("players") or {}
    lessons = load_solver_lessons()
    return {
        "player_profiles": len(players),
        "solver_lessons": len(lessons),
    }
