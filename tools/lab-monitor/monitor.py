"""Single-shot Linux collector. Python 3.7+, standard library only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

CARDS = (0, 1, 3)
ROOT = Path.home() / ".local" / "state" / "lumen-lab"


def gpu(index):
    try:
        output = subprocess.check_output([
            "nvidia-smi", "-i", str(index),
            "--query-gpu=index,memory.free,utilization.gpu,temperature.gpu",
            "--format=csv,noheader,nounits"
        ], timeout=5, stderr=subprocess.DEVNULL, universal_newlines=True)
        actual, free, busy, temp = map(int, output.strip().split(","))
        if actual == index and free >= 0 and 0 <= busy <= 100 and 0 <= temp <= 150:
            return dict(free_mib=free, busy_pct=busy, temp_c=temp)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def settings(config):
    if not config:
        return Path.home(), ROOT
    data = json.loads(Path(config).read_text(encoding="utf-8-sig"))
    disk = Path(data["disk_path"]).expanduser()
    state = Path(data["state_dir"]).expanduser()
    if not disk.is_absolute() or not state.is_absolute() or not disk.is_dir():
        raise ValueError("Expected absolute paths and an existing disk_path directory")
    return disk, state


def snapshot(disk_path):
    disk = shutil.disk_usage(str(disk_path))
    with open("/proc/meminfo") as stream:
        mem = {line.split()[0]: int(line.split()[1]) for line in stream
               if line.startswith(("MemTotal:", "MemAvailable:"))}
    return dict(load1=os.getloadavg()[0],
                ram_available_mib=mem["MemAvailable:"] // 1024,
                ram_total_mib=mem["MemTotal:"] // 1024,
                disk_pct=100 * disk.used // (disk.used + disk.free),
                disk_free_gib=disk.free // 1024**3,
                gpus={str(i): gpu(i) for i in CARDS})


def evaluate(sample, previous, now):
    state, events = {}, []

    def rule(key, condition, delay=0):
        old = previous.get(key, {})
        active = old.get("active", False)
        if condition is None:
            state[key] = {"active": active}
            return
        if not condition:
            if active:
                events.append(key + ":cleared")
            return
        since = old.get("since", now)
        if not 0 <= now - old.get("last", now) <= 90:
            since = now
        if not active and now - since >= delay:
            events.append(key + ":started")
            active = True
        state[key] = dict(active=active, since=since, last=now)

    for i, card in sample["gpus"].items():
        prefix = "gpu" + i + "."
        rule(prefix + "unavailable", card is None)
        rule(prefix + "idle", card and card["free_mib"] > 9216
             and card["busy_pct"] < 5, 300)
        rule(prefix + "hot", card and card["temp_c"] > 85, 180)
    for threshold in (90, 95):
        rule("disk." + str(threshold), sample["disk_pct"] >= threshold)
    return state, events


def save(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent),
                                     delete=False) as stream:
        json.dump(obj, stream)
    os.replace(stream.name, str(path))


def run_job(command):
    # Never store argv, environment, log text or other users' process details.
    path = ROOT / ("job-" + uuid.uuid4().hex + ".json")
    record = dict(started=int(time.time()), status="running")
    save(path, record)
    try:
        code = subprocess.call(command)
    except OSError:
        code = 127
    except KeyboardInterrupt:
        code = 130
    record.update(ended=int(time.time()), exit_code=code,
                  status="success" if code == 0 else "failed")
    save(path, record)
    return code if code >= 0 else 128 - code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    global ROOT
    parser.add_argument("--config", help="private JSON file outside the repository")
    parser.add_argument("--run", nargs=argparse.REMAINDER, metavar="COMMAND")
    args = parser.parse_args()
    if args.run == []:
        parser.error("--run requires a command")
    import fcntl
    disk_path, ROOT = settings(args.config)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.run:
        return run_job(args.run)
    with (ROOT / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        path = ROOT / "state.json"
        old = json.loads(path.read_text()) if path.exists() else {}
        sample = snapshot(disk_path)
        now = int(time.time())
        state, events = evaluate(sample, old.get("rules", {}), now)
        jobs = []
        for job in ROOT.glob("job-*.json"):
            info = json.loads(job.read_text())
            if info["status"] != "running":
                events.append(job.stem + ":" + info["status"] + ":" + str(info["exit_code"]))
                jobs.append(job)
        result = dict(timestamp=now, sample=sample, events=events)
        save(path, dict(result, rules=state))
        print(json.dumps(result), flush=True)
        for job in jobs:
            job.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
