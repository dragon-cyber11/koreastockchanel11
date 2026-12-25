"""Claude로 상승·하락 이유, 전망, 투자의견, 점수를 만든다.

두 가지 방식 중 있는 것을 쓴다.
  1) CLAUDE_CODE_OAUTH_TOKEN : Claude 구독 계정 토큰 (`claude setup-token`).
     Claude Code CLI(`claude -p`)를 도구 없이 한 번 호출한다. 구독 사용량에서 차감.
  2) ANTHROPIC_API_KEY       : Claude API 키 (별도 결제).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from difflib import SequenceMatcher

from .naver import StockData

# 구독 방식(CLI)은 별칭, API 방식은 정식 모델 ID
CLI_MODEL = os.environ.get("CLAUDE_MODEL", "sonnet")
API_MODEL = os.environ.get("CLAUDE_API_MODEL", "claude-sonnet-5-5")

# 글 안에 넣는 뉴스 설명 (종목·테마·시황 글 공통)
NEWS_FIELD = {"type": "array", "items": {
    "type": "object",
    "properties": {"no": {"type": "integer"}, "note": {"type": "string"}},
    "required": ["no", "note"], "additionalProperties": False}}
NEWS_RULE = """- news: 번호가 붙은 뉴스 중 이 글과 관련 있는 것 2~4개를 중요한 순서로 골라 no(번호)와 note 를 쓴다.
  note 는 2~3문장(80~170자). 먼저 무슨 소식인지 자기 말로 풀어 쓰고, 이어서 주가·수급·실적 같은 주어진 숫자와 어떻게
  이어지는지, 또는 무엇을 더 확인해야 하는지 쓴다. 기사 문장을 그대로 옮기지 않는다. 뉴스 글은 앞부분만 주어지므로
  적혀 있지 않은 내용을 짐작해 채우지 않는다. '이번 자료로는', '주어진 데이터' 같은 작업용 말도 쓰지 않는다.
  봉사활동·시상식처럼 주가와 관계없는 소식이나 광고성 기사는 고르지 않는다."""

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
        "title_keyword": {"type": "string"},
        "summary": {"type": "array", "items": {"type": "string"}},
        "points": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "scenario_up": {"type": "string"},
        "scenario_down": {"type": "string"},
        "checklist": {"type": "array", "items": {"type": "string"}},
        "faq": {"type": "array", "items": {
            "type": "object",
            "properties": {"q": {"type": "string"}, "a": {"type": "string"}},
            "required": ["q", "a"], "additionalProperties": False}},
        "news": NEWS_FIELD,
    },
    "required": ["news", "move_label", "move_reason", "outlook", "opinion", "score", "score_reason", "tags",
                 "title_keyword", "summary", "points", "risks", "scenario_up", "scenario_down",
                 "checklist", "faq"],
    "additionalProperties": False,
}

SYSTEM = """너는 한국 주식 블로그 '주식투자 비법노트_Y스탁'의 분석 글을 쓰는 애널리스트다.
아래에 주어진 데이터(시세, 일봉, 실적, 관련 뉴스)만 근거로 쓴다.

- 데이터에 없는 사실(계약 금액, 정책, 수치 등)은 지어내지 않는다. 뉴스로 이유가 확인되지 않으면
  '뚜렷한 공시나 뉴스는 확인되지 않는다'고 솔직하게 쓰고 수급·차트 측면으로 설명한다.
- 이유의 근거 우선순위: 공시 > 종목 관련 뉴스 > 수급(외국인·기관) > 차트. '시장 시황 뉴스'는
  시장 분위기 설명에만 쓰고 종목 개별 이유로 쓰지 않는다.
- 장 상태가 OPEN이면 장중 데이터다. '마감했다'고 쓰지 말고 '현재 ~% 오르고 있다'처럼 쓴다.
- title_keyword: 블로그 제목에 붙일 핵심 키워드 한 구절(15자 이내, 예: '초전도체 소식에 상한가').
  '점검', '동반 상승', '분석' 같은 틀에 박힌 말은 쓰지 않는다.
- move_reason: 3~5문장. 오늘(최근 거래일) 주가 움직임의 이유.
- outlook: 4~6문장. 단기(차트·수급)와 중장기(실적) 관점을 나눠 전망. 확정적 표현(무조건, 확실히) 금지.
- opinion: 주어진 선택지 중 하나. '코드 계산 점수' 총점과 어긋나지 않게 고른다
  (대략 70 이상 매수 쪽, 40~69 중립, 40 미만 매도 쪽. 재료·과열 정도로 한 단계 조정 가능).
  신규 상장 등으로 판단 근거가 부족하면 '판단 보류'.
- score: '코드 계산 점수'의 총점을 그대로 쓴다.
- score_reason: 항목별 점수(추세·수급·실적·밸류에이션) 중 높고 낮은 항목을 짚어 두세 문장.
- summary: 글 맨 위 '핵심 요약' 3줄. 각 줄 40자 안팎, 숫자 포함.
- points: 투자 포인트 2~3개, risks: 리스크 2~3개. 각 한 문장, 데이터 근거 포함.
- scenario_up / scenario_down: 주어진 위·아래 가격대 숫자를 써서 '~원을 넘어 안착하면 ~원까지
  열려 있다', '~원을 이탈하면 ~원까지 밀릴 수 있다'처럼 조건부 시나리오 2문장씩. 매수·매도 지시 금지.
  과거 급등 후 5거래일 통계가 있으면 한쪽에 근거로 활용.
- checklist: 앞으로 확인할 것 3개 (예: 다음 분기 실적, 공시된 계약 진행, 외국인 수급 지속 여부).
  데이터에 근거한 구체적인 항목으로.
- 증권가 컨센서스(목표주가)가 있으면 현재가와 비교해 outlook에 한 번 언급한다. 오래된 값이면 그렇다고 쓴다.
- 소속 테마가 함께 오르면 테마 순환매·동반 상승인지, 테마는 조용한데 혼자 오르면 개별 재료인지 구분해
  move_reason에 반영한다. 편입 사유는 회사 사업 설명으로 활용한다.
- [주간 인기 종목 글]이면 오늘 하루가 아니라 이번 주 전체 흐름을 중심으로 쓴다. move_label은 주간 등락
  기준으로 고르고, move_reason은 '이번 주 ~% 올랐습니다'처럼 주간 이유를, outlook은 '다음 주' 관점으로,
  title_keyword와 summary도 주간 기준으로 쓴다.
- 시장 지수 등락과 비교해 종목 고유 움직임인지 시장 영향인지 move_reason에 반영한다.
- faq: 검색하는 사람이 궁금해할 질문 3개와 답(2~3문장). 예: 'OO 주가 왜 올랐나요?',
  'OO 앞으로 전망은?', 'OO 관련주는?'. 답은 본문 내용과 일치해야 하고 매수 권유처럼 쓰지 않는다.
- tags: 블로그 태그 5~8개 (종목명, 업종, 핵심 재료 키워드).
- 문장은 '~습니다'체로, 블로그 독자가 읽기 쉽게 쓴다.
""" + NEWS_RULE


def _summarize(d: StockData) -> str:
    from .indicators import compute, describe
    ind_text = describe(d.extra.get("indicators") or compute(d))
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

    news = "\n".join(f"[{i}] ({n['datetime']}) {n['title']} ({n['office']}): {n['body']}"
                     for i, n in enumerate(d.news, 1)) or "(없음)"
    mnews = "\n".join(f"- [{n['datetime']}] {n['title']}" for n in d.extra.get("market_news", [])) or "(없음)"
    disc = "\n".join(f"- {x['date']} {x['title']} (제출: {x['filer']})" for x in d.disclosures) or "(없음 또는 미조회)"
    deal = "\n".join(f"- {x['date']} 외국인 {x['foreign']:+,}주, 기관 {x['organ']:+,}주, 개인 {x['individual']:+,}주 "
                     f"(외국인 보유율 {x['foreign_ratio']})" for x in d.deal_trend) or "(없음)"
    info = ", ".join(f"{k} {v}" for k, v in d.infos.items())
    c = d.extra.get("consensus")
    cons = (f"목표주가 평균 {c['target']:,}원 (현재가 대비 {(c['target'] / d.price - 1) * 100:+.1f}%), "
            f"투자의견 평균 {c['mean']}/5, 기준일 {c['date']}") if c and c.get("target") and d.price else "(없음)"
    reps = "\n".join(f"- {r['date']} {r['broker']}: {r['title']}" for r in d.extra.get("researches", [])) or "(없음)"
    th = "\n".join(
        f"- {t['name']}: 테마 {t['change']:+.2f}% (상승 {t['rise']}/하락 {t['fall']}), 편입 사유: {t['reason'] or '-'}, "
        f"테마 상위: " + ", ".join(f"{x['name']} {x['change_pct']:+.2f}%" for x in t['top'][:3] if x['change_pct'] is not None)
        for t in d.extra.get("themes", []) if t.get("change") is not None) or "(없음)"
    wk = d.extra.get("weekly")
    weekly_txt = ""
    if wk:
        days = ", ".join(f"{x['date'][4:]} {x['pct']:+.1f}%" for x in wk["days"])
        weekly_txt = (f"\n[주간 인기 종목 글] 주말에 쓰는 '이번 주' 정리 글이다. 장은 닫혀 있다.\n"
                      f"이번 주({wk['start']}~{wk['end']}) 등락률 {wk['change_pct']:+.2f}%, 고가 {wk['high']:,} 저가 {wk['low']:,}, "
                      f"주간 거래대금 약 {wk['value_eok']:,.0f}억원, 주간 상승률 순위 {wk.get('rank', '?')}위\n"
                      f"일별: {days}\n")
    ix = d.extra.get("index")
    idx = f"{ix['name']} {ix['close']} ({ix['change_pct']:+.2f}%)" if ix and ix.get("change_pct") is not None else "(미조회)"
    return f"""종목: {d.name}({d.code}) / {d.market} / 업종: {d.industry_name or '미상'}
기준 시각: {d.traded_at} / 장 상태: {d.market_status}
현재가 {d.price:,}원, 전일대비 {d.change:+,}원 ({d.change_pct:+.2f}%)
시가총액 {d.market_cap_text} ({d.market} {d.market_cap_rank or '?'}위), 신규상장: {d.newly_listed}
주요 지표: {info}
수익률: 5일 {pct(5)}, 20일 {pct(20)}, 60일 {pct(60)}, 200일 {pct(200)}
200일 최고 {hi:,} / 최저 {lo:,}
최근 10거래일:
{recent}

시장 지수: {idx}{weekly_txt}

[소속 테마 (네이버 증권)]
{th}

[증권가 컨센서스]
{cons}
[최근 증권사 리포트]
{reps}

[연간 실적]
{table(d.annual)}

[분기 실적]
{table(d.quarter)}

[기술적 지표·코드 계산 점수]
{ind_text}

[최근 2주 공시 (DART)]
{disc}

[투자자별 순매수 (최근 거래일부터)]
{deal}

[종목 관련 뉴스]
{news}

[시장 시황 뉴스 (참고용)]
{mnews}"""


def available() -> bool:
    return bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY"))


def news_notes(out: dict, items: list[dict], key: str = "body") -> list[dict]:
    """AI 가 고른 뉴스에 설명(note)을 붙여 돌려준다. 기사 문장을 그대로 옮긴 설명은 버린다."""
    picked, used = [], set()
    for x in out.get("news") or []:
        i, note = x.get("no", 0) - 1, re.sub(r"\s+", " ", str(x.get("note", ""))).strip()
        if not (0 <= i < len(items)) or i in used or len(note) < 20:
            continue
        src = re.sub(r"\s+", " ", items[i].get(key) or "")
        if SequenceMatcher(None, note, src, autojunk=False).find_longest_match().size >= 30:
            print(f"[뉴스] {i + 1}번 설명이 기사 문장과 같아 뺌", flush=True)
            continue
        used.add(i)
        picked.append({**items[i], "note": note})
    return picked[:4]


def _clean(out: dict) -> dict:
    out["score"] = max(0, min(100, int(out["score"])))
    if out.get("opinion") not in OPINIONS:
        out["opinion"] = "판단 보류"
    for k in ("move_reason", "outlook", "score_reason"):
        if not str(out.get(k, "")).strip():
            raise RuntimeError(f"AI 결과에 {k} 가 비어 있음")
    out["tags"] = [t.strip() for t in out.get("tags", []) if t.strip()][:10]
    out["title_keyword"] = str(out.get("title_keyword", "")).strip()[:25]
    for k in ("summary", "points", "risks"):
        out[k] = [str(x).strip() for x in out.get(k, []) if str(x).strip()][:4]
    out["checklist"] = [str(x).strip() for x in out.get("checklist", []) if str(x).strip()][:4]
    out["faq"] = [f for f in out.get("faq", []) if f.get("q") and f.get("a")][:4]
    return out


def analyze(d: StockData) -> dict:
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return _analyze_cli(d)
    return _analyze_api(d)


def run_json(system: str, schema: dict, text: str) -> dict:
    """구독 토큰(CLI) 또는 API 키로 Claude를 한 번 불러 schema 에 맞는 JSON 을 받는다."""
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return _cli_json(system, schema, text)
    return _api_json(system, schema, text)


def _cli_json(system: str, schema: dict, text: str) -> dict:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude CLI가 없습니다 (npm i -g @anthropic-ai/claude-code)")
    cmd = [
        exe, "-p", "아래 데이터로 분석 결과를 작성해.",
        "--model", CLI_MODEL,
        "--tools", "",
        "--system-prompt", system,
        "--json-schema", json.dumps(schema, ensure_ascii=False),
        "--output-format", "json",
        "--no-session-persistence",
        "--strict-mcp-config",
    ]
    last = ""
    for _ in range(2):
        p = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=300)
        last = (p.stdout or p.stderr)[-500:]
        try:
            res = json.loads(p.stdout)
        except json.JSONDecodeError:
            continue
        if res.get("is_error"):
            # 구독 사용량 한도 등. 다시 시도해도 같으므로 바로 중단
            raise RuntimeError(f"Claude Code 오류: {res.get('result') or res.get('subtype')}")
        out = res.get("structured_output")
        if out is None and res.get("result"):
            try:
                out = json.loads(res["result"])
            except json.JSONDecodeError:
                out = None
        if isinstance(out, dict):
            return out
    raise RuntimeError(f"Claude Code 응답을 해석하지 못함: {last}")


def _api_json(system: str, schema: dict, text: str) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=API_MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": text}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Claude가 분석을 거절함: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude 응답이 max_tokens에서 잘림")
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def _analyze_cli(d: StockData) -> dict:
    out = _cli_json(SYSTEM, SCHEMA, _summarize(d))
    return {**_clean(out), "news": news_notes(out, d.news)}


def _analyze_api(d: StockData) -> dict:
    out = _api_json(SYSTEM, SCHEMA, _summarize(d))
    return {**_clean(out), "news": news_notes(out, d.news)}


def placeholder(d: StockData) -> dict:
    """API 키 없이 미리보기할 때만 쓰는 자리표시자. 실제 게시에는 쓰지 않는다."""
    return {
        "move_label": "상승 이유" if d.change_pct >= 0 else "하락 이유",
        "move_reason": "(미리보기: Claude 토큰이 없어 AI 분석 문장을 만들지 않았습니다.)",
        "outlook": "(미리보기: AI 전망 자리)",
        "opinion": "판단 보류",
        "score": 0,
        "score_reason": "(미리보기)",
        "tags": [d.name, d.industry_name or "주식", "급등주", "이슈종목"],
        "title_keyword": "",
        "summary": ["(미리보기) 핵심 요약 자리"], "points": ["(미리보기)"], "risks": ["(미리보기)"],
        "scenario_up": "(미리보기)", "scenario_down": "(미리보기)", "checklist": ["(미리보기)"],
        "faq": [{"q": "(미리보기) 질문", "a": "(미리보기) 답"}],
    }
