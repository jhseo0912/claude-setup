# 카드로 시작한 턴의 채팅 글자 수를 세션마다 센다. 실행: python -I tools/session/monologue_scan.py [날짜 YYYY-MM-DD, 기본 오늘] [상한 글자, 기본 80]
# 대장 확인: 혼잣말, monologue, scan. 맞는 도구 없음(fault_write_scan, section10_scan 은 다른 일)
import json, sys, glob, os, datetime

sys.stdout.reconfigure(encoding="utf-8")

day = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 80
root = os.path.expanduser("~/.claude/projects")


def texts(content):
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []


rows = []
for path in glob.glob(os.path.join(root, "*", "*.jsonl")):
    if datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat() != day:
        continue
    title, turns, over, worst, cur = "", 0, 0, 0, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("customTitle"):
                title = e["customTitle"]
            t = e.get("type")
            c = (e.get("message") or {}).get("content")
            if t == "user" and texts(c):
                if cur is not None:
                    turns += 1
                    worst = max(worst, cur)
                    over += cur > limit
                card = any("<cross-session-message" in x for x in texts(c))
                cur = 0 if (card and str(e.get("timestamp", ""))[:10] == day) else None
            elif t == "assistant" and cur is not None:
                cur += sum(len(x) for x in texts(c))
    if cur is not None:
        turns += 1
        worst = max(worst, cur)
        over += cur > limit
    if turns:
        rows.append((over, turns, worst, title or os.path.basename(path)[:8]))

rows.sort(reverse=True)
tt = sum(r[1] for r in rows)
to = sum(r[0] for r in rows)
print(f"판정 {day} 카드 턴 {tt}, {limit}자 넘음 {to} ({100 * to / max(tt, 1):.0f}%), 세션 {len(rows)}")
for over, turns, worst, title in rows:
    print(f"{over:4d}/{turns:<4d} 최대 {worst:6d}자  {title}")
