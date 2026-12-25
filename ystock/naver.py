"""네이버 증권에서 종목 데이터를 가져온다.

모든 값은 해당 종목코드로 새로 요청해서 받는다. 이전 블로그에서 다른 종목의
현재가/시총/뉴스가 섞여 들어가던 문제를 막기 위해, 종목 간에 공유하는 캐시는
시가총액 순위표 하나뿐이고 그것도 종목코드로만 찾는다.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from html import unescape

import requests

from . import dart

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
M_API = "https://m.stock.naver.com/api"

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Referer": "https://m.stock.naver.com/"})


def _get(url: str, **params):
    last = None
    for attempt in range(3):
        try:
            r = _session.get(url, params=params or None, timeout=15)
            r.raise_for_status()
            return r
        except requests.RequestException as e:  # 일시 장애만 재시도
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"네이버 요청 실패: {url} ({last})")


def _json(url: str, **params):
    return _get(url, **params).json()


def _num(s) -> float | None:
    """'1,234' / '-5.02' / '14.2억' 같은 문자열에서 숫자만 뽑는다."""
    if s is None:
        return None
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(s))
    if not m:
        return None
    return float(m.group(0).replace(",", ""))


# ---------------------------------------------------------------- 종목 고르기


@dataclass
class Candidate:
    code: str
    name: str
    change_pct: float
    trading_value_eok: float  # 거래대금(억원)
    source: str


def _list(kind: str, market: str | None, size: int = 40) -> list[dict]:
    path = f"{M_API}/stocks/{kind}" + (f"/{market}" if market else "")
    return _json(path, page=1, pageSize=size).get("stocks", [])


def _is_common_stock(s: dict) -> bool:
    # ETF/ETN/리츠/우선주 제외 (보통주 코드는 끝자리가 0)
    return s.get("stockEndType") == "stock" and s.get("itemCode", "").endswith("0")


def hot_candidates() -> list[Candidate]:
    """급등 상위(코스피·코스닥)와 검색 상위를 합쳐 '핫이슈' 후보를 만든다."""
    out: dict[str, Candidate] = {}
    for market in ("KOSPI", "KOSDAQ"):
        for s in _list("up", market):
            if not _is_common_stock(s):
                continue
            tv = _num(s.get("accumulatedTradingValue")) or 0  # 백만원 단위
            out.setdefault(
                s["itemCode"],
                Candidate(s["itemCode"], s["stockName"], _num(s.get("fluctuationsRatio")) or 0,
                          tv / 100, f"{market} 상승률 상위"),
            )
    for s in _list("searchTop", None, 30):
        if not _is_common_stock(s):
            continue
        tv = _num(s.get("accumulatedTradingValue")) or 0
        out.setdefault(
            s["itemCode"],
            Candidate(s["itemCode"], s["stockName"], _num(s.get("fluctuationsRatio")) or 0,
                      tv / 100, "검색 상위"),
        )
    # 거래대금이 너무 작은 종목(작전성·상한가 잠김)은 뒤로 미룬다
    return sorted(out.values(), key=lambda c: (c.trading_value_eok < 30, -abs(c.change_pct)))


# ---------------------------------------------------------------- 종목 상세


@dataclass
class StockData:
    code: str
    name: str
    market: str  # 코스피/코스닥
    price: int
    change: int
    change_pct: float
    traded_at: str
    market_cap_text: str  # '265억'
    market_cap_rank: int | None
    infos: dict[str, str]  # 전일/시가/고가/저가/거래량/PER/PBR ...
    industry_name: str | None
    peers: list[str]
    news: list[dict]  # title, body, url, office, datetime
    daily: list[tuple[str, int, int, int, int, int]]  # date, o, h, l, c, v
    annual: dict  # {"columns":[...], "rows":[(title,[...])]}
    quarter: dict
    newly_listed: bool = False
    market_status: str = ""  # OPEN / CLOSE
    deal_trend: list[dict] = field(default_factory=list)  # 최근 일별 외국인·기관·개인 순매수
    disclosures: list[dict] = field(default_factory=list)  # DART 최근 공시
    peer_table: list[dict] = field(default_factory=list)  # 동일업종 시세
    extra: dict = field(default_factory=dict)


def _daily(code: str, count: int = 260):
    r = _get("https://fchart.stock.naver.com/sise.nhn",
             symbol=code, timeframe="day", count=count, requestType=0)
    text = r.content.decode("euc-kr", "replace")
    rows = []
    for d in re.findall(r'<item data="([^"]+)"', text):
        p = d.split("|")
        if len(p) >= 6 and p[4] not in ("", "0"):
            num = float if "." in "".join(p[1:5]) else int  # 지수는 소수점
            o, h, l, c = (num(v) for v in p[1:5])
            if not (o and h and l):  # 거래정지일은 시가·고가·저가가 0 으로 온다 → 종가로 채운다
                o = h = l = c
            rows.append((p[0], o, h, l, c, int(float(p[5]))))
    return rows


def last_trading_day() -> str:
    """마지막으로 거래가 있었던 날(YYYYMMDD). 매일 거래되는 삼성전자 일봉으로 판단한다."""
    return _daily("005930", 3)[-1][0]


def _finance(code: str, period: str) -> dict:
    d = _json(f"{M_API}/stock/{code}/finance/{period}")
    info = d.get("financeInfo") or {}
    titles = info.get("trTitleList") or []
    cols = [(t["key"], t["title"].rstrip(".") + ("(E)" if t.get("isConsensus") == "Y" else ""))
            for t in titles]
    rows = []
    for row in info.get("rowList") or []:
        vals = [((row.get("columns") or {}).get(k) or {}).get("value") or "-" for k, _ in cols]
        rows.append((row["title"], vals))
    return {"columns": [c for _, c in cols], "rows": rows}


_rank_cache: dict[str, dict[str, int]] = {}


def _market_cap_rank(code: str, market: str) -> int | None:
    if market not in _rank_cache:
        ranks: dict[str, int] = {}
        page = 1
        while page <= 30:
            d = _json(f"{M_API}/stocks/marketValue/{market}", page=page, pageSize=100)
            stocks = d.get("stocks") or []
            for i, s in enumerate(stocks):
                ranks[s["itemCode"]] = (page - 1) * 100 + i + 1
            if code in ranks or len(stocks) < 100:
                break
            page += 1
        _rank_cache[market] = ranks
    return _rank_cache[market].get(code)


def _news(code: str, n: int = 5) -> list[dict]:
    d = _json(f"{M_API}/news/stock/{code}", pageSize=n, page=1)
    items = []
    for group in d if isinstance(d, list) else []:
        for it in group.get("items", []):
            items.append({
                "title": unescape(it.get("title", "")).strip(),
                "body": unescape(it.get("body", "")).strip(),
                "office": it.get("officeName", ""),
                "datetime": it.get("datetime", ""),
                "url": (f"https://n.news.naver.com/mnews/article/"
                        f"{it.get('officeId')}/{it.get('articleId')}"),
            })
    return items[:n]


def _related_news(name: str, items: list[dict]) -> list[dict]:
    """종목명이 제목이나 본문에 들어간 기사만 남긴다 (시장 전체 시황 기사 제외)."""
    key = name.replace(" ", "")
    return [n for n in items if key in (n["title"] + n["body"]).replace(" ", "")]


def _trend(code: str, n: int = 30) -> list[dict]:
    """최근 n거래일 투자자별 순매수 (최근 날짜부터)."""
    try:
        rows = _json(f"{M_API}/stock/{code}/trend", pageSize=n)
    except Exception:  # noqa: BLE001
        return []
    return _deal_trend({"dealTrendInfos": rows}, n)


def _deal_trend(integ: dict, n: int = 5) -> list[dict]:
    out = []
    for x in (integ.get("dealTrendInfos") or [])[:n]:
        out.append({
            "date": x.get("bizdate", ""),
            "foreign": int(_num(x.get("foreignerPureBuyQuant")) or 0),
            "organ": int(_num(x.get("organPureBuyQuant")) or 0),
            "individual": int(_num(x.get("individualPureBuyQuant")) or 0),
            "foreign_ratio": x.get("foreignerHoldRatio", ""),
            "close": x.get("closePrice", ""),
        })
    return out


def _consensus(integ: dict) -> dict | None:
    c = integ.get("consensusInfo") or {}
    target = _num(c.get("priceTargetMean"))
    mean = _num(c.get("recommMean"))
    if not target and not mean:
        return None
    return {"target": int(target) if target else None, "mean": mean, "date": c.get("createDate", "")}


def _researches(integ: dict, n: int = 5) -> list[dict]:
    out = []
    for r in (integ.get("researches") or [])[:n]:
        w = str(r.get("wdt", ""))
        out.append({"date": f"{w[:4]}-{w[4:6]}-{w[6:]}" if len(w) == 8 else w,
                    "broker": r.get("bnm", ""), "title": r.get("tit", ""),
                    "url": f"https://finance.naver.com/research/company_read.naver?nid={r.get('id')}"})
    return out


def _index(market_en: str) -> dict | None:
    try:
        j = _json(f"{M_API}/index/{market_en}/basic")
    except RuntimeError:
        return None
    return {"name": j.get("stockName", market_en), "close": j.get("closePrice", ""),
            "change_pct": _num(j.get("fluctuationsRatio"))}


def fetch(code: str) -> StockData:
    basic = _json(f"{M_API}/stock/{code}/basic")
    integ = _json(f"{M_API}/stock/{code}/integration")

    # 두 응답이 같은 종목인지 확인 (섞임 방지)
    if basic.get("itemCode") != code or integ.get("itemCode") != code:
        raise RuntimeError(f"종목코드 불일치: 요청 {code}, 응답 {basic.get('itemCode')}/{integ.get('itemCode')}")

    ex = basic.get("stockExchangeType") or {}
    market_en = ex.get("name") or ("KOSPI" if basic.get("sosok") == "0" else "KOSDAQ")
    market_ko = ex.get("nameKor") or ("코스피" if market_en == "KOSPI" else "코스닥")

    infos = {t["key"]: t["value"] for t in integ.get("totalInfos") or []}

    industry_name = None
    ind_code = integ.get("industryCode")
    if ind_code:
        try:
            g = _json(f"{M_API}/stocks/industry/{ind_code}", page=1, pageSize=1)
            industry_name = (g.get("groupInfo") or {}).get("name")
        except RuntimeError:
            pass
    peer_rows = [p for p in integ.get("industryCompareInfo") or [] if p.get("itemCode") != code][:5]
    peers = [p["stockName"] for p in peer_rows]
    peer_table = [{"name": p["stockName"], "price": p.get("closePrice", "-"),
                   "change_pct": p.get("fluctuationsRatio", "-")} for p in peer_rows]

    all_news = _news(code, 15)
    try:
        rank = _market_cap_rank(code, market_en)
    except RuntimeError:
        rank = None

    return StockData(
        code=code,
        name=basic["stockName"],
        market=market_ko,
        price=int(_num(basic.get("closePrice")) or 0),
        change=int(_num(basic.get("compareToPreviousClosePrice")) or 0),
        change_pct=_num(basic.get("fluctuationsRatio")) or 0.0,
        traded_at=basic.get("localTradedAt", ""),
        market_cap_text=infos.get("시총", "-"),
        market_cap_rank=rank,
        infos=infos,
        industry_name=industry_name,
        peers=peers,
        news=_related_news(basic["stockName"], all_news)[:5],
        daily=_daily(code),
        annual=_finance(code, "annual"),
        quarter=_finance(code, "quarter"),
        newly_listed=bool(basic.get("newlyListed")),
        market_status=basic.get("marketStatus", ""),
        deal_trend=_deal_trend(integ),
        disclosures=dart.recent(code),
        peer_table=peer_table,
        extra={"market_news": [n for n in all_news
                               if n not in _related_news(basic["stockName"], all_news)][:3],
               "consensus": _consensus(integ),
               "trend": _trend(code),
               "researches": _researches(integ),
               "index": _index(market_en)},
    )
