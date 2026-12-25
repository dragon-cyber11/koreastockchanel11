"""휴장일(평일 연휴)에 올리는 '최근 강세 테마' 글."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from html import escape, unescape
from pathlib import Path

from matplotlib.lines import Line2D

from . import ai, charts
from .naver import _daily, _news
from .render import (H3, NOTE, SUB, TOC, P, bullets, cards, closing, faq_list, finish, news_list, pct, post_links,
                     summary_box, table, today)
from .style import DOWN, GRAY, INK, LEFT, MUTED, ORANGE, UP, Board, W, date_ticks, price_axis

PREFIX = "THEME:"  # 발행 기록(state)의 code. 예: THEME:587


def code_of(t: dict) -> str:
    return f"{PREFIX}{t['no']}"


def _day(d8: str) -> str:
    return f"{int(d8[4:6])}월 {int(d8[6:])}일"


def _company(code: str) -> str:
    """네이버 기업개요(회사가 하는 일). 못 받으면 빈 문자열."""
    import requests
    try:
        h = requests.get("https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx", params={"cmp_cd": code},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=10).text
    except requests.RequestException:
        return ""
    m = re.search(r'class="cmp_comment.*?</(?:ul|table|div)>', h, re.S)
    text = re.sub(r"<[^>]+>", " ", m.group(0).partition(">")[2]) if m else ""
    return re.sub(r"\s+", " ", unescape(text)).strip()[:450]


def enrich(t: dict) -> dict:
    """뉴스(거래대금 상위 5종목), 회사 소개(상위 8종목), 비교용 코스닥·코스피 흐름을 붙인다."""
    with ThreadPoolExecutor(4) as ex:
        for s, text in zip(t["stocks"][:8], ex.map(lambda s: _company(s["code"]), t["stocks"][:8])):
            s["company"] = text
    news, seen = [], set()
    for s in t["stocks"][:5]:
        try:
            for n in _news(s["code"], 8):
                if s["name"] in n["title"] and n["title"] not in seen:
                    seen.add(n["title"])
                    news.append({**n, "stock": s["name"]})
                    if sum(1 for x in news if x["stock"] == s["name"]) >= 3:
                        break
        except Exception:  # noqa: BLE001
            continue
    t["news"] = news
    t["bench"] = {}
    for code, name in (("KOSPI", "코스피"), ("KOSDAQ", "코스닥")):
        try:
            t["bench"][name] = _daily(code, 61)
        except Exception:  # noqa: BLE001
            pass
    return t


# ---------------------------------------------------------------- AI

SCHEMA = {
    "type": "object",
    "properties": {
        "title_keyword": {"type": "string"},
        "summary": {"type": "array", "items": {"type": "string"}},
        "overview": {"type": "array", "items": {"type": "string"}},
        "fields": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "desc": {"type": "string"},
                           "stocks": {"type": "array", "items": {"type": "string"}}},
            "required": ["name", "desc", "stocks"], "additionalProperties": False}},
        "drivers": {"type": "array", "items": {"type": "string"}},
        "terms": {"type": "array", "items": {
            "type": "object",
            "properties": {"term": {"type": "string"}, "desc": {"type": "string"}},
            "required": ["term", "desc"], "additionalProperties": False}},
        "why": {"type": "string"},
        "stocks": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "role": {"type": "string"}},
            "required": ["name", "role"], "additionalProperties": False}},
        "outlook": {"type": "string"},
        "risks": {"type": "array", "items": {"type": "string"}},
        "checklist": {"type": "array", "items": {"type": "string"}},
        "faq": {"type": "array", "items": {
            "type": "object",
            "properties": {"q": {"type": "string"}, "a": {"type": "string"}},
            "required": ["q", "a"], "additionalProperties": False}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title_keyword", "summary", "overview", "fields", "drivers", "terms", "why", "stocks", "outlook", "risks", "checklist", "faq", "tags"],
    "additionalProperties": False,
}

SYSTEM = """너는 한국 주식 블로그 '주식투자 비법노트_Y스탁'에 휴장일용 '최근 강세 테마 분석' 글을 쓰는 애널리스트다.
주어진 데이터(테마 설명, 종목별 수익률·거래대금·편입 사유·회사 소개, 뉴스)를 근거로 쓴다.
- 데이터에 없는 사실·수치·정책·계약은 지어내지 않는다. 단 overview 와 terms 에서는 그 산업의 원리나 용어의 뜻처럼
  널리 알려진 상식을 풀어 설명해도 된다. 이때도 데이터에 없는 숫자, 연도, 시장 규모, 특정 회사 이야기는 쓰지 않는다. 뉴스로 상승 이유가 확인되지 않으면 그렇다고 솔직히 쓴다.
- 테마 설명과 편입 사유는 문장을 그대로 옮기지 말고 반드시 자기 말로 짧게 풀어 쓴다.
- 장은 쉬는 날이다. '오늘 올랐다'가 아니라 '최근 5거래일', '마지막 거래일(날짜)' 기준으로 쓴다.
- 확정적 표현(무조건, 확실히)과 매수·매도 권유 금지. '제공된 데이터/뉴스' 같은 작업용 표현은 쓰지 않는다
  (대신 '최근 보도에서는' 등).
- title_keyword: 제목에 넣을 구절 15자 이내 (테마 이름은 빼고). '점검', '동반 상승', '분석' 같은 틀에 박힌 말은 쓰지 않는다.
- summary: 핵심 요약 5줄, 각 35~55자. 순서대로 ① 이 테마가 무엇인지 ② 최근 5거래일 흐름과 시장 비교
  ③ 이끈 종목과 거래대금 ④ 확인된 배경(없으면 없다고) ⑤ 걸리는 점이나 연휴 뒤 볼 것. 번호는 붙이지 않는다.
- overview: 테마 개요 3개 문단. 각 3~5문장(150~260자), 주식 초보자에게 말하듯 쉽게.
  1문단 이 테마가 무엇이고 어디에 쓰이는지, 2문단 사업이 어떻게 이뤄지고 회사들이 어디서 돈을 버는지,
  3문단 주식시장에서 왜 한 테마로 묶이며 종목마다 무엇이 다른지. 문단끼리, 그리고 why 와 같은 말을 되풀이하지 않는다.
- fields: 관련 종목을 하는 일에 따라 2~4개 분야로 나눈다. name 은 분야 이름(12자 이내), desc 는 그 분야가 하는 일 한 문장,
  stocks 는 그 분야 종목 이름(주어진 이름 그대로, 한 종목은 한 분야에만). 편입 사유로 분야를 알 수 없는 종목은 뺀다.
- drivers: 이 테마 주가가 움직이는 계기 3개. 각 한두 문장. '~ 소식이 나오면'처럼 어떤 일이 왜 영향을 주는지 쓴다.
- terms: 이 테마 뉴스를 읽을 때 알아야 할 용어 3~4개와 한 문장 뜻풀이. 회사 이름은 용어로 넣지 않는다.
- why: 최근 흐름과 그 배경 5~7문장. 일부 종목 쏠림인지 테마 전반의 상승인지(오른 종목 수)도 짚는다.
- stocks: 주어진 '설명할 종목' 각각이 이 테마에서 하는 역할을 두 문장씩 (회사가 본래 하는 일 한 문장,
  이 테마와 이어지는 점 한 문장). name 은 주어진 이름 그대로.
- outlook: 연휴 뒤 관점 4~6문장. risks 2~3개, checklist 3개.
- faq: 검색할 만한 질문 3개와 답 2~3문장 (예: 'OO 관련주는?', 'OO 대장주는?'). 대장주는 데이터의
  '최근 5거래일 거래대금 1위'를 근거로 말하고 기준을 밝힌다.
- tags: 6~8개 (테마명, OO 관련주, 주요 종목명).
- '~습니다'체."""


def _summarize(t: dict) -> str:
    def p(v):
        return f"{v:+.1f}%" if v is not None else "N/A"
    rows = "\n".join(
        f"- {s['name']}: 1일 {p(s['d1'])}, 5일 {p(s['d5'])}, 20일 {p(s['d20'])}, 5일 거래대금 {s['value5']:,.0f}억"
        for s in t["stocks"][:20])
    roles = "\n".join(f"- {s['name']}: {s['reason'] or '(편입 사유 없음)'}"
                      + (f" / 회사 소개: {s['company']}" if s.get("company") else "") for s in t["stocks"][:8])
    more = "\n".join(f"- {s['name']}: {s['reason']}" for s in t["stocks"][8:20] if s["reason"]) or "(없음)"
    news = "\n".join(f"- [{n['datetime']}] ({n['stock']}) {n['title']}: {n['body']}" for n in t["news"]) or "(없음)"
    bench = ", ".join(f"{k} 5일 {p((r[-1][4] / r[-6][4] - 1) * 100)}" for k, r in t["bench"].items() if len(r) > 6)
    return f"""테마: {t['name']} (최근 5거래일 평균 수익률 기준 전체 테마 중 {t['rank']}위)
마지막 거래일: {t['last_day']}
테마 평균 수익률: 1일 {p(t['d1'])}, 5일 {p(t['d5'])}, 20일 {p(t['d20'])} / 5일간 오른 종목 {t['up5']}개 / 전체 {len(t['stocks'])}개
비교: {bench}

[테마 설명]
{t['desc'] or '(없음)'}

[종목별 흐름 - 최근 5거래일 거래대금 많은 순]
{rows}

[설명할 종목과 편입 사유]
{roles}

[그 밖의 종목 편입 사유 - 분야 나눌 때 참고]
{more}

[거래대금 상위 종목 뉴스]
{news}"""


def analyze(t: dict) -> dict:
    out = ai.run_json(SYSTEM, SCHEMA, _summarize(t))
    for k in ("overview", "why", "outlook"):
        if not out.get(k):
            raise RuntimeError(f"AI 결과에 {k} 가 비어 있음")
    for k in ("summary", "overview", "drivers", "risks", "checklist", "tags"):
        out[k] = [str(x).strip() for x in out.get(k, []) if str(x).strip()][:8]
    out["title_keyword"] = str(out.get("title_keyword", "")).strip()[:25]
    return out


def placeholder() -> dict:
    x = "(미리보기)"
    return {"title_keyword": "", "summary": [x], "overview": [x], "fields": [], "drivers": [x],
            "terms": [], "why": x, "stocks": [], "outlook": x, "risks": [x],
            "checklist": [x], "faq": [{"q": x, "a": x}], "tags": ["테마주"]}


# ---------------------------------------------------------------- 이미지

def _series(t: dict) -> tuple[list[str], list[tuple]]:
    """(날짜들, [(이름, 값, 색, 굵기)]) — 60거래일 전을 100 으로 맞춘 테마와 코스피·코스닥."""
    days = [d for d, _ in t["index"]]
    out = [(t["name"], [v for _, v in t["index"]], UP, 2.2)]
    for name, col in (("코스피", GRAY), ("코스닥", ORANGE)):
        m = {r[0]: r[4] for r in t["bench"].get(name, [])}
        if days and all(d in m for d in days):
            out.append((name, [m[d] / m[days[0]] * 100 for d in days], col, 1.3))
    return days, out


def trend_chart(t: dict, path: Path) -> Path | None:
    """테마 동일 비중 지수와 코스피·코스닥 비교."""
    if len(t["index"]) < 20:
        return None
    days, series = _series(t)
    b = Board([2.3], header=0.62)
    ax = b.axes[0]
    b.text_run(LEFT, 0.17, [(f"{t['name']} 테마 vs 시장", INK, {"size": 11.5, "weight": "bold", "gap": 0.1}),
                            ("60거래일 전 = 100", MUTED, {"size": 8})])
    legend = []
    for name, ys, col, lw in series:
        ax.plot(range(len(days)), ys, color=col, linewidth=lw, zorder=3 + lw, solid_capstyle="round")
        b.tag(ax, ys[-1], f"{ys[-1] - 100:+.1f}%", col, first=name == t["name"])
        legend += [("─", col), (name if len(name) <= 12 else "이 테마", MUTED, {"gap": 0.04}),
                   (f"{ys[-1] - 100:+.1f}%", INK, {"weight": "bold", "gap": 0.16})]
    b.text_run(LEFT, 0.43, legend, 8)
    ax.axhline(100, color=GRAY, linewidth=0.8, linestyle=(0, (4, 3)), zorder=2)
    ax.margins(y=0.1)
    ax.set_xlim(-0.6, len(days) + 0.4)
    price_axis(ax, 5)
    date_ticks(ax, days)
    b.watermark(ax)
    return b.save(path)


def returns_chart(t: dict, path: Path) -> Path | None:
    """최근 5거래일 수익률 상위 12종목 막대."""
    top = sorted((s for s in t["stocks"] if s["d5"] is not None), key=lambda s: -s["d5"])[:12][::-1]
    if len(top) < 3:
        return None
    b = Board([0.215 * len(top) + 0.08], header=0.42, footer=0.08, right=LEFT)
    ax = b.axes[0]
    b.text_run(LEFT, 0.17, [(f"{t['name']} 관련주", INK, {"size": 11.5, "weight": "bold", "gap": 0.1}),
                            ("최근 5거래일 수익률", MUTED, {"size": 8})])
    vals = [s["d5"] for s in top]
    lo, hi = min(0, *vals), max(0, *vals)
    sp = (hi - lo) or 1
    for sp_ in ax.spines.values():
        sp_.set_visible(False)
    ax.grid(False)
    ax.barh(range(len(top)), vals, color=[UP if v >= 0 else DOWN for v in vals], height=0.62, linewidth=0, zorder=3)
    ax.axvline(0, color=GRAY, linewidth=0.8, zorder=4)
    for i, v in enumerate(vals):
        ax.text(v + sp * (0.012 if v >= 0 else -0.012), i, f"{v:+.1f}%", va="center", ha="left" if v >= 0 else "right",
                fontsize=8, weight="bold", color=INK)
    names = [ax.text(lo - sp * (0.13 if lo < 0 else 0.015), i, s["name"], va="center", ha="right", fontsize=8.2, color=INK)
             for i, s in enumerate(top)]
    r = b.fig.canvas.get_renderer()
    share = max(x.get_window_extent(r).width for x in names) / b.fig.dpi / (W - LEFT * 2) + 0.02  # 이름이 차지할 폭
    left_edge = lo - sp * (0.13 if lo < 0 else 0.015)
    right_edge = hi + sp * 0.13
    ax.set_xlim(right_edge - (right_edge - left_edge) / (1 - share), right_edge)
    ax.set_ylim(-0.6, len(top) - 0.4)
    ax.set_xticks([])
    ax.set_yticks([])
    return b.save(path)


def thumbnail(t: dict, keyword: str, path: Path) -> Path:
    """메인 이미지: 테마 이름·5일 수익률 + 시장과 비교한 차트."""
    c = charts
    cv = c.Cover("최근 강세 테마", today())
    cv.fit(0.05, 0.815, t["name"], c.D_INK, 42, 0.52)
    cv.fit(0.05, 0.722, " · ".join(s["name"] for s in t["stocks"][:3]), c.D_MUTED, 15, 0.56, weight="medium")
    col = cv.change(t["d5"], 1)
    cv.text(0.95, 0.722, "최근 5거래일 평균", c.D_INK, 15, ha="right")
    if len(t["index"]) >= 20:
        days, series = _series(t)
        ax = cv.pane([0.05, 0.12, 0.83, 0.54])
        for (name, ys, _c, _w), cc, lw in zip(series, (col, "#7d8597", "#b98a3a"), (3.6, 2, 2)):
            ax.plot(range(len(days)), ys, color=cc, linewidth=lw, zorder=2 + lw)
            if cc == col:
                ax.fill_between(range(len(days)), ys, 0, color=col, alpha=0.12, linewidth=0)
                ax.plot(len(days) - 1, ys[-1], "o", color=col, markersize=10, mec=c.BG, mew=2, zorder=9)
        allv = [v for s in series for v in s[1]]
        lo, hi = min(allv), max(allv)
        pad = (hi - lo) * 0.08 or 1
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_xlim(0, len(days) + 0.6)
        price_axis(ax, 4, lambda v, _: f"{v - 100:+.0f}%")
        lg = ax.legend(handles=[Line2D([], [], color=cc, linewidth=3, label=x)
                                for x, cc in zip(("이 테마", *(s[0] for s in series[1:])), (col, "#7d8597", "#b98a3a"))],
                       title="60거래일 전 대비", loc="best", fontsize=12, title_fontsize=11, labelcolor=c.D_INK,
                       facecolor=c.BG, edgecolor="none", framealpha=0.75, handlelength=1.2)
        lg.get_title().set_color(c.D_MUTED)
        lg.set_zorder(20)
        date_ticks(ax, days)
        ax.tick_params(labelbottom=False)
    if keyword:
        cv.fit(0.05, 0.05, f"# {keyword}", c.D_GOLD, 18, 0.6)
    return cv.save(path)


def build_images(t: dict, a: dict, outdir: Path) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    made = {"thumb": thumbnail(t, a["title_keyword"], outdir / "thumb.png"),
            "trend": trend_chart(t, outdir / "trend.png"),
            "returns": returns_chart(t, outdir / "returns.png")}
    return {k: v for k, v in made.items() if v}


# ---------------------------------------------------------------- 본문

def body(t: dict, a: dict, images: set[str], posts: dict[str, dict], others: list[dict]) -> str:
    """posts: 종목코드 → 예전에 쓴 종목 분석 글 (표에서 링크로 연결)"""
    n = escape(t["name"])
    parts: list[str] = []
    add = parts.append

    def img(k):
        if k in images:
            add("{{IMG:%s}}" % k)
    img("thumb")
    if a["summary"]:
        add(summary_box(a["summary"]))
    add(TOC)

    add(H3.format(f"{n} 테마란?"))
    for para in a["overview"][:4]:
        add(P.format(escape(para)))
    known = {s["name"]: s for s in t["stocks"]}
    rows, used = [], set()
    for f in a["fields"][:5]:
        names = [x for x in dict.fromkeys(f["stocks"]) if x in known and x not in used]
        used.update(names)
        if names:
            rows.append([f"<b>{escape(f['name'])}</b>",
                         f'<span style="color:{MUTED};">{escape(f["desc"])}</span><br><b>{escape(", ".join(names))}</b>'])
    if len(rows) > 1:
        parts += [SUB.format("분야별로 나눠 보면"), table(["분야", "하는 일과 관련 종목"], rows, "lw")]
    if a["drivers"]:
        parts += [SUB.format("이 테마는 언제 움직이나"), bullets(a["drivers"][:4])]
    if a["terms"]:
        parts += [SUB.format("알아두면 좋은 용어"),
                  table(["용어", "뜻"], [[f"<b>{escape(x['term'])}</b>", escape(x["desc"])] for x in a["terms"][:5]], "lw")]

    add(H3.format(f"{n} 테마 최근 흐름"))
    add(cards([("최근 5거래일 평균", pct(t["d5"]), f"전체 테마 중 {t['rank']}위"),
               ("최근 20거래일 평균", pct(t["d20"]), ""),
               ("5거래일간 오른 종목", f"{t['up5']} / {len(t['stocks'])}개", ""),
               ("5거래일 거래대금", f"{t['value5']:,.0f}억원", ""),
               ("마지막 거래일", pct(t["d1"]), f"{_day(t['last_day'])} 종가 기준")]))
    img("trend")
    add(P.format(escape(a["why"])))

    add(H3.format(f"{n} 관련주 한눈에 보기"))
    img("returns")
    rows = []
    for s in t["stocks"][:12]:
        name = escape(s["name"])
        if s["code"] in posts:
            name = f'<a href="{escape(posts[s["code"]]["url"], quote=True)}">{name}</a>'
        rows.append([name, f"{s['price']:,}", pct(s["d1"], 1), pct(s["d5"], 1), pct(s["d20"], 1), f"{s['value5']:,.0f}억"])
    add(table(["종목", "종가", "1일", "5일", "20일", "5일 거래대금"], rows, "lrrrrr"))
    note = "최근 5거래일 거래대금이 많은 순서입니다. 평균은 종목별 ±50%까지만 반영했습니다."
    if any(s["code"] in posts for s in t["stocks"][:12]):
        note += " 종목명을 누르면 이전 분석 글로 이동합니다."
    add(NOTE.format(note))

    roles = [s for s in a["stocks"] if s.get("name") in known and s.get("role")]
    if roles:
        add(H3.format(f"{n} 주요 종목 설명"))
        add(table(["종목", "이 테마에서 하는 일"],
                  [[f"<b>{escape(s['name'])}</b>", escape(s["role"])] for s in roles], "lw"))

    if t["news"]:
        add(H3.format(f"{n} 관련 뉴스"))
        add(news_list(t["news"][:4]))

    add(H3.format(f"{n} 테마 전망"))
    add(P.format(escape(a["outlook"])))
    for key, label in (("risks", "리스크 요인"), ("checklist", "연휴 뒤 체크할 포인트")):
        if a[key]:
            parts += [SUB.format(label), bullets(a[key])]

    if a["faq"]:
        add(H3.format(f"{n} 자주 묻는 질문"))
        add(faq_list(a["faq"][:4]))
    if others:
        add(H3.format("함께 보면 좋은 글"))
        add(post_links(others[::-1]))
    add(closing(f"최근 강세 테마 <b>{n}</b>에 대한 설명이었습니다."))
    return finish(parts, n)
