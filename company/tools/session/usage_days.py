# 하는 일: 날마다 쓴 주간 한도 %를 셈, 기록 없는 날은 토큰 합. 실행: python -I tools/session/usage_days.py [--pct N --resets ISO]
# 대장 확인: 사용량, usage (python -I tools/ledger/find.py 사용량)
# 안 쓴 까닭: session_tokens.py 는 세션별 토큰 표라 날짜별 값과 주간 %가 없음
# 기록: ~/.prj/usage/weekly.jsonl 한 줄에 {"t": UTC ISO, "pct": 주간 %, "resets": 초기화 ISO}, 지난 날 토큰은 같은 폴더 scan.json
# 읽는 자리: ~/.claude/projects 와 위 기록 폴더, hours 는 대화 기록 assistant 메시지 시각
import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

LABEL = "Weekly · all models"  # get_usage 출력의 표기 그대로. 가운뎃점을 바꾸면 못 찾음
PAST = 7
NEAR_S = 3600
WEEK = timedelta(days=7)


def parse(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def window_of(resets):
    """초기화 시각을 시 단위로 맞춘 주간 창 끝"""
    return (parse(resets) + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def usage_in_result(line):
    """get_usage 결과 한 줄에서 (시각, 주간 %, 초기화) 목록"""
    d = json.loads(line)
    content = (d.get("message") or {}).get("content")
    if not isinstance(content, list) or not d.get("timestamp"):
        return []
    out = []
    for item in content:
        if not isinstance(item, dict) or item.get("type") != "tool_result":
            continue
        body = item.get("content")
        text = body if isinstance(body, str) else "".join(x.get("text", "") for x in body or [] if isinstance(x, dict))
        if not text.lstrip().startswith("{"):
            continue
        try:
            plan = json.loads(text).get("plan") or {}
        except (ValueError, AttributeError):
            continue
        for w in plan.get("windows") or []:
            if w.get("label") == LABEL and w.get("resetsAt"):
                out.append({"t": d["timestamp"], "pct": w["percentUsed"], "resets": w["resetsAt"]})
    return out


def scan(projects, since):
    """대화 기록에서 주간 % 표본과 날마다 토큰 합, 같은 메시지는 한 번"""
    samples, tokens, span, seen = [], {}, {}, set()
    for path in glob.glob(os.path.join(projects, "**", "*.jsonl"), recursive=True):
        if os.path.getmtime(path) < since.timestamp():
            continue
        with open(path, "rb") as f:
            for line in f:
                try:
                    if b"percentUsed" in line and b"Weekly" in line and b"tool_result" in line:
                        samples += usage_in_result(line)
                    if b'"usage"' not in line or b'"assistant"' not in line:
                        continue
                    d = json.loads(line)
                    msg = d.get("message") or {}
                    u = msg.get("usage")
                    if d.get("type") != "assistant" or not u or msg.get("id") in seen:
                        continue
                    seen.add(msg.get("id"))
                    when = parse(d["timestamp"]).astimezone()
                    day = when.date().isoformat()
                    first, last = span.get(day, (when.timestamp(), when.timestamp()))
                    span[day] = [min(first, when.timestamp()), max(last, when.timestamp())]
                    tokens[day] = tokens.get(day, 0) + sum(u.get(k) or 0 for k in (
                        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
                except (ValueError, KeyError, TypeError):
                    continue
    return samples, tokens, span


def hours_of(span, day, end=None):
    """그날 첫 사용부터 마지막 사용까지 시간"""
    got = span.get(day)
    if not got:
        return None
    return round(max(1.0, ((end.timestamp() if end else got[1]) - got[0]) / 3600), 2)


def value_at(points, start, b):
    """한 주간 창의 b 시각 %, (값, 확실) 로 돌려줌. points 는 시각 순 (t, pct)"""
    if b <= start:
        return 0, True
    before = (start, 0)
    after = None
    for t, pct in points:
        if t <= b:
            before = (t, pct)
        else:
            after = (t, pct)
            break
    if (b - before[0]).total_seconds() <= NEAR_S:
        return before[1], True
    if after and (after[1] - before[1] <= 1 or (after[0] - b).total_seconds() <= NEAR_S / 6):
        return before[1], True
    return before[1], False


def day_pct(windows, d0, d1):
    """[d0, d1) 에 쓴 %, 모르면 None. 초기화를 넘는 날은 창마다 셈해 더함"""
    total, hit = 0, False
    for end, points in windows.items():
        start = end - WEEK
        if start >= d1 or end <= d0:
            continue
        if not any(d0 - timedelta(days=3) <= t < d1 + timedelta(days=3) for t, _ in points):
            continue
        lo, lo_ok = value_at(points, start, max(d0, start))
        hi, hi_ok = value_at(points, start, min(d1, end))
        if not (lo_ok and hi_ok):
            return None
        total, hit = total + max(0, hi - lo), True
    return total if hit else None


def today_pct(windows, d0, now):
    """오늘 쓴 %와 하한 여부. 자정 값을 모르면 오늘 첫 표본부터 셈"""
    total, atleast, hit = 0, False, False
    for end, points in windows.items():
        start = end - WEEK
        todays = [p for t, p in points if d0 <= t <= now]
        if start >= now or end <= d0 or not todays:
            continue
        lo, lo_ok = value_at(points, start, max(d0, start))
        if not lo_ok:
            lo, atleast = todays[0], True
        if end <= now and (end - max(t for t, _ in points)).total_seconds() > NEAR_S:
            atleast = True
        total, hit = total + max(0, max(todays) - lo), True
    return (total, atleast) if hit else (None, False)


def by_window(samples):
    windows = {}
    for s in samples:
        windows.setdefault(window_of(s["resets"]), []).append((parse(s["t"]), s["pct"]))
    for points in windows.values():
        points.sort()
    return windows


def read_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except FileNotFoundError:
        return []


def report(home, projects, now, pct=None, resets=None):
    os.makedirs(home, exist_ok=True)
    record, cache = os.path.join(home, "weekly.jsonl"), os.path.join(home, "scan.json")
    midnight = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    today = midnight.date().isoformat()
    old = read_lines(record)
    try:
        with open(cache, encoding="utf-8") as f:
            state = json.load(f)
    except (FileNotFoundError, ValueError):
        state = {"scanned": "", "tokens": {}, "span": {}}
    new = []
    if state["scanned"] != today or "span" not in state:
        found, tokens, span = scan(projects, midnight - timedelta(days=PAST + 1))
        have = {(s["t"], s["resets"]) for s in old}
        new = [s for s in found if (s["t"], s["resets"]) not in have]
        state = {"scanned": today, "tokens": tokens, "span": span}
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(state, f)
    elif today not in state["span"]:   # 오늘 첫 사용이 첫 셈보다 늦으면 오늘 기록만 다시 읽음
        got = scan(projects, midnight)[2].get(today)
        if got:
            state["span"][today] = got
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(state, f)
    if pct is not None and resets:
        new.append({"t": now.astimezone(timezone.utc).isoformat(), "pct": pct, "resets": resets})
    if new:
        with open(record, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(s) + "\n" for s in new))
    windows = by_window(old + new)
    days = []
    for back in range(PAST, 0, -1):
        d0 = midnight - timedelta(days=back)
        key = d0.date().isoformat()
        v = day_pct(windows, d0, d0 + timedelta(days=1))
        unit = "pct" if v is not None else "tok"
        days.append({"day": key[5:], "unit": unit, "value": v if v is not None else state["tokens"].get(key, 0),
                     "hours": hours_of(state["span"], key)})
    value, atleast = today_pct(windows, midnight, now)
    return {"today": {"day": today[5:], "pct": value, "atleast": atleast, "week": pct, "hours": hours_of(state["span"], today, now)}, "days": days}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pct", type=float)
    ap.add_argument("--resets")
    ap.add_argument("--home", default=os.path.expanduser("~/.prj/usage"))
    ap.add_argument("--projects", default=os.path.expanduser("~/.claude/projects"))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report(a.home, a.projects, datetime.now(timezone.utc), a.pct, a.resets)))


if __name__ == "__main__":
    main()
