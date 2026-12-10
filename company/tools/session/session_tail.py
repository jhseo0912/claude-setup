# 세션 기록 파일의 끝에서 명령, 출력, 말을 시각과 함께 뽑는다(장비 지금 상태를 벤치 기록으로 직접 볼 때). 실행: python -I session_tail.py <기록 jsonl> [줄 수=8] [끝에서 읽을 바이트=200000]
import json, os, sys

path = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 8
tail = int(sys.argv[3]) if len(sys.argv) > 3 else 200000
sys.stdout.reconfigure(encoding="utf-8")
with open(path, "rb") as f:
    f.seek(max(0, os.path.getsize(path) - tail))
    data = f.read().decode("utf-8", "replace")
rows = []
for line in data.split("\n"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    ts = e.get("timestamp", "")
    kst = f"{(int(ts[11:13]) + 9) % 24:02d}{ts[13:19]}" if len(ts) >= 19 else "--:--:--"
    c = e.get("message", {}).get("content")
    if not isinstance(c, list):
        continue
    for x in c:
        if not isinstance(x, dict):
            continue
        if x.get("type") == "tool_use":
            i = x.get("input", {})
            rows.append((kst, "명령", " ".join(str(i.get("command") or i.get("file_path") or i.get("message") or "").split())[:260]))
        elif x.get("type") == "tool_result":
            r = x.get("content")
            if isinstance(r, list):
                r = " ".join(y.get("text", "") for y in r if isinstance(y, dict))
            rows.append((kst, "출력", " ".join(str(r).split())[-500:]))
        elif x.get("type") == "text" and e.get("type") == "assistant":
            rows.append((kst, "말", " ".join(x.get("text", "").split())[:260]))
for r in rows[-n:]:
    print(r[0], r[1], r[2])
