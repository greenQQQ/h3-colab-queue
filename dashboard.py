# -*- coding: utf-8 -*-
"""A status page for the Colab batches, on this computer only (http://127.0.0.1:8766).

  python dashboard.py [--port 8766] [--no-browser]

Shows the account (compute units, burn rate, runtimes alive, a forecast of when the units run out), the current
batch (phase, steps, the VM's off-switch countdown, the log) and past batches with their videos.
Buttons: stop a batch, try the GPU now, release a runtime / all of them. It reads what h3q.py writes
(<out>/live.json, run.log; ~/.config/h3-colab-queue/runs.json) and asks colab-cli, so it sees every
batch started on this computer, by a person or by any AI agent. Standard library only.
"""
import argparse
import http.server
import json
import os
import re
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
import qcommon as H  # noqa: E402

RUNS = H.CONF / "runs.json"
CONF = RUNS.parent
HISTORY = CONF / "units_history.json"  # [[epoch, units], ...]: for the "when will the units run out" forecast
PLAN = CONF / "plan.json"              # {"billing_day": 2, "expire_days": 90}: the user's monthly refill day
ACCOUNT = {"checked_at": 0, "busy": False}
ACTIONS = []  # recent button results shown on the page
LOCK = threading.Lock()


def note(msg):
    with LOCK:
        ACTIONS.append({"t": time.time(), "msg": msg})
        del ACTIONS[:-8]


def refresh_account():
    if ACCOUNT["busy"]:
        return
    ACCOUNT["busy"] = True
    try:
        units, active, raw = H.usage()
        rate = re.search(r"Usage rate:\s*([\d.]+)", raw)
        names, _ = H.sessions()
        record_units(units)
        ACCOUNT["forecast"] = forecast(read_json(HISTORY) or [], units, plan=read_json(PLAN))
        ACCOUNT.update(units=units, active=active, rate=float(rate.group(1)) if rate else None, sessions=names,
                       checked_at=time.time(),
                       logged_in=H.token_ok())
    except Exception as e:  # noqa: BLE001
        ACCOUNT.update(error=str(e)[:300], checked_at=time.time())
    finally:
        ACCOUNT["busy"] = False


def record_units(units, now=None):
    """Keep a balance history: a point when the balance changes, else one every 6 h. Last 3000 points."""
    if units is None:
        return
    now = now or time.time()
    h = read_json(HISTORY) or []
    if not h or abs(h[-1][1] - units) >= 0.005 or now - h[-1][0] >= 6 * 3600:
        h.append([round(now), round(units, 2)])
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(h[-3000:]), encoding="utf-8")


def add_months(y, m, k):
    m += k
    return y + (m - 1) // 12, (m - 1) % 12 + 1


def forecast(history, units, now=None, plan=None):
    """When the balance reaches 0 at the recent pace, the next refill, and the 90-day expiry of past refills.
    Pace = units spent (drops only; refills ignored) over the last 14 days of history (at least the span we have)."""
    import calendar
    import datetime as dt
    now = now or time.time()
    plan = plan or {}
    day, expire = int(plan.get("billing_day") or 0), int(plan.get("expire_days") or 90)
    f = {"units": units, "billing_day": day or None, "expire_days": expire}
    pts = [p for p in history if p[0] >= now - 14 * 86400]
    if len(pts) >= 2:
        spent = sum(max(0.0, a[1] - b[1]) for a, b in zip(pts, pts[1:]))
        span_days = max((now - pts[0][0]) / 86400, 1 / 24)
        f.update(spent=round(spent, 2), span_days=round(span_days, 2), per_day=round(spent / span_days, 2),
                 short=span_days < 3)
        if spent > 0 and units:
            f["empty_at"] = now + units / (spent / span_days) * 86400
    today = dt.date.fromtimestamp(now)
    if day:
        def on(y, m):
            return dt.date(y, m, min(day, calendar.monthrange(y, m)[1]))
        nxt = on(today.year, today.month)
        if nxt <= today:
            nxt = on(*add_months(today.year, today.month, 1))
        f["next_refill"] = nxt.isoformat()
        f["days_to_refill"] = (nxt - today).days
        if f.get("per_day") is not None and units is not None:
            f["left_at_refill"] = round(max(0.0, units - f["per_day"] * f["days_to_refill"]), 1)
        first = dt.date.fromisoformat(plan["first_grant"]) if plan.get("first_grant") else None
        past = [on(*add_months(today.year, today.month, -k)) for k in range(0, 5)]
        f["expiries"] = [{"granted": g.isoformat(), "expires": (g + dt.timedelta(days=expire)).isoformat()}
                         for g in sorted(past) if g <= today and g + dt.timedelta(days=expire) > today
                         and (first is None or g >= first)]
        f["known_grants"] = first is not None
        if first is not None and len(f["expiries"]) == 1 and units:  # every unit left came from that one refill
            e = dt.date.fromisoformat(f["expiries"][0]["expires"])
            f["use_by_per_day"] = round(units / max(1, (e - today).days), 2)
    return f


def account_loop():
    while True:
        refresh_account()
        time.sleep(60)


def runs():
    try:
        rows = json.loads(RUNS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    return [Path(r["out"]) for r in rows if Path(r["out"]).is_dir()]


def read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def tail(p, n=80):
    try:
        with p.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 24000))
            return f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return []


END_PHASES = ("done", "failed", "kept", "gave_up", "cancelled", "ended_done", "ended")


def closed_early(out, live, vids):
    """h3q.py was closed before it wrote its last state (e.g. the terminal that started it was closed).
    The batch ended at the last thing it wrote; it counts as finished if every planned clip came back."""
    ended = max([f.stat().st_mtime for f in (out / "live.json", out / "run.log") if f.exists()] or [live.get("updated") or 0])
    planned = [j.get("id") for j in live.get("jobs_planned") or []]
    have = {v["name"][:-4] for v in vids} | set(live.get("downloaded") or [])
    released = any("釋放 GPU" in line for line in tail(out / "run.log", 6))
    done = bool(planned) and all(p in have for p in planned)
    return dict(live, phase="ended_done" if done else "ended", updated=ended, ended_at=ended, released=released)


def run_state(out, full):
    live = read_json(out / "live.json") or {}
    res = read_json(out / "results.json") or {}
    vids = sorted(({"name": v.name, "bytes": v.stat().st_size, "mtime": v.stat().st_mtime} for v in out.glob("*.mp4")),
                  key=lambda v: v["mtime"])
    alive = H.pid_alive(live.get("pid")) if live.get("pid") else False
    if live and not alive and live.get("phase") not in END_PHASES:
        live = closed_early(out, live, vids)
    d = {"out": str(out), "name": out.parent.name, "live": live, "videos": vids,
         "runner_alive": alive,
         "results": {k: res.get(k) for k in ("minutes", "error", "jobs", "gpu", "session", "uploads")}}
    if full:
        d["log"] = tail(out / "run.log")
    return d


def state(selected):
    outs = runs()
    sel = Path(selected) if selected and Path(selected) in outs else (outs[-1] if outs else None)
    with LOCK:
        acts = list(ACTIONS)
    return {"now": time.time(), "account": {k: v for k, v in ACCOUNT.items() if k != "busy"},
            "account_busy": ACCOUNT["busy"], "actions": acts,
            "runs": [run_state(o, o == sel) for o in reversed(outs)], "selected": str(sel) if sel else None}


def release(names):
    for n in names:
        note(f"關機中：{n}")
        out = H.colab("stop", "-s", n, timeout=300, check=False)
        note(f"已送出關機：{n} {out.strip()[-120:]}")
    refresh_account()


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/":
            return self._send(200, (HERE / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/state":
            return self._send(200, state(q.get("out")))
        if u.path == "/video":
            out = Path(q.get("out", ""))
            name = Path(q.get("name", "")).name
            if out not in runs() or not name.endswith(".mp4") or not (out / name).is_file():
                return self._send(404, {"error": "not found"})
            return self._video(out / name)
        self._send(404, {"error": "not found"})

    def _video(self, path):
        size = path.stat().st_size
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        start, end = 0, size - 1
        if m:
            start = int(m.group(1) or 0)
            end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        with path.open("rb") as f:
            f.seek(start)
            data = f.read(end - start + 1)
        extra = {"Accept-Ranges": "bytes"}
        if m:
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._send(206 if m else 200, data, "video/mp4", extra)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        # a custom header: a web page from another site cannot send it without the browser asking first
        if self.headers.get("X-Dashboard") != "1":
            return self._send(403, {"error": "forbidden"})
        body = json.loads(raw or b"{}")
        path = urllib.parse.urlparse(self.path).path
        if path in ("/api/cancel", "/api/retry"):
            out = Path(body.get("out", ""))
            if out not in runs():
                return self._send(404, {"error": "unknown batch"})
            (out / ("cancel" if path == "/api/cancel" else "retry_now")).touch()
            note(("已要求停止這批（程式會關機）：" if path == "/api/cancel" else "已要求立刻再試 GPU：") + out.parent.name)
            return self._send(200, {"ok": True})
        if path == "/api/stop":
            alive = ACCOUNT.get("sessions") or []
            names = alive if body.get("all") else [n for n in [body.get("session")] if n in alive]
            if not names:
                return self._send(400, {"error": "沒有這台機器（或已經關了）"})
            threading.Thread(target=release, args=(names,), daemon=True).start()
            return self._send(200, {"ok": True, "stopping": names})
        if path == "/api/refresh":
            threading.Thread(target=refresh_account, daemon=True).start()
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)  # this computer only
    threading.Thread(target=account_loop, daemon=True).start()
    url = f"http://127.0.0.1:{a.port}/"
    print(f"狀態網頁：{url}（Ctrl+C 結束；關掉網頁不影響正在跑的批次）", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
