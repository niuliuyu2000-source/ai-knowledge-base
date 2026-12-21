"""Deterministic KV coflow examples. All times are in simulated microseconds."""
import csv
import sys
from collections import deque
from dataclasses import dataclass
from statistics import mean

# 100,000 bytes at 100 Gb/s. One FIFO link, zero submission cost.
BLOCK_BYTES = 100_000
GBPS = 100
SERVICE = BLOCK_BYTES * 8 // (GBPS * 1_000)
FEEDBACK = 16


@dataclass(frozen=True)
class Flow:
    group: str
    name: str
    blocks: int
    ready: int = 0


@dataclass(frozen=True)
class Block:
    flow: Flow
    submit: int
    start: int
    end: int


def split(n=4, a=6, b=4, release_b=0):
    """Split two requests evenly across n streams, preserving total bytes."""
    if n < 2 or n % 2 or min(a, b) < 1 or a % (n // 2) or b % (n // 2):
        raise ValueError("Need equal nonempty splits for A and B")
    return [Flow(g, f"{g}{i+1}", size // (n // 2), ready)
            for g, size, ready in (("A", a, 0), ("B", b, release_b))
            for i in range(n // 2)]


def simulate(flows, window, policy, feedback=FEEDBACK):
    """Submit in one loop. A credit returns feedback us after a block ends."""
    if window < 1 or not isinstance(window, int) or feedback < 0 or not flows:
        raise ValueError("Invalid window, feedback or workload")
    if policy not in ("rr", "fifo", "short_flow", "short_group"):
        raise ValueError("Unknown policy")
    if len({f.name for f in flows}) != len(flows):
        raise ValueError("Stream names must be unique")
    if any(f.blocks < 1 or not isinstance(f.blocks, int) or f.ready < 0 for f in flows):
        raise ValueError("Invalid stream demand")
    # All fragments of a request become ready together in this example.
    if len({(f.group, f.ready) for f in flows}) != len({f.group for f in flows}):
        raise ValueError("A group must have a single release time")

    left = [f.blocks for f in flows]
    returns, trace = deque(), []
    now = port = cursor = 0
    while any(left):
        if len(returns) == window:
            now = max(now, returns[0])
        now = max(now, min(f.ready for i, f in enumerate(flows) if left[i]))
        while returns and returns[0] <= now:
            returns.popleft()
        # Candidates in cyclic order. Ties rotate except for stable FIFO.
        candidates = [(cursor + k) % len(flows) for k in range(len(flows))]
        candidates = [i for i in candidates if left[i] and flows[i].ready <= now]
        if policy == "fifo":
            idx = min(candidates, key=lambda i: (flows[i].ready, i))
        elif policy == "short_flow":
            idx = min(candidates, key=lambda i: left[i])
        elif policy == "short_group":
            pending = {}
            for i in candidates:
                g = flows[i].group
                pending[g] = pending.get(g, 0) + left[i]
            idx = min(candidates, key=lambda i: pending[flows[i].group])
        else:
            idx = candidates[0]
        start = max(now, port)
        port = start + SERVICE
        trace.append(Block(flows[idx], now, start, port))
        returns.append(port + feedback)
        left[idx] -= 1
        cursor = (idx + 1) % len(flows)
    return trace


def stats(trace):
    cct = {}
    for block in trace:
        f = block.flow
        cct[f.group] = max(cct.get(f.group, 0), block.end - f.ready)
    span = trace[-1].end - min(b.flow.ready for b in trace)
    busy = len(trace) * SERVICE
    return span, span - busy, round(100 * busy / span, 3), cct


def two_ports(mode, group_by):
    """Equal 100 kB flows on S0/S1 to D0/D1. Fluid share or full-rate pairs."""
    # Mapping: A1 S0->D0, A2 S1->D1, B1 S0->D1, B2 S1->D0.
    paths = {"A1": (0, 0), "A2": (1, 1), "B1": (0, 1), "B2": (1, 0)}
    if mode == "share":
        phases = [({f: 0.5 for f in paths}, 2 * SERVICE)]
    elif mode == "pair":
        phases = [({"A1": 1, "A2": 1}, SERVICE), ({"B1": 1, "B2": 1}, SERVICE)]
    else:
        raise ValueError("Unknown transfer plan")
    if group_by not in ("request", "destination"):
        raise ValueError("Unknown dependency")
    time, cct = 0, {}
    work = dict.fromkeys(paths, 0)
    for rates, duration in phases:
        for endpoint in (0, 1):
            for port in (0, 1):
                if sum(r for f, r in rates.items() if paths[f][endpoint] == port) > 1:
                    raise ValueError("Oversubscribed port")
        time += duration
        for f, rate in rates.items():
            work[f] += rate * duration
            key = f[0] if group_by == "request" else f"D{paths[f][1]}"
            cct[key] = max(cct.get(key, 0), time)
    if any(amount != SERVICE for amount in work.values()):
        raise ValueError("Unequal byte counts")
    return cct


def rows():
    yield ("case", "flows", "window", "policy", "bytes", "span_us", "idle_us",
           "busy_pct", "A_or_D0_cct_us", "B_or_D1_cct_us", "mean_cct_us")
    cases = [("base", split(), w) for w in (1, 2, 3, 4)]
    cases += [("fixed_bytes", split(n, 48, 32), 3) for n in (2, 4, 8, 16)]
    cases += [("late_B_16us", split(a=8, b=2, release_b=16), w) for w in (3, 8)]
    cases += [("uneven", [Flow("A", "A1", 1), Flow("A", "A2", 5),
                          Flow("B", "B1", 2), Flow("B", "B2", 2)], 3)]
    for case, streams, depth in cases:
        for policy in ("rr", "fifo", "short_flow", "short_group"):
            trace = simulate(streams, depth, policy)
            span, idle, pct, cct = stats(trace)
            yield (case, len(streams), depth, policy, len(trace) * BLOCK_BYTES,
                   span, idle, pct, cct["A"], cct["B"], mean(cct.values()))
    for dependency in ("request", "destination"):
        for mode in ("share", "pair"):
            cct = two_ports(mode, dependency)
            yield ("2x2_" + dependency, 4, "", mode, 4 * BLOCK_BYTES, max(cct.values()),
                   0, 100, *cct.values(), mean(cct.values()))


if __name__ == "__main__":
    csv.writer(sys.stdout, lineterminator="\n").writerows(rows())
