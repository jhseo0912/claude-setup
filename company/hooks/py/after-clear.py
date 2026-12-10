#!/usr/bin/env python3
# 대장 확인: after clear
# 안 쓴 까닭: 세션을 비운 뒤 역할과 읽을 자리를 다시 알려 주는 SessionStart 훅이고 같은 일을 하는 도구가 대장에 없음
"""비운 뒤, 압축 뒤, 켜진 뒤 훅 (SessionStart, source clear, compact, startup, resume)
실행: python -I -S tools/hooks/after-clear.py (stdin JSON, 연결은 그룹장)
하는 일: 비워진 세션이 누구인지 roster.md 에서 찾아 역할, 상사, 읽는 순서와 경로, 압축 문서 전문과 마지막 대화를 additionalContext 로 낸다.
누구인지: 이벤트 session_id 가 roster 의 긴 id(local_...)면 그것, 아니면 transcript_path 기록의 customTitle(PRJ: ...) 로 roster 세션명을 찾는다.
roster 에 없는 세션이거나 읽지 못하면 아무것도 안 내고 rc 0.
첫 줄은 항상 한국어 지시(LANG_LINE). 이벤트 source 가 compact 면 짧은 안내만(역할, 압축 문서 자리, 한국어 지시), 압축 요약이 이미 있어 대화 원문과 읽은 파일은 안 넣는다.
정기회의 대상(roster 에 팀장이 있는 팀의 팀장과 팀원, 그룹장, PM, MEETING_TEAMS 와 MEETING_ROLES)이면 clear 와 compact 둘 다 /meeting 한 줄을 더한다.
켜진 세션(source startup, resume)은 내 회의가 빠졌을 때 그 한 줄만 낸다(meeting-file-check.py 의 missed), 빠지지 않았으면 아무것도 안 낸다
"""
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DOCS = os.path.join(ROOT, "company-docs")
TITLE_RE = re.compile(rb'"customTitle"\s*:\s*"((?:[^"\\]|\\.)*)"')
LANG_LINE = "대화, 카드, 보고는 모두 한국어로 한다. 영어로 답하지 않는다."
# 정기회의 대상(clear 와 compact 둘 다 한 줄을 더함). 팀 이름은 roster 에서 읽는다(아래 roster_teams)
MEETING_ROLES = ("그룹장", "PM")
MEETING_LINE = "/meeting 다음 정시 예약 다시(meeting.md)"
SKILL = {"그룹장": "/role-group-lead", "HR": "/role-hr", "PM": "/role-pm", "실장": "/role-lead", "팀장": "/role-lead"}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def roster():
    """[{실, 팀, 역할, 급, 세션명, id, 상사}]"""
    rows = []
    for ln in read(os.path.join(DOCS, "rules", "roster.md")).splitlines():
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) >= 7 and c[5].startswith("local_"):
            rows.append({"실": c[0], "팀": c[1], "역할": c[2], "급": c[3], "세션명": c[4], "id": c[5], "상사": c[6]})
    return rows


def roster_teams():
    """roster 의 팀장 행에서 팀 이름. 팀 칸이 있으면 팀, 없으면 실. 읽지 못하면 빈 튜플"""
    try:
        rows = roster()
    except OSError:
        return ()
    return tuple(dict.fromkeys(r["팀"] if r["팀"] not in ("-", "") else r["실"] for r in rows if r["급"] == "팀장"))


MEETING_TEAMS = roster_teams()


def title_of(event):
    p = event.get("transcript_path")
    if not (isinstance(p, str) and os.path.isfile(p)):
        sid = event.get("session_id")
        p = None
        if isinstance(sid, str) and re.fullmatch(r"[0-9a-fA-F-]{8,64}", sid):
            base = os.path.join(os.path.expanduser("~"), ".claude", "projects")
            for d in os.listdir(base):
                q = os.path.join(base, d, sid + ".jsonl")
                if os.path.isfile(q):
                    p = q
                    break
    if not p:
        return None
    return scan_title(p) or derived_title(p)


def scan_title(p):
    """기록 하나의 customTitle(뒤쪽 1 MiB, 없으면 앞쪽 2 MiB), 없으면 None"""
    with open(p, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - 1048576))
        tail = fh.read()
        fh.seek(0)
        head = fh.read(2097152)
    for blob in (tail, head):
        found = TITLE_RE.findall(blob)
        if found:
            return json.loads(b'"' + found[-1] + b'"')
    return None


def derived_title(p):
    """비운 직후 제목이 아직 없는 새 기록: 첫 줄 derived-from 이 가리키는 앞 기록들 중 제목이 있는 것의 제목, 없으면 None"""
    with open(p, "rb") as fh:
        first = fh.readline(1048576)
    try:
        ev = json.loads(first)
    except ValueError:
        return None
    if not (isinstance(ev, dict) and ev.get("type") == "derived-from"):
        return None
    for s in ev.get("sessions") or []:
        sid = s.get("id") if isinstance(s, dict) else None
        if isinstance(sid, str) and re.fullmatch(r"[0-9a-fA-F-]{8,64}", sid):
            q = os.path.join(os.path.dirname(p), sid + ".jsonl")
            t = os.path.isfile(q) and scan_title(q)
            if t:
                return t
    return None


def find_row(event, rows):
    sid = event.get("session_id")
    for r in rows:
        if r["id"] == sid:
            return r
    t = title_of(event)
    for r in rows:
        if t and r["세션명"] == t:
            return r
    return None


def plans_of_row(row):
    """그 세션이 받은 계획(최신 순). 찾기 함수는 tools/session/plans.py 한 곳"""
    spec = importlib.util.spec_from_file_location("plans", os.path.join(ROOT, "tools", "session", "plans.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.plans_of(row["세션명"], roster())


COMPACT = os.path.join(DOCS, "compact")
MSG_N, READ_N = 6, 5            # 비우기 전 마지막 대화 개수, 마지막으로 읽은 파일 개수
MSG_CAP = 4000                  # 대화 하나에 넣는 글자 상한
READ_TOKENS = 5000              # 이 토큰 이하인 파일만 전문
CHARS_PER_TOKEN = 2             # 한글 위주 글의 거친 어림, 글자 수 / 2 가 토큰 어림


def compact_path(row):
    """압축 문서 자리 company-docs/compact/<팀>-<역할>.md, 팀이 - 인 자리는 실 이름, 실도 - 면 <역할>.md"""
    role = row["역할"].split(" (")[0].strip()
    team = row["팀"] if row["팀"] != "-" else row["실"]
    return os.path.join(COMPACT, f"{role}.md" if team in ("-", "") else f"{team}-{role}.md")


def prev_transcript(event, row):
    """같은 세션의 이전 기록: 이벤트 기록과 같은 폴더에서 이 세션 이름(customTitle)이 든 가장 새 다른 기록, 못 찾으면 None"""
    cur = event.get("transcript_path")
    if not (isinstance(cur, str) and os.path.isfile(cur)):
        return None
    d = os.path.dirname(cur)
    names = sorted((n for n in os.listdir(d) if n.endswith(".jsonl")), key=lambda n: os.path.getmtime(os.path.join(d, n)), reverse=True)
    for n in names[:30]:
        p = os.path.join(d, n)
        if os.path.abspath(p) == os.path.abspath(cur):
            continue
        with open(p, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 1048576))
            blob = fh.read()
            fh.seek(0)
            blob += fh.read(2097152)
        if any(json.loads(b'"' + t + b'"') == row["세션명"] for t in TITLE_RE.findall(blob)):
            return p
    return None


def last_talk_and_reads(path):
    """([(말한 쪽, 글)] 마지막 MSG_N 개, [읽은 경로] 마지막 READ_N 개, 겹침 없이 최근 순)"""
    msgs, reads = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            kind = e.get("type")
            if kind not in ("user", "assistant"):
                continue
            c = (e.get("message") or {}).get("content")
            if isinstance(c, str):
                texts = [c]
            else:
                texts = [x.get("text", "") for x in c or [] if isinstance(x, dict) and x.get("type") == "text"]
                for x in c or []:
                    if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("name") == "Read":
                        fp = (x.get("input") or {}).get("file_path")
                        if isinstance(fp, str):
                            reads.append(fp)
            text = "\n".join(t for t in texts if t and t.strip()).strip()
            if text:
                msgs.append(("사용자" if kind == "user" else "어시스턴트", text))
    seen, last = set(), []
    for fp in reversed(reads):
        if fp not in seen:
            seen.add(fp)
            last.append(fp)
        if len(last) == READ_N:
            break
    return msgs[-MSG_N:], last


def revive_parts(row, event):
    """압축 문서 전문, 마지막 대화, 마지막 읽은 파일 글줄 목록. 칸마다 없으면 빼고, 실패해도 다른 칸은 냄"""
    out = []
    try:
        cp = compact_path(row)
        if os.path.isfile(cp):
            out += [f"압축 문서 {os.path.relpath(cp, ROOT).replace(os.sep, '/')} 전문:", read(cp).rstrip()]
    except Exception:
        pass
    try:
        prev = prev_transcript(event, row)
        if prev:
            msgs, reads = last_talk_and_reads(prev)
            if msgs:
                out.append(f"비우기 전 마지막 대화 {len(msgs)}개 원문:")
                out += [f"[{who}] {text[:MSG_CAP]}" for who, text in msgs]
            if reads:
                out.append(f"비우기 전에 마지막으로 읽은 파일 {len(reads)}개:")
                for fp in reads:
                    try:
                        text = open(fp, encoding="utf-8").read() if os.path.isfile(fp) else None
                    except (OSError, UnicodeDecodeError):
                        text = None
                    if text is None:
                        out.append(f"- {fp} (읽지 못함, 경로만)")
                    elif len(text) // CHARS_PER_TOKEN <= READ_TOKENS:
                        out += [f"=== {fp} ===", text.rstrip()]
                    else:
                        out.append(f"- {fp} ({READ_TOKENS} 토큰 어림을 넘어 경로만)")
    except Exception:
        pass
    return out


def meeting_target(row):
    """정기회의 대상인가: MEETING_TEAMS 의 팀장과 팀원, MEETING_ROLES"""
    role = row["역할"].split(" (")[0].strip()
    return role in MEETING_ROLES or ((row["실"] in MEETING_TEAMS or row["팀"] in MEETING_TEAMS) and row["급"] in ("팀장", "팀원"))


def build(row, event=None):
    role = row["역할"].split(" (")[0].strip()
    skill = SKILL.get(role) or SKILL.get(row["급"]) or "/role-member"
    if event and event.get("source") == "compact":
        cp = os.path.relpath(compact_path(row), ROOT).replace(os.sep, "/")
        short = [LANG_LINE, f"압축 뒤 안내. 너는 {row['세션명']} 이다. 역할 {role}, 상사 {row['상사']}.",
                 f"압축 문서 {cp} 를 읽고 이어 간다. 역할 스킬 {skill}"]
        return "\n".join(short + ([MEETING_LINE] if meeting_target(row) else []))
    out = [LANG_LINE, f"비운 뒤 안내. 너는 {row['세션명']} 이다. 역할 {role}, 상사 {row['상사']}.",
           f"읽는 순서: 1 역할 스킬 {skill}"]
    n = 2
    if meeting_target(row):
        out.append(MEETING_LINE)
    mine = plans_of_row(row)
    if mine:
        out.append(f"{n} 받은 계획 파일 {mine[0]['path']}" + (f" (그 밖 {len(mine) - 1}장)" if len(mine) > 1 else ""))
    else:
        out.append(f"{n} 받은 계획 없음")
    n += 1
    if row["급"] in ("팀장", "실장"):
        team = row["팀"] if row["팀"] != "-" else row["실"]
        lead = f"company-docs/roles/{team}/lead.md"
        if os.path.isfile(os.path.join(ROOT, lead)):
            out.append(f"{n} 팀 직무 {lead}")
    if event:
        out += revive_parts(row, event)
    return "\n".join(out)


def missed_line(row):
    """내 회의가 빠졌으면 그 한 줄, 아니면 빈 글"""
    spec = importlib.util.spec_from_file_location("meeting_file_check", os.path.join(ROOT, "tools", "hooks", "meeting-file-check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.missed(row)


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        row = find_row(event, roster())
        if row:
            text = missed_line(row) if event.get("source") in ("startup", "resume") else build(row, event)
            if text:
                sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass    # 비운 뒤 안내가 실패해도 세션을 막지 않는다
    return 0


if __name__ == "__main__":
    sys.exit(main())
