"""ystock77 티스토리 자동 포스팅.

사용법:
  python main.py --dry-run              # 종목 골라서 글만 만들고 out/ 에 미리보기 저장
  python main.py --dry-run --code 005930
  python main.py                        # 실제 발행 (공개)
  python main.py --visibility private   # 비공개로 발행 (첫 시험용)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from ystock import ai, charts, naver, render

ROOT = Path(__file__).parent
STATE = ROOT / ".state" / "posted.json"
OUT = ROOT / "out"
REPOST_DAYS = int(os.environ.get("REPOST_DAYS", "3"))  # 같은 종목은 N일 안에 다시 안 올림


def load_state() -> list[dict]:
    if STATE.exists():
        return json.loads(STATE.read_text())
    return []


def save_state(items: list[dict]):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-500:], ensure_ascii=False, indent=1))
    tmp.replace(STATE)


def recently_posted(state: list[dict]) -> set[str]:
    cutoff = (datetime.now(render.KST) - timedelta(days=REPOST_DAYS)).strftime("%Y-%m-%d")
    return {s["code"] for s in state if s["date"] >= cutoff}


def pick(state: list[dict], weekly_mode: bool = False) -> naver.Candidate:
    skip = recently_posted(state)
    if weekly_mode:
        from ystock import weekly  # noqa: F811
        cands = weekly.candidates()
    else:
        cands = naver.hot_candidates()
    for c in cands:
        if c.code not in skip:
            return c
    raise SystemExit("올릴 만한 새 종목이 없습니다 (모두 최근에 올림).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="발행하지 않고 out/ 에 미리보기만")
    ap.add_argument("--code", help="종목코드 지정 (생략 시 핫이슈 종목 자동 선택)")
    ap.add_argument("--weekly", action="store_true", help="주간 인기 종목 글 (주말엔 자동)")
    ap.add_argument("--daily", action="store_true", help="주말에도 일간 핫이슈 글로")
    ap.add_argument("--force", action="store_true", help="휴장일 확인을 건너뛰고 발행")
    ap.add_argument("--visibility", default=os.environ.get("POST_VISIBILITY", "public"),
                    choices=["public", "private"])
    ap.add_argument("--check-login", action="store_true", help="티스토리 로그인만 확인")
    args = ap.parse_args()
    if args.check_login:
        from ystock import tistory
        kakao = bool(os.environ.get("KAKAO_ID") and os.environ.get("KAKAO_PW"))
        try:
            if tistory.check_login_requests():
                sys.exit(0)
            if kakao:
                print("[로그인 확인] 쿠키는 만료됐지만 카카오 계정으로 다시 로그인해서 발행합니다", flush=True)
                sys.exit(0)
            sys.exit(4)
        except Exception as e:  # noqa: BLE001 - 접속 자체가 안 됨(이 서버 IP 차단 등)
            if isinstance(e, SystemExit):
                raise
            print(f"[로그인 확인] 티스토리 접속 실패: {type(e).__name__}", flush=True)
            sys.exit(5)  # runner.py 가 '다른 서버(IP)로 다시' 로 알아보는 코드

    from ystock import weekly
    weekly_mode = args.weekly or (weekly.is_weekend() and not args.daily)
    state = load_state()
    if args.code:
        code, reason = args.code, "직접 지정"
    else:
        c = pick(state, weekly_mode)
        code, reason = c.code, f"{c.source} ({c.change_pct:+.2f}%, 거래대금 {c.trading_value_eok:,.0f}억)"
    print(f"[선정] {code} - {reason}", flush=True)

    d = naver.fetch(code)
    last_day = d.daily[-1][0] if d.daily else ""
    today8 = render.today().replace("-", "")
    if weekly_mode:
        d.extra["weekly"] = weekly.stats_for(code)
        if not d.extra["weekly"]:
            sys.exit("주간 데이터를 만들지 못했습니다.")
        print(f"[주간] {d.extra['weekly']['start']}~{d.extra['weekly']['end']} "
              f"{d.extra['weekly']['change_pct']:+.2f}%", flush=True)
    elif last_day != today8 and not (args.code or args.dry_run or args.force):
        print(f"[건너뜀] 오늘({today8}) 거래 데이터가 없습니다 (마지막 거래일 {last_day}). 휴장일로 보고 발행하지 않습니다.")
        sys.exit(3)  # runner.py 가 휴장일로 알아보고 멈추는 코드
    print(f"[데이터] {d.name} {d.price:,}원 {d.change_pct:+.2f}% 시총 {d.market_cap_text} "
          f"{d.market} {d.market_cap_rank}위 업종 {d.industry_name}", flush=True)

    workdir = OUT / f"{render.today()}_{code}"
    from ystock import indicators, themes
    d.extra["indicators"] = indicators.compute(d)
    d.extra["themes"] = themes.for_stock(code)
    images = charts.build_all(d, workdir)

    if ai.available():
        analysis = ai.analyze(d)
    elif args.dry_run:
        analysis = ai.placeholder(d)
    else:
        sys.exit("CLAUDE_CODE_OAUTH_TOKEN(또는 ANTHROPIC_API_KEY)이 없어 발행하지 않습니다 "
                 "(AI 분석 없는 글은 올리지 않음).")
    print(f"[AI] {analysis['opinion']} / {analysis['score']}점", flush=True)

    analysis["score"] = d.extra["indicators"]["total"]  # 점수는 코드 계산값으로 통일
    if analysis.get("move_reason", "").startswith("(미리보기"):
        thumb_score = None
    else:
        thumb_score = analysis["score"]
    images["thumb"] = charts.thumbnail(d, analysis.get("title_keyword", ""), thumb_score,
                                       render.today(), workdir / "thumb.png")
    prior = [s_ for s_ in state if s_.get("code") == code and s_.get("visibility") == "public"
             and s_.get("url", "").rstrip("/").split("/")[-1].isdigit()]
    title = render.title(d, analysis.get("title_keyword", ""))
    others = [s_ for s_ in state if s_.get("date") == render.today() and s_.get("code") != code
              and s_.get("visibility") == "public"
              and s_.get("url", "").rstrip("/").split("/")[-1].isdigit()][-5:]
    html = render.body(d, analysis, set(images), prior, others)
    (workdir / "post.html").write_text(html)
    (workdir / "preview.html").write_text(render.preview_page(title, html, images))
    (workdir / "meta.json").write_text(json.dumps(
        {"title": title, "tags": analysis["tags"], "analysis": analysis}, ensure_ascii=False, indent=1))
    print(f"[미리보기] {workdir / 'preview.html'}", flush=True)

    if args.dry_run:
        return

    from ystock import tistory  # Playwright는 실제 발행 때만 필요
    try:
        try:
            url = tistory.publish_requests(title, html, images, analysis["tags"], visibility=args.visibility)
        except tistory.LoginError:
            if not (os.environ.get("KAKAO_ID") and os.environ.get("KAKAO_PW")):
                raise
            print("[발행] 쿠키 만료 → 카카오 계정으로 로그인해서 브라우저로 발행", flush=True)
            url = tistory.publish(title, html, images, analysis["tags"], visibility=args.visibility)
        except Exception as e:  # noqa: BLE001 - 요청 방식이 안 되면 브라우저로
            print(f"[발행] 요청 방식 실패({type(e).__name__}: {str(e)[:150]}), 브라우저로 다시 시도", flush=True)
            url = tistory.publish(title, html, images, analysis["tags"], visibility=args.visibility)
    except tistory.LoginError as e:
        print(f"[로그인 실패] {e}", flush=True)
        sys.exit(4)  # runner.py 가 로그인 문제로 알아보는 코드
    print(f"[발행] {url}", flush=True)
    state.append({"code": code, "name": d.name, "date": render.today(), "url": url,
                  "visibility": args.visibility, "title": title})
    save_state(state)


if __name__ == "__main__":
    main()
