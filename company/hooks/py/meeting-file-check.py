#!/usr/bin/env python3
"""정기회의 파일 검사 (UserPromptSubmit, PreToolUse)
실행: 알림 줄은 drop-side-notes.py 가 불러 쓰고, 막음은 python -I tools/hooks/meeting-file-check.py (stdin JSON), 연결은 settings.json(그룹장)
막음(PreToolUse, matcher *): 빠짐인 세션은 회의 절차에 쓰는 호출과 안전 멈춤(opened)만 열고 나머지는 "/meeting 먼저" 로 막음
막음 풀림: 회의 파일이 한 주기 안으로 갱신됨, 서브에이전트 호출과 검사 실패는 통과
빠짐 알림: /meeting 이 아닌 턴과 세션이 켜질 때(after-clear.py) 내 회의 파일이 낡았으면 한 줄(missed). 그룹장은 그룹장/ 피드백, 팀장은 팀 피드백이나 그룹장 보고, 팀원과 인턴은 자기 보고가 한 주기에 5 분을 더한 만큼 낡으면 알림. 자기 보고에 쉼이라 적었거나 못 읽으면 없음
하는 일: /meeting 이 울린 턴에 이 세션이 읽을 상대 파일(rules/meeting.md 파일 절의 자리)이 없거나 한 주기보다 낡았는지, 규칙 밖 자리에 쓴 보고가 있는지 보고 맥락에 줄을 더함
읽을 파일: 팀원과 인턴은 자기 보고(이번에 덮어쓸 것이라 없음만 봄)와 팀장 피드백. 팀장은 팀원 보고 전부, 그룹장에게 낸 자기 보고, 그룹장 피드백. 그룹장은 팀장 보고 셋과 PM 보고. PM 은 자기 보고와 그룹장 피드백
한 주기: 쓰는 쪽(팀원, 팀장, 그룹장, PM) 기준 분, company-docs/rules/meeting-cycle.md 의 "- 역할: 분" 줄(cycles). 그 파일이 없거나 못 읽거나 네 역할이 다 없으면 알림과 막음 없음. 첫 줄 "갱신 YYYY-MM-DD HH:MM" 을 읽음
쉬는 세션: 팀원과 인턴은 끝나지 않은 받은 계획이 없을 때(plan_resting), 팀장, 그룹장, PM 은 자기 보고의 상태 자리(첫 "## " 제목 앞, "## 상태" 절)에 쉼이라고 적었을 때(rests, 팀원도 같게 침), 상위가 그 세션 피드백의 상태 자리에 쉼이라고 적었을 때(meeting_paused, 밤 /frugal 처럼 일은 하되 회의를 쉬는 세션). 이 세션은 빠짐 알림, 막음, 낡음 알림이 없고, 상위의 낡은 보고 알림에서도 빠짐
보고와 어긋난 대기: 팀장의 턴에만, 그룹장/<팀>-팀장-report.md "## 사람" 줄은 쉼이 아닌데 세션 기록이 clear 나 compact 뒤 5 분 넘게 그대로인 자기 아래 팀원과 인턴을 "<팀> <역할> 보고는 일하는 중, 세션은 clear 뒤 대기 <분>분" 으로 한 줄(idle_line). 같은 clear 는 한 번, 낸 기록은 ~/.prj/idle-alert/. 대상은 보고 파일 자리가 있는 팀(TEAMS, roster 의 팀장 행에서 읽음)
출력 한 줄: "<경로> 없음 또는 <분> 분 낡음. 상대에게 [ASK] 한 줄" 꼴, 규칙 밖 자리는 "규칙 밖 자리 <경로>. 규칙의 자리로 옮긴다". 실패는 모두 줄 없음
시험: tools/hooks/meeting-file-check-test.py
"""
import importlib.util
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MEET = os.path.join(ROOT, "company-docs", "meeting")
CYCLE_FILE = os.path.join(ROOT, "company-docs", "rules", "meeting-cycle.md")   # 역할별 주기 값
CYCLE_RE = re.compile(r"^- (팀원|팀장|그룹장|PM): (\d+)\s*$", re.MULTILINE)
LATE_SLACK = 5             # 회의 빠짐: 한 주기에 5 분 여유
HEAD_RE = re.compile(r"^갱신\s+(\d{4}-\d{2}-\d{2})\s+(\d{1,2}):(\d{2})")
REST_RE = re.compile(r"쉼|쉽니다|쉬는 중|맡은 일 없음")
SECTION_RE = re.compile(r"^(?=## )", re.M)
MAX_LINES = 8
IDLE_MIN = 5               # clear 뒤 기록 파일이 이 분을 넘겨 그대로면 대기
TAIL_BYTES = 1 << 20       # clear 흔적을 찾는 기록 끝 길이
RECORDS = os.path.join(os.path.expanduser("~"), ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", ROOT))
IDLE_SEEN = os.path.join(os.path.expanduser("~"), ".prj", "idle-alert")
INBOX = os.path.join(os.path.expanduser("~"), ".prj", "inbox")
GATE_TOOLS = ("CronCreate", "CronList", "CronDelete", "ToolSearch", "TaskStop", "mcp__ccd_session_mgmt__get_usage")
DATE_RE = re.compile(r"\s*(date|Get-Date)([ \t][^;&|<>`$()\n]*)?\s*", re.I)
# 안전 멈춤: 서플라이 출력 끄기, 24 V 되돌림, 읽어 확인, 받은 PID 로 끝내기
STOP_RE = re.compile(r"psu\.py[\"']?\s+(out\b[^;&|\n]*\boff\b|set24\b|read\b)|\bStop-Process\b[^;|\n]*\s-Id\b|\btaskkill\b[^;&|\n]*\s//?PID\b|(^|[;&|]\s*)kill\s+(-\w+\s+)?\d+", re.I)


def rests(text):
    """보고가 자기 쉼을 적었는지, 상태 자리(첫 "## " 제목 앞 줄들과 "## 상태" 절)만 봄"""
    before, *sections = SECTION_RE.split(text)
    return any(REST_RE.search(p) for p in [before, *(s for s in sections if s.startswith("## 상태"))])


def load_module(rel):
    spec = importlib.util.spec_from_file_location(os.path.basename(rel)[:-3].replace("-", "_"), os.path.join(HERE, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TEAMS = load_module("after-clear.py").MEETING_TEAMS   # roster 의 팀장 행에서 읽은 팀 이름


def roster_rows():
    return load_module("after-clear.py").roster()


def live_plans(title, rows):
    """그 세션이 받은 끝나지 않은 계획(tools/session/plans.py)"""
    return load_module(os.path.join("..", "session", "plans.py")).plans_of(title, rows)


def plan_resting(row, rows=None, plans_of=None):
    """맡은 일이 없는 팀원이나 인턴인가: 끝나지 않은 받은 계획이 없음. 팀장, 그룹장, PM 은 계획 없이도 일하므로 늘 아님(그쪽 쉼은 rests). 못 읽으면 True(알림 안 함)
    plans_of 는 (세션명, rows) -> 계획 목록, 없으면 live_plans"""
    if row["급"] not in ("팀원", "인턴"):
        return False
    try:
        rows = roster_rows() if rows is None else rows
        return not (plans_of or live_plans)(row["세션명"], rows)
    except Exception:
        return True


def row_of_report(rel, rows):
    """보고 파일 상대 경로를 쓰는 세션의 roster 행, 없으면 None"""
    for r in rows:
        if r["급"] in ("팀원", "인턴") and rel == f"{team_of(r)}/{short_role(r)}-report.md":
            return r
        if r["급"] == "팀장" and rel == f"그룹장/{team_of(r)}-팀장-report.md":
            return r
    return None


def is_meeting_prompt(prompt):
    if not isinstance(prompt, str):
        return False
    p = prompt.strip()
    return p.startswith("/meeting") or "<command-name>/meeting</command-name>" in p


def cycles(path=None):
    """{역할: 주기 분}, 값 파일이 없거나 못 읽거나 네 역할이 다 없으면 None"""
    try:
        with open(path or CYCLE_FILE, encoding="utf-8") as fh:
            found = dict(CYCLE_RE.findall(fh.read()))
    except OSError:
        return None
    return {k: int(v) for k, v in found.items()} if len(found) == 4 else None


def team_of(row):
    return row["팀"] if row["팀"] not in ("-", "") else row["실"]


def short_role(row):
    """파일 이름에 쓰는 역할: '개발 팀원3' 은 '팀원3', '팀장' 은 '팀장'"""
    team = team_of(row)
    r = row["역할"].split(" (")[0].strip()
    return r[len(team) + 1:] if r.startswith(team + " ") else r


def file_set(rows):
    """규칙의 자리에 있어야 할 파일 {상대 경로: 쓰는 쪽 역할}, roster 의 팀원, 인턴, 팀장(팀 이름은 roster 에서), PM"""
    out = {}
    for r in rows:
        team, grade = team_of(r), r["급"]
        if grade in ("팀원", "인턴"):
            for kind in ("report", "feedback"):
                out[f"{team}/{short_role(r)}-{kind}.md"] = "팀원" if kind == "report" else "팀장"
        elif grade == "팀장":
            out[f"그룹장/{team}-팀장-report.md"] = "팀장"
            out[f"그룹장/{team}-팀장-feedback.md"] = "그룹장"
        elif r["역할"] == "PM":
            out["그룹장/PM-report.md"] = "PM"
            out["그룹장/PM-feedback.md"] = "그룹장"
    return out


def my_files(row, rows):
    """이 세션이 읽을 파일들, 쉬는지 따질 보고 파일은 따로 (경로 목록, 보고 경로 집합)"""
    team, grade, files = team_of(row), row["급"], file_set(rows)
    mine = []
    if team in TEAMS and grade in ("팀원", "인턴"):
        mine = [f"{team}/{short_role(row)}-report.md", f"{team}/{short_role(row)}-feedback.md"]
    elif team in TEAMS and grade == "팀장":
        mine = [p for p in files if p.startswith(team + "/") and p.endswith("-report.md")]
        mine += [f"그룹장/{team}-팀장-report.md", f"그룹장/{team}-팀장-feedback.md"]
    elif row["역할"] == "그룹장":
        mine = [f"그룹장/{t}-팀장-report.md" for t in TEAMS] + ["그룹장/PM-report.md"]
    elif row["역할"] == "PM":
        mine = ["그룹장/PM-report.md", "그룹장/PM-feedback.md"]
    return [p for p in mine if p in files or p.startswith("그룹장/")]


def own_reports(row):
    """이 세션이 이번 회의에서 덮어쓰는 보고 파일"""
    team = team_of(row)
    if team in TEAMS and row["급"] in ("팀원", "인턴"):
        return {f"{team}/{short_role(row)}-report.md"}
    if team in TEAMS and row["급"] == "팀장":
        return {f"그룹장/{team}-팀장-report.md"}
    if row["역할"] == "PM":
        return {"그룹장/PM-report.md"}
    return set()


def read_head(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None, ""
    first = text.split("\n", 1)[0].strip()
    m = HEAD_RE.match(first)
    if not m:
        return "", text
    d, h, mi = m.groups()
    try:
        return datetime.strptime(f"{d} {int(h):02d}:{mi}", "%Y-%m-%d %H:%M"), text
    except ValueError:
        return "", text


def stray_files(root, rows):
    """규칙의 자리에 없는 보고나 피드백 파일의 상대 경로"""
    ok = set(file_set(rows))
    out = []
    for base, _dirs, names in os.walk(root):
        for n in names:
            rel = os.path.relpath(os.path.join(base, n), root).replace("\\", "/")
            if n.endswith((".md", ".MD")) and rel not in ("공지.md", "팀현황.md") and rel not in ok:
                out.append(rel)
    return sorted(out)


def check(row, rows, root=MEET, now=None):
    """이 세션의 /meeting 턴에 더할 줄 목록"""
    now = now or datetime.now()
    if plan_resting(row, rows):
        return []
    cyc = cycles()
    if not cyc:
        return []
    out = []
    files = file_set(rows)

    def author_rests(rel):   # 그 보고를 쓰는 세션이 맡은 일 없음이면 낡아도 묻지 않음
        owner = row_of_report(rel, rows)
        return owner is not None and plan_resting(owner, rows)

    def paused(rel):   # 상위가 그 보고의 짝 피드백 상태 자리에 쉼을 적었으면 낡아도 묻지 않음
        return rests(read_head(os.path.join(root, feedback_of(rel)))[1])

    for rel in my_files(row, rows):
        period = cyc[files.get(rel, "그룹장")]
        when, text = read_head(os.path.join(root, rel))
        shown = "company-docs/meeting/" + rel
        if rel in own_reports(row):   # 이번 회의에서 덮어쓸 자기 보고는 낡은 게 당연해 없음과 꼴만 봄
            if when is None:
                out.append(f"{shown} 아직 없음. 이번 회의에서 이 자리에 만든다")
            continue
        if when is None:
            out.append(f"{shown} 없음 또는 못 읽음. 상대에게 [ASK] 한 줄")
        elif when == "":
            out.append(f"{shown} 첫 줄에 갱신 시각이 없음. 상대에게 [ASK] 한 줄")
        else:
            age = int((now - when).total_seconds() // 60)
            if age > period and not (rel.endswith("-report.md") and (rests(text) or author_rests(rel) or paused(rel))):
                out.append(f"{shown} {age} 분 낡음(주기 {period} 분). 상대에게 [ASK] 한 줄")
    if row["급"] in ("팀장",) or row["역할"] in ("그룹장", "PM"):
        out += [f"규칙 밖 자리 company-docs/meeting/{p}. 규칙의 자리로 옮긴다" for p in stray_files(root, rows)]
    return out[:MAX_LINES]


def feedback_of(report):
    """보고 자리와 짝인 피드백 자리, 상위가 그 보고를 쓰는 세션에게 씀"""
    return report[: -len("-report.md")] + "-feedback.md"


def meeting_paused(row, root=MEET):
    """자기 보고나 상위가 준 피드백의 상태 자리에 쉼이 있는가: 정기회의 보고와 예약을 요구하지 않음"""
    own = own_reports(row)
    return any(rests(read_head(os.path.join(root, p))[1]) for p in sorted(own | {feedback_of(p) for p in own}))


def late_files(row, root, now):
    """한 주기를 넘긴 내 회의 파일 [(마지막 갱신 시각, 자리)], 회의 쉼(meeting_paused)이면 늘 빈 목록"""
    team, grade, own = team_of(row), row["급"], sorted(own_reports(row))
    cyc = cycles()
    if not cyc or meeting_paused(row, root):
        return []
    cyc = {k: v + LATE_SLACK for k, v in cyc.items()}

    def newest(folder):   # 폴더의 피드백 파일 가운데 가장 새 갱신 시각
        d = os.path.join(root, folder)
        names = os.listdir(d) if os.path.isdir(d) else []
        return max((w for w in (read_head(os.path.join(d, n))[0] for n in names if n.endswith("-feedback.md")) if w), default=None)

    if row["역할"] == "그룹장":
        seen = [(newest("그룹장"), cyc["그룹장"], "그룹장/*-feedback.md")]
    elif team in TEAMS and grade == "팀장":
        seen = [(newest(team), cyc["팀장"], f"{team}/*-feedback.md")] + [(read_head(os.path.join(root, p))[0], cyc["팀장"], p) for p in own]
    elif team in TEAMS and grade in ("팀원", "인턴"):
        seen = [(read_head(os.path.join(root, p))[0], cyc["팀원"], p) for p in own]
    else:
        return []
    late = [(w, where) for w, limit, where in seen if w and (now - w).total_seconds() >= limit * 60]
    return [] if late and plan_resting(row) else late


def missed(row, root=MEET, now=None):
    """내 회의 파일이 한 주기보다 낡았으면 알림 줄, 아니면 빈 글"""
    late = late_files(row, root, now or datetime.now())
    return f"정기회의 빠짐: 마지막 {max(w for w, _ in late):%H:%M}. /meeting 돌리고 다음 정시 예약" if late else ""


def under(path, base):
    p, b = (os.path.normcase(os.path.abspath(x)) for x in (path, base))
    return p == b or p.startswith(b + os.sep)


def opened(tool, args, root=MEET):
    """회의가 빠진 세션에도 여는 호출인가: 회의 절차에 쓰는 것과 안전 멈춤"""
    if tool in GATE_TOOLS:
        return True
    if tool == "Skill":
        return args.get("skill") == "meeting"
    if tool in ("SendMessage", "mcp__ccd_session_mgmt__send_message"):
        return str(args.get("message", "")).lstrip().startswith(("[ASK]", "[SAFETY]"))
    if tool in ("Bash", "PowerShell"):
        cmd = str(args.get("command", ""))
        return bool(DATE_RE.fullmatch(cmd) or STOP_RE.search(cmd))
    path = args.get("file_path") or args.get("path")
    if not path:
        return False
    if tool in ("Write", "Edit"):
        return under(path, root)
    readable = (root, INBOX, os.path.join(root, "..", "rules", "meeting.md"))
    return tool in ("Read", "Grep", "Glob") and any(under(path, b) for b in readable)


def gate(event, row, root=MEET, now=None):
    """PreToolUse 를 막는 이유, 통과면 빈 글, 서브에이전트의 호출(agent_id)은 통과"""
    if not row or event.get("agent_id") or opened(event.get("tool_name"), event.get("tool_input") or {}, root):
        return ""
    now = now or datetime.now()
    late = late_files(row, root, now)
    if not late:
        return ""
    where = ", ".join("company-docs/meeting/" + p for _, p in late)
    return f"/meeting 먼저. {missed(row, root, now)}. 갱신할 파일 {where}. 파일은 Read, Write, Edit 도구로"


def rest_task_line(row, root=MEET, task=False):
    """쉼 보고를 둔 채 다른 세션의 [TASK] 카드를 받은 턴이면 맥락 한 줄, 아니면 빈 글"""
    if task and any(rests(read_head(os.path.join(root, p))[1]) for p in own_reports(row)):
        return "쉼 보고 뒤 일을 받음: 보고를 덮어쓰고 다음 정시 /meeting 예약"
    return ""


def cleared_at(path, own_id):
    """기록이 clear 나 compact 뒤 새 일 없이 끝났으면 그 줄의 시각 글, 아니면 None. 뒤에서부터 봄"""
    with open(path, "rb") as fh:
        fh.seek(max(0, os.path.getsize(path) - TAIL_BYTES))
        lines = fh.read().split(b"\n")
    failed, worked = set(), False
    for ln in reversed(lines):
        try:
            e = json.loads(ln)
            if e.get("isSidechain"):
                continue
            at = str(e.get("timestamp", ""))
            if e.get("subtype") == "compact_boundary":
                return None if worked else at   # 일하는 중의 자동 압축은 뒤에 모델 줄이 있음
            if e.get("type") not in ("user", "assistant"):
                continue
            content = e["message"]["content"]
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            if e["type"] == "assistant":
                if any(b.get("type") == "tool_use" and b.get("name", "").endswith("__clear_session") and b.get("id") not in failed
                       and b["input"].get("session_id") in ("self", own_id) for b in blocks):
                    return at
                worked = True
                continue
            results = [b for b in blocks if b.get("type") == "tool_result"]
            if results:
                failed |= {b.get("tool_use_id") for b in results if b.get("is_error")}
                continue
            text = "".join(b.get("text", "") for b in blocks).lstrip()
            if text.startswith(("<command-name>/clear<", "<command-name>/compact<")):
                return at
            if not (e.get("isCompactSummary") or text.startswith(("<local-command-", "Stop hook feedback"))):
                return None   # clear 뒤에 온 새 턴
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def newest_records(names, title_of, folder, since_s):
    """{세션명: since_s 뒤에 쓴 가장 새 기록 경로}, title_of 는 after-clear.py 의 제목 읽기"""
    paths = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".jsonl")]
    out = {}
    for path in sorted((p for p in paths if os.path.getmtime(p) >= since_s), key=os.path.getmtime, reverse=True):
        if len(out) == len(names):
            break
        title = title_of({"transcript_path": path})
        if title in names:
            out.setdefault(title, path)
    return out


def reported_working(row, root):
    """팀장의 그룹장 보고 "## 사람" 절에 그 팀원 줄("- <역할>: ")이 있고 쉼이 아니면 True"""
    text = read_head(os.path.join(root, f"그룹장/{team_of(row)}-팀장-report.md"))[1]
    mine = re.compile(rf"- {re.escape(short_role(row))}\s*:")
    lines = [ln for s in SECTION_RE.split(text)[1:] if s.startswith("## 사람") for ln in s.splitlines() if mine.match(ln)]
    return bool(lines) and not any(REST_RE.search(ln) for ln in lines)


def idle_line(my_row, roster_rows, title_of, root=MEET, now=None, folder=RECORDS, seen_dir=IDLE_SEEN):
    """팀장의 턴에, 자기 보고에는 일하는 중인데 세션은 clear 뒤 대기인 팀원 한 줄. 같은 clear 는 한 번. 실패는 빈 글"""
    try:
        if my_row["급"] != "팀장":
            return ""
        now = now or datetime.now().astimezone()
        members = {r["세션명"]: r for r in roster_rows
                   if r["급"] in ("팀원", "인턴") and "PRJ: " + r["상사"] == my_row["세션명"]
                   and team_of(r) in TEAMS and reported_working(r, root)}
        if not members:
            return ""
        seen_path = os.path.join(seen_dir, my_row["세션명"].replace(":", "") + ".json")
        try:
            with open(seen_path, encoding="utf-8") as fh:
                seen = dict(json.load(fh))
        except (OSError, ValueError, TypeError):
            seen = {}
        out = []
        for name, path in sorted(newest_records(members, title_of, folder, now.timestamp() - 86400).items()):
            quiet = now.timestamp() - os.path.getmtime(path)
            at = cleared_at(path, members[name]["id"]) if quiet > IDLE_MIN * 60 else None
            mark = f"{os.path.basename(path)} {at}"
            if at is None or seen.get(name) == mark:
                continue
            seen[name] = mark
            out.append(f"{name.removeprefix('PRJ: ')} 보고는 일하는 중, 세션은 clear 뒤 대기 {int(quiet // 60)}분")
        if out:
            os.makedirs(seen_dir, exist_ok=True)
            with open(seen_path, "w", encoding="utf-8") as fh:
                json.dump(seen, fh, ensure_ascii=False)
        return " / ".join(out)
    except Exception:
        return ""


def prepared_to_compact(row, root):
    """그 팀원의 보고 파일에 `압축 준비:` 줄이 있는가"""
    text = read_head(os.path.join(root, f"{team_of(row)}/{short_role(row)}-report.md"))[1]
    return bool(re.search(r"^\s*-?\s*압축 준비\s*:", text, re.M))


def derived_from_clear(path):
    """기록 첫 줄이 derived-from 이면 비워서 새로 연 기록(턴 전)"""
    try:
        with open(path, "rb") as fh:
            first = json.loads(fh.readline(1 << 20))
        return isinstance(first, dict) and first.get("type") == "derived-from"
    except (OSError, ValueError):
        return False


def has_work_left(compact_path):
    """압축 문서의 `## 진행 중` 절에 "없음" 말고 적힌 줄이 있는가"""
    try:
        with open(compact_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return False
    for sec in re.split(r"^## ", text, flags=re.M)[1:]:
        if sec.startswith("진행 중"):
            body = [ln.strip(" -\t") for ln in sec.splitlines()[1:]]
            return any(b and b not in ("없음", "없다") for b in body)
    return False


def member_loads(my_row, roster_rows, title_of, now=None, folder=RECORDS, root=MEET, compact_dir=None):
    """팀장의 /meeting 턴에 줄 목록: 팀원과 인턴마다 맥락 %와 돌고 있는 것 수, 못 읽은 팀원은 뺌, 실패는 빈 목록
    비운 뒤 새 일이 없는 팀원은 비우기 전 %가 아니라 "비움 뒤 턴 없음", 압축 준비 줄과 진행 중 일이 있고 돌고 있는 것이 0 이면 ", 깨울 차례" """
    try:
        if my_row["급"] != "팀장":
            return []
        now = now or datetime.now().astimezone()
        members = {r["세션명"]: r for r in roster_rows
                   if r["급"] in ("팀원", "인턴") and "PRJ: " + r["상사"] == my_row["세션명"] and team_of(r) in TEAMS}
        spec = importlib.util.spec_from_file_location("drop_side_notes", os.path.join(HERE, "drop-side-notes.py"))
        dsn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dsn)
        spec = importlib.util.spec_from_file_location("after_clear", os.path.join(HERE, "after-clear.py"))
        ac = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ac)
        out = []
        for name, path in sorted(newest_records(set(members), title_of, folder, now.timestamp() - 86400).items()):
            r = members[name]
            pct, running = dsn.ctx_pct(path), dsn.running_tasks(path)
            short = name.removeprefix("PRJ: ")
            if cleared_at(path, r["id"]) is not None or (pct is None and derived_from_clear(path)):
                cp = ac.compact_path(r)
                if compact_dir:
                    cp = os.path.join(compact_dir, os.path.basename(cp))
                wake = running == 0 and prepared_to_compact(r, root) and has_work_left(cp)
                out.append(f"{short} 비움 뒤 턴 없음" + (", 깨울 차례" if wake else ""))
            elif pct is not None:
                out.append(f"{short} 맥락 {pct:.0f}%, 돌고 있는 것 {'모름' if running is None else running}")
        return out
    except Exception:
        return []


def lines_for_event(event, my_row, roster_rows, root=MEET, now=None, task=False):
    """/meeting 턴이면 상대 파일 줄, 그 밖 턴이면 내 회의 빠짐 줄(쉼이면 [TASK] 카드 맥락 줄). task 는 drop-side-notes 가 카드를 읽어 줌"""
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not my_row:
        return []
    if team_of(my_row) not in TEAMS and my_row["역할"] not in ("그룹장", "PM"):
        return []
    if is_meeting_prompt(prompt):
        return check(my_row, roster_rows, root, now)
    line = missed(my_row, root, now) or rest_task_line(my_row, root, task)
    return [line] if line else []


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        spec = importlib.util.spec_from_file_location("after_clear", os.path.join(HERE, "after-clear.py"))
        ac = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ac)
        why = gate(event, ac.find_row(event, ac.roster()))
        if why:
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}
            sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass    # 검사 실패는 통과
    return 0


if __name__ == "__main__":
    sys.exit(main())
