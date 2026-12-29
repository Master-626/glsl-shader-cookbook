"""Describe one lagoon pipeline. Optionally write the plan and expanded shaders together."""

import argparse
import json
from pathlib import Path

from assemble import LIBRARY, STORAGE, assemble


EXAMPLES = LIBRARY.parent / "examples"


def plan(width, height, storage="float", auto_srgb=False):
    """All costs are source-level counts for one draw per listed pass."""
    if storage not in STORAGE:
        raise ValueError(f"unknown storage mode {storage!r}")
    if min(width, height) < 1:
        raise ValueError("width and height must be positive")
    full = [width, height]
    half = [(n + 1) // 2 for n in full]
    targets, draws = {}, []
    totals = {"texelBytes": 0, "lookups": 0, "sizeQueries": 0}

    def target(name, size, fmt):
        filtering = "NEAREST" if fmt == "RGB10_A2UI" else "LINEAR"
        targets[name] = {"size": size, "internalFormat": fmt, "filter": filtering}
        totals["texelBytes"] += size[0] * size[1] * (8 if fmt == "RGBA16F" else 4)

    def draw(shader, dst, reads, sizes, inputs=(), **uniforms):
        size = full if dst == "display" else targets[dst]["size"]
        if dst == "display" and not auto_srgb:
            uniforms["uFrame"] = "uint"
        samplers = {name: {"unit": i, "texture": tex}
                    for i, (name, tex) in enumerate(inputs)}
        draws.append({"fragment": shader + ".frag", "target": dst, "viewport": [0, 0, *size],
                      "samplers": samplers, "uniforms": uniforms,
                      "lookupsPerPixel": reads, "sizeQueriesPerPixel": sizes})
        totals["lookups"] += reads * size[0] * size[1]
        totals["sizeQueries"] += sizes * size[0] * size[1]

    if storage == "direct":
        draw("lagoon", "display", 0, 0, uSize=full, uSeconds="float")
    else:
        scene = "RGBA16F" if storage == "float" else "RGB10_A2UI"
        glow = "RGB10_A2" if storage == "mixed" else scene
        target("S", full, scene)
        target("A", half, glow)
        target("B", half, glow)
        taps = 5 if storage == "integer" else 3
        draw("lagoon", "S", 0, 0, uSize=full, uSeconds="float")
        draw("extract", "A", 4, 1, [("uScene", "S")])
        draw("blur", "B", taps, 1, [("uSource", "A")], uAxis=[1, 0])
        draw("blur", "A", taps, 1, [("uSource", "B")], uAxis=[0, 1])
        draw("finish", "display", 5 if storage == "integer" else 2, 1,
             [("uScene", "S"), ("uBlurred", "A")])
    return {"storage": storage, "srgbEncoder": "attachment" if auto_srgb else "shader",
            "vertex": "fullscreen.vert", "targets": targets, "draws": draws, "totals": totals}


def fragments(pipeline):
    """Select the display variant only on the pass that writes to the display."""
    result = {}
    for draw in pipeline["draws"]:
        name = draw["fragment"]
        if name not in result:
            auto = draw["target"] == "display" and pipeline["srgbEncoder"] == "attachment"
            result[name] = assemble((EXAMPLES / name).read_text(encoding="utf-8"),
                                    storage=pipeline["storage"], auto_srgb=auto)
    return result


def write_bundle(pipeline, folder):
    sources = fragments(pipeline)
    vertex = pipeline["vertex"]
    sources[vertex] = (EXAMPLES / vertex).read_text(encoding="utf-8")
    sources["pipeline.json"] = json.dumps(pipeline, indent=2) + "\n"
    folder.mkdir()  # Refuse to mix shaders from different builds.
    for name, text in sources.items():
        (folder / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int)
    parser.add_argument("height", type=int)
    parser.add_argument("--storage", choices=STORAGE, default="float")
    parser.add_argument("--auto-srgb", action="store_true")
    parser.add_argument("--out", type=Path, help="new directory, otherwise print the plan only")
    args = parser.parse_args()
    try:
        pipeline = plan(args.width, args.height, args.storage, args.auto_srgb)
        if args.out:
            write_bundle(pipeline, args.out)
        else:
            print(json.dumps(pipeline, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
