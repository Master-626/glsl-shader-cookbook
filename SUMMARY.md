# GLSL ES 3.00 cookbook · Round 4

## Delivered

- [README.md](README.md) covers all seven techniques, their source-level costs and four ways to run the lagoon. [EXTENSION.md](EXTENSION.md) lists the new material and derives the rounding error bound.
- The [nine modules](glsl/) include the seven unchanged round 3 files plus [shared-scale light storage](glsl/shared_scale.glsl) and [integer bloom](glsl/integer_bloom.glsl). The [examples](examples/) support both new paths with either display encoder.
- [The builder](tools/pipeline.py) emits matching shaders and a host plan. [SOURCES.md](SOURCES.md) traces decisions to 40 files across all 16 projects and records reuse boundaries.

## Key conclusions

Both new paths keep bloom without floating-point color attachments. At 1920×1080 they reduce nominal offscreen color storage from **23.73 MiB to 11.87 MiB**. The **mixed** path keeps 4.5 lookups per full pixel at even dimensions. The **integer** path uses 8.5 and retains finer steps for dim glow. See the [budget](README.md#lagoon-budget) and [worked example](README.md#bloom-on-32-bit-targets). These are arithmetic results. GPU timing and visual impact remain unknown.

The new scene encoding clips each channel to [0,16] and reserves alpha for its scale. Keep depth and coverage separate. Use the float path for greater headroom or direct display for a single draw without glow.

## Verification

All **44 Python tests**, independent scalar checks, **36 offline shader links**, 17 preprocessed pass checks and nine packing cases passed. Both compiler negative controls failed as intended. The temporary [glslang](https://github.com/KhronosGroup/glslang) package and generated bundles were removed. [Verification details](EXTENSION.md#verification) explain the limits.

All earlier rounds and visual projects were read-only. No browser, graphics context, rendering, screenshots, servers or benchmarks were used.

## Recommended next actions

1. Generate a [pipeline plan](README.md#build-a-pipeline) for the target size. Check the scene's expected peak and whether any downstream pass needs alpha before selecting a storage mode.
2. In a separate graphics-enabled session, check framebuffer completeness, scale transitions, faint glow, odd-sized edges and automatic sRGB behavior. Measure GPU cost on the intended device.
3. Have the rights holder choose [distribution terms](SOURCES.md#code-and-licenses) before external redistribution. No license was assigned here.
