"""사이드바 트리 맞춤. 세션 JSON 의 spawnedFrom.sessionId 만 바꾼다(앱 종료 필수). 2026-11-12 실행해 검증함.
실행: python -I tools/session/session_tree_apply.py moves.json          # dry-run, 바꿀 내용만 출력
      python -I tools/session/session_tree_apply.py moves.json --apply  # 앱이 꺼진 상태에서만
앱 밖 대기 실행은 session_tree_apply.ps1. 절차 원본은 company-docs/roles/HR/session-create.md
moves.json 형식: {"local_<자식>": "local_<부모>", ...}. 부모를 null 로 쓰면 최상위(spawnedFrom 제거).
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

BASE = os.path.join(os.environ["APPDATA"], "Claude", "claude-code-sessions")


def app_running():
    # 데스크톱 앱만 센다. 세션 CLI(claude-code\...\claude.exe)는 같은 이미지 이름이라 tasklist 로는 못 가른다
    cmd = ("(Get-Process claude -ErrorAction SilentlyContinue | "
           "Where-Object { $_.Path -like '*\\AnthropicClaude\\app-*' } | Measure-Object).Count")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                         capture_output=True, encoding="utf-8", errors="replace").stdout
    return out.strip() not in ("", "0")


def find_json(sid):
    hits = glob.glob(os.path.join(BASE, "*", "*", sid + ".json"))
    return hits[0] if len(hits) == 1 else None


def main():
    moves = json.load(open(sys.argv[1], encoding="utf-8"))
    apply = "--apply" in sys.argv
    if apply and app_running():
        sys.exit("Claude.exe 실행 중. 앱을 완전히 끄고 다시 실행")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bad = 0
    for child, parent in moves.items():
        path = find_json(child)
        # 부모는 존재만 본다. 그룹장은 계정 폴더 3곳에 사본이 있어 find_json 이 중복으로 거른다
        if not path or (parent and not glob.glob(os.path.join(BASE, "*", "*", parent + ".json"))):
            print("없음 또는 중복:", child, parent)
            bad += 1
            continue
        data = json.load(open(path, encoding="utf-8"))
        if parent is None:
            # 최상위: spawnedFrom 키를 지운다 (그룹장 세션과 같은 형태)
            old = (data.get("spawnedFrom") or {}).get("sessionId")
            data.pop("spawnedFrom", None)
            print(child[:14], old and old[:14], "-> (top)")
            if apply:
                shutil.copy2(path, path + ".bak-" + stamp)
                json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            continue
        sf = data.get("spawnedFrom") or {}
        old = sf.get("sessionId")
        sf["sessionId"] = parent
        # start_session 으로 만든 세션은 taskId 와 name 이 이미 있다. 없을 때만 채운다
        sf.setdefault("taskId", "task_" + child[6:14])
        sf.setdefault("name", data.get("title", child))
        sf["lineageDetached"] = False
        data["spawnedFrom"] = sf
        # detach_session 이 최상위에 찍는 표시도 지운다. 안 지우면 사이드바가 계속 떼어진 것으로 본다 (11-18)
        data.pop("lineageDetachedBy", None)
        if data.get("lineageDetached"):
            data["lineageDetached"] = False
        print(child[:14], old and old[:14], "->", parent[:14])
        if apply:
            shutil.copy2(path, path + ".bak-" + stamp)
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
