"""발행 기록 병합: 이번 실행의 기록(mine)을 원격 최신 기록(target)에 합친다. URL 기준 중복 제거."""
import json
import sys

mine_path, target_path = sys.argv[1], sys.argv[2]
mine = json.load(open(mine_path))
try:
    target = json.load(open(target_path))
except (FileNotFoundError, json.JSONDecodeError):
    target = []
seen = {(e.get("url"), e.get("code"), e.get("date")) for e in target}
for e in mine:
    key = (e.get("url"), e.get("code"), e.get("date"))
    if key not in seen:
        target.append(e)
        seen.add(key)
with open(target_path, "w") as f:
    json.dump(target[-500:], f, ensure_ascii=False, indent=1)
