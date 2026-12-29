#ifndef CB_SHARED_SCALE_GLSL
#define CB_SHARED_SCALE_GLSL
// GLSL ES 3.00 | highp float/int | RGB10_A2UI | level 0 | NEAREST
// Linear light, one scale per texel. The two alpha bits carry the scale
// index, so all four components must survive the write. No alpha blending.
const vec4 CB_LIGHT_RANGES = vec4(0.25, 1.0, 4.0, 16.0);

// Select the smallest range that holds the brightest channel. Each RGB
// code lies in [0,1023]. Black takes the first range without a division by 0.
uvec4 cbPackLight(vec3 light) {
    vec3 bounded = clamp(light, 0.0, CB_LIGHT_RANGES.w);
    float peak = max(bounded.r, max(bounded.g, bounded.b));
    uint band = peak <= CB_LIGHT_RANGES.x ? 0u :
                peak <= CB_LIGHT_RANGES.y ? 1u :
                peak <= CB_LIGHT_RANGES.z ? 2u : 3u;
    vec3 codes = floor(bounded * (1023.0 / CB_LIGHT_RANGES[band]) + 0.5);
    return uvec4(uvec3(codes), band);
}

// Accept a cbPackLight result or an unfiltered RGB10_A2UI texel (a = 0..3).
vec3 cbUnpackLight(uvec4 stored) {
    return vec3(stored.rgb) * (CB_LIGHT_RANGES[stored.a] / 1023.0);
}

// Supply last = textureSize(source, 0) - 1 once for a group of taps.
vec3 cbFetchLight(highp usampler2D source, ivec2 pixel, ivec2 last) {
    ivec2 address = clamp(pixel, ivec2(0), last);
    return cbUnpackLight(texelFetch(source, address, 0));
}

// Bilinear interpolation in linear light. center is in SOURCE texels,
// first center (0.5,0.5). Form both neighbors before clamping either.
vec3 cbBilinearLight(highp usampler2D source, vec2 center) {
    ivec2 last = textureSize(source, 0) - 1;
    vec2 p = center - 0.5;
    ivec2 base = ivec2(floor(p));
    vec2 f = fract(p);
    vec3 a = cbFetchLight(source, base, last);
    vec3 b = cbFetchLight(source, base + ivec2(1, 0), last);
    vec3 c = cbFetchLight(source, base + ivec2(0, 1), last);
    vec3 d = cbFetchLight(source, base + ivec2(1, 1), last);
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}
#endif
