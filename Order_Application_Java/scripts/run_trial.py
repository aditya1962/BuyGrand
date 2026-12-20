"""
run_trial.py - run one experiment attempt with face_verify.py and log it for analysis.

Place next to face_verify.py (in <project>/scripts/) and run from the project folder, e.g.:

  Genuine attempt (participant P01 verifies as themselves, office light):
    python scripts/run_trial.py --type genuine --participant P01 --claimed P01 --lux 300 --machine M1

  Impostor attempt (P02 claims to be P01):
    python scripts/run_trial.py --type impostor --participant P02 --claimed P01 --lux 300 --machine M1

  Capture-condition / photo tests (claimed = the enrolled user whose template is used):
    python scripts/run_trial.py --type photo_print --participant P01 --claimed P01 --lux 300 --machine M1
    (other types: no_face, non_frontal, photo_screen - or any name you choose)

Each attempt is appended as one JSON line to results/trials.jsonl (one record per attempt):
  type, participant, claimed, lux, machine, timestamp, wall_s (end-to-end incl. model loading),
  exit_code and the full evidence record returned by face_verify.py.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time

TYPES = ["genuine", "impostor", "no_face", "non_frontal", "photo_print", "photo_screen"]
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)


def main():
    ap = argparse.ArgumentParser(description="Run and log one face verification attempt")
    ap.add_argument("--type", required=True,
                    help="attempt type: genuine, impostor, or any test name, e.g. " + ", ".join(TYPES[2:]))
    ap.add_argument("--participant", required=True, help="who is in front of the camera, e.g. P01")
    ap.add_argument("--claimed", required=True, help="enrolled username whose template is used")
    ap.add_argument("--lux", type=float, required=True, help="measured illuminance at the face")
    ap.add_argument("--machine", required=True, help="computer label, e.g. M1")
    ap.add_argument("--log", default=os.path.join(PROJECT_DIR, "results", "trials.jsonl"))
    ap.add_argument("--note", default="", help="optional free-text note")
    args = ap.parse_args()
    args.type = args.type.strip().lower().replace(" ", "_")     # e.g. "Photo Print" -> "photo_print"

    cmd = [sys.executable, os.path.join(SCRIPT_DIR, "face_verify.py"), "verify",
           "--user", args.claimed, "--model-dir", os.path.join(PROJECT_DIR, "models")]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=SCRIPT_DIR)
    wall = time.perf_counter() - t0

    lines = [l for l in proc.stdout.splitlines() if l.strip().startswith("{")]
    if not lines:
        print("No JSON result from face_verify.py:\n" + proc.stdout + proc.stderr)
        sys.exit(2)
    result = json.loads(lines[-1])

    record = {"timestamp": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
              "type": args.type, "participant": args.participant, "claimed": args.claimed,
              "lux": args.lux, "machine": args.machine, "note": args.note,
              "wall_s": round(wall, 3), "exit_code": proc.returncode, "result": result}
    os.makedirs(os.path.dirname(args.log), exist_ok=True)
    with open(args.log, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

    v = result.get("verification") or {}
    print("{} | {} as {} | status={} reason={} median={} samples={} wall={:.1f}s".format(
        args.type, args.participant, args.claimed, result.get("status"), result.get("reason"),
        v.get("distance_median"), v.get("samples"), wall))


if __name__ == "__main__":
    main()
