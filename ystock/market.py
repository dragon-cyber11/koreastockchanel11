"""평일 장 마감 뒤 '오늘의 증시 마감 시황' 글.

지수·투자자별 매매·환율·등락 상위 종목·강세/약세 테마·주요 뉴스를 모으고,
AI가 시황 코멘트와 내일 체크 포인트를 쓴다. 오늘 블로그에 올린 종목 분석 글도 링크로 묶는다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import matplotlib.pyplot as plt

from . import ai, charts
from .naver import M_API, _daily, _is_common_stock, _json, _list, _num
from .render import BTN, GAP, H3, P, QUOTE, TABLE, _li, _signed, _tr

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
        news = [{"title": n["tit"], "office": n.get("ohnm", ""), "summary": n.get("subcontent", "")[:120],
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
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.6), dpi=charts.DPI)
    drew = False
    for ax, x in zip(axes, m["index"].values()):
        rows = x["daily"][-60:]
        if len(rows) < 5:
            ax.axis("off")
            continue
        closes = [r[4] for r in rows]
        xs = list(range(len(rows)))
        col = charts.UP if x["pct"] >= 0 else charts.DOWN
        ax.plot(xs, closes, color=col, linewidth=1.6)
        ax.fill_between(xs, closes, min(closes), color=col, alpha=0.08)
        ma = charts._ma(closes, 20)
        ax.plot(xs, ma, color="#f39c12", linewidth=1, label="20일선")
        ax.set_title(f"{x['name']} {x['close']} ({x['pct']:+.2f}%)", fontsize=11, loc="left", color="#222")
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        step = max(1, len(rows) // 4)
        ax.set_xticks(xs[::step])
        ax.set_xticklabels([f"{r[0][4:6]}.{r[0][6:]}" for r in rows[::step]], fontsize=8)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.grid(alpha=0.25)
        ax.legend(loc="upper left", fontsize=7.5, frameon=False)
        ax.tick_params(labelsize=8, colors="#555")
        drew = True
    if not drew:
        plt.close(fig)
        return None
    fig.text(0.99, 0.01, "주식투자 비법노트_Y스탁", fontsize=7, color="#bbb", ha="right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def thumbnail(m: dict, keyword: str, path: Path) -> Path:
    import matplotlib.patches as mp
    kp, kq = m["index"]["KOSPI"], m["index"]["KOSDAQ"]
    fig = plt.figure(figsize=(9, 6), dpi=100)
    fig.patch.set_facecolor("#111827")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.add_patch(mp.Rectangle((0, 0.93), 1, 0.07, color="#2563eb"))
    ax.text(0.05, 0.965, "오늘의 증시 마감 시황", color="white", fontsize=17, weight="bold", va="center")
    ax.text(0.95, 0.965, today(), color="white", fontsize=14, va="center", ha="right")
    for i, x in enumerate((kp, kq)):
        y = 0.72 - i * 0.27
        col = charts.UP if x["pct"] >= 0 else charts.DOWN
        ax.text(0.05, y + 0.06, x["name"], color="#9ca3af", fontsize=18, va="center")
        ax.text(0.05, y - 0.04, x["close"], color="white", fontsize=40, weight="bold", va="center")
        ax.text(0.95, y - 0.04, f"{'▲' if x['pct'] >= 0 else '▼'} {x['pct']:+.2f}%", color=col, fontsize=36,
                weight="bold", va="center", ha="right")
    if keyword:
        ax.text(0.05, 0.13, f"# {keyword}", color="#fbbf24", fontsize=22, weight="bold", va="center")
    ax.text(0.95, 0.05, "주식투자 비법노트_Y스탁", color="#6b7280", fontsize=12, ha="right", va="center")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


# ---------------------------------------------------------------- 본문

def title(keyword: str) -> str:
    kw = f" {keyword} -" if keyword else ""
    return f"오늘의 증시 마감 시황{kw} 코스피·코스닥 정리({today()})"


def _pct(v: float) -> str:
    color = "#e0352b" if v > 0 else "#1f5fd1" if v < 0 else "#333"
    return f'<span style="color:{color};">{v:+.2f}%</span>'


def body(m: dict, a: dict, images: set[str], posts: list[dict]) -> str:
    img = lambda k: "{{IMG:%s}}" % k  # noqa: E731
    parts = []
    if "thumb" in images:
        parts.append(img("thumb"))
    if a.get("summary"):
        parts.append(QUOTE.format("<b>핵심 요약</b><br />" + "<br />".join(f"✔ {escape(x)}" for x in a["summary"])))
        parts.append(GAP)

    parts.append(H3.format("오늘의 지수"))
    rows = [_tr(["지수", "종가", "등락", "상승 / 하락 / 보합", "상한 / 하한"], head=True)]
    for x in m["index"].values():
        rows.append(_tr([f"<b>{escape(x['name'])}</b>", escape(x["close"]), _pct(x["pct"]),
                         f"{x['rise']} / {x['fall']} / {x['steady']}", f"{x['upper']} / {x['lower']}"]))
    if m["fx"] and m["fx"]["pct"] is not None:
        rows.append(_tr(["<b>원/달러 환율</b>", f"{escape(m['fx']['close'] or '-')}원", _pct(m["fx"]["pct"]), "-", "-"]))
    parts.append(TABLE.format("".join(rows)))
    if "index" in images:
        parts.append(img("index"))
    parts.append(P.format("<br />" + escape(a["comment"])))
    parts.append(GAP)

    parts.append(H3.format("투자자별 매매 동향"))
    rows = [_tr(["시장", "개인", "외국인", "기관"], head=True)]
    for x in m["index"].values():
        rows.append(_tr([escape(x["name"]), _signed(x["personal"]), _signed(x["foreign"]), _signed(x["organ"])]))
    parts.append(TABLE.format("".join(rows)))
    parts.append(P.format("단위: 억원 (순매수 +, 순매도 -)"))
    parts.append(P.format(escape(a["flow"])))
    parts.append(GAP)

    for key, label in (("up", "상승률 상위 종목"), ("down", "하락률 상위 종목")):
        if m[key]:
            parts.append(H3.format(f"오늘의 {label}"))
            rows = [_tr(["종목", "시장", "현재가", "등락률", "거래대금"], head=True)]
            for x in m[key]:
                link = f'<a href="https://m.stock.naver.com/domestic/stock/{x["code"]}/total">{escape(x["name"])}</a>'
                rows.append(_tr([link, "코스피" if x["market"] == "KOSPI" else "코스닥", escape(x["price"]),
                                 _pct(x["pct"]), escape(x["value"])]))
            parts.append(TABLE.format("".join(rows)))
            parts.append(GAP)

    parts.append(H3.format("강세 · 약세 테마"))
    rows = [_tr(["강세 테마", "등락", "약세 테마", "등락"], head=True)]
    for h, c in zip(m["hot_themes"], m["cold_themes"]):
        rows.append(_tr([escape(h["name"]), _pct(h["pct"]), escape(c["name"]), _pct(c["pct"])]))
    parts.append(TABLE.format("".join(rows)))
    parts.append(P.format("<br />" + escape(a["themes"])))
    parts.append(GAP)

    if posts:
        parts.append(H3.format("오늘 분석한 HOT 종목"))
        parts.append("<ul>" + "".join(
            f'<li><a href="{escape(p_["url"], quote=True)}">{escape(p_.get("title") or p_["name"] + " 분석")}</a></li>'
            for p_ in posts) + "</ul>")
        parts.append(GAP)

    if m["news"]:
        parts.append(H3.format("오늘의 주요 증시 뉴스"))
        parts.append(GAP)
        for n in m["news"][:5]:
            t = n["title"] if len(n["title"]) <= 32 else n["title"][:32] + "..."
            parts.append(BTN.format(escape(n["url"], quote=True), escape(t)))
            parts.append(GAP)

    if a.get("tomorrow"):
        parts.append(H3.format("내일 체크 포인트"))
        parts.append(_li(a["tomorrow"]))
        parts.append(GAP)

    parts.append(P.format("<br />오늘의 증시 마감 시황이었습니다."))
    parts.append(GAP)
    parts.append(P.format("<br /><b>매매에 관한 책임은 투자자 본인에게 있습니다.</b>"))
    return "\n".join(parts)
