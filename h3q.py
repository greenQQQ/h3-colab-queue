# -*- coding: utf-8 -*-
"""h3-colab-queue: a GPU queue, a guard and a status page around dseditor/h3-colab-skill.

The pictures, videos and voices are made by h3run.py of h3-colab-skill (downloaded from its GitHub by `setup`).
This tool adds what happens around it:
  - waits for a free Colab GPU (retries 15, 25, 45, 75, 90 s, then every 90 s; up to 6 h; waiting costs nothing)
  - starts a guard ON the Colab VM that releases the GPU by itself if this computer stops checking in
    (sleep, crash, closed terminal) or the batch passes its time limit
  - stops a batch that makes no progress for --stall-minutes
  - skips what is already in out/, redoes the clips you name (the old file is kept), writes out/live.json for
    the status page (dashboard.py)

  python h3q.py setup                        install colab-cli, download h3-colab-skill
  python h3q.py check                        login, compute units, runtimes alive
  python h3q.py run <manifest.json> [--gpu L4] [--wait-fast] [--max-minutes 150] [--redo id,id] [--only id,id]
  python h3q.py sessions | stop --session NAME | stop --all
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import qcommon as Q

HERE = Path(__file__).resolve().parent
SKILL_REPO = "https://github.com/dseditor/h3-colab-skill"
NOTEBOOK_REPO = "https://github.com/dseditor/minimax-h3-colab"
VENDOR = HERE / "vendor"
RUNS = Q.CONF / "runs.json"
GPUS = ("L4", "G4", "A100", "H100")  # same list as h3run.py: colab-cli turns an unknown name into A100
FAST_WAIT = (15, 25, 45, 75, 90)      # seconds between GPU tries; the last one repeats
OUT_EXT = (".png", ".jpg", ".webp", ".mp4", ".wav", ".flac")  # what h3run.py counts as finished
VM = "/content/h3q"


def skill_dir():
    return Path(os.environ.get("H3Q_SKILL") or VENDOR / "h3-colab-skill" / "h3-multimodal-colab")


def h3run_path():
    return Path(os.environ.get("H3Q_H3RUN") or skill_dir() / "scripts" / "h3run.py")


# ---------------------------------------------------------------- setup / check
def git(*a, cwd=None):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def fetch_repo(url, dst, ref=None):
    if (dst / ".git").exists():
        print(f"🔄 更新 {url}", flush=True)
        r = git("pull", "--ff-only", cwd=dst)
    else:
        print(f"⬇️ 下載 {url}", flush=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        r = git("clone", url, str(dst))
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    if ref:
        r = git("checkout", ref, cwd=dst)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
    head = git("log", "-1", "--format=%h %cd %s", "--date=short", cwd=dst).stdout.strip()
    print(f"   → {dst}（{head}）", flush=True)


def setup(args):
    if not shutil.which("git"):
        sys.exit("需要 git：https://git-scm.com/downloads")
    try:
        Q.colab_cmd()
        print("✅ 已經有 colab-cli", flush=True)
    except SystemExit:
        if not shutil.which("uv"):
            sys.exit("需要 uv 來安裝 colab-cli：https://docs.astral.sh/uv/getting-started/installation/")
        print("⬇️ 安裝 google-colab-cli（uv tool install google-colab-cli）", flush=True)
        subprocess.run(["uv", "tool", "install", "google-colab-cli"], check=True)
    fetch_repo(SKILL_REPO, VENDOR / "h3-colab-skill", args.ref)
    if args.notebooks:
        fetch_repo(NOTEBOOK_REPO, VENDOR / "minimax-h3-colab")
    if not h3run_path().is_file():
        sys.exit(f"下載的 h3-colab-skill 裡找不到 {h3run_path()}：它的結構可能改了，請回報")
    print("\n下一步：登入 Colab（只要一次）", flush=True)
    print(f"  python \"{skill_dir() / 'scripts' / 'colab_login.py'}\" url", flush=True)
    print("  python h3q.py check", flush=True)


def check(_args):
    print("colab：", " ".join(Q.colab_cmd()))
    print("h3-colab-skill：", h3run_path() if h3run_path().is_file() else "❌ 還沒下載（python h3q.py setup）")
    print("登入：", "✅ 已登入" if Q.token_ok() else "❌ 還沒登入（見 README）")
    if Q.token_ok():
        units, active, _ = Q.usage()
        print("運算單元：", units)
        print("開著的機器：", active)


def stop(args):
    names = Q.sessions()[0] if args.all else [args.session]
    for n in names:
        if n:
            print(f"🛑 {n}", flush=True)
            Q.colab("stop", "-s", n, timeout=300, check=False)


# ---------------------------------------------------------------- manifest: validate, plan, redo
def load_h3run():
    spec = importlib.util.spec_from_file_location("h3run", h3run_path())
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(h3run_path().parent))
    spec.loader.exec_module(mod)
    return mod


def validate(manifest):
    """h3run.py's own checks, before any GPU is opened (an error then costs nothing)."""
    if not h3run_path().is_file():
        sys.exit("還沒下載 h3-colab-skill：先執行 python h3q.py setup")
    try:
        m, _ = load_h3run().load_manifest(manifest)
    except SystemExit as e:
        msg = str(e)
        sys.exit(msg if "沒有開機" in msg else f"manifest 有問題，沒有開機：\n{msg}")
    return m


def finished(out_dir, jid):
    return [f for f in sorted(out_dir.glob(f"{jid}.*")) if f.suffix in OUT_EXT]


def keep_old(f):
    """A clip being redone: the previous file becomes <id>_舊_<MMDD-HHMM>.<ext>, never overwritten."""
    stamp = time.strftime("%m%d-%H%M", time.localtime(f.stat().st_mtime))
    old, n = f.with_name(f"{f.stem}_舊_{stamp}{f.suffix}"), 1
    while old.exists():
        n += 1
        old = f.with_name(f"{f.stem}_舊_{stamp}_{n}{f.suffix}")
    f.rename(old)
    return old


def refs(j):
    """ids of earlier jobs this job uses (@id)."""
    vals = list(j.get("inputs", [])) + list(j.get("voices", [])) + [j.get(k) for k in ("first", "last", "extend", "drive_audio")]
    out = {v[1:] for v in vals if isinstance(v, str) and v.startswith("@")}
    if isinstance(j.get("extend"), str) and not j["extend"].startswith("@") and "." not in j["extend"]:
        out.add(j["extend"])  # extend may name a job id without @
    return out


def plan(manifest, args):
    """Returns (manifest path to hand to h3run.py, ids to make, ids skipped). Named clips are redone: their
    old file is renamed first, so h3run.py makes them again. --only keeps the jobs they use (@id) in the
    manifest; h3run.py skips those that are already in out/."""
    manifest = Path(manifest).resolve()
    base, out_dir = manifest.parent, manifest.parent / "out"
    raw = json.loads(manifest.read_text(encoding="utf-8"))
    ids = [j["id"] for j in raw["jobs"]]
    pick = lambda s: {x.strip() for x in (s or "").split(",") if x.strip()}  # noqa: E731
    redo, only = pick(args.redo), pick(args.only)
    unknown = (redo | only) - set(ids)
    if unknown:
        sys.exit(f"manifest 裡沒有這些 id：{sorted(unknown)}（有的是：{ids}）")
    named = set(ids) if args.force else redo | only
    keep = set(ids)
    if only:
        keep, todo = set(), list(only)
        by_id = {j["id"]: j for j in raw["jobs"]}
        while todo:
            k = todo.pop()
            if k not in keep:
                keep.add(k)
                todo += [r for r in refs(by_id[k]) if r in by_id]
    make = [i for i in ids if i in keep and (i in named or not finished(out_dir, i))]
    skipped = [i for i in ids if i not in make]
    return manifest, base, out_dir, raw, keep, named, make, skipped


# ---------------------------------------------------------------- status page plumbing
class Cancelled(RuntimeError):
    pass


class Live:
    """<out>/live.json: what this batch is doing now. dashboard.py shows it; its buttons answer through the
    flag files <out>/cancel (stop, release the GPU) and <out>/retry_now (skip the rest of a GPU wait)."""

    def __init__(self, out_dir, manifest, gpu, jobs):
        self.out, self.path = out_dir, out_dir / "live.json"
        out_dir.mkdir(exist_ok=True)
        for f in ("cancel", "retry_now"):
            (out_dir / f).unlink(missing_ok=True)
        self.lock = threading.Lock()
        self.d = {"pid": os.getpid(), "manifest": str(manifest), "gpu": gpu, "started": time.time(), "phase": "starting",
                  "jobs_planned": [{"id": j["id"], "type": j.get("type"), "seconds": j.get("seconds"),
                                    "resolution": j.get("resolution") or j.get("size"), "aspect": j.get("aspect")}
                                   for j in jobs]}
        runs = Q.read_json(RUNS, [])
        runs = [r for r in runs if r.get("out") != str(out_dir)] + [{"out": str(out_dir), "started": time.time()}]
        RUNS.parent.mkdir(parents=True, exist_ok=True)
        RUNS.write_text(json.dumps(runs[-30:], ensure_ascii=False, indent=1), encoding="utf-8")
        self.set()

    def set(self, **kw):
        with self.lock:
            self.d.update(kw, updated=time.time())
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def flag(self, name):
        f = self.out / name
        if f.exists():
            f.unlink(missing_ok=True)
            return True
        return False

    def cancelled(self):
        return (self.out / "cancel").exists()


def wait(live, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if live.cancelled():
            raise Cancelled("從網頁按了停止")
        if live.flag("retry_now"):
            return
        time.sleep(min(2, max(0, end - time.time())))


class Tee:
    def __init__(self, path, stream):
        self.f, self.s = open(path, "a", encoding="utf-8"), stream

    def write(self, x):
        self.s.write(x)
        self.f.write(x)
        self.f.flush()

    def flush(self):
        self.s.flush()
        self.f.flush()


# ---------------------------------------------------------------- GPU queue, guard
def open_gpu(args, gpu, live):
    hours = args.wait_gpu if args.wait_gpu else (6 if args.wait_fast else 0)
    give_up, tries = time.time() + hours * 3600, 0
    while True:
        units, _, _ = Q.usage()
        print(f"💳 剩餘運算單元：{units}", flush=True)
        if units is not None and units < args.min_units:
            raise SystemExit(f"運算單元 {units} 低於 {args.min_units:g}，不開機")
        session = f"{Q.PREFIX}q-{time.strftime('%m%d-%H%M%S')}"
        tries += 1
        print(f"🚀 開一台 {gpu}：{session}（第 {tries} 次）", flush=True)
        live.set(phase="opening", tries=tries, units=units, session=session)
        if Q.open_runtime(session, gpu, settle=args.settle):
            return session
        delay = FAST_WAIT[min(tries - 1, len(FAST_WAIT) - 1)] if args.wait_fast else max(5.0, args.wait_every) * 60
        delay *= float(os.environ.get("H3Q_WAIT_SCALE", 1))  # selftest.py only
        if time.time() + delay > give_up:
            raise SystemExit(f"{gpu} 沒有空位（試了 {tries} 次），這次先不跑，沒有扣點"
                             + ("" if hours else "。要排隊等空位請加 --wait-fast"))
        print(f"⏳ {gpu} 沒有空位，{delay:.0f} 秒後再試（最晚 {time.strftime('%m-%d %H:%M', time.localtime(give_up))}）",
              flush=True)
        live.set(phase="waiting_gpu", next_try=time.time() + delay, give_up=give_up, session=None)
        wait(live, delay)


PROBE = r'''
import json, os, re, subprocess, time
from pathlib import Path
J = Path("{vm}"); J.mkdir(parents=True, exist_ok=True)
(J / "heartbeat").touch()
def size(p):
    try: return os.path.getsize(p)
    except OSError: return 0
models = 0
for root in ("/content/ComfyUI/models", "/content/hf"):
    for dp, _, fs in os.walk(root):
        models += sum(size(os.path.join(dp, f)) for f in fs)
try: st = json.loads(Path("/content/h3job/status.json").read_text())
except Exception: st = {{}}
step = None
try:
    with open("/content/comfyui.log", "rb") as f:
        f.seek(max(0, size("/content/comfyui.log") - 4000)); m = re.findall(rb"(\d+)/(\d+) \[", f.read())
    step = [int(m[-1][0]), int(m[-1][1])] if m else None
except OSError: pass
c = json.loads((J / "guard.json").read_text()) if (J / "guard.json").exists() else {{}}
guard = bool(subprocess.run(["pgrep", "-f", "h3q_guard.py"], capture_output=True, text=True).stdout.strip())
print("H3QPROBE " + json.dumps({{"stage": st.get("stage"), "jobs": {{k: v.get("status") for k, v in (st.get("jobs") or {{}}).items()}},
      "log": (st.get("log") or [])[-3:], "step": step, "models_bytes": models,
      "logs_bytes": size("/content/comfyui.log") + size("/content/h3job/remote_job.log"), "guard": guard,
      "guard_minutes_left": round((c["deadline"] - time.time()) / 60) if c.get("deadline") else None}}))
'''


def start_guard(session, minutes, heartbeat):
    Q.remote_exec(session, f"import os\nos.makedirs('{VM}', exist_ok=True)")
    Q.colab("upload", "-s", session, HERE / "h3q_guard.py", f"{VM}/h3q_guard.py")
    Q.remote_exec(session, f'''
import json, os, subprocess, sys, time
open("{VM}/guard.json", "w").write(json.dumps({{"deadline": time.time() + {minutes * 60:.0f}, "heartbeat_minutes": {heartbeat}}}))
if not subprocess.run(["pgrep", "-f", "h3q_guard.py"], capture_output=True, text=True).stdout.strip():
    subprocess.Popen([sys.executable, "{VM}/h3q_guard.py"], cwd="{VM}", stdout=subprocess.DEVNULL,
                     stderr=subprocess.STDOUT, start_new_session=True)
print("guard ok")''')


def probe(session):
    out = Q.colab("exec", "-s", session, "-f", PROBE_FILE, "--timeout", 90, timeout=150, check=False)
    m = re.search(r"H3QPROBE (\{.*\})", out)
    return json.loads(m.group(1)) if m else None


PROBE_FILE = None


# ---------------------------------------------------------------- run
STATUS_LINE = re.compile(r"^\[\s*[\d.]+ 分\] (\S+) · (.*)$")


def run(args):
    global PROBE_FILE
    manifest, base, out_dir, raw, keep, named, make, skipped = plan(args.manifest, args)
    validate(manifest)
    gpu = (args.gpu or raw.get("gpu") or "L4").upper()
    if gpu not in GPUS:
        sys.exit(f"GPU 只接受 {GPUS}")
    if skipped:
        print(f"⏭️ 跳過 {len(skipped)} 個（out/ 裡已經有，或不在 --only）：{'、'.join(skipped)}", flush=True)
    if not make:
        sys.exit("✅ 全部都已經做好了，這次不用開機（要重做加 --redo <id> 或 --force）")
    print(f"🎬 這次要做 {len(make)} 個：{'、'.join(make)}", flush=True)
    videos = [i for i in make if next(j for j in raw["jobs"] if j["id"] == i).get("type") == "video"]
    if args.dry_run:
        for j in raw["jobs"]:
            if j["id"] in make:
                spec = " ".join(str(j[k]) for k in ("type", "mode", "seconds", "aspect", "resolution") if k in j)
                print(f"   - {j['id']}: {spec}", flush=True)
        print(f"✅ manifest 檢查通過（GPU {gpu}），沒有開機。確認後拿掉 --dry-run 再送"
              + ("，兩支以上影片要加 --confirmed" if len(videos) >= 2 else "") + "。", flush=True)
        return
    if len(videos) >= 2 and not args.confirmed:
        sys.exit("這次要做兩支以上的影片，先跟使用者確認規格（解析度、直式或橫式、秒數），確認後加 --confirmed 再送。")
    if not Q.token_ok():
        sys.exit("還沒登入 Colab（見 README 的「登入」）")

    out_dir.mkdir(exist_ok=True)
    sys.stdout = Tee(out_dir / "run.log", sys.stdout)
    print(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} h3q run {' '.join(sys.argv[2:])}", flush=True)
    for i in sorted(named & set(make)):
        for f in finished(out_dir, i):
            print(f"♻️ 重做 {i}：舊檔改名為 {keep_old(f).name}", flush=True)
    run_manifest = manifest
    if keep != {j["id"] for j in raw["jobs"]}:
        run_manifest = base / ".h3q_manifest.json"  # same folder: h3run.py reads inputs relative to it
        run_manifest.write_text(json.dumps(dict(raw, jobs=[j for j in raw["jobs"] if j["id"] in keep]),
                                           ensure_ascii=False, indent=1), encoding="utf-8")
    jobs = [j for j in raw["jobs"] if j["id"] in make]
    live = Live(out_dir, manifest, gpu, jobs)
    PROBE_FILE = out_dir / ".h3q_probe.py"
    PROBE_FILE.write_text(PROBE.format(vm=VM), encoding="utf-8")

    session, proc, t0, ok = None, None, time.time(), False
    stop_reason = None
    try:
        session = open_gpu(args, gpu, live)
        gpu_since = time.time()
        live.set(phase="uploading", session=session, gpu_since=gpu_since)
        start_guard(session, args.max_minutes + 10, args.heartbeat_minutes)
        print(f"🛡️ 機器上的保護已啟動：最晚 {args.max_minutes + 10:g} 分鐘後自動關機；"
              f"這台電腦 {args.heartbeat_minutes:g} 分鐘沒聯絡也會自動關", flush=True)

        cmd = [sys.executable, str(h3run_path()), "run", str(run_manifest), "--session", session, "--gpu", gpu,
               "--max-minutes", str(args.max_minutes), "--stop-after", "--confirmed"]
        if args.force:
            cmd.append("--force")
        if args.with_pictures:
            cmd.append("--with-pictures")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", env=Q.ENV, stdin=subprocess.DEVNULL)
        live.set(phase="running", h3run_pid=proc.pid)
        state = {"jobs": {}, "downloaded": [], "timing": {}}

        def reader():
            for line in proc.stdout:
                print(line.rstrip("\n"), flush=True)
                m = STATUS_LINE.match(line.strip())
                if m:
                    state["stage"] = m.group(1)
                    state["jobs"].update(dict(x.split(":", 1) for x in m.group(2).split() if ":" in x))
                if line.startswith("⬇️ "):
                    state["downloaded"].append(Path(line[2:].strip()).stem)
        th = threading.Thread(target=reader, daemon=True)
        th.start()

        last_sig, last_change, next_probe = None, time.time(), 0
        while proc.poll() is None:
            time.sleep(2)
            if live.cancelled():
                stop_reason = "從網頁按了停止"
                break
            now = time.time()
            for jid, stv in state["jobs"].items():  # per-clip times, from h3run.py's own status lines
                tm = state["timing"].setdefault(jid, {})
                if stv == "running" and "start" not in tm:
                    tm["start"] = now
                if stv in ("done", "failed", "error") and "start" in tm and "end" not in tm:
                    tm["end"] = now
            live.set(remote_stage=state.get("stage"), jobs_status=state["jobs"], downloaded=sorted(set(state["downloaded"])),
                     timing=state["timing"])
            if now < next_probe:
                continue
            next_probe = now + args.probe_seconds
            p = probe(session)  # also the heartbeat: the guard on the VM sees this computer is still here
            if not p:
                continue
            live.set(remote=p)
            sig = json.dumps([p.get("stage"), p.get("jobs"), p.get("step"), p.get("models_bytes"), p.get("logs_bytes")])
            if sig != last_sig:
                last_sig, last_change = sig, now
            elif now - last_change > args.stall_minutes * 60:
                stop_reason = f"{args.stall_minutes:g} 分鐘沒有任何進度（下載、生成、紀錄都沒變），判定卡住"
                break
        if stop_reason:
            print(f"🛑 {stop_reason}：停止這批並關機", flush=True)
            proc.terminate()
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
        th.join(10)
        ok = proc.returncode == 0 and not stop_reason
    except Cancelled as e:
        stop_reason = str(e)
    except SystemExit as e:
        stop_reason = str(e)
        live.set(phase="gave_up" if session is None else "failed", error=stop_reason)
        print(stop_reason, flush=True)
    except Exception as e:  # noqa: BLE001
        stop_reason = f"{type(e).__name__}: {e}"
        print(f"❌ {stop_reason}", flush=True)
    finally:
        if session:  # h3run.py --stop-after already released it on a normal end; make sure in every case
            live.set(phase="stopping")
            if session in Q.sessions()[0]:
                print(f"🛑 釋放 GPU：{session}", flush=True)
                Q.colab("stop", "-s", session, timeout=300, check=False)
        (out_dir / "cancel").unlink(missing_ok=True)
        if run_manifest != manifest:
            run_manifest.unlink(missing_ok=True)
        if PROBE_FILE:
            PROBE_FILE.unlink(missing_ok=True)
        minutes = round((time.time() - t0) / 60, 1)
        if live.d.get("phase") not in ("gave_up", "failed") or session:
            phase = "done" if ok else ("cancelled" if stop_reason == "從網頁按了停止" else "failed")
            live.set(phase=phase, minutes=minutes, **({"error": stop_reason} if stop_reason else {}))
        print(f"⏱️ 共 {minutes} 分鐘；結果在 {out_dir}", flush=True)
    if not ok:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="GPU queue + guard + status page around dseditor/h3-colab-skill")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="安裝 colab-cli、下載 h3-colab-skill")
    s.add_argument("--ref", help="h3-colab-skill 用哪個 commit／tag（預設最新）")
    s.add_argument("--notebooks", action="store_true", help="也下載 minimax-h3-colab 的筆記本（手動在 Colab 用）")
    sub.add_parser("check")
    sub.add_parser("sessions")
    st = sub.add_parser("stop")
    st.add_argument("--session")
    st.add_argument("--all", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("manifest")
    r.add_argument("--gpu")
    r.add_argument("--wait-fast", action="store_true", help="沒有空位就排隊：15、25、45、75、90 秒後再試，之後每 90 秒，最多 6 小時")
    r.add_argument("--wait-gpu", type=float, default=0, help="排隊最多幾小時（每 --wait-every 分鐘試一次）")
    r.add_argument("--wait-every", type=float, default=10)
    r.add_argument("--max-minutes", type=float, default=150, help="整批時間上限；機器上的保護多給 10 分鐘")
    r.add_argument("--heartbeat-minutes", type=float, default=20, help="這台電腦幾分鐘沒聯絡，機器就自己關")
    r.add_argument("--stall-minutes", type=float, default=25, help="幾分鐘完全沒進度就判定卡住")
    r.add_argument("--min-units", type=float, default=5)
    r.add_argument("--redo", help="這幾個一定重做，逗號分隔；舊檔改名保留")
    r.add_argument("--only", help="只做這幾個，逗號分隔（它們用到的前面成品會一起帶上）")
    r.add_argument("--force", action="store_true", help="全部重做；舊檔改名保留")
    r.add_argument("--dry-run", action="store_true", help="只檢查 manifest、列出這次要做的，不開機")
    r.add_argument("--confirmed", action="store_true", help="兩支以上影片：使用者已經確認過規格")
    r.add_argument("--with-pictures", action="store_true", help="傳給 h3run.py：這次也下載生圖模型")
    r.add_argument("--probe-seconds", type=float, default=180, help=argparse.SUPPRESS)
    r.add_argument("--settle", type=float, default=20, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.cmd == "sessions":
        print(Q.sessions()[1])
    else:
        {"setup": setup, "check": check, "stop": stop, "run": run}[a.cmd](a)


if __name__ == "__main__":
    main()
