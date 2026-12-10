# 멈춘 계획 찾기: 살아 있는 계획 가운데 받은 팀원의 세션이 최근 n 분 동안 호출 0 인 것. 실행: python -I tools/session/plan_stall.py [--min 30] 분류: plan
# 대장 확인: plans
# 안 쓴 까닭: 계획 파일의 받은 팀원과 PR 병합 여부, 세션 호출 수를 합쳐 멈춤을 가르는 도구가 대장에 없음
"""출력: 멈춘 계획마다 `STALL <계획 파일> <팀원> 0 calls/<n> min`, 끝에 `PLANS alive=N stall=N no_owner=N sec=S`.
살아 있음: 받은 팀원 줄에 `끝(HH:MM)` 이 없고, `## PR 이름` 의 PR 이 없거나 code_repo 에서 MERGED 가 아님. 멈춤: 살아 있고 받은 팀원이 roster 의 한 세션으로 풀리는데 그 세션 호출 수가 0.
받은 팀원 줄이 없거나 roster 로 못 푸는 살아 있는 계획은 no_owner. 호출 수는 tools/session/session_tokens.py 의 표(호출 칸)를 그대로 쓴다.
세션은 이 도구에 아무것도 쓰지 않는다. 필요할 때 사람이나 팀장이 한 줄로 돌린다."""
import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plans as P  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")      # Git Bash 의 cp949 출력에서 팀원 이름이 깨지지 않게(다른 도구와 같은 꼴)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REPO = "<owner>/code_repo"
TOKENS = os.path.join(P.ROOT, "tools", "session", "session_tokens.py")


def roster_rows():
    rows = []
    with open(os.path.join(P.ROOT, "company-docs", "rules", "roster.md"), encoding="utf-8") as fh:
        for ln in fh:
            c = [x.strip() for x in ln.strip().strip("|").split("|")]
            if len(c) >= 7 and c[5].startswith("local_"):
                rows.append({"역할": c[2], "세션명": c[4]})
    return rows


def merged_titles():
    p = subprocess.run(["gh", "pr", "list", "--repo", REPO, "--state", "merged", "--limit", "500", "--json", "title"], capture_output=True, creationflags=NOWIN, timeout=60)
    if p.returncode != 0:
        raise RuntimeError("gh pr list 실패: " + p.stderr.decode("utf-8", "replace")[:100])
    return {x["title"].strip() for x in json.loads(p.stdout.decode("utf-8"))}


def calls_by_title(minutes):
    """session-tokens 표에서 {세션명: 호출 수}. 표에 없는 세션은 그 시간에 호출 0"""
    p = subprocess.run([sys.executable, "-X", "utf8", "-I", TOKENS, "--hours", str(minutes / 60)], capture_output=True, creationflags=NOWIN, timeout=120)
    out = {}
    for ln in p.stdout.decode("utf-8", "replace").splitlines():
        c = re.split(r"\s{2,}", ln.strip())
        if len(c) > 4 and c[0].startswith("PRJ") and c[3].isdigit():
            out[c[0]] = int(c[3])
    return out


def judge(plans, rows, merged, calls, minutes):
    """(STALL 줄 목록, alive, stall, no_owner). plans 는 plans.read_plan 의 딕셔너리 목록"""
    lines, alive, stall, no_owner = [], 0, 0, 0
    for p in plans:
        if p.get("done") or (p["pr"] is not None and p["pr"].strip() in merged):
            continue
        alive += 1
        title = P.owner_title(p["owner"], rows)
        if title is None:
            no_owner += 1
            continue
        if calls.get(title, 0) == 0:
            stall += 1
            lines.append(f"STALL {p['path']} {p['owner']} 0 calls/{minutes:g} min")
    return lines, alive, stall, no_owner


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--min", type=float, default=30)
    a = ap.parse_args()
    t0 = time.time()
    lines, alive, stall, no_owner = judge([P.read_plan(f) for f in P.plan_files()], roster_rows(), merged_titles(), calls_by_title(a.min), a.min)
    print("\n".join(lines))
    print(f"PLANS alive={alive} stall={stall} no_owner={no_owner} sec={time.time() - t0:.1f}")


if __name__ == "__main__":
    main()
