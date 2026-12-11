"""Claude 앱 사이드바의 세션 중첩을 company-docs/rules/roster.md 의 상사 열에 맞춘다.

실행: python -I renest.py <프로젝트 루트> [--wait-exit] [--dry-run] [--data <claude-code-sessions 아래 폴더>]
- 사이드바 중첩은 세션 기록 json 의 spawnedFrom(부모)과 startChain(뿌리, 깊이)이 정한다
- 앱이 켜져 있으면 메모리 값으로 파일을 다시 덮어쓴다. 그래서 --wait-exit 로 앱(claude.exe)이 다 꺼질 때까지 기다렸다가 고친다
- 명부 행의 상사가 다른 행의 역할과 같으면 그 행이 부모. 상사가 대표거나 명부에 없으면 맨 위
- 고치기 전 원본을 ~/.claude/session-tree-backup/<시각>/ 에 복사. 기록은 같은 폴더 log.txt
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time

LOCAL = os.environ.get("LOCALAPPDATA", os.path.expanduser("~/AppData/Local"))


def roster_rows(root):
    path = os.path.join(root, "company-docs", "rules", "roster.md")
    rows = []
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    head = None
    for ln in lines:
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if head is None and "긴 id" in c and "상사" in c and "역할" in c:
            head = c
            continue
        if head and len(c) == len(head):
            r = dict(zip(head, c))
            if r["긴 id"].startswith("local_"):
                rows.append(r)
    return rows


def tree(rows):
    """{세션 id: (부모 id 또는 None, 이름)}"""
    by_role = {r["역할"]: r["긴 id"] for r in rows}
    out = {}
    for r in rows:
        parent = by_role.get(r["상사"])
        if parent == r["긴 id"]:
            parent = None
        out[r["긴 id"]] = (parent, r["세션명"])
    return out


def chain(sid, t):
    """뿌리 id 와 깊이. 고리가 있으면 None"""
    seen, cur, depth = {sid}, sid, 0
    while t.get(cur, (None,))[0]:
        cur = t[cur][0]
        if cur in seen:
            return None
        seen.add(cur)
        depth += 1
    return cur, depth


def find_data(ids, given):
    if given:
        return given
    for p in glob.glob(os.path.join(LOCAL, "Claude-Data", "*", "claude-code-sessions", "*", "*")):
        if any(os.path.exists(os.path.join(p, i + ".json")) for i in ids):
            return p
    sys.exit("세션 기록 폴더를 못 찾음. --data 로 준다")


def app_running():
    if os.name != "nt":
        return False
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq claude.exe", "/NH"], capture_output=True, text=True).stdout
    return "claude.exe" in out.lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--wait-exit", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--data")
    ap.add_argument("--timeout", type=int, default=3600, help="앱이 꺼지길 기다리는 초")
    a = ap.parse_args()
    t = tree(roster_rows(os.path.abspath(a.root)))
    data = find_data(list(t), a.data)
    bk = os.path.join(os.path.expanduser("~"), ".claude", "session-tree-backup", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(bk, exist_ok=True)
    log = open(os.path.join(bk, "log.txt"), "a", encoding="utf-8")

    def say(msg):
        print(msg)
        log.write(msg + "\n")
        log.flush()

    if a.wait_exit:
        say("앱이 꺼지길 기다림")
        end = time.time() + a.timeout
        while app_running():
            if time.time() > end:
                say("시간 초과, 고치지 않음")
                return 1
            time.sleep(2)
        time.sleep(2)
    elif app_running() and not a.dry_run:
        say("경고: 앱이 켜져 있음. 앱이 메모리 값으로 다시 덮어쓸 수 있음. --wait-exit 를 권함")
    changed = 0
    for sid, (parent, title) in t.items():
        p = os.path.join(data, sid + ".json")
        if not os.path.exists(p):
            say(f"없음 {title} {sid}")
            continue
        c = chain(sid, t)
        if c is None:
            say(f"고리 {title}, 건너뜀")
            continue
        root_id, depth = c
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
        old = j.get("spawnedFrom") or {}
        if parent:
            new_sf = {"sessionId": parent, "taskId": old.get("taskId") or "task_tree_" + sid[6:14],
                      "title": j.get("title", title), "sideSession": True, "sharedFolder": True,
                      "name": old.get("name") or sid[6:14]}
            new_sc = {"firstSessionId": root_id, "depth": depth}
        else:
            new_sf, new_sc = None, None
        detached = bool(parent and j.get("lineageDetached"))   # 사용자가 떼어 낸 표시가 있으면 앱이 부모를 무시함
        if (old.get("sessionId") if old else None) == (parent or None) and j.get("startChain") == new_sc and not detached:
            continue
        if detached:
            say(f"{title}: 떼어 낸 표시 lineageDetached 를 지움")
        say(f"{title}: {(old or {}).get('sessionId', '맨 위')} -> {parent or '맨 위'}")
        if a.dry_run:
            continue
        shutil.copy2(p, bk)
        if new_sf:
            j["spawnedFrom"], j["startChain"] = new_sf, new_sc
            j.pop("lineageDetached", None)
            j.pop("lineageDetachedBy", None)
        else:
            j.pop("spawnedFrom", None)
            j.pop("startChain", None)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(j, fh, ensure_ascii=False)
        os.replace(tmp, p)
        changed += 1
    say(f"고친 세션 {changed}개, 백업 {bk}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
