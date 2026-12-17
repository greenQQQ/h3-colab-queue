# -*- coding: utf-8 -*-
"""Runs ON the Colab VM as its own background process (started by h3q.py): the VM's own off switch.

It releases the runtime (stops the billing) by itself when
  - the hard deadline in guard.json has passed (batch time limit, or the end of the keep-alive time), or
  - the computer stopped checking in: heartbeat (touched by h3q.py every few minutes) is older than
    heartbeat_minutes (0 = this check is off, e.g. while the GPU waits idle for a next batch).
So a computer that sleeps, loses its network or crashes cannot leave a GPU billing for hours.

guard.json (written by h3q.py, times are this VM's clock): {"deadline": epoch, "heartbeat_minutes": 20}
The release is the same call google.colab.runtime.unassign() makes: POST http://$TBE_RUNTIME_ADDR/unassign
(tested 2026-12-11 from a detached process through colab-cli: the runtime was gone within a minute).
"""
import json
import os
import time
import urllib.request
from pathlib import Path

JOB = Path(os.environ.get("H3Q_JOB", "/content/h3q"))  # env overrides: selftest.py only
TICK = float(os.environ.get("H3Q_GUARD_TICK", 30))
CONF, BEAT, LOG = JOB / "guard.json", JOB / "heartbeat", JOB / "guard.log"


def say(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%m-%d %H:%M:%S ") + msg + "\n")


def release(reason):
    say("releasing the runtime: " + reason)
    (JOB / "guard_fired.json").write_text(json.dumps({"time": time.time(), "reason": reason}), encoding="utf-8")
    addr = os.environ.get("TBE_RUNTIME_ADDR", "172.28.0.1:8011")
    for _ in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://{addr}/unassign", method="POST"), timeout=30) as r:
                say(f"unassign -> {r.status}")
                if r.status == 200:
                    return
        except Exception as e:  # noqa: BLE001
            say(f"unassign failed: {e}")
        time.sleep(20)


def main():
    say("guard started")
    while True:
        time.sleep(TICK)
        try:
            conf = json.loads(CONF.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 (no config yet: nothing to enforce)
            continue
        now = time.time()
        if conf.get("deadline") and now > conf["deadline"]:
            return release(f"deadline passed ({(now - conf['deadline']) / 60:.0f} min ago)")
        hb = float(conf.get("heartbeat_minutes") or 0)
        if hb > 0:
            last = max(BEAT.stat().st_mtime if BEAT.exists() else 0, CONF.stat().st_mtime)
            if now - last > hb * 60:
                return release(f"the computer has not checked in for {(now - last) / 60:.0f} min")


if __name__ == "__main__":
    main()
