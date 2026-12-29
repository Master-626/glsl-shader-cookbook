"""Small scalar tests for quantization, reconstruction and pass compatibility."""

import json
from math import floor, isclose
from pathlib import Path
import tempfile
import unittest

from assemble import STORAGE
from contracts import ROOT, check_bindings, read_sources, select_branches
from pipeline import fragments, plan, write_bundle
from probes import PACK_CASES


RANGES = (0.25, 1, 4, 16)


def pack(rgb):
    clipped = [min(16, max(0, v)) for v in rgb]
    index = next(i for i, limit in enumerate(RANGES) if max(clipped) <= limit)
    step = RANGES[index] / 1023
    return (*[floor(c / step + 0.5) for c in clipped], index)


def decode(codes):
    return tuple(c * RANGES[codes[3]] / 1023 for c in codes[:3])


def excess(p):
    # Threshold 1, half-knee 0.25. In this interval the ramp simplifies to a square.
    return max(0, p - 0.75)**2 if p < 1.25 else p - 1


class SharedScale(unittest.TestCase):
    def test_golden_codes(self):
        for rgb, codes in PACK_CASES:
            with self.subTest(rgb=rgb):
                self.assertEqual(pack(rgb), codes)
                self.assertEqual(pack(decode(codes)), codes)

    def test_quantization_error_and_neutrals(self):
        for top in RANGES:
            for x in (0, top / 7, top / 2, top - 2**-16, top):
                rgb = (x, x / 3, x / 5)
                codes = pack(rgb)
                limit = RANGES[codes[3]] / 2046
                for actual, wanted in zip(decode(codes), rgb):
                    self.assertLessEqual(abs(actual - wanted), limit + 1e-14)
                self.assertEqual(len(set(decode(pack([x] * 3)))), 1)

    def test_saturated_neighbor_channel(self):
        self.assertEqual(pack((16, 0.005, 0)), (1023, 0, 0, 3))
        self.assertEqual(pack((0, 0.005, 0)), (0, 20, 0, 0))

    def test_filter_after_decode(self):
        # Identical red code 1023, but the two scale indices are 0 and 2.
        a, b = pack((0.25, 0, 0)), pack((4, 0, 0))
        self.assertEqual((decode(a)[0] + decode(b)[0]) / 2, 2.125)
        self.assertEqual(decode(tuple((x + y) // 2 for x, y in zip(a, b)))[0], 1)

    def test_peak_switches_and_knee(self):
        # The max-norm bound in EXTENSION.md includes changes in the peak
        # channel, even when the inputs straddle a branch of the soft knee.
        def extract(rgb):
            p = max(rgb)
            return tuple(c * excess(p) / p for c in rgb) if p else rgb

        def error(a, b):
            return max(abs(x - y) for x, y in zip(a, b))

        for p in (0, 0.75, 1, 1.25, 4, 15):
            h = 0.001
            a, b = (p, max(0, p - h), p / 2), (max(0, p - h), p + h, p / 2)
            for other in (b, decode(pack(a))):
                self.assertLessEqual(error(extract(a), extract(other)), error(a, other) + 1e-14)

    def test_faint_constant_and_peak(self):
        def store(x, mixed):
            if mixed:  # Ideal nearest conversion into normalized RGB10_A2.
                return floor(x * 1023 / 16 + 0.5) * 16 / 1023
            return decode(pack((x, x, x)))[0]

        for x, integer, mixed in [(0.8, 2.5 / 1023, 0), (1, 64 / 1023, 64 / 1023),
                                  (16, 959 * 16 / 1023, 959 * 16 / 1023)]:
            p = decode(pack((x, x, x)))[0]
            for fixed, expected in [(False, integer), (True, mixed)]:
                glow = store(excess(p), fixed)
                for _ in range(2):
                    glow = store((6 * glow + 8 * glow + 2 * glow) / 16, fixed)
                self.assertAlmostEqual(glow, expected)
                self.assertLessEqual(abs(p + 0.16 * glow - (x + 0.16 * excess(x))),
                                     1.64 * 16 / 2046)

    def test_blur_impulse_and_constant(self):
        def blur(seq, dst):
            def get(i):
                return decode(seq[min(len(seq) - 1, max(i, 0))])[0]
            return sum(k * get(dst + i) for i, k in enumerate((1, 4, 6, 4, 1), -2)) / 16
        line = [pack((4 if i == 2 else 0, 0, 0)) for i in range(5)]
        self.assertEqual([blur(line, i) for i in range(5)], [0.25, 1, 1.5, 1, 0.25])
        self.assertEqual(blur([pack((1, 0, 0))], 0), 1)
        self.assertEqual(blur([pack((1, 0, 0)), pack((0, 0, 0))], 0), 11 / 16)

    def test_reconstruction_phase(self):
        # Compare an explicit two-neighbor mix to tent weights on a clamped
        # 1D signal. The two axes are separable. Probe both edges and parity.
        for n in (1, 2, 3, 4, 5, 8, 9):
            m = (n + 1) // 2
            for i in range(n):
                p = (i + 0.5) * 0.5 - 0.5
                base = floor(p)
                f = p - base
                pair = (max(0, base), min(m - 1, base + 1))
                clamped = max(0, min(m - 1, (i + 0.5) / (2 * m) * m - 0.5))
                for j in range(m):
                    weight = (1 - f) * (pair[0] == j) + f * (pair[1] == j)
                    self.assertTrue(isclose(weight, max(0, 1 - abs(j - clamped)), abs_tol=1e-14))
                self.assertEqual(f, 0.75 if i % 2 == 0 else 0.25)


class Pipelines(unittest.TestCase):
    def test_formats_bindings_and_feedback(self):
        source = read_sources()
        for storage in STORAGE:
            for auto in (True, False):
                report = plan(5, 3, storage, auto)
                files = fragments(report)
                written = set()
                for draw in report["draws"]:
                    target = draw["target"]
                    flags = [line.split()[1] for line in files[draw["fragment"]].splitlines()
                             if line.startswith("#define ")]
                    selected = select_branches(source[draw["fragment"]], flags)
                    check_bindings(selected, report, draw)
                    units = set()
                    for binding in draw["samplers"].values():
                        self.assertIn(binding["texture"], written)
                        self.assertNotEqual(binding["texture"], target)
                        self.assertNotIn(binding["unit"], units)
                        units.add(binding["unit"])
                    written.add(target)
                    size = [3, 2] if target in ("A", "B") else [5, 3]
                    self.assertEqual(draw["viewport"], [0, 0, *size])
                    if target != "display":
                        tex = report["targets"][target]
                        self.assertEqual(tex["size"], size)
                        integer = storage == "integer" or storage == "mixed" and target == "S"
                        self.assertEqual(tex["filter"], "NEAREST" if integer else "LINEAR")
                        fmt = "RGBA16F" if storage == "float" else "RGB10_A2"
                        self.assertEqual(tex["internalFormat"], "RGB10_A2UI" if integer else fmt)
                self.assertEqual(report["draws"][-1]["target"], "display")
                if storage != "direct":
                    self.assertEqual([d["target"] for d in report["draws"]], ["S", "A", "B", "A", "display"])
                    self.assertEqual([d["uniforms"]["uAxis"] for d in report["draws"][2:4]],
                                     [[1, 0], [0, 1]])
                    self.assertEqual(report["draws"][-1]["samplers"]["uBlurred"]["texture"], "A")

    def test_plan_rejects_wrong_sampler_type(self):
        report = plan(5, 3, "mixed")
        selected = select_branches(read_sources()["finish.frag"], ["CB_INTEGER_SCENE"])
        with self.assertRaisesRegex(AssertionError, "uniforms"):
            check_bindings(selected.replace("usampler2D", "sampler2D"), report, report["draws"][-1])

    def test_budgets(self):
        for w, h, reads, manual, size, queries in [
            (1, 1, 12, 19, 12, 4), (5, 3, 90, 159, 108, 33),
            (1920, 1080, 9331200, 17625600, 12441600, 3628800),
        ]:
            for mode, cost, count, storage in [
                ("float", reads, queries, 2 * size), ("integer", manual, queries, size),
                ("mixed", reads, queries, size), ("direct", 0, 0, 0),
            ]:
                self.assertEqual(plan(w, h, mode)["totals"],
                                 {"texelBytes": storage, "lookups": cost, "sizeQueries": count})

    def test_invalid_dimensions(self):
        for w, h in ((-1, 3), (8, 0)):
            with self.assertRaisesRegex(ValueError, "positive"):
                plan(w, h)

    def test_bundle(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            out = Path(tmp) / "case"
            report = plan(5, 3, "mixed", True)
            write_bundle(report, out)
            self.assertEqual(json.loads((out / "pipeline.json").read_text()), report)
            self.assertTrue((out / report["vertex"]).is_file())
            for name, content in fragments(report).items():
                self.assertEqual((out / name).read_text(), content)
            with self.assertRaises(FileExistsError):
                write_bundle(plan(1, 1, "direct"), out)


if __name__ == "__main__":
    unittest.main()
