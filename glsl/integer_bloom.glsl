#ifndef CB_INTEGER_BLOOM_GLSL
#define CB_INTEGER_BLOOM_GLSL
// GLSL ES 3.00 | include bloom and shared_scale first | RGB10_A2UI input
// Both functions return linear RGB. The destination determines the encoding.

// dst is a zero-based pixel in the ceil-half target. Decode each neighbor
// before thresholding. cbFetchLight duplicates the odd last row or column.
vec3 cbBloomDownUint(highp usampler2D source, ivec2 dst, float threshold, float knee) {
    ivec2 last = textureSize(source, 0) - 1;
    ivec2 o = 2 * dst;
    vec3 a = cbFetchLight(source, o, last);
    vec3 b = cbFetchLight(source, o + ivec2(1, 0), last);
    vec3 c = cbFetchLight(source, o + ivec2(0, 1), last);
    vec3 d = cbFetchLight(source, o + ivec2(1, 1), last);
    return 0.25 * (cbBloomExtract(a, threshold, knee) + cbBloomExtract(b, threshold, knee)
                 + cbBloomExtract(c, threshold, knee) + cbBloomExtract(d, threshold, knee));
}

// Same-size pass, axis (1,0) or (0,1). Scales can change between taps.
// Use five individual texels for the same kernel as cbBloomBlur.
vec3 cbBloomBlurUint(highp usampler2D source, ivec2 dst, ivec2 axis) {
    ivec2 last = textureSize(source, 0) - 1;
    vec3 middle = cbFetchLight(source, dst, last);
    vec3 inner = cbFetchLight(source, dst - axis, last)
               + cbFetchLight(source, dst + axis, last);
    vec3 outer = cbFetchLight(source, dst - 2 * axis, last)
               + cbFetchLight(source, dst + 2 * axis, last);
    return (6.0 * middle + 4.0 * inner + outer) / 16.0;
}
#endif
