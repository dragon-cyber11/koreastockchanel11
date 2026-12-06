"""Claude API로 상승·하락 이유, 전망, 투자의견, 점수를 만든다."""

from __future__ import annotations

import json
import os

import anthropic

from .naver import StockData

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")

OPINIONS = ["적극 매수", "매수", "중립", "매도", "적극 매도", "판단 보류"]

SCHEMA = {
    "type": "object",
    "properties": {
        "move_label": {"type": "string", "enum": ["상승 이유", "하락 이유", "보합 이유", "상승 후 하락 이유", "하락 후 상승 이유"]},
        "move_reason": {"type": "string"},
        "outlook": {"type": "string"},
        "opinion": {"type": "string", "enum": OPINIONS},
        "score": {"type": "integer"},
        "score_reason": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["move_label", "move_reason", "outlook", "opinion", "score", "score_reason", "tags"],
    "additionalProperties": False,
}

SYSTEM = """너는 한국 주식 블로그 '주식투자 비법노트_Y스탁'의 분석 글을 쓰는 애널리스트다.
아래에 주어진 데이터(시세, 일봉, 실적, 관련 뉴스)만 근거로 쓴다.

- 데이터에 없는 사실(계약 금액, 정책, 수치 등)은 지어내지 않는다. 뉴스로 이유가 확인되지 않으면
  '뚜렷한 공시나 뉴스는 확인되지 않는다'고 솔직하게 쓰고 수급·차트 측면으로 설명한다.
- 관련 뉴스 중 이 종목과 직접 관련 없는 시황 기사는 이유로 쓰지 않는다.
- move_reason: 3~5문장. 오늘(최근 거래일) 주가 움직임의 이유.
- outlook: 4~6문장. 단기(차트·수급)와 중장기(실적) 관점을 나눠 전망. 확정적 표현(무조건, 확실히) 금지.
- opinion: 주어진 선택지 중 하나. 신규 상장 등으로 판단 근거가 부족하면 '판단 보류'.
- score: 0~100 정수. 실적 추세, 밸류에이션, 차트 추세, 재료의 지속성을 종합한 매력도.
- score_reason: 점수 근거 한두 문장.
- tags: 블로그 태그 5~8개 (종목명, 업종, 핵심 재료 키워드).
- 문장은 '~습니다'체로, 블로그 독자가 읽기 쉽게 쓴다."""


def _summarize(d: StockData) -> str:
    rows = d.daily
    closes = [r[4] for r in rows]
    def pct(n):
        if len(closes) > n and closes[-n - 1]:
            return f"{(closes[-1] / closes[-n - 1] - 1) * 100:+.1f}%"
        return "N/A"
    recent = "\n".join(f"{r[0]} 시{r[1]:,} 고{r[2]:,} 저{r[3]:,} 종{r[4]:,} 량{r[5]:,}" for r in rows[-10:])
    hi = max((r[2] for r in rows[-200:]), default=0)
    lo = min((r[3] for r in rows[-200:]), default=0)

    def table(t):
        if not t["columns"]:
            return "(없음)"
        lines = ["항목 | " + " | ".join(t["columns"])]
        lines += [f"{title} | " + " | ".join(v) for title, v in t["rows"]]
        return "\n".join(lines)

    news = "\n".join(f"- [{n['datetime']}] {n['title']} ({n['office']}): {n['body']}" for n in d.news) or "(없음)"
    info = ", ".join(f"{k} {v}" for k, v in d.infos.items())
    return f"""종목: {d.name}({d.code}) / {d.market} / 업종: {d.industry_name or '미상'}
기준 시각: {d.traded_at}
현재가 {d.price:,}원, 전일대비 {d.change:+,}원 ({d.change_pct:+.2f}%)
시가총액 {d.market_cap_text} ({d.market} {d.market_cap_rank or '?'}위), 신규상장: {d.newly_listed}
주요 지표: {info}
수익률: 5일 {pct(5)}, 20일 {pct(20)}, 60일 {pct(60)}, 200일 {pct(200)}
200일 최고 {hi:,} / 최저 {lo:,}
최근 10거래일:
{recent}

[연간 실적]
{table(d.annual)}

[분기 실적]
{table(d.quarter)}

[관련 뉴스]
{news}"""


def analyze(d: StockData) -> dict:
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": _summarize(d)}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude가 분석을 거절함: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude 응답이 max_tokens에서 잘림")
    text = next(b.text for b in resp.content if b.type == "text")
    out = json.loads(text)
    out["score"] = max(0, min(100, int(out["score"])))
    return out


def placeholder(d: StockData) -> dict:
    """API 키 없이 미리보기할 때만 쓰는 자리표시자. 실제 게시에는 쓰지 않는다."""
    return {
        "move_label": "상승 이유" if d.change_pct >= 0 else "하락 이유",
        "move_reason": "(미리보기: ANTHROPIC_API_KEY가 없어 AI 분석 문장을 만들지 않았습니다.)",
        "outlook": "(미리보기: AI 전망 자리)",
        "opinion": "판단 보류",
        "score": 0,
        "score_reason": "(미리보기)",
        "tags": [d.name, d.industry_name or "주식", "급등주", "이슈종목"],
    }
