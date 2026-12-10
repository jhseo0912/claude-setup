"""세션 트리 복구: 떼어진 세션을 spawnedFrom 의 부모로 되돌린다. 실행: python -I tools/session/session_tree_restore.py [--base DIR] [--moves FILE] [--apply] [--wait-min 30] 분류: session-mgmt 조건: 벤치 중 가능
기본은 dry-run. 바뀔 칸과 복구 못 한 줄만 출력하고 아무것도 쓰지 않는다. --apply 는 데스크톱 앱(AnthropicClaude\\app-*)이 완전히 꺼진 뒤에만 쓴다. 꺼질 때까지 상태를 보며 기다리고 상한은 --wait-min 분이다. 쓰기 전에 세션 폴더 전체를 임시 폴더에 백업한다.
떼어진 표시: 최상위 lineageDetached true 또는 spawnedFrom.lineageDetached true. 부모는 spawnedFrom.sessionId 다. 부모가 없거나 그 파일이 없으면 복구하지 않고 줄만 낸다. --moves 파일 {"local_<자식>": "local_<부모>"} 이 있으면 그 값이 우선한다.
정리 칸: 최상위 lineageDetached 는 False, lineageDetachedBy 는 지움, spawnedFrom.lineageDetached 는 False. 복구 못 한 파일은 쓰지 않는다.
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

DEFAULT_BASE = os.path.join(os.environ.get("APPDATA", ""), "Claude", "claude-code-sessions")


def app_state():
    """데스크톱 앱 실행 여부. True 실행 중, False 꺼짐, None 알 수 없음(쓰기 금지 쪽으로 본다)."""
    cmd = ("(Get-Process claude -ErrorAction SilentlyContinue | "
           "Where-Object { $_.Path -like '*\\AnthropicClaude\\app-*' } | Measure-Object).Count")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                         capture_output=True, encoding="utf-8", errors="replace").stdout.strip()
    if out.isdigit():
        return int(out) > 0
    return None


def session_files(base):
    return sorted(glob.glob(os.path.join(base, "*", "*", "*.json")))


def is_detached(d):
    sf = d.get("spawnedFrom") or {}
    return d.get("lineageDetached") is True or sf.get("lineageDetached") is True


def fix(d, child, moves):
    """떼어진 세션 하나를 고친 사본을 낸다. 반환: (새 데이터, 바뀐 칸 목록, 부모 id 또는 None)."""
    new = json.loads(json.dumps(d))
    changes = []
    if new.get("lineageDetached") is True:
        new["lineageDetached"] = False
        changes.append("lineageDetached True->False")
    if "lineageDetachedBy" in new:
        changes.append("lineageDetachedBy 지움 (%s)" % new.pop("lineageDetachedBy"))
    sf = new.get("spawnedFrom")
    if isinstance(sf, dict) and sf.get("lineageDetached") is True:
        sf["lineageDetached"] = False
        changes.append("spawnedFrom.lineageDetached True->False")
    if child in moves:
        parent = moves[child]
    else:
        parent = (sf or {}).get("sessionId")
    if parent and parent != child and sf is None:
        new["spawnedFrom"] = {"sessionId": parent, "taskId": "task_" + child[6:14],
                              "name": new.get("title", child)}
        changes.append("spawnedFrom 생성 (--moves 값)")
    elif parent and parent != child and moves.get(child) and (sf or {}).get("sessionId") != parent:
        new["spawnedFrom"]["sessionId"] = parent
        changes.append("spawnedFrom.sessionId %s->%s" % (sf.get("sessionId", "")[:14], parent[:14]))
    return new, changes, parent


def scan(base, moves):
    files = session_files(base)
    ids = {os.path.basename(p)[:-5] for p in files}
    plans, errors = [], []
    for p in files:
        child = os.path.basename(p)[:-5]
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except Exception as e:
            errors.append((child, str(e)))
            continue
        if not is_detached(d):
            continue
        new, changes, parent = fix(d, child, moves)
        if parent is None:
            status = "부모 없음"
        elif parent not in ids:
            status = "부모 파일 없음"
        else:
            status = "복구"
        plans.append({"path": p, "child": child, "parent": parent, "status": status,
                      "changes": changes, "new": new})
    return files, plans, errors


def print_plan(files, plans, errors, state):
    print("앱 실행 중:", {True: "예", False: "아니오", None: "알 수 없음"}[state])
    print("세션 파일 %d개, 떼어진 세션 %d개" % (len(files), len(plans)))
    for pl in plans:
        print("  %s -> %s [%s] 칸 %d: %s" % (pl["child"][:14], (pl["parent"] or "-")[:14], pl["status"],
                                             len(pl["changes"]), "; ".join(pl["changes"]) or "-"))
    todo = [pl for pl in plans if pl["status"] == "복구"]
    print("복구 대상 %d개, 바뀔 칸 %d개, 복구 못 함 %d개, 읽기 오류 %d개" % (
        len(todo), sum(len(pl["changes"]) for pl in todo),
        len(plans) - len(todo), len(errors)))
    for child, msg in errors:
        print("  읽기 오류:", child[:14], msg)
    return todo


def wait_app_exit(wait_min):
    deadline = time.time() + wait_min * 60
    while app_state() is not False:
        if time.time() >= deadline:
            return False
        time.sleep(1)
    calm = 0
    while calm < 4:
        if time.time() >= deadline:
            return False
        time.sleep(0.5)
        calm = calm + 1 if app_state() is False else 0
    return True


def apply(base, todo):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = os.path.join(tempfile.gettempdir(), "session-tree-backup-" + stamp)
    shutil.copytree(base, bdir)
    print("백업:", bdir)
    for pl in todo:
        tmp = pl["path"] + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(pl["new"], f, ensure_ascii=False)
        os.replace(tmp, pl["path"])
    bad = 0
    for pl in todo:
        with open(pl["path"], encoding="utf-8") as f:
            d = json.load(f)
        ok = not is_detached(d) and "lineageDetachedBy" not in d and (d.get("spawnedFrom") or {}).get("sessionId") == pl["parent"]
        if not ok:
            bad += 1
            print("검증 실패:", pl["child"][:14])
    print("적용 %d개, 검증 실패 %d개" % (len(todo), bad))
    return bad


def main():
    argv = sys.argv[1:]
    base = DEFAULT_BASE
    moves = {}
    wait_min = 30
    if "--base" in argv:
        base = argv[argv.index("--base") + 1]
    if "--moves" in argv:
        with open(argv[argv.index("--moves") + 1], encoding="utf-8") as f:
            moves = json.load(f)
    if "--wait-min" in argv:
        wait_min = float(argv[argv.index("--wait-min") + 1])
    apply_mode = "--apply" in argv

    if apply_mode:
        if not wait_app_exit(wait_min):
            print("시간 초과 또는 앱 다시 켜짐: 쓰지 않음")
            return 2
        print("앱 종료 확인, 상태를 다시 읽음")
    state = app_state()
    files, plans, errors = scan(base, moves)
    todo = print_plan(files, plans, errors, state)
    if not apply_mode:
        print("dry-run: 아무것도 쓰지 않음")
        return 0 if not errors and len(todo) == len(plans) else 1
    if not todo:
        print("복구 대상 없음")
        return 1 if errors or plans else 0
    bad = apply(base, todo)
    return 1 if bad or errors or len(todo) != len(plans) else 0


if __name__ == "__main__":
    sys.exit(main())
