"""글 제목. 고정 문구 없이 글마다 다른 방식으로 쓰고, 최근 제목들과 겹치지 않게 고른다.

분석이 끝난 뒤 그 내용만 보고 제목 후보를 따로 받는다. 후보는 코드로 다시 거른다
(이름 포함, 길이, 과장 표현, 본문에 없는 숫자, 최근 제목과의 비슷함).
"""

from __future__ import annotations

import random
import re
from difflib import SequenceMatcher

from . import ai

RECENT = 20      # 이만큼의 최근 제목과 비교
ALIKE = 0.5      # 이보다 비슷하면 다른 후보를 찾는다
SKIP_STYLES = 5  # 최근 이만큼의 글에서 쓴 방식은 쉰다

# (이름, 설명, 예시). 예시는 말투를 보여주기 위한 것으로 가상의 이름을 쓴다.
STYLES = {
    "stock": [
        ("이유", "왜 움직였는지 묻거나 바로 답한다", "한빛소재 주가, 오늘 왜 갑자기 올랐을까"),
        ("재료", "움직임을 만든 소식이나 사건을 앞에 놓는다", "공급계약 소식에 뛴 한빛소재, 규모는 얼마나 될까"),
        ("가격", "눈여겨볼 가격대를 이야기한다", "한빛소재 2만원 위에서 버틸 수 있을까"),
        ("수급", "누가 사고 누가 팔았는지로 푼다", "외국인이 사흘째 담은 한빛소재"),
        ("실적", "실적과 주가를 견준다", "한빛소재, 이익은 늘었는데 주가는 왜 제자리일까"),
        ("숫자", "가장 인상적인 숫자 하나를 앞세운다", "한 달에 40% 오른 한빛소재, 지금 부담스러운 자리일까"),
        ("비교", "같은 테마나 시장과 견준다", "소재주 쉬는 날 혼자 오른 한빛소재"),
        ("대조", "좋은 점과 걸리는 점을 한 문장에 담는다", "한빛소재 차트는 좋은데 PER이 걸린다"),
        ("담담", "본 것을 담담하게 한 문장으로 적는다", "한빛소재 급등한 날, 거래량을 들여다봤다"),
    ],
    "theme": [
        ("뜻", "이 테마가 무엇인지 궁금해하는 사람에게 말하듯", "양자암호가 뭐길래 관련주가 들썩일까"),
        ("대장주", "흐름을 이끈 종목을 앞에 놓는다", "한빛소재가 끌고 간 양자암호 관련주, 나머지는?"),
        ("이유", "왜 올랐는지 묻거나 답한다", "양자암호 관련주, 이번엔 왜 움직였나"),
        ("숫자", "가장 인상적인 숫자 하나를 앞세운다", "양자암호 관련주 12개 중 11개가 올랐다"),
        ("의심", "오른 것 뒤에 걸리는 점을 짚는다", "양자암호 테마, 오른 건 두 종목뿐이었다"),
        ("목록", "관련주를 찾는 사람에게 답하듯", "양자암호 관련주 어떤 종목이 있을까, 하는 일까지 정리"),
        ("연휴", "연휴 뒤에 볼 것을 이야기한다", "연휴 끝나면 양자암호 관련주에서 볼 것"),
        ("비교", "시장이나 다른 기간과 견준다", "코스닥은 빠졌는데 양자암호 관련주는 올랐다"),
        ("담담", "본 것을 담담하게 한 문장으로 적는다", "양자암호 관련주 최근 5일 흐름을 들여다봤다"),
    ],
    "market": [
        ("대조", "지수와 체감이 다른 점을 짚는다", "3월 4일 코스피는 올랐는데 내린 종목이 더 많았다"),
        ("수급", "누가 사고 팔았는지로 푼다", "기관이 받친 코스피, 외국인은 팔았다 (3월 4일)"),
        ("주도", "그날 움직인 업종이나 테마를 앞에 놓는다", "반도체 쉬고 조선 달린 3월 4일 증시"),
        ("이유", "왜 움직였는지 묻거나 답한다", "3월 4일 코스닥은 왜 혼자 빠졌을까"),
        ("숫자", "가장 인상적인 숫자 하나를 앞세운다", "외국인 1조 매도, 3월 4일 코스피 마감"),
        ("내일", "다음 거래일에 볼 것과 잇는다", "3월 4일 증시 마감, 내일은 환율부터"),
    ],
}
STYLES["weekly"] = STYLES["stock"]

NOTE = {
    "stock": "오늘(최근 거래일) 움직임을 다룬 종목 글이다. 종목명은 주어진 그대로 넣고 종목코드와 날짜는 넣지 않는다.",
    "weekly": "이번 주 전체 흐름을 다룬 종목 글이다. '오늘'이 아니라 '이번 주' 이야기로 쓴다. 종목명은 주어진 그대로 "
              "넣고 종목코드와 날짜는 넣지 않는다.",
    "theme": "장이 쉬는 날 올리는 테마 글이다. '오늘 올랐다'고 쓰지 않는다. 테마 이름을 넣고(괄호 속 말은 빼도 된다), "
             "검색하는 사람을 위해 되도록 '관련주'라는 말을 함께 쓴다. "
             "단 테마 이름이 '주'로 끝나면(예: 건설 대표주) '관련주'를 덧붙이지 않는다. 날짜는 넣지 않는다.",
    "market": "그날 장이 끝난 뒤의 시황 글이다. '코스피', '코스닥', '증시' 중 하나와 주어진 날짜(N월 N일)를 넣는다.",
}

SCHEMA = {"type": "object",
          "properties": {"titles": {"type": "array", "items": {"type": "string"}}},
          "required": ["titles"], "additionalProperties": False}

SYSTEM = """너는 개인이 운영하는 한국 주식 블로그의 글 제목을 짓는다. 사람이 그날그날 직접 붙인 것처럼 자연스러워야 한다.

- 제목 후보 4개. 각각 16~38자의 한 문장이나 한 구절. 가장 자연스럽고 글 내용을 잘 담은 것부터 순서대로 준다.
- 주어진 '이번 제목 방식'을 따르되 예시의 문장을 베끼지 않는다. 후보끼리도 문장 구조와 끝맺음이 서로 달라야 한다.
- '최근 제목들'과 시작하는 방식, 문장 구조, 끝맺음, 자주 나온 낱말이 겹치지 않게 한다.
- 처음 보는 사람이 한 번에 알아듣는 쉬운 말로 쓴다. 등락률을 쓸 때는 기간이 헷갈리지 않게 한다.
- 이 글에만 맞는 구체적인 내용(소식, 종목명, 가격, 수급)을 하나 담는다. 아무 종목에나 붙일 수 있는 제목은 쓰지 않는다.
- 주어진 내용에 있는 사실과 숫자만 쓴다. 이유가 확인되지 않은 글이면 이유를 아는 것처럼 쓰지 않는다.
- 틀에 박힌 말을 쓰지 않는다: 분석 및 전망, 분석 및 의견, 총정리, 완벽 정리, 집중 분석, 점검, 동반 상승, 강세 점검, 핫이슈, 주목.
- 낚시성 표현, 매수·매도 권유, 느낌표, 이모지, 대괄호, 해시태그, 줄표(-)로 덧붙인 꼬리말을 쓰지 않는다."""

BANNED = re.compile(r"분석 및|총정리|완벽|집중 분석|점검|핫이슈|HOT|무조건|확실|대박|추천|매수하|매도하|사야|팔아야|긴급|충격|"
                    r"역대급|[!#\[\]{}|<>★☆]|\s[-–—]\s|\d{4}-\d{2}-\d{2}")
_U = "조|천억|백억|억|천만|백만|만|천"
_N = r"\d[\d,]*(?:\.\d+)?"
_NUM = re.compile(rf"({_N})\s*({_U})?(?:\s*({_N})\s*({_U})|\s*({_N})(?=\s*(?:원|주)))?\s*(분기|월|일|가지|곳)?")
_UNIT = {"조": 1e12, "천억": 1e11, "백억": 1e10, "천만": 1e7, "백만": 1e6, "억": 1e8, "만": 1e4, "천": 1e3, None: 1.0}


def _step(num: str, unit: str | None) -> float:
    """숫자가 말하는 가장 작은 자리. '8.3' → 0.1, '5200억' → 100억."""
    whole, _, frac = num.replace(",", "").partition(".")
    if frac:
        return _UNIT[unit] / 10 ** len(frac)
    zeros = len(whole) - len(whole.rstrip("0")) if len(whole) >= 4 else 0
    return _UNIT[unit] * 10 ** max(0, min(zeros, len(whole) - 2))


def _numbers(text: str) -> list[tuple[float, float, str | None]]:
    """(값, 가장 작은 자리, 뒤에 붙은 말). '18만3900원' → 183900, '1조 6천억' → 1.6조."""
    out = []
    for m in _NUM.finditer(text):
        n1, u1, n2, u2, n3, tail = m.groups()
        v, step, low = float(n1.replace(",", "")) * _UNIT[u1], _step(n1, u1), n2 or n3
        if low:
            w = float(low.replace(",", "")) * _UNIT[u2]
            if u1 and w < _UNIT[u1]:
                v, step = v + w, _step(low, u2)
            else:  # '5일 20만주'처럼 따로인 숫자
                out.append((w, _step(low, u2), tail))
                tail = None
        out.append((v, step, tail))
    return out


def grounded(title: str, facts: str) -> bool:
    """제목의 숫자가 본문에 있는지. 8.3% → '8%대', 358,000원 → '35만원' 같은 어림은 허용한다."""
    have = [v for v, _, _ in _numbers(facts)]
    # '1,440억 358,000원'처럼 나란한 숫자가 하나로 읽혔을 수 있어 따로 읽은 값도 더한다
    have += [float(n.replace(",", "")) * _UNIT[u or None] for n, u in re.findall(rf"({_N})\s*({_U})?", facts)]
    over = bool(re.search(r"(조|억|만)\s*(원|주)?\s*(넘|이상|대)", title))
    for v, step, tail in _numbers(title):
        if tail and v <= 31:
            continue
        # 큰 금액·수량은 어림이 15% 넘게 벗어나면 안 된다 (1.6조를 '2조'라고 쓰는 일 방지)
        if not any(abs(f(s / step) * step - v) < step * 1e-6 and (step < 1e4 or abs(s - v) <= 0.15 * s or over and s > v)
                   for s in have for f in (round, int)):
            return False
    return True


def _core(title: str, name: str) -> str:
    """비교용: 이름·숫자·기호를 뺀 뼈대."""
    t = title.replace(name, "").replace(_short(name), "")
    return re.sub(r"[\d\s.,%·()?'\"“”‘’]+", " ", t).strip()


def _short(name: str) -> str:
    return re.sub(r"\(.*?\)", "", name).strip() or name


def likeness(title: str, name: str, recent: list[tuple[str, str]]) -> float:
    """최근 제목 중 가장 비슷한 것과의 비슷함 (0~1). 끝맺음이 같으면 더한다."""
    mine, worst = _core(title, name), 0.0
    for old, old_name in recent:
        other = _core(old, old_name)
        r = SequenceMatcher(None, mine, other).ratio()
        if mine[-4:] and mine[-4:] == other[-4:]:
            r += 0.2
        worst = max(worst, r)
    return worst


def problem(title: str, kind: str, name: str, facts: str) -> str:
    """제목을 못 쓰는 이유. 문제없으면 빈 문자열."""
    if not 10 <= len(title) <= 46:
        return "길이"
    if BANNED.search(title):
        return "금지 표현"
    if kind == "market":
        if not re.search(r"코스피|코스닥|증시", title) or name not in title:
            return "시장·날짜 없음"
    elif name not in title and _short(name) not in title:
        return "이름 없음"
    if kind in ("weekly", "theme") and "오늘" in title:
        return "'오늘' 표현"
    if not grounded(title, facts):
        return "본문에 없는 숫자"
    return ""


def _fallback(kind: str, name: str, keyword: str) -> list[str]:
    """AI 후보를 하나도 못 쓸 때."""
    n, k = _short(name), keyword
    if kind == "market":
        return [f"{name} 증시, {k}", f"{k}, {name} 코스피와 코스닥"] if k else [f"{name} 코스피와 코스닥은 어떻게 끝났나"]
    if kind == "theme":
        base = [f"{n} 관련주 최근 흐름과 종목별 차이", f"{n} 관련주에는 어떤 종목이 있을까", f"{n} 테마, 최근 5거래일을 돌아보면"]
        return ([f"{n} 관련주, {k}"] if k else []) + base
    when = "이번 주" if kind == "weekly" else "최근"
    return ([f"{n}, {k}", f"{k}, {n} 주가 흐름"] if k else []) + [f"{n} {when} 주가 흐름과 실적 같이 보기",
                                                             f"{n} 주가, {when} 무슨 일이 있었나"]


def pick_style(kind: str, state: list[dict]) -> tuple[str, str, str]:
    used = [s.get("title_style") for s in state[-SKIP_STYLES:]]
    pool = [s for s in STYLES[kind] if s[0] not in used] or STYLES[kind]
    return random.choice(pool)


def make(kind: str, name: str, facts: str, state: list[dict], keyword: str = "", use_ai: bool = True) -> tuple[str, str]:
    """(제목, 쓴 방식). kind: stock | weekly | theme | market. market 의 name 은 'N월 N일'."""
    recent = [(s["title"], s.get("name", "").removesuffix(" 테마")) for s in state if s.get("title")][-RECENT:]
    style = pick_style(kind, state)
    found: list[str] = []
    if use_ai:
        text = (f"[글 종류] {NOTE[kind]}\n[{'날짜' if kind == 'market' else '이름'}] {name}\n"
                f"[이번 제목 방식] {style[0]}: {style[1]} (예: {style[2]})\n\n[글 내용]\n{facts}\n\n[최근 제목들]\n"
                + ("\n".join(f"- {t}" for t, _ in reversed(recent)) or "(없음)"))
        try:
            for t in ai.run_json(SYSTEM, SCHEMA, text).get("titles", []):
                t = re.sub(r"\s+", " ", str(t)).strip().strip("\"'").rstrip(".")
                why = problem(t, kind, name, facts)
                print(f"[제목 후보] {t}" + (f"  ← 제외: {why}" if why else ""), flush=True)
                if not why:
                    found.append(t)
        except Exception as e:  # noqa: BLE001 - 제목 때문에 글을 못 올리는 일은 없게
            print(f"[제목] AI 후보를 받지 못함: {type(e).__name__}: {str(e)[:120]}", flush=True)
    # 같은 제목이 두 번 나가면 발행 확인(RSS 제목 대조)도 헷갈리므로 전체 기록과 비교한다
    used, spare = {s.get("title") for s in state}, _fallback(kind, name, keyword)
    pool = [t for t in found if t not in used] or [t for t in spare if t not in used] or spare
    # 앞선 후보일수록 자연스럽다. 최근 제목과 충분히 다르면 그대로 쓰고, 다 비슷하면 가장 덜 비슷한 것
    best = next((t for t in pool if likeness(t, name, recent) < ALIKE), None) \
        or min(pool, key=lambda t: likeness(t, name, recent))
    print(f"[제목] ({style[0]}) {best}", flush=True)
    return best, style[0]
