"""Run with python -B -m unittest -v in this directory."""
import csv
import io
import unittest
from collections import Counter
from pathlib import Path
from statistics import mean

from simulate import Flow, rows, simulate, split, stats, two_ports


class TestCoflow(unittest.TestCase):
    def test_fixed_service_and_credits(self):
        # Independent closed form: 10 blocks in waves of w, then no gaps at w>=3.
        for w, total, idle in ((1, 224, 144), (2, 112, 32), (3, 80, 0), (4, 80, 0)):
            for p in ("rr", "fifo", "short_group", "short_flow"):
                trace = simulate(split(), w, p)
                self.assertEqual(stats(trace)[:2], (total, idle))
                for i, b in enumerate(trace):
                    self.assertEqual(b.end, (i // w) * max(24, 8*w) + (1 + i % w) * 8)

    def test_requests(self):
        for policy, expected in (("rr", (80, 64)), ("fifo", (48, 80)),
                                 ("short_group", (80, 32))):
            cct = stats(simulate(split(), 3, policy))[3]
            self.assertEqual((cct["A"], cct["B"]), expected)

    def test_byte_conservation_fifo_and_credit_limit(self):
        for n in (2, 4, 8, 16):
            streams = split(n, 48, 32, release_b=19)
            for w in (1, 2, 3, 8, 100):
                for p in ("rr", "fifo", "short_group", "short_flow"):
                    trace = simulate(streams, w, p)
                    self.assertEqual(Counter(b.flow.name for b in trace),
                                     {f.name: f.blocks for f in streams})
                    last_end = last_submit = 0
                    for i, b in enumerate(trace):
                        self.assertGreaterEqual(b.submit, max(b.flow.ready, last_submit))
                        self.assertEqual(b.start, max(b.submit, last_end))
                        self.assertEqual(b.end - b.start, 8)
                        if i >= w:
                            self.assertGreaterEqual(b.submit, trace[i-w].end + 16)
                        last_submit, last_end = b.submit, b.end

    def test_arrival_does_not_reorder_posted_blocks(self):
        # At 24 us, A has only 3 unposted blocks, fewer than B's 4.
        initial = simulate(split(release_b=16), 3, "short_group")
        self.assertEqual(stats(initial)[3], {"A": 48, "B": 64})
        # Shift two blocks from B to A, keeping ten in total.
        for w, a, b in ((3, 80, 24), (8, 64, 64)):
            trace = simulate(split(a=8, b=2, release_b=16), w, "short_group")
            self.assertEqual([x.flow.group for x in trace[:w]], ["A"] * w)
            cct = stats(trace)[3]
            self.assertEqual(cct, {"A": a, "B": b})

    def test_unbalanced_streams(self):
        streams = [Flow("A", "A1", 1), Flow("A", "A2", 5),
                   Flow("B", "B1", 2), Flow("B", "B2", 2)]
        self.assertEqual(stats(simulate(streams, 3, "short_group"))[3]["B"], 32)
        self.assertEqual(stats(simulate(streams, 3, "short_flow"))[3]["B"], 40)

    def test_quiet_period_and_zero_feedback(self):
        flows = [Flow("A", "A1", 1, 10), Flow("B", "B1", 1, 100)]
        span, idle, _, cct = stats(simulate(flows, 1, "rr"))
        self.assertEqual((span, idle, cct), (98, 82, {"A": 8, "B": 8}))
        self.assertEqual(stats(simulate(split(), 1, "rr", feedback=0))[1], 0)

    def test_dependency_control(self):
        for grouping, expected in (("request", 12), ("destination", 16)):
            self.assertEqual(mean(two_ports("share", grouping).values()), 16)
            self.assertEqual(mean(two_ports("pair", grouping).values()), expected)
            self.assertEqual(max(two_ports("pair", grouping).values()), 16)

    def test_invalid_inputs(self):
        for w in (-2, 0):
            with self.assertRaises(ValueError):
                simulate(split(), w, "fifo")
        with self.assertRaises(ValueError):
            split(3)
        with self.assertRaises(ValueError):
            simulate(split(), 2, "unknown")

    def test_published_results(self):
        saved = Path(__file__).with_name("results.csv").read_text(encoding="utf-8")
        self.assertEqual(list(csv.reader(io.StringIO(saved))),
                         [list(map(str, r)) for r in rows()])


if __name__ == "__main__":
    unittest.main()
