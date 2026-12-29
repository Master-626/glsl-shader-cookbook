# Round 4 · Bloom without floating-point attachments

Round 3 offered a five-draw floating-point lagoon and a one-draw fallback. Round 4 keeps both and adds two five-draw options for hosts that can allocate 32-bit color targets. The seven original module files are unchanged. This directory is self-contained.

## What is new

| Addition | How to use it |
| --- | --- |
| [Shared scale](glsl/shared_scale.glsl) | Store linear RGB up to 16 in `RGB10_A2UI`. Two alpha bits select a range for three ten-bit codes. Fetch individual texels or interpolate four decoded samples. |
| [Integer bloom](glsl/integer_bloom.glsl) | Extract four decoded highlights, then optionally apply the five-tap blur to integer inputs. Reuse the original peak test and soft knee. |
| [Two storage modes](README.md#bloom-on-32-bit-targets) | Choose `integer` to preserve a local scale through the blur or `mixed` to keep hardware filtering on normalized glow targets. Both accept manual or automatic display encoding. |
| [Pipeline builder](tools/pipeline.py) | Generate the matching vertex and fragment shaders and a JSON plan with texture formats, units, filters, viewports, pass order and costs. The [assembler](tools/assemble.py) still accepts single templates. |
| [Offline verification](#verification) | Check scale changes, dim colors, reconstruction edges, uniform types and shader arithmetic. Test the compiler with a deliberately broken conversion. |

For an odd-size example, run `timeout 5s python3 -B tools/pipeline.py 5 3 --storage integer`. The 15 full pixels and six reduced pixels give 159 fetches, 33 size queries and 108 bytes of nominal offscreen texel storage. Add `--out` and a fresh directory name to write a bundle. See the [pass setup](README.md#pass-setup) for the host state.

## Why split the two approaches?

**cosmos**, **aurora-snow**, **cloth-softbody** and **fractal-canyon** have byte-target paths that encode bright light with a square root. The [source notes](SOURCES.md) locate those paths. With two encoded scalar samples `a` and `b` scaled to a ceiling `R`, decoding after a midpoint interpolation loses `R(a−b)²/4` compared with averaging the decoded samples. This follows by expanding the square. A varying per-texel scale also makes interpolating the stored data unsafe.

The new integer scene records a separate scale for every texel. It uses the color-renderable `RGB10_A2UI` format and explicit fetches. For reduced glow, `RGB10_A2` permits hardware interpolation at one common scale. See [ES 3.0 table 3.13 and §§2.12.9.2, 3.8.13](https://registry.khronos.org/OpenGL/specs/es/3.0/es_spec_3.0.pdf) and the [WebGL 2 type rules](https://registry.khronos.org/webgl/specs/2.0.0/).

Both options halve the nominal offscreen storage of the float example. At even dimensions the mixed path keeps **4.5 lookups per full pixel**. The integer path uses **8.5**. Its smallest range has a step 64 times finer than the mixed glow range. The [0.8 gray example](README.md#bloom-on-32-bit-targets) shows a case where this matters numerically. How visible it is and which path runs faster remain open questions.

## How the rounding error accumulates

This is a bound for the specific [five draws](README.md#pass-setup) in exact arithmetic with nearest rounding at each ten-bit store. Assume finite input channels in [0,16], ideal interpolation, zero dithering and the published threshold, knee and gain. Compare against the same calculations with unquantized intermediates. The bound ends **before tone mapping**. The mixed target's conversion and actual filter precision can differ from these assumptions.

1. A store in range `R` changes any channel by at most `R / 2046`. Write `e = 16 / 2046` for a uniform upper bound. The scene store contributes at most `e` to the direct light.
2. The threshold cannot amplify the largest absolute RGB error. To see this, let `g(p)` be the output peak at input peak `p`. It is zero through 0.75, then `(p − 0.75)²` through 1.25, then `p − 1`. Its slope rises from 0 to 1. Thus `h(p) = g(p)/p` is nondecreasing, with `h(0) = 0` and `0 ≤ h ≤ 1`.
3. Take two colors with peaks `p ≥ q` and largest channel difference `d`. Then `p − q ≤ d`. Scaling each color by its own `h` gives a channel difference at most `d h(p) + q(h(p) − h(q))`. The second term equals `g(p) − g(q) − h(p)(p − q)`, bounded by `(1 − h(p))d`. The sum is at most `d`, even if the brightest channel changes.
4. The reduction, each blur and bilinear reconstruction have nonnegative weights summing to one. They cannot enlarge that maximum error. The glow path includes the scene error plus three stores into A, B and A, giving at most `4e`. The composite error is bounded by `e + 0.16 × 4e ≈ 0.01283` per channel. Clipping above 16, display transfer, grain and finite-precision arithmetic are outside this model.

## Verification

Both [check commands](README.md#check-without-rendering) passed. The compiler-free run reported its skip. The strict run used [glslang](https://github.com/KhronosGroup/glslang) reporting `11:15.2.0`, from a temporary [checksum-verified package](https://packages.debian.org/trixie/amd64/glslang-tools/download).

- **44 Python tests** passed plus the [independent reference calculations](tools/reference.py). [Storage tests](tools/test_storage.py) exercise 1×1 and odd extents, a one-dimensional impulse, range boundaries, a change of peak channel, dim companions to saturated light, duplicate output directories and shader-to-plan mismatches. [Mutation checks](tools/test_contracts.py) include missing coordinate clamping, lost mixed scaling and altered taps.
- **36 offline links** passed, including all nine modules in isolation with their dependencies, the quickstart, combined recipes, eight individual excerpts and 17 pipeline programs. All **17 preprocessed passes** matched their expected declarations and display behavior. The isolated sky failed with an injected dependency as intended.
- **Nine constant cases** passed. [The probe](tools/probes.py) takes the shipped range table and the straight-line pack and unpack expressions, supplies constant inputs and makes each comparison control an array size. A wrong answer forces a negative size under [GLSL ES §§4.1.9 and 4.3.3](https://registry.khronos.org/OpenGL/specs/es/3.0/GLSL_ES_Specification_3.00.pdf). Substituting 1022 for 1023 in the encoder triggered the expected compiler error. This checks front-end constant evaluation. Texture operations and framebuffer conversion remain unexecuted.

No browser, graphics context, rendering, screenshots or benchmarks were used. No compiler or third-party code is included. See the [reuse boundaries](SOURCES.md#code-and-licenses).
