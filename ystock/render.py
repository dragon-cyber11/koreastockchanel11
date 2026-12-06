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


def title(d: StockData) -> str:
    return f"{d.name}({d.code}) HOT 이슈 종목 분석 및 의견({today()})"


def _img(key: str) -> str:
    return "{{IMG:%s}}" % key


def _short(s: str, n: int = 30) -> str:
    return s if len(s) <= n else s[:n] + "..."


def body(d: StockData, ai: dict, images: set[str]) -> str:
    n = escape(d.name)
    rank = f"({d.market} {d.market_cap_rank}위)" if d.market_cap_rank else f"({d.market})"
    sign = "+" if d.change >= 0 else ""
    parts: list[str] = []

    parts.append(H3.format(f"{n} 개요"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>주식: {n}({d.code})</b>",
        f"<b>현재가: {d.price:,}원 ({sign}{d.change:,}원, {sign}{d.change_pct:.2f}%)</b>",
        f"<b>시가총액: {escape(d.market_cap_text)}원{rank}</b>",
        f"<b>투자의견: {escape(ai['opinion'])}</b>",
    ])))
    if "chart_200" in images:
        parts.append(_img("chart_200"))
    parts.append(P.format(f"<br /><b>{escape(ai['move_label'])}:</b> {escape(ai['move_reason'])}"))
    parts.append(GAP)

    parts.append(H3.format(f"{n} 주가 향후 전망"))
    if "chart_30" in images:
        parts.append(_img("chart_30"))
    parts.append(P.format("<br />" + escape(ai["outlook"])))
    parts.append(GAP)

    if d.news:
        parts.append(H3.format(f"{n} 관련 시황 참고 뉴스글"))
        parts.append(GAP)
        for item in d.news[:3]:
            parts.append(BTN.format(escape(item["url"], quote=True), escape(_short(item["title"]))))
            parts.append(GAP)

    parts.append(H3.format(f"{n} 인공지능 기반 분석"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>투자의견: {escape(ai['opinion'])}</b>",
        f"<b>인공지능 기반 점수: {ai['score']}점/100점</b>",
    ])))
    parts.append(P.format(escape(ai["score_reason"])))
    parts.append(GAP)

    parts.append(H3.format(f"{n} 유사 업종"))
    parts.append(QUOTE.format("<br />".join([
        f"<b>업종: {escape(d.industry_name or '-')}</b>",
        f"<b>동일 업종 회사</b>: {escape(', '.join(d.peers) or '-')}",
    ])))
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

    parts.append(P.format(f"<br />오늘의 핫이슈 주식 <b>{n}</b>에 대한 설명이었습니다."))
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
