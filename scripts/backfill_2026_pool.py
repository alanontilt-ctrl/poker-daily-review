"""Resumable full-year 2026 PokerBankrollTracker 50/100 & 100/200 pool backfill scraper.

Features:
  - Binary-searches exact Hand-ID boundaries for every month of 2026 (2026-01 .. 2026-12, UTC+8).
  - Polite keep-alive HTTPS connection pooling per worker thread (`http.client.HTTPSConnection`)
    with adaptive rate-limit backoff (HTTP 429/403/5xx).
  - Enforces `Pot <= 1200BB` cap and stores ONLY compact behavioral feature vectors for
    `50/100` and `100/200` in `data/pool_2026/month_2026-MM.json` (no raw HTML, no single-hand AI).
  - Checkpointable & resumable per month AND mid-month (every 5,000 IDs or time budget), so long
    full-year backfills safely complete across one or more GitHub Actions runs with zero lost work.

Usage:
  python3 -u scripts/backfill_2026_pool.py --probe-only
  python3 -u scripts/backfill_2026_pool.py --workers 8 --time-budget-minutes 270
  python3 -u scripts/backfill_2026_pool.py --months 2026-12,2026-11 --workers 8 --generate-ai
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import http.client
import json
import random
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.hand_parser import TZ_CST, extract_rpstart, parse_hand
from scripts.knowledge_loader import load_player_db
from scripts.pool_analyzer import DEFAULT_MAX_POT_BB, extract_pool_feature
from scripts.pool_report import build_pool_2026_page

DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
POOL_DIR = DATA_DIR / "pool_2026"
PROGRESS_FILE = POOL_DIR / "progress.json"

HOST = "pokerbankrolltracker.net"
_ACTIVE_HOST = HOST
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_SSL_CTX = ssl.create_default_context()
_THREAD_LOCAL = threading.local()
_RATE_LOCK = threading.Lock()
_GLOBAL_BACKOFF_UNTIL = 0.0
_CONSECUTIVE_RATE_LIMITS = 0


def detect_canonical_host(sample_hid: int = 814872) -> str:
    """Resolve any apex->www redirect once using urllib so keep-alive connections hit canonical host directly."""
    global _ACTIVE_HOST
    url = f"https://{HOST}/replayer/{sample_hid}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            final_url = resp.geturl()
            body = resp.read().decode("utf-8", "ignore")
            parsed = urllib.parse.urlparse(final_url)
            if parsed.netloc:
                _ACTIVE_HOST = parsed.netloc
            st, _hid, _p, ts = extract_rpstart(body)
            dt_str = (
                dt.datetime.fromtimestamp(ts / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M")
                if ts
                else "none"
            )
            print(f"[INIT] canonical_host={_ACTIVE_HOST} | sample hid={sample_hid} -> status={st} ts={dt_str} UTC+8")
    except Exception as e:
        print(f"[INIT] canonical host probe warning: {e}, keeping {_ACTIVE_HOST}")
    return _ACTIVE_HOST


def _get_conn() -> http.client.HTTPSConnection:
    conn = getattr(_THREAD_LOCAL, "conn", None)
    if conn is None or getattr(_THREAD_LOCAL, "conn_host", None) != _ACTIVE_HOST:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        conn = http.client.HTTPSConnection(_ACTIVE_HOST, timeout=18, context=_SSL_CTX)
        _THREAD_LOCAL.conn = conn
        _THREAD_LOCAL.conn_host = _ACTIVE_HOST
    return conn


def _reset_conn() -> None:
    conn = getattr(_THREAD_LOCAL, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        _THREAD_LOCAL.conn = None


def _note_rate_limit(code: int) -> None:
    global _GLOBAL_BACKOFF_UNTIL, _CONSECUTIVE_RATE_LIMITS
    with _RATE_LOCK:
        _CONSECUTIVE_RATE_LIMITS += 1
        pause_s = min(45.0, 2.5 * (1.6 ** min(_CONSECUTIVE_RATE_LIMITS, 6)))
        _GLOBAL_BACKOFF_UNTIL = max(_GLOBAL_BACKOFF_UNTIL, time.monotonic() + pause_s)
        print(f"[BACKOFF] HTTP {code}, 全局减速 {pause_s:.1f}s (streak={_CONSECUTIVE_RATE_LIMITS})")


def _note_success() -> None:
    global _CONSECUTIVE_RATE_LIMITS
    if _CONSECUTIVE_RATE_LIMITS > 0:
        with _RATE_LOCK:
            _CONSECUTIVE_RATE_LIMITS = max(0, _CONSECUTIVE_RATE_LIMITS - 1)


def fetch_hand_fast(hid: int, delay_s: float = 0.03, retries: int = 4) -> tuple[str, dict[str, Any] | None, int | None]:
    """Fetch a single replayer page reusing TLS keep-alive socket with adaptive backoff."""
    global _ACTIVE_HOST
    path = f"/replayer/{hid}"
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Connection": "keep-alive",
    }
    for attempt in range(1, retries + 1):
        wait_until = _GLOBAL_BACKOFF_UNTIL
        now = time.monotonic()
        if wait_until > now:
            time.sleep(wait_until - now + random.uniform(0.05, 0.35))
        elif delay_s > 0:
            time.sleep(delay_s * random.uniform(0.7, 1.3))

        try:
            conn = _get_conn()
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            code = resp.status
            if resp.will_close:
                _reset_conn()
            if code == 200:
                _note_success()
                html_text = body.decode("utf-8", "ignore")
                status, _hid, payload, ts_ms = extract_rpstart(html_text)
                return (status, payload, ts_ms)
            if code in {301, 302, 303, 307, 308}:
                loc = resp.getheader("Location") or ""
                parsed = urllib.parse.urlparse(loc)
                if parsed.netloc and parsed.netloc != _ACTIVE_HOST:
                    _ACTIVE_HOST = parsed.netloc
                    _reset_conn()
                if parsed.path:
                    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
                    continue
                return ("not_found", None, None)
            if code == 404:
                _note_success()
                return ("not_found", None, None)
            if code in {403, 429, 500, 502, 503, 504}:
                _reset_conn()
                _note_rate_limit(code)
                time.sleep(min(25.0, (1.8**attempt) + random.uniform(0.3, 1.0)))
                continue
            print(f"[HTTP {code}] hid={hid}")
            return ("not_found", None, None)
        except Exception:
            _reset_conn()
            if attempt < retries:
                time.sleep(min(10.0, 1.0 * attempt))
    return ("error", None, None)


def probe_public_ts(hid: int, max_offset: int = 20) -> tuple[str, int, int] | None:
    """Find a nearby public hand's ('ok', actual_hid, ts_ms) near `hid`.

    Uses exponentially widening offsets so even a 500-hand private upload session
    by one player is skipped in ~20 HTTP requests instead of being misclassified as 404.
    Returns ('missing', hid, 0) ONLY on actual HTTP 404 / non-existent streaks (zero private/ok).
    """
    _ = max_offset
    offsets = [0, 1, -1, 3, -3, 7, -7, 15, -15, 31, -31, 63, -63, 127, -127, 255, -255, 511, -511, 900, -900]
    priv_cnt = 0
    nf_cnt = 0
    for off in offsets:
        c = hid + off
        if c <= 1:
            continue
        st, _p, ts = fetch_hand_fast(c, delay_s=0.01)
        if st == "ok" and ts is not None:
            return ("ok", c, ts)
        if st == "private":
            priv_cnt += 1
        elif st == "not_found":
            nf_cnt += 1
            if nf_cnt >= 10 and priv_cnt == 0:
                return ("missing", c, 0)
    if priv_cnt > 0:
        return ("all_private", hid, 0)
    return ("missing", hid, 0)


def find_earliest_valid_hid(lo_missing: int, hi_valid: int) -> tuple[int, int]:
    """Binary search for the earliest surviving public hand between a missing hid and a valid hid."""
    left, right = max(1, lo_missing), hi_valid
    best_h, best_ts = hi_valid, 0
    for _ in range(20):
        if right - left <= 50:
            break
        mid = (left + right) // 2
        res = probe_public_ts(mid, max_offset=20)
        if res is None or res[0] != "ok":
            left = mid + 1
        else:
            best_h, best_ts = res[1], res[2]
            right = min(mid, res[1])
    return (max(1, right - 25), best_ts)


def find_first_hid_at_or_after(target_ms: int, lo: int, hi: int) -> int:
    """Binary search for the approximate first Hand-ID with timestamp >= target_ms inside valid [lo, hi]."""
    left, right = max(1, lo), max(lo + 1, hi)
    for _ in range(22):
        if right - left <= 60:
            break
        mid = (left + right) // 2
        res = probe_public_ts(mid, max_offset=20)
        if res is None or res[0] != "ok":
            # Missing inside [lo, valid_hi] means older/expired -> search higher
            left = mid + 1
            continue
        _, actual_hid, ts_ms = res
        if ts_ms < target_ms:
            left = max(mid + 1, min(right, actual_hid + 1))
        else:
            right = min(mid, actual_hid) if actual_hid >= left else mid
    return max(1, left - 25)


def discover_2026_month_bounds(upper_hid: int = 814872) -> tuple[dict[str, dict[str, int]], dict[str, Any]]:
    """Probe backwards from `upper_hid` to find true 2026 coverage & exact monthly Hand-ID bounds."""
    jan2027_ms = int(dt.datetime(2027, 1, 1, tzinfo=TZ_CST).timestamp() * 1000)
    jan2026_ms = int(dt.datetime(2026, 1, 1, tzinfo=TZ_CST).timestamp() * 1000)

    # Confirm upper bound on an existing hand >= 2027-01-01
    hi = upper_hid
    hi_ts = 0
    for _ in range(15):
        res = probe_public_ts(hi, max_offset=20)
        if res and res[0] == "ok":
            hi, hi_ts = res[1], res[2]
            dt_str = dt.datetime.fromtimestamp(hi_ts / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M")
            print(f"[BOUNDS-HI] hid={hi} -> {dt_str} UTC+8")
            if hi_ts >= jan2027_ms:
                break
            hi = hi + 300
        else:
            hi = max(1, hi - 500)

    # Step backwards along a clean ladder to map valid history and find either <2026-01-01 or earliest surviving hand
    offsets = [2000, 5000, 10000, 20000, 35000, 50000, 75000, 100000, 130000, 160000, 200000, 260000, 350000, 500000]
    last_valid_hid = hi
    last_valid_ts = hi_ts
    first_missing_hid: int | None = None
    reached_pre_2026 = False

    for off in offsets:
        cand = hi - off
        if cand <= 1:
            first_missing_hid = 1
            break
        res = probe_public_ts(cand, max_offset=20)
        if res and res[0] == "ok":
            actual_h, ts_ms = res[1], res[2]
            dt_str = dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M")
            print(f"[LADDER] hid={actual_h} (-{off:,}) -> {dt_str} UTC+8")
            last_valid_hid, last_valid_ts = actual_h, ts_ms
            if ts_ms < jan2026_ms:
                reached_pre_2026 = True
                break
        elif res and res[0] == "all_private":
            print(f"[LADDER] hid={cand} (-{off:,}) -> ALL_PRIVATE (继续向更早探测)")
            continue
        else:
            print(f"[LADDER] hid={cand} (-{off:,}) -> MISSING/404")
            first_missing_hid = cand
            break

    if reached_pre_2026:
        lo_valid = last_valid_hid
        earliest_ts = last_valid_ts
    elif first_missing_hid is not None:
        lo_valid, earliest_ts = find_earliest_valid_hid(first_missing_hid, last_valid_hid)
        e_str = dt.datetime.fromtimestamp(earliest_ts / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M") if earliest_ts else "unknown"
        print(f"[EARLIEST] 站点最早可访问牌谱约 hid={lo_valid} ({e_str} UTC+8)")
    else:
        lo_valid = last_valid_hid
        earliest_ts = last_valid_ts

    print(f"[BOUNDS] 有效搜索区间 lo={lo_valid}, hi={hi}")
    end_2026_h = find_first_hid_at_or_after(jan2027_ms, lo_valid, hi) + 40
    print(f"[BOUNDS] 2026-12 终点约 hid={end_2026_h}")

    bounds: dict[str, dict[str, int]] = {}
    cur_lo = lo_valid
    month_starts: list[tuple[str, int, int]] = []
    for m in range(1, 13):
        m_ms = int(dt.datetime(2026, m, 1, tzinfo=TZ_CST).timestamp() * 1000)
        next_ms = int((dt.datetime(2026, m + 1, 1, tzinfo=TZ_CST) if m < 12 else dt.datetime(2027, 1, 1, tzinfo=TZ_CST)).timestamp() * 1000)
        if earliest_ts and next_ms <= earliest_ts:
            print(f"[BOUNDS] 2026-{m:02d} 早于站点最早可访问记录，跳过")
            continue
        if earliest_ts and m_ms <= earliest_ts < next_ms:
            start_h = lo_valid
        else:
            start_h = find_first_hid_at_or_after(m_ms, cur_lo, end_2026_h)
        month_starts.append((f"2026-{m:02d}", m_ms, next_ms, start_h))
        cur_lo = max(cur_lo, start_h)
        print(f"[BOUNDS] 2026-{m:02d} 起点约 hid={start_h}")

    for i, (m_str, m_ms, next_ms, s_h) in enumerate(month_starts):
        if i + 1 < len(month_starts):
            e_h = month_starts[i + 1][3] + 35
        else:
            e_h = end_2026_h
        bounds[m_str] = {
            "start_hid": s_h,
            "end_hid": max(s_h, e_h),
            "start_ms": m_ms,
            "end_ms": next_ms,
        }

    discovery_meta = {
        "earliest_valid_hid": lo_valid,
        "earliest_valid_date": dt.datetime.fromtimestamp(earliest_ts / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M UTC+8") if earliest_ts else "",
        "end_2026_hid": end_2026_h,
        "reached_pre_2026": reached_pre_2026,
    }
    return (bounds, discovery_meta)


def load_progress() -> dict[str, Any]:
    if PROGRESS_FILE.exists():
        return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    return {
        "bounds": {},
        "completed_months": [],
        "month_cursors": {},
        "total_scanned_ids": 0,
        "total_target_ids": 0,
        "oversized_skipped": 0,
        "private_skipped": 0,
        "status": "init",
    }


def save_progress(prog: dict[str, Any]) -> None:
    POOL_DIR.mkdir(parents=True, exist_ok=True)
    prog["updated_at"] = dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    PROGRESS_FILE.write_text(json.dumps(prog, ensure_ascii=False, indent=2), encoding="utf-8")


def scan_month(
    month_str: str,
    bound: dict[str, int],
    prog: dict[str, Any],
    player_db: dict[str, Any],
    workers: int,
    delay_s: float,
    max_pot_bb: float,
    deadline_monotonic: float,
) -> bool:
    """Scan one month chunk-by-chunk with checkpointing. Returns True if month finished, False if paused by time budget."""
    m_file = POOL_DIR / f"month_{month_str}.json"
    if m_file.exists():
        m_data = json.loads(m_file.read_text(encoding="utf-8"))
    else:
        m_data = {
            "month": month_str,
            "completed": False,
            "scanned_ids": 0,
            "private_skipped": 0,
            "oversized_skipped": 0,
            "50_100": [],
            "100_200": [],
        }

    seen_50 = {int(x["hid"]) for x in m_data.get("50_100") or []}
    seen_100 = {int(x["hid"]) for x in m_data.get("100_200") or []}

    start_hid = int(prog.get("month_cursors", {}).get(month_str) or bound["start_hid"])
    end_hid = int(bound["end_hid"])
    start_ms = int(bound["start_ms"])
    end_ms = int(bound["end_ms"])

    if start_hid > end_hid:
        m_data["completed"] = True
        m_file.write_text(json.dumps(m_data, ensure_ascii=False), encoding="utf-8")
        return True

    print(
        f"[MONTH {month_str}] 开始扫描 hid={start_hid}..{end_hid} "
        f"(剩余 {end_hid - start_hid + 1:,} IDs, workers={workers})..."
    )

    chunk_size = 1500
    cur = start_hid
    t_month_start = time.monotonic()

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        while cur <= end_hid:
            if time.monotonic() >= deadline_monotonic:
                print(f"[BUDGET] 接近时间上限，暂停于 {month_str} hid={cur}，已保存断点供下次续传。")
                prog.setdefault("month_cursors", {})[month_str] = cur
                m_file.write_text(json.dumps(m_data, ensure_ascii=False), encoding="utf-8")
                save_progress(prog)
                return False

            hi_chunk = min(end_hid, cur + chunk_size - 1)
            chunk_ids = list(range(cur, hi_chunk + 1))

            t0 = time.monotonic()
            results = list(ex.map(lambda h: (h, fetch_hand_fast(h, delay_s=delay_s)), chunk_ids))
            dt_chunk = max(0.01, time.monotonic() - t0)

            chunk_priv = 0
            chunk_over = 0
            chunk_hit_50 = 0
            chunk_hit_100 = 0

            for hid, (st, payload, ts_ms) in results:
                if st == "private":
                    chunk_priv += 1
                    continue
                if st != "ok" or payload is None or ts_ms is None:
                    continue
                if ts_ms < start_ms or ts_ms >= end_ms:
                    continue
                try:
                    hand = parse_hand(hid, payload, ts_ms)
                except Exception:
                    continue
                tk = hand.get("stakes_key")
                if tk not in {"50_100", "100_200"}:
                    continue
                pbb = float(hand.get("pot_bb") or 0.0)
                if pbb <= 0:
                    continue
                if pbb > max_pot_bb:
                    chunk_over += 1
                    continue

                date_str = dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d")
                feat = extract_pool_feature(hand, date_str, player_db=player_db)
                if tk == "50_100" and hid not in seen_50:
                    seen_50.add(hid)
                    m_data["50_100"].append(feat)
                    chunk_hit_50 += 1
                elif tk == "100_200" and hid not in seen_100:
                    seen_100.add(hid)
                    m_data["100_200"].append(feat)
                    chunk_hit_100 += 1

            n_done = len(chunk_ids)
            m_data["scanned_ids"] = int(m_data.get("scanned_ids") or 0) + n_done
            m_data["private_skipped"] = int(m_data.get("private_skipped") or 0) + chunk_priv
            m_data["oversized_skipped"] = int(m_data.get("oversized_skipped") or 0) + chunk_over

            prog["total_scanned_ids"] = int(prog.get("total_scanned_ids") or 0) + n_done
            prog["private_skipped"] = int(prog.get("private_skipped") or 0) + chunk_priv
            prog["oversized_skipped"] = int(prog.get("oversized_skipped") or 0) + chunk_over

            cur = hi_chunk + 1
            prog.setdefault("month_cursors", {})[month_str] = cur
            rate = n_done / dt_chunk
            print(
                f"[{month_str}] hid={hi_chunk} | {rate:.1f} id/s | "
                f"+50/100={chunk_hit_50} (tot {len(m_data['50_100'])}) | "
                f"+100/200={chunk_hit_100} (tot {len(m_data['100_200'])}) | "
                f">1200BB={chunk_over} | priv={chunk_priv}"
            )
            # Save checkpoint every chunk so nothing is ever lost
            m_file.write_text(json.dumps(m_data, ensure_ascii=False), encoding="utf-8")
            save_progress(prog)

    m_data["completed"] = True
    m_file.write_text(json.dumps(m_data, ensure_ascii=False), encoding="utf-8")
    elapsed = time.monotonic() - t_month_start
    print(
        f"[MONTH {month_str} DONE] 用时 {elapsed:.1f}s | "
        f"50/100={len(m_data['50_100'])} 手, 100/200={len(m_data['100_200'])} 手"
    )
    return True


def run_deep_retention_probe(workers: int = 8) -> dict[str, Any]:
    """Sample batches across 2026 ID ranges to verify exact public availability & HTML behavior."""
    check_ranges = [
        ("edge_810250_810325", list(range(810250, 810326))),
        ("sample_805000", list(range(805000, 805060))),
        ("sample_800000", list(range(800000, 800060))),
        ("sample_780000", list(range(780000, 780060))),
        ("sample_750000", list(range(750000, 750060))),
        ("sample_700000", list(range(700000, 700060))),
        ("sample_650000", list(range(650000, 650060))),
    ]
    summary: dict[str, Any] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for label, ids in check_ranges:
            res = list(ex.map(lambda h: (h, fetch_hand_fast(h, delay_s=0.02)), ids))
            counts = {"ok": 0, "private": 0, "not_found": 0, "error": 0}
            first_ok = None
            last_ok = None
            for hid, (st, _p, ts) in res:
                counts[st] = counts.get(st, 0) + 1
                if st == "ok" and ts is not None:
                    dstr = dt.datetime.fromtimestamp(ts / 1000.0, tz=TZ_CST).strftime("%Y-%m-%d %H:%M")
                    if first_ok is None:
                        first_ok = {"hid": hid, "date": dstr}
                    last_ok = {"hid": hid, "date": dstr}
            summary[label] = {"counts": counts, "first_ok": first_ok, "last_ok": last_ok}
            print(f"[DEEP-PROBE] {label}: {counts} first_ok={first_ok} last_ok={last_ok}")
    return summary


def inspect_raw_hids(hids: list[int]) -> list[dict[str, Any]]:
    """Fetch raw HTTP status + HTML snippet for specific hids to diagnose older 2026 replay format."""
    out: list[dict[str, Any]] = []
    for hid in hids:
        url = f"https://{_ACTIVE_HOST}/replayer/{hid}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                code = resp.status
                final_url = resp.geturl()
                body = resp.read().decode("utf-8", "ignore")
            st, _h, _p, ts = extract_rpstart(body)
            idx_rp = body.find("rpStart")
            rp_snip = body[max(0, idx_rp - 20) : idx_rp + 220] if idx_rp >= 0 else ""
            body_idx = body.lower().find("<body")
            body_snip = body[body_idx : body_idx + 400] if body_idx >= 0 else body[:400]
            out.append(
                {
                    "hid": hid,
                    "http": code,
                    "final_url": final_url,
                    "len": len(body),
                    "parsed_status": st,
                    "ts": ts,
                    "has_rpStart": idx_rp >= 0,
                    "rp_snip": rp_snip,
                    "body_snip": body_snip,
                }
            )
        except Exception as e:
            out.append({"hid": hid, "error": str(e)})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="2026 全年 50/100 & 100/200 玩家池数据回溯抓取器")
    parser.add_argument("--probe-only", action="store_true", help="仅二分探测 2026 各月 Hand-ID 边界并测速，不抓全量")
    parser.add_argument("--inspect-ids", default="", help="调试：查看指定逗号分隔 Hand-ID 的原始 HTML 特征")
    parser.add_argument("--months", default="", help="指定逗号分隔月份（如 2026-12,2026-11）；留空则按倒序抓完 2026 全年")
    parser.add_argument("--workers", type=int, default=8, help="并发 keep-alive 线程数（默认 8）")
    parser.add_argument("--delay", type=float, default=0.02, help="单线程基础请求间隔秒（默认 0.02）")
    parser.add_argument("--max-pot-bb", type=float, default=DEFAULT_MAX_POT_BB, help="最大底池 BB 上限（默认 1200）")
    parser.add_argument("--time-budget-minutes", type=float, default=270.0, help="单次运行时间上限分钟（默认 270）")
    parser.add_argument("--generate-ai", action="store_true", help="扫描结束后调用 Claude 生成分级别宏观玩家池总结")
    parser.add_argument("--reset-bounds", action="store_true", help="重新二分探测 2026 月度边界")
    args = parser.parse_args()

    POOL_DIR.mkdir(parents=True, exist_ok=True)
    detect_canonical_host()
    prog = load_progress()

    if args.inspect_ids.strip():
        hids = [int(x.strip()) for x in args.inspect_ids.split(",") if x.strip().isdigit()]
        prog["inspect"] = inspect_raw_hids(hids)
        save_progress(prog)
        print(json.dumps(prog["inspect"], ensure_ascii=False, indent=2))
        return

    if args.reset_bounds or not prog.get("bounds"):
        state_file = DATA_DIR / "state.json"
        upper = 814872
        if state_file.exists():
            try:
                upper = int(json.loads(state_file.read_text(encoding="utf-8")).get("last_hid") or 814872)
            except Exception:
                pass
        bounds, disc_meta = discover_2026_month_bounds(upper_hid=upper)
        prog["bounds"] = bounds
        prog["discovery"] = disc_meta
        prog["total_target_ids"] = sum(b["end_hid"] - b["start_hid"] + 1 for b in bounds.values())
        save_progress(prog)
    else:
        bounds = prog["bounds"]

    total_ids = sum(b["end_hid"] - b["start_hid"] + 1 for b in bounds.values())
    prog["total_target_ids"] = total_ids
    print(f"[PLAN] 2026 全年总计约 {total_ids:,} 个 Hand-ID（分 12 个月）")
    for m_str in sorted(bounds.keys()):
        b = bounds[m_str]
        span = b["end_hid"] - b["start_hid"] + 1
        done_mark = "✓" if m_str in (prog.get("completed_months") or []) else " "
        print(f"  [{done_mark}] {m_str}: hid {b['start_hid']}..{b['end_hid']} ({span:,} IDs)")

    if args.probe_only:
        prog["deep_probe"] = run_deep_retention_probe(workers=args.workers)
        # Run a quick 80-ID speed benchmark
        latest_m = sorted(bounds.keys())[-1]
        sample_start = bounds[latest_m]["start_hid"]
        sample_ids = list(range(sample_start, sample_start + 80))
        t0 = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            res = list(ex.map(lambda h: fetch_hand_fast(h, delay_s=args.delay), sample_ids))
        dt_bench = max(0.01, time.monotonic() - t0)
        rate = len(sample_ids) / dt_bench
        ok_cnt = sum(1 for st, _, _ in res if st in {"ok", "private", "not_found"})
        est_min = total_ids / max(rate, 1.0) / 60.0
        prog["benchmark"] = {
            "workers": args.workers,
            "delay_s": args.delay,
            "rate_ids_per_sec": round(rate, 2),
            "ok_cnt": ok_cnt,
            "sample_n": len(sample_ids),
            "est_full_year_minutes": round(est_min, 1),
        }
        prog["status"] = "probed"
        save_progress(prog)
        print(
            f"[BENCH] 80 IDs / {args.workers} workers -> {rate:.1f} id/s (ok={ok_cnt}/80) | "
            f"预估 2026 全年耗时约 {est_min:.1f} 分钟"
        )
        return

    if args.months.strip():
        target_months = [m.strip() for m in args.months.split(",") if m.strip() in bounds]
    else:
        # Scan newest to oldest so recent months appear immediately
        target_months = sorted(bounds.keys(), reverse=True)

    completed = set(prog.get("completed_months") or [])
    player_db = load_player_db()
    deadline = time.monotonic() + max(5.0, args.time_budget_minutes) * 60.0

    paused = False
    for m_str in target_months:
        if m_str in completed:
            print(f"[SKIP] {m_str} 已完成，跳过。")
            continue
        finished = scan_month(
            m_str,
            bounds[m_str],
            prog,
            player_db,
            workers=args.workers,
            delay_s=args.delay,
            max_pot_bb=args.max_pot_bb,
            deadline_monotonic=deadline,
        )
        if finished:
            completed.add(m_str)
            prog["completed_months"] = sorted(completed)
            save_progress(prog)
        else:
            paused = True
            break

    prog["status"] = "completed" if len(completed) >= 12 else ("paused" if paused else "partial")
    save_progress(prog)

    # Rebuild pool_2026.html (and optionally run Claude AI macro synthesis)
    run_ai = args.generate_ai and (len(completed) > 0)
    build_pool_2026_page(DATA_DIR, DOCS_DIR, generate_ai=run_ai, max_pot_bb=args.max_pot_bb)

    # Refresh homepage banner as well
    manifest_path = DATA_DIR / "manifest.json"
    if manifest_path.exists():
        from scripts.site_builder import build_index_html

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        (DOCS_DIR / "index.html").write_text(build_index_html(manifest, data_dir=DATA_DIR), encoding="utf-8")

    print(f"[DONE] 2026 回溯状态：{prog['status']}（已完成 {len(completed)}/12 个月）")


if __name__ == "__main__":
    main()
