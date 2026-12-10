# 하는 일: PRJ 세션별 토큰 표(호출 수, 새 입력, 캐시, 출력, 합계, 카드 턴 몫)와 모델별 합. 실행: python -I tools/session/session_tokens.py [--since HH:MM | --hours N] [--until HH:MM]
# 대장 확인: 토큰, 세션, 카드 (python -I tools/ledger/find.py 토큰)
# 안 쓴 까닭: 20261120-grp-card-tokens.py 는 날짜별 합이라 세션별 줄과 모델별 합이 없음. 같은 턴 규칙을 가져와 세션별로 나눔
# 시각은 PC 로컬. 인자 없으면 오늘 00:00~지금. --until 은 끊기 시험용. 기록 시각은 UTC 라 로컬로 바꿔 비교
# 턴 = 사람 쪽 메시지 하나부터 다음 사람 쪽 메시지 전까지. 카드 턴 = 그 메시지에 cross-session-message 가 든 턴
import argparse
import glob
import json
import os
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.expanduser("~/.claude/projects/<프로젝트 기록 폴더>")
KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def parse_hm(s, base):
    h, m = s.split(":")
    return base.replace(hour=int(h), minute=int(m), second=0, microsecond=0)


ap = argparse.ArgumentParser()
g = ap.add_mutually_exclusive_group()
g.add_argument("--since", metavar="HH:MM")
g.add_argument("--hours", type=float)
ap.add_argument("--until", metavar="HH:MM")
a = ap.parse_args()
now = datetime.now().astimezone()
if a.since:
    t0 = parse_hm(a.since, now)
elif a.hours:
    t0 = now - timedelta(hours=a.hours)
else:
    t0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
t1 = parse_hm(a.until, now) if a.until else now + timedelta(minutes=1)


def user_text(m):
    c = m.get("message", {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return ""


def is_tool_result(m):
    c = m.get("message", {}).get("content")
    return isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c)


def short_model(s):
    for k in ("opus", "sonnet", "haiku", "fable"):
        if k in (s or ""):
            return k.capitalize()
    return s or "?"


def width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, n, right=False):
    sp = " " * max(0, n - width(s))
    return sp + s if right else s + sp


sess = {}
U0, U1 = t0.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), t1.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
for path in glob.glob(os.path.join(ROOT, "*.jsonl")):
    if os.path.getmtime(path) < t0.timestamp():
        continue
    seen = set()
    sid = os.path.basename(path)[:-6]
    s = {"title": "", "model": "", "effort": "", "calls": 0, "turns": 0, "card_turns": 0, "card_tot": 0, "note_turns": 0, "note_tot": 0,
         "models": defaultdict(lambda: {"calls": 0, **{k: 0 for k in KEYS}}), **{k: 0 for k in KEYS}}
    kind = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"custom-title"' in line[:40]:
                try:
                    s["title"] = json.loads(line).get("customTitle", s["title"])
                except ValueError:
                    pass
                continue
            i = line.find('"timestamp":"')
            if i < 0:
                continue
            if '"type":"user"' not in line and not (U0 <= line[i + 13:i + 32] < U1):
                continue
            try:
                m = json.loads(line)
            except ValueError:
                continue
            ts = m.get("timestamp", "")
            try:
                t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
            except ValueError:
                continue
            if m.get("type") == "user" and not is_tool_result(m):
                ut = user_text(m)
                if "cross-session-message" in ut:
                    kind = "card"
                elif "<side-sessions-event" in ut[:400] or "finished a turn" in ut[:400]:
                    kind = "note"      # 알림 턴: 사람 쪽 메시지가 side-sessions-event 나 "finished a turn" system-reminder 로 시작
                else:
                    kind = "other"
                if t0 <= t < t1:
                    s["turns"] += 1
                    s["card_turns"] += kind == "card"
                    s["note_turns"] += kind == "note"
            if m.get("type") != "assistant" or not (t0 <= t < t1):
                continue
            msg = m.get("message", {})
            mid = msg.get("id")
            if mid in seen:
                continue
            seen.add(mid)
            u = msg.get("usage") or {}
            mo = short_model(msg.get("model"))
            if mo == "?" or "synthetic" in (msg.get("model") or ""):
                continue
            s["calls"] += 1
            s["model"] = mo
            s["effort"] = m.get("effort") or s["effort"]
            s["models"][mo]["calls"] += 1
            s["ctx"] = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))    # 마지막 턴의 대화 크기
            tot = 0
            for k in KEYS:
                v = u.get(k, 0) or 0
                s[k] += v
                s["models"][mo][k] += v
                tot += v
            if kind == "card":
                s["card_tot"] += tot
            elif kind == "note":
                s["note_tot"] += tot
    if s["calls"] and s["title"].startswith("PRJ"):
        sess[sid] = s

rows = []
for sid, s in sess.items():
    tot = sum(s[k] for k in KEYS)
    rows.append((tot, s))
rows.sort(key=lambda r: -r[0])
head = ["제목", "모델", "effort", "호출", "새입력k", "캐시쓰기k", "캐시읽기k", "출력k", "호출당읽기k", "합계k", "카드턴", "카드몫%", "알림턴", "알림몫%", "대화크기k"]
table = []
for tot, s in rows:
    new_in = s["input_tokens"]
    table.append([s["title"], s["model"], s["effort"] or "?", str(s["calls"]), f"{new_in / 1000:.0f}",
                  f"{s['cache_creation_input_tokens'] / 1000:.0f}", f"{s['cache_read_input_tokens'] / 1000:.0f}",
                  f"{s['output_tokens'] / 1000:.0f}", f"{s['cache_read_input_tokens'] / s['calls'] / 1000:.0f}",
                  f"{tot / 1000:.0f}", str(s["card_turns"]), f"{100 * s['card_tot'] / tot:.0f}" if tot else "0",
                  str(s["note_turns"]), f"{100 * s['note_tot'] / tot:.0f}" if tot else "0",
                  f"{s['ctx'] / 1000:.0f}" + (" 50만 넘음" if s["ctx"] > 500000 else "")])
ws = [max(width(r[i]) for r in [head] + table) for i in range(len(head))]
print(f"{t0:%m-%d %H:%M} ~ {min(t1, now):%H:%M}  PRJ 세션 {len(table)}개")
print("  ".join(pad(h, ws[i], i > 0) for i, h in enumerate(head)))
for r in table:
    print("  ".join(pad(c, ws[i], i > 0) for i, c in enumerate(r)))
mm = defaultdict(lambda: {"calls": 0, **{k: 0 for k in KEYS}})
for _, s in rows:
    for mo, d in s["models"].items():
        for k, v in d.items():
            mm[mo][k] += v
print()
for mo in sorted(mm, key=lambda x: -sum(mm[x][k] for k in KEYS)):
    d = mm[mo]
    print(f"{pad(mo, 8)} 호출 {d['calls']:>6}  새입력k {d['input_tokens'] / 1000:>7.0f}  캐시쓰기k {d['cache_creation_input_tokens'] / 1000:>8.0f}  캐시읽기k {d['cache_read_input_tokens'] / 1000:>9.0f}  출력k {d['output_tokens'] / 1000:>7.0f}  합계k {sum(d[k] for k in KEYS) / 1000:>9.0f}")
allc = sum(d["calls"] for d in mm.values())
allt = sum(sum(d[k] for k in KEYS) for d in mm.values())
print(f"{pad('전체', 8)} 호출 {allc:>6}  합계k {allt / 1000:.0f}")
