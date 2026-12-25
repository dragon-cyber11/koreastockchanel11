"""평일 장 마감 뒤 '오늘의 증시 마감 시황' 글.

지수·투자자별 매매·환율·등락 상위 종목·강세/약세 테마·주요 뉴스를 모으고,
AI가 시황 코멘트와 내일 체크 포인트를 쓴다. 오늘 블로그에 올린 종목 분석 글도 링크로 묶는다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape, unescape
from pathlib import Path


from . import ai, charts
from .naver import M_API, _daily, _is_common_stock, _json, _list, _num
from .render import (H3, NOTE, TOC, P, bullets, cards, closing, color, finish, news_list, pct, post_links, summary_box, table)
from .style import DOWN, INK, LEFT, MA_COLOR, MUTED, UP, Board, date_ticks, price_axis

KST = timezone(timedelta(hours=9))
CODE = "MARKET"  # 발행 기록(state)에서 시황 글을 구분하는 코드


def today() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 데이터

def collect() -> dict:
    majors = {x["itemCode"]: x for x in _json(f"{M_API}/index/majors")}
    idx = {}
    for code in ("KOSPI", "KOSDAQ"):
        m = majors.get(code, {})
        try:
            tr = _json(f"{M_API}/index/{code}/trend")
        except Exception:  # noqa: BLE001
            tr = {}
        idx[code] = {
            "name": m.get("stockName", code), "close": m.get("closePrice", "-"),
            "change": m.get("compareToPreviousClosePrice", "-"), "pct": _num(m.get("fluctuationsRatio")) or 0.0,
            "rise": m.get("riseCount", 0), "fall": m.get("fallCount", 0), "steady": m.get("steadyCount", 0),
            "upper": m.get("upperCount", 0), "lower": m.get("lowerCount", 0),
            "high": m.get("highPrice", "-"), "low": m.get("lowPrice", "-"), "traded_at": m.get("localTradedAt", ""),
            "personal": int(_num(tr.get("personalValue")) or 0), "foreign": int(_num(tr.get("foreignValue")) or 0),
            "organ": int(_num(tr.get("institutionalValue")) or 0),
            "daily": _daily(code, 90),
        }
    fx = None
    try:
        r = _json("https://m.stock.naver.com/front-api/marketIndex/productDetail",
                  category="exchange", reutersCode="FX_USDKRW")["result"]
        fx = {"close": r.get("closePrice"), "change": r.get("fluctuations"), "pct": _num(r.get("fluctuationsRatio"))}
    except Exception:  # noqa: BLE001
        pass

    def movers(kind: str) -> list[dict]:
        out = []
        for market in ("KOSPI", "KOSDAQ"):
            for s in _list(kind, market, 40):
                if _is_common_stock(s):
                    out.append({"code": s["itemCode"], "name": s["stockName"], "market": market,
                                "price": s.get("closePrice", "-"), "pct": _num(s.get("fluctuationsRatio")) or 0.0,
                                "value": s.get("accumulatedTradingValueKrwHangeul", "")})
        out.sort(key=lambda x: x["pct"], reverse=(kind == "up"))
        return out[:10]

    themes = []
    for page in (1, 2, 3):
        themes += _json(f"{M_API}/stocks/theme", page=page, pageSize=100).get("groups") or []
    themes = [t for t in themes if t.get("changeRate") not in (None, "")]
    themes.sort(key=lambda t: _num(t["changeRate"]) or 0, reverse=True)
    pick = lambda t: {"name": t["name"], "pct": _num(t["changeRate"]) or 0.0,  # noqa: E731
                      "rise": t.get("riseCount", 0), "fall": t.get("fallCount", 0)}
    try:
        news = [{"title": unescape(n["tit"]), "office": n.get("ohnm", ""), "summary": n.get("subcontent", "")[:120],
                 "url": f"https://n.news.naver.com/mnews/article/{n['oid']}/{n['aid']}"}
                for n in _json(f"{M_API}/news/list", category="mainnews", page=1, pageSize=6)]
    except Exception:  # noqa: BLE001
        news = []
    return {"index": idx, "fx": fx, "up": movers("up"), "down": movers("down"),
            "hot_themes": [pick(t) for t in themes[:5]], "cold_themes": [pick(t) for t in themes[-5:][::-1]],
            "news": news}


# ---------------------------------------------------------------- AI

SCHEMA = {
    "type": "object",
    "properties": {
        "title_keyword": {"type": "string"},
        "summary": {"type": "array", "items": {"type": "string"}},
        "comment": {"type": "string"},
        "flow": {"type": "string"},
        "themes": {"type": "string"},
        "tomorrow": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title_keyword", "summary", "comment", "flow", "themes", "tomorrow", "tags"],
    "additionalProperties": False,
}

SYSTEM = """너는 한국 주식 블로그 '주식투자 비법노트_Y스탁'의 '오늘의 증시 마감 시황' 글을 쓰는 애널리스트다.
주어진 데이터(지수, 투자자별 순매수, 환율, 등락 상위 종목, 테마 등락, 주요 뉴스 제목)만 근거로 쓴다.
데이터에 없는 사실·수치는 지어내지 않는다. 확정적 표현(무조건, 확실히)과 매수·매도 권유는 금지.
- title_keyword: 제목에 붙일 핵심 구절 15자 이내 (예: '코스피 5200 회복, 반도체 강세').
- summary: 핵심 요약 3줄, 각 40자 안팎, 숫자 포함.
- comment: 오늘 시장 전체 흐름 4~6문장 (지수, 상승/하락 종목 수, 환율, 주요 뉴스 맥락).
- flow: 투자자별 매매(외국인·기관·개인, 억원) 해석 2~3문장.
- themes: 강세/약세 테마와 상승률 상위 종목의 공통점 3~4문장.
- tomorrow: 내일 체크할 포인트 3개 (데이터 근거).
- tags: 블로그 태그 6~8개 (증시 마감, 코스피, 코스닥, 강세 테마명 등).
- '~습니다'체."""


def _summarize(m: dict) -> str:
    lines = []
    for x in m["index"].values():
        lines.append(f"{x['name']} {x['close']} ({x['change']}, {x['pct']:+.2f}%), 상승 {x['rise']} 하락 {x['fall']} "
                     f"보합 {x['steady']} 상한 {x['upper']} 하한 {x['lower']}, 투자자 순매수(억원) 개인 {x['personal']:+,} "
                     f"외국인 {x['foreign']:+,} 기관 {x['organ']:+,}")
    if m["fx"]:
        lines.append(f"원/달러 환율 {m['fx']['close']}원 ({m['fx']['change']}, {m['fx']['pct']:+.2f}%)")
    lines.append("상승률 상위: " + ", ".join(f"{x['name']} {x['pct']:+.1f}%" for x in m["up"]))
    lines.append("하락률 상위: " + ", ".join(f"{x['name']} {x['pct']:+.1f}%" for x in m["down"]))
    lines.append("강세 테마: " + ", ".join(f"{t['name']} {t['pct']:+.2f}%" for t in m["hot_themes"]))
    lines.append("약세 테마: " + ", ".join(f"{t['name']} {t['pct']:+.2f}%" for t in m["cold_themes"]))
    lines.append("주요 뉴스:\n" + "\n".join(f"- {n['title']} ({n['office']}): {n['summary']}" for n in m["news"]))
    return f"날짜 {today()}\n" + "\n".join(lines)


def analyze(m: dict) -> dict:
    out = ai.run_json(SYSTEM, SCHEMA, _summarize(m))
    for k in ("summary", "tomorrow", "tags"):
        out[k] = [str(x).strip() for x in out.get(k, []) if str(x).strip()][:8]
    out["title_keyword"] = str(out.get("title_keyword", "")).strip()[:25]
    return out


# ---------------------------------------------------------------- 이미지

def index_chart(m: dict, path: Path) -> Path | None:
    """코스피·코스닥 최근 60거래일. 위아래 두 칸 (모바일에서 읽히게)."""
    xs = [x for x in m["index"].values() if len(x["daily"]) >= 5]
    if not xs:
        return None
    b = Board([1.55] * len(xs), header=0.6, gap=0.12)
    b.text_run(LEFT, 0.17, [("코스피 · 코스닥", INK, {"size": 11.5, "weight": "bold", "gap": 0.1}),
                            ("최근 60거래일", MUTED, {"size": 8})])
    legend = []
    for ax, x in zip(b.axes, xs):
        rows, closes = x["daily"][-60:], [r[4] for r in x["daily"]]
        ys, i = [r[4] for r in rows], range(len(rows))
        col = UP if x["pct"] >= 0 else DOWN
        lo, hi = min(ys), max(ys)
        pad = (hi - lo) * 0.12 or 1
        ax.fill_between(i, ys, lo - pad, color=col, alpha=0.08, linewidth=0, zorder=1)
        ax.plot(i, ys, color=col, linewidth=1.6, zorder=3)
        ma = charts._ma(closes, 20)[-len(rows):]
        ax.plot(i, [float("nan") if v is None else v for v in ma], color=MA_COLOR[20], linewidth=1.1, zorder=2)
        ax.set_ylim(lo - pad, hi + pad * 3)
        ax.set_xlim(-0.6, len(rows) + 0.2)
        price_axis(ax, 4)
        date_ticks(ax, [r[0] for r in rows])
        charts._pane_label(ax, x["name"])
        b.tag(ax, ys[-1], f"{ys[-1]:,.2f}" if ys[-1] < 10000 else f"{ys[-1]:,.0f}", col, first=True)
        legend += [(x["name"], MUTED, {"gap": 0.04}), (f"{x['close']} ({x['pct']:+.2f}%)", col, {"weight": "bold", "gap": 0.16})]
    b.text_run(LEFT, 0.42, legend + [("─", MA_COLOR[20]), ("20일선", MUTED)], 7.8)
    return b.save(path)


def thumbnail(m: dict, keyword: str, path: Path) -> Path:
    """메인 이미지: 두 지수의 최근 60일 흐름."""
    cv = charts.Cover("오늘의 증시 마감 시황", today())
    for k, x in enumerate((m["index"]["KOSPI"], m["index"]["KOSDAQ"])):
        x0 = 0.05 + k * 0.47
        col = charts.D_UP if x["pct"] >= 0 else charts.D_DOWN
        cv.text(x0, 0.825, x["name"], charts.D_MUTED, 17)
        cv.fit(x0, 0.75, x["close"], charts.D_INK, 34, 0.4)
        cv.text(x0, 0.67, f"{'▲' if x['pct'] >= 0 else '▼'} {abs(x['pct']):.2f}%", col, 22, "bold")
        ys = [r[4] for r in x["daily"][-60:]]
        if len(ys) < 5:
            continue
        ax = cv.pane([x0, 0.13, 0.43, 0.47])
        lo, hi = min(ys), max(ys)
        pad = (hi - lo) * 0.08 or 1
        ax.fill_between(range(len(ys)), ys, lo - pad, color=col, alpha=0.16, linewidth=0)
        ax.plot(range(len(ys)), ys, color=col, linewidth=3)
        ax.plot(len(ys) - 1, ys[-1], "o", color=col, markersize=9, mec=charts.BG, mew=2)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlim(0, len(ys) + 0.8)
        ax.set_yticks([])
        date_ticks(ax, [r[0] for r in x["daily"][-60:]])
        ax.tick_params(labelbottom=False)
    if keyword:
        cv.fit(0.05, 0.05, f"# {keyword}", charts.D_GOLD, 18, 0.6)
    return cv.save(path)


# ---------------------------------------------------------------- 본문

def title(keyword: str) -> str:
    kw = f" {keyword} -" if keyword else ""
    return f"오늘의 증시 마감 시황{kw} 코스피·코스닥 정리({today()})"


def _pct(v: float) -> str:
    color = "#e0352b" if v > 0 else "#1f5fd1" if v < 0 else "#333"
    return f'<span style="color:{color};">{v:+.2f}%</span>'


def body(m: dict, a: dict, images: set[str], posts: list[dict]) -> str:
    parts: list[str] = []
    add = parts.append

    def img(k):
        if k in images:
            add("{{IMG:%s}}" % k)
    img("thumb")
    if a.get("summary"):
        add(summary_box(a["summary"]))
    add(TOC)

    add(H3.format("오늘의 지수"))
    items = [(escape(x["name"]), escape(x["close"]), pct(x["pct"])) for x in m["index"].values()]
    if m["fx"] and m["fx"]["pct"] is not None:
        items.append(("원/달러 환율", f"{escape(m['fx']['close'] or '-')}원", pct(m["fx"]["pct"])))
    add(cards([(n, v, color(s_)) for n, v, s_ in items]))
    img("index")
    add(table(["시장", "상승", "하락", "보합", "상한가", "하한가"],
              [[f"<b>{escape(x['name'])}</b>", f"{x['rise']}", f"{x['fall']}", f"{x['steady']}", f"{x['upper']}",
                f"{x['lower']}"] for x in m["index"].values()], "lrrrrr"))
    add(P.format(escape(a["comment"])))

    add(H3.format("투자자별 매매 동향"))
    add(table(["시장", "개인", "외국인", "기관"],
              [[f"<b>{escape(x['name'])}</b>", *(f"{x[k]:+,}" for k in ("personal", "foreign", "organ"))]
               for x in m["index"].values()], "lrrr"))
    add(NOTE.format("단위: 억원 (순매수 +, 순매도 -)"))
    add(P.format(escape(a["flow"])))

    for key, label in (("up", "상승률 상위 종목"), ("down", "하락률 상위 종목")):
        if m[key]:
            add(H3.format(f"오늘의 {label}"))
            add(table(["종목", "시장", "현재가", "등락률", "거래대금"],
                      [[f'<a href="https://m.stock.naver.com/domestic/stock/{x["code"]}/total">{escape(x["name"])}</a>',
                        "코스피" if x["market"] == "KOSPI" else "코스닥", escape(x["price"]), pct(x["pct"]),
                        escape(x["value"])] for x in m[key]], "llrrr"))

    add(H3.format("강세 · 약세 테마"))
    add(table(["강세 테마", "등락", "약세 테마", "등락"],
              [[escape(h["name"]), pct(h["pct"]), escape(c["name"]), pct(c["pct"])]
               for h, c in zip(m["hot_themes"], m["cold_themes"])], "wrwr"))
    add(P.format(escape(a["themes"])))

    if posts:
        add(H3.format("오늘 분석한 HOT 종목"))
        add(post_links(posts))
    if m["news"]:
        add(H3.format("오늘의 주요 증시 뉴스"))
        add(news_list(m["news"][:5]))
    if a.get("tomorrow"):
        add(H3.format("내일 체크 포인트"))
        add(bullets(a["tomorrow"]))
    add(closing("오늘의 증시 마감 시황이었습니다."))
    return finish(parts)
