# 모든 세션 기록에서 사람이 직접 친 말 가운데 낱말이 든 것을 시각, 세션 파일과 함께 찾는다. 실행: python -I find_rep_words.py <기록 폴더> <UTC 시작 YYYY-MM-DDTHH:MM> <UTC 끝> <낱말> [낱말...]
import glob, json, os, sys

folder, t0, t1, words = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
hits = []
for path in glob.glob(os.path.join(folder, "*.jsonl")):
    title = ""
    for line in open(path, encoding="utf-8", errors="replace"):
        if '"type":"user"' not in line and '"type": "user"' not in line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        ts = e.get("timestamp", "")
        if not (t0 <= ts[:16] <= t1):
            continue
        c = e.get("message", {}).get("content")
        texts = [c] if isinstance(c, str) else [x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text"] if isinstance(c, list) else []
        body = "\n".join(t for t in texts if t)
        while "<system-reminder>" in body and "</system-reminder>" in body:
            a, b = body.index("<system-reminder>"), body.index("</system-reminder>") + len("</system-reminder>")
            body = body[:a] + body[b:]
        body = body.strip()
        if not body or "cross-session-message" in body or "task-notification" in body or body.startswith("This session is being continued"):
            continue
        if len(body) > 1500:      # 붙여넣기나 스킬 본문은 뺌
            continue
        if any(w in body for w in words):
            hits.append((ts, os.path.basename(path)[:8], " ".join(body.split())[:400]))
for ts, f, body in sorted(hits):
    print(f"{ts[11:19]}Z {f} | {body}")
print(f"건수 {len(hits)}")
