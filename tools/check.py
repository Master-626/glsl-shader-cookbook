"""Check the cookbook with Python and optional offline GLSL ES linking."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from assemble import STORAGE, assemble
from contracts import ROOT, check_bindings, check_pass, read_sources, uncomment
from pipeline import EXAMPLES, fragments, plan
from probes import PACK_CASES, pack_probe
from reference import check_math
import test_contracts
import test_storage


HEADER = "#version 300 es\nprecision highp float;\nprecision highp int;\n"
# Each result reaches an output with only the declared module and its dependencies.
CALLS = {
    "noise": "vec3(cbFbm2(vUV, uvec2(0u), 1u, 2, 0.5))",
    "tone_mapping": "cbLinearToSrgb(cbToneMap(vec3(vUV, 1.0), 1.0, 0.6))",
    "bloom": "cbBloomBlur(inputTex, vUV, vec2(1.0, 0.0))",
    "fog": "cbFog(vec3(vUV, 1.0), vec3(1.0), cbFogT(vUV.x, 0.2))",
    "water": "cbWaterNormal(cbWave(vUV, vec2(1.0), 0.04, 0.0).yz)",
    "sky": "cbSky(normalize(vec3(vUV, 1.0)), vec3(0,1,0), vec3(0), vec3(1), vec3(1))",
    "film_grain": "cbFilmGrain(vec3(vUV, 0.5), uvec2(gl_FragCoord.xy), 1u, 0.01)",
    "shared_scale": "cbUnpackLight(cbPackLight(vec3(vUV, 2.0)))",
    "integer_bloom": "cbBloomDownUint(inputTex, ivec2(gl_FragCoord.xy), 1.0, 0.25)",
}
# README block name -> imports and result expression for the fragment harness.
RECIPES = {
    "noise": ("noise", "vec3(wisps)"),
    "sky": ("sky", "sky"),
    "water": ("water sky", "sea"),
    "fog": ("fog", "hazy"),
    "height": ("fog", "vec3(t)"),
    "layers": ("fog", "result"),
    "grain": ("noise film_grain", "finalRGB"),
    "scale": ("shared_scale", "restored"),
}
HOST = """
in vec2 vUV;
out vec4 fragColor;
uniform float seconds, submergedLength, shoreDistance, breakup, baseHeight, nearLength, farLength;
uniform vec3 sun, horizon, zenith, halo, sunLight, V, bed, deep, foamColor;
uniform vec3 hit, eye, surface, airlight, nearAir, farAir, encoded;
uniform uint frame;
void main() {
    vec2 uv = vUV, xz = vUV;
    vec3 ray = normalize(vec3(vUV * 2.0 - 1.0, -1.0));
    float d = length(hit - eye);
    vec3 sum = vec3(0.0);
"""


def recipe_blocks(markdown):
    blocks = {}
    expected = {"quickstart", *RECIPES}
    for fence in re.finditer(r"^```glsl[ \t]*\n", markdown, re.M):
        line = markdown.count("\n", 0, fence.start()) + 1
        marker = re.search(r"<!-- recipe ([\w-]+) -->\s*\Z", markdown[:fence.start()])
        assert marker, f"unclassified GLSL block at README line {line}"
        name = marker[1]
        assert name in expected, f"unknown GLSL block {name}"
        assert name not in blocks, f"duplicate GLSL block {name}"
        end = markdown.find("\n```", fence.end())
        assert end >= 0, f"unclosed GLSL block {name}"
        blocks[name] = markdown[fence.end():end] + "\n"
    missing = expected.difference(blocks)
    assert not missing, f"missing GLSL blocks {sorted(missing)}"
    return blocks


def recipe_programs(markdown):
    blocks = recipe_blocks(markdown)
    quick = assemble(blocks["quickstart"])
    assert quick.startswith(HEADER), "quickstart needs the ES 3.00 header"
    combined = HEADER + ("// @use " + " ".join(CALLS) + "\n") * 2 + HOST
    snippets = {}
    for name, (imports, result) in RECIPES.items():
        directive, code = blocks[name].split("\n", 1)
        assert directive == "// @use " + imports, f"check imports for {name}"
        assert "// @use" not in code, f"extra import in {name}"
        body = "{\n" + code + "sum += " + result + ";\n}\n"
        combined += body
        snippets[f"recipe-{name}.frag"] = HEADER + directive + "\n" + HOST + body
    end = "fragColor = vec4(sum, 1.0);\n}\n"
    return quick, assemble(combined + end), {n: assemble(s + end) for n, s in snippets.items()}


def programs():
    src = read_sources()
    assert {n for n in src if n.endswith(".glsl")} == {n + ".glsl" for n in CALLS}
    assert {n for n in src if n.endswith(".frag")} == {
        "lagoon.frag", "extract.frag", "blur.frag", "finish.frag"}
    variants, cases = {}, {}
    for storage in STORAGE:
        for auto in (False, True):
            pipeline = plan(5, 3, storage, auto)
            bundle = fragments(pipeline)
            for draw in pipeline["draws"]:
                name = draw["fragment"]
                suffix = "-auto" if auto and draw["target"] == "display" else ""
                key = f"{storage}-{Path(name).stem}{suffix}.frag"
                if key in variants:  # Shared blur axes and pre-display passes.
                    assert variants[key] == bundle[name], f"inconsistent variant {key}"
                    continue
                variants[key] = bundle[name]
                cases[key] = pipeline, draw
    quick, combined, snippets = recipe_programs((ROOT / "README.md").read_text(encoding="utf-8"))
    core = {"quickstart.frag": quick, "recipes.frag": combined}
    for name, call in CALLS.items():
        module = uncomment(src[name + ".glsl"])
        assert not re.search(r"#\s*(version|include)|\bmain\s*\(|\buniform\b", module), name
        kind = {"bloom": "sampler2D", "integer_bloom": "usampler2D"}.get(name)
        sampler = f"uniform highp {kind} inputTex;\n" if kind else ""
        assert sampler or name == "shared_scale" or "sampler" not in module, name
        core[f"only-{name}.frag"] = assemble(
            HEADER + f"// @use {name}\n" + sampler + "in vec2 vUV;\nout vec4 fragColor;\n"
            + "void main() { fragColor = vec4(" + call + ", 1.0); }\n")
    for name, code in {**core, **variants, **snippets}.items():
        assert code.startswith(HEADER) and code.count("#version") == 1, name
        assert "// @use" not in code and uncomment(code).count("void main") == 1, name
    return {"core": core, "pipeline": variants, "README excerpt": snippets}, cases


def validate(groups, cases, compiler):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        def run(*args, failure=False):
            proc = subprocess.run([compiler, *args], timeout=5, cwd=tmp,
                                  env=dict(os.environ, TMPDIR=tmp), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
            if (proc.returncode != 0) != failure:
                raise SystemExit(f"Unexpected compiler result for {args[-1]}\n{proc.stdout}")
            return proc.stdout

        print(run("--version").splitlines()[0])
        vertex = EXAMPLES / "fullscreen.vert"
        for group, shaders in groups.items():
            for name, text in shaders.items():
                (Path(tmp) / name).write_text(text, encoding="utf-8")
                run("-l", vertex, name)
            print(f"Linked {len(shaders)} {group} programs")
        for name, (pipeline, draw) in cases.items():
            preprocessed = run("-E", name)
            check_pass(preprocessed, Path(draw["fragment"]).stem, pipeline["storage"],
                       auto=pipeline["srgbEncoder"] == "attachment")
            check_bindings(preprocessed, pipeline, draw)
        print(f"Preprocessed and checked {len(cases)} pass variants against the plans")

        scale = read_sources()["shared_scale.glsl"]
        (Path(tmp) / "constants.frag").write_text(pack_probe(scale), encoding="utf-8")
        run("constants.frag")
        wrong = scale.replace("1023.0 /", "1022.0 /")
        assert wrong != scale
        (Path(tmp) / "wrong.frag").write_text(pack_probe(wrong), encoding="utf-8")
        diagnostic = run("wrong.frag", failure=True)
        assert "array size" in diagnostic.lower(), diagnostic
        print(f"Constant folding passed for {len(PACK_CASES)} codec cases and rejected scale 1022")

        # An accidental dependency on noise must break sky in isolation.
        bad, edits = re.subn(r"\breturn\s+mix\(", "return vec3(cbRandom(uvec2(0u), 0u)) + mix(",
                             groups["core"]["only-sky.frag"])
        assert edits == 1, "expected one sky dependency injection"
        (Path(tmp) / "bad-sky.frag").write_text(bad, encoding="utf-8")
        error = run("-l", vertex, "bad-sky.frag", failure=True)
        assert "cbRandom" in error, error
        print("Negative control passed (sky alone rejects undeclared cbRandom)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-compiler", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("enable Python assertions for the checks")
    tests = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(mod)
                               for mod in (test_contracts, test_storage))
    if not unittest.TextTestRunner(stream=sys.stdout).run(tests).wasSuccessful():
        raise SystemExit(1)
    groups, cases = programs()
    print("Source contracts, mutations and assembly passed")
    check_math()
    print("Independent scalar reference checks passed")
    compiler = shutil.which("glslangValidator") or shutil.which("glslang")
    if compiler:
        validate(groups, cases, str(Path(compiler).absolute()))
    elif args.require_compiler:
        parser.error("glslangValidator or glslang required on PATH")
    else:
        print("Preprocessing and linking skipped (no glslang compiler on PATH)")


if __name__ == "__main__":
    main()
