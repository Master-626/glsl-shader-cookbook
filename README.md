# GLSL ES 3.00 cookbook

Nine [GLSL modules](glsl/) cover noise, sky, water, fog, bloom, tone mapping and film grain for WebGL 2 and OpenGL ES 3.0. Start with [one pixel](#start-with-one-shader) or [build a lagoon pipeline](#build-a-pipeline). Round 4 adds [bloom without floating-point attachments](#bloom-on-32-bit-targets). See [what changed](EXTENSION.md) and [observations from all 16 projects](SOURCES.md).

## Start with one shader

**Distribution status** — No distribution license has been chosen for this collection. See [code and licenses](SOURCES.md#code-and-licenses) before redistributing it.

Each module has an include guard, `cb`-prefixed functions, no uniforms and no `main`. The host supplies coordinates, time, lighting, textures and render targets. When pasting manually, put `noise` before `film_grain` and both `bloom` and `shared_scale` before `integer_bloom`. All other modules stand alone. The [assembler](tools/assemble.py) supplies these dependencies automatically.

This complete fragment template imports `tone_mapping noise film_grain`. The host sets `uLight` to linear HDR RGB. Output is opaque, manually encoded sRGB with fixed grain. Pair with [fullscreen.vert](examples/fullscreen.vert).

<!-- recipe quickstart -->
```glsl
#version 300 es
precision highp float;
precision highp int;
// @use tone_mapping noise film_grain

uniform vec3 uLight;
out vec4 fragColor;
void main() {
    vec3 linear = cbToneMap(uLight, 1.0, 0.6);
    vec3 rgb = cbLinearToSrgb(linear);
    rgb = cbFilmGrain(rgb, uvec2(gl_FragCoord.xy), 0u, 2.0 / 255.0);
    fragColor = vec4(rgb, 1.0);
}
```

Replace `// @use` with the listed files in order, or pass the template to the assembler. **For shorter blocks below, move the import line to global scope after the precision header** and put the statements inside your fragment function. Include guards handle repeated requests across directives, including conditional imports. The output goes to standard output.

```sh
timeout 5s python3 -B tools/assemble.py examples/finish.frag > finish.frag
```

Keep `#version 300 es` first. GLSL ES 3.00 has no standard `#include`. Use `highp` for floats, integers and HDR samplers. See [GLSL ES §§3.4, 4.1, 4.5 and 8][glsl] and [WebGL 2][webgl].

## Build a pipeline

Choose one row for all passes. Lookup counts include the scene read at even dimensions. Storage below includes all offscreen color targets at 1920×1080, excluding padding and display memory. See [the arithmetic](#lagoon-budget).

| `--storage` | Scene S | Reduced A and B | Lookups per full pixel | Texel payload | Choose when |
| --- | --- | --- | ---: | ---: | --- |
| [float](#pass-setup) (default) | RGBA16F | RGBA16F | 4.5 | 23.73 MiB | You have renderable floating-point textures and want more headroom |
| [integer](#bloom-on-32-bit-targets) | RGB10_A2UI | RGB10_A2UI | 8.5 | 11.87 MiB | You want to retain faint glow on fixed-size integer targets |
| [mixed](#bloom-on-32-bit-targets) | RGB10_A2UI | RGB10_A2 | 4.5 | 11.87 MiB | You can trade faint glow for fewer texture lookups |
| [direct](#direct-display) | None | None | 0 | 0 | You want one draw without bloom |

The [pipeline builder](tools/pipeline.py) prints a host plan by default. Add `--out` with a **new** directory to write the plan, vertex shader and all expanded fragment shaders. This step needs Python 3.9+ and no graphics context.

```sh
timeout 5s python3 -B tools/pipeline.py 5 3 --storage integer
timeout 5s python3 -B tools/pipeline.py 1920 1080 --storage mixed --out lagoon-mixed
```

Use `pipeline.json` in draw order. It lists target dimensions, internal formats, min/mag filter, viewport, sampler assignments, uniform values or types and costs. Send the two-element arrays via `uniform2f`, supply seconds via `uniform1f` and frame via `uniform1ui`. Set each sampler with `uniform1i` to its indicated unit, even for unsigned textures. An added `--auto-srgb` selects [attachment encoding](#direct-display) for the display pass only. The builder describes the host work. It does not probe support or allocate resources. On resize, recompute sizes and viewports. All dimensions are runtime inputs.

## Choose a recipe

| Module | Texture lookups | Main work per call | First control to try |
| --- | ---: | --- | --- |
| [Noise](#noise) | 0 | 4 integer hashes per value, 4–24 per octave sum | Drop unresolved octaves |
| [Sky](#sky) | 0 | 1 dot and 1 scalar exponential, optional disk profile | Omit the disk in reflections |
| [Water](#water) | 0 | 1 sine and 1 cosine per wave, 1 normalization after summing, 3 exponentials for body color | Reduce the wave count |
| [Fog](#fog) | 0 | 1 exponential for uniform density, up to 3 for height fog | Use uniform fog over shallow height ranges |
| [Bloom](#bloom) | 4 down, 3 per axis, 1 up | 1 size query per stage, 4 highlight tests on reduction | Use one blur pair |
| [Shared scale](#bloom-on-32-bit-targets) | 0 to pack or unpack, 4 for bilinear | 3 range tests at most, 3 rounded codes per pack | Check the largest component against 16 |
| [Integer bloom](#bloom-on-32-bit-targets) | 4 down, 5 per integer axis, 4 up | Decode every tap, re-pack each integer output | Use mixed storage for filtered blur |
| [Tone mapping](#tone-mapping) | 0 | 2 scalar divisions above the knee, 1 three-channel power per transfer | Set exposure before the knee |
| [Film grain](#film-grain) | 0 | 2 hashes, 1 dot and a quadratic response | Lock the frame for a still pattern |

These counts follow the [module expressions](glsl/) on the stated source path. One filtered lookup counts once even when it combines several texels. Counts exclude physical memory traffic, overdraw, writes and compiler transformations. They give no GPU timings. See the [lagoon budget](#lagoon-budget) for combined costs.

**Color order** — Decode input colors once. Use linear RGB with sRGB primaries through sky, surface lighting, fog and bloom addition. Apply exposure, compress highlights, encode once, then add grain at final resolution. Keep normals, depth, masks and alpha out of color transfers. Supply finite inputs. An extreme value in a floating-point scene can spread through both blur axes.

## Noise

[noise.glsl](glsl/noise.glsl) provides `cbRandom(uvec2 cell, uint seed)`, `cbValue2(vec2 p, uvec2 period, uint seed)` and `cbFbm2(p, period, seed, int octaves, float gain)`. Use material coordinates for texture that should follow a moving surface.

Import `noise`. Supply `vec2 uv` spanning one tile.

<!-- recipe noise -->
```glsl
// @use noise
vec2 cells = uv * vec2(8.0, 4.0);
float field = cbFbm2(cells, uvec2(8u, 4u), 17u, 4, 0.5);
float wisps = smoothstep(0.48, 0.72, field);
```

The mixer uses five unsigned multiplies, two adds, four shifts and four XORs. It converts the upper 23 bits to a sample in `[0,1)`. Value noise eases each fractional coordinate with a cubic and interpolates four corner values. The octave sum doubles frequency, changes the seed and multiplies amplitude by `gain`. Dividing by total weight keeps the result in `[0,1]`. Gain clamps to 0–1, octaves to 1–6. Zero requested octaves still costs four hashes. The example costs 16. See [value noise](https://thebookofshaders.com/11/) and [octave sums](https://thebookofshaders.com/13/).

**Choose the wrap rule.** Use a power of two per axis in cells or `0u` for no explicit repetition. As in **ocean**, both neighbors wrap. At x = −0.25 and 7.75 with period 8, both pairs are (7, 0). With period zero, subtracting `1u` yields all 32 bits set. Doubling period with frequency keeps the tile fixed. Keep coordinates local enough to retain fractional precision and keep the finest lattice index within signed 32-bit range.

**cosmos** uses seven cells around one plasma revolution. A mask would send `1 & 6` to 0. For that layout, use a separate wrap rule on both x corners, such as `mod(i, 7.0)` and `mod(i + 1.0, 7.0)` with `i = floor(x)` in floating point. Passing 7 to this module breaks the tile. Integer `%` with negative operands is undefined in [GLSL ES §§4.1.3, 5.9 and 8.3][glsl]. For minification, see [the foam filter](#moving-foam).

## Sky

[sky.glsl](glsl/sky.glsl) builds an artistic Y-up sky in linear HDR. Import `sky`. Supply a spatially varying unit `vec3 ray` from the eye, a unit `vec3 sun` toward the light and linear `vec3` colors `horizon`, `zenith`, `halo` and `sunLight`. Evaluate this in uniform fragment control flow.

<!-- recipe sky -->
```glsl
// @use sky
float pixel = max(length(dFdx(ray)), length(dFdy(ray)));
vec3 air = cbSky(ray, sun, horizon, zenith, halo);
vec3 sky = air + sunLight * cbSunDisk(ray, sun, 0.02, 0.5 * pixel);
```

`cbSky` blends by `h(2−h)` for clamped ray height `h`. The base gradient holds the horizon color below y = 0. A forward exponential glow uses the angle-dependent dot product. Set `halo` to zero for a plain gradient. Reuse the disk-free sky for distant airlight or a water reflection. **planet-atmosphere** integrates through a curved shell with varying densities. This gradient has no such scattering or shadow model.

**Shrinking the sun.** `cbSunDisk` uses the distance between unit vectors. Convert an angular radius `a` in radians to chord length `2 sin(a/2)`. At a positive half-pixel width `e` (floored to `1e-6`), resolved disks use a reversed cubic ramp from `radius − e` to `radius + e`. For smaller disks, hold the profile radius at `e` and scale intensity by `(radius/e)²`. Nonpositive radii return zero. This approximates coverage and makes the limit continuous. At `e = 0.001`, radii 0, 0.000001, 0.0005 and 0.001 give center masks 0, 0.000001, 0.25 and 1.

The positive-radius path costs a length, an edge floor and a smoothstep plus a min, max, division and two multiplies for the small-disk rule. The caller's pixel estimate adds two derivatives, two lengths and a max. Evaluate derivatives **before** a sky or shore branch. Derivatives in non-uniform control flow are undefined. See [GLSL ES §§8.3, 8.5 and 8.9][glsl].

## Water

[water.glsl](glsl/water.glsl) stands alone. **This block imports `water sky`** for a procedural reflection. Provide world position `vec2 xz`, time `float seconds`, a unit `vec3 V` from surface to eye, the sky inputs above except `ray` and `sunLight`, linear `vec3 bed`, `deep` and `foamColor`, float distances `submergedLength` and `shoreDistance`, and a float `breakup` in `[0,1]`.

<!-- recipe water -->
```glsl
// @use water sky
vec3 wave = cbWave(xz, vec2(0.5, 1.2), 0.08, 1.4 * seconds);
wave += cbWave(xz, vec2(-2.0, 0.7), 0.03, 2.1 * seconds);
vec3 N = cbWaterNormal(wave.yz);
vec3 mirror = cbSky(reflect(-V, N), sun, horizon, zenith, halo);
vec3 body = cbWaterBody(bed, deep, vec3(0.75, 0.28, 0.17), submergedLength);
vec3 sea = mix(body, mirror, cbReflectance(dot(N, V), 0.02));
sea = mix(sea, foamColor, cbShoreFoam(shoreDistance, 0.8, breakup));
```

- **Shape.** For wavelength `L`, use `k = normalize(direction) * (6.2831853 / L)` in radians per world unit. A wave of amplitude `A` and phase in radians has height `A sin(dot(xz,k) − phase)` and gradient `A k cos(dot(xz,k) − phase)`. Sum triples before normalizing `(−dh/dx, 1, −dh/dz)` once. The lagoon shades a flat plane. A sufficiently sampled mesh can use `wave.x` for displacement. See [analytic water normals](https://developer.nvidia.com/gpugems/gpugems/part-i-natural-effects/chapter-1-effective-water-simulation-physical-models).
- **Reflection.** `cbReflectance` blends from `f0` at normal incidence to 1 at grazing incidence with `(1 − clamp(dot(N,V),0,1))⁵`, three multiplies for the power. The [air–water table](https://google.github.io/filament/main/filament.html) suggests 0.02 from above. **diorama** pays separately for a shore lookup, a mirror lookup and rendering the mirror. **fractal-canyon** traces a second ray. For that approach, fog the reflected hit on its way to the water, mix reflection and body, then fog the eye segment once.
- **Extinction.** `cbWaterBody` uses RGB transmission `T = exp(−extinction × submergedLength)` and returns `T × bed + (1−T) × deep`. Higher red extinction removes red sooner. Count only the path inside water, as **glass-caustics** does inside glass. Supply a flat tint to skip three exponentials. The lagoon uses a thickness estimate and has no refraction or underwater camera.
- **Foam.** `cbShoreFoam` narrows a band using `breakup`. Pass nonnegative water-side distance and width in matching units. Width ≤ 0 disables it. Exclude land separately since a negative distance clamps to the shore. The mask costs a mix and a smoothstep plus range checks. Budget the noise or map that feeds it separately.

### Moving foam

In [lagoon.frag](examples/lagoon.frag), `footprint = distanceToSea × pixel / (−ray.y)` estimates projected world units per pixel, widening at grazing angles. It also fades the short wave. `foamField` multiplies this footprint by 3, 6 and 12 cells per world unit. Each octave fades with `1 − smoothstep(0.25, 0.5, cellsPerPixel)`. The loop stops before sampling at 0.5. This is a [sampling heuristic](https://www.pbr-book.org/4ed/Sampling_and_Reconstruction/Sampling_Theory). The scalar footprint ignores anisotropy and the subsequent nonlinear foam mask can still alias.

Use fixed weights `(1, 0.5, 0.25)`. Subtract 0.5 from each sample, apply its fade, divide the weighted sum by **1.75** and add 0.5. This leaves surviving amplitudes unchanged. With no detail left, the field returns 0.5. Foam can still form a smooth band.

| World units per pixel | Fade at 3, 6, 12 cells per unit | Hashes inside shore branch |
| ---: | --- | ---: |
| 0.02 | 1, 1, 1 | 12 |
| 0.05 | 1, 0.896, 0 | 8 |
| 0.086154 | 0.99664, 0, 0 | 4 |
| 0.17 | 0, 0, 0 | 0 |

The third row comes from [a forward-difference check](tools/reference.py) at 1280×720. Pixel centers (497.5, 298.5) and (497.5, 299.5) land 0.484 and 0.500 units from the example shore. Their z step of 0.08446 alone advances the fine octaves 0.507 and 1.014 cells. Both drop out under this rule. Visible shimmer reduction is a hypothesis. Actual derivative estimates can vary by implementation.

## Fog

[fog.glsl](glsl/fog.glsl) returns **transmission** `T`. Clear air has `T = 1`. Import `fog` and supply world-space `vec3 eye` and `hit`, linear `vec3 surface` and `airlight`. Extinction has units of inverse world distance.

<!-- recipe fog -->
```glsl
// @use fog
float d = length(hit - eye);
float t = cbFogT(max(0.0, d - 3.0), 0.015);
vec3 hazy = cbFog(surface, airlight, t);
```

Following **game**, a clear interval precedes the haze. Uniform transmission is `exp(−extinction × distance)`. At one inverse-extinction distance about 37% of the surface remains. `cbFog` mixes in `airlight` with the complementary weight. Reconstruct the surface position before using depth-buffer data. **crystal-cave** stores distance in alpha for later focus. Preserve host-owned alpha until the last consumer. **ink-fluid** already sums pigment densities in the exponent, so multiplying that quantity by camera range would count a different path. See [optical thickness and transmittance][trans].

**Height fog** — With `fog` imported and `d` defined above, replace only the uniform `t` line. Supply `float baseHeight` in world units. The last two arguments are base extinction and vertical falloff, both in inverse world units. This version uses the full eye-to-hit distance.

<!-- recipe height -->
```glsl
// @use fog
float t = cbHeightFogT(d, vec2(eye.y, hit.y) - baseHeight, 0.015, 0.25);
```

Density is constant below the base and decays above it as `exp(−falloff × height)`. When a straight ray crosses the base, the fraction of its length above the base equals the fraction of vertical span above it. Multiply the density at the lower end of the upper segment by `(1−exp(−s))/s`, with `s` equal to falloff times that upper span. Average the two segments by their path fractions. For `s < 0.01`, `1−s/2+s²/6` avoids cancellation and gives 1 for a horizontal ray. Zero falloff recovers uniform fog. To add a clear interval, also move the starting height to the end of that interval.

**Changing illumination** — Import `fog`. Supply float segment lengths `nearLength`, `farLength` and linear `vec3 nearAir`, `farAir`, `surface`. Give `cbFogStep` the segment's color **before** opacity weighting.

<!-- recipe layers -->
```glsl
// @use fog
vec4 state = vec4(0.0, 0.0, 0.0, 1.0);
cbFogStep(state, nearAir, cbFogT(nearLength, 0.03));
cbFogStep(state, farAir,  cbFogT(farLength,  0.01));
vec3 result = state.rgb + state.a * surface;
```

As in **dusk-city**, **clouds-flythrough** and the smoke in **fire-smoke**, add light with weight `incoming T × (1 − segment T)`, then multiply the transmissions. Each step costs arithmetic plus any density and lighting evaluations. With red near light at T = 0.5, blue far light at T = 0.25 and a green surface, the result is (0.5, 0.125, 0.375). Reversing the layers gives (0.125, 0.125, 0.75). Both leave T = 0.125. Testing transmission alone misses the ordering error.

## Bloom

[bloom.glsl](glsl/bloom.glsl) provides a single half-resolution halo. In the default float mode, [extract](examples/extract.frag) and [blur](examples/blur.frag) use only `bloom`. [Finish](examples/finish.frag) also uses `tone_mapping` and, for manual encoding, `noise film_grain`.

1. **Select before averaging.** `cbBloomExtract` computes peak-channel excess and scales RGB together. With threshold `b`, set `x = peak − b` and clamp knee `k` to `[0,b]` for positive `b`. Excess is `max(x,0)` except inside `abs(x) < k`, where it becomes `k(0.5 + 0.5x/k)²`. Zero knee gives a hard threshold. `cbBloomDown` applies this to four individual texels. With threshold 1 and zero knee, a single peak of 3 among three black samples yields 0.5. Averaging first would give a peak of 0.75 and lose the highlight.
2. **Blur along each axis.** `cbBloomBlur` uses three filtered reads. At 1.2 texels, ideal linear sampling gives 80% of neighbor 1 and 20% of neighbor 2. Multiplying by 5 yields 4 and 1. Combine both sides with center weight 6 and divide by 16 for `[1,4,6,4,1]/16`. A constant field survives both passes. This relies on texel-center UVs, identical source and destination dimensions, a unit axis and linear filtering.
3. **Recombine in HDR.** `cbBloomSample` takes a full-resolution pixel center and the reduced texture. Add `0.16 × glow` to the scene before exposure, as in the ordering of **particle-sculpture**. A black scene plus glow 2 gives 0.32. This adds light. For a broader halo repeat the blur pair, keeping extraction separate. The threshold 1 and knee 0.25 are scene-linear. For an exposure-relative cutoff divide both by positive exposure.

**Check the texture encoding.** The low-range paths in **aurora-snow** and **cloth-softbody** scale and square samples to decode light. **painterly-25d** also squares color for an approximate linear blend. With a square-root encoding, averaging encoded 0 and 1 then squaring gives 0.25. The correct linear mean is 0.5. Decode individual texels before combining or convert to a linear intermediate first. A custom decode after the paired blur lookups cannot undo interpolation. See [HDR bloom](https://learnopengl.com/Advanced-Lighting/Bloom) and [ES §3.8 texture filtering][es].

### Bloom on 32-bit targets

[shared_scale.glsl](glsl/shared_scale.glsl) encodes three finite linear channels and a range index in `RGB10_A2UI`. This design uses all four channels. Keep depth or coverage elsewhere. Import `shared_scale` and supply linear `vec3 surface` to try the conversion locally.

<!-- recipe scale -->
```glsl
// @use shared_scale
uvec4 codes = cbPackLight(surface);
vec3 restored = cbUnpackLight(codes);
```

**Choose a scale.** Clamp each channel to [0,16]. Choose the smallest range `R` containing the peak. Each stored channel is `floor(c × 1023 / R + 0.5)`. Decode with `code × R / 1023`. A black pixel has codes (0,0,0,0). No division by the peak is needed. Only pass `cbUnpackLight` a packed result or a texel whose alpha is in 0–3.

| Alpha index | Peak after clamping | R | Step (R / 1023) | Maximum rounding error per channel |
| ---: | --- | ---: | ---: | ---: |
| 0 | 0 through 0.25 | 0.25 | 0.0002444 | 0.0001222 |
| 1 | Above 0.25 through 1 | 1 | 0.0009775 | 0.0004888 |
| 2 | Above 1 through 4 | 4 | 0.0039101 | 0.0019550 |
| 3 | Above 4 through 16 | 16 | 0.0156403 | 0.0078201 |

The table assumes exact arithmetic with one rounding to nearest. Across all ranges the error is at most `16 / 2046` per store. See the [five-draw error bound](EXTENSION.md#how-the-rounding-error-accumulates). Clipping is extra. In this [lagoon](examples/lagoon.frag), red sky is bounded by `0.94 + 1.8 + 9 = 11.74` and the water mixes less intense colors. Another scene may need the float path. Changing exposure at the finish cannot recover clipped light.

The shared scale preserves equal RGB values but can sacrifice detail in one channel. A green value of 0.005 becomes code 20 beside black and code 0 beside red 16. A scale change can also move the dim channels by a step. Visible banding or flicker is a possibility, untested here.

**Use the right filter.** Averaging codes from different scales changes the result. Two red values 0.25 and 4 both have code 1023, with indices 0 and 2. Their decoded mean is 2.125. Averaging the codes and indices first gives index 1 and decodes to 1.

- In **both modes**, write `cbPackLight(rgb)` to S once after shading. [cbBloomDownUint](glsl/integer_bloom.glsl) fetches and unpacks four texels, extracts each highlight, then takes their mean in linear light. The finish pass reads and unpacks the original scene once.
- In **integer** mode, store each reduced result with `cbPackLight`. Pass a zero-based destination `ivec2` and integer unit axis to `cbBloomBlurUint`. It weights five decoded samples by the same binomial kernel. For reconstruction call `cbBilinearLight(uBlurred, 0.5 * gl_FragCoord.xy)`. This function takes **source texel units**, subtracts 0.5 to locate the lower neighbor, decodes four taps and interpolates twice along x and once along y. Each unpack converts three integers and scales them together.
- In **mixed** mode, write `glow / 16` to normalized A. The ideal extracted peak is at most 15 with this threshold. Keep the common scale through both [paired blur passes](glsl/bloom.glsl) and `cbBloomSample`. Restore the scale **once** before applying the 0.16 gain. Linear interpolation commutes with multiplication by a common constant. Each write to A or B still quantizes the result.

**Check a faint glow.** A constant gray scene at 0.8 stores code 818 in range 1. It decodes to 0.799609 and gives `(0.799609 − 0.75)² ≈ 0.002461` inside the soft knee. The integer reduction stores code 10 in range 0.25, or 0.002444 decoded. A normalized reduction at scale 16 rounds to zero in a nearest-rounding model. Both constant fields then survive the blur pair. These values precede the bloom gain. [The scalar tests](tools/test_storage.py) reproduce this case. [ES §§2.1.6 and 4.1.9][es] leave conversion and dithering details to the implementation. The mixed numbers assume nearest conversion, disabled dithering and ideal interpolation.

### Pass setup

**Match all four shaders to the chosen row in [Build a pipeline](#build-a-pipeline).** With individual `assemble.py` calls use the same `--storage` on each. For manual assembly, define `CB_INTEGER_SCENE` for mixed and integer modes and additionally `CB_INTEGER_BLOOM` for integer mode. Put defines after the precision header. Leave both undefined for float and direct modes.

| Internal format | Fragment output into target | Reading sampler | Min and mag | WebGL 2 clear for color buffer 0 |
| --- | --- | --- | --- | --- |
| `RGBA16F` | `vec4` | `highp sampler2D` | LINEAR | `clearBufferfv` |
| `RGB10_A2UI` | `uvec4` | `highp usampler2D` | NEAREST | `clearBufferuiv` |
| `RGB10_A2` | `vec4` | `highp sampler2D` | LINEAR | `clearBufferfv` |

1. **Choose formats.** The two ten-bit formats are color-renderable in ES 3.0. Only the normalized one supports linear filtering. See [ES table 3.13 and §3.8.13][es] and [WebGL 2 sampler and output rules][webgl]. For the **float** path in WebGL 2 request [EXT_color_buffer_float](https://registry.khronos.org/webgl/extensions/EXT_color_buffer_float/), then [EXT_color_buffer_half_float](https://registry.khronos.org/webgl/extensions/EXT_color_buffer_half_float/) if needed. Both expose renderable `RGBA16F`. Native ES 3.0 needs suitable renderability support such as [GL_EXT_color_buffer_float](https://registry.khronos.org/OpenGL/extensions/EXT/EXT_color_buffer_float.txt).
2. **Allocate.** Use three distinct single-sample textures. Set S to positive integer `W × H` and A and B to `ceil(W/2) × ceil(H/2)`. Allocate one level via `texStorage2D(TEXTURE_2D, 1, internalFormat, width, height)`, set both filters from the table, use `CLAMP_TO_EDGE` and check any sampler object overrides. Attach each at level 0 to its own framebuffer. Check `FRAMEBUFFER_COMPLETE` after allocation and recreate immutable textures on resize. If a configuration fails, try another complete set or [direct display](#direct-display).
3. **Set state.** Use the full color mask including alpha. Disable depth testing, blending, scissoring, culling and dithering for the offscreen passes. Restore host state afterward. A full overwrite needs no clear. If clearing an unsigned attachment, use `clearBufferuiv(COLOR, 0, new Uint32Array(4))`. See [WebGL 2 clear operations][webgl]. Keep each destination separate from its sampled inputs to avoid [framebuffer feedback, ES §4.4.3][es].
4. **Draw.** Pair each expanded fragment with [fullscreen.vert](examples/fullscreen.vert). Set the viewport at (0,0) to match the destination, bind [uniforms and texture units](#build-a-pipeline) per draw and call `drawArrays(TRIANGLES, 0, 3)`. Use separate units for `uScene` and `uBlurred`, especially in mixed mode where their sampler types differ. See [ES §§2.12.6–7][es].

| Draw | Inputs | Output | Float or mixed lookups | Integer lookups |
| --- | --- | --- | ---: | ---: |
| [Scene](examples/lagoon.frag) | `uSize = (W,H)`, `uSeconds` | S | 0 | 0 |
| [Extract](examples/extract.frag) | `uScene = S` | A | 4 | 4 |
| [Horizontal](examples/blur.frag) | `uSource = A`, `uAxis = (1,0)` | B | 3 | 5 |
| [Vertical](examples/blur.frag) | `uSource = B`, `uAxis = (0,1)` | A | 3 | 5 |
| [Finish](examples/finish.frag) | `uScene = S`, `uBlurred = A`, `uFrame` for manual encoding | Full-size SDR | 2 | 5 |

**Odd dimensions.** Duplicate the last source row or column in the 2×2 reduction. Divide full pixel centers by **twice the reduced dimensions** during reconstruction. For 5×3 → 3×2, reduced pixel (2,1) fetches (4,2) four times. Full center (4.5,2.5) maps to (0.75,0.625) in the padded 6×4 extent. At 1×1 all taps clamp to the sole texel, including reconstruction at (0.25,0.25).

The integer path uses the same phase in texel space. At the first full center, `0.5 × 0.5 − 0.5 = −0.25`. Its neighbors are −1 and 0, both clamped to 0. Compute the neighbors **before** clamping. Truncating toward zero or clamping the base before adding one leaks the next texel into this edge. [ES §2.12.9.2][es] specifies that `texelFetch` bypasses wrap modes.

### Direct display

For a host without HDR targets or a scene that needs no bloom, assemble the one-draw variant. The flag defines `CB_DIRECT_SDR` after the precision header. Set `uSize`, `uSeconds` and `uFrame` and draw the lagoon straight to a full-size target accepting encoded RGB. Both sky and water return linear values to the same output stage. Skip extract, blur and finish. This path needs no sampler, S, A or B.

```sh
timeout 5s python3 -B tools/assemble.py --direct-sdr examples/lagoon.frag > direct.frag
```

**Who encodes the result?** Manual display variants apply tone mapping, sRGB conversion and grain. If the destination automatically encodes sRGB, add `--auto-srgb` to the direct command or to the `finish.frag` assembly command for the five-draw pipeline. This defines `CB_AUTO_SRGB`, outputs tone-mapped linear RGB and omits encoded-space grain and `uFrame`. The flag selects shader behavior only. Check the actual framebuffer encoding and conversion state on the host. See [ES §4.1.8][es]. Leave the HDR scene and both blur passes linear.

### Lagoon budget

The paths below follow [sceneLinear](examples/lagoon.frag) before display processing. A three-component exponential counts as three scalar exponentials.

| Scene path | Exponentials | Other selected work |
| --- | ---: | --- |
| Sky | 1 | 1 sky, 1 solar mask |
| Water away from shore | 8 | 2 skies, 2 sine/cosine pairs, 1 normal, 1 reflection |
| Water with shore distance < 1.4 | 8 | Same water work plus 0, 4, 8 or 12 hashes, loop and fade arithmetic and the foam mask |

Both paths compute ray derivatives. Water spends 2 exponentials on view and mirror skies, 3 on body transmission and 3 on height fog. Here the heights and falloff are constants, so a compiler might fold some terms. A zero detail weight still leaves the second wave call in the source. A skipped octave reduces the source count. GPU savings are unknown.

Let `N = W × H` and `M = ceil(W/2) × ceil(H/2)`. Each five-draw route makes `3M + N` size queries. The two filtered routes read `(4+3+3)M + (1+1)N` samples. The integer route reads `(4+5+5)M + (1+4)N`. An extra blur pair costs `2M` queries and either `6M` filtered reads or `10M` integer reads.

| Mode | Lookups | Calls to pack / unpack | S + A + B bytes |
| --- | ---: | ---: | ---: |
| float | 10M + 2N | 0 / 0 | 8N + 16M |
| mixed | 10M + 2N | N / (4M + N) | 4N + 8M |
| integer | 14M + 5N | (N + 3M) / (14M + 5N) | 4N + 8M |

| Size | M | Float or mixed lookups | Integer lookups | Float bytes | Mixed or integer bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1920×1080 | 518,400 | 9,331,200 | 17,625,600 | 24,883,200 | 12,441,600 |
| 5×3 | 6 | 90 | 159 | 216 | 108 |
| 1×1 | 1 | 12 | 19 | 24 | 12 |

At even dimensions bloom adds **3.5** filtered-path or **7.5** integer-path lookups per full pixel over a one-read display pass. The direct path has zero lookups, so switching from it adds all **4.5** or **8.5**. Manual display also pays for tone mapping, encoding and two grain hashes. The byte counts use nominal format sizes from [ES table 3.13][es]. Driver allocations, bandwidth and frame times remain unknown.

## Tone mapping

[tone_mapping.glsl](glsl/tone_mapping.glsl) separates exposure and highlight compression from [sRGB conversion](https://www.w3.org/TR/css-color-4/#color-conversion-code). `cbToneMap(hdr, exposure, knee)` clamps negative input to zero and multiplies by nonnegative exposure. Pass `exp2(stops)` for a stop adjustment. Start at exposure 1 and knee 0.6. See [HDR exposure](https://learnopengl.com/Advanced-Lighting/HDR).

At exposed peak `p` up to knee `k`, the color passes through. Above it, let `x = p − k` and `r = 1 − k`. The output peak is `k + r × x / (r + x)`. It joins with unit slope and approaches 1. Scaling all three channels by the same ratio preserves linear RGB ratios. A saturated light can remain saturated even at high exposure. The knee clamps to 0–0.99 and black bypasses division. **game** applies a shoulder per channel. Here the brightest channel sets the scale for all three.

| Stage at exposure 1 and knee 0.6 | Neutral | Saturated |
| --- | --- | --- |
| Linear scene plus bloom | (1, 1, 1) | (2, 0.5, 0) |
| Display-linear RGB | (0.8, 0.8, 0.8) | (0.91111, 0.22778, 0) |
| Manually encoded, before grain | (0.90633, 0.90633, 0.90633) | (0.95986, 0.51457, 0) |

`cbSrgbToLinear` decodes input colors and `cbLinearToSrgb` encodes display-linear output. Both clamp to `[0,1]`. Never decode linear HDR values with this SDR helper. Omit any conversion the texture or target already performs. See [direct display](#direct-display) for both display modes.

## Film grain

[film_grain.glsl](glsl/film_grain.glsl) supplies `cbGrain(uvec2 pixel, uint frame)` and `cbFilmGrain`. Import `noise film_grain`. Supply encoded `vec3 encoded` after resizing and temporal accumulation, and `uint frame`.

<!-- recipe grain -->
```glsl
// @use noise film_grain
vec3 finalRGB = cbFilmGrain(encoded, uvec2(gl_FragCoord.xy), frame, 2.0 / 255.0);
```

The hash keys are `2f` and `2f + 1` (14 and 15 at frame 7). Subtracting the samples gives signed grain in `(−1,1)`. Under an independent uniform model, the overlap of two unit intervals shifted by `t` is `1−abs(t)` for `abs(t) < 1`, giving a triangular density. Independence is an assumption for a deterministic mixer. A fixed frame locks grain to the screen. Stepping the frame 24 times per second follows the cadence in **game**.

The peak parameter bounds the shared offset in normalized display units. The response `4m(1−m)` uses `m = 0.25R + 0.5G + 0.25B` in encoded space. As in **planet-atmosphere**, brightness modulates grain. Here neutral black, midgray and white give responses 0, 1 and 0. The saturated example above has `m ≈ 0.49725`, so grain can change it by nearly 2/255. Clamping its zero blue channel discards negative changes and can bias the mean. Use material coordinates and [noise](#noise) for paper fibers that should move with a surface.

## Check without rendering

Run from the cookbook root with Python 3.9 or newer and assertions enabled.

```sh
timeout 10s python3 -B tools/check.py
timeout 25s python3 -B tools/check.py --require-compiler
```

- [Source checks](tools/contracts.py) inspect selected expressions and pass connections. [Mutation tests](tools/test_contracts.py) change one expression at a time in memory. [Scalar checks](tools/reference.py) and [storage tests](tools/test_storage.py) cover the math, target sizes, bindings, filtering and pass order. These run with the Python standard library alone.
- With [glslang](https://github.com/KhronosGroup/glslang) on `PATH`, [check.py](tools/check.py) links 17 pipeline variants, nine isolated imports, the quickstart, the combined recipes and eight separate excerpts. It compares preprocessed passes to host plans and checks [constant expressions](tools/probes.py) from the pack and unpack functions. Negative controls break the scale and inject an undeclared dependency. Strict mode requires the compiler. Temporary files stay inside the cookbook and are removed.
- The expression checks cover selected operations. Equivalent refactors may require matcher updates. The [verification notes](EXTENSION.md#verification) describe what compiler constant folding can establish. Runtime appearance, driver precision, actual framebuffer state and performance remain unverified.

[glsl]: https://registry.khronos.org/OpenGL/specs/es/3.0/GLSL_ES_Specification_3.00.pdf
[es]: https://registry.khronos.org/OpenGL/specs/es/3.0/es_spec_3.0.pdf
[webgl]: https://registry.khronos.org/webgl/specs/2.0.0/
[trans]: https://www.pbr-book.org/4ed/Volume_Scattering/Transmittance
