# Sources and reuse boundaries

The local references below use project names and project-relative paths. Line ranges identify the shader or host logic examined for this revision. Function and variable names help locate it if the source changes. Public references for the equations, sampling assumptions and API behavior appear beside the relevant [recipes](README.md).

| Project | Where to look | Observation and design decision |
| --- | --- | --- |
| ocean | `shaders/noise.glsl` 6–24, `shaders/derive.glsl` 15–28, `shaders/water.glsl` 65–115, `shaders/sky.glsl` 15–35, `shaders/bloom.glsl` 6–14, `shaders/grade.glsl` 29–40 | `noiseAt` wraps both corners. Slopes, foam history and the solar disk have separate roles. The bloom pass tests the filtered peak. The cookbook tests individual texels first to keep small highlights. |
| diorama | `src/sea.js` 80–88 and 156–183, `src/sky.js` 75–86, `src/post.js` 92–112 and 150–159 | A traveling height field uses finite differences, a shore map and a mirror texture. The host refreshes the mirror conditionally. Use analytic slopes and expose the reflection and shore distance as caller choices. |
| game | `src/graphics.js` 68–76 and 131–167 | Clear distance precedes haze. A per-channel shoulder keeps a linear region. Grain changes at discrete times. Keep the three controls separate and use a common RGB scale above the knee. |
| cosmos | `shaders/gas.frag` 4–17, `shaders/bloom.frag` 4–18, `shaders/finish.frag` 14–26, `renderer.js` 21–26, 89 and 136 | The plasma wraps seven cells and the grain uses two samples. The low-range path represents light up to 16 with a square root. The bloom tap decodes after sampling. Keep the ceiling of 16 and decode each integer texel before interpolation. |
| aurora-snow | `src/engine.js` 11 and 119–127, `src/land.js` 638–644, `src/sky.js` 218–236, `src/passes.js` 16–22 and 72–89 | The host checks two float extensions. The byte path squares samples with a range of 6.25. Ground mist thins with height and ice detail varies with view angle. Document target checks, integrate a height profile and fade steeply projected detail. |
| cloth-softbody | `src/finish.js` 16–22 and 33–49, `src/renderer.js` 139–145 and 397–406, `src/material.js` 318–325 | The material packs depth beside square-root light. Only the first of two 13-sample filters extracts. Keep extraction separate and store depth elsewhere when using a scale in alpha. |
| clouds-flythrough | `shaders/bloom.glsl` 10–21, `shaders/trace.glsl` 100–115 and 282–303, `shaders/film.glsl` 24–44 | `sampleLight` selects bright samples before combining taps. The volume weights radiance by remaining transmission. Extract per texel here and expose a composable fog step. |
| crystal-cave | `src/shaders.js` 44–49 and 358–368 | `emit` checks for non-finite input and writes fogged color with distance in alpha. The focus pass reads `raw.a`. Supply finite light to the codec and preserve the focus distance separately. |
| dusk-city | `src/shaders.js` 698–725 | Eight segments use local density, irradiance and sun visibility. Offer the per-segment recurrence and a closed form when the light is constant. |
| fire-smoke | `src/scene.js` 203–208, `src/volume.js` 73–87, 104 and 159–175 | Smoke weights scattered light by opacity and attenuates the background. Flame emission has a different attenuation factor. Model the smoke recurrence and keep grading glow independent of extinction. |
| fractal-canyon | `shaders/canyon.glsl` 287–299 and 314–332, `shaders/bloom.glsl` 3–22, `renderer.js` 26–40, 137–146 | `surfaceNormal` fades detail with projected spread. Reflected and eye rays receive separate haze. The byte path uses a range of 12 and a separate particle composite. Combine lighting in linear RGB before packing. |
| glass-caustics | `shaders/trace.frag` 390–405, `shaders/display.frag` 78–85 and 112–115 | Loss depends on path inside glass. An integer pixel key drives finishing grain. Pass the actual in-medium length to water and keep screen grain in integer coordinates. |
| ink-fluid | `js/fluid.js` 82–94, `js/paper.js` 171–190 | Wet and settled pigment give a density sum, while fibers track the paper. Distinguish accumulated optical thickness from distance and material detail from display grain. |
| painterly-25d | `js/post.js` 27–53 | Three paper scales displace sampling. The finish squares color and adds multiscale glow. Describe how averaging stored nonlinear values affects the reconstructed light. |
| particle-sculpture | `js/shaders.js` 420–444 | Near and wide halos enter with the particles before exposure. Add the single reduced glow in scene space. |
| planet-atmosphere | `shaders/orbit.frag` 46–80, `shaders/down.frag` 7–16, `shaders/finish.frag` 37–54 | Radial density integration handles cloud crossings. Six blur levels feed the grade and green modulates grain. Document the flat-sky limit and use a bounded midtone response. |

## Code and licenses

The seven original modules, fullscreen vertex shader and earlier checks come from **shader-cookbook** and its **shader-cookbook--r3** revision, informed by the **shader-cookbook--r2** review. Round 4 builds on that cookbook directly so the collection works on its own. The shared-scale codec, integer bloom, host planner and new checks were written for this round. The ranges, knee examples and error bound are design choices and derivations here. No shader source from the 16 visual projects, third-party implementations, textures, fonts or vendor bundles were imported.

- **cloth-softbody**, **fractal-canyon** and **ink-fluid** each have an [MIT](https://opensource.org/license/mit) notice in their own `LICENSE` file.
- **diorama** and **game** include Three.js under MIT in `vendor/LICENSE` and `vendor/three.LICENSE` respectively. The font notices in **diorama**, **game** and **cosmos** specify [SIL Open Font License 1.1](https://openfontlicense.org/open-font-license-official-text/). The assets and notices stay with those projects.
- No third-party runtime library is required. [glslang](https://github.com/KhronosGroup/glslang) is an optional external check tool. No compiler package or executable ships here.
- This cookbook is distributed under the [MIT License](LICENSE).

### Limited text comparison

For an additional check, I compared all 14 cookbook shader files in [glsl](glsl/) and [examples](examples/) with the 40 files in the table. I removed line comments and whitespace, skipped empty lines, then joined each consecutive group of three remaining lines within a file. Of 275 distinct cookbook groups at least 60 characters long, zero matched a project group exactly. This check can miss short passages, renamed variables and adaptations. It cannot establish authorship or determine licensing.
