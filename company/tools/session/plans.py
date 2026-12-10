# 계획 파일 읽기: 받은 팀원과 PR 이름. 실행: python -I tools/session/plans.py [세션 제목 예: "PRJ: 도구 팀원1"]   (제목을 주면 그 세션이 받은 계획을 최신 순으로, 없으면 모든 계획의 받은 팀원) 묶음: plan
# 대장 확인: plans
# 안 쓴 까닭: 계획 파일(bench-kit/*/plans/*.md)에서 받은 팀원과 PR 이름을 읽는 도구가 대장에 없음
"""계획 파일 규약(company-docs/rules/work-plan.md): 파일 2줄째 `받은 팀원: <roster 역할 이름>(HH:MM)`, `## PR 이름` 아래 첫 `- ` 줄이 PR 제목(없음으로 시작하면 PR 없음).
after-clear.py 와 plan_stall.py 가 같이 쓴다. 받은 팀원이 roster 의 누구인지는 `PRJ: <이름>` 세션명이 같거나, 역할 칸이 같고 그 역할이 roster 에서 하나뿐일 때."""
import glob
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OWNER_RE = re.compile(r"^받은 팀원:\s*([^(]+?)\s*\((\d{1,2}:\d{2})\)")
END_RE = re.compile(r"끝\(\d{1,2}:\d{2}\)")


def plan_files():
    """모든 계획 파일 경로(README 뺌), 날짜 폴더 순"""
    found = glob.glob(os.path.join(ROOT, "bench-kit", "*", "plans", "*.md")) + glob.glob(os.path.join(ROOT, "tools", "work", "*", "plans", "*.md"))
    return sorted(p for p in found if os.path.basename(p) != "README.md")


def read_plan(path):
    """{path(루트 기준), owner(없으면 None), hhmm, pr(없으면 None)}"""
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    m = OWNER_RE.match(lines[1]) if len(lines) > 1 else None
    done = bool(m and END_RE.search(lines[1][m.end():]))      # 받은 팀원 줄 끝에 `끝(HH:MM)` 이 붙은 계획은 끝난 계획
    pr, on = None, False
    for ln in lines:
        if ln.startswith("## "):
            on = ln.strip() == "## PR 이름"
        elif on and ln.startswith("- "):
            t = ln[2:].strip()
            pr = None if t.startswith("없음") else t
            break
    return {"path": os.path.relpath(path, ROOT).replace("\\", "/"), "owner": m.group(1) if m else None, "hhmm": m.group(2) if m else "", "pr": pr, "done": done}


def owner_title(owner, rows):
    """받은 팀원 이름 -> roster 세션명. rows 는 [{역할, 세션명}...]. 못 찾거나 둘 이상이면 None"""
    if owner is None:
        return None
    hit = [r["세션명"] for r in rows if r["세션명"] == f"PRJ: {owner}"]
    if not hit:
        hit = [r["세션명"] for r in rows if r["역할"] == owner]
    return hit[0] if len(hit) == 1 else None


def plans_of(title, rows):
    """그 세션(세션명 title)이 받은 계획 중 끝나지 않은 것, 최신 순(날짜 폴더, 받은 시각)"""
    out = [p for p in map(read_plan, plan_files()) if not p["done"] and owner_title(p["owner"], rows) == title]
    return sorted(out, key=lambda p: (p["path"].split("/")[1], p["hhmm"].zfill(5)), reverse=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rows = []
    for ln in open(os.path.join(ROOT, "company-docs", "rules", "roster.md"), encoding="utf-8"):
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(c) >= 7 and c[5].startswith("local_"):
            rows.append({"역할": c[2], "세션명": c[4]})
    if len(sys.argv) > 1:
        for p in plans_of(sys.argv[1], rows):
            print(p["path"], p["hhmm"], p["pr"] or "PR 없음")
    else:
        for p in map(read_plan, plan_files()):
            print(p["path"], p["owner"] or "받은 팀원 없음", owner_title(p["owner"], rows) or "-")
