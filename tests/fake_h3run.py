# Stand-in for h3-colab-skill's h3run.py (selftest.py): prints status lines like the real one and writes out/<id>.mp4.
import json, os, sys, time
from pathlib import Path


def load_manifest(path):
    m = json.loads(Path(path).read_text(encoding="utf-8"))
    for j in m["jobs"]:
        if j.get("type") not in ("image", "video", "tts"):
            raise SystemExit(f"{j.get('id')}: type 要是 image/video/tts")
    return m, Path(path).parent


if __name__ == "__main__":
    a = sys.argv[1:]
    m, base = load_manifest(a[1])
    Path(os.environ["FAKE_DIR"], "h3run_args.json").write_text(json.dumps(a))
    out = base / "out"; out.mkdir(exist_ok=True)
    jobs = [j for j in m["jobs"] if "--force" in a or not list(out.glob(j["id"] + ".*"))]
    st = {j["id"]: "queued" for j in jobs}
    hang = float(os.environ.get("FAKE_HANG", 0))
    for j in jobs:
        st[j["id"]] = "running"
        print(f"[ 0.1 分] generating · " + " ".join(f"{k}:{v}" for k, v in st.items()), flush=True)
        time.sleep(hang or 0.5)
        (out / f"{j['id']}.mp4").write_bytes(b"video " + j["id"].encode() + str(time.time()).encode())
        st[j["id"]] = "done"
        print(f"[ 0.2 分] generating · " + " ".join(f"{k}:{v}" for k, v in st.items()), flush=True)
        print(f"⬇️ {out / (j['id'] + '.mp4')}", flush=True)
    print(f"✅ 完成 {len(jobs)}/{len(jobs)}", flush=True)
