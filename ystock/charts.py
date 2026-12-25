"""종목 글 차트(200일·상세 40일·수급·실적)와 메인 이미지를 만든다. 모양은 style.py."""

from __future__ import annotations

from pathlib import Path

from .indicators import volume_profile
from .naver import StockData
from .style import (BRAND, DOWN, GRAY, GREEN, INK, LEFT, LINE, MA_COLOR, MUTED, ORANGE, PURPLE, UP, W, Board, big_number,
                    candles, date_ticks, eok, plt, price_axis, round3, sign_color)


def _ma(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        out.append(sum(values[i - n + 1:i + 1]) / n if i + 1 >= n else None)
    return out


def _rsi_series(closes: list[int], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(b - a, 0) for a, b in zip(closes[:-1], closes[1:])]
    losses = [max(a - b, 0) for a, b in zip(closes[:-1], closes[1:])]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    out[n] = 100 - 100 / (1 + ag / al) if al else 100.0
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
        out[i + 1] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out


def price_chart(d: StockData, days: int, path: Path, detail: bool = False) -> Path | None:
    """일봉 캔들 + 이동평균 + 거래량. 긴 차트는 매물대, detail 은 볼린저밴드·지지/저항선·RSI."""
    allr = d.daily
    if len(allr) < 5:
        return None
    rows = allr[-days:]
    off, n = len(allr) - len(rows), len(rows)
    closes = [r[4] for r in allr]
    x = list(range(n))
    b = Board([2.65, 0.62, 0.72] if detail else [2.75, 0.68], header=0.84)
    ax, axv = b.axes[0], b.axes[1]

    # 제목줄: 종목명 / 시고저종 / 선 범례
    _, o, h, l, c, v = rows[-1]
    prev = rows[-2][4] if n > 1 else o
    chg, pct = c - prev, (c / prev - 1) * 100 if prev else 0.0
    if c == d.price:  # 네이버 공식 등락률(대체거래소 포함)은 일봉끼리 뺀 값과 조금 다를 수 있다. 본문과 맞춘다
        chg, pct = d.change, d.change_pct
    col = sign_color(chg)
    b.text_run(LEFT, 0.17, [(d.name, INK, {"size": 12.5, "weight": "bold", "gap": 0.1}),
                               (f"{d.code} · {d.market} · 일봉 {n}거래일", MUTED, {"size": 8})])
    ohlc = [p for k, val in (("시", o), ("고", h), ("저", l), ("종", c))
            for p in ((k, MUTED, {"gap": 0.03}), (f"{val:,}", col, {"gap": 0.1}))]
    b.text_run(LEFT, 0.44, ohlc + [(f"{chg:+,} ({pct:+.2f}%)", col, {"weight": "bold"})], 8.2)
    legend = []
    for m in ((5, 20, 60) if detail else (20, 60, 120)):
        seg = _ma(closes, m)[off:]
        if any(s is not None for s in seg):
            ax.plot(x, [float("nan") if s is None else s for s in seg], color=MA_COLOR[m], linewidth=1.25, zorder=4)
            legend += [("─", MA_COLOR[m]), (f"{m}일", MUTED, {"gap": 0.03}),
                       (f"{seg[-1]:,.0f}" if seg[-1] else "-", INK, {"gap": 0.13})]

    lo_v, hi_v = min(r[3] for r in rows), max(r[2] for r in rows)
    span = hi_v - lo_v or hi_v * 0.05 or 1

    if detail and len(closes) >= 21:  # 볼린저밴드 (20일, 2σ)
        xs, ub, lb = [], [], []
        for i in range(max(off, 19), len(closes)):
            w = closes[i - 19:i + 1]
            m = sum(w) / 20
            sd = (sum((q - m) ** 2 for q in w) / 20) ** 0.5
            xs.append(i - off)
            ub.append(m + 2 * sd)
            lb.append(m - 2 * sd)
        if len(xs) >= 2:
            ax.fill_between(xs, lb, ub, color="#64748b", alpha=0.07, linewidth=0, zorder=1)
            for ys in (ub, lb):
                ax.plot(xs, ys, color="#64748b", alpha=0.45, linewidth=0.8, zorder=2)
            legend += [("■", "#cbd2dc"), ("볼린저밴드", MUTED, {"gap": 0.13})]
    if not detail:
        vp = volume_profile(rows)
        if vp:
            bars, (p0, p1) = vp
            top = max(q[2] for q in bars) or 1
            for y0, y1, q in bars:
                best = y0 == p0
                ax.barh((y0 + y1) / 2, q / top * n * 0.26, height=(y1 - y0) * 0.82, left=-1.5,
                        color="#5b6b8c" if best else "#94a3b8", alpha=0.42 if best else 0.2, linewidth=0, zorder=1)
            legend += [("■", "#a3adbf"), ("최대 매물대", MUTED, {"gap": 0.03}),
                       (f"{round3((p0 + p1) / 2):,}원 부근", INK)]
    b.text_run(LEFT, 0.67, legend, 7.8)

    wk = d.extra.get("weekly")
    if wk and detail:  # 주간 글이면 이번 주 구간 음영
        idx = [i for i, r in enumerate(rows) if r[0] >= wk["start"].replace("-", "")]
        if idx:
            ax.axvspan(idx[0] - 0.5, idx[-1] + 0.5, color=ORANGE, alpha=0.09, linewidth=0, zorder=0.8)
            ax.text((idx[0] + idx[-1]) / 2, 0.02, "이번 주", transform=ax.get_xaxis_transform(), fontsize=7.6,
                    color=MUTED, va="bottom", ha="center")

    candles(ax, rows)

    # 기간 최고·최저
    hi_i = max(range(n), key=lambda i: rows[i][2])
    lo_i = min(range(n), key=lambda i: rows[i][3])
    for i, val, name, dy in ((hi_i, rows[hi_i][2], "최고", 8), (lo_i, rows[lo_i][3], "최저", -8)):
        ha = "left" if i < n * 0.16 else "right" if i > n * 0.84 else "center"
        extra = f" (현재 {(c / val - 1) * 100:+.1f}%)" if i != n - 1 else ""
        ax.annotate(f"{name} {val:,}{extra}", xy=(i, val), xytext=(0, dy), textcoords="offset points",
                    fontsize=7.6, ha=ha, va="center", color=INK, zorder=6,
                    bbox={"fc": "white", "ec": "none", "alpha": 0.7, "pad": 0.8})

    ind = d.extra.get("indicators") or {}
    if detail:
        for vals, name, lc in ((ind.get("above", []), "저항", UP), (ind.get("below", []), "지지", GREEN)):
            for val in vals[:1]:
                if lo_v - span * 0.12 <= val <= hi_v + span * 0.12:
                    ax.axhline(val, color=lc, linewidth=0.9, linestyle=(0, (5, 3)), alpha=0.75, zorder=2.5)
                    ax.text(-1.1, val, f" {name} ", fontsize=7.6, weight="bold", color=lc, va="center", zorder=7,
                            bbox={"fc": "white", "ec": "none", "alpha": 0.9, "pad": 0.6})
                    b.tag(ax, val, f"{val:,}", lc)
    ax.axhline(c, color=col, linewidth=0.8, linestyle=(0, (1.5, 2)), zorder=2.6)
    b.tag(ax, c, f"{c:,}", col, first=True)
    price_axis(ax)
    ax.set_xlim(-1.5, n + (0.8 if detail else 2))
    ax.set_ylim(lo_v - span * 0.13, hi_v + span * 0.13)
    b.watermark(ax)

    # 거래량
    vols = [r[5] for r in allr]
    axv.bar(x, [r[5] for r in rows], color=[UP if r[4] >= r[1] else DOWN for r in rows], width=0.72, alpha=0.5,
            linewidth=0, zorder=3)
    vma = _ma(vols, 20)
    if any(q is not None for q in vma[off:]):
        axv.plot(x, [float("nan") if q is None else q for q in vma[off:]], color=INK, linewidth=0.9, alpha=0.6, zorder=4)
    base = sum(vols[-21:-1]) / 20 if len(vols) > 20 else None
    _pane_label(axv, f"거래량 {big_number(v)}" + (f" · 20일 평균의 {v / base:.1f}배" if base else ""))
    axv.set_ylim(0, max(r[5] for r in rows) * 1.45 or 1)
    price_axis(axv, 2, big_number)

    if detail:
        axr = b.axes[2]
        rsi = _rsi_series(closes)[off:]
        axr.axhspan(30, 70, color=PURPLE, alpha=0.05, linewidth=0, zorder=0.5)
        for lv in (30, 70):
            axr.axhline(lv, color=GRAY, linewidth=0.7, linestyle=(0, (4, 3)), zorder=1)
        axr.plot(x, [float("nan") if q is None else q for q in rsi], color=PURPLE, linewidth=1.25, zorder=3)
        axr.set_ylim(5, 108)
        axr.set_yticks([30, 70])
        cur = next((q for q in reversed(rsi) if q is not None), None)
        state = "" if cur is None else " 과열권" if cur >= 70 else " 침체권" if cur <= 30 else ""
        _pane_label(axr, "RSI(14)" + (f" {cur:.1f}{state}" if cur is not None else ""))
        if cur is not None:
            b.tag(axr, cur, f"{cur:.1f}", PURPLE, first=True)
    for a in b.axes[1:]:
        a.set_xlim(ax.get_xlim())
    for a in b.axes:
        date_ticks(a, [r[0] for r in rows])
    return b.save(path)


def _pane_label(ax, text: str):
    ax.text(0.008, 0.93, text, transform=ax.transAxes, fontsize=7.6, va="top", color=INK, zorder=8,
            bbox={"fc": "white", "ec": "none", "alpha": 0.75, "pad": 1.2})


def flow_chart(d: StockData, path: Path) -> Path | None:
    """최근 투자자별 누적 순매수(주) + 외국인 보유율."""
    tr = list(reversed(d.extra.get("trend") or []))  # 오래된 날부터
    if len(tr) < 5:
        return None
    x = list(range(len(tr)))
    ratio = [_num_pct(t["foreign_ratio"]) for t in tr]
    has_ratio = all(r is not None for r in ratio)
    b = Board([2.0, 0.75] if has_ratio else [2.0], header=0.62)
    ax = b.axes[0]
    b.text_run(LEFT, 0.17, [("투자자별 누적 순매수", INK, {"size": 11.5, "weight": "bold", "gap": 0.1}),
                               (f"{d.name} · 최근 {len(tr)}거래일 · 주", MUTED, {"size": 8})])
    legend = []
    for key, label, col in (("foreign", "외국인", ORANGE), ("organ", "기관", GREEN), ("individual", "개인", PURPLE)):
        acc, run = [], 0
        for t in tr:
            run += t[key]
            acc.append(run)
        ax.plot(x, acc, color=col, linewidth=1.7, zorder=3, solid_capstyle="round")
        ax.plot(x[-1], acc[-1], "o", color=col, markersize=4.5, mec="white", mew=1, zorder=4)
        b.tag(ax, acc[-1], label, col)
        legend += [("─", col), (label, MUTED, {"gap": 0.04}),
                   (("+" if acc[-1] > 0 else "") + big_number(acc[-1]), INK, {"weight": "bold", "gap": 0.18})]
    b.text_run(LEFT, 0.43, legend, 8.2)
    ax.axhline(0, color=GRAY, linewidth=0.8, zorder=2)
    ax.margins(y=0.12)
    price_axis(ax, 5, big_number)
    b.watermark(ax)
    if has_ratio:
        ax2 = b.axes[1]
        lo, hi = min(ratio), max(ratio)
        pad = (hi - lo) * 0.25 or 0.05
        ax2.fill_between(x, ratio, lo - pad, color=ORANGE, alpha=0.1, linewidth=0, zorder=1)
        ax2.plot(x, ratio, color=ORANGE, linewidth=1.4, zorder=3)
        ax2.set_ylim(lo - pad, hi + pad * 2.6)
        price_axis(ax2, 2, lambda q, _: f"{q:.2f}%")
        _pane_label(ax2, "외국인 보유율")
        b.tag(ax2, ratio[-1], f"{ratio[-1]:.2f}%", ORANGE, first=True)
    for a in b.axes:
        a.set_xlim(-0.6, len(tr) - 0.2)
        date_ticks(a, [t["date"] for t in tr])
    return b.save(path)


def _num_pct(s) -> float | None:
    try:
        return float(str(s).replace("%", "").replace(",", ""))
    except ValueError:
        return None


def finance_row(table: dict, name: str) -> list[float | None]:
    """실적표에서 한 항목을 숫자로. 열은 table["columns"] 그대로(추정치 포함)."""
    for t, vals in table.get("rows", []):
        if t == name:
            return [_num_pct(v) for v in vals]
    return [None] * len(table.get("columns", []))


def finance_view(table: dict) -> dict:
    """매출액·영업이익이 모두 빈 열(발표 전, 추정치 없음 등)을 뺀 실적표."""
    cols = table.get("columns") or []
    a, b = finance_row(table, "매출액"), finance_row(table, "영업이익")
    keep = [i for i in range(len(cols)) if a[i] is not None or b[i] is not None]
    return {"columns": [cols[i] for i in keep],
            "rows": [(t, [v[i] for i in keep]) for t, v in table.get("rows", []) if len(v) == len(cols)]}


def period_label(col: str, annual: bool) -> str:
    """2025.12 → 2025, 분기는 25.3Q. 추정치는 (E)."""
    y, m = col[:4], col[5:7]
    est = "(E)" if "(E)" in col else ""
    if annual or not m.isdigit():
        return y + est
    return f"{y[2:]}.{(int(m) + 2) // 3}Q{est}"


def finance_chart(d: StockData, path: Path) -> Path | None:
    """매출액·영업이익 막대. 왼쪽 연간, 오른쪽 분기. 추정치는 빗금."""
    tables = [(t, annual) for t, annual in ((finance_view(d.annual), True), (finance_view(d.quarter), False))
              if t["columns"]]
    if not tables:
        return None
    h_head, h_pane, h_gap, h_foot = 0.62, 1.32, 0.34, 0.0
    H = h_head + h_pane * 2 + h_gap * 2 + h_foot
    b = Board([0.1], header=h_head, footer=H - h_head - 0.1)
    b.fig.delaxes(b.axes.pop())
    b.text_run(LEFT, 0.17, [("매출액 · 영업이익", INK, {"size": 11.5, "weight": "bold", "gap": 0.1}),
                               (d.name, MUTED, {"size": 8})])
    widths = [len(t["columns"]) for t, _ in tables]
    x0, total = LEFT, W - LEFT * 2 - 0.22 * (len(tables) - 1)
    any_est = False
    for (t, annual), k in zip(tables, widths):
        ww = total * k / sum(widths)
        est = ["(E)" in c for c in t["columns"]]
        any_est |= any(est)
        for r, (name, col) in enumerate((("매출액", "#546e8f"), ("영업이익", GREEN))):
            y0 = H - h_head - h_pane * (r + 1) - h_gap * r
            ax = b.fig.add_axes([x0 / W, y0 / H, ww / W, h_pane / H])
            vals = finance_row(t, name)
            for sp in ("top", "right", "left", "bottom"):
                ax.spines[sp].set_visible(False)
            nums = [v for v in vals if v is not None] or [0]
            top, low = max(max(nums), 0), min(min(nums), 0)
            sp_ = (top - low) or 1
            for i, v in enumerate(vals):
                if v is None:
                    ax.text(i, sp_ * 0.04, "-", ha="center", fontsize=7.4, color=MUTED)
                    continue
                cc = col if v >= 0 else DOWN
                ax.bar(i, v, width=0.62, color=cc if not est[i] else "white", edgecolor=cc, linewidth=0.9,
                       hatch="//////" if est[i] else None, zorder=3)
                ax.text(i, v + sp_ * (0.05 if v >= 0 else -0.05), eok(v), ha="center",
                        va="bottom" if v >= 0 else "top", fontsize=7.2 if k <= 6 else 6.4,
                        color=INK if v >= 0 else DOWN, weight="bold")
            ax.axhline(0, color=LINE if low == 0 else GRAY, linewidth=1, zorder=2)
            ax.set_xlim(-0.55, k - 0.45)
            ax.set_ylim(low - sp_ * (0.2 if low < 0 else 0.02), top + sp_ * 0.36)
            ax.set_yticks([])
            ax.set_xticks(range(k))
            ax.set_xticklabels([period_label(c, annual) for c in t["columns"]])
            ax.tick_params(colors=MUTED, labelsize=7.2, length=0, pad=3)
            ax.text(0, 1.0, f"{'연간' if annual else '분기'} {name}", transform=ax.transAxes, fontsize=8.2,
                    weight="bold", color=INK, va="top")
        x0 += ww + 0.22
    legend = [("■", "#546e8f"), ("매출액", MUTED, {"gap": 0.13}), ("■", GREEN), ("영업이익", MUTED, {"gap": 0.13})]
    if any(v is not None and v < 0 for t, _ in tables for v in finance_row(t, "영업이익")):
        legend += [("■", DOWN), ("적자", MUTED, {"gap": 0.13})]
    if any_est:
        legend += [("빗금·(E)는 증권사 추정치", MUTED)]
    b.text_run(LEFT, 0.42, legend, 7.8)
    return b.save(path)


def build_all(d: StockData, outdir: Path) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    made = {
        # 상장한 지 얼마 안 돼 일봉이 적으면 200일 차트는 40일 차트와 같으므로 생략
        "chart_200": price_chart(d, 200, outdir / "chart_200.png") if len(d.daily) > 45 else None,
        "chart_30": price_chart(d, 40, outdir / "chart_30.png", detail=True),
        "flow": flow_chart(d, outdir / "flow.png"),
        "finance": finance_chart(d, outdir / "finance.png"),
    }
    return {k: v for k, v in made.items() if v}


# ---------------------------------------------------------------- 메인(대표) 이미지: 어두운 배경의 차트

BG, D_GRID, D_INK, D_MUTED = "#131722", "#1f2533", "#ffffff", "#9aa1b1"
D_UP, D_DOWN, D_GOLD = "#ff4d5e", "#4c8dff", "#ffc83d"


class Cover:
    """900×600 대표 이미지. 위쪽 글자, 아래쪽 차트. 목록에서 정사각형으로 잘려도 이름이 보이게 왼쪽부터 쓴다."""

    def __init__(self, label: str, date: str):
        self.fig = plt.figure(figsize=(9, 6), dpi=133.4, facecolor=BG)
        self.text(0.05, 0.925, label, D_GOLD, 17, "bold")
        self.text(0.95, 0.925, date, D_MUTED, 14, ha="right")
        self.text(0.95, 0.045, BRAND, D_MUTED, 12, ha="right")

    def text(self, x, y, s, color, size, weight="medium", ha="left"):
        return self.fig.text(x, y, s, color=color, fontsize=size, weight=weight, ha=ha, va="center")

    def fit(self, x, y, s, color, size, max_w, weight="bold", ha="left"):
        """폭(그림 비율)에 맞을 때까지 글자를 줄인다."""
        t = self.text(x, y, s, color, size, weight, ha)
        r = self.fig.canvas.get_renderer()
        while size > 14 and t.get_window_extent(r).width > max_w * self.fig.bbox.width:
            size -= 1
            t.set_fontsize(size)
        return t

    def change(self, v: float, nd: int = 2) -> str:
        """오른쪽 위 큰 등락률. 쓴 색을 돌려준다."""
        col = D_UP if v > 0 else D_DOWN if v < 0 else D_MUTED
        self.fit(0.95, 0.815, f"{'▲ ' if v > 0 else '▼ ' if v < 0 else ''}{abs(v):.{nd}f}%", col, 40, 0.36, ha="right")
        return col

    def pane(self, rect):
        ax = self.fig.add_axes(rect, facecolor=BG)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.yaxis.tick_right()
        ax.tick_params(colors=D_MUTED, labelsize=11, length=0)
        ax.grid(color=D_GRID, linewidth=1)
        ax.set_axisbelow(True)
        return ax

    def save(self, path: Path) -> Path:
        self.fig.savefig(path, facecolor=BG)
        plt.close(self.fig)
        return path


def thumbnail(d: StockData, keyword: str, score: int | None, date: str, path: Path) -> Path:
    """메인 이미지: 종목명·등락률 + 최근 60일 캔들 차트."""
    wk = d.extra.get("weekly")
    pct = wk["change_pct"] if wk else d.change_pct
    cv = Cover("주간 인기 종목" if wk else "HOT 이슈 종목", date)
    cv.fit(0.05, 0.815, d.name, D_INK, 42, 0.5)
    cv.text(0.05, 0.722, f"{d.code} · {d.market}" + (f" · {d.industry_name}" if d.industry_name else ""), D_MUTED, 14)
    col = cv.change(pct)
    cv.text(0.95, 0.722, ("이번 주 · " if wk else "") + f"{d.price:,}원", D_INK, 16, ha="right")
    rows = d.daily[-60:]
    if len(rows) >= 5:
        ax = cv.pane([0.05, 0.225, 0.83, 0.445])
        candles(ax, rows, D_UP, D_DOWN, wick=1.6)
        closes = [r[4] for r in d.daily]
        seg = _ma(closes, 20)[-len(rows):]
        ax.plot(range(len(rows)), [float("nan") if s is None else s for s in seg], color=D_GOLD, linewidth=1.8, zorder=4)
        lo, hi = min(r[3] for r in rows), max(r[2] for r in rows)
        sp = hi - lo or 1
        ax.set_ylim(lo - sp * 0.06, hi + sp * 0.06)
        ax.set_xlim(-1, len(rows))
        price_axis(ax, 4)
        ax.axhline(rows[-1][4], color=col, linewidth=1.2, linestyle=(0, (2, 2)), zorder=2)
        axv = cv.pane([0.05, 0.12, 0.83, 0.09])
        axv.bar(range(len(rows)), [r[5] for r in rows], color=[D_UP if r[4] >= r[1] else D_DOWN for r in rows],
                width=0.72, alpha=0.55, linewidth=0)
        axv.set_xlim(-1, len(rows))
        axv.set_yticks([])
        axv.grid(False)
        for a in (ax, axv):
            date_ticks(a, [r[0] for r in rows])
            a.tick_params(labelbottom=False)
    foot = (f"# {keyword}" if keyword else "") + (f"   AI 점수 {score}/100" if score is not None else "")
    if foot:
        cv.fit(0.05, 0.05, foot.strip(), D_GOLD, 17, 0.6)
    return cv.save(path)
