# -*- coding: utf-8 -*-
"""Checks h3q.py with a stand-in colab-cli and a stand-in h3run.py (tests/): no Colab, no GPU, nothing billed.

  python selftest.py            about 1 minute; PASS/FAIL per check, exit code 1 on any failure
"""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""), flush=True)


# ---------------------------------------------------------------- the guard on the VM
class Unassign(http.server.BaseHTTPRequestHandler):
    hits = []

    def do_POST(self):
        Unassign.hits.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Unassign)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ADDR = f"127.0.0.1:{srv.server_address[1]}"


def guard_case(name, conf, beat=False, expect=None, wait=6.0):
    Unassign.hits.clear()
    with tempfile.TemporaryDirectory() as td:
        job = Path(td)
        (job / "heartbeat").touch()
        (job / "guard.json").write_text(json.dumps(conf))
        env = dict(os.environ, H3Q_JOB=str(job), H3Q_GUARD_TICK="0.2", TBE_RUNTIME_ADDR=ADDR)
        p = subprocess.Popen([sys.executable, str(HERE / "h3q_guard.py")], env=env)
        t0 = time.time()
        while time.time() - t0 < wait and p.poll() is None:
            if beat:
                (job / "heartbeat").touch()
            time.sleep(0.2)
        fired = job / "guard_fired.json"
        reason = json.loads(fired.read_text())["reason"] if fired.exists() else None
        p.kill()
        p.wait()
    if expect is None:
        check(name, reason is None and not Unassign.hits, f"fired: {reason}")
    else:
        check(name, bool(reason) and expect in reason and "/unassign" in Unassign.hits, f"reason={reason}")


guard_case("guard: past the deadline -> releases the GPU", {"deadline": time.time() - 1}, expect="deadline")
guard_case("guard: computer silent -> releases the GPU", {"heartbeat_minutes": 0.03}, expect="checked in")
guard_case("guard: computer checking in -> keeps running", {"heartbeat_minutes": 0.03}, beat=True, wait=4)


# ---------------------------------------------------------------- h3q.py run, end to end with stand-ins
def batch(name, jobs, *args, env=None, timeout=90, keep=None):
    """Run `h3q.py run` in a fresh folder; returns (exit code, output, folder, fake colab state, h3run args)."""
    d = Path(tempfile.mkdtemp())
    fake = d / "fake"
    (d / "job").mkdir()
    (d / "job" / "manifest.json").write_text(json.dumps({"gpu": "L4", "jobs": jobs}), encoding="utf-8")
    if keep:
        (d / "job" / "out").mkdir()
        for k in keep:
            (d / "job" / "out" / f"{k}.mp4").write_bytes(b"old " + k.encode())
    e = dict(os.environ, H3Q_COLAB=str(HERE / "tests" / "fake_colab.py"), H3Q_H3RUN=str(HERE / "tests" / "fake_h3run.py"),
             H3Q_HOME=str(d / "home"), FAKE_DIR=str(fake), H3Q_WAIT_SCALE="0.02", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HERE / "h3q.py"), "run", str(d / "job" / "manifest.json"), "--settle", "0",
                        "--probe-seconds", "1", *args], capture_output=True, text=True, encoding="utf-8", env=e, timeout=timeout)
    st = json.loads((fake / "state.json").read_text()) if (fake / "state.json").exists() else {}
    ha = json.loads((fake / "h3run_args.json").read_text()) if (fake / "h3run_args.json").exists() else None
    return p.returncode, p.stdout + p.stderr, d / "job", st, ha


V = lambda i, **k: dict({"id": i, "type": "video", "mode": "text", "prompt": "A cat walks.", "seconds": 5}, **k)  # noqa: E731

code, out, job, st, ha = batch("ok", [V("a")])
live = json.loads((job / "out" / "live.json").read_text(encoding="utf-8"))
check("run: one clip made, GPU released, phase done", code == 0 and (job / "out" / "a.mp4").is_file()
      and st["sessions"] == [] and live["phase"] == "done", out[-600:])
check("run: h3run.py gets the queued session and --stop-after", ha and "--session" in ha and "--stop-after" in ha
      and ha[ha.index("--session") + 1].startswith("h3skill-q-"), ha)
check("run: guard started and heartbeat probes sent", st.get("execs", 0) >= 3 and "upload" in st["calls"], st.get("calls"))
check("run: dashboard sees the clip downloaded", "a" in live.get("downloaded", []) and live["jobs_status"].get("a") == "done", live)

code, out, job, st, ha = batch("busy", [V("a")], "--wait-fast", env={"FAKE_BUSY": "3"})
check("queue: 503 three times, gets the GPU on the 4th try", code == 0 and st["calls"].count("new") == 4
      and "第 4 次" in out, out[-500:])
code, out, job, st, ha = batch("busy no wait", [V("a")], env={"FAKE_BUSY": "1"})
check("queue: without --wait-fast a busy GPU ends the run, nothing billed", code != 0 and st["calls"].count("new") == 1
      and "--wait-fast" in out and ha is None, out[-400:])

code, out, job, st, ha = batch("two", [V("a"), V("b")])
check("two videos need --confirmed before any GPU is opened", code != 0 and "--confirmed" in out and "new" not in st.get("calls", []))

code, out, job, st, ha = batch("skip", [V("a"), V("b")], keep=["a"])
check("skip: a clip already in out/ is not made again", code == 0 and "跳過 1" in out and (job / "out" / "a.mp4").read_bytes() == b"old a")
code, out, job, st, ha = batch("all done", [V("a")], keep=["a"])
check("skip: everything already made -> no GPU opened", code != 0 and "不用開機" in out and "new" not in st.get("calls", []), out[-300:])
code, out, job, st, ha = batch("redo", [V("a"), V("b")], "--redo", "a", "--confirmed", keep=["a", "b"])
olds = [f.name for f in (job / "out").glob("a_舊_*.mp4")]
check("redo: the named clip is made again, the old file kept as a_舊_…", code == 0 and olds
      and (job / "out" / "a.mp4").read_bytes() != b"old a" and (job / "out" / "b.mp4").read_bytes() == b"old b", out[-400:])
code, out, job, st, ha = batch("only", [V("a"), V("b"), V("c", first="@a", mode="frames")], "--only", "c", "--confirmed")
sent = json.loads((job / ".h3q_manifest.json").read_text()) if (job / ".h3q_manifest.json").exists() else None
check("only: makes c and the clip it uses (@a), leaves b alone", code == 0 and (job / "out" / "c.mp4").is_file()
      and (job / "out" / "a.mp4").is_file() and not (job / "out" / "b.mp4").exists() and sent is None, out[-400:])
code, out, job, st, ha = batch("unknown", [V("a")], "--redo", "zz")
check("redo: unknown id refused before any GPU", code != 0 and "zz" in out and "new" not in st.get("calls", []))
code, out, job, st, ha = batch("bad manifest", [{"id": "a", "type": "movie"}])
check("manifest checked by h3run.py's own rules before any GPU", code != 0 and "沒有開機" in out and "new" not in st.get("calls", []), out[-300:])

code, out, job, st, ha = batch("stall", [V("a")], "--stall-minutes", "0.05", env={"FAKE_FROZEN": "1", "FAKE_HANG": "30"})
live = json.loads((job / "out" / "live.json").read_text(encoding="utf-8"))
check("stall: no progress -> batch stopped and GPU released", code != 0 and "卡住" in out and st["sessions"] == []
      and live["phase"] == "failed", out[-500:])


def cancel_case():
    d = Path(tempfile.mkdtemp())
    (d / "job").mkdir()
    (d / "job" / "manifest.json").write_text(json.dumps({"jobs": [V("a")]}), encoding="utf-8")
    e = dict(os.environ, H3Q_COLAB=str(HERE / "tests" / "fake_colab.py"), H3Q_H3RUN=str(HERE / "tests" / "fake_h3run.py"),
             H3Q_HOME=str(d / "home"), FAKE_DIR=str(d / "fake"), FAKE_HANG="30", PYTHONUTF8="1")
    p = subprocess.Popen([sys.executable, str(HERE / "h3q.py"), "run", str(d / "job" / "manifest.json"), "--settle", "0",
                          "--probe-seconds", "1"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=e)
    live = d / "job" / "out" / "live.json"
    t0 = time.time()
    while time.time() - t0 < 30 and not (live.exists() and json.loads(live.read_text(encoding="utf-8")).get("phase") == "running"):
        time.sleep(0.3)
    (d / "job" / "out" / "cancel").touch()  # what the dashboard's stop button does
    p.wait(60)
    st = json.loads((d / "fake" / "state.json").read_text())
    ph = json.loads(live.read_text(encoding="utf-8"))["phase"]
    check("dashboard stop button: batch stopped, GPU released", ph == "cancelled" and st["sessions"] == [], ph)


cancel_case()

# ---------------------------------------------------------------- dashboard
os.environ["H3Q_HOME"] = tempfile.mkdtemp()
import dashboard as D  # noqa: E402

T0 = time.mktime((2026, 12, 12, 12, 0, 0, 0, 0, -1))
hist = [[T0 - 2 * 86400, 200.0], [T0 - 86400, 196.0], [T0 - 43200, 220.0], [T0, 216.0]]
f = D.forecast(hist, 216.0, now=T0, plan={"billing_day": 2, "first_grant": "2026-12-02"})
check("forecast: pace counts only spending, refill date, expiry 90 days", f["per_day"] == 4.0 and f["next_refill"] == "2027-01-02"
      and [e["expires"] for e in f["expiries"]] == ["2027-03-02"], f)
d = Path(tempfile.mkdtemp())
(d / "run.log").write_text("...\n🛑 釋放 GPU：h3skill-x\n", encoding="utf-8")
lv = {"pid": 999999, "phase": "running", "jobs_planned": [{"id": "A"}, {"id": "B"}]}
check("closed early: all clips back -> finished", D.closed_early(d, lv, [{"name": "A.mp4"}, {"name": "B.mp4"}])["phase"] == "ended_done")

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
