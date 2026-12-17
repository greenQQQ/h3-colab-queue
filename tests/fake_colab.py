# Stand-in for colab-cli (selftest.py): state in $FAKE_DIR. new fails $FAKE_BUSY times with a 503 first.
import json, os, sys, time
from pathlib import Path
D = Path(os.environ["FAKE_DIR"]); D.mkdir(exist_ok=True)
S = D / "state.json"
st = json.loads(S.read_text()) if S.exists() else {"sessions": [], "fails": 0, "execs": 0, "calls": []}
a = sys.argv[1:]
st["calls"].append(a[0])
out, code = "", 0
if a[0] == "new":
    if st["fails"] < int(os.environ.get("FAKE_BUSY", 0)):
        st["fails"] += 1
        out, code = "Error: 503 Service Unavailable", 1
    else:
        st["sessions"].append(a[a.index("-s") + 1]); out = "ok"
elif a[0] == "sessions":
    out = "\n".join(st["sessions"]) or "No active sessions found on server."
elif a[0] == "usage":
    out = f"Current balance: 100.0 compute units\nUsage rate: 0/hr\nActive assignments: {len(st['sessions'])}"
elif a[0] == "stop":
    s = a[a.index("-s") + 1]; st["sessions"] = [x for x in st["sessions"] if x != s]; out = "stopped"
elif a[0] == "exec":
    st["execs"] += 1
    code_txt = Path(a[a.index("-f") + 1]).read_text(encoding="utf-8")
    if "H3QPROBE" in code_txt:  # the stall test freezes the probe; otherwise progress moves every call
        n = 0 if os.environ.get("FAKE_FROZEN") else st["execs"]
        out = "H3QPROBE " + json.dumps({"stage": "generating", "jobs": {}, "step": [n % 8, 8], "models_bytes": 1,
                                        "logs_bytes": n, "guard": True, "guard_minutes_left": 99})
    else:
        out = "guard ok\nH3QEXEC_OK"
elif a[0] == "upload":
    out = "ok"
S.write_text(json.dumps(st))
print(out)
sys.exit(code)
