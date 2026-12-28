"""Read-only Mooncake FAST'25 trace statistics from the pinned tar.gz or R1 ZIP."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import math
import sys
import tarfile
import zipfile

ARCHIVE_SHA = "157b0d58ee657cf6700eae290186eb600eb13dee90b56fc166ed07eccc7e7374"
FILES = {"conversation_trace.jsonl", "toolagent_trace.jsonl", "synthetic_trace.jsonl"}

def describe(stream):
    lengths = []
    previous = None
    inversions = 0
    timestamps = []
    for raw in stream:
        if not raw.strip():
            continue
        record = json.loads(raw)
        for key in ("input_length", "output_length", "timestamp"):
            if type(record.get(key)) is not int or record[key] < 0:
                raise ValueError("unexpected field: " + key)
        if not isinstance(record.get("hash_ids"), list):
            raise ValueError("missing hash_ids array")
        t = record["timestamp"]
        if previous is not None and t < previous:
            inversions += 1
        previous = t
        timestamps.append(t)
        lengths.append(record["input_length"])
    lengths.sort()
    def percentile(p):
        return lengths[math.ceil(len(lengths) * p) - 1]
    return {"requests": len(lengths), "min_ms": min(timestamps),
            "max_ms": max(timestamps), "input_tokens_p50": percentile(.50),
            "input_tokens_p95": percentile(.95), "out_of_order": inversions}

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    arg = cli.parse_args()
    if zipfile.is_zipfile(arg.bundle):
        with zipfile.ZipFile(arg.bundle) as z:
            data = z.read("source-review-r1/archives/Mooncake-v0.3.13-rc1.tar.gz")
    else:
        data = arg.bundle.read_bytes()
    if hashlib.sha256(data).hexdigest() != ARCHIVE_SHA:
        sys.exit("Different archive; this audit is restricted to the R1 snapshot.")
    stats = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz", bufsize=262144) as tf:
        for member in tf:
            rel = member.name.partition("/")[2]
            if not member.isfile() or rel not in {"FAST25-release/traces/" + name for name in FILES}:
                continue
            stats[rel.split("/")[-1]] = describe(tf.extractfile(member))
    if set(stats) != FILES:
        sys.exit("Missing workload")
    print(json.dumps(stats, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
