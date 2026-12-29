"""Compile-time tests for the shipped pack and unpack expressions."""

import re

from contracts import Body, tokens, uncomment


# Light triples and expected integer RGBA. Keep the values independent of
# the shader constants. Every non-integer input here is exact in binary.
PACK_CASES = (
    ((0, 0, 0), (0, 0, 0, 0)),
    ((-2, 0.125, 0.25), (0, 512, 1023, 0)),
    ((0.25 + 2**-16, 0.125, 0), (256, 128, 0, 1)),
    ((1, 0.5, 0.25), (1023, 512, 256, 1)),
    ((0, 1 + 2**-16, 0.5), (0, 256, 128, 2)),
    ((0.5, 4, 1), (128, 1023, 256, 2)),
    ((0, 0, 4 + 2**-16), (0, 0, 256, 3)),
    ((32, 16, 8), (1023, 1023, 512, 3)),
    ((16, 2**-8, 2**-7), (1023, 0, 0, 3)),
)


def pack_probe(source):
    """Inline straight-line locals as const, making each result a legal array bound.

    This probes front-end constant folding. It never runs a fragment shader.
    An implementation with branches or assignments will need a new adapter.
    """
    def inline(name, result):
        statements, value = Body(source, name).code.rsplit("return ", 1)
        locals_ = "".join(f"const {s.strip()};\n" for s in statements.split(";") if s.strip())
        return locals_ + f"const {result} = {value}\n"

    ranges = re.search(r"const vec4 CB_LIGHT_RANGES = [^;]+;", tokens(uncomment(source)))
    assert ranges, "missing range table for constant probe"
    pack = inline("cbPackLight", "uvec4 stored")
    unpack = inline("cbUnpackLight", "vec3 decoded")
    program = ("#version 300 es\nprecision highp float;\nprecision highp int;\n"
               + ranges[0] + "\nout vec4 fragColor;\nvoid main() {\n")
    for light, codes in PACK_CASES:
        scale = (0.25, 1.0, 4.0, 16.0)[codes[3]]
        rgb = tuple(x * scale / 1023 for x in codes[:3])
        program += "{\n" + f"const vec3 light = vec3{light};\n" + pack + unpack
        program += f"""const bool exact = all(equal(stored, uvec4{codes}));
                       const bool closeEnough = all(lessThan(abs(decoded - vec3{rgb}), vec3(0.000002)));
                       float passed[exact && closeEnough ? 1 : -1];
                    }}\n"""
    return program + "fragColor = vec4(1.0);\n}\n"
