# 펌웨어 세션의 시간과 토큰을 갈래(빌드, 굽기, 벤치, 찾기와 읽기, 고치기, 시험, 기다림, 카드, 기타)로 나눠 낸다. 실행: python -I tools/session/fw_time_split.py 2026-11-18 [팀,팀]
# 대장 확인: 시간
# 세 번째 인자 "세션" 이면 팀 대신 세션별로 묶는다
# 명부와 기록 폴더는 아래 W 가 읽음. 팀 인자를 빼면 명부의 모든 팀
# 토큰: 모델 호출 한 번의 usage(입력, 캐시 읽기, 캐시 쓰기, 출력)를 바로 앞 도구 결과의 갈래에 붙인다. 사람 말이나 카드로 시작한 호출은 "턴 시작"
import sys, os, glob, re, json, time, collections
from datetime import date
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


class W:
    """프로젝트 고유 worklog.py 가 주던 넷을 여기 둔다: 기록 폴더, 제목 키, 명부, 지역 시각"""
    JSONL_DIR = os.path.expanduser("~/.claude/projects/<프로젝트 기록 폴더>")
    TITLE_KEY = b'"customTitle"'

    @staticmethod
    def load_roster():
        """roster.md 를 {세션명: (팀, 역할/급)}, {긴 id: 같은 값} 으로. 팀 칸이 없으면 실"""
        by_name, by_id = {}, {}
        with open(os.path.join(ROOT, "company-docs", "rules", "roster.md"), encoding="utf-8") as fh:
            for ln in fh:
                c = [x.strip() for x in ln.strip().strip("|").split("|")]
                if len(c) >= 7 and c[5].startswith("local_"):
                    team = c[1] if c[1] not in ("-", "") else c[0]
                    val = (team, f"{c[2]}/{c[3]}")
                    by_name[c[4]], by_id[c[5]] = val, val
        return by_name, by_id

    @staticmethod
    def local_dt(ts):
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()

day = date.fromisoformat(sys.argv[1])
by_name, by_id = W.load_roster()
teams = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else {v[0] for v in by_name.values() if v[0] not in ("-", "")}
since = sys.argv[4] if len(sys.argv) > 4 else None    # 네 번째 인자 HH:MM 이면 그 시각 뒤만 센다

RULES = [
    ("기다림", r"benchlock\s+wait|until |sleep "),
    ("굽기", r"STM32_Programmer|flash_|st-flash|openocd"),
    ("벤치", r"benchlock|benchsteps|serial|COM\d|console"),
    ("빌드", r"\bmake\b|cmake|ninja|arm-none|fw_bin|ci_local|build"),
    ("시험", r"pytest|test_|_test|fw_sim"),
    ("찾기와 읽기", r"\bgrep\b|\brg\b|\bcat\b|sed -n|head|tail|git (log|show|diff|grep|blame)|find |ls "),
]

def kind(use):
    n = use.get("name", "")
    if n in ("Grep", "Glob", "Read", "Agent"):
        return "찾기와 읽기"
    if n in ("Edit", "Write", "NotebookEdit"):
        return "고치기"
    if n == "Monitor":
        return "기다림"
    if n.startswith("mcp__ccd_session_mgmt") or n == "SendMessage":
        return "카드"
    if n in ("Bash", "PowerShell"):
        cmd = use.get("input", {}).get("command", "")
        for k, pat in RULES:
            if re.search(pat, cmd, re.I):
                return k
        if re.search(r"python[^\n]*<<|python -c|sed -i", cmd):
            return "고치기"
        return "기타 셸"
    return "기타"

def tok(u):
    return (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
            + u.get("cache_creation_input_tokens", 0) + u.get("output_tokens", 0))

tsec = collections.defaultdict(collections.Counter)    # 팀 -> 갈래 -> 도구 초
model = collections.Counter()                           # 팀 -> 모델 초
ttok = collections.defaultdict(collections.Counter)    # 팀 -> 갈래 -> 토큰
rchr = collections.defaultdict(collections.Counter)    # 팀 -> 갈래 -> 결과 글자 수
sess = collections.Counter()                            # 세션 -> 토큰
calls = collections.Counter()                           # 팀 -> 모델 호출 수
finds = collections.Counter()                          # 팀 -> 찾기와 읽기 호출 수 (Agent 제외)
agents = collections.Counter()                         # 팀 -> Agent 호출 수
tu_seen = set()                                        # 센 호출 id, 같은 호출이 두 줄에 와도 한 번만 셈
turns = collections.Counter()                           # 세션 -> 사람이나 카드로 시작한 턴
peak = collections.Counter()                            # 세션 -> 호출 하나 최대 맥락
key = day.isoformat()

for path in glob.glob(os.path.join(W.JSONL_DIR, "*.jsonl")):
    if os.path.getmtime(path) < time.mktime(day.timetuple()):
        continue
    title, team = None, None
    rows = []
    with open(path, "rb") as f:
        for raw in f:
            if W.TITLE_KEY in raw:
                try:
                    title = json.loads(raw).get("customTitle") or title
                except Exception:
                    pass
                continue
            if b'"timestamp"' not in raw:
                continue
            try:
                e = json.loads(raw)
            except Exception:
                continue
            ts = e.get("timestamp")
            if not ts or W.local_dt(ts).date() != day:
                continue
            if since and W.local_dt(ts).strftime("%H:%M") < since:
                continue
            rows.append(e)
    if not title or title not in by_name or not ({by_name[title][0], by_name[title][1]} & teams):
        continue
    team = title if (len(sys.argv) > 3 and sys.argv[3] == "세션") else by_name[title][0]
    pending, last_kind, seen, prev = {}, "턴 시작", set(), None
    for e in rows:
        t = W.local_dt(e["timestamp"])
        typ = e.get("type")
        msg = e.get("message", {}) or {}
        content = msg.get("content")
        if typ == "assistant":
            if prev and (t - prev).total_seconds() < 1800:
                model[team] += (t - prev).total_seconds()
            mid = msg.get("id")
            if mid and mid not in seen and msg.get("usage"):
                seen.add(mid)
                n = tok(msg["usage"])
                ttok[team][last_kind] += n
                sess[title] += n
                calls[team] += 1
                peak[title] = max(peak[title], n)
            for c in content or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    pending[c.get("id")] = (t, kind(c))
                    if c.get("id") not in tu_seen:
                        tu_seen.add(c.get("id"))
                        if c.get("name") == "Agent":
                            agents[team] += 1
                        elif kind(c) == "찾기와 읽기":
                            finds[team] += 1
        elif typ == "user":
            if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in pending:
                        t0, k = pending.pop(c.get("tool_use_id"))
                        tsec[team][k] += (t - t0).total_seconds()
                        cc = c.get("content")
                        rchr[team][k] += len(cc if isinstance(cc, str) else json.dumps(cc, ensure_ascii=False))
                        last_kind = k
            else:
                last_kind = "턴 시작"
                turns[title] += 1
        prev = t

M = 1e6
for team in sorted(ttok):
    c, tt = tsec[team], ttok[team]
    print(f"[{team}] 모델 {model[team]/60:.0f}분, 도구 {sum(c.values())/60:.0f}분, 모델 호출 {calls[team]}, 토큰 {sum(tt.values())/M:.1f}M, 찾기와 읽기 호출 {finds[team]}, Agent 호출 {agents[team]}")
    print("  시간(분): " + ", ".join(f"{k} {v/60:.0f}" for k, v in c.most_common() if v >= 30))
    print("  토큰(M): " + ", ".join(f"{k} {v/M:.1f}" for k, v in tt.most_common() if v >= 0.05*M))
    print("  결과 글자(k): " + ", ".join(f"{k} {v/1e3:.0f}" for k, v in rchr[team].most_common() if v >= 1e3))
print("[세션 상위] " + ", ".join(f"{s} {v/M:.1f}M(맥락최대 {peak[s]/1e3:.0f}k)" for s, v in sess.most_common(8)))

# 경보: 팀장이나 실장 토큰이 그 팀 팀원 합보다 큼, 실장 턴 80 넘음, 세션 찾기 토큰 비중 30% 넘음
lead_tok, mem_tok = collections.Counter(), collections.Counter()
for t, v in sess.items():
    tm, role = by_name[t][0], by_name[t][1]
    if "팀장" in role:
        lead_tok[tm] = max(lead_tok[tm], v)
    elif "팀원" in role or "인턴" in role:
        mem_tok[tm] += v
for tm, v in lead_tok.items():
    if v > 20 * M and v > mem_tok.get(tm, 0):
        print(f"[경보 직접 작업] {tm} 팀장 {v/M:.0f}M > 팀원 합 {mem_tok[tm]/M:.0f}M")
for t, n in turns.items():
    if "실장" in by_name[t][1] and n > 80:
        print(f"[경보 중계] {t} 턴 {n} > 80")
for t, c in ttok.items():
    if t in by_name and ("팀장" in by_name[t][1] or "실장" in by_name[t][1]) and sum(c.values()) > 20 * M and c["찾기와 읽기"] / sum(c.values()) > 0.3:
        print(f"[경보 찾기] {t} 찾기 {c['찾기와 읽기']/M:.0f}M, {100*c['찾기와 읽기']/sum(c.values()):.0f}%")
