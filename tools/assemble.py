"""Expand // @use lines in a GLSL template and write the result to stdout."""

import argparse
from pathlib import Path
import sys


LIBRARY = Path(__file__).resolve().parents[1] / "glsl"
DEPENDENCIES = {"film_grain": ("noise",), "integer_bloom": ("bloom", "shared_scale")}
STORAGE = {
    "float": (),
    "mixed": ("CB_INTEGER_SCENE",),
    "integer": ("CB_INTEGER_SCENE", "CB_INTEGER_BLOOM"),
    "direct": ("CB_DIRECT_SDR",),
}


def assemble(template, *, direct_sdr=False, auto_srgb=False, storage="float"):
    """Insert guarded modules. Optionally select the examples' output modes."""
    if direct_sdr:
        if storage not in ("float", "direct"):
            raise ValueError("direct output cannot use integer intermediates")
        storage = "direct"
    if storage not in STORAGE:
        raise ValueError(f"unknown storage mode {storage!r}")
    if storage == "direct" and "#ifdef CB_DIRECT_SDR" not in template:
        raise ValueError("--direct-sdr requires the lagoon template")
    defines = ["#define " + flag for flag in STORAGE[storage]]
    if auto_srgb:
        if "#ifndef CB_AUTO_SRGB" not in template or (
                "#ifdef CB_DIRECT_SDR" in template and storage != "direct"):
            raise ValueError("--auto-srgb requires finish or the direct lagoon")
        defines.append("#define CB_AUTO_SRGB")
    if defines:
        header = "precision highp int;"
        if header not in template:
            raise ValueError("expected the examples' highp precision header")
        template = template.replace(header, "\n".join([header, *defines]), 1)

    lines = []
    for line in template.splitlines():
        fields = line.split()
        if fields[:2] != ["//", "@use"]:
            lines.append(line)
            continue
        if len(fields) == 2:
            raise ValueError("empty @use directive")
        # A previous directive might be inside an inactive #ifdef. Only
        # deduplicate locally and leave cross-directive guards to GLSL.
        imports = []
        for name in fields[2:]:
            if not name.isidentifier():
                raise ValueError(f"invalid module name {name!r}")
            for module in (*DEPENDENCIES.get(name, ()), name):
                if module not in imports:
                    imports.append(module)
        for name in imports:
            path = LIBRARY / f"{name}.glsl"
            if not path.is_file():
                raise ValueError(f"unknown module {name!r}")
            source = path.read_text(encoding="utf-8")
            lines.extend([f"// {name}.glsl", source.rstrip()])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--direct-sdr", dest="storage", action="store_const", const="direct",
                       help="finish the lagoon in one draw without bloom")
    modes.add_argument("--storage", choices=STORAGE, help="use the same mode for every pass")
    parser.set_defaults(storage="float")
    parser.add_argument("--auto-srgb", action="store_true",
                        help="output display-linear RGB to an automatically encoding target")
    args = parser.parse_args()
    try:
        sys.stdout.write(assemble(args.template.read_text(encoding="utf-8"),
                                  storage=args.storage, auto_srgb=args.auto_srgb))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
