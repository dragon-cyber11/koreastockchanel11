"""휴장일용 '최근 강세 테마' 순위.

네이버 테마 목록은 마지막 거래일 등락만 준다. 그래서 테마에 속한 종목들의 일봉으로
최근 5·20거래일 평균 수익률을 직접 계산해 줄 세운다. 결과는 하루 동안 .cache/ 에 둔다.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .naver import _daily, _is_common_stock, _num
from .themes import _all_theme_nos, _detail

CACHE = Path(__file__).resolve().parent.parent / ".cache"
KST = timezone(timedelta(hours=9))
DAYS = 61            # 60거래일 수익률까지
MIN_STOCKS = 5       # 이보다 적으면 평균이 의미 없음
MIN_VALUE_EOK = 500  # 최근 5거래일 테마 거래대금 합계 하한(억원)


def _pool(fn, items, workers=4) -> dict:
    def safe(x):
        try:
            return x, fn(x)
        except Exception:  # noqa: BLE001 - 일부 실패는 빼고 계산
            return x, None
    with ThreadPoolExecutor(workers) as ex:
        return {k: v for k, v in ex.map(safe, items) if v}


def _ret(closes: list, n: int) -> float | None:
    return (closes[-1] / closes[-n - 1] - 1) * 100 if len(closes) > n and closes[-n - 1] else None


def _avg(vals: list) -> float | None:
    """한두 종목의 급등이 평균을 끌어올리지 않게 ±50%로 잘라서 평균."""
    vals = [max(-50.0, min(50.0, v)) for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def ranking() -> list[dict]:
    path = CACHE / f"theme_rank_{datetime.now(KST):%Y%m%d}.json"
    if path.exists():
        return json.loads(path.read_text())

    details = _pool(_detail, _all_theme_nos())
    codes = {s["itemCode"] for j in details.values() for s in j.get("stocks") or [] if _is_common_stock(s)}
    daily = _pool(lambda c: _daily(c, DAYS), sorted(codes))
    last_day = max((r[-1][0] for r in daily.values()), default="")

    out = []
    for no, j in details.items():
        reasons = j.get("themeItemInfoMap") or {}
        stocks = []
        for s in j.get("stocks") or []:
            rows = daily.get(s["itemCode"])
            if not rows or rows[-1][0] != last_day:  # 거래정지 등
                continue
            closes = [r[4] for r in rows]
            stocks.append({
                "code": s["itemCode"], "name": s["stockName"], "price": closes[-1],
                "d1": _ret(closes, 1), "d5": _ret(closes, 5), "d20": _ret(closes, 20),
                "value5": sum(r[4] * r[5] for r in rows[-5:]) / 1e8,
                "cap": _num(s.get("marketValue")) or 0, "reason": reasons.get(s["itemCode"], ""),
            })
        d5 = _avg([s["d5"] for s in stocks])
        value5 = sum(s["value5"] for s in stocks)
        if len(stocks) < MIN_STOCKS or d5 is None or value5 < MIN_VALUE_EOK:
            continue
        # 동일 비중 테마 지수: 60거래일 내내 거래된 종목만, 시작일 = 100
        full = [daily[s["code"]] for s in stocks if len(daily[s["code"]]) >= DAYS]
        index = []
        if len(full) >= 3:
            for i in range(DAYS):
                index.append([full[0][i][0], sum(r[i][4] / r[0][4] for r in full) / len(full) * 100])
        stocks.sort(key=lambda s: -s["value5"])
        out.append({
            "no": no, "name": (j.get("groupInfo") or {}).get("name", ""), "desc": j.get("themeDescription") or "",
            "last_day": last_day, "d1": _avg([s["d1"] for s in stocks]), "d5": d5,
            "d20": _avg([s["d20"] for s in stocks]), "up5": sum(1 for s in stocks if (s["d5"] or 0) > 0),
            "value5": value5, "stocks": stocks, "index": index,
        })
    out.sort(key=lambda t: -t["d5"])
    for i, t in enumerate(out, 1):
        t["rank"] = i
    if out:
        CACHE.mkdir(exist_ok=True)
        for old in CACHE.glob("theme_rank_*.json"):
            old.unlink()
        path.write_text(json.dumps(out, ensure_ascii=False))
    return out


def pick(posted_nos: set[int]) -> dict | None:
    """아직 안 다룬 테마 중 가장 강한 것. 이미 올린 테마와 종목이 절반 이상 겹치면 건너뛴다."""
    ranks = ranking()
    done = [{s["code"] for s in t["stocks"]} for t in ranks if t["no"] in posted_nos]
    for t in ranks:
        mine = {s["code"] for s in t["stocks"]}
        if t["no"] in posted_nos:
            continue
        if any(len(mine & d) / min(len(mine), len(d)) >= 0.5 for d in done):
            continue
        return t
    return None
