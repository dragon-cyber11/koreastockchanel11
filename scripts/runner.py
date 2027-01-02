"""계속 떠 있으면서 평일 정해진 시각마다 글을 하나씩 올리는 실행기.

GitHub 예약 실행(cron)은 이 계정에서 몇 시간씩 늦거나 빠진다. 그래서:

  - 실행기는 하루가 끝나도 종료하지 않고 다음 날까지 기다린다.
  - GitHub 잡 최대 시간(6시간)에 닿기 전에 다음 실행기를 직접 띄우고(handoff) 끝낸다.
    → 한 번 시작되면 예약 실행 없이도 계속 이어진다.
  - 예약 실행은 사슬이 끊겼을 때 다시 잇는 비상용이다. 이미 실행기가 돌고 있으면 바로 끝난다.

주말(토·일)에는 같은 시각에 '주간 인기 종목'(이번 주 상승률 상위) 글을 올린다 (main.py 가 알아서 판단).
평일 휴장일(연휴)에는 '최근 강세 테마' 글을 올린다.

발행 규칙:
  - 지금까지 지났어야 할 발행 횟수(SLOTS 중 지난 것)보다 오늘 올린 글이 적으면 하나 올린다.
  - 밀린 게 여러 개면 MIN_GAP 분 간격으로 따라잡는다. END 가 지나면 그날은 끝.
  - 로그인 실패(쿠키 만료 등): 시크릿은 잡이 시작될 때만 읽히므로, 잠시 기다렸다가
    새 실행기를 띄워 새 시크릿으로 다시 시도한다.
  - GitHub 서버 중에는 티스토리에 아예 접속이 안 되는 곳이 있다. 그런 서버에 걸리면 낮이든 밤이든 몇 분 안에
    다른 서버로 넘긴다. (2027-01-01 새벽, 접속 안 되는 서버에서 5시간 반을 버티다 로그인이 풀린 적이 있다)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ystock import session  # noqa: E402

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".state" / "posted.json"

SLOTS = ["09:05", "09:30", "09:55", "10:20", "10:45", "11:10", "11:35", "12:00", "12:25", "12:50", "13:15", "13:40", "14:05", "14:30", "14:55"]  # 하루 15개, 25분 간격
END = "21:00"           # 이 시각이 지나면 밀린 게 있어도 그날은 끝 (로그인 늦게 복구돼도 그날 몫 채움)
MIN_GAP = 5             # 밀린 글을 따라잡을 때 글 사이 최소 간격(분)
MAX_RUN = 5 * 60 + 30   # 이만큼 돌면 다음 실행기를 띄우고 종료(분)
LOGIN_RETRY = 5         # 로그인 실패 시 이만큼 기다렸다가 새 실행기(새 서버·IP)로 재시도(분)
LOGIN_RETRY_LONG = 10   # 여러 번 실패하면 이 간격으로
MAX_FAILS = 3           # 하루에 이만큼 연속 실패하면 그날은 쉼
KEEPALIVE = 10          # 이 간격(분)마다 티스토리 세션을 살려 둠
BLOCKED_LIMIT = 3       # 티스토리 접속이 연속으로 이만큼 안 되면(1분 간격 확인) 다른 서버로 넘김
BLOCKED_LIMIT_LONG = 10  # 서버를 여러 번 바꿔도 안 되면(티스토리 장애) 이만큼 기다렸다가 넘김

BRANCH = os.environ.get("GITHUB_REF_NAME", "main")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")
# "이전 실행기 id[:재시도 횟수[:따라잡기 날짜]]"
HANDOFF_FROM, _tries, _catchup = (os.environ.get("HANDOFF_FROM", "") + "::").split(":")[:3]
LOGIN_TRIES = int(_tries or 0)                      # 로그인·접속 실패로 실행기를 연달아 바꾼 횟수
CATCHUP_DATE = os.environ.get("CATCHUP_DATE", "") or _catchup  # 이 날짜(KST)는 시간 상관없이 하루 몫을 바로 채움
MARKET_POST = os.environ.get("MARKET_POST", "1") != "0"  # 평일 장 마감 시황 글 (끄려면 변수 MARKET_POST=0)
CATCHUP_GAP = 3                                      # 그때 글 사이 간격(분)


def now() -> datetime:
    return datetime.now(KST)


def log(msg: str):
    print(f"[runner {now():%m-%d %H:%M:%S}] {msg}", flush=True)


def sh(*args: str, check=True) -> str:
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} 실패: {p.stderr.strip()[-400:]}")
    return p.stdout.strip()


def other_runner_active() -> bool:
    if not REPO:
        return False
    out = sh("gh", "run", "list", "--repo", REPO, "--workflow", "post.yml", "--status", "in_progress",
             "--json", "databaseId,event", "--jq", ".[] | \"\\(.databaseId) \\(.event)\"", check=False)
    for line in out.splitlines():
        rid, _, event = line.partition(" ")
        if rid in (RUN_ID, HANDOFF_FROM) or event not in ("schedule", "workflow_dispatch"):
            continue
        # 동시에 깨어난 경우 둘 다 물러나지 않도록, 먼저 시작한(번호가 작은) 실행기만 남긴다
        if not RUN_ID or int(rid) < int(RUN_ID):
            return True
    return False


def today_posts() -> list[dict]:
    sh("git", "fetch", "-q", "origin", BRANCH, check=False)
    raw = sh("git", "show", f"origin/{BRANCH}:.state/posted.json", check=False)
    try:
        items = json.loads(raw) if raw else json.loads(STATE.read_text())
    except (json.JSONDecodeError, FileNotFoundError):
        items = []
    today = now().strftime("%Y-%m-%d")
    return [e for e in items if e.get("date") == today and e.get("visibility") == "public"
            and e.get("code") != "MARKET"]


def due_count(t: datetime) -> int:
    hm = t.strftime("%H:%M")
    return sum(1 for s in SLOTS if s <= hm)


def save_state():
    """main.py 가 쓴 .state/posted.json 을 원격 최신본에 합쳐서 푸시."""
    mine = Path("/tmp/mine.json")
    mine.write_text(STATE.read_text())
    for i in range(5):
        sh("git", "fetch", "-q", "origin", BRANCH)
        sh("git", "reset", "-q", "--hard", f"origin/{BRANCH}")
        sh(sys.executable, "scripts/merge_state.py", str(mine), str(STATE))
        sh("git", "add", ".state/posted.json")
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
            return
        sh("git", "commit", "-q", "-m", f"posted: {now():%Y-%m-%d %H:%M} 발행 기록")
        if subprocess.run(["git", "push", "-q", "origin", f"HEAD:{BRANCH}"], cwd=ROOT).returncode == 0:
            return
        time.sleep(3 * (i + 1))
    raise RuntimeError("발행 기록 푸시 실패")


class Keeper:
    """티스토리 세션을 주기적으로 살려 두고, 지금 쓸 쿠키를 TISTORY_COOKIE 로 넘긴다.

    쿠키가 갱신되면 시크릿에도 저장해 다음 실행기가 최신 쿠키로 시작하게 한다.
    로그인이 풀리면 이슈로 알리고, 다시 되면 이슈를 닫는다.
    """

    def __init__(self):
        self.cookie = os.environ.get("TISTORY_COOKIE", "").strip()
        self.alive = False
        self.last = 0.0
        self.saved_at = 0.0
        self.blocked = 0  # 이 서버에서 티스토리 접속이 연속으로 안 된 횟수
        self.tick(force=True, first=True)

    def _check(self) -> tuple[bool, str]:
        # 일반 요청으로 세션 유지 (일부 서버에서 브라우저 접속이 막혀 브라우저는 쓰지 않음)
        return session.keepalive(self.cookie)

    def adopt_fresh(self):
        """main.py 가 브라우저(카카오 재로그인 등)로 새 쿠키를 얻었으면 넘겨받는다."""
        from ystock.tistory import FRESH_COOKIE
        try:
            fresh = FRESH_COOKIE.read_text().strip()
        except (FileNotFoundError, OSError):
            return
        if fresh and session.important_changed(self.cookie, fresh):
            self.cookie = fresh
            os.environ["TISTORY_COOKIE"] = fresh
            saved = session.save_secret(fresh)
            log("브라우저 로그인으로 새 쿠키 확보 → " + ("시크릿에도 저장" if saved else "이 실행기 안에서 사용"))

    def tick(self, force: bool = False, first: bool = False):
        self.adopt_fresh()
        if not force and time.monotonic() - self.last < (1 if self.blocked else KEEPALIVE) * 60:
            return
        self.last = time.monotonic()
        ok, updated = self._check() if self.cookie else (False, "")
        if ok is None:
            self.blocked += 1
            log(f"로그인 세션: 이 서버에서 티스토리 접속 안 됨 (연속 {self.blocked}번)")
            return
        self.blocked = 0
        if first or ok != self.alive:
            log(f"로그인 세션: {'정상' if ok else '풀림 - TISTORY_COOKIE 갱신 필요'}")
            # 서버(IP)에 따라 잠깐 안 되는 경우가 많아, 여러 서버에서 계속 안 될 때만 알림 (메일 폭탄 방지)
            if ok or LOGIN_TRIES >= 6:
                session.alert(logged_out=not ok)
        self.alive = ok
        if ok and session.important_changed(self.cookie, updated):
            urgent = session.parse(self.cookie).get("TSSESSION") != session.parse(updated).get("TSSESSION")
            self.cookie = updated
            os.environ["TISTORY_COOKIE"] = updated
            if urgent or time.monotonic() - self.saved_at > 3600:
                saved = session.save_secret(updated)
                self.saved_at = time.monotonic()
                log("티스토리가 쿠키를 갱신함 → " + ("시크릿에 저장" if saved else
                    "이 실행기 안에서만 사용 (SECRET_WRITE_TOKEN 없음)"))
        elif ok:  # 분석용 쿠키만 바뀜: 이 실행기 안에서만 갱신
            self.cookie = updated
            os.environ["TISTORY_COOKIE"] = updated


def record_universe():
    """평일 장 마감 뒤 그날의 후보 종목을 기록해 둔다 (주말 '주간 인기 종목' 계산용)."""
    from ystock import weekly
    sh("git", "fetch", "-q", "origin", BRANCH, check=False)
    sh("git", "reset", "-q", "--hard", f"origin/{BRANCH}", check=False)
    try:
        if not weekly.record_today():
            return
    except Exception as e:  # noqa: BLE001
        log(f"주간 후보 기록 실패: {e}")
        return
    sh("git", "add", ".state/universe.json", check=False)
    sh("git", "commit", "-q", "-m", f"universe: {now():%Y-%m-%d} 후보 기록", check=False)
    if subprocess.run(["git", "push", "-q", "origin", f"HEAD:{BRANCH}"], cwd=ROOT).returncode == 0:
        log("오늘 후보 종목 기록 (주간 인기 종목용)")


def handoff(reason: str, tries: int = 0):
    log(f"{reason} → 다음 실행기를 띄우고 종료")
    if not REPO:
        return
    tag = f"{RUN_ID}:{tries}:{CATCHUP_DATE}".rstrip(":")
    for i in range(6):  # 여기서 실패하면 사슬이 끊겨 몇 시간 뒤 비상 예약 실행까지 멈추므로 꼭 띄운다
        try:
            sh("gh", "workflow", "run", "post.yml", "--repo", REPO, "--ref", BRANCH,
               "-f", "mode=runner", "-f", f"handoff={tag}")
            return
        except RuntimeError as e:
            log(f"다음 실행기 띄우기 실패 ({i + 1}번째): {str(e)[-200:]}")
            time.sleep(20 * (i + 1))


def login_retry(rc: int):
    """로그인·접속 실패: 시크릿은 잡이 시작될 때만 읽히므로 새 실행기로 넘긴다 (새 쿠키·다른 서버)."""
    wait = LOGIN_RETRY if LOGIN_TRIES < 10 else LOGIN_RETRY_LONG
    why = "로그인 실패" if rc == 4 else "티스토리 접속 실패"
    log(f"{why}. {wait}분 뒤 새 실행기로 다시 시도 ({LOGIN_TRIES + 1}번째)")
    time.sleep(wait * 60)
    handoff("로그인 재시도", LOGIN_TRIES + 1)


def main():
    if other_runner_active():
        log("이미 다른 실행기가 돌고 있어 종료")
        return
    log("실행기 시작")
    keeper = Keeper()

    started = time.monotonic()
    last_post: float | None = None
    skip_day = ""      # 휴장일·연속 실패로 쉬는 날짜
    fails = 0
    recorded = ""      # 주간 후보 기록한 날짜
    market_done = ""   # 시황 글 올린(또는 포기한) 날짜
    market_tries = 0
    while True:
        if (time.monotonic() - started) / 60 > MAX_RUN:
            handoff("최대 실행 시간 도달")
            return

        keeper.tick()
        if keeper.blocked >= (BLOCKED_LIMIT if LOGIN_TRIES < 6 else BLOCKED_LIMIT_LONG):
            # 글 올릴 차례가 아니어도 바로 넘긴다. 오래 접속하지 않으면 로그인이 풀린다.
            handoff("이 서버에서 티스토리 접속이 안 됨", LOGIN_TRIES + 1)
            return
        t = now()
        today = t.strftime("%Y-%m-%d")
        catchup = CATCHUP_DATE == today
        due = len(SLOTS) if catchup else due_count(t)
        gap = CATCHUP_GAP if catchup else MIN_GAP
        if t.weekday() < 5 and t.strftime("%H:%M") >= "15:40" and recorded != today:
            record_universe()
            recorded = today
        # 평일 장 마감 뒤 '증시 마감 시황' 글 1개 (종목 글 15개와 별도). 종목 글이 밀려 있으면 그 뒤에.
        if MARKET_POST and t.weekday() < 5 and market_done != today and t.strftime("%H:%M") >= "15:45" and \
                (len(today_posts()) >= len(SLOTS) or t.strftime("%H:%M") >= "17:30") and skip_day != today:
            log("증시 마감 시황 글 작성")
            sh("git", "reset", "-q", "--hard", f"origin/{BRANCH}", check=False)
            rc = subprocess.run([sys.executable, "main.py", "--check-login"], cwd=ROOT).returncode
            if rc == 0:
                rc = subprocess.run([sys.executable, "main.py", "--market"], cwd=ROOT).returncode
            if rc == 0:
                save_state()
            if rc in (4, 5):
                login_retry(rc)
                return
            if rc in (0, 3) or market_tries >= 2:
                market_done = today
            else:
                market_tries += 1
        if skip_day == today or due == 0 or \
                (t.strftime("%H:%M") > END and not catchup):
            time.sleep(60)
            continue

        posted = len(today_posts())
        gap_ok = last_post is None or time.monotonic() - last_post >= gap * 60
        if posted >= due or not gap_ok:
            time.sleep(30 if catchup else 60)
            continue

        log(f"발행 차례: 지금까지 {due}개 예정, 올린 것 {posted}개" + (" (따라잡기)" if catchup else ""))
        sh("git", "reset", "-q", "--hard", f"origin/{BRANCH}", check=False)
        # 로그인부터 확인: 쿠키가 죽었으면 AI 분석(구독 사용량)을 쓰기 전에 멈춘다
        rc = subprocess.run([sys.executable, "main.py", "--check-login"], cwd=ROOT).returncode
        if rc == 0:
            rc = subprocess.run([sys.executable, "main.py"], cwd=ROOT).returncode
        keeper.tick(force=True)
        if rc == 0:
            save_state()
            last_post = time.monotonic()
            fails = 0
        elif rc == 3:
            log("올릴 글이 없어 오늘은 쉼")
            skip_day = today
        elif rc in (4, 5):
            login_retry(rc)
            return
        elif rc == 6:  # 장 시작 직후라 휴장일인지 아직 모름
            time.sleep(5 * 60)
        else:
            fails += 1
            log(f"발행 실패 ({fails}/{MAX_FAILS})")
            if fails >= MAX_FAILS:
                log("연속 실패로 오늘은 쉽니다. 로그를 확인하세요.")
                skip_day, fails = today, 0
            time.sleep(5 * 60)


if __name__ == "__main__":
    main()
