"""Narrow, reviewable checks of selected GLSL expressions and their inputs.

These checks match selected tokens. A refactor that changes a checked
relationship should update the corresponding tests too.
"""

from collections import Counter
from math import isclose
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"(?:0[xX][\da-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)[uU]?"
TOKEN = re.compile(rf"{NUMBER}|[A-Za-z_]\w*|[-+*/&|^!<>=]=|\+\+|--|>>|<<|\S")


def read_sources():
    return {p.name: p.read_text(encoding="utf-8")
            for pattern in ("glsl/*.glsl", "examples/*.frag") for p in ROOT.glob(pattern)}


def uncomment(text):
    return re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)


def tokens(text):
    return " ".join(TOKEN.findall(text))


class Body:
    """Locate a definition by name and balance braces, including nested branches."""

    def __init__(self, source, name):
        self.name = name
        code = uncomment(source)
        match = re.search(rf"\b{name}\s*\([^()]*\)\s*\{{", code)
        assert match, f"missing definition of {name}"
        depth = 1
        for i in range(match.end(), len(code)):
            depth += (code[i] == "{") - (code[i] == "}")
            if not depth:
                self.code = tokens(re.sub(r"^\s*#.*$", "", code[match.end():i], flags=re.M))
                return
        raise AssertionError(f"unclosed body of {name}")

    def expect(self, pattern):
        """Require a unique token sequence. Each $ captures one numeric literal."""
        expression = re.escape(tokens(pattern)).replace(r"\$", f"({NUMBER})")
        matches = list(re.finditer(rf"(?<!\S){expression}(?!\S)", self.code))
        assert len(matches) == 1, f"{self.name} expected once: {pattern.strip()}"
        return tuple(float(value.rstrip("uU")) for value in matches[0].groups())

    def lookups(self, **expected):
        calls = re.findall(r"\b((?:texelFetch|texture)\w*) \(", self.code)
        assert Counter(calls) == expected, f"{self.name} texture calls {calls}, expected {expected}"


def check_bloom(src):
    bloom = src["bloom.glsl"]
    extract = Body(bloom, "cbBloomExtract")
    extract.lookups()
    extract.expect("""vec3 light = max(hdr, vec3(0.0));
                      float peak = max(light.r, max(light.g, light.b));
                      if (peak <= 0.0) return vec3(0.0);
                      float cutoff = max(0.0, threshold);
                      float k = clamp(knee, 0.0, cutoff);
                      float x = peak - cutoff;
                      float contribution = max(0.0, x);""")
    extract.expect("if (abs(x) < k) { float t = 0.5 + 0.5 * (x / k); contribution = k * t * t; }")
    extract.expect("return light * (contribution / peak);")

    down = Body(bloom, "cbBloomDown")
    down.lookups(textureSize=1, texelFetch=4)
    down.expect("ivec2 last = textureSize(source, 0) - 1;")
    stride, = down.expect("ivec2 a = clamp($ * dst, ivec2(0), last);")
    step, = down.expect("ivec2 b = min(a + $, last);")
    for i, coord in enumerate(("a", "ivec2(b.x, a.y)", "ivec2(a.x, b.y)", "b")):
        lhs = "vec3 sum =" if i == 0 else "sum +="
        down.expect(f"{lhs} cbBloomExtract(texelFetch(source, {coord}, 0).rgb, threshold, knee);")
    factor, = down.expect("return $ * sum;")
    assert (stride, step, factor) == (2, 1, 0.25), "cbBloomDown block or gain"

    blur = Body(bloom, "cbBloomBlur")
    blur.lookups(textureLod=3, textureSize=1)
    offset, = blur.expect("vec2 delta = ($ * axis) / vec2(textureSize(source, 0));")
    blur.expect("vec3 center = textureLod(source, uv, 0.0).rgb;")
    blur.expect("""vec3 sides = textureLod(source, uv - delta, 0.0).rgb
                                + textureLod(source, uv + delta, 0.0).rgb;""")
    center, side, divisor = blur.expect("return ($ * center + $ * sides) / $;")
    assert 1 <= offset <= 2 and divisor > 0, "cbBloomBlur offset or divisor"
    far, near = side * (offset - 1), side * (2 - offset)
    taps = [x / divisor for x in (far, near, center, near, far)]
    assert isclose(sum(taps), 1), f"cbBloomBlur constant gain {sum(taps)}"
    assert all(isclose(a, b / 16) for a, b in zip(taps, (1, 4, 6, 4, 1))), f"cbBloomBlur taps {taps}"

    sample = Body(bloom, "cbBloomSample")
    sample.lookups(textureSize=1, textureLod=1)
    extent, = sample.expect("vec2 extent = $ * vec2(textureSize(blurred, 0));")
    sample.expect("return textureLod(blurred, fullPixel / extent, 0.0).rgb;")
    assert extent == 2, "cbBloomSample padded extent"
    for size, dst, edge, uv in [((5, 3), (2, 1), (4, 2), (0.75, 0.625)),
                                ((1, 1), (0, 0), (0, 0), (0.25, 0.25))]:
        reduced = tuple((n + 1) // 2 for n in size)
        a = tuple(min(n - 1, i * stride) for i, n in zip(dst, size))
        b = tuple(min(n - 1, i + step) for i, n in zip(a, size))
        assert a == b == edge, "cbBloomDown duplicated corner"
        assert tuple((x + 0.5) / (extent * m) for x, m in zip(edge, reduced)) == uv


def check_integer(src):
    scale = src["shared_scale.glsl"]
    ranges = "const vec4 CB_LIGHT_RANGES = vec4(0.25, 1.0, 4.0, 16.0);"
    assert tokens(ranges) in tokens(uncomment(scale)), "shared light ranges"
    pack = Body(scale, "cbPackLight")
    pack.expect("""vec3 bounded = clamp(light, 0.0, CB_LIGHT_RANGES.w);
                   float peak = max(bounded.r, max(bounded.g, bounded.b));
                   uint band = peak <= CB_LIGHT_RANGES.x ? 0u :
                               peak <= CB_LIGHT_RANGES.y ? 1u :
                               peak <= CB_LIGHT_RANGES.z ? 2u : 3u;""")
    pack.expect("""vec3 codes = floor(bounded * (1023.0 / CB_LIGHT_RANGES[band]) + 0.5);
                   return uvec4(uvec3(codes), band);""")
    Body(scale, "cbUnpackLight").expect(
        "return vec3(stored.rgb) * (CB_LIGHT_RANGES[stored.a] / 1023.0);")
    tap = Body(scale, "cbFetchLight")
    tap.lookups(texelFetch=1)
    tap.expect("""ivec2 address = clamp(pixel, ivec2(0), last);
                  return cbUnpackLight(texelFetch(source, address, 0));""")
    up = Body(scale, "cbBilinearLight")
    up.expect("vec2 p = center - 0.5; ivec2 base = ivec2(floor(p)); vec2 f = fract(p);")
    up.expect("return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);")
    down = Body(src["integer_bloom.glsl"], "cbBloomDownUint")
    down.expect("ivec2 o = 2 * dst;")
    down.expect("return 0.25 * (" + " + ".join(
        f"cbBloomExtract({corner}, threshold, knee)" for corner in "abcd") + ");")
    for body, origin in [(up, "base"), (down, "o")]:
        offsets = ("", "+ ivec2(1,0)", "+ ivec2(0,1)", "+ ivec2(1,1)")
        for name, step in zip("abcd", offsets):
            body.expect(f"vec3 {name} = cbFetchLight(source, {origin} {step}, last);")
    blur = Body(src["integer_bloom.glsl"], "cbBloomBlurUint")
    blur.expect("vec3 middle = cbFetchLight(source, dst, last);")
    for name, step in [("inner", "axis"), ("outer", "2 * axis")]:
        blur.expect(f"""vec3 {name} = cbFetchLight(source, dst - {step}, last)
                                   + cbFetchLight(source, dst + {step}, last);""")
    mid, side, divisor = blur.expect("return ($ * middle + $ * inner + outer) / $;")
    assert (mid, side, divisor) == (6, 4, 16), "cbBloomBlurUint taps"
    for body, count in [(up, 4), (down, 4), (blur, 5)]:
        body.lookups(textureSize=1)
        body.expect("ivec2 last = textureSize(source, 0) - 1;")
        assert body.code.count("cbFetchLight (") == count, f"{body.name} fetch budget"


def check_noise_and_grain(src):
    value = Body(src["noise.glsl"], "cbValue2")
    value.expect("uvec2 mask = period - 1u;")
    value.expect("uvec2 a = uvec2(ivec2(floor(p))) & mask;")
    value.expect("uvec2 b = (a + 1u) & mask;")
    for coord in ("a", "uvec2(b.x, a.y)", "uvec2(a.x, b.y)", "b"):
        value.expect(f"cbRandom({coord}, seed)")
    fbm = Body(src["noise.glsl"], "cbFbm2")
    fbm.expect("int count = clamp(octaves, 1, 6);")
    fbm.expect("sum += weight * cbValue2(p, period, seed + uint(i));")
    fbm.expect("p *= 2.0; period *= 2u; weight *= decay;")
    grain = Body(src["film_grain.glsl"], "cbGrain")
    stride, = grain.expect("uint key = frame * $;")
    increment, = grain.expect("return cbRandom(pixel, key) - cbRandom(pixel, key + $);")
    assert (7 * stride, 7 * stride + increment) == (14, 15), "cbGrain frame keys"
    apply = Body(src["film_grain.glsl"], "cbFilmGrain")
    apply.expect("float level = dot(c, vec3(0.25, 0.5, 0.25));")
    scale, = apply.expect("float response = $ * level * (1.0 - level);")
    assert [scale * x * (1 - x) for x in (0, 0.5, 1)] == [0, 1, 0], "cbFilmGrain response"
    apply.expect("float offset = cbGrain(pixel, frame) * max(peak, 0.0) * response;")
    apply.expect("return clamp(c + offset, 0.0, 1.0);")


def check_light(src):
    Body(src["fog.glsl"], "cbFogT").expect("return exp(-max(pathLength, 0.0) * max(extinction, 0.0));")
    step = Body(src["fog.glsl"], "cbFogStep")
    step.expect("""float t = clamp(segmentT, 0.0, 1.0);
                   state.rgb += airlight * (state.a * (1.0 - t));
                   state.a *= t;""")
    height = Body(src["fog.glsl"], "cbHeightFogT")
    height.expect("span < 0.01 ? 1.0 - span * (0.5 - span / 6.0) : (1.0 - exp(-span)) / span")
    height.expect("mix(1.0, exp(-start * falloff) * average, above)")
    height.expect("return cbFogT(pathLength, extinction * density);")
    Body(src["water.glsl"], "cbWave").expect("return amplitude * vec3(sin(angle), k * cos(angle));")
    Body(src["water.glsl"], "cbWaterNormal").expect("normalize(vec3(-gradient.x, 1.0, -gradient.y))")
    water = Body(src["water.glsl"], "cbWaterBody")
    water.expect("vec3 t = exp(-max(extinction, vec3(0.0)) * max(submergedLength, 0.0));")
    water.expect("return mix(deep, bed, t);")
    tone = Body(src["tone_mapping.glsl"], "cbToneMap")
    tone.expect("vec3 c = max(hdr, vec3(0.0)) * max(exposure, 0.0);")
    tone.expect("float compressed = start + room * (excess / (room + excess));")
    tone.expect("return c * (compressed / peak);")
    transfer = Body(src["tone_mapping.glsl"], "cbLinearToSrgb")
    transfer.expect("vec3 high = 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055;")
    transfer.expect("return mix(high, 12.92 * x, lessThanEqual(x, vec3(0.0031308)));")
    disk = Body(src["sky.glsl"], "cbSunDisk")
    disk.expect("if (radius <= 0.0) return 0.0;")
    disk.expect("float edge = max(halfEdge, 1e-6);")
    disk.expect("float d = length(ray - toSun);")
    disk.expect("float scale = min(radius, edge) / edge; float r = max(radius, edge);")
    disk.expect("return scale * scale * (1.0 - smoothstep(r - edge, r + edge, d));")


def check_scene(src):
    scene = Body(src, "sceneLinear")
    # Anchor the forward-difference reference to the actual camera and sand bar.
    scene.expect("vec2 screen = (2.0 * vUV - 1.0) * vec2(uSize.x / uSize.y, 1.0);")
    scene.expect("vec3 ray = normalize(vec3(screen.x, screen.y - 0.16, -1.65));")
    scene.expect("float pixel = max(length(dFdx(ray)), length(dFdy(ray)));")
    assert scene.code.index("dFdy") < scene.code.index("if ("), "sceneLinear derivatives must precede branches"
    scene.expect("return airlight + disk * vec3(9.0, 6.0, 3.5);")
    scene.expect("float distanceToSea = 2.0 / -ray.y; vec2 p = distanceToSea * ray.xz;")
    scene.expect("float footprint = distanceToSea * pixel / -ray.y;")
    scene.expect("float shore = abs(p.x + 2.4) + 0.12 * abs(p.y + 6.0);")
    scene.expect("return cbFog(sea, airlight, t);")
    scene.expect("if (shore < 1.4) { float flecks = foamField(p * 3.0 + uSeconds * 0.2, 3.0 * footprint);")
    scene.expect("float foam = cbShoreFoam(shore, 1.4, flecks);")
    scene.expect("sea = mix(sea, vec3(0.9, 0.94, 0.88), foam * flecks);")
    foam = Body(src, "foamField")
    foam.expect("float delta = 0.0; float weight = 1.0;")
    foam.expect("for (int i = 0; i < 3; ++i) { if (rho >= 0.5) break;")
    foam.expect("float fade = 1.0 - smoothstep(0.25, 0.5, rho);")
    foam.expect("delta += weight * fade * (cbValue2(q, uvec2(0u), 23u + uint(i)) - 0.5);")
    foam.expect("q *= 2.0; rho *= 2.0; weight *= 0.5;")
    foam.expect("return 0.5 + delta / 1.75;")


def select_branches(source, flags):
    """Select only the #ifdef/#ifndef branches used by the four raw templates."""
    output, stack = [], []
    enabled = True
    for line in source.splitlines():
        words = line.split()
        if words[:1] in (["#ifdef"], ["#ifndef"]):
            stack.append(enabled)
            enabled = enabled and ((words[1] in flags) == (words[0] == "#ifdef"))
        elif words == ["#else"]:
            enabled = stack[-1] and not enabled
        elif words == ["#endif"]:
            enabled = stack.pop()
        elif line.lstrip().startswith("#") and words[0] != "#version":
            raise AssertionError(f"unsupported template directive {line}")
        elif enabled:
            output.append(line)
    assert not stack, "unterminated conditional"
    return "\n".join(output)


def check_pass(source, name, storage, auto=False):
    """Check a single active main. Use for selected text and real glslang -E output."""
    main = Body(source, "main")
    code = uncomment(source)
    uint_scene = storage in ("mixed", "integer")
    uint_glow = storage == "integer"
    display = name == "finish" or storage == "direct"
    out_uint = uint_scene if name == "lagoon" else uint_glow and name != "finish"
    output = "uvec4" if out_uint else "vec4"
    assert f"out {output} fragColor ;" in tokens(code), f"{name} output type"
    assert len(re.findall(r"\bfragColor\s*=", code)) == 1, "expected one output write"
    assert "return" not in main.code, "early return in output path"
    assert ("uniform uint uFrame" in tokens(code)) == (display and not auto), "frame uniform"
    if name == "extract":
        main.lookups()
        fn = "cbBloomDownUint" if uint_scene else "cbBloomDown"
        value = {"float": "vec4(glow, 1.0)", "mixed": "vec4(glow / CB_LIGHT_RANGES.w, 1.0)",
                 "integer": "cbPackLight(glow)"}[storage]
        main.expect(f"""vec3 glow = {fn}(uScene, ivec2(gl_FragCoord.xy), 1.0, 0.25);
                        fragColor = {value};""")
        return
    if name == "blur":
        main.lookups()
        if uint_glow:
            main.expect("""vec3 glow = cbBloomBlurUint(uSource, ivec2(gl_FragCoord.xy), ivec2(uAxis));
                           fragColor = cbPackLight(glow);""")
        else:
            main.expect("fragColor = vec4(cbBloomBlur(uSource, vUV, uAxis), 1.0);")
        return
    if name == "lagoon":
        assert not re.search(r"\buniform\s+(\w+\s+)?\w*sampler", code), "unexpected lagoon sampler"
        main.lookups()
        lead = "vec3 rgb = sceneLinear();"
        tone = "rgb = cbToneMap(rgb, 1.0, 0.6);"
        pixel = "gl_FragCoord.xy"
    else:
        assert name == "finish"
        main.lookups(texelFetch=1)
        fetch = "texelFetch(uScene, ivec2(center), 0)"
        radiance = f"cbUnpackLight({fetch})" if uint_scene else fetch + ".rgb"
        lead = f"vec2 center = gl_FragCoord.xy; vec3 hdr = {radiance};"
        if uint_glow:
            lead += "vec3 glow = cbBilinearLight(uBlurred, 0.5 * center);"
        else:
            lead += "vec3 glow = cbBloomSample(uBlurred, center);"
            if uint_scene:
                lead += "glow *= CB_LIGHT_RANGES.w;"
        lead += "hdr += $ * glow;"
        gain, = main.expect(lead)
        assert isclose(0 + gain * 2, 0.32), "finish bloom gain"
        tone = "vec3 rgb = cbToneMap(hdr, 1.0, 0.6);"
        pixel = "center"
    pipeline = lead
    if display:
        pipeline += tone
    if display and not auto:
        pipeline += f"""rgb = cbLinearToSrgb(rgb);
                        rgb = cbFilmGrain(rgb, uvec2({pixel}), uFrame, 2.0 / 255.0);"""
    dest = "cbPackLight(rgb)" if out_uint else "vec4(rgb, 1.0)"
    main.expect(pipeline + f"fragColor = {dest};")
    for call in ("cbToneMap", "cbLinearToSrgb", "cbFilmGrain", "cbBloomSample", "cbBilinearLight"):
        assert main.code.count(call) == pipeline.count(call), f"main count of {call}"


def check_bindings(source, plan, draw):
    """Compare active uniform and output declarations with the host's formats."""
    def integer(target):
        return target != "display" and plan["targets"][target]["internalFormat"] == "RGB10_A2UI"

    code = uncomment(source)
    declared = re.findall(r"\buniform\s+(?:highp\s+)?(\w+)\s+(\w+)\s*;", code)
    expected = {name: "usampler2D" if integer(binding["texture"]) else "sampler2D"
                for name, binding in draw["samplers"].items()}
    expected.update({name: "vec2" if isinstance(value, list) else value
                     for name, value in draw["uniforms"].items()})
    actual = {name: kind for kind, name in declared}
    assert actual == expected, f"uniforms {actual}, plan requires {expected}"
    out = "uvec4" if integer(draw["target"]) else "vec4"
    assert f"out {out} fragColor ;" in tokens(code), f"plan requires {out} output"


def check_sources(src):
    check_bloom(src)
    check_integer(src)
    check_noise_and_grain(src)
    check_light(src)
    check_scene(src["lagoon.frag"])
    for storage, flags in [("float", ()), ("mixed", ("CB_INTEGER_SCENE",)),
                           ("integer", ("CB_INTEGER_SCENE", "CB_INTEGER_BLOOM")),
                           ("direct", ("CB_DIRECT_SDR",))]:
        names = ["lagoon"] if storage == "direct" else ["lagoon", "extract", "blur", "finish"]
        for name in names:
            raw = src[name + ".frag"]
            check_pass(select_branches(raw, flags), name, storage)
        last = select_branches(src[names[-1] + ".frag"], (*flags, "CB_AUTO_SRGB"))
        check_pass(last, names[-1], storage, auto=True)
