#!/usr/bin/env python3
"""이름이나 조건으로 프로세스 닫는 명령 막는 훅 (PreToolUse, Bash 와 PowerShell). 실행: python -I tools/hooks/no-kill-by-name.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: session-mgmt 조건: 벤치 중 가능
막음: 이름이나 조건으로 고른 프로세스를 닫는 명령. 같은 PC 에 대표의 창(제품 툴 pythonw 등)이 살아 있어 남의 것이 섞인다.
  taskkill /IM, taskkill /FI(PID 조건 말고), Stop-Process -Name, Get-Process, Get-CimInstance Win32_Process, Get-NetTCPConnection, tasklist, netstat 로 고른 대상을 Stop-Process 나 taskkill 에 넘기는 것,
  pkill, killall, wmic process where ... delete, 이름으로 고른 대상의 .Kill() 과 .Terminate(), pgrep 이나 ps 로 고른 PID 를 kill 에 넘기는 것($(...) 안, xargs, 변수에 받은 뒤).
통과: taskkill /PID <숫자>, Stop-Process -Id <숫자>, kill <숫자>, kill $!, 자기가 띄워 변수에 받은 PID($p.Id, $pid), Get-Process -Id <숫자> 로 고른 대상, 따옴표 안 글과 heredoc 본문,
  ssh 와 docker 같은 원격 명령, pkill -P <자기 PID>.
막으면 permissionDecision deny 와 바른 길을 낸다. 실패와 깨진 JSON 은 rc 0 무출력.
방식: 따옴표 안을 가린 글에서 명령 자리의 이름만 찾는다. powershell -Command, bash -c, cmd /c, eval, -EncodedCommand 는 속을 다시 본다. 변수에 이름 조회 결과를 받은 뒤 그 변수로 닫는 것도 막는다.
"""

import base64
import json
import re
import sys

WATCHED = ("Bash", "PowerShell")
REASON = ("자기가 띄운 PID 만 닫는다. 띄울 때 PID 를 받아 둔다 "
          "(PowerShell 은 Start-Process -PassThru 의 .Id, Bash 는 $!). 이름이나 조건으로 고른 프로세스에는 대표의 창이 섞인다.")
REMOTE = ("ssh", "plink", "sshpass", "docker", "podman", "kubectl", "adb", "scp", "wsl")
WHY = []

# ---- 따옴표 가리기 ----


def close_paren(text, i):
    depth = 0
    for k in range(i, len(text)):
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return len(text) - 1


def mask(text, ps):
    """따옴표 안과 주석을 § 로 가린 같은 길이 글과, 따옴표 목록 [(따옴표 위치, 속 시작, 속 끝, 따옴표 글자)]. 큰따옴표 안 $( ) 는 명령이라 남긴다."""
    out = list(text)
    strings = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "'\"":
            j = i + 1
            keep = []
            while j < n:
                d = text[j]
                if c == '"' and ps and d == "`":
                    j += 2
                    continue
                if c == '"' and not ps and d == "\\":
                    j += 2
                    continue
                if c == '"' and d == "$" and text[j + 1:j + 2] == "(":
                    k = close_paren(text, j + 1)
                    keep.append((j, k + 1))
                    j = k + 1
                    continue
                if d == c:
                    break
                j += 1
            end = min(j, n)
            for k in range(i + 1, end):
                if out[k] != "\n":
                    out[k] = "§"
            for a, b in keep:
                for k in range(a, min(b, n)):
                    out[k] = text[k]
            strings.append((i, i + 1, end, c))
            i = j + 1
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t\n;|&("):
            k = i
            while k < n and text[k] != "\n":
                out[k] = "§"
                k += 1
            i = k
            continue
        if (not ps and c == "\\") or (ps and c == "`"):
            i += 2
            continue
        i += 1
    return "".join(out), strings


def unesc(s, ps, q):
    if q == '"':
        return s.replace('`"', '"').replace('""', '"') if ps else s.replace('\\"', '"')
    return s.replace("''", "'") if ps else s


HD = re.compile(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
SHELLRUN = re.compile(r"(?:^|[\s;|&(])(bash|sh|zsh|dash|pwsh|powershell)(?:\.exe)?\b[^<]*$", re.I)
HERESTR = re.compile(r"@(['\"])[ \t]*\n.*?\n\1@", re.S)


def strip_heredocs(text, bodies):
    """heredoc 본문을 뺀다. bash, powershell 로 흘려 넣는 본문만 bodies 에 모은다."""
    lines = text.split("\n")
    out = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        out.append(ln)
        i += 1
        for m in HD.finditer(ln):
            body = []
            while i < len(lines) and lines[i].strip() != m.group(2):
                body.append(lines[i])
                i += 1
            i += 1
            sm = SHELLRUN.search(ln[:m.start()])
            if sm:
                bodies.append(("\n".join(body), sm.group(1).lower() in ("pwsh", "powershell")))
    return "\n".join(out)


def split_stmts(m, ps):
    res = []
    start = 0
    depth = 0
    n = len(m)
    i = 0
    while i < n:
        c = m[i]
        cut = 0
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth = max(0, depth - 1)
        elif depth == 0:
            prev = m[i - 1] if i else ""
            nxt = m[i + 1] if i + 1 < n else ""
            if c in ";\n":
                if not (c == "\n" and prev == ("`" if ps else "\\")):
                    cut = 1
            elif (c == "&" and nxt == "&") or (c == "|" and nxt == "|"):
                cut = 2
            elif c == "&" and not ps and prev not in "<>&" and nxt not in "<>&":
                cut = 1
        if cut:
            res.append((start, i))
            i += cut
            start = i
            continue
        i += 1
    res.append((start, n))
    return [(a, b) for a, b in res if m[a:b].strip()]


# ---- 규칙 글자 ----
LEAD = (r"(?:(?:^|[|;&({`\n]|\$\()\s*|\b(?:xargs|sudo|nohup|time|exec|env|command|call|start|then|do|else|elif)\b"
        r"(?:\s+-{1,2}[\w=.:{}-]+)*\s+|\s-(?:c|command)\s+|\s//?[ck]\s+)")
PFX = r"(?:[A-Za-z]:)?(?:[\w.~/\\-]*[/\\])?"


def cp(names, flags=0):
    return re.compile(LEAD + PFX + "(" + names + r")(?:\.exe)?(?![\w.$-])", re.M | flags)


CP_TK = cp("taskkill", re.I)
CP_PK = cp("pkill|killall|killall5")
CP_WM = cp("wmic", re.I)
CP_SP_PS = cp("Stop-Process|spps|kill", re.I)
CP_SP_SH = cp("Stop-Process", re.I)
CP_KILL_SH = cp("kill")
CP_CIM = cp("Invoke-CimMethod", re.I)
FIND_PS = re.compile(r"(?<![\w.$-])(?:Get-Process|gps|ps|tasklist|netstat|Get-NetTCPConnection)\b|Win32_Process|\[(?:System\.)?Diagnostics\.Process\]::GetProcess", re.I)
FIND_SH = re.compile(r"(?<![\w.$-])(?:pgrep|pidof|ps|tasklist|lsof|fuser|netstat|Get-Process|wmic)\b|Win32_Process", re.I)
IM = re.compile(r"(?<![\w/.-])(?://|/|--?)im(?=\s|$)", re.I)
FI = re.compile(r"(?<![\w/.-])(?://|/|--?)fi\s+(\"[^\"]*\"|'[^']*'|\S+)", re.I)
PIDFILTER = re.compile(r"^[\"']?\s*pid\s+eq\s+(?:\d+|\$)", re.I)
NAMEPARAM = re.compile(r"(?<![\w-])-(?:n(?:a(?:m(?:e)?)?)?|pro(?:c(?:e(?:s(?:s(?:n(?:a(?:m(?:e)?)?)?)?)?)?)?)?)(?=[\s:=]|$)", re.I)
ID_ONLY = re.compile(r"^\s*(?:-Id\b|-InputObject\b|\d)|ProcessId\s*=\s*['\"]?(?:\d|\$)|\$\$|\$!|^\s*-p\s+\S+|--pid\b|^\s*-ProcessId\b", re.I)
ASSIGN = re.compile(r"^\s*(?:export\s+|local\s+|declare\s+(?:-\w+\s+)?)?\$?([A-Za-z_]\w*)\s*=")
ENC = re.compile(r"\b(?:powershell|pwsh)(?:\.exe)?\b[^\n]*?\s-e(?:nc(?:odedcommand)?)?\s+([A-Za-z0-9+/=]{16,})", re.I)
KILLM = re.compile(r"\.(?:Kill|Terminate)\s*\(", re.I)
WRAPS = (
    (re.compile(r"(?:^|[\s;|&(])(?:powershell|pwsh)(?:\.exe)?\b[^\n]*?\s-(?:c|co|com|comm|comma|comman|command)\s*$", re.I), True),
    (re.compile(r"(?:^|[\s;|&(])(?:bash|sh|zsh|dash)(?:\.exe)?\b[^\n]*?\s-\w*c\s*$", re.I), False),
    (re.compile(r"(?:^|[\s;|&(])cmd(?:\.exe)?\s+(?:/\w+\s+)*?//?[ck]\s*$", re.I), False),
    (re.compile(r"(?:^|[\s;|&(])eval\s*$"), False),
    (re.compile(r"(?:^|[\s;|&(])(?:iex|Invoke-Expression)\s*$", re.I), True),
)
FIRSTWORD = re.compile(r"\s*(?:\w+=\S*\s+)*([\w./\\:-]+)")
ARGEND = re.compile(r"[}\n;]")


def args_after(so, end):
    return ARGEND.split(so[end:], 1)[0]


def literal_ok(args):
    return bool(re.search(r"(?<![\w$.-])\d{2,}(?![\w.])", args)) and not re.search(r"\$\(|`|\(", args)


def byname_finder(sm, so, ps):
    for m in (FIND_PS if ps else FIND_SH).finditer(sm):
        rest = re.split(r"\||\n", so[m.end():], maxsplit=1)[0]
        if not ID_ONLY.search(rest):
            return True
    return False


def check(sm, so, ps, tracked):
    flags = re.I if ps else 0
    byname = byname_finder(sm, so, ps)
    used = any(re.search(r"(?:\$\{?|%)" + re.escape(t) + r"(?![\w])", so, flags) for t in tracked)
    fed = byname or used
    am = ASSIGN.match(sm)
    if am and byname:
        tracked.add(am.group(1).lower() if ps else am.group(1))
    for m in CP_TK.finditer(sm):
        args = args_after(so, m.end())
        if IM.search(args):
            WHY.append("tk-im")
            return True
        if any(not PIDFILTER.match(f.group(1)) for f in FI.finditer(args)):
            WHY.append("tk-fi")
            return True
        if fed and not literal_ok(args):
            WHY.append("tk-fed")
            return True
    for m in (CP_SP_PS if ps else CP_SP_SH).finditer(sm):
        args = args_after(so, m.end())
        if NAMEPARAM.search(args):
            WHY.append("sp-name")
            return True
        if fed and not literal_ok(args):
            WHY.append("sp-fed")
            return True
    for m in CP_PK.finditer(sm):
        args = args_after(so, m.end())
        if re.search(r"(?<![\w-])-P\s+(?:\d+|\$\$|\$!|\$\{?\w+\}?)(?=\s|$)", args):
            continue
        WHY.append("pkill")
        return True
    for m in CP_WM.finditer(sm):
        args = args_after(so, m.end())
        if re.search(r"\bprocess\b", args, re.I) and re.search(r"\bwhere\b", args, re.I) and re.search(r"\b(?:delete|terminate)\b", args, re.I) \
                and not re.search(r"processid\s*=\s*['\"]?\d", args, re.I):
            WHY.append("wmic")
            return True
    if ps:
        if fed and KILLM.search(sm):
            WHY.append("method-kill")
            return True
        for m in CP_CIM.finditer(sm):
            if fed and re.search(r"terminate", args_after(so, m.end()), re.I):
                WHY.append("cim-terminate")
                return True
    else:
        for m in CP_KILL_SH.finditer(sm):
            if fed and not literal_ok(args_after(so, m.end())):
                WHY.append("kill-fed")
                return True
    return False


def scan(text, ps, depth=0):
    if depth > 3:
        return False
    bodies = []
    text = HERESTR.sub("@''@", text) if ps else strip_heredocs(text, bodies)
    for body, bps in bodies:
        if scan(body, bps, depth + 1):
            return True
    for m in ENC.finditer(text):
        try:
            if scan(base64.b64decode(m.group(1)).decode("utf-16le"), True, depth + 1):
                return True
        except Exception:
            pass
    masked, strings = mask(text, ps)
    tracked = set()
    for a, b in split_stmts(masked, ps):
        sm, so = masked[a:b], text[a:b]
        fm = FIRSTWORD.match(sm)
        if fm and re.sub(r"\.exe$", "", fm.group(1).replace("\\", "/").rsplit("/", 1)[-1].lower()) in REMOTE:
            continue
        for q, cs, ce, qc in strings:
            if not a <= q < b:
                continue
            pre = masked[a:q]
            for rx, wps in WRAPS:
                if rx.search(pre):
                    if scan(unesc(text[cs:ce], ps, qc), wps, depth + 1):
                        return True
                    break
        if check(sm, so, ps, tracked):
            return True
    return False


def violation(cmd, tool="Bash"):
    del WHY[:]
    return scan(cmd, tool == "PowerShell")


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in WATCHED:
        return
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    cmd = tool_input.get("command")
    if not isinstance(cmd, str) or not cmd:
        return
    if not violation(cmd, event.get("tool_name")):
        return
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        run(event)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
