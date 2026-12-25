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

from ystock import ai, charts, naver, render, titles

ROOT = Path(__file__).parent
STATE = ROOT / ".state" / "posted.json"
OUT = ROOT / "out"
REPOST_DAYS = int(os.environ.get("REPOST_DAYS", "3"))  # 같은 종목은 N일 안에 다시 안 올림
THEME_REPOST_DAYS = 14  # 휴장일 테마 글: 같은 테마는 N일 안에 다시 안 올림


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
    ap.add_argument("--market", action="store_true", help="오늘의 증시 마감 시황 글")
    ap.add_argument("--weekly", action="store_true", help="주간 인기 종목 글 (주말엔 자동)")
    ap.add_argument("--theme", action="store_true", help="최근 강세 테마 글 (평일 휴장일엔 자동)")
    ap.add_argument("--daily", action="store_true", help="주말·휴장일에도 일간 핫이슈 글로")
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

    if args.market:
        return market_post(args)
    from ystock import weekly
    weekly_mode = args.weekly or (weekly.is_weekend() and not args.daily)
    if args.theme:
        return theme_post(args)
    if not (weekly_mode or args.code or args.daily or args.force) \
            and naver.last_trading_day() != render.today().replace("-", ""):
        if datetime.now(render.KST).strftime("%H:%M") < "09:20":
            print("[대기] 오늘 거래 데이터가 아직 없습니다. 휴장일인지 09:20 이후 다시 확인합니다.")
            sys.exit(6)  # runner.py 가 잠시 뒤 다시 하는 코드
        print("[휴장일] 최근 강세 테마 글로 대신합니다", flush=True)
        return theme_post(args)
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
    facts = "\n".join([f"{d.name} 현재가 {d.price:,}원 등락률 {d.change_pct:+.2f}%",
                       f"이번 주 등락률 {d.extra['weekly']['change_pct']:+.2f}%" if weekly_mode else "",
                       *analysis["summary"], analysis["move_reason"], analysis["outlook"], *analysis["points"],
                       *analysis["risks"]])
    title, style = titles.make("weekly" if weekly_mode else "stock", d.name, facts, state,
                               analysis.get("title_keyword", ""), ai.available())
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

    url = publish_any(title, html, images, analysis["tags"], args.visibility)
    print(f"[발행] {url}", flush=True)
    state.append({"code": code, "name": d.name, "date": render.today(), "url": url,
                  "visibility": args.visibility, "title": title, "title_style": style})
    save_state(state)


def publish_any(title: str, html: str, images: dict, tags: list[str], visibility: str) -> str:
    """요청 방식 → (쿠키 만료 + 카카오 계정 있음 / 요청 방식 오류) 브라우저 방식. 로그인 실패는 종료 코드 4."""
    from ystock import tistory
    try:
        try:
            return tistory.publish_requests(title, html, images, tags, visibility=visibility)
        except tistory.LoginError:
            if not (os.environ.get("KAKAO_ID") and os.environ.get("KAKAO_PW")):
                raise
            print("[발행] 쿠키 만료 → 카카오 계정으로 로그인해서 브라우저로 발행", flush=True)
            return tistory.publish(title, html, images, tags, visibility=visibility)
        except tistory.PublishUncertain:
            raise  # 이미 올라갔을 수 있으므로 다시 올리지 않는다 (중복 방지)
        except Exception as e:  # noqa: BLE001
            print(f"[발행] 요청 방식 실패({type(e).__name__}: {str(e)[:150]}), 브라우저로 다시 시도", flush=True)
            return tistory.publish(title, html, images, tags, visibility=visibility)
    except tistory.LoginError as e:
        print(f"[로그인 실패] {e}", flush=True)
        sys.exit(4)


def theme_post(args):
    """평일 휴장일: 최근 5거래일 강세 테마를 하나 골라 글을 올린다. 같은 테마는 THEME_REPOST_DAYS 일 안에 다시 안 올림."""
    from ystock import theme_post as tp, theme_rank
    state = load_state()
    cutoff = (datetime.now(render.KST) - timedelta(days=THEME_REPOST_DAYS)).strftime("%Y-%m-%d")
    done = {int(s_["code"][len(tp.PREFIX):]) for s_ in state
            if s_.get("code", "").startswith(tp.PREFIX) and s_["date"] >= cutoff and s_.get("visibility") == "public"}
    t = theme_rank.pick(done)
    if not t:
        print("[테마] 새로 올릴 테마가 없습니다.")
        sys.exit(3)
    print(f"[테마] {t['name']} 5일 평균 {t['d5']:+.1f}% ({t['rank']}위, {len(t['stocks'])}종목)", flush=True)
    tp.enrich(t)
    if ai.available():
        a = tp.analyze(t)
    elif args.dry_run:
        a = tp.placeholder()
    else:
        sys.exit("AI 토큰이 없어 테마 글을 발행하지 않습니다.")
    workdir = OUT / f"{render.today()}_theme{t['no']}"
    images = tp.build_images(t, a, workdir)
    public = [s_ for s_ in state if s_.get("visibility") == "public"
              and s_.get("url", "").rstrip("/").split("/")[-1].isdigit()]
    posts = {s_["code"]: s_ for s_ in public}  # 같은 종목은 가장 최근 글
    others = [s_ for s_ in public if s_["date"] == render.today()][-5:]
    facts = "\n".join([f"{t['name']} 테마 5거래일 평균 {t['d5']:+.1f}%, 오른 종목 {t['up5']}개 / {len(t['stocks'])}개",
                       *a["summary"], a["why"], a["outlook"], *a["risks"]])
    title, style = titles.make("theme", t["name"], facts, state, a["title_keyword"], ai.available())
    html = tp.body(t, a, set(images), posts, others)
    (workdir / "post.html").write_text(html)
    (workdir / "preview.html").write_text(render.preview_page(title, html, images))
    print(f"[미리보기] {workdir / 'preview.html'}", flush=True)
    if args.dry_run:
        return
    url = publish_any(title, html, images, a["tags"], args.visibility)
    print(f"[발행] {url}", flush=True)
    state.append({"code": tp.code_of(t), "name": f"{t['name']} 테마", "date": render.today(), "url": url,
                  "visibility": args.visibility, "title": title, "title_style": style})
    save_state(state)


def market_post(args):
    from ystock import market
    state = load_state()
    if any(s_.get("code") == market.CODE and s_.get("date") == render.today() for s_ in state) and not args.force:
        print("[시황] 오늘 시황 글은 이미 올렸습니다.")
        return
    m = market.collect()
    last = m["index"]["KOSPI"]["daily"][-1][0] if m["index"]["KOSPI"]["daily"] else ""
    if last != render.today().replace("-", "") and not (args.force or args.dry_run):
        print(f"[시황] 오늘 장이 열리지 않았습니다 (마지막 거래일 {last}).")
        sys.exit(3)
    if ai.available():
        a = market.analyze(m)
    elif args.dry_run:
        a = {"title_keyword": "", "summary": ["(미리보기)"], "comment": "(미리보기)", "flow": "(미리보기)",
             "themes": "(미리보기)", "tomorrow": ["(미리보기)"], "tags": ["증시 마감", "코스피", "코스닥"]}
    else:
        sys.exit("AI 토큰이 없어 시황 글을 발행하지 않습니다.")
    workdir = OUT / f"{render.today()}_market"
    workdir.mkdir(parents=True, exist_ok=True)
    images = {"thumb": market.thumbnail(m, a["title_keyword"], workdir / "thumb.png")}
    ic = market.index_chart(m, workdir / "index.png")
    if ic:
        images["index"] = ic
    posts = [s_ for s_ in state if s_.get("date") == render.today() and s_.get("code") != market.CODE
             and s_.get("visibility") == "public" and s_.get("url", "").rstrip("/").split("/")[-1].isdigit()]
    now = datetime.now(render.KST)
    ix = m["index"].values()
    facts = "\n".join([*(f"{x['name']} {x['close']} ({x['pct']:+.2f}%), 상승 {x['rise']} 하락 {x['fall']}종목, "
                         f"개인 {x['personal']:+,}억 외국인 {x['foreign']:+,}억 기관 {x['organ']:+,}억" for x in ix),
                       *a["summary"], a["comment"], a["flow"], a["themes"], *a["tomorrow"]])
    title, style = titles.make("market", f"{now.month}월 {now.day}일", facts, state, a["title_keyword"], ai.available())
    html = market.body(m, a, set(images), posts)
    (workdir / "post.html").write_text(html)
    (workdir / "preview.html").write_text(render.preview_page(title, html, images))
    print(f"[미리보기] {workdir / 'preview.html'}", flush=True)
    if args.dry_run:
        return
    url = publish_any(title, html, images, a["tags"], args.visibility)
    print(f"[발행] {url}", flush=True)
    state.append({"code": market.CODE, "name": "증시 마감 시황", "date": render.today(), "url": url,
                  "visibility": args.visibility, "title": title, "title_style": style})
    save_state(state)


if __name__ == "__main__":
    main()
