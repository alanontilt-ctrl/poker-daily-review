"""Daily PokerBankrollTracker scraper + static site generator (zero daily AI cost).

Scrapes public hands for a target date (default: yesterday in UTC+8) across:
  - 50/100
  - 100/200
  - 200/400+ (200/400, 300/600, 500/1000, 1000/2000+)

Daily per-hand AI review has been completely removed; weekly 100+BB AI synthesis
runs once a week via `.github/workflows/weekly_report.yml` (`scripts/weekly_report.py`).

Usage:
  python3 -u scripts/daily_scrape.py
  python3 -u scripts/daily_scrape.py --date 2026-12-31
  python3 -u scripts/daily_scrape.py --date 2026-12-31 --rebuild-only
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Support running either `python scripts/daily_scrape.py` or `python -m scripts.daily_scrape`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.hand_parser import TZ_CST, extract_rpstart, parse_hand
from scripts.pool_analyzer import save_day_pool_stats
from scripts.site_builder import build_all_pages
from scripts.weekly_report import build_weekly_report

DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
STATE_FILE = DATA_DIR / "state.json"
MANIFEST_FILE = DATA_DIR / "manifest.json"

DEFAULT_ANCHOR_HID = 814086
DEFAULT_MAX_POT_BB = 1200.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def fetch_hand_page(hid: int, retries: int = 4) -> tuple[str, dict[str, Any] | None, int | None]:
    """Fetch a single replayer page with polite rate limiting & backoff."""
    url = f"https://pokerbankrolltracker.net/replayer/{hid}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                html_text = resp.read().decode("utf-8", "ignore")
            status, _hid, payload, ts_ms = extract_rpstart(html_text)
            return (status, payload, ts_ms)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ("not_found", None, None)
            if e.code in {403, 429, 500, 502, 503, 504}:
                wait_s = min(30.0, (2.0**attempt) + random.uniform(0.5, 1.5))
                print(f"[HTTP {e.code}] hid={hid}, backoff {wait_s:.1f}s (attempt {attempt}/{retries})")
                time.sleep(wait_s)
                continue
            return ("not_found", None, None)
        except Exception as e:
            wait_s = min(15.0, 1.5 * attempt)
            print(f"[ERR] hid={hid}: {e}, retry in {wait_s:.1f}s")
            time.sleep(wait_s)
    return ("not_found", None, None)


def find_nearby_public(hid: int, max_offset: int = 40) -> tuple[int | None, int | None]:
    """Probe around `hid` to locate a nearby public hand and its timestamp."""
    offsets = [0]
    for d in range(1, max_offset + 1):
        offsets.append(d)
        offsets.append(-d)
    for off in offsets:
        cand = hid + off
        if cand <= 0:
            continue
        status, _payload, ts_ms = fetch_hand_page(cand)
        time.sleep(random.uniform(0.25, 0.38))
        if status == "ok" and ts_ms is not None:
            return (cand, ts_ms)
    return (None, None)


def find_scan_start(target_start_ms: int, anchor_hid: int) -> int:
    """Locate a Hand-ID safely before `target_start_ms` using exponential stepping + binary search."""
    cur_hid, cur_ts = find_nearby_public(anchor_hid)
    if cur_hid is None or cur_ts is None:
        print(f"[WARN] 无法在锚点 {anchor_hid} 附近找到公开手牌，直接从锚点开始扫描。")
        return max(1, anchor_hid - 50)

    print(f"[LOCATE] 锚点附近公开牌局 hid={cur_hid}, ts={dt.datetime.fromtimestamp(cur_ts/1000, TZ_CST)}")

    lo_hid, hi_hid = cur_hid, cur_hid
    step = 200

    if cur_ts >= target_start_ms:
        # Step backward until strictly before target_start_ms
        hi_hid = cur_hid
        while True:
            probe = max(1, lo_hid - step)
            p_hid, p_ts = find_nearby_public(probe)
            if p_hid is None or p_ts is None:
                lo_hid = probe
                break
            if p_ts < target_start_ms:
                lo_hid = p_hid
                break
            hi_hid = p_hid
            lo_hid = probe
            step = min(2000, step * 2)
            if probe == 1:
                break
    else:
        # Step forward until >= target_start_ms
        lo_hid = cur_hid
        while True:
            probe = hi_hid + step
            p_hid, p_ts = find_nearby_public(probe)
            if p_hid is None or p_ts is None:
                # Reached end of existing IDs; hi_hid stays upper bound
                hi_hid = probe
                break
            if p_ts >= target_start_ms:
                hi_hid = p_hid
                break
            lo_hid = p_hid
            hi_hid = probe
            step = min(2000, step * 2)

    # Binary search between lo_hid and hi_hid
    while hi_hid - lo_hid > 40:
        mid = (lo_hid + hi_hid) // 2
        m_hid, m_ts = find_nearby_public(mid, max_offset=18)
        if m_hid is None or m_ts is None:
            hi_hid = mid
            continue
        if m_ts < target_start_ms:
            lo_hid = m_hid
        else:
            hi_hid = m_hid

    start_hid = max(1, lo_hid - 15)
    print(f"[LOCATE] 锁定起始扫描 ID: {start_hid}")
    return start_hid


def prune_oversized_hands(day_data: dict[str, Any], max_pot_bb: float = DEFAULT_MAX_POT_BB) -> int:
    """Remove any hands with pot_bb > max_pot_bb in place and update oversized_skipped."""
    removed = 0
    hands_by_tier = day_data.get("hands") or {}
    for tier in list(hands_by_tier.keys()):
        orig = hands_by_tier.get(tier) or []
        kept = [h for h in orig if float(h.get("pot_bb") or 0.0) <= max_pot_bb]
        diff = len(orig) - len(kept)
        if diff > 0:
            removed += diff
            hands_by_tier[tier] = kept
    if removed > 0:
        day_data["oversized_skipped"] = int(day_data.get("oversized_skipped") or 0) + removed
    else:
        day_data.setdefault("oversized_skipped", int(day_data.get("oversized_skipped") or 0))
    return removed


def scrape_day(target_date: str, max_pot_bb: float = DEFAULT_MAX_POT_BB) -> tuple[dict[str, Any], int]:
    """Scrape all public target-stakes hands (pot <= max_pot_bb) for `target_date` (YYYY-MM-DD, UTC+8)."""
    day_dt = dt.datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=TZ_CST)
    start_ms = int(day_dt.timestamp() * 1000)
    end_ms = int((day_dt + dt.timedelta(days=1)).timestamp() * 1000)

    state = load_json(STATE_FILE, {})
    anchor_hid = int(state.get("last_hid") or DEFAULT_ANCHOR_HID)

    start_hid = find_scan_start(start_ms, anchor_hid)
    buckets: dict[str, list[dict[str, Any]]] = {
        "50_100": [],
        "100_200": [],
        "200_400_plus": [],
    }
    private_skipped = 0
    oversized_skipped = 0
    past_end_streak = 0
    not_found_streak = 0
    last_in_day_hid = anchor_hid
    in_day_seen = False

    hid = start_hid
    scanned = 0
    print(f"[SCRAPE] 开始扫描 {target_date} (UTC+8)，起始 hid={start_hid}，底池上限 {max_pot_bb:g} BB...")

    while True:
        status, payload, ts_ms = fetch_hand_page(hid)
        scanned += 1
        time.sleep(random.uniform(0.32, 0.45))

        if status == "not_found":
            not_found_streak += 1
            if not_found_streak >= 150:
                print(f"[STOP] 连续 {not_found_streak} 个空页面，停止于 hid={hid}")
                break
            hid += 1
            continue

        not_found_streak = 0

        if status == "private":
            if in_day_seen:
                private_skipped += 1
            hid += 1
            continue

        assert payload is not None and ts_ms is not None
        if ts_ms < start_ms:
            hid += 1
            continue

        if ts_ms >= end_ms:
            past_end_streak += 1
            if past_end_streak >= 10:
                print(f"[STOP] 连续 {past_end_streak} 手超过目标日期，停止于 hid={hid}")
                break
            hid += 1
            continue

        # Inside target_date!
        in_day_seen = True
        past_end_streak = 0
        last_in_day_hid = hid

        try:
            hand = parse_hand(hid, payload, ts_ms)
        except Exception as e:
            print(f"[WARN] 解析 hid={hid} 失败，已跳过：{e}")
            hid += 1
            continue

        st_key = hand.get("stakes_key")
        if st_key in buckets:
            pot_bb = float(hand.get("pot_bb") or 0.0)
            if pot_bb > max_pot_bb:
                oversized_skipped += 1
                print(
                    f"[SKIP >{max_pot_bb:g}BB] {target_date} {hand['time']} | hid={hid} "
                    f"| {hand['stakes_label']} | Pot {hand['pot']:,} ({pot_bb} BB)"
                )
            else:
                buckets[st_key].append(hand)
                print(
                    f"[HIT] {target_date} {hand['time']} | hid={hid} | {hand['stakes_label']} "
                    f"| {hand['game_type']} | Pot {hand['pot']:,} ({pot_bb} BB)"
                )

        if scanned % 100 == 0:
            print(
                f"[PROGRESS] 已扫 {scanned} 页 (当前 hid={hid}) | "
                f"50/100={len(buckets['50_100'])}, 100/200={len(buckets['100_200'])}, "
                f"200/400+={len(buckets['200_400_plus'])}, >{max_pot_bb:g}BB={oversized_skipped}, private={private_skipped}"
            )
        hid += 1

    day_data = {
        "date": target_date,
        "private_skipped": private_skipped,
        "oversized_skipped": oversized_skipped,
        "max_pot_bb": max_pot_bb,
        "scraped_at": dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8"),
        "hands": buckets,
    }
    return (day_data, last_in_day_hid)


def _manifest_entry_from_day(day_data: dict[str, Any], max_pot_bb: float) -> dict[str, Any]:
    hands = day_data.get("hands") or {}
    h50 = hands.get("50_100") or []
    h100 = hands.get("100_200") or []
    h200 = hands.get("200_400_plus") or []
    c100bb_50 = sum(1 for h in h50 if 100.0 <= float(h.get("pot_bb") or 0) <= max_pot_bb)
    c100bb_100 = sum(1 for h in h100 if 100.0 <= float(h.get("pot_bb") or 0) <= max_pot_bb)
    small_cnt = sum(1 for h in (h50 + h100) if 0 < float(h.get("pot_bb") or 0) < 100.0)
    return {
        "date": day_data["date"],
        "count_50_100": len(h50),
        "count_100_200": len(h100),
        "count_200_400_plus": len(h200),
        "count_100bb_50_100": c100bb_50,
        "count_100bb_100_200": c100bb_100,
        "count_small_pots": small_cnt,
        "oversized_skipped": int(day_data.get("oversized_skipped") or 0),
        "private_skipped": int(day_data.get("private_skipped") or 0),
    }


def update_manifest(day_data: dict[str, Any], max_pot_bb: float = DEFAULT_MAX_POT_BB) -> dict[str, Any]:
    manifest = load_json(MANIFEST_FILE, {"days": [], "updated_at": ""})
    existing_days: list[dict[str, Any]] = [
        d for d in manifest.get("days", []) if d.get("date") != day_data["date"]
    ]
    cleaned_days: list[dict[str, Any]] = []
    for d in existing_days:
        hp = DATA_DIR / f"hands_{d['date']}.json"
        if hp.exists():
            hd = load_json(hp, {})
            removed = prune_oversized_hands(hd, max_pot_bb=max_pot_bb)
            if removed > 0:
                print(f"[PRUNE] 历史日期 {d['date']} 过滤掉 {removed} 手 >{max_pot_bb:g}BB 底池")
                save_json(hp, hd)
            ps = save_day_pool_stats(DATA_DIR, hd)
            print(f"[POOL] {d['date']} 小底池(<100BB) 玩家池统计已更新：{ps['metrics']['sample_count']} 手")
            cleaned_days.append(_manifest_entry_from_day(hd, max_pot_bb))
        else:
            entry = {k: v for k, v in d.items() if k not in {"reviewed_50_100", "reviewed_100_200"}}
            cleaned_days.append(entry)

    ps_target = save_day_pool_stats(DATA_DIR, day_data)
    print(f"[POOL] {day_data['date']} 小底池(<100BB) 玩家池统计已生成：{ps_target['metrics']['sample_count']} 手")
    cleaned_days.append(_manifest_entry_from_day(day_data, max_pot_bb))
    cleaned_days.sort(key=lambda d: d["date"], reverse=True)
    manifest["days"] = cleaned_days
    manifest["max_pot_bb"] = max_pot_bb
    manifest["updated_at"] = dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    save_json(MANIFEST_FILE, manifest)
    return manifest


def main() -> None:
    yesterday_cst = (dt.datetime.now(TZ_CST) - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    parser = argparse.ArgumentParser(description="PokerBankrollTracker 每日手牌抓取与纯牌谱站点生成")
    parser.add_argument("--date", default=yesterday_cst, help="目标日期 YYYY-MM-DD (UTC+8)，默认昨天")
    parser.add_argument("--max-pot-bb", type=float, default=DEFAULT_MAX_POT_BB, help="最大底池 BB 上限（默认 1200，超过不抓取）")
    parser.add_argument("--rebuild-only", action="store_true", help="跳过网络抓取，仅基于本地 data/ 重建 HTML")
    parser.add_argument("--weekly-summary", action="store_true", help="立即调用 AI 刷新每周 100-1200BB 周报")
    args = parser.parse_args()

    target_date = args.date.strip()
    max_pot_bb = float(args.max_pot_bb)
    hands_file = DATA_DIR / f"hands_{target_date}.json"

    if args.rebuild_only:
        day_data = load_json(hands_file, None)
        if not day_data:
            raise SystemExit(f"找不到本地数据文件: {hands_file}")
        removed = prune_oversized_hands(day_data, max_pot_bb=max_pot_bb)
        if removed > 0:
            print(f"[PRUNE] {target_date} 过滤掉 {removed} 手 >{max_pot_bb:g}BB 底池")
            save_json(hands_file, day_data)
        print(f"[REBUILD] 加载本地数据 {hands_file}")
    else:
        day_data, last_hid = scrape_day(target_date, max_pot_bb=max_pot_bb)
        save_json(hands_file, day_data)
        state = load_json(STATE_FILE, {})
        if not state.get("last_date") or target_date >= state.get("last_date", ""):
            save_json(STATE_FILE, {"last_hid": last_hid, "last_date": target_date})

    manifest = update_manifest(day_data, max_pot_bb=max_pot_bb)
    build_all_pages(DATA_DIR, DOCS_DIR, manifest)
    build_weekly_report(
        DATA_DIR,
        DOCS_DIR,
        manifest,
        max_pot_bb=max_pot_bb,
        generate_summary=args.weekly_summary,
    )
    print(f"[DONE] {target_date} 处理完成！纯牌谱日常页面、小底池玩家池统计与 100-{max_pot_bb:g}BB 周报索引已更新至 {DOCS_DIR}")


if __name__ == "__main__":
    main()
