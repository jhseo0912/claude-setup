# 세션 기록(jsonl)에서 사람이 직접 친 말과 그 직후 세션의 답 앞부분만 시각과 함께 뽑는다. 실행: python -I session_usermsgs.py <jsonl> <시작 UTC HH:MM> [답 글자 수=300]
import json, sys
from datetime import datetime

path, since = sys.argv[1], sys.argv[2]
n_ans = int(sys.argv[3]) if len(sys.argv) > 3 else 300
want_answer = False
for line in open(path, encoding="utf-8", errors="replace"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    ts = e.get("timestamp")
    if not ts or e.get("type") not in ("user", "assistant"):
        continue
    t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if t.strftime("%Y-%m-%d %H:%M") < "2026-11-12 " + since:
        continue
    c = e.get("message", {}).get("content")
    texts = [c] if isinstance(c, str) else [x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text"] if isinstance(c, list) else []
    text = "\n".join(x for x in texts if x)
    if not text.strip():
        continue
    if e["type"] == "user":
        # 카드, 알림, 시스템 알림은 빼고 사람이 친 말만
        body = text
        while "<system-reminder>" in body and "</system-reminder>" in body:
            a, b = body.index("<system-reminder>"), body.index("</system-reminder>") + len("</system-reminder>")
            body = body[:a] + body[b:]
        body = body.strip()
        if not body or "cross-session-message" in body or "task-notification" in body or body.startswith("Another Claude session"):
            want_answer = False
            continue
        print(f"\n[{t.strftime('%H:%M:%S')}Z 사람] {body[:600]}")
        want_answer = True
    elif want_answer:
        print(f"[{t.strftime('%H:%M:%S')}Z 답] {' '.join(text.split())[:n_ans]}")
        want_answer = False
