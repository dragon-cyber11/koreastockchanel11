"""기존 ystock77 글과 같은 구조의 HTML 본문을 만든다.

이미지 자리는 {{IMG:chart_200}} 같은 표시로 남겨 두고, 티스토리에 업로드한 뒤
tistory.py 가 실제 이미지 태그로 바꾼다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from .naver import StockData

KST = timezone(timedelta(hours=9))

H3 = '<h3 style="color: #000000; text-align: start;" data-ke-size="size23"><b>{}</b></h3>'
QUOTE = '<blockquote data-ke-style="style2">{}</blockquote>'
P = '<p data-ke-size="size16">{}</p>'
GAP = '<p style="text-align: center;" data-ke-size="size16">&nbsp;</p>'
BTN = '<p style="text-align: center;" data-ke-size="size16"><a class="myButton" href="{}">{}</a></p>'


def today() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def title(d: StockData, keyword: str = "") -> str:
    kw = f" {keyword} -" if keyword else ""
    if d.extra.get("weekly"):
        return f"{d.name}({d.code}){kw} 주간 인기 종목 분석 및 의견({today()})"
    return f"{d.name}({d.code}){kw} HOT 이슈 종목 분석 및 의견({today()})"


def _as_of(d: StockData) -> str:
    try:
        t = datetime.fromisoformat(d.traded_at).astimezone(KST)
    except ValueError:
        return ""
    if d.market_status == "OPEN":
        return t.strftime("%m월 %d일 %H:%M 장중 기준")
    return t.strftime("%m월 %d일 종가 기준")


TABLE = ('<table style="border-collapse: collapse; width: 100%;" border="1" data-ke-align="alignLeft">'
         "<tbody>{}</tbody></table>")


def _tr(cells: list[str], head: bool = False) -> str:
    tag = "th" if head else "td"
    style = ' style="background-color:#f3f4f6;"' if head else ""
    return "<tr>" + "".join(f"<{tag}{style}>{c}</{tag}>" for c in cells) + "</tr>"


def _signed(n: int) -> str:
    color = "#e0352b" if n > 0 else "#1f5fd1" if n < 0 else "#333"
    return f'<span style="color:{color};">{n:+,}</span>'


def _img(key: str) -> str:
    return "{{IMG:%s}}" % key


def _short(s: str, n: int = 30) -> str:
    return s if len(s) <= n else s[:n] + "..."


def _li(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(x)}</li>" for x in items) + "</ul>"


def _fmt(v, f="{:,.0f}", suffix=""):
    return (f.format(v) + suffix) if v is not None else "-"


def _extra_overview(d: StockData) -> list[str]:
    out = []
    per, pbr = d.infos.get("PER"), d.infos.get("PBR")
    if per or pbr:
        out.append(f"<b>PER / PBR: {escape(per or '-')} / {escape(pbr or '-')}</b>")
    div = d.infos.get("배당수익률")
    if div and div not in ("-", "N/A"):
        out.append(f"<b>배당수익률: {escape(div)}</b>")
    return out


def _vs_market(d: StockData) -> list[str]:
    ix = d.extra.get("index")
    if not ix or ix.get("change_pct") is None:
        return []
    gap = d.change_pct - ix["change_pct"]
    return [f"<b>시장 대비: {escape(ix['name'])} {ix['change_pct']:+.2f}% / {escape(d.name)} {d.change_pct:+.2f}% "
            f"(차이 {gap:+.2f}%p)</b>"]


def _recomm(mean: float | None) -> str:
    if mean is None:
        return "-"
    label = "강력 매수" if mean >= 4.5 else "매수" if mean >= 3.5 else "중립" if mean >= 2.5 else "매도"
    return f"{label} ({mean:.2f}/5)"


def body(d: StockData, ai: dict, images: set[str], prior: list[dict] | None = None,
         others: list[dict] | None = None) -> str:
    ind = d.extra.get("indicators") or {}
    n = escape(d.name)
    rank = f"({d.market} {d.market_cap_rank}위)" if d.market_cap_rank else f"({d.market})"
    sign = "+" if d.change >= 0 else ""
    parts: list[str] = []

    if "thumb" in images:
        parts.append(_img("thumb"))
    if ai.get("summary"):
        parts.append(QUOTE.format("<b>핵심 요약</b><br />" + "<br />".join(f"✔ {escape(x)}" for x in ai["summary"])))
        parts.append(GAP)

    parts.append(H3.format(f"{n} 개요"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>주식: {n}({d.code})</b>",
        f"<b>현재가: {d.price:,}원 ({sign}{d.change:,}원, {sign}{d.change_pct:.2f}%)</b>",
        f"<b>시가총액: {escape(d.market_cap_text)}원{rank}</b>",
        f"<b>투자의견: {escape(ai['opinion'])}</b>",
    ] + _extra_overview(d) + ([f"<b>기준: {_as_of(d)}</b>"] if _as_of(d) else []) + _vs_market(d))))
    if "chart_200" in images:
        parts.append(_img("chart_200"))
    parts.append(P.format(f"<br /><b>{escape(ai['move_label'])}:</b> {escape(ai['move_reason'])}"))
    parts.append(GAP)

    wk = d.extra.get("weekly")
    if wk:
        parts.append(H3.format(f"{n} 이번 주 주가 흐름"))
        parts.append(QUOTE.format("<br />".join([
            f"<b>기간: {wk['start']} ~ {wk['end']}</b>",
            f"<b>주간 등락률: {wk['change_pct']:+.2f}% ({wk['base_close']:,}원 → {wk['close']:,}원)</b>",
            f"<b>주간 고가 / 저가: {wk['high']:,}원 / {wk['low']:,}원</b>",
            f"<b>주간 거래대금: 약 {wk['value_eok']:,.0f}억원</b>",
        ] + ([f"<b>주간 상승률 순위: {wk['rank']}위</b>"] if wk.get("rank") else []))))
        rows = [_tr(["날짜", "종가", "등락률", "거래량"], head=True)]
        for x in wk["days"]:
            dt = f"{x['date'][4:6]}.{x['date'][6:]}"
            color = "#e0352b" if x["pct"] > 0 else "#1f5fd1" if x["pct"] < 0 else "#333"
            rows.append(_tr([dt, f"{x['close']:,}", f'<span style="color:{color};">{x["pct"]:+.2f}%</span>',
                             f"{x['volume']:,}"]))
        parts.append(TABLE.format("".join(rows)))
        parts.append(GAP)

    parts.append(H3.format(f"{n} 주가 향후 전망"))
    if "chart_30" in images:
        parts.append(_img("chart_30"))
    parts.append(P.format("<br />" + escape(ai["outlook"])))
    parts.append(GAP)

    if d.disclosures:
        parts.append(H3.format(f"{n} 최근 공시"))
        rows = [_tr(["날짜", "공시 제목", "제출인"], head=True)]
        for x in d.disclosures[:6]:
            link = f'<a href="{escape(x["url"], quote=True)}">{escape(x["title"])}</a>'
            rows.append(_tr([x["date"], link, escape(x["filer"])]))
        parts.append(TABLE.format("".join(rows)))
        parts.append(GAP)

    if d.deal_trend:
        parts.append(H3.format(f"{n} 투자자별 매매 동향"))
        rows = [_tr(["날짜", "외국인", "기관", "개인", "외국인 보유율"], head=True)]
        for x in d.deal_trend:
            dt = f"{x['date'][4:6]}.{x['date'][6:]}" if len(x["date"]) == 8 else x["date"]
            rows.append(_tr([dt, _signed(x["foreign"]), _signed(x["organ"]), _signed(x["individual"]),
                             escape(x["foreign_ratio"])]))
        parts.append(TABLE.format("".join(rows)))
        parts.append(P.format("단위: 주 (순매수 +, 순매도 -)"))
        if "flow" in images:
            parts.append(_img("flow"))
        parts.append(GAP)

    if d.news:
        parts.append(H3.format(f"{n} 관련 시황 참고 뉴스글"))
        parts.append(GAP)
        for item in d.news[:3]:
            parts.append(BTN.format(escape(item["url"], quote=True), escape(_short(item["title"]))))
            parts.append(GAP)

    if ind:
        ma = ind["ma"]
        parts.append(H3.format(f"{n} 기술적 분석"))
        rows = [_tr(["항목", "값", "참고"], head=True),
                _tr(["이동평균 배열", escape(ind["align"]),
                     f"5일 {_fmt(ma[5])} / 20일 {_fmt(ma[20])} / 60일 {_fmt(ma[60])} / 120일 {_fmt(ma[120])}"]),
                _tr(["RSI(14)", _fmt(ind["rsi"], "{:.1f}"), "70 이상 과열, 30 이하 침체"]),
                _tr(["52주 위치", _fmt(ind["pos52"], "{:.0f}", "%"),
                     f"최고 {_fmt(ind['hi52'])} / 최저 {_fmt(ind['lo52'])} (고점 대비 {_fmt(ind['from_hi'], '{:+.1f}', '%')})"]),
                _tr(["거래량", _fmt(ind["vol_ratio"], "{:.1f}", "배"), "최근 20일 평균 대비"]),
                _tr(["단기 지지 / 저항", f"{_fmt(ind['support'])} / {_fmt(ind['resist'])}", "최근 20거래일 저점 / 고점"]),
                _tr(["기간 수익률", f"5일 {_fmt(ind['ret5'], '{:+.1f}', '%')}",
                     f"20일 {_fmt(ind['ret20'], '{:+.1f}', '%')} / 60일 {_fmt(ind['ret60'], '{:+.1f}', '%')}"])]
        sg = ind.get("surge") or {}
        if sg.get("count"):
            rows.append(_tr(["과거 급등 후 흐름", f"{sg['count']}회",
                             f"최근 1년 +10% 이상 급등 다음 5거래일 평균 {_fmt(sg['avg5'], '{:+.1f}', '%')}, "
                             f"상승 확률 {_fmt(sg['up_ratio'], '{:.0f}', '%')}"]))
        parts.append(TABLE.format("".join(rows)))
        parts.append(GAP)

    if ind and (ai.get("scenario_up") or ai.get("scenario_down")):
        parts.append(H3.format(f"{n} 가격대별 시나리오"))
        rows = [_tr(["구분", "가격", "현재가 대비"], head=True)]
        levels = ([(f"저항 {i + 1}", v) for i, v in enumerate(ind.get("above", []))][::-1]
                  + [("<b>현재가</b>", d.price)]
                  + [(f"지지 {i + 1}", v) for i, v in enumerate(ind.get("below", []))])
        for label, v in levels:
            diff = (v / d.price - 1) * 100 if d.price else 0
            rows.append(_tr([label, f"{v:,}원", "-" if v == d.price else f"{diff:+.1f}%"]))
        parts.append(TABLE.format("".join(rows)))
        if ai.get("scenario_up"):
            parts.append(P.format(f"<br /><b>📈 상승 시나리오:</b> {escape(ai['scenario_up'])}"))
        if ai.get("scenario_down"):
            parts.append(P.format(f"<b>📉 하락 시나리오:</b> {escape(ai['scenario_down'])}"))
        parts.append(GAP)

    cons = d.extra.get("consensus")
    reps = d.extra.get("researches") or []
    if (cons and cons.get("target")) or reps:
        parts.append(H3.format(f"{n} 증권가 컨센서스"))
        if cons and cons.get("target"):
            up = (cons["target"] / d.price - 1) * 100 if d.price else 0
            parts.append(QUOTE.format("<br />".join([
                f"<b>목표주가 평균: {cons['target']:,}원 (현재가 대비 {up:+.1f}%)</b>",
                f"<b>투자의견 평균: {_recomm(cons.get('mean'))}</b>",
                f"<b>기준일: {escape(cons.get('date') or '-')}</b>"])))
        if reps:
            rows = [_tr(["날짜", "증권사", "리포트 제목"], head=True)]
            for r in reps:
                rows.append(_tr([escape(r["date"]), escape(r["broker"]),
                                 f'<a href="{escape(r["url"], quote=True)}">{escape(r["title"])}</a>']))
            parts.append(TABLE.format("".join(rows)))
        parts.append(GAP)

    parts.append(H3.format(f"{n} 인공지능 기반 분석"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>투자의견: {escape(ai['opinion'])}</b>",
        f"<b>인공지능 기반 점수: {ai['score']}점/100점</b>",
    ])))
    if ind.get("scores"):
        rows = [_tr(["추세", "수급", "실적", "밸류에이션", "총점"], head=True),
                _tr([f"{v}/25" for v in ind["scores"].values()] + [f"<b>{ind['total']}/100</b>"])]
        parts.append(TABLE.format("".join(rows)))
    parts.append(P.format(escape(ai["score_reason"])))
    if ai.get("points"):
        parts.append(P.format("<b>투자 포인트</b>"))
        parts.append(_li(ai["points"]))
    if ai.get("risks"):
        parts.append(P.format("<b>리스크 요인</b>"))
        parts.append(_li(ai["risks"]))
    if ai.get("checklist"):
        parts.append(P.format("<b>앞으로 체크할 포인트</b>"))
        parts.append(_li(ai["checklist"]))
    parts.append(GAP)

    ths = d.extra.get("themes") or []
    if ths:
        parts.append(H3.format(f"{n} 관련 테마"))
        reason = max((t.get("reason") or "" for t in ths), key=len)
        if reason:
            parts.append(QUOTE.format(f"<b>테마 편입 사유</b><br />{escape(reason)}"))
        rows = [_tr(["테마", "오늘 테마 등락", "상승 / 하락 종목"], head=True)]
        for t in ths:
            chg = f"{t['change']:+.2f}%" if t.get("change") is not None else "-"
            rows.append(_tr([escape(t["name"]), chg, f"{t['rise']} / {t['fall']} (총 {t['total']})"]))
        parts.append(TABLE.format("".join(rows)))
        seen, top = set(), []
        for x in sorted((x for t in ths for x in t.get("top", []) if x["change_pct"] is not None),
                        key=lambda x: x["change_pct"], reverse=True):
            if x["name"] not in seen:
                seen.add(x["name"])
                top.append(x)
        if top:
            parts.append(P.format("<br /><b>같은 테마 강세 종목</b>"))
            rows = [_tr(["종목", "현재가", "등락률"], head=True)]
            for x in top[:5]:
                rows.append(_tr([escape(x["name"]), escape(x["price"]), f"{x['change_pct']:+.2f}%"]))
            parts.append(TABLE.format("".join(rows)))
        parts.append(GAP)

    parts.append(H3.format(f"{n} 유사 업종"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>업종: {escape(d.industry_name or '-')}</b>",
        f"<b>동일 업종 회사</b>: {escape(', '.join(d.peers) or '-')}",
    ])))
    if d.peer_table:
        rows = [_tr(["종목", "현재가", "등락률"], head=True)]
        rows.append(_tr([f"<b>{n}</b>", f"{d.price:,}", f"{d.change_pct:+.2f}%"]))
        for pr in d.peer_table:
            rows.append(_tr([escape(pr["name"]), escape(pr["price"]), f"{escape(str(pr['change_pct']))}%"]))
        parts.append(TABLE.format("".join(rows)))
    parts.append(GAP)

    if "table_1" in images or "table_2" in images:
        parts.append(H3.format(f"{n} 실적 분석"))
        parts.append(GAP)
        if "table_1" in images:
            parts.append(QUOTE.format("<b>연간 실적</b>"))
            parts.append(_img("table_1"))
            parts.append(GAP)
        if "table_2" in images:
            parts.append(QUOTE.format("<b>분기별 실적</b>"))
            parts.append(_img("table_2"))
            parts.append(GAP)

    if ai.get("faq"):
        parts.append(H3.format(f"{n} 자주 묻는 질문"))
        for f in ai["faq"]:
            parts.append(P.format(f"<b>Q. {escape(f['q'])}</b>"))
            parts.append(P.format(f"A. {escape(f['a'])}"))
        parts.append(GAP)

    if prior:
        parts.append(H3.format(f"{n} 이전 분석 글"))
        parts.append("<ul>" + "".join(
            f'<li><a href="{escape(p_["url"], quote=True)}">{escape(p_["date"])} {n} 분석</a></li>'
            for p_ in prior[-3:][::-1]) + "</ul>")
        parts.append(GAP)

    what = "이번 주 인기 주식" if d.extra.get("weekly") else "오늘의 핫이슈 주식"
    if others:
        label = "이번 주말 함께 본 종목" if d.extra.get("weekly") else "오늘 함께 분석한 종목"
        parts.append(H3.format(label))
        parts.append("<ul>" + "".join(
            f'<li><a href="{escape(o["url"], quote=True)}">{escape(o.get("title") or o["name"] + " 분석")}</a></li>'
            for o in others[::-1]) + "</ul>")
        parts.append(GAP)

    parts.append(P.format(f"<br />{what} <b>{n}</b>에 대한 설명이었습니다."))
    parts.append(GAP)
    parts.append(P.format("<br /><b>매매에 관한 책임은 투자자 본인에게 있습니다.</b>"))
    return "\n".join(parts)


def preview_page(t: str, html: str, image_files: dict) -> str:
    """로컬 미리보기용: 이미지 자리에 로컬 파일을 넣은 완성 HTML."""
    for key, path in image_files.items():
        html = html.replace(_img(key), f'<p><img src="{path.name}" style="max-width:100%"/></p>')
    return (f"<!DOCTYPE html><html lang='ko'><meta charset='utf-8'><title>{escape(t)}</title>"
            "<body style='max-width:860px;margin:30px auto;font-family:sans-serif;line-height:1.7'>"
            f"<h2>{escape(t)}</h2>{html}</body></html>")
