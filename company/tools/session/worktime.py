"""일 시간 기록기. 실행: python tools/session/worktime.py start <카드> <예상분> | done <카드> | report [--date YYYY-MM-DD] 분류: session-mgmt 조건: 벤치 중 가능
공통 인자: --who (없으면 환경 변수 PRJ_WHO, 그 밖은 '-'), --team (없으면 환경 변수 PRJ_TEAM, 그 다음 카드 머리로 짐작, 못 짐작하면 rc 64), --file (기본 ~/.prj/worktime.tsv), --now ISO 시각(시험용)
기록 열: 종류(start|done), 카드, 누구, 팀, 시각 ISO, 예상분(start 만). 첫 줄은 머리 행.
동시 쓰기: 같은 폴더의 worktime.lock 을 O_CREAT|O_EXCL 로 잡는다. 0.02 s 간격 재시도, 상한 2 s.
"""

import argparse
import datetime as dt
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

DEFAULT_FILE = "~/.prj/worktime.tsv"
HEADER = "종류\t카드\t누구\t팀\t시각\t예상분"
LOCK_NAME = "worktime.lock"
LOCK_TIMEOUT = 2.0
LOCK_STEP = 0.02
WASTE_RATIO = 2.0


TEAM_PREFIXES = [
    ("FW-ARCH", "arch"),
    ("FW-CTRL", "ctrl"),
    ("FW-COMM", "comm"),
    ("FW-SIL", "fwsil"),
    ("FW-BENCH", "bench"),
    ("DOGU", "tool"),
    ("TOOL", "proc"),
    ("CKT", "ckt"),
    ("PM", "pm"),
    ("HR", "hr"),
    ("GRP", "grp"),
]


def guess_team(card):
    """카드 id 머리로 팀을 짐작한다. 긴 머리를 먼저 본다. 못 짐작하면 None."""
    upper = card.upper()
    for prefix, team in sorted(TEAM_PREFIXES, key=lambda p: -len(p[0])):
        if upper.startswith(prefix):
            return team
    return None


def ident(args, card):
    """누구, 팀을 정한다. 팀은 --team, PRJ_TEAM, 카드 머리 순. 누구가 없으면 '-'."""
    who = args.who or os.environ.get("PRJ_WHO") or "-"
    team = args.team or os.environ.get("PRJ_TEAM") or guess_team(card)
    if not team:
        print("--team 필요. 카드 머리로 팀을 짐작하지 못했다", file=sys.stderr)
        sys.exit(64)
    return who, team


def now_of(args):
    if args.now:
        return dt.datetime.fromisoformat(args.now).replace(microsecond=0)
    return dt.datetime.now().replace(microsecond=0)


def read_rows(path):
    """기록을 dict 목록으로 낸다. 머리 행과 열 수가 틀린 줄은 뺀다."""
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for raw in f.read().splitlines():
            cells = raw.split("\t")
            if len(cells) != 6 or cells[0] == "종류":
                continue
            kind, card, who, team, iso, est = cells
            rows.append({"kind": kind, "card": card, "who": who, "team": team, "iso": iso, "est": est})
    return rows


def locked_append(path, fields):
    """잠금을 잡고 한 줄을 덧붙인다. 쓰고 나서 잠금 파일을 지운다."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    lock = os.path.join(folder, LOCK_NAME)
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                print(f"잠금 시간 초과 2 s: {lock}", file=sys.stderr)
                sys.exit(75)
            time.sleep(LOCK_STEP)
    try:
        os.close(fd)
        new_file = not os.path.exists(path)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            if new_file:
                f.write(HEADER + "\n")
            f.write("\t".join(fields) + "\n")
    finally:
        os.remove(lock)


def fmt_num(x):
    return f"{x:g}"


def cmd_start(args):
    who, team = ident(args, args.card)
    t = now_of(args)
    est = args.est
    if est <= 0:
        print("예상 분은 0보다 커야 한다", file=sys.stderr)
        return 2
    locked_append(args.file, ["start", args.card, who, team, t.isoformat(), fmt_num(est)])
    print(f"start {args.card} {t:%Y-%m-%d %H:%M:%S} 예상 {fmt_num(est)}분")
    return 0


def cmd_done(args):
    who, team = ident(args, args.card)
    rows = read_rows(args.file)
    start = None
    for row in rows:
        if row["kind"] == "start" and row["card"] == args.card:
            start = row
    if start is None:
        print(f"start 없음: {args.card}", file=sys.stderr)
        return 2
    t = now_of(args)
    elapsed = (t - dt.datetime.fromisoformat(start["iso"])).total_seconds() / 60
    est = float(start["est"])
    locked_append(args.file, ["done", args.card, who, team, t.isoformat(), ""])
    print(f"걸린: {elapsed:.1f}분, 예상 {fmt_num(est)}분")
    if elapsed > WASTE_RATIO * est:
        print(f"[WASTE] {args.card}, {elapsed:.1f}분, 예상 {fmt_num(est)}분의 {elapsed / est:.1f}배")
    return 0


def cmd_report(args):
    date = args.date or now_of(args).date().isoformat()
    dt.date.fromisoformat(date)
    rows = read_rows(args.file)
    last_start = {}
    teams = {}  # 팀 -> [건수, 걸린 합, 예상 합, 두배초과 카드 목록], 처음 나온 순서
    total = [0, 0.0, 0.0, []]
    for row in rows:
        if row["kind"] == "start":
            last_start[row["card"]] = row
            continue
        if row["kind"] != "done" or not row["iso"].startswith(date):
            continue
        start = last_start.get(row["card"])
        if start is None:
            continue
        elapsed = (dt.datetime.fromisoformat(row["iso"]) - dt.datetime.fromisoformat(start["iso"])).total_seconds() / 60
        est = float(start["est"])
        over = elapsed > WASTE_RATIO * est
        acc = teams.setdefault(row["team"], [0, 0.0, 0.0, []])
        for bucket in (acc, total):
            bucket[0] += 1
            bucket[1] += elapsed
            bucket[2] += est
            if over:
                bucket[3].append(row["card"])
    if total[0] == 0:
        print(f"끝난 일 없음 ({date})")
        return 0
    for team, (cnt, got, want, over) in teams.items():
        print(f"{team} 끝 {cnt}건 걸린/예상 {got / want:.2f} 두배초과 {', '.join(over) or '없음'}")
    cnt, got, want, over = total
    print(f"합계 {date} {cnt}건 걸린/예상 {got / want:.2f} 두배초과 {len(over)}건")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="일 시간 기록기")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--who")
        sp.add_argument("--team")
        sp.add_argument("--file", default=DEFAULT_FILE)
        sp.add_argument("--now", help="현재 시각 대신 쓸 ISO 시각. 시험용")

    sp = sub.add_parser("start")
    sp.add_argument("card")
    sp.add_argument("est", type=float)
    common(sp)
    sp.set_defaults(func=cmd_start)

    sp = sub.add_parser("done")
    sp.add_argument("card")
    common(sp)
    sp.set_defaults(func=cmd_done)

    sp = sub.add_parser("report")
    sp.add_argument("--date")
    common(sp)
    sp.set_defaults(func=cmd_report)
    return p


def main(argv):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
