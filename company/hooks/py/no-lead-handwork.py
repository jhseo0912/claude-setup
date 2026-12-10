#!/usr/bin/env python3
"""팀장과 실장 세션의 손일 막는 훅 (PreToolUse, Bash PowerShell Edit Write MultiEdit NotebookEdit). 실행: python -I tools/hooks/no-lead-handwork.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 묶음: session-mgmt 조건: 벤치 중 가능
원본: company-docs/rules/operating-principles.md 원칙 2. 팀장과 실장은 배정, 판정, 검토만 하고 코드 편집, 빌드, 굽기, 벤치 명령은 팀원이 한다.
세션 제목: 이벤트의 transcript_path(없으면 session_id)로 기록 jsonl 의 customTitle 을 읽는다(끝 1 MB, 없으면 앞 2 MB). 제목이 "팀장" 이나 "실장" 으로 끝날 때만 아래를 막는다. 제목을 못 읽으면 통과.
막음: md 아닌 파일 Edit Write(NotebookEdit 포함), make cmake g++ gcc ci_local test/run.sh patch2bin gen_makefile build.sh 빌드, git apply(--check --stat --numstat --summary 는 됨), bench_flash STM32_Programmer flash_*.sh 굽기, benchlock run,
  sed -i, python 인라인(heredoc 와 -c)이 파일을 쓰는 것, 코드 확장자 파일로 가는 > 리다이렉트와 tee 와 Set-Content 류.
됨: md 쓰기, Read, Grep, git 읽기, 시험과 검사 스크립트 실행, 따옴표 안 글과 heredoc 본문의 낱말, ssh 와 docker 같은 원격 명령.
막으면 permissionDecision deny 와 넘길 길을 낸다. 실패와 깨진 JSON 은 rc 0 무출력.
명령 읽기는 같은 폴더의 no-kill-by-name.py(따옴표 가리기, heredoc 떼기, 문장 나누기, bash -c 와 powershell -Command 속 보기)와 no-inline-edit.py(저장소 안 파일을 쓰는 python 과 sed -i 판별)를 불러 쓴다. 못 불러오면 그 부분만 건너뛴다.
"""

import base64
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WATCHED = ("Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit")
REASON = ("팀장과 실장 세션은 코드 편집, 빌드, 굽기, 벤치 명령을 하지 않는다. 팀원에게 [TASK] 로 넘긴다. "
          "md 쓰기(설계안, 넘김 파일)와 판정 값을 확인하는 읽기는 된다. 원본 company-docs/rules/operating-principles.md 원칙 2.")
WHY = []
CHUNK = 1 << 20


def load(name):
    try:
        spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(HERE, name + ".py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    except Exception:
        return None


NK = load("no-kill-by-name")
NIE = load("no-inline-edit")

# ---- 세션 제목 ----
TITLE_RE = re.compile(rb'"customTitle"\s*:\s*"((?:[^"\\]|\\.)*)"')


def find_transcript(event):
    p = event.get("transcript_path")
    if isinstance(p, str) and os.path.isfile(p):
        return p
    sid = event.get("session_id")
    if isinstance(sid, str) and re.fullmatch(r"[0-9a-fA-F-]{8,64}", sid):
        base = os.path.join(os.path.expanduser("~"), ".claude", "projects")
        try:
            for d in os.listdir(base):
                q = os.path.join(base, d, sid + ".jsonl")
                if os.path.isfile(q):
                    return q
        except OSError:
            pass
    return None


def session_title(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, size - CHUNK))
        found = TITLE_RE.findall(f.read())
        if not found:
            f.seek(0)
            found = TITLE_RE.findall(f.read(2 * CHUNK))
    return json.loads('"' + found[-1].decode("utf-8") + '"') if found else None


def is_lead(title):
    return isinstance(title, str) and title.strip().endswith(("팀장", "실장"))


# ---- 명령 읽기 ----
CODE_EXT = "c|cc|cpp|cxx|h|hh|hpp|py|sh|bash|ps1|bat|json|tsv|yaml|yml|toml|ioc|ld|mk|cmake|xml|s|asm"
SCRIPT_BUILD = re.compile(r"^(?:patch2bin\.py|gen_makefile\.py|ci_local(?:\.sh)?|fw_bin\w*(?:\.\w+)?|build\.sh)$", re.I)
APPLY_READ = re.compile(r"(?<![\w-])--(?:check|stat|numstat|summary)(?![\w-])")
SCRIPT_FLASH = re.compile(r"^(?:bench_flash\.py|flash_\w+\.(?:sh|py))$", re.I)
PY_INLINE = re.compile(r"\bpython3?(?:\.exe)?\s+(?:(?:-[XW]\s+\S+|-\w+)\s+)*(?:-\s*<<|-c\b)")
PY_WRITE = re.compile(r"open\([^()]*,\s*(?:mode\s*=\s*)?['\"][^'\"]*[wax+][^'\"]*['\"]|\.write_text\(|\.write_bytes\(|shutil\.(?:copy\w*|move)\(|os\.(?:replace|rename)\(")
SED_I = re.compile(r"(?<![\w-])-[A-Za-z]*i(?:\.\S*)?(?=\s|$)|--in-place")
REDIR = re.compile(r"(?:(?<![>&0-9])>>?|\btee\b(?:\s+-a)?)\s*[\"']?([^\s|;&<>\"']+)")
CODEFILE = re.compile(r"\.(?:" + CODE_EXT + r")$", re.I)
PS_WRITER = re.compile(r"(?<![\w.$-])(?:Set-Content|Add-Content|Out-File|sc|ac)\b|WriteAll(?:Text|Lines|Bytes)", re.I)
PS_CODEPATH = re.compile(r"[\w./\\:~$-]+\.(?:" + CODE_EXT + r")\b", re.I)
STM_QUOTED = re.compile(r"(?:^|[|;&({\n]|\$\()\s*[\"']?[^\"'|;&\n]*STM32_Programmer\w*(?:\.exe)?", re.I | re.M)


def cp(names, flags=0):
    return NK.cp(names, flags)


if NK:
    BUILD_CMD = cp(r"make|gmake|mingw32-make|cmake|ninja|g\+\+|gcc|clang\+\+|clang|arm-none-eabi-(?:gcc|g\+\+)|ci_local(?:\.sh)?|test/run\.sh|patch2bin\.py|gen_makefile\.py|build\.sh", re.I)
    APPLY_CMD = cp(r"git(?:\s+-[Cc]\s+\S+)*\s+apply", re.I)
    FLASH_CMD = cp(r"bench_flash\.py|flash_\w+\.(?:sh|py)|STM32_Programmer(?:_CLI)?", re.I)
    INTERP = cp(r"python3?|py|bash|sh|zsh|source|node", re.I)
    SED_CMD = cp("sed", re.I)


def script_of(args):
    """인터프리터 인수에서 스크립트 낱말과 그 뒤 낱말."""
    toks = args.split()
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("-X", "-W"):
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        return t.strip("\"'"), nxt.strip("\"'")
    return "", ""


ENVPFX = re.compile(r"^\s*(?:(?:do|then|else)\s+)?(?:[A-Za-z_]\w*=\S*\s+)+")
TIMEOUT = re.compile(r"^\s*timeout\b(?:\s+-[ks]\s+\S+|\s+-\S+)*\s+\d+[smhd]?\s+", re.I)


def check(sm, so, ps):
    for rx in (ENVPFX, TIMEOUT, ENVPFX):
        m = rx.match(sm) if not ps or rx is TIMEOUT else None
        if m:
            sm = " " * m.end() + sm[m.end():]
            so = " " * m.end() + so[m.end():]
    for m in BUILD_CMD.finditer(sm):
        WHY.append("build")
        return True
    for m in APPLY_CMD.finditer(sm):
        if not APPLY_READ.search(re.split(r"[|&]", NK.args_after(sm, m.end()))[0]):
            WHY.append("git-apply")
            return True
    for m in FLASH_CMD.finditer(sm):
        WHY.append("flash")
        return True
    if STM_QUOTED.search(so):
        WHY.append("flash")
        return True
    for m in INTERP.finditer(sm):
        script, nxt = script_of(re.split(r"[|&]", NK.args_after(so, m.end()))[0])
        base = script.replace("\\", "/").rsplit("/", 1)[-1]
        if script.replace("\\", "/").endswith("test/run.sh") or SCRIPT_BUILD.match(base):
            WHY.append("build")
            return True
        if SCRIPT_FLASH.match(base):
            WHY.append("flash")
            return True
        if re.fullmatch(r"benchlock(?:\.py)?", base, re.I) and nxt in ("run", "build"):
            WHY.append("benchlock")
            return True
    for m in SED_CMD.finditer(sm):
        if SED_I.search(re.split(r"[|&]", NK.args_after(sm, m.end()))[0]):
            WHY.append("sed-i")
            return True
    for m in REDIR.finditer(sm):
        tgt = so[m.start(1):m.end(1)]
        if CODEFILE.search(tgt):
            WHY.append("redirect")
            return True
    if ps and PS_WRITER.search(sm) and PS_CODEPATH.search(so):
        WHY.append("ps-write")
        return True
    return False


def scan(text, ps, depth=0):
    if depth > 3 or NK is None:
        return False
    bodies = []
    text = NK.HERESTR.sub("@''@", text) if ps else NK.strip_heredocs(text, bodies)
    for body, bps in bodies:
        if scan(body, bps, depth + 1):
            return True
    for m in NK.ENC.finditer(text):
        try:
            if scan(base64.b64decode(m.group(1)).decode("utf-16le"), True, depth + 1):
                return True
        except Exception:
            pass
    masked, strings = NK.mask(text, ps)
    for a, b in NK.split_stmts(masked, ps):
        sm, so = masked[a:b], text[a:b]
        fm = NK.FIRSTWORD.match(sm)
        if fm and re.sub(r"\.exe$", "", fm.group(1).replace("\\", "/").rsplit("/", 1)[-1].lower()) in NK.REMOTE:
            continue
        for q, cs, ce, qc in strings:
            if not a <= q < b:
                continue
            pre = masked[a:q]
            for rx, wps in NK.WRAPS:
                if rx.search(pre):
                    if scan(NK.unesc(text[cs:ce], ps, qc), wps, depth + 1):
                        return True
                    break
        if check(sm, so, ps):
            return True
    return False


def shell_blocked(cmd, ps, cwd):
    if scan(cmd, ps):
        return True
    if PY_INLINE.search(cmd) and PY_WRITE.search(cmd):
        WHY.append("py-write")
        return True
    if NIE is not None and not ps and NIE.violation(cmd, cwd):
        WHY.append("py-write")
        return True
    return False


def blocked(tool, tool_input, cwd=None):
    """제목을 안 보고 이 호출이 손일이면 True(팀장과 실장이라고 가정). WHY 에 갈래를 남긴다."""
    del WHY[:]
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        p = tool_input.get("file_path") or tool_input.get("notebook_path")
        if isinstance(p, str) and p and not p.lower().endswith(".md"):
            WHY.append("edit")
            return True
        return False
    cmd = tool_input.get("command")
    if isinstance(cmd, str) and cmd:
        return shell_blocked(cmd, tool == "PowerShell", cwd)
    return False


def run(event):
    if not isinstance(event, dict) or event.get("tool_name") not in WATCHED:
        return
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    path = find_transcript(event)
    if not path:
        return
    if not is_lead(session_title(path)):
        return
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    if not blocked(event["tool_name"], tool_input, cwd):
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
