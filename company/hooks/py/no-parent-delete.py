#!/usr/bin/env python3
"""부모 폴더 지우기 훅 (PreToolUse, Bash PowerShell Write Edit). 실행: python -I tools/hooks/no-parent-delete.py (PreToolUse 가 stdin JSON 으로 부른다, 설정은 그룹장) 분류: files 조건: 항상
원본: CLAUDE.md 일하는 원칙 1 (주인은 하나, 남의 것은 건드리지 않는다), 사고는 11-19 10:48 buildonly 정리 줄이 wt/ 폴더 49개를 비움.
막음(Bash, PowerShell): rmtree, 재귀 rm, Remove-Item -Recurse, git worktree remove 의 지울 경로가 아래 꼴일 때.
  부모(.. , dirname, .parent, parent 변수), 와일드카드, code_repo/wt 자체, 공용 저장소(code_repo/shared-checkout 자체와 그 .git, code_repo/main 자체). git worktree prune 은 막음(그룹장 11-19 13:29). worktree remove 에 --force 또는 -f 가 있으면 막음, 위치와 횟수 무관.
막음(Write, Edit 의 .py 와 .sh): rmtree 나 재귀 rm 의 인자가 dirname, .parent, os.path.join(.., '..') 꼴일 때. # 로 시작하는 주석 줄은 안 본다.
안내: "만든 경로 이름을 그대로 지움" 이 고칠 자리. 막으면 permissionDecision deny. 실패와 깨진 JSON 은 rc 0 무출력으로 통과.
"""

import json
import re
import sys

CMD_TOOLS = ("Bash", "PowerShell")
FILE_TOOLS = ("Write", "Edit")
REASON = ("지울 경로를 만든 이름으로 적어 다시. 지울 경로는 이 세션이 만든 폴더 이름 하나를 그대로 쓴다. "
          "부모(dirname, .parent, ..), 와일드카드, code_repo/wt 자체, 공용 저장소(shared-checkout, 그 .git, code_repo/main)는 다른 세션의 폴더까지 지운다. "
          "worktree 는 git worktree remove <만든 경로> 한 개씩, 임시 폴더는 mkdtemp 로 받은 이름을 지운다. "
          "사고: 11-19 10:48 정리 줄이 Path(w).parent 를 지워 wt/ 폴더 49개가 빔.")

# 파이썬 쪽 위험 꼴: 부모, 위로 가기
PY_PARENT = re.compile(r"\.parents?\b|\bparents\[|\bdirname\(|[\"']\.\.[\"']|[/\\]\.\.[\"']?\s*$|^\s*[\"']?\.\.[\"']?\s*$|^\s*parent\s*$")
PY_WILD = re.compile(r"[\"'][^\"']*[*?]")
# 셸 쪽 위험 꼴(토큰 하나)
SH_PARENT = re.compile(r"dirname|\.parent\b|\$\{?parent\b|^parent$|(?:^|[/\\])\.\.$")
SH_WILD = re.compile(r"(?:^|/)\.?[*?]+(?:/|$)")  # 경로 한 토막이 통째로 * 나 ?. build/*.o 처럼 이름 일부만 와일드카드인 것은 통과
SH_WT = re.compile(r"(?:(?:^|/)code_repo/wt|^\.?/?wt)$")  # 임시 폴더 아래 wt 같은 다른 이름은 통과
# 공용 저장소: 공용 .git 을 담은 폴더(shared-checkout)와 그 .git, 주 체크아웃 code_repo/main
SH_REPO = re.compile(r"(?:^|/)shared-checkout(?:/\.git)?$|(?:^|/)code_repo/main$")
PY_REPO = re.compile(r"shared-checkout(?:[\"']?\s*[/,]\s*[\"']?\.git)?[\"']?\s*$|code_repo[\"']?\s*[/,]\s*[\"']?(?:main|wt)[\"']?\s*$")

RMTREE = re.compile(r"\brmtree\s*\(")
RM_R = re.compile(r"(?<![\w./-])rm\s+((?:-[a-zA-Z]+\s+|--[a-z-]+\s+)*(?:-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)\b[^;&|\n)]*)")
REMOVE_ITEM = re.compile(r"\bRemove-Item\b([^;\n|]*)", re.I)
RECURSE = re.compile(r"(?<![\w-])-r(?:ec\w*)?(?=\s|$)", re.I)
WT_REMOVE = re.compile(r"\bworktree\s+remove\s+([^;&|\n)]*)")
WT_PRUNE = re.compile(r"\bworktree\s+prune\b")
WT_HINT = "worktree 는 --force 없이 remove 로. 안 지워지면 주인에게 숫자와 함께 요청."


def first_arg(text, i):
    """text[i] 는 여는 괄호 바로 뒤. 짝 맞는 닫는 괄호 앞까지에서 맨 윗단계 첫 쉼표 앞을 돌려준다."""
    depth = 0
    for k in range(i, len(text)):
        c = text[k]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return text[i:k]
            depth -= 1
        elif c == "," and depth == 0:
            return text[i:k]
    return text[i:]


def norm(tok):
    t = tok.strip().strip("\"'`")
    t = t.replace("\\", "/").rstrip("/")
    return t


def tokens(args, skip_value_of=()):
    out = []
    toks = args.split()
    k = 0
    while k < len(toks):
        t = toks[k]
        k += 1
        if t.startswith("-") and len(t) > 1:
            if t.lower() in skip_value_of:
                k += 1
            continue
        if ">" in t or t.startswith("2>"):
            break
        out.append(t)
    return out


def bad_token(tok, strict=True):
    raw = tok.strip().strip("\"'`").replace("\\", "/")
    t = norm(tok)
    if SH_PARENT.search(raw) or SH_PARENT.search(t):
        return "부모 경로"
    if strict:
        if SH_WILD.search(raw):
            return "와일드카드"
        if SH_WT.search(t):
            return "code_repo/wt 자체"
        if SH_REPO.search(t):
            return "공용 저장소 자체"
    return ""


def scan_text(text, strict):
    """위험 꼴을 찾으면 (지우는 방법, 경로 식, 까닭), 없으면 None. strict 는 Bash 와 PowerShell, 아니면 소스 파일."""
    for m in RMTREE.finditer(text):
        arg = first_arg(text, m.end()).strip()
        if PY_PARENT.search(arg):
            return ("rmtree", arg, "부모 경로")
        if strict and PY_WILD.search(arg):
            return ("rmtree", arg, "와일드카드")
        if strict and SH_WT.search(norm(arg)):
            return ("rmtree", arg, "code_repo/wt 자체")
        if strict and (PY_REPO.search(arg) or SH_REPO.search(norm(arg))):
            return ("rmtree", arg, "공용 저장소 자체")
    for m in RM_R.finditer(text):
        if re.search(r"\bgit\b[^;&|\n]*$", text[:m.start()]):
            continue
        for tok in tokens(m.group(1)):
            why = bad_token(tok, strict)
            if why:
                return ("rm -r", tok, why)
    if not strict:
        return None
    for m in REMOVE_ITEM.finditer(text):
        if not RECURSE.search(m.group(1)):
            continue
        for tok in tokens(m.group(1), ("-include", "-exclude", "-filter")):
            why = bad_token(tok)
            if why:
                return ("Remove-Item -Recurse", tok, why)
    for m in WT_REMOVE.finditer(text):
        if any(t in ("--force", "-f") for t in m.group(1).split()):
            return ("worktree remove", "--force 또는 -f", "강제 제거 금지")
        for tok in tokens(m.group(1)):
            why = bad_token(tok)
            if why:
                return ("worktree remove", tok, why)
    for m in WT_PRUNE.finditer(text):
        return ("worktree prune", m.group(0), "prune 금지")
    return None


def judge(data):
    """훅 입력 dict 를 보고 막을 이유(글) 나 None 을 돌려준다."""
    name = data.get("tool_name")
    inp = data.get("input") if isinstance(data.get("input"), dict) else data.get("tool_input")
    if not isinstance(inp, dict):
        return None
    if name in CMD_TOOLS:
        cmd = inp.get("command")
        hit = scan_text(cmd, True) if isinstance(cmd, str) else None
    elif name in FILE_TOOLS:
        path = inp.get("file_path")
        body = inp.get("content") if name == "Write" else inp.get("new_string")
        if not (isinstance(path, str) and path.lower().endswith((".py", ".sh")) and isinstance(body, str)):
            return None
        hit = scan_text("\n".join(ln for ln in body.split("\n") if not ln.lstrip().startswith("#")), False)
    else:
        return None
    if not hit:
        return None
    msg = f"{REASON} 막힌 곳: {hit[0]} {hit[1][:80]} ({hit[2]})"
    if hit[0].startswith("worktree"):
        msg += " " + WT_HINT
    return msg


def main():
    try:
        data = json.load(sys.stdin)
        why = judge(data) if isinstance(data, dict) else None
    except Exception:
        return 0
    if why:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
