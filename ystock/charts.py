"""차트(200일·상세 40일·수급)와 실적 표, 썸네일 이미지를 만든다."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
import matplotlib.patches  # noqa: E402,F401

from .naver import StockData  # noqa: E402

UP, DOWN = "#e0352b", "#1f5fd1"  # 국내 관례: 상승 빨강, 하락 파랑


def _setup_font():
    for name in ("NanumGothic", "NanumBarunGothic", "Noto Sans CJK KR", "Malgun Gothic"):
        if any(f.name == name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


_setup_font()


def _ma(values: list[int], n: int) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        out.append(sum(values[i - n + 1:i + 1]) / n if i + 1 >= n else None)
    return out


MAS = ((5, "#8e44ad"), (20, "#f39c12"), (60, "#16a085"), (120, "#7f8c8d"))
DPI = 150


def _won(v, _=None):
    return f"{v:,.0f}"


def _vol(v, _=None):
    return f"{v/1e6:.1f}M" if v >= 1e6 else f"{v/1e3:.0f}K"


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


def _tag(ax, y, text, color, x_frac=1.0):
    ax.annotate(text, xy=(x_frac, y), xycoords=("axes fraction", "data"), xytext=(3, 0),
                textcoords="offset points", fontsize=7.5, va="center", ha="left", color="white",
                bbox={"boxstyle": "round,pad=0.25", "fc": color, "ec": "none"}, annotation_clip=False)


def price_chart(d: StockData, days: int, path: Path, detail: bool = False) -> Path | None:
    """일봉 캔들 + 이동평균선 + 거래량. detail=True 면 볼린저밴드·지지/저항선·RSI 까지."""
    rows_all = d.daily
    if len(rows_all) < 5:
        return None
    closes_all = [r[4] for r in rows_all]
    vols_all = [r[5] for r in rows_all]
    rows = rows_all[-days:]
    off = len(rows_all) - len(rows)
    n = len(rows)
    x = list(range(n))
    dates = [datetime.strptime(r[0], "%Y%m%d") for r in rows]

    ratios = [3.2, 1, 0.9] if detail else [3.2, 1]
    fig, axes = plt.subplots(len(ratios), 1, figsize=(9.6, 6.0 if detail else 4.9), dpi=DPI, sharex=True,
                             gridspec_kw={"height_ratios": ratios, "hspace": 0.06})
    ax, axv = axes[0], axes[1]
    for a in axes:
        a.set_facecolor("#fcfcfd")
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        a.spines["left"].set_color("#ccc")
        a.spines["bottom"].set_color("#ccc")
        a.tick_params(colors="#555", labelsize=8)
        a.grid(alpha=0.25, linewidth=0.6)

    # 볼린저밴드 (20일, 2σ)
    if detail and len(closes_all) >= 20:
        mid, upb, lob = [], [], []
        for i in range(off, len(closes_all)):
            w = closes_all[max(0, i - 19):i + 1]
            if len(w) < 20:
                mid.append(None); upb.append(None); lob.append(None)  # noqa: E702
                continue
            m = sum(w) / 20
            sd = (sum((v - m) ** 2 for v in w) / 20) ** 0.5
            mid.append(m); upb.append(m + 2 * sd); lob.append(m - 2 * sd)  # noqa: E702
        xs = [i for i, v in enumerate(upb) if v is not None]
        if len(xs) >= 2:
            ax.fill_between(xs, [lob[i] for i in xs], [upb[i] for i in xs], color="#f39c12", alpha=0.08,
                            linewidth=0, label="볼린저밴드")
            ax.plot(xs, [upb[i] for i in xs], color="#f39c12", alpha=0.35, linewidth=0.7)
            ax.plot(xs, [lob[i] for i in xs], color="#f39c12", alpha=0.35, linewidth=0.7)

    # 주간 글이면 이번 주 구간 음영
    wk = d.extra.get("weekly")
    if wk and detail:
        start = wk["start"].replace("-", "")
        idx = [i for i, r in enumerate(rows) if r[0] >= start]
        if idx:
            ax.axvspan(idx[0] - 0.5, idx[-1] + 0.5, color="#e0352b", alpha=0.06, linewidth=0)
            ax.text(idx[0] - 0.4, 1.0, "이번 주", transform=ax.get_xaxis_transform(), fontsize=8,
                    color="#e0352b", va="top")

    body_w = 0.62 if n <= 60 else 0.72
    for i, (_, o, h, l, c, _v) in enumerate(rows):
        col = UP if c >= o else DOWN
        ax.vlines(i, l, h, color=col, linewidth=0.7 if n > 60 else 1)
        ax.bar(i, max(abs(c - o), (h - l) * 0.02, 1), bottom=min(o, c), color=col, width=body_w,
               edgecolor=col, linewidth=0.3)
    for m, col in MAS:
        seg = _ma(closes_all, m)[off:]
        if any(v is not None for v in seg):
            cur = seg[-1]
            label = f"{m}일 {cur:,.0f}" if cur else f"{m}일"
            ax.plot(x, seg, color=col, linewidth=1.1, label=label)

    # 기간 최고·최저 표시
    hi_i = max(range(n), key=lambda i: rows[i][2])
    lo_i = min(range(n), key=lambda i: rows[i][3])
    def _ha(i):
        return "left" if i < n * 0.1 else "right" if i > n * 0.9 else "center"
    ax.annotate(f"최고 {rows[hi_i][2]:,}", xy=(hi_i, rows[hi_i][2]), xytext=(0, 7), textcoords="offset points",
                fontsize=7.5, ha=_ha(hi_i), color=UP)
    ax.annotate(f"최저 {rows[lo_i][3]:,}", xy=(lo_i, rows[lo_i][3]), xytext=(0, -11), textcoords="offset points",
                fontsize=7.5, ha=_ha(lo_i), color=DOWN)

    # 지지·저항선 (상세 차트)
    ind = d.extra.get("indicators") or {}
    if detail:
        lo_v, hi_v = min(r[3] for r in rows), max(r[2] for r in rows)
        span = hi_v - lo_v or 1
        near = span * 0.06  # 현재가 표시와 겹치면 생략
        for v in ind.get("above", [])[:1]:
            if v <= hi_v + span * 0.25 and abs(v - d.price) > near:
                ax.axhline(v, color=UP, linewidth=0.8, linestyle=(0, (4, 3)), alpha=0.7)
                _tag(ax, v, f"저항 {v:,}", UP)
        for v in ind.get("below", [])[:1]:
            if v >= lo_v - span * 0.25 and abs(v - d.price) > near:
                ax.axhline(v, color="#16a085", linewidth=0.8, linestyle=(0, (4, 3)), alpha=0.7)
                _tag(ax, v, f"지지 {v:,}", "#16a085")

    last = rows[-1][4]
    up_day = last >= (rows[-2][4] if n > 1 else rows[-1][1])
    ax.axhline(last, color="#999", linewidth=0.5, linestyle=":")
    _tag(ax, last, f"{last:,}", UP if up_day else DOWN)
    ax.legend(loc="upper left", fontsize=7.5, frameon=False, ncol=5, handlelength=1.4)
    sign = "+" if d.change_pct >= 0 else ""
    ax.set_title(f"{d.name}({d.code})  일봉 {n}거래일   현재 {d.price:,}원 ({sign}{d.change_pct:.2f}%)",
                 fontsize=11, loc="left", color="#222", pad=8)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(_won))
    ax.set_xlim(-1, n + 0.5)
    lo_v, hi_v = min(r[3] for r in rows), max(r[2] for r in rows)
    pad = (hi_v - lo_v) * 0.1 or hi_v * 0.05
    ax.set_ylim(lo_v - pad * 1.8, hi_v + pad * 2.6)  # 위쪽은 범례, 아래는 최저가 표시 자리

    vcols = [UP if r[4] >= r[1] else DOWN for r in rows]
    axv.bar(x, [r[5] for r in rows], color=vcols, width=body_w, alpha=0.85)
    vma = _ma(vols_all, 20)[off:]
    if any(v is not None for v in vma):
        axv.plot(x, vma, color="#555", linewidth=0.9, label="거래량 20일 평균")
        axv.legend(loc="upper left", fontsize=7, frameon=True, facecolor="white", edgecolor="none",
                   framealpha=0.8)
    axv.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(_vol))

    if detail:
        axr = axes[2]
        rsi = _rsi_series(closes_all)[off:]
        axr.axhspan(70, 100, color=UP, alpha=0.06, linewidth=0)
        axr.axhspan(0, 30, color=DOWN, alpha=0.06, linewidth=0)
        axr.axhline(70, color=UP, linewidth=0.6, linestyle="--", alpha=0.6)
        axr.axhline(30, color=DOWN, linewidth=0.6, linestyle="--", alpha=0.6)
        axr.plot(x, rsi, color="#8e44ad", linewidth=1.1)
        axr.set_ylim(0, 100)
        axr.set_yticks([30, 70])
        cur = next((v for v in reversed(rsi) if v is not None), None)
        axr.text(0.005, 0.92, f"RSI(14) {cur:.1f}" if cur is not None else "RSI(14)",
                 transform=axr.transAxes, fontsize=7.5, va="top", color="#8e44ad")
        bottom = axr
    else:
        bottom = axv

    step = max(1, n // 7)
    bottom.set_xticks(x[::step])
    bottom.set_xticklabels([dt.strftime("%y.%m.%d") for dt in dates[::step]], fontsize=7.5)
    fig.text(0.99, 0.005, "주식투자 비법노트_Y스탁", fontsize=7, color="#bbb", ha="right", va="bottom")
    fig.subplots_adjust(left=0.08, right=0.9, top=0.93, bottom=0.07)
    fig.savefig(path)
    plt.close(fig)
    return path


def flow_chart(d: StockData, path: Path) -> Path | None:
    """최근 투자자별 누적 순매수(주) + 외국인 보유율."""
    tr = list(reversed(d.extra.get("trend") or []))  # 오래된 날부터
    if len(tr) < 5:
        return None
    x = list(range(len(tr)))
    dates = [t["date"] for t in tr]
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(9.6, 4.6), dpi=DPI, sharex=True,
                                  gridspec_kw={"height_ratios": [2.4, 1], "hspace": 0.08})
    for a in (ax, ax2):
        a.set_facecolor("#fcfcfd")
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        a.tick_params(colors="#555", labelsize=8)
        a.grid(alpha=0.25, linewidth=0.6)
    for key, label, col in (("foreign", "외국인", "#e67e22"), ("organ", "기관", "#16a085"),
                            ("individual", "개인", "#7f8c8d")):
        acc, run = [], 0
        for t in tr:
            run += t[key]
            acc.append(run)
        ax.plot(x, acc, color=col, linewidth=1.6, label=f"{label} {acc[-1]:+,}주")
    ax.axhline(0, color="#999", linewidth=0.6)
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=3)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title(f"{d.name}  최근 {len(tr)}거래일 투자자별 누적 순매수 (주)", fontsize=11, loc="left",
                 color="#222", pad=8)
    ratio = [_num_pct(t["foreign_ratio"]) for t in tr]
    if any(r is not None for r in ratio):
        ax2.plot(x, ratio, color="#e67e22", linewidth=1.2)
        ax2.fill_between(x, [r or 0 for r in ratio], min(r for r in ratio if r is not None),
                         color="#e67e22", alpha=0.1)
        ax2.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.2f}%"))
        ax2.text(0.005, 0.9, "외국인 보유율", transform=ax2.transAxes, fontsize=7.5, va="top", color="#e67e22")
    step = max(1, len(tr) // 7)
    ax2.set_xticks(x[::step])
    ax2.set_xticklabels([f"{t[4:6]}.{t[6:]}" for t in dates[::step]], fontsize=7.5)
    ax.set_xlim(-0.5, len(tr) - 0.5)
    fig.text(0.99, 0.005, "주식투자 비법노트_Y스탁", fontsize=7, color="#bbb", ha="right", va="bottom")
    fig.subplots_adjust(left=0.1, right=0.97, top=0.9, bottom=0.08)
    fig.savefig(path)
    plt.close(fig)
    return path


def _num_pct(s) -> float | None:
    try:
        return float(str(s).replace("%", "").replace(",", ""))
    except ValueError:
        return None


def finance_table(d: StockData, which: str, path: Path) -> Path | None:
    data = d.annual if which == "annual" else d.quarter
    if not data["columns"] or not data["rows"]:
        return None
    keep = ("매출액", "영업이익", "당기순이익", "영업이익률", "순이익률", "ROE", "EPS", "PER", "PBR", "부채비율")
    rows = [(t, v) for t, v in data["rows"] if any(t.startswith(k) for k in keep)] or data["rows"][:8]
    if all(all(x in ("-", "") for x in v) for _, v in rows):
        return None

    fig_h = 0.5 + 0.32 * (len(rows) + 1)
    fig, ax = plt.subplots(figsize=(9.5, fig_h), dpi=DPI)
    ax.axis("off")
    tbl = ax.table(cellText=[v for _, v in rows], rowLabels=[t for t, _ in rows],
                   colLabels=data["columns"], loc="center", cellLoc="right")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.25)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#ddd")
        if r == 0:
            cell.set_facecolor("#f3f4f6")
            cell.set_text_props(weight="bold", ha="center")
        if c == -1:
            cell.set_text_props(ha="left")
        txt = cell.get_text().get_text()
        if r > 0 and c >= 0 and txt.startswith("-") and txt != "-":
            cell.get_text().set_color(DOWN)
    unit = "단위: 억원, %, 원 / (E)는 컨센서스 추정치"
    ax.set_title(("연간" if which == "annual" else "분기") + " 실적   " + unit, fontsize=9, loc="left", color="#555")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def build_all(d: StockData, outdir: Path) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    made = {
        # 상장한 지 얼마 안 돼 일봉이 적으면 200일 차트는 30일 차트와 같으므로 생략
        "chart_200": price_chart(d, 200, outdir / "chart_200.png") if len(d.daily) > 45 else None,
        "chart_30": price_chart(d, 40, outdir / "chart_30.png", detail=True),
        "flow": flow_chart(d, outdir / "flow.png"),
        "table_1": finance_table(d, "annual", outdir / "table_1.png"),
        "table_2": finance_table(d, "quarter", outdir / "table_2.png"),
    }
    return {k: v for k, v in made.items() if v}


def thumbnail(d: StockData, keyword: str, score: int | None, date: str, path: Path) -> Path:
    """글 대표 이미지(목록 썸네일). 종목명·등락률·핵심 키워드·AI 점수."""
    wk = d.extra.get("weekly")
    pct = wk["change_pct"] if wk else d.change_pct
    up = pct >= 0
    accent = UP if up else DOWN
    fig = plt.figure(figsize=(9, 6), dpi=100)
    fig.patch.set_facecolor("#111827")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.add_patch(matplotlib.patches.Rectangle((0, 0.93), 1, 0.07, color=accent))
    ax.text(0.05, 0.965, "주간 인기 종목 분석" if wk else "HOT 이슈 종목 분석", color="white", fontsize=17, weight="bold", va="center")
    ax.text(0.95, 0.965, date, color="white", fontsize=14, va="center", ha="right")
    name_size = 44 if len(d.name) <= 8 else 34 if len(d.name) <= 12 else 26
    ax.text(0.05, 0.75, d.name, color="white", fontsize=name_size, weight="bold", va="center")
    ax.text(0.05, 0.62, f"{d.code} · {d.market} · {d.industry_name or ''}", color="#9ca3af", fontsize=15, va="center")
    arrow = "▲" if up else "▼"
    ax.text(0.05, 0.44, f"{arrow} {pct:+.2f}%", color=accent, fontsize=48, weight="bold", va="center")
    ax.text(0.05, 0.31, f"{d.price:,}원", color="white", fontsize=24, va="center")
    if keyword:
        ax.text(0.05, 0.16, f"# {keyword}", color="#fbbf24", fontsize=22, weight="bold", va="center")
    if score is not None:
        ax.add_patch(matplotlib.patches.Circle((0.82, 0.38), 0.13, color="#1f2937", ec=accent, lw=4,
                                               transform=ax.transData))
        ax.text(0.82, 0.41, f"{score}", color="white", fontsize=40, weight="bold", ha="center", va="center")
        ax.text(0.82, 0.31, "AI 점수 / 100", color="#9ca3af", fontsize=12, ha="center", va="center")
    ax.text(0.95, 0.05, "주식투자 비법노트_Y스탁", color="#6b7280", fontsize=12, ha="right", va="center")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
