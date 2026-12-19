"""주말용 '주간 인기 종목'.

네이버에는 주간 순위가 없어서 직접 계산한다.
  후보 = 평일마다 기록해 둔 그날의 급등·거래대금·검색 상위 종목(.state/universe.json)
       + 지금 볼 수 있는 상승률·거래대금·검색 상위
  각 후보의 최근 일봉으로 '이번 주'(마지막 거래일이 속한 주) 등락률과 거래대금을 계산해
  등락률이 큰 순으로 줄 세운다. 계산 결과는 하루 동안 .cache/ 에 저장해 글마다 다시 계산하지 않는다.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .naver import Candidate, _daily, _is_common_stock, _list

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE = ROOT / ".state" / "universe.json"
CACHE = ROOT / ".cache"
KST = timezone(timedelta(hours=9))
KEEP_DAYS = 10


def _today_lists() -> dict[str, str]:
    out: dict[str, str] = {}
    for kind, size in (("up", 100), ("priceTop", 100), ("quantTop", 50)):
        for market in ("KOSPI", "KOSDAQ"):
            try:
                for s in _list(kind, market, size):
                    if _is_common_stock(s):
                        out.setdefault(s["itemCode"], s["stockName"])
            except Exception:  # noqa: BLE001
                pass
    try:
        for s in _list("searchTop", None, 50):
            if _is_common_stock(s):
                out.setdefault(s["itemCode"], s["stockName"])
    except Exception:  # noqa: BLE001
        pass
    return out


def record_today() -> bool:
    """평일 장 마감 후 그날의 후보를 기록한다. 바뀐 게 있으면 True."""
    data = json.loads(UNIVERSE.read_text()) if UNIVERSE.exists() else {}
    key = datetime.now(KST).strftime("%Y-%m-%d")
    if key in data:
        return False
    data[key] = _today_lists()
    for k in sorted(data)[:-KEEP_DAYS]:
        del data[k]
    UNIVERSE.parent.mkdir(parents=True, exist_ok=True)
    UNIVERSE.write_text(json.dumps(data, ensure_ascii=False, indent=0))
    return True


def _week_stats(code: str) -> dict | None:
    rows = _daily(code, 12)
    if len(rows) < 3:
        return None
    last = datetime.strptime(rows[-1][0], "%Y%m%d").date()
    monday = last - timedelta(days=last.weekday())
    week = [r for r in rows if datetime.strptime(r[0], "%Y%m%d").date() >= monday]
    before = [r for r in rows if datetime.strptime(r[0], "%Y%m%d").date() < monday]
    if not week or not before or not before[-1][4]:
        return None
    base = before[-1][4]
    return {
        "start": monday.isoformat(), "end": last.isoformat(),
        "base_close": base, "close": week[-1][4],
        "change_pct": (week[-1][4] / base - 1) * 100,
        "high": max(r[2] for r in week), "low": min(r[3] for r in week),
        "value_eok": sum(r[4] * r[5] for r in week) / 1e8,
        "days": [{"date": r[0], "close": r[4], "volume": r[5],
                  "pct": ((r[4] / p[4] - 1) * 100) if p[4] else 0.0}
                 for p, r in zip([before[-1]] + week[:-1], week)],
    }


def ranking() -> list[dict]:
    path = CACHE / f"weekly_{datetime.now(KST):%Y%m%d}.json"
    if path.exists():
        return json.loads(path.read_text())
    names: dict[str, str] = {}
    if UNIVERSE.exists():
        for day in json.loads(UNIVERSE.read_text()).values():
            names.update(day)
    names.update(_today_lists())
    out = []
    for code, name in names.items():
        try:
            st = _week_stats(code)
        except Exception:  # noqa: BLE001
            continue
        if st:
            out.append({"code": code, "name": name, **st})
    # 이번 주가 아닌(오래된) 데이터는 빼고, 거래대금이 너무 작은 종목은 뒤로
    latest = max((x["end"] for x in out), default="")
    out = [x for x in out if x["end"] == latest]
    out.sort(key=lambda x: (x["value_eok"] < 300, -x["change_pct"]))
    for i, x in enumerate(out, 1):
        x["rank"] = i
    CACHE.mkdir(exist_ok=True)
    for old in CACHE.glob("weekly_*.json"):
        old.unlink()
    path.write_text(json.dumps(out, ensure_ascii=False))
    return out


def candidates() -> list[Candidate]:
    return [Candidate(x["code"], x["name"], x["change_pct"], x["value_eok"], f"주간 상승률 {x['rank']}위")
            for x in ranking()]


def stats_for(code: str) -> dict | None:
    for x in ranking():
        if x["code"] == code:
            return x
    try:
        return _week_stats(code)
    except Exception:  # noqa: BLE001
        return None


def is_weekend() -> bool:
    return datetime.now(KST).weekday() >= 5

