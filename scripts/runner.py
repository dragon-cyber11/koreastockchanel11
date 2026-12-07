"""하루 종일 떠 있으면서 정해진 시각마다 글을 하나씩 올리는 실행기.

GitHub 예약 실행(cron)은 이 계정에서 몇 시간씩 빠지기 일쑤라, 예약은 '하루 중
아무 때나 한 번이라도 깨워 주는' 용도로만 쓴다. 깨어난 실행기는:

  - 지금까지 지났어야 할 발행 횟수(SLOTS 중 지난 것)보다 오늘 올린 글이 적으면 하나 올린다.
  - 밀린 게 여러 개면 MIN_GAP 분 간격을 두고 차례로 따라잡는다.
  - 오늘 몫(len(SLOTS))을 다 채우거나 마감 시각이 지나면 끝낸다.
  - GitHub 잡 최대 시간(6시간) 전에 자기 자신을 새로 띄우고 끝낸다.
  - 이미 다른 실행기가 돌고 있으면 바로 끝낸다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".state" / "posted.json"

SLOTS = ["09:10", "09:50", "10:30", "11:10", "11:50", "12:30", "13:10", "13:50", "14:30", "15:10"]
END = "15:50"          # 이 시각이 지나면 밀린 게 있어도 그날은 끝
MIN_GAP = 15           # 따라잡을 때 글 사이 최소 간격(분)
MAX_RUN = 5 * 60 + 30  # 이만큼 돌면 새 실행기를 띄우고 종료(분)
MAX_FAILS = 3

BRANCH = os.environ.get("GITHUB_REF_NAME", "main")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")


def now() -> datetime:
    return datetime.now(KST)


def log(msg: str):
    print(f"[runner {now():%H:%M:%S}] {msg}", flush=True)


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
        # 동시에 깨어난 경우 둘 다 물러나지 않도록, 먼저 시작한(번호가 작은) 실행기만 남긴다
        if rid != RUN_ID and event in ("schedule", "workflow_dispatch") and \
                (not RUN_ID or int(rid) < int(RUN_ID)):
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
    return [e for e in items if e.get("date") == today and e.get("visibility") == "public"]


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


def relaunch():
    if REPO:
        log("최대 실행 시간에 가까워 새 실행기를 띄우고 종료합니다")
        sh("gh", "workflow", "run", "post.yml", "--repo", REPO, "--ref", BRANCH, "-f", "mode=runner", check=False)


def main():
    if now().weekday() >= 5:
        log("주말이라 종료")
        return
    if other_runner_active():
        log("이미 다른 실행기가 돌고 있어 종료")
        return

    started = time.monotonic()
    last_post: float | None = None  # 아직 안 올렸으면 간격 제한 없음
    fails = 0
    while True:
        t = now()
        if t.strftime("%H:%M") > END:
            log("오늘 발행 시간이 끝나 종료")
            return
        posted = len(today_posts())
        if posted >= len(SLOTS):
            log(f"오늘 {posted}개 다 올려서 종료")
            return
        if (time.monotonic() - started) / 60 > MAX_RUN:
            relaunch()
            return

        due = due_count(t)
        gap_ok = last_post is None or time.monotonic() - last_post >= MIN_GAP * 60
        if posted < due and gap_ok:
            log(f"발행 차례: 지금까지 {due}개 예정, 올린 것 {posted}개")
            sh("git", "reset", "-q", "--hard", f"origin/{BRANCH}", check=False)
            p = subprocess.run([sys.executable, "main.py"], cwd=ROOT)
            if p.returncode == 3:
                log("휴장일로 판단해 종료")
                return
            if p.returncode == 0:
                save_state()
                last_post = time.monotonic()
                fails = 0
            else:
                fails += 1
                log(f"발행 실패 ({fails}/{MAX_FAILS})")
                if fails >= MAX_FAILS:
                    raise SystemExit("연속 실패로 중단합니다. 로그를 확인하세요.")
                time.sleep(5 * 60)
                continue
        time.sleep(60)


if __name__ == "__main__":
    main()
