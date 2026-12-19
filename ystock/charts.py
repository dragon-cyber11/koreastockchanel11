"""차트(200일·30일)와 실적 표 이미지를 만든다."""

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


def price_chart(d: StockData, days: int, path: Path) -> Path | None:
    rows_all = d.daily
    if len(rows_all) < 5:
        return None
    closes_all = [r[4] for r in rows_all]
    rows = rows_all[-days:]
    off = len(rows_all) - len(rows)
    x = list(range(len(rows)))
    dates = [datetime.strptime(r[0], "%Y%m%d") for r in rows]

    fig, (ax, axv) = plt.subplots(2, 1, figsize=(9.89, 4.9), dpi=100, sharex=True,
                                  gridspec_kw={"height_ratios": [3.2, 1]})
    body_w = 0.6 if days <= 60 else 0.7
    for i, (_, o, h, l, c, _v) in enumerate(rows):
        col = UP if c >= o else DOWN
        ax.vlines(i, l, h, color=col, linewidth=0.8 if days > 60 else 1)
        ax.bar(i, max(abs(c - o), (h - l) * 0.02, 1), bottom=min(o, c), color=col, width=body_w)
    for n, col in MAS:
        seg = _ma(closes_all, n)[off:]
        if any(v is not None for v in seg):
            ax.plot(x, seg, color=col, linewidth=1, label=f"{n}일선")
    last = rows[-1][4]
    ax.axhline(last, color="#999", linewidth=0.6, linestyle="--")
    ax.annotate(f"{last:,}", xy=(len(rows) - 1, last), xytext=(4, 0), textcoords="offset points",
                fontsize=8, va="center", color="#333")
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=4)
    ax.grid(alpha=0.25)
    ax.set_title(f"{d.name}({d.code}) 일봉 최근 {len(rows)}거래일", fontsize=12, loc="left")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlim(-1, len(rows) + 2)

    vcols = [UP if r[4] >= r[1] else DOWN for r in rows]
    axv.bar(x, [r[5] for r in rows], color=vcols, width=body_w)
    axv.grid(alpha=0.25)
    axv.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: f"{v/1e6:.1f}M" if v >= 1e6 else f"{v/1e3:.0f}K"))
    step = max(1, len(rows) // 6)
    axv.set_xticks(x[::step])
    axv.set_xticklabels([dt.strftime("%y.%m.%d") for dt in dates[::step]], fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def finance_table(d: StockData, which: str, path: Path) -> Path | None:
    data = d.annual if which == "annual" else d.quarter
    if not data["columns"] or not data["rows"]:
        return None
    keep = ("매출액", "영업이익", "당기순이익", "영업이익률", "순이익률", "ROE", "EPS", "PER", "PBR", "부채비율")
    rows = [(t, v) for t, v in data["rows"] if any(t.startswith(k) for k in keep)] or data["rows"][:8]
    if all(all(x in ("-", "") for x in v) for _, v in rows):
        return None

    fig_h = 0.5 + 0.32 * (len(rows) + 1)
    fig, ax = plt.subplots(figsize=(9.5, fig_h), dpi=100)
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
        "chart_200": price_chart(d, 200, outdir / "chart_200.png"),
        "chart_30": price_chart(d, 30, outdir / "chart_30.png"),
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
