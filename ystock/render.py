"""글 본문 HTML.

이미지 자리는 {{IMG:chart_200}} 같은 표시로 남겨 두고, 티스토리에 업로드한 뒤 tistory.py 가 실제 태그로 바꾼다.
모양은 전부 인라인 스타일로 넣는다: 블로그 스킨(PC)과 티스토리 모바일(/m/) 이 서로 다른 CSS 를 쓰기 때문.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import escape

from .charts import finance_row, finance_view, period_label
from .naver import StockData
from .style import DOWN, INK, LINE, MUTED, UP, eok, round3

KST = timezone(timedelta(hours=9))
ACCENT, SOFT = "#2962ff", "#f8f9fd"

H3 = ('<h3 data-ke-size="size23" style="margin:46px 0 14px;padding:1px 0 1px 12px;border:0;'
      f'border-left:5px solid {ACCENT};font-size:21px;line-height:1.45;color:{INK};text-align:left;"><b>{{}}</b></h3>')
# 스킨이 p 의 margin·padding 을 0 으로 덮어써서(!important) 간격은 div 로 감싸서 준다
P = ('<div style="margin:0 0 14px;"><p data-ke-size="size16" style="font-size:16px;line-height:1.85;color:#2a2e39;'
     'word-break:keep-all;">{}</p></div>')
NOTE = f'<div style="margin:6px 0 18px;font-size:13px;line-height:1.6;color:{MUTED};">{{}}</div>'
SUB = f'<div style="margin:24px 0 10px;font-size:17px;line-height:1.5;color:{INK};"><b>{{}}</b></div>'


def today() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 조각 (시황·테마 글도 함께 쓴다)

_SIGNED = re.compile(r"^([+-])[\d,.]+(조|억|만|%p|%|배)?$")


def color(text: str) -> str:
    """+3.2% 처럼 부호가 붙은 값이면 상승 빨강·하락 파랑으로."""
    m = _SIGNED.match(text)
    if not m or not re.search(r"[1-9]", text):
        return text
    return f'<span style="color:{UP if m.group(1) == "+" else DOWN};">{text}</span>'


def pct(v: float | None, nd: int = 2) -> str:
    return "-" if v is None else f"{v:+.{nd}f}%"


def table(head: list[str], rows: list[list[str]], align: str, strong: int | None = None) -> str:
    """align: 열마다 l(왼쪽) r(오른쪽, 줄바꿈 없음) w(왼쪽, 긴 글 줄바꿈). strong: 강조할 열."""
    def cell(tag, i, c, last):
        a = align[i]
        st = (f"padding:10px 7px;border:0;border-bottom:1px solid {LINE if tag == 'th' or last else '#f0f2f7'};"
              f"text-align:{'right' if a == 'r' else 'left'};vertical-align:middle;line-height:1.5;")
        st += "" if a == "w" else "white-space:nowrap;"
        if tag == "th":
            st += f"background:{SOFT};border-top:1px solid {LINE};font-size:13px;font-weight:600;color:{MUTED};"
        else:
            st += f"font-size:14.5px;color:{INK};" + ("word-break:keep-all;" if a == "w" else "")
            if i == strong:
                st += "background:#f3f6ff;font-weight:700;"
        return f'<{tag} style="{st}">{color(c)}</{tag}>'
    out = ["<tr>" + "".join(cell("th", i, c, False) for i, c in enumerate(head)) + "</tr>"]
    for k, r in enumerate(rows):
        out.append("<tr>" + "".join(cell("td", i, c, k == len(rows) - 1) for i, c in enumerate(r)) + "</tr>")
    return ('<div style="overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 0 14px;">'
            '<table style="border-collapse:collapse;width:100%;margin:0;border:0;">'
            f'<tbody>{"".join(out)}</tbody></table></div>')


def cards(items: list[tuple]) -> str:
    """(이름, 값, 보조설명) 카드. 폭에 따라 PC 3칸, 모바일 2칸."""
    out = []
    for name, value, *rest in items:
        sub = rest[0] if rest and rest[0] else ""
        out.append(f'<div style="box-sizing:border-box;padding:12px 14px;background:{SOFT};'
                   f'border:1px solid {LINE};border-radius:10px;">'
                   f'<div style="font-size:13px;line-height:1.4;color:{MUTED};">{name}</div>'
                   f'<div style="margin-top:3px;font-size:18px;line-height:1.4;font-weight:700;color:{INK};">{color(value)}</div>'
                   + (f'<div style="margin-top:1px;font-size:13px;line-height:1.4;color:{MUTED};">{sub}</div>' if sub else "")
                   + "</div>")
    return ('<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin:0 0 16px;">'
            f'{"".join(out)}</div>')


def summary_box(items: list[str], head: str = "핵심 요약") -> str:
    lis = "".join(f'<div style="margin-top:7px;padding-left:20px;text-indent:-20px;">✔&nbsp; {escape(x)}</div>' for x in items)
    return (f'<div style="margin:18px 0;padding:16px 18px;background:#eef3ff;border-radius:12px;font-size:16px;'
            f'line-height:1.65;color:{INK};word-break:keep-all;"><b style="color:{ACCENT};">{head}</b>{lis}</div>')


def note_box(html: str) -> str:
    return (f'<div style="margin:0 0 16px;padding:13px 16px;background:{SOFT};border:1px solid {LINE};border-radius:10px;'
            f'font-size:15px;line-height:1.75;color:#2a2e39;word-break:keep-all;">{html}</div>')


def scenario(label: str, text: str, col: str) -> str:
    return (f'<div style="margin:0 0 10px;padding:13px 16px;border:1px solid {LINE};border-left:4px solid {col};'
            f'border-radius:8px;font-size:15.5px;line-height:1.75;color:#2a2e39;word-break:keep-all;">'
            f'<b style="color:{col};">{label}</b><br />{escape(text)}</div>')


def score_bars(scores: dict[str, int], total: int, full: int = 25) -> str:
    out = [f'<div style="font-size:15px;color:{MUTED};margin-bottom:10px;">종합 점수 <b style="font-size:24px;'
           f'color:{INK};">{total}</b> / 100</div>']
    for name, v in scores.items():
        w = round(v / full * 100)
        out.append(f'<div style="display:flex;align-items:center;margin-top:8px;font-size:14px;line-height:1.4;color:{INK};">'
                   f'<div style="width:84px;flex:none;">{name}</div>'
                   f'<div style="flex:1;height:10px;background:#e9edf5;border-radius:5px;overflow:hidden;">'
                   f'<div style="width:{w}%;height:10px;background:{ACCENT};border-radius:5px;"></div></div>'
                   f'<div style="width:58px;flex:none;text-align:right;"><b>{v}</b>/{full}</div></div>')
    return (f'<div style="margin:0 0 16px;padding:16px 18px;border:1px solid {LINE};border-radius:12px;">'
            f'{"".join(out)}</div>')


def range_bar(lo: float, hi: float, cur: float, pos: float) -> str:
    """52주 최저~최고 사이 현재 위치."""
    p = max(2, min(98, round(pos)))
    return (f'<div style="margin:4px 0 18px;font-size:13px;line-height:1.5;color:{MUTED};">'
            f'<div style="color:{INK};margin-bottom:7px;"><b>52주 가격 범위에서 현재 위치 {pos:.0f}%</b></div>'
            f'<div style="height:8px;background:#e9edf5;border-radius:4px;">'
            f'<div style="width:{p}%;height:8px;background:{ACCENT};border-radius:4px;"></div></div>'
            f'<div style="display:flex;justify-content:space-between;margin-top:5px;"><span>최저 {lo:,.0f}원</span>'
            f'<span>최고 {hi:,.0f}원</span></div></div>')


def news_list(items: list[dict], noted: list[dict] | None = None, fill: int = 3) -> str:
    """뉴스 카드. 설명(note)이 있는 뉴스를 글 안에서 읽게 하고, 원문은 작은 링크로 둔다.
    설명 있는 뉴스가 fill 개보다 적을 때만 제목만 있는 카드로 채운다."""
    noted = noted or []
    seen = {x["url"] for x in noted}
    out = []
    for x in noted + [x for x in items if x["url"] not in seen][:max(0, fill - len(noted))]:
        dt = re.sub(r"\D", "", str(x.get("datetime") or ""))
        meta = " · ".join(t for t in (escape(x.get("stock") or ""), escape(x.get("office") or ""),
                                      f"{int(dt[4:6])}월 {int(dt[6:8])}일" if len(dt) >= 8 else "") if t)
        note = (f'<div style="margin-top:7px;font-size:15.5px;line-height:1.75;color:{INK};word-break:keep-all;">'
                f'{escape(x["note"])}</div>' if x.get("note") else "")
        out.append(f'<div style="margin:0 0 10px;padding:14px 16px;border:1px solid {LINE};border-radius:10px;">'
                   f'<div style="font-size:16px;line-height:1.5;font-weight:700;color:{INK};word-break:keep-all;">'
                   f'{escape(x["title"])}</div>{note}'
                   f'<div style="margin-top:8px;font-size:13px;color:{MUTED};">{meta}{" &nbsp;·&nbsp; " if meta else ""}'
                   f'<a href="{escape(x["url"], quote=True)}" target="_blank" rel="noopener nofollow" '
                   f'style="color:{MUTED};text-decoration:underline;">원문 보기</a></div></div>')
    return f'<div style="margin:0 0 14px;">{"".join(out)}</div>'


def bullets(items: list[str], raw: bool = False) -> str:
    return ('<ul style="margin:0 0 16px;padding:0;" data-ke-list-type="disc">' + "".join(
        f'<li style="margin:0 0 7px 20px;font-size:16px;line-height:1.75;color:#2a2e39;word-break:keep-all;">'
        f"{x if raw else escape(x)}</li>" for x in items) + "</ul>")


def post_links(posts: list[dict]) -> str:
    """다른 글 링크 목록. 스킨이 링크를 inline-block 으로 만들어 ul 을 쓰면 점이 아랫줄에 붙으므로 줄 단위 블록으로."""
    rows = "".join(
        f'<a href="{escape(o["url"], quote=True)}" style="display:block;padding:11px 4px;border-bottom:1px solid #f0f2f7;'
        f'font-size:15.5px;line-height:1.55;color:{INK};text-decoration:none;word-break:keep-all;">'
        f'<span style="color:{ACCENT};">›</span>&nbsp; {escape(o.get("title") or o["name"] + " 분석")}</a>' for o in posts)
    return f'<div style="margin:0 0 16px;border-top:1px solid {LINE};">{rows}</div>'


def faq_list(items: list[dict]) -> str:
    return "".join(f'<div style="margin:0 0 10px;padding:14px 16px;background:{SOFT};border-radius:10px;word-break:keep-all;">'
                   f'<div style="font-size:16px;line-height:1.6;color:{INK};"><b><span style="color:{ACCENT};">Q.</span> '
                   f'{escape(f["q"])}</b></div><div style="margin-top:6px;font-size:15.5px;line-height:1.75;color:#2a2e39;">'
                   f'{escape(f["a"])}</div></div>' for f in items)


def closing(text: str) -> str:
    return (f'<div style="margin:36px 0 10px;padding:14px 16px;border-top:1px solid {LINE};font-size:14px;line-height:1.7;'
            f'color:{MUTED};text-align:center;">{text}<br /><b>매매에 관한 책임은 투자자 본인에게 있습니다.</b></div>')


TOC = "{{TOC}}"


def finish(parts: list[str], strip: str = "") -> str:
    """소제목에 번호표를 달고 {{TOC}} 자리에 목차를 넣는다. strip: 목차에서 뺄 앞말(종목명)."""
    html = "\n".join(p for p in parts if p)
    heads: list[str] = []

    def mark(m):
        heads.append(m.group(1))
        return m.group(0).replace("<h3 ", f'<h3 id="sec{len(heads)}" ', 1)
    html = re.sub(r"<h3 [^>]*><b>(.*?)</b></h3>", mark, html)
    links = "".join(
        f'<a href="#sec{i}" style="flex:1 1 45%;min-width:140px;box-sizing:border-box;padding:3px 0;font-size:15px;'
        f'line-height:1.6;color:#2a2e39;text-decoration:none;"><span style="color:{ACCENT};">{i}.</span> '
        f'{h.removeprefix(strip).strip() or h}</a>' for i, h in enumerate(heads, 1))
    toc = (f'<div style="margin:18px 0 8px;padding:14px 18px;border:1px solid {LINE};border-radius:12px;">'
           f'<div style="margin-bottom:6px;font-size:15px;color:{INK};"><b>목차</b></div>'
           f'<div style="display:flex;flex-wrap:wrap;column-gap:14px;">{links}</div></div>') if len(heads) >= 4 else ""
    return html.replace(TOC, toc)


def _img(key: str) -> str:
    return "{{IMG:%s}}" % key


# ---------------------------------------------------------------- 종목 글

def _as_of(d: StockData) -> str:
    try:
        t = datetime.fromisoformat(d.traded_at).astimezone(KST)
    except ValueError:
        return ""
    if d.market_status == "OPEN":
        return t.strftime("%m월 %d일 %H:%M 장중 기준")
    return t.strftime("%m월 %d일 종가 기준")


def _fmt(v, f="{:,.0f}", suffix=""):
    return (f.format(v) + suffix) if v is not None else "-"


def _md(d8: str) -> str:
    return f"{d8[4:6]}.{d8[6:]}" if len(d8) == 8 else d8


def _recomm(mean: float | None) -> str:
    if mean is None:
        return "-"
    label = "강력 매수" if mean >= 4.5 else "매수" if mean >= 3.5 else "중립" if mean >= 2.5 else "매도"
    return f"{label} ({mean:.2f}/5)"


def growth(cur: float | None, prev: float | None) -> str:
    """증감률. 적자가 끼면 비율 대신 말로."""
    if cur is None or prev is None:
        return "-"
    if prev <= 0:
        return "흑자전환" if cur > 0 else "적자지속"
    if cur <= 0:
        return "적자전환"
    return f"{(cur / prev - 1) * 100:+,.1f}%"


def growths(t: dict, name: str, annual: bool) -> list[str]:
    """바로 앞 기간 대비 증감률. 중간 기간이 비어 있으면(예: 2023 다음이 2025) 비교하지 않는다."""
    vals = finance_row(t, name)
    when = [int(c[:4]) * 12 + int(c[5:7]) if c[:4].isdigit() and c[5:7].isdigit() else None for c in t["columns"]]
    out = ["-"]
    for i in range(1, len(vals)):
        ok = when[i] and when[i - 1] and when[i] - when[i - 1] == (12 if annual else 3)
        out.append(growth(vals[i], vals[i - 1]) if ok else "-")
    return out


def _overview(d: StockData, ai: dict) -> str:
    rank = f"{d.market} {d.market_cap_rank}위" if d.market_cap_rank else d.market
    items = [("현재가", f"{d.price:,}원", color(pct(d.change_pct)) + f" ({d.change:+,}원)"),
             ("시가총액", f"{escape(d.market_cap_text)}원", rank),
             ("투자의견", escape(ai["opinion"]), f"AI 점수 {ai['score']}/100")]
    per, pbr = d.infos.get("PER"), d.infos.get("PBR")
    if per or pbr:
        items.append(("PER / PBR", " / ".join(escape(v) if v and v != "N/A" else "-" for v in (per, pbr)), ""))
    div = d.infos.get("배당수익률")
    if div and div not in ("-", "N/A"):
        items.append(("배당수익률", escape(div), ""))
    ix = d.extra.get("index")
    if ix and ix.get("change_pct") is not None:
        items.append((f"{escape(ix['name'])} 대비", f"{d.change_pct - ix['change_pct']:+.2f}%p",
                      f"{escape(ix['name'])} {ix['change_pct']:+.2f}%"))
    return cards(items)


def _roe(t: dict) -> list[float | None]:
    """순손실인데 ROE 가 양수면 자본잠식 때문에 뒤집힌 값이라 뺀다."""
    return [None if r is not None and p is not None and p < 0 < r else r
            for r, p in zip(finance_row(t, "ROE"), finance_row(t, "당기순이익"))]


def _finance_table(t: dict, annual: bool) -> str:
    cols = t["columns"]
    actual = [i for i, c in enumerate(cols) if "(E)" not in c]

    def show(vals, f="{:,.0f}", suffix=""):
        return ["-" if v is None else f'<span style="color:{DOWN};">{f.format(v)}{suffix}</span>' if v < 0
                else f.format(v) + suffix for v in vals]

    def nums(name, *fmt):
        return show(finance_row(t, name), *fmt)
    small = f'<span style="font-size:13px;color:{MUTED};">└ {"전년" if annual else "전분기"} 대비</span>'
    debt = ["자본잠식" if v is not None and v < 0 else _fmt(v, "{:,.1f}", "%") for v in finance_row(t, "부채비율")]
    rows = [("<b>매출액</b>", nums("매출액")), (small, growths(t, "매출액", annual)),
            ("<b>영업이익</b>", nums("영업이익")), (small, growths(t, "영업이익", annual)),
            ("<b>당기순이익</b>", nums("당기순이익")),
            ("영업이익률", nums("영업이익률", "{:,.1f}", "%")), ("ROE", show(_roe(t), "{:,.1f}", "%")), ("부채비율", debt)]
    if annual:
        rows += [("EPS (원)", nums("EPS")), ("PER (배)", nums("PER", "{:,.1f}")), ("PBR (배)", nums("PBR", "{:,.2f}"))]
    return table(["억원", *(period_label(c, annual) for c in cols)],
                 [[n, *v] for n, v in rows if any(x != "-" for x in v)], "l" + "r" * len(cols),
                 strong=actual[-1] + 1 if actual else None)


def _finance(d: StockData, images: set[str]) -> list[str]:
    year, quarter = finance_view(d.annual), finance_view(d.quarter)
    if not year["columns"] and not quarter["columns"]:
        return []
    parts = [H3.format(f"{escape(d.name)} 실적 분석")]
    actual = [i for i, c in enumerate(year["columns"]) if "(E)" not in c]
    if actual:
        i = actual[-1]
        y = year["columns"][i][:4]
        items = []
        for name in ("매출액", "영업이익"):
            v, g = finance_row(year, name)[i], growths(year, name, True)[i]
            if v is not None:
                items.append((f"{y}년 {name}", eok(v), f"전년 대비 {color(g)}" if g != "-" else ""))
        debt = finance_row(year, "부채비율")[i]
        for name, v, desc in (("영업이익률", finance_row(year, "영업이익률")[i], "매출에서 남긴 이익 비율"),
                              ("ROE", _roe(year)[i], "자기자본으로 번 이익 비율"),
                              ("부채비율", debt if debt is None or debt >= 0 else None, "자기자본 대비 빚")):
            if v is not None:
                items.append((name, f"{v:,.1f}%", desc))
        parts.append(cards(items))
    if "finance" in images:
        parts.append(_img("finance"))
    if year["columns"]:
        parts += [SUB.format("연간 실적"), _finance_table(year, True)]
    if quarter["columns"]:
        parts += [SUB.format("분기 실적"), _finance_table(quarter, False)]
    note = "단위: 억원. 색칠한 열이 가장 최근에 발표된 실적입니다."
    if any("(E)" in c for t in (year, quarter) for c in t["columns"]):
        note += " (E)는 증권사 추정치 평균입니다."
    parts.append(NOTE.format(note))
    return parts


def body(d: StockData, ai: dict, images: set[str], prior: list[dict] | None = None,
         others: list[dict] | None = None) -> str:
    ind = d.extra.get("indicators") or {}
    n = escape(d.name)
    wk = d.extra.get("weekly")
    parts: list[str] = []
    add = parts.append

    def img(key):
        if key in images:
            add(_img(key))

    img("thumb")
    if ai.get("summary"):
        add(summary_box(ai["summary"]))
    add(TOC)

    add(H3.format(f"{n} 개요"))
    add(_overview(d, ai))
    if _as_of(d):
        add(NOTE.format(f"{n}({d.code}) · {_as_of(d)}"))
    img("chart_200")
    if ind.get("pos52") is not None:
        add(range_bar(ind["lo52"], ind["hi52"], d.price, ind["pos52"]))
    add(P.format(f"<b>{escape(ai['move_label'])}:</b> {escape(ai['move_reason'])}"))

    if wk:
        add(H3.format(f"{n} 이번 주 주가 흐름"))
        add(cards([("주간 등락률", pct(wk["change_pct"]), f"상승률 {wk['rank']}위" if 0 < (wk.get("rank") or 0) <= 50 else ""),
                   ("종가 변화", f"{wk['close']:,}원", f"지난주 {wk['base_close']:,}원"),
                   ("주간 거래대금", f"{wk['value_eok']:,.0f}억원", ""),
                   ("주간 고가", f"{wk['high']:,}원", ""), ("주간 저가", f"{wk['low']:,}원", "")]))
        add(table(["날짜", "종가", "등락률", "거래량"],
                  [[_md(x["date"]), f"{x['close']:,}", pct(x["pct"]), f"{x['volume']:,}"] for x in wk["days"]], "lrrr"))
        add(NOTE.format(f"기간: {wk['start']} ~ {wk['end']}"))

    add(H3.format(f"{n} 주가 향후 전망"))
    img("chart_30")
    add(P.format(escape(ai["outlook"])))

    if ind and (ai.get("scenario_up") or ai.get("scenario_down")):
        add(H3.format(f"{n} 가격대별 시나리오"))
        levels = ([(f"저항 {i + 1}", v) for i, v in enumerate(ind.get("above", []))][::-1] + [(None, d.price)]
                  + [(f"지지 {i + 1}", v) for i, v in enumerate(ind.get("below", []))])
        rows = []
        for label, v in levels:
            if label is None:
                rows.append(["<b>현재가</b>", f"<b>{v:,}원</b>", "-"])
            else:
                rows.append([label, f"{v:,}원", pct((v / d.price - 1) * 100, 1) if d.price else "-"])
        add(table(["구분", "가격", "현재가 대비"], rows, "lrr"))
        if ai.get("scenario_up"):
            add(scenario("▲ 상승 시나리오", ai["scenario_up"], UP))
        if ai.get("scenario_down"):
            add(scenario("▼ 하락 시나리오", ai["scenario_down"], DOWN))

    if ind:
        ma = ind["ma"]
        add(H3.format(f"{n} 기술적 분석"))
        rsi = ind["rsi"]
        rows = [["이동평균 배열", escape(ind["align"]),
                 f"5일 {_fmt(ma[5])} / 20일 {_fmt(ma[20])} / 60일 {_fmt(ma[60])} / 120일 {_fmt(ma[120])}"],
                ["RSI(14)", _fmt(rsi, "{:.1f}"), "70 이상 과열, 30 이하 침체"],
                ["거래량", _fmt(ind["vol_ratio"], "{:.1f}", "배"), "최근 20일 평균 대비"],
                ["단기 지지 / 저항", f"{_fmt(ind['support'])} / {_fmt(ind['resist'])}", "최근 20거래일 저점 / 고점"]]
        if ind.get("poc"):
            side = "현재가 아래 → 지지 역할 기대" if ind["poc"] < d.price else "현재가 위 → 매도 물량 부담"
            rows.append(["최대 매물대", f"{round3(ind['poc']):,}원 부근", f"200거래일 중 거래가 가장 많았던 가격대. {side}"])
        rows.append(["5일 수익률", pct(ind["ret5"], 1), f"20일 {pct(ind['ret20'], 1)} / 60일 {pct(ind['ret60'], 1)}"])
        sg = ind.get("surge") or {}
        if sg.get("count"):
            rows.append(["과거 급등 후 흐름", f"{sg['count']}회",
                         f"최근 1년 +10% 이상 오른 뒤 5거래일 평균 {pct(sg['avg5'], 1)}, "
                         f"오른 비율 {_fmt(sg['up_ratio'], '{:.0f}', '%')}"])
        add(table(["항목", "내용"], [[k, f'<b>{color(v)}</b><br /><span style="font-size:13px;color:{MUTED};">{ref}</span>']
                                  for k, v, ref in rows], "lw"))

    if d.deal_trend:
        add(H3.format(f"{n} 투자자별 매매 동향"))
        img("flow")
        add(table(["날짜", "외국인", "기관", "개인", "외국인 보유율"],
                  [[_md(x["date"]), f"{x['foreign']:+,}", f"{x['organ']:+,}", f"{x['individual']:+,}",
                    escape(x["foreign_ratio"])] for x in d.deal_trend], "lrrrr"))
        add(NOTE.format("단위: 주 (순매수 +, 순매도 -)"))

    parts += _finance(d, images)

    cons, reps = d.extra.get("consensus"), d.extra.get("researches") or []
    if (cons and cons.get("target")) or reps:
        add(H3.format(f"{n} 증권가 컨센서스"))
        if cons and cons.get("target"):
            up = (cons["target"] / d.price - 1) * 100 if d.price else 0
            add(cards([("목표주가 평균", f"{cons['target']:,}원", f"현재가 대비 {color(pct(up, 1))}"),
                       ("투자의견 평균", _recomm(cons.get("mean")), f"기준일 {escape(cons.get('date') or '-')}")]))
        if reps:
            add(table(["날짜", "증권사", "리포트 제목"],
                      [[escape(r["date"]), escape(r["broker"]),
                        f'<a href="{escape(r["url"], quote=True)}">{escape(r["title"])}</a>'] for r in reps], "llw"))

    add(H3.format(f"{n} 인공지능 기반 분석"))
    if ind.get("scores"):
        add(score_bars(ind["scores"], ind["total"]))
    add(P.format(f"<b>투자의견: {escape(ai['opinion'])}</b><br />{escape(ai['score_reason'])}"))
    for key, label in (("points", "투자 포인트"), ("risks", "리스크 요인"), ("checklist", "앞으로 체크할 포인트")):
        if ai.get(key):
            parts += [SUB.format(label), bullets(ai[key])]

    if d.news:
        add(H3.format(f"{n} 관련 뉴스"))
        add(news_list(d.news, ai.get("news")))

    if d.disclosures:
        add(H3.format(f"{n} 최근 공시"))
        add(table(["날짜", "공시 제목", "제출인"],
                  [[x["date"], f'<a href="{escape(x["url"], quote=True)}">{escape(x["title"])}</a>', escape(x["filer"])]
                   for x in d.disclosures[:6]], "lww"))

    ths = d.extra.get("themes") or []
    if ths:
        add(H3.format(f"{n} 관련 테마"))
        reason = max((t.get("reason") or "" for t in ths), key=len)
        if reason:
            add(note_box(f"<b>테마 편입 사유</b><br />{escape(reason)}"))
        add(table(["테마", "테마 등락", "상승 / 하락"],
                  [[escape(t["name"]), pct(t.get("change")), f"{t['rise']} / {t['fall']} (총 {t['total']})"] for t in ths],
                  "wrr"))
        seen, top = set(), []
        for x in sorted((x for t in ths for x in t.get("top", []) if x["change_pct"] is not None),
                        key=lambda x: x["change_pct"], reverse=True):
            if x["name"] not in seen:
                seen.add(x["name"])
                top.append(x)
        if top:
            add(SUB.format("같은 테마 강세 종목"))
            add(table(["종목", "현재가", "등락률"],
                      [[escape(x["name"]), escape(x["price"]), pct(x["change_pct"])] for x in top[:5]], "lrr"))

    add(H3.format(f"{n} 유사 업종"))
    if d.peer_table:
        rows = [[f"<b>{n}</b>", f"<b>{d.price:,}</b>", pct(d.change_pct)]]
        for pr in d.peer_table:
            try:
                chg = pct(float(str(pr["change_pct"]).replace(",", "")))
            except ValueError:
                chg = "-"
            rows.append([escape(pr["name"]), escape(pr["price"]), chg])
        add(table([f"업종: {escape(d.industry_name or '-')}", "현재가", "등락률"], rows, "lrr"))
    else:
        add(note_box(f"<b>업종:</b> {escape(d.industry_name or '-')}<br /><b>동일 업종 회사:</b> "
                     f"{escape(', '.join(d.peers) or '-')}"))

    if ai.get("faq"):
        add(H3.format(f"{n} 자주 묻는 질문"))
        add(faq_list(ai["faq"]))

    if prior:
        add(H3.format(f"{n} 이전 분석 글"))
        add(post_links([{**p_, "title": p_.get("title") or f"{p_['date']} {d.name} 분석"} for p_ in prior[-3:][::-1]]))
    if others:
        add(H3.format("이번 주말 함께 본 종목" if wk else "오늘 함께 분석한 종목"))
        add(post_links(others[::-1]))

    what = "이번 주 인기 주식" if wk else "오늘의 핫이슈 주식"
    add(closing(f"{what} <b>{n}</b>에 대한 설명이었습니다."))
    return finish(parts, n)


def preview_page(t: str, html: str, image_files: dict) -> str:
    """로컬 미리보기용: 이미지 자리에 로컬 파일을 넣은 완성 HTML."""
    for key, path in image_files.items():
        html = html.replace(_img(key), f'<p><img src="{path.name}" style="max-width:100%"/></p>')
    return (f"<!DOCTYPE html><html lang='ko'><meta charset='utf-8'><title>{escape(t)}</title>"
            "<meta name='viewport' content='width=device-width'>"
            "<body style='max-width:640px;margin:30px auto;padding:0 16px;font-family:sans-serif;line-height:1.7'>"
            f"<h2>{escape(t)}</h2>{html}</body></html>")
