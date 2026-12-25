"""차트·수급·실적·밸류에이션 지표와 항목별 점수를 코드로 계산한다.

점수는 AI 감이 아니라 같은 기준으로 매겨야 글마다 일관되므로 여기서 정한다.
  추세 25 + 수급 25 + 실적 25 + 밸류에이션 25 = 100
"""

from __future__ import annotations

import re

from .naver import StockData


def _num(s) -> float | None:
    if s is None:
        return None
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(s))
    return float(m.group(0).replace(",", "")) if m else None


def _ma(vals: list[float], n: int) -> float | None:
    return sum(vals[-n:]) / n if len(vals) >= n else None


def _rsi(closes: list[float], n: int = 14) -> float | None:
    if len(closes) <= n:
        return None
    gains, losses = [], []
    for a, b in zip(closes[:-1], closes[1:]):
        gains.append(max(b - a, 0))
        losses.append(max(a - b, 0))
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):  # Wilder 평활
        ag = (ag * (n - 1) + g) / n
        al = (al * (n - 1) + l) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def _row(table: dict, title: str) -> list[float | None]:
    """실적표에서 실제치(컨센서스 제외) 값만 시간순으로."""
    cols = table.get("columns", [])
    for t, vals in table.get("rows", []):
        if t == title:
            return [_num(v) if v not in ("-", "") else None
                    for c, v in zip(cols, vals) if "(E)" not in c]
    return []


def volume_profile(rows, bins: int = 28) -> tuple[list[tuple[float, float, float]], tuple[float, float]] | None:
    """매물대: 가격 구간별 거래량. 하루 거래량을 그날 저가~고가에 고르게 나눈다. (구간들, 최대 구간)"""
    if not rows:
        return None
    lo, hi = min(r[3] for r in rows), max(r[2] for r in rows)
    if hi <= lo:
        return None
    step = (hi - lo) / bins
    acc = [0.0] * bins
    for _, _o, h, l, _c, v in rows:
        a, b = min(bins - 1, int((l - lo) / step)), min(bins - 1, int((h - lo) / step))
        for k in range(a, b + 1):
            acc[k] += v / (b - a + 1)
    out = [(lo + k * step, lo + (k + 1) * step, v) for k, v in enumerate(acc)]
    top = max(out, key=lambda x: x[2])
    return out, (top[0], top[1])


def compute(d: StockData) -> dict:
    rows = d.daily
    closes = [float(r[4]) for r in rows]
    highs = [float(r[2]) for r in rows]
    lows = [float(r[3]) for r in rows]
    vols = [float(r[5]) for r in rows]
    price = float(d.price or (closes[-1] if closes else 0))

    ma = {n: _ma(closes, n) for n in (5, 20, 60, 120)}
    vals = [ma[n] for n in (5, 20, 60, 120)]
    if all(v is not None for v in vals):
        if vals[0] > vals[1] > vals[2] > vals[3]:
            align = "정배열"
        elif vals[0] < vals[1] < vals[2] < vals[3]:
            align = "역배열"
        else:
            align = "혼조"
    else:
        align = "데이터 부족"

    rsi = _rsi(closes)
    hi52 = _num(d.infos.get("52주 최고")) or (max(highs[-250:]) if highs else None)
    lo52 = _num(d.infos.get("52주 최저")) or (min(lows[-250:]) if lows else None)
    pos52 = ((price - lo52) / (hi52 - lo52) * 100) if hi52 and lo52 and hi52 > lo52 else None
    from_hi = ((price / hi52 - 1) * 100) if hi52 else None
    vol_avg20 = _ma(vols[:-1], 20) if len(vols) > 20 else None
    vol_ratio = (vols[-1] / vol_avg20) if vol_avg20 else None
    support = min(lows[-21:-1]) if len(lows) > 21 else None
    resist = max(highs[-21:-1]) if len(highs) > 21 else None

    def ret(n):
        return (closes[-1] / closes[-n - 1] - 1) * 100 if len(closes) > n and closes[-n - 1] else None

    # ---- 점수 ----
    # 추세 (25): 이평 배열 + 현재가가 20·60일선 위인지 + RSI 과열 감점
    trend = {"정배열": 12, "혼조": 7, "역배열": 2}.get(align, 6)
    trend += 5 if ma[20] and price > ma[20] else 0
    trend += 5 if ma[60] and price > ma[60] else 0
    if rsi is not None:
        trend += 3 if 40 <= rsi <= 70 else (0 if rsi > 80 else 1)

    # 수급 (25): 최근 5일 외국인·기관 순매수 + 거래량 증가
    f5 = sum(x["foreign"] for x in d.deal_trend)
    o5 = sum(x["organ"] for x in d.deal_trend)
    supply = 5
    supply += 8 if f5 > 0 else 0
    supply += 7 if o5 > 0 else 0
    if vol_ratio is not None:
        supply += 5 if vol_ratio >= 2 else (3 if vol_ratio >= 1.2 else 0)

    # 실적 (25): 영업이익 흑자·증가, 매출 증가, 최근 분기 흑자
    op = [v for v in _row(d.annual, "영업이익") if v is not None]
    sales = [v for v in _row(d.annual, "매출액") if v is not None]
    q_op = [v for v in _row(d.quarter, "영업이익") if v is not None]
    earn = 0
    if op:
        earn += 8 if op[-1] > 0 else 0
        if len(op) >= 2:
            earn += 7 if op[-1] > op[-2] else (2 if op[-1] > 0 else 0)
    if len(sales) >= 2:
        earn += 5 if sales[-1] > sales[-2] else 1
    if q_op:
        earn += 5 if q_op[-1] > 0 else 0
    if not op and not sales:
        earn = 8  # 신규 상장 등 실적 데이터 없음: 중간보다 낮게

    # 밸류에이션 (25): PER·PBR
    per = _num(d.infos.get("PER"))
    pbr = _num(d.infos.get("PBR"))
    val = 0
    if per is None or per <= 0:
        val += 3  # 적자 또는 산정 불가
    elif per < 10:
        val += 15
    elif per < 20:
        val += 11
    elif per < 40:
        val += 6
    else:
        val += 2
    if pbr is not None and pbr > 0:
        val += 10 if pbr < 1 else 7 if pbr < 2 else 4 if pbr < 4 else 1
    else:
        val += 4

    # 최근 1년 중 +10% 이상 급등한 날 이후 5거래일 흐름 (오늘 제외)
    after = []
    for i in range(max(1, len(closes) - 250), len(closes) - 6):
        if closes[i - 1] and closes[i] / closes[i - 1] - 1 >= 0.10:
            after.append((closes[i + 5] / closes[i] - 1) * 100)
    surge = {"count": len(after),
             "avg5": sum(after) / len(after) if after else None,
             "up_ratio": sum(1 for a in after if a > 0) / len(after) * 100 if after else None}

    # 가격대: 오늘 고가·20일·60일·52주 고점 / 20일선·20일·60일 저점·돌파한 20일 고점 중 현재가 위·아래로 나눈다
    today_hi = highs[-1] if highs else None
    hi60 = max(highs[-61:-1]) if len(highs) > 61 else None
    lo60 = min(lows[-61:-1]) if len(lows) > 61 else None
    cands = {round(v) for v in (today_hi, resist, hi60, hi52, support, ma[20], lo60) if v}
    above = sorted(v for v in cands if v > price * 1.005)[:2]
    below = sorted((v for v in cands if v < price * 0.995), reverse=True)[:2]

    vp = volume_profile(rows[-200:]) if len(rows) > 45 else None
    poc = (vp[1][0] + vp[1][1]) / 2 if vp else None  # 거래가 가장 많았던 가격

    scores = {"추세": min(trend, 25), "수급": min(supply, 25), "실적": min(earn, 25), "밸류에이션": min(val, 25)}
    return {
        "ma": ma, "align": align, "rsi": rsi,
        "hi52": hi52, "lo52": lo52, "pos52": pos52, "from_hi": from_hi,
        "vol_ratio": vol_ratio, "support": support, "resist": resist,
        "ret5": ret(5), "ret20": ret(20), "ret60": ret(60),
        "foreign5": f5, "organ5": o5, "per": per, "pbr": pbr,
        "surge": surge, "above": above, "below": below, "poc": poc,
        "scores": scores, "total": sum(scores.values()),
    }


def describe(ind: dict) -> str:
    """AI 프롬프트에 넣을 요약 문장."""
    def f(v, fmt="{:,.0f}"):
        return fmt.format(v) if v is not None else "N/A"
    ma = ind["ma"]
    s = ind["scores"]
    return (f"이평선 5/20/60/120: {f(ma[5])}/{f(ma[20])}/{f(ma[60])}/{f(ma[120])} ({ind['align']}), "
            f"RSI(14) {f(ind['rsi'], '{:.1f}')}, 52주 위치 {f(ind['pos52'], '{:.0f}')}% "
            f"(고점 대비 {f(ind['from_hi'], '{:+.1f}')}%), 거래량 20일 평균 대비 {f(ind['vol_ratio'], '{:.1f}')}배, "
            f"20일 지지 {f(ind['support'])} / 저항 {f(ind['resist'])}, "
            f"5일 외국인 {ind['foreign5']:+,}주 기관 {ind['organ5']:+,}주\n"
            f"위쪽 가격대(저항): {', '.join(f'{v:,}' for v in ind['above']) or '없음(신고가 구간)'}, "
            f"아래쪽 가격대(지지): {', '.join(f'{v:,}' for v in ind['below']) or '없음'}\n"
            f"최근 200거래일 최대 매물대(거래가 가장 많았던 가격대): {f(ind.get('poc'))}원 부근\n"
            f"최근 1년 +10% 이상 급등일 {ind['surge']['count']}회, 그 뒤 5거래일 평균 수익률 "
            f"{f(ind['surge']['avg5'], '{:+.1f}')}%, 상승 마감 비율 {f(ind['surge']['up_ratio'], '{:.0f}')}%\n"
            f"코드 계산 점수: 추세 {s['추세']}/25, 수급 {s['수급']}/25, 실적 {s['실적']}/25, "
            f"밸류에이션 {s['밸류에이션']}/25 → 총점 {ind['total']}/100")
