"""모든 차트가 함께 쓰는 모양 (트레이딩뷰 라이트 테마 느낌).

블로그 본문 폭은 PC 600px, 모바일 350px 이다. 그림을 5.4인치(1280px)로 만들면 8pt 글자가
PC 12px, 모바일 7px 정도로 보인다. 크기를 바꿀 때는 이 비율을 생각할 것.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402

UP, DOWN = "#f23645", "#2962ff"  # 국내 관례: 상승 빨강, 하락 파랑
INK, MUTED, GRID, LINE = "#131722", "#6a6d78", "#f0f3fa", "#e0e3eb"
# 선 구분색: 색약 검사(validate_palette) 통과 조합. 120일선만 배경 역할의 회색.
ORANGE, GREEN, PURPLE, GRAY = "#eb8a00", "#089981", "#8e24aa", "#9598a1"
MA_COLOR = {5: PURPLE, 20: ORANGE, 60: GREEN, 120: GRAY}
BRAND = "주식투자 비법노트_Y스탁"

W, DPI = 5.4, 237  # → 가로 1280px
LEFT, RIGHT = 0.12, 0.62  # 인치. 가격 축은 오른쪽

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _setup_font():
    for f in FONT_DIR.glob("*.otf"):
        font_manager.fontManager.addfont(str(f))
    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Pretendard", "NanumBarunGothic", "NanumGothic", "Noto Sans CJK KR", "Malgun Gothic"):
        if name in names:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["font.weight"] = "medium"
    plt.rcParams["axes.unicode_minus"] = False


_setup_font()


def sign_color(v: float) -> str:
    return UP if v > 0 else DOWN if v < 0 else MUTED


def round3(v: float) -> int:
    """앞 세 자리만 남긴 어림값. 118,411 → 118,000"""
    v = int(round(v))
    k = 10 ** max(0, len(str(abs(v))) - 3)
    return round(v / k) * k


def big_number(v: float, _=None) -> str:
    """12,345,678 → 1,235만"""
    a = abs(v)
    if a >= 1e8:
        return f"{v / 1e8:,.1f}억"
    if a >= 1e4:
        return f"{v / 1e4:,.0f}만" if a >= 1e5 else f"{v / 1e4:,.1f}만"
    return f"{v:,.0f}"


def eok(v: float) -> str:
    """억원 단위 숫자 → 1.2조 / 3,456억"""
    return f"{v / 1e4:,.1f}조" if abs(v) >= 1e4 else f"{v:,.0f}억"


class Board:
    """제목줄 + 위아래로 쌓은 칸들. 칸 높이는 인치."""

    def __init__(self, heights: list[float], header: float = 0.62, footer: float = 0.26, right: float = RIGHT,
                 gap: float = 0.0):
        self.h = header + sum(heights) + footer + gap * (len(heights) - 1)
        self.fig = plt.figure(figsize=(W, self.h), dpi=DPI, facecolor="white")
        self.axes = []
        top = self.h - header
        for hh in heights:
            ax = self.fig.add_axes([LEFT / W, (top - hh) / self.h, (W - LEFT - right) / W, hh / self.h])
            self._pane(ax)
            self.axes.append(ax)
            top -= hh + gap
        for ax in self.axes[:-1]:
            ax.tick_params(labelbottom=False)
        self._tags: dict = {}

    @staticmethod
    def _pane(ax):
        ax.set_facecolor("white")
        for sp in ax.spines.values():
            sp.set_color(LINE)
            sp.set_linewidth(0.8)
        ax.yaxis.tick_right()
        ax.tick_params(colors=MUTED, labelsize=7.6, length=0, pad=4)
        ax.grid(color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)

    def text_run(self, x_in: float, y_in: float, parts: list[tuple], size: float = 8) -> float:
        """(글자, 색, 옵션) 조각을 왼쪽부터 이어 쓴다. y_in 은 위에서부터 인치. 끝 x(인치)를 돌려준다.

        글자 대신 "─" 를 주면 그 색의 범례 선, "■" 는 범례 네모.
        """
        r = self.fig.canvas.get_renderer()
        for p in parts:
            txt, col = p[0], p[1]
            opt = p[2] if len(p) > 2 else {}
            y = 1 - y_in / self.h
            if txt in ("─", "■"):
                h = 0.022 if txt == "─" else 0.075
                self.fig.add_artist(Rectangle((x_in / W, y - h / 2 / self.h), 0.13 / W if txt == "─" else 0.075 / W,
                                              h / self.h, color=col, lw=0, transform=self.fig.transFigure))
                x_in += 0.175 if txt == "─" else 0.115
                continue
            t = self.fig.text(x_in / W, y, txt, color=col, fontsize=opt.get("size", size),
                              weight=opt.get("weight", "medium"), va="center", ha="left")
            x_in += t.get_window_extent(r).width / self.fig.dpi + opt.get("gap", 0.07)
        return x_in

    def tag(self, ax, y: float, text: str, color: str, first: bool = False):
        """오른쪽 축 위 꼬리표. 겹치면 save() 에서 벌린다. first=True 는 자리를 지킨다(현재가)."""
        self._tags.setdefault(ax, []).append([y, text, color, first])

    def _draw_tags(self):
        hh = 0.15  # 꼬리표 높이(인치)
        for ax, tags in self._tags.items():
            lo, hi = ax.get_ylim()
            box = ax.get_position()
            pane_h = box.height * self.h
            items = [[(y - lo) / (hi - lo) * pane_h, t, c, f] for y, t, c, f in tags]
            items = [i for i in items if -0.02 <= i[0] <= pane_h + 0.02]
            items.sort(key=lambda i: i[0])
            fixed = next((k for k, i in enumerate(items) if i[3]), 0)
            for k in range(fixed + 1, len(items)):
                items[k][0] = max(items[k][0], items[k - 1][0] + hh + 0.01)
            for k in range(fixed - 1, -1, -1):
                items[k][0] = min(items[k][0], items[k + 1][0] - hh - 0.01)
            locs = [v for v in ax.yaxis.get_majorticklocs() if lo <= v <= hi]  # 꼬리표에 가려질 축 숫자는 숨긴다
            labels = ax.yaxis.get_major_formatter().format_ticks(locs)
            hidden = [any(abs((v - lo) / (hi - lo) * pane_h - i[0]) < hh * 0.95 for i in items) for v in locs]
            ax.set_yticks(locs, ["" if h else t for t, h in zip(labels, hidden)])
            x0 = box.x1 * W
            for y, text, color, _f in items:
                yy = box.y0 * self.h + y
                self.fig.add_artist(FancyBboxPatch(
                    (x0 + 0.02, yy - hh / 2), W - x0 - 0.05, hh, boxstyle="round,pad=0,rounding_size=0.025",
                    fc=color, ec="none", transform=self.fig.dpi_scale_trans, zorder=20))
                self.fig.text((x0 + (W - x0) / 2 - 0.005) / W, yy / self.h, text, color="white", fontsize=7.4,
                              weight="bold", ha="center", va="center_baseline", zorder=21)

    def watermark(self, ax):
        ax.text(0.5, 0.5, BRAND, transform=ax.transAxes, fontsize=15, weight="bold", color=INK, alpha=0.05,
                ha="center", va="center", zorder=0.5)

    def save(self, path: Path) -> Path:
        self._draw_tags()
        self.fig.savefig(path, facecolor=self.fig.get_facecolor())
        plt.close(self.fig)
        return path


def price_axis(ax, nbins: int = 6, fmt=lambda v, _: f"{v:,.0f}"):
    ax.yaxis.set_major_locator(MaxNLocator(nbins, prune="both"))
    ax.yaxis.set_major_formatter(FuncFormatter(fmt))


def date_ticks(ax, days: list[str]):
    """달이 바뀌는 자리에 'N월'(1월은 연도). 기간이 짧으면 그 사이에 날짜도."""
    n = len(days)
    months = [i for i in range(1, n) if days[i][:6] != days[i - 1][:6]]
    months = [i for i in months if n * 0.02 < i < n * 0.98]
    gap = max(1, n // 11)
    ticks: dict[int, str] = {}
    for i in months:
        if all(abs(i - j) >= gap for j in ticks):
            ticks[i] = f"{days[i][:4]}년" if days[i][4:6] == "01" else f"{int(days[i][4:6])}월"
    if n <= 70:
        step = max(3, n // 8)
        for i in range(step // 2, n - 1, step):
            if all(abs(i - j) >= step * 0.6 for j in ticks):
                ticks[i] = f"{int(days[i][4:6])}.{int(days[i][6:])}"
    xs = sorted(ticks)
    ax.set_xticks(xs)
    ax.set_xticklabels([ticks[i] for i in xs])
    for i, lab in zip(xs, ax.get_xticklabels()):
        if i in months:
            lab.set_color(INK)
            lab.set_weight("bold")


def candles(ax, rows, up=UP, down=DOWN, width: float = 0.72, wick: float | None = None):
    """rows: (날짜, 시, 고, 저, 종, 거래량)"""
    n = len(rows)
    wick = wick or (0.7 if n > 100 else 1.0)
    lo, hi = min(r[3] for r in rows), max(r[2] for r in rows)
    thin = (hi - lo) * 0.0025 or 1
    for sel, col in ((lambda r: r[4] >= r[1], up), (lambda r: r[4] < r[1], down)):
        idx = [i for i, r in enumerate(rows) if sel(r)]
        ax.vlines(idx, [rows[i][3] for i in idx], [rows[i][2] for i in idx], color=col, linewidth=wick, zorder=3)
        ax.bar(idx, [max(abs(rows[i][4] - rows[i][1]), thin) for i in idx],
               bottom=[min(rows[i][1], rows[i][4]) for i in idx], width=width, color=col, linewidth=0, zorder=3.1)
