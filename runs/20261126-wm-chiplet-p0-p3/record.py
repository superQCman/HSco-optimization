"""Record exact experiment commands, their outputs and host resource use."""
import csv
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

run = Path(__file__).resolve().parent
phase, name, *argv = sys.argv[1:]
if phase not in {"P0", "P1", "P2", "P3"} or not name.replace("_", "").isalnum() or not argv:
    sys.exit("usage: record.py P0|P1|P2|P3 name command [args...]")
raw = run / "raw" / phase
raw.mkdir(parents=True, exist_ok=True)
log = raw / f"{name}.log"
timing = raw / f"{name}.time"
tz = timezone(timedelta(hours=8))

def stamp():
    return datetime.now(tz).isoformat(timespec="seconds")

with log.open("xb") as out:
    with (run / "commands.log").open("a", encoding="utf-8") as commands:
        start = stamp()
        mark = time.monotonic()
        cmd = ["/usr/bin/time", "-q", "-o", str(timing), "-f", "%U,%S,%M", *argv]
        event = {
            "phase": phase, "id": name, "start": start, "cwd": os.getcwd(),
            "argv": argv, "command": shlex.join(argv), "raw_log": str(log.relative_to(run)),
            "timing_log": str(timing.relative_to(run))
        }
        commands.write(json.dumps({"event": "start", **event}, ensure_ascii=False) + "\n")
        commands.flush()
        result = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=False)
        wall = time.monotonic() - mark
        command_exit = result.returncode
        commands.write(json.dumps({
            "event": "finish", "id": name, "finish": stamp(), "exit_code": command_exit,
            "wall_time_s": wall
        }) + "\n")

with (run / "cost_ledger.csv").open("a+", newline="", encoding="utf-8") as ledger:
    ledger.seek(0, os.SEEK_END)
    writer = csv.writer(ledger)
    if ledger.tell() == 0:
        writer.writerow(("phase", "id", "exit_code", "wall_time_s", "user_cpu_s",
                         "system_cpu_s", "max_rss_kib", "started_cst", "raw_log"))
    measured = timing.read_text().strip().rsplit("\n", 1)[-1].split(",") if timing.exists() else []
    user, system, rss = measured if len(measured) == 3 else ("", "", "")
    writer.writerow((phase, name, command_exit, f"{wall:.6f}", user, system, rss, start, event["raw_log"]))

print(log.relative_to(run), "exit", command_exit, f"{wall:.3f}s")
sys.stdout.flush()
with log.open("rb") as out:
    sys.stdout.buffer.write(out.read())
sys.exit(command_exit if command_exit >= 0 else 128 - command_exit)
