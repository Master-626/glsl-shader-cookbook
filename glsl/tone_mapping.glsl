#ifndef CB_TONE_MAPPING_GLSL
#define CB_TONE_MAPPING_GLSL
// GLSL ES 3.00 | highp float | linear sRGB primaries throughout the curve

// exposure is a linear multiplier. Pixels up to the knee stay linear.
// Compress only the peak, then scale the whole pixel by the same ratio.
vec3 cbToneMap(vec3 hdr, float exposure, float knee) {
    vec3 c = max(hdr, vec3(0.0)) * max(exposure, 0.0);
    float peak = max(c.r, max(c.g, c.b));
    float start = clamp(knee, 0.0, 0.99);
    if (peak <= start) return c;
    float excess = peak - start;
    float room = 1.0 - start;
    float compressed = start + room * (excess / (room + excess));
    return c * (compressed / peak);
}

// SDR transfer only. Clamp both branches' inputs before fractional powers.
// Skip the corresponding function if the attachment does this conversion.
vec3 cbLinearToSrgb(vec3 linearColor) {
    vec3 x = clamp(linearColor, 0.0, 1.0);
    vec3 high = 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055;
    return mix(high, 12.92 * x, lessThanEqual(x, vec3(0.0031308)));
}

vec3 cbSrgbToLinear(vec3 encoded) {
    vec3 x = clamp(encoded, 0.0, 1.0);
    vec3 high = pow((x + 0.055) / 1.055, vec3(2.4));
    return mix(high, x / 12.92, lessThanEqual(x, vec3(0.04045)));
}
#endif
