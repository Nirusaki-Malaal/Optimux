#!/usr/bin/python3
"""Publish the current boot's last verified manual panel route for SDDM."""
import re
import subprocess
import sys
from pathlib import Path

STAGE = re.compile(
    r"dmux-phn16 tx=(\d+) op=(\d+) stage=(\d+) target=([12]) "
    r"result=(-?\d+) route=([012]) aux_held=[01] uncertain=([01])(?: elapsed_us=\d+)?"
)

def update(line, confirmed):
    match = STAGE.fullmatch(line.rstrip())
    if match is None:
        return confirmed
    tx, op, stage, target, result, route, uncertain = map(int, match.groups())
    if stage == 7 and result == 0 and route == target and not uncertain:
        return tx, op, route
    if stage == 8 and result == 0 and not uncertain and confirmed == (tx, op - 1, target):
        return confirmed
    return None

def record(messages, publish):
    confirmed = None
    for line in messages:
        if STAGE.fullmatch(line.rstrip()) is None:
            continue
        confirmed = update(line, confirmed)
        if confirmed is not None and " stage=8 " in line:
            publish("nvidia" if confirmed[2] == 2 else "intel")
        else:
            publish("unknown")

def main():
    directory = Path("/run/optimus-greeter-route")
    def publish(value):
        temporary = directory / "route.new"
        temporary.write_text(value + "\n")
        temporary.replace(directory / "route")
    publish("unknown")
    with subprocess.Popen(
        ["/usr/bin/journalctl", "-k", "-b", "-f", "-n", "all", "-q",
         "-o", "cat"],
        stdout=subprocess.PIPE, text=True,
    ) as journal:
        record(journal.stdout, publish)
    publish("unknown")
    return 1

if __name__ == "__main__":
    sys.exit(main())
