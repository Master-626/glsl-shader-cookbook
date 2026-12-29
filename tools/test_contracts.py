"""No-compiler regression tests. Every mutation starts from a clean source map."""

import unittest

from assemble import assemble
from contracts import Body, TOKEN, check_sources, read_sources, uncomment


class ShaderContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = read_sources()

    def reject(self, filename, old, new, reason):
        # Match tokens, preserving unrelated lines (especially #ifdefs).
        src = self.sources.copy()
        code = uncomment(src[filename])
        spans = list(TOKEN.finditer(code))
        values = [m.group() for m in spans]
        before = TOKEN.findall(old)
        matches = [i for i in range(len(values)) if values[i:i + len(before)] == before]
        self.assertEqual(len(matches), 1, f"ambiguous mutation in {filename}")
        i, = matches
        src[filename] = code[:spans[i].start()] + new + code[spans[i + len(before) - 1].end():]
        with self.assertRaisesRegex(AssertionError, reason):
            check_sources(src)

    def test_shipped(self):
        check_sources(self.sources)

    # The five compiling faults from the second review.
    def test_blur_gain(self):
        self.reject("bloom.glsl", "/ 16.0;", "/ 8.0;", "cbBloomBlur constant gain")

    def test_second_corner(self):
        self.reject("noise.glsl", "(a + 1u) & mask", "(a + 1u)", "cbValue2.*uvec2 b")

    def test_reused_grain_key(self):
        self.reject("film_grain.glsl", "key + 1u", "key", "cbGrain.*cbRandom")

    def test_lost_transmission(self):
        self.reject("fog.glsl", "state.a *= t;", "state.a *= 1.0;", r"(?s)cbFogStep.*state.a \*= t")

    def test_disconnected_glow(self):
        self.reject("finish.frag", "hdr += 0.16", "hdr += 0.0", "finish bloom gain")

    def test_wrong_blur_radius(self):
        self.reject("bloom.glsl", "1.2 * axis", "1.5 * axis", "cbBloomBlur taps")

    def test_padded_extent(self):
        self.reject("bloom.glsl", "extent = 2.0", "extent = 1.0", "cbBloomSample padded extent")

    def test_unmasked_axis(self):
        self.reject("noise.glsl", "period *= 2u", "period *= 1u", "cbFbm2.*period")

    def test_subpixel_disk(self):
        self.reject("sky.glsl", "scale * scale *", "scale *", "cbSunDisk.*scale")

    def test_unfiltered_foam(self):
        self.reject("lagoon.frag", "3.0 * footprint", "0.0", "sceneLinear.*foamField")

    def test_foam_reference_camera(self):
        self.reject("lagoon.frag", "screen.y - 0.16", "screen.y - 0.10", "sceneLinear.*ray")

    def test_attenuation_direction(self):
        self.reject("water.glsl", "mix(deep, bed, t)", "mix(bed, deep, t)", "cbWaterBody.*mix")

    def test_transfer_threshold(self):
        self.reject("tone_mapping.glsl", "0.0031308", "0.04045", "cbLinearToSrgb.*mix")

    def test_extra_pass_read(self):
        self.reject("bloom.glsl", "return 0.25 * sum;",
                    "return 0.25 * sum + texelFetch(source, a, 0).rgb;", "cbBloomDown texture calls")

    def test_display_order(self):
        self.reject("finish.frag", "rgb = cbLinearToSrgb(rgb);", "", "main expected once")

    def test_scale_index(self):
        self.reject("shared_scale.glsl", "CB_LIGHT_RANGES[stored.a]",
                    "CB_LIGHT_RANGES[0]", "cbUnpackLight")

    def test_extraction_uses_all_channels(self):
        self.reject("bloom.glsl", "max(light.g, light.b)", "max(light.g, light.r)", "cbBloomExtract")

    def test_clamp_each_fetch(self):
        self.reject("shared_scale.glsl", "clamp(pixel, ivec2(0), last)", "pixel", "cbFetchLight")

    def test_negative_first_neighbor(self):
        self.reject("shared_scale.glsl", "ivec2(floor(p))", "ivec2(p)", "cbBilinearLight")

    def test_missing_half_texel(self):
        self.reject("shared_scale.glsl", "center - 0.5", "center", "cbBilinearLight")

    def test_integer_extract_corner(self):
        self.reject("integer_bloom.glsl", "cbBloomExtract(c, threshold, knee)",
                    "cbBloomExtract(b, threshold, knee)", "cbBloomDownUint")

    def test_integer_blur_weights(self):
        self.reject("integer_bloom.glsl", "4.0 * inner", "3.0 * inner", "cbBloomBlurUint taps")

    def test_mixed_glow_scale(self):
        self.reject("finish.frag", "glow *= CB_LIGHT_RANGES.w;", "", "main expected once")

    def test_integer_finish_center(self):
        self.reject("finish.frag", "0.5 * center", "center", "main expected once")

    def test_scoped_counts_and_comments(self):
        body = Body("""
            /* void helper() { texture(x, y); } */
            void helper() { if (lit) { /* } */ textureLod (s, p, 0.); } // }
                            return; }
            void other() { textureLod(s, q, 0.); }""", "helper")
        body.lookups(textureLod=1)
        body.expect("return;")


class Imports(unittest.TestCase):
    def test_integer_bloom_dependencies(self):
        for directive in ("integer_bloom", "integer_bloom bloom shared_scale",
                          "shared_scale integer_bloom bloom integer_bloom"):
            code = assemble("// @use " + directive)
            for name in ("shared_scale", "bloom", "integer_bloom"):
                self.assertEqual(code.count(f"// {name}.glsl"), 1)
            self.assertLess(code.index("vec3 cbFetchLight"), code.index("vec3 cbBloomDownUint"))
            self.assertLess(code.index("vec3 cbBloomExtract"), code.index("vec3 cbBloomDownUint"))

    def test_noise_before_grain(self):
        for modules in ("film_grain", "film_grain noise", "noise film_grain",
                        "film_grain film_grain noise"):
            with self.subTest(modules=modules):
                code = assemble("// @use " + modules)
                self.assertEqual(code.count("// noise.glsl"), 1)
                self.assertEqual(code.count("// film_grain.glsl"), 1)
                self.assertLess(code.index("float cbRandom"), code.index("float cbGrain"))

    def test_disabled_import(self):
        code = assemble("#if 0\n// @use noise\n#endif\n// @use film_grain")
        self.assertEqual(code.count("float cbRandom"), 2)

    def test_invalid_requests(self):
        for names, reason in [("", "empty"), ("missing", "unknown"), ("../noise", "invalid")]:
            with self.assertRaisesRegex(ValueError, reason):
                assemble("// @use " + names)

    def test_invalid_variants(self):
        src = read_sources()
        with self.assertRaisesRegex(ValueError, "lagoon"):
            assemble(src["finish.frag"], direct_sdr=True)
        with self.assertRaisesRegex(ValueError, "direct"):
            assemble(src["lagoon.frag"], auto_srgb=True)
        with self.assertRaisesRegex(ValueError, "direct"):
            assemble(src["lagoon.frag"], direct_sdr=True, storage="integer")
        with self.assertRaisesRegex(ValueError, "storage"):
            assemble(src["lagoon.frag"], storage="invalid")


if __name__ == "__main__":
    unittest.main()
