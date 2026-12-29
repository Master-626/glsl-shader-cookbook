#ifndef CB_BLOOM_GLSL
#define CB_BLOOM_GLSL
// GLSL ES 3.00 | linear HDR | level 0 | LINEAR filter and CLAMP_TO_EDGE

// Keep the excess over the threshold, using the brightest channel to
// scale all three. A quadratic joins zero to the linear ramp over +/-k.
// knee is a half-width in scene units. Zero gives a hard threshold.
vec3 cbBloomExtract(vec3 hdr, float threshold, float knee) {
    vec3 light = max(hdr, vec3(0.0));
    float peak = max(light.r, max(light.g, light.b));
    if (peak <= 0.0) return vec3(0.0);
    float cutoff = max(0.0, threshold);
    float k = clamp(knee, 0.0, cutoff);
    float x = peak - cutoff;
    float contribution = max(0.0, x);
    if (abs(x) < k) {
        float t = 0.5 + 0.5 * (x / k);
        contribution = k * t * t;
    }
    return light * (contribution / peak);
}

// Write ceil(sourceSize / 2). dst is a zero-based integer output pixel.
// Threshold each of four texels BEFORE averaging to retain small highlights.
// Duplicate the last row or column when the input size is odd.
vec3 cbBloomDown(highp sampler2D source, ivec2 dst, float threshold, float knee) {
    ivec2 last = textureSize(source, 0) - 1;
    ivec2 a = clamp(2 * dst, ivec2(0), last);
    ivec2 b = min(a + 1, last);
    vec3 sum = cbBloomExtract(texelFetch(source, a, 0).rgb, threshold, knee);
    sum += cbBloomExtract(texelFetch(source, ivec2(b.x, a.y), 0).rgb, threshold, knee);
    sum += cbBloomExtract(texelFetch(source, ivec2(a.x, b.y), 0).rgb, threshold, knee);
    sum += cbBloomExtract(texelFetch(source, b, 0).rgb, threshold, knee);
    return 0.25 * sum;
}

// Same-size pass at normalized texel centers. axis is (1,0) or (0,1).
// At 1.2 texels, linear filtering splits weight 5 into weights 4 and 1.
vec3 cbBloomBlur(highp sampler2D source, vec2 uv, vec2 axis) {
    vec2 delta = (1.2 * axis) / vec2(textureSize(source, 0));
    vec3 center = textureLod(source, uv, 0.0).rgb;
    vec3 sides = textureLod(source, uv - delta, 0.0).rgb
               + textureLod(source, uv + delta, 0.0).rgb;
    return (6.0 * center + 5.0 * sides) / 16.0;
}

// Reconstruct at a full-resolution pixel CENTER (e.g. gl_FragCoord.xy).
// The denominator includes the duplicated edge of an odd-sized source.
vec3 cbBloomSample(highp sampler2D blurred, vec2 fullPixel) {
    vec2 extent = 2.0 * vec2(textureSize(blurred, 0));
    return textureLod(blurred, fullPixel / extent, 0.0).rgb;
}
#endif
