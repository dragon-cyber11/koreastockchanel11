"""휴장일(평일 연휴)에 올리는 '최근 강세 테마' 글."""

from __future__ import annotations

from html import escape
from pathlib import Path

import matplotlib.pyplot as plt

from . import ai, charts
from .market import _pct
from .naver import _daily, _news
from .render import BTN, GAP, H3, P, QUOTE, TABLE, _li, _short, _tr, today

PREFIX = "THEME:"  # 발행 기록(state)의 code. 예: THEME:587


def code_of(t: dict) -> str:
    return f"{PREFIX}{t['no']}"


def _day(d8: str) -> str:
    return f"{int(d8[4:6])}월 {int(d8[6:])}일"


def _f(v: float | None) -> str:
    return _pct(v) if v is not None else "-"


def enrich(t: dict) -> dict:
    """뉴스(거래대금 상위 3종목)와 비교용 코스닥·코스피 흐름을 붙인다."""
    news, seen = [], set()
    for s in t["stocks"][:3]:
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
        "what": {"type": "string"},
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
    "required": ["title_keyword", "summary", "what", "why", "stocks", "outlook", "risks", "checklist", "faq", "tags"],
    "additionalProperties": False,
}

SYSTEM = """너는 한국 주식 블로그 '주식투자 비법노트_Y스탁'에 휴장일용 '최근 강세 테마 분석' 글을 쓰는 애널리스트다.
주어진 데이터(테마 설명, 종목별 수익률·거래대금·편입 사유, 뉴스)만 근거로 쓴다.
- 데이터에 없는 사실·수치·정책은 지어내지 않는다. 뉴스로 상승 이유가 확인되지 않으면 그렇다고 솔직히 쓴다.
- 테마 설명과 편입 사유는 문장을 그대로 옮기지 말고 반드시 자기 말로 짧게 풀어 쓴다.
- 장은 쉬는 날이다. '오늘 올랐다'가 아니라 '최근 5거래일', '마지막 거래일(날짜)' 기준으로 쓴다.
- 확정적 표현(무조건, 확실히)과 매수·매도 권유 금지. '제공된 데이터/뉴스' 같은 작업용 표현은 쓰지 않는다
  (대신 '최근 보도에서는' 등).
- title_keyword: 제목에 넣을 구절 15자 이내 (테마 이름은 빼고).
- summary: 핵심 요약 3줄, 각 40자 안팎, 숫자 포함.
- what: 이 테마가 무엇인지 초보자도 알게 3~4문장.
- why: 최근 흐름과 그 배경 4~6문장. 일부 종목 쏠림인지 테마 전반의 상승인지(오른 종목 수)도 짚는다.
- stocks: 주어진 '설명할 종목' 각각이 이 테마에서 하는 역할을 한 문장씩. name 은 주어진 이름 그대로.
- outlook: 연휴 뒤 관점 3~5문장. risks 2~3개, checklist 3개.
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
    roles = "\n".join(f"- {s['name']}: {s['reason'] or '(편입 사유 없음)'}" for s in t["stocks"][:6])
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

[거래대금 상위 종목 뉴스]
{news}"""


def analyze(t: dict) -> dict:
    out = ai.run_json(SYSTEM, SCHEMA, _summarize(t))
    for k in ("what", "why", "outlook"):
        if not str(out.get(k, "")).strip():
            raise RuntimeError(f"AI 결과에 {k} 가 비어 있음")
    for k in ("summary", "risks", "checklist", "tags"):
        out[k] = [str(x).strip() for x in out.get(k, []) if str(x).strip()][:8]
    out["title_keyword"] = str(out.get("title_keyword", "")).strip()[:25]
    return out


def placeholder() -> dict:
    x = "(미리보기)"
    return {"title_keyword": "", "summary": [x], "what": x, "why": x, "stocks": [], "outlook": x, "risks": [x],
            "checklist": [x], "faq": [{"q": x, "a": x}], "tags": ["테마주"]}


# ---------------------------------------------------------------- 이미지

def _style(ax):
    ax.set_facecolor("#fcfcfd")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#ccc")
    ax.tick_params(colors="#555", labelsize=8)
    ax.grid(alpha=0.25, linewidth=0.6)


def _mark(fig):
    fig.text(0.99, 0.005, "주식투자 비법노트_Y스탁", fontsize=7, color="#bbb", ha="right", va="bottom")


def trend_chart(t: dict, path: Path) -> Path | None:
    """테마 동일 비중 지수와 코스피·코스닥 비교 (60거래일 전 = 100)."""
    if len(t["index"]) < 20:
        return None
    days = [d for d, _ in t["index"]]
    fig, ax = plt.subplots(figsize=(9.6, 4.4), dpi=charts.DPI)
    _style(ax)
    series = [(t["name"], [v for _, v in t["index"]], charts.UP, 2.2)]
    for (name, rows), col in zip(t["bench"].items(), ("#6b7280", "#c08a2b")):
        m = {r[0]: r[4] for r in rows}
        if all(d in m for d in days):
            series.append((name, [m[d] / m[days[0]] * 100 for d in days], col, 1.3))
    for name, ys, col, lw in series:
        ax.plot(range(len(days)), ys, color=col, linewidth=lw, label=f"{name} {ys[-1] - 100:+.1f}%")
    ax.axhline(100, color="#999", linewidth=0.6, linestyle="--")
    step = max(1, len(days) // 7)
    ax.set_xticks(range(0, len(days), step))
    ax.set_xticklabels([f"{d[4:6]}.{d[6:]}" for d in days[::step]])
    lo, hi = min(min(s[1]) for s in series), max(max(s[1]) for s in series)
    ax.set_ylim(lo - (hi - lo) * 0.06, hi + (hi - lo) * 0.2)  # 위쪽은 범례 자리
    ax.legend(loc="upper left", fontsize=8.5, frameon=False, ncol=3)
    ax.set_title(f"{t['name']} 테마와 시장 비교 (60거래일 전 = 100)", fontsize=11, loc="left", color="#222", pad=8)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def returns_chart(t: dict, path: Path) -> Path | None:
    """최근 5거래일 수익률 상위 12종목 막대."""
    top = sorted((s for s in t["stocks"] if s["d5"] is not None), key=lambda s: -s["d5"])[:12][::-1]
    if len(top) < 3:
        return None
    fig, ax = plt.subplots(figsize=(9.6, 0.9 + 0.36 * len(top)), dpi=charts.DPI)
    _style(ax)
    ax.grid(axis="y", visible=False)
    vals = [s["d5"] for s in top]
    ax.barh(range(len(top)), vals, color=[charts.UP if v >= 0 else charts.DOWN for v in vals], height=0.62)
    ax.set_yticks(range(len(top)))
    ax.set_yticklabels([s["name"] for s in top], fontsize=9)
    for i, v in enumerate(vals):
        ax.annotate(f"{v:+.1f}%", xy=(v, i), xytext=(4 if v >= 0 else -4, 0), textcoords="offset points",
                    va="center", ha="left" if v >= 0 else "right", fontsize=8, color="#333")
    ax.axvline(0, color="#999", linewidth=0.7)
    ax.margins(x=0.12)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_title(f"{t['name']} 관련주 최근 5거래일 수익률", fontsize=11, loc="left", color="#222", pad=8)
    _mark(fig)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def thumbnail(t: dict, keyword: str, path: Path) -> Path:
    import matplotlib.patches as mp
    fig = plt.figure(figsize=(9, 6), dpi=100)
    fig.patch.set_facecolor("#111827")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    col = charts.UP if t["d5"] >= 0 else charts.DOWN
    ax.add_patch(mp.Rectangle((0, 0.93), 1, 0.07, color="#7c3aed"))
    ax.text(0.05, 0.965, "최근 강세 테마 분석", color="white", fontsize=17, weight="bold", va="center")
    ax.text(0.95, 0.965, today(), color="white", fontsize=14, va="center", ha="right")
    size = 44 if len(t["name"]) <= 9 else 34 if len(t["name"]) <= 14 else 25
    ax.text(0.05, 0.77, t["name"], color="white", fontsize=size, weight="bold", va="center")
    ax.text(0.05, 0.60, "최근 5거래일 평균", color="#9ca3af", fontsize=15, va="center")
    ax.text(0.05, 0.49, f"{'▲' if t['d5'] >= 0 else '▼'} {t['d5']:+.1f}%", color=col, fontsize=46, weight="bold",
            va="center")
    ax.text(0.05, 0.34, "거래대금 상위  " + " · ".join(s["name"] for s in t["stocks"][:3]), color="white",
            fontsize=17, va="center")
    if keyword:
        ax.text(0.05, 0.18, f"# {keyword}", color="#fbbf24", fontsize=22, weight="bold", va="center")
    ax.text(0.95, 0.05, "주식투자 비법노트_Y스탁", color="#6b7280", fontsize=12, ha="right", va="center")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def build_images(t: dict, a: dict, outdir: Path) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    made = {"thumb": thumbnail(t, a["title_keyword"], outdir / "thumb.png"),
            "trend": trend_chart(t, outdir / "trend.png"),
            "returns": returns_chart(t, outdir / "returns.png")}
    return {k: v for k, v in made.items() if v}


# ---------------------------------------------------------------- 본문

def title(t: dict, keyword: str) -> str:
    kw = f" {keyword} -" if keyword else ""
    return f"{t['name']} 관련주{kw} 최근 강세 테마 분석 및 전망({today()})"


def body(t: dict, a: dict, images: set[str], posts: dict[str, dict], others: list[dict]) -> str:
    """posts: 종목코드 → 예전에 쓴 종목 분석 글 (표에서 링크로 연결)"""
    def img(k):
        return "{{IMG:%s}}" % k
    n = escape(t["name"])
    parts = [img("thumb")] if "thumb" in images else []
    if a["summary"]:
        parts += [QUOTE.format("<b>핵심 요약</b><br />" + "<br />".join(f"✔ {escape(x)}" for x in a["summary"])), GAP]

    parts += [H3.format(f"{n} 테마란?"), P.format(escape(a["what"])), GAP]

    parts.append(H3.format(f"{n} 테마 최근 흐름"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>최근 5거래일 평균: {_f(t['d5'])} (전체 테마 중 {t['rank']}위)</b>",
        f"<b>최근 20거래일 평균: {_f(t['d20'])}</b>",
        f"<b>5거래일간 오른 종목: {t['up5']}개 / {len(t['stocks'])}개</b>",
        f"<b>5거래일 거래대금 합계: 약 {t['value5']:,.0f}억원</b>",
        f"<b>기준: {_day(t['last_day'])} 종가 (오늘은 휴장일)</b>"])))
    if "trend" in images:
        parts.append(img("trend"))
    parts += [P.format("<br />" + escape(a["why"])), GAP]

    parts.append(H3.format(f"{n} 관련주 한눈에 보기"))
    if "returns" in images:
        parts.append(img("returns"))
    rows = [_tr(["종목", "종가", "1일", "5일", "20일", "5일 거래대금"], head=True)]
    for s in t["stocks"][:12]:
        name = escape(s["name"])
        if s["code"] in posts:
            name = f'<a href="{escape(posts[s["code"]]["url"], quote=True)}">{name}</a>'
        rows.append(_tr([name, f"{s['price']:,}", _f(s["d1"]), _f(s["d5"]), _f(s["d20"]), f"{s['value5']:,.0f}억"]))
    parts.append(TABLE.format("".join(rows)))
    note = "최근 5거래일 거래대금이 많은 순서입니다. 평균은 종목별 ±50%까지만 반영했습니다."
    if any(s["code"] in posts for s in t["stocks"][:12]):
        note += " 종목명을 누르면 이전 분석 글로 이동합니다."
    parts += [P.format(note), GAP]

    known = {s["name"] for s in t["stocks"]}
    roles = [s for s in a["stocks"] if s.get("name") in known and s.get("role")]
    if roles:
        parts.append(H3.format(f"{n} 주요 종목 설명"))
        parts.append("<ul>" + "".join(f"<li><b>{escape(s['name'])}</b>: {escape(s['role'])}</li>" for s in roles)
                     + "</ul>")
        parts.append(GAP)

    if t["news"]:
        parts += [H3.format(f"{n} 관련 뉴스"), GAP]
        for x in t["news"][:4]:
            parts += [BTN.format(escape(x["url"], quote=True), escape(_short(x["title"]))), GAP]

    parts += [H3.format(f"{n} 테마 전망"), P.format(escape(a["outlook"]))]
    if a["risks"]:
        parts += [P.format("<b>리스크 요인</b>"), _li(a["risks"])]
    if a["checklist"]:
        parts += [P.format("<b>연휴 뒤 체크할 포인트</b>"), _li(a["checklist"])]
    parts.append(GAP)

    if a["faq"]:
        parts.append(H3.format(f"{n} 자주 묻는 질문"))
        for f in a["faq"][:4]:
            parts += [P.format(f"<b>Q. {escape(f['q'])}</b>"), P.format(f"A. {escape(f['a'])}")]
        parts.append(GAP)

    if others:
        parts.append(H3.format("함께 보면 좋은 글"))
        parts.append("<ul>" + "".join(
            f'<li><a href="{escape(o["url"], quote=True)}">{escape(o.get("title") or o["name"] + " 분석")}</a></li>'
            for o in others[::-1]) + "</ul>")
        parts.append(GAP)

    parts += [P.format(f"<br />최근 강세 테마 <b>{n}</b>에 대한 설명이었습니다."), GAP,
              P.format("<br /><b>매매에 관한 책임은 투자자 본인에게 있습니다.</b>")]
    return "\n".join(parts)
