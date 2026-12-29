"""Independent scalar checks in double precision. No shader execution."""

from math import cos, dist, exp, floor, hypot, isclose, sin


def check_bloom():
    for w, h, reads, bytes_ab in [(1, 1, 12, 16), (5, 3, 90, 96),
                                 (1920, 1080, 9331200, 8294400)]:
        reduced = ((w + 1) // 2) * ((h + 1) // 2)
        assert 10 * reduced + 2 * w * h == reads and 16 * reduced == bytes_ab
    # Linear taps at +/-1.2 give a normalized five-coefficient binomial filter.
    far = 5 * (1.2 - 1.0)
    near = 5 - far
    weights = [far, near, 6, near, far]
    assert all(isclose(w, expected) for w, expected in zip(weights, (1, 4, 6, 4, 1)))
    assert isclose(sum(weights) / 16.0, 1.0)
    for size in (1, 2, 5, 8):
        half = (size + 1) // 2
        taps = [min(size - 1, i) for i in range(half * 2)]
        assert taps[:size] == list(range(size)) and taps[-1] == size - 1
    for knee in (0.0, 0.25, 1.0):
        for peak in (0.0, 0.2, 0.75, 1.0, 1.25, 2.0):
            x = peak - 1.0
            excess = knee * (0.5 + 0.5 * x / knee) ** 2 if abs(x) < knee else max(x, 0)
            assert 0 <= excess <= peak
            if peak == 1.0:
                assert excess == knee / 4


def check_fog():
    # Unit falloff and base density. Compare the stable path average to
    # the integral of the profile, including the plateau below the base.
    def primitive(y):
        return y if y < 0 else 1.0 - exp(-y)

    for y0, y1 in [(-2, -1), (-1, 1), (1, -1), (0, 2), (3, 3), (1, 1.001)]:
        low, high = sorted((y0, y1))
        density = 1.0
        if high > 0:
            start = max(0, low)
            span = high - start
            avg = 1 - span * (0.5 - span / 6) if span < 0.01 else (1 - exp(-span)) / span
            above = high / (high - low) if low < 0 else 1.0
            density = (1 - above) + above * exp(-start) * avg
        expected = (primitive(high) - primitive(low)) / (high - low) if high > low else exp(-max(high, 0))
        assert isclose(density, expected, rel_tol=1e-9)
    a, b = exp(-0.7), exp(-1.6)
    assert isclose((1 - a) + a * (1 - b), 1 - exp(-2.3))

    def layers(first, second):
        rgb = [0, 0, 0]
        remaining = 1
        for channel, transmission in (first, second):
            rgb[channel] += remaining * (1 - transmission)
            remaining *= transmission
        rgb[1] += remaining  # green background
        return (*rgb, remaining)

    red, blue = (0, 0.5), (2, 0.25)
    assert layers(red, blue) == (0.5, 0.125, 0.375, 0.125)
    assert layers(blue, red) == (0.125, 0.125, 0.75, 0.125)


def encode(x):
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def check_light_and_waves():
    # Check the shoulder endpoints, monotonicity and SDR transfer round trip.
    for knee in (0.0, 0.6, 0.99):
        last = 0.0
        for peak in (0.0, 0.0031308, 0.18, 0.6, 0.99, 1.0, 8.0, 65504.0):
            x = max(peak - knee, 0.0)
            room = 1 - knee
            value = peak if peak <= knee else knee + room * (x / (room + x))
            assert last <= value <= 1.0
            last = value
            srgb = encode(value)
            if knee == 0.6 and peak == 1:
                assert isclose(value, 0.8) and isclose(srgb, 0.90633, abs_tol=5e-6)
            back = srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4
            assert isclose(back, value, abs_tol=1e-7)
    compressed = 0.6 + 0.4 * (2 - 0.6) / (0.4 + 2 - 0.6)
    mapped = [x * compressed / 2 for x in (2, 0.5, 0)]
    assert [round(x, 5) for x in mapped] == [0.91111, 0.22778, 0]
    assert [round(encode(x), 5) for x in mapped] == [0.95986, 0.51457, 0]
    step = 1e-5
    for k in (0.8, -4.4):
        slope = (sin(1.1 + k * step) - sin(1.1 - k * step)) / (2 * step)
        assert isclose(slope, k * cos(1.1), rel_tol=1e-8)


def check_periods():
    all_bits = (1 << 32) - 1

    def corners(x, y, period):
        def neighbors(p, n):
            mask = (n - 1) & all_bits
            a = (floor(p) & all_bits) & mask
            return a, (a + 1) & mask
        return neighbors(x, period), neighbors(y, 0)

    for octave in range(6):
        freq = 1 << octave
        a = corners(-0.25 * freq, 1.5 * freq, 8 * freq)
        b = corners(7.75 * freq, 1.5 * freq, 8 * freq)
        assert a == b
        assert a[1] == (floor(1.5 * freq), floor(1.5 * freq) + 1)
        if octave == 0:
            assert a == ((7, 0), (1, 2))
    assert corners(0, -0.5, 8)[1] == (all_bits, 0)
    assert (1 & (7 - 1)) != 1 % 7


def smooth(a, b, x):
    t = max(0, min(1, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def check_sun():
    edge = 0.001

    def disk(radius, d):
        if radius <= 0:
            return 0
        r = max(edge, radius)
        return min(1, radius / edge) ** 2 * (1 - smooth(r - edge, r + edge, d))

    for radius, center in [(0, 0), (1e-6, 1e-6), (0.0005, 0.25), (0.001, 1)]:
        assert isclose(disk(radius, 0), center)
        assert 0 <= disk(radius, edge) <= disk(radius, 0) <= 1
    for d, mask in [(0.024, 1), (0.025, 0.5), (0.026, 0)]:
        assert isclose(disk(0.025, d), mask, abs_tol=1e-12)


def check_foam():
    def fades(footprint):
        return [1 - smooth(0.25, 0.5, f * footprint) for f in (3, 6, 12)]

    for footprint, expected in [(0.02, [1, 1, 1]), (0.05, [1, 0.896, 0]), (0.17, [0, 0, 0])]:
        assert all(isclose(x, y) for x, y in zip(fades(footprint), expected))
    samples = (0.6, 0.3, 0.9)
    for fp in (0.02, 0.17):
        flecks = 0.5 + sum((s - 0.5) * a / (2 ** i)
                           for i, (s, a) in enumerate(zip(samples, fades(fp)))) / 1.75
        expected = (0.6 + 0.5 * 0.3 + 0.25 * 0.9) / 1.75 if fp == 0.02 else 0.5
        assert isclose(flecks, expected)

    # Forward differences are one possible approximation of dFdx and dFdy.
    def ray(x, y):
        v = ((2 * x - 1280) / 720, (2 * y - 720) / 720 - 0.16, -1.65)
        return tuple(c / hypot(*v) for c in v)

    x, y = 497.5, 298.5
    a, b = ray(x, y), ray(x, y + 1)
    pixel = max(dist(a, ray(x + 1, y)), dist(a, b))
    footprint = 2 * pixel / a[1] ** 2
    assert isclose(footprint, 0.08615428, abs_tol=1e-8)
    assert [round(f, 5) for f in fades(footprint)] == [0.99664, 0, 0]
    for v, expected in [(a, 0.48403), (b, 0.50032)]:
        px, pz = -2 * v[0] / v[1], -2 * v[2] / v[1]
        assert isclose(abs(px + 2.4) + 0.12 * abs(pz + 6), expected, abs_tol=1e-5)
    dz = abs(2 * a[2] / a[1] - 2 * b[2] / b[1])
    assert isclose(dz, 0.08446, abs_tol=1e-6) and 6 * dz > 0.5 and 12 * dz > 1


def check_math():
    check_bloom()
    check_fog()
    check_light_and_waves()
    check_periods()
    check_sun()
    check_foam()
