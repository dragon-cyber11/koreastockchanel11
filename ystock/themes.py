"""네이버 증권 테마: 종목이 속한 테마, 편입 사유, 같은 테마 종목들의 오늘 흐름.

테마 구성(종목→테마, 편입 사유)은 하루 한 번 전부 훑어 .cache/ 에 저장하고,
글을 쓸 때는 그 종목이 속한 테마만 다시 불러 실시간 등락을 쓴다.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .naver import M_API, _json, _num

CACHE = Path(__file__).resolve().parent.parent / ".cache"
KST = timezone(timedelta(hours=9))


def _all_theme_nos() -> list[int]:
    nos, page = [], 1
    while True:
        j = _json(f"{M_API}/stocks/theme", page=page, pageSize=100)
        groups = j.get("groups") or []
        nos += [g["no"] for g in groups]
        if not groups or len(nos) >= j.get("totalCount", 0):
            return nos
        page += 1


def _detail(no: int) -> dict:
    return _json(f"{M_API}/stocks/theme/{no}", page=1, pageSize=100)


def _membership() -> dict:
    """{code: [[theme_no, theme_name, 편입 사유], ...]} — 하루 한 번 만든다."""
    path = CACHE / f"themes_{datetime.now(KST):%Y%m%d}.json"
    if path.exists():
        return json.loads(path.read_text())
    out: dict[str, list] = {}
    for no in _all_theme_nos():
        try:
            j = _detail(no)
        except Exception:  # noqa: BLE001
            continue
        name = (j.get("groupInfo") or {}).get("name", "")
        reasons = j.get("themeItemInfoMap") or {}
        for s in j.get("stocks") or []:
            c = s.get("itemCode")
            out.setdefault(c, []).append([no, name, reasons.get(c, "")])
    CACHE.mkdir(exist_ok=True)
    for old in CACHE.glob("themes_*.json"):
        old.unlink()
    path.write_text(json.dumps(out, ensure_ascii=False))
    return out


def for_stock(code: str, limit: int = 3) -> list[dict]:
    """종목이 속한 테마 (오늘 테마 등락률이 큰 순). 실패하면 빈 목록."""
    try:
        mine = _membership().get(code, [])
    except Exception as e:  # noqa: BLE001 - 테마는 부가 정보라 실패해도 글은 쓴다
        print(f"[경고] 테마 조회 실패: {e}")
        return []
    out = []
    for no, name, reason in mine:
        try:
            j = _detail(no)
        except Exception:  # noqa: BLE001
            continue
        g = j.get("groupInfo") or {}
        stocks = [s for s in j.get("stocks") or [] if s.get("itemCode") != code]
        stocks.sort(key=lambda s: _num(s.get("fluctuationsRatio")) or 0, reverse=True)
        out.append({
            "no": no, "name": name, "reason": reason,
            "change": _num(g.get("changeRate")), "rise": g.get("riseCount", 0),
            "fall": g.get("fallCount", 0), "total": g.get("totalCount", 0),
            "top": [{"name": s["stockName"], "price": s.get("closePrice", "-"),
                     "change_pct": _num(s.get("fluctuationsRatio"))} for s in stocks[:5]],
        })
    out.sort(key=lambda t: t["change"] if t["change"] is not None else -99, reverse=True)
    return out[:limit]
