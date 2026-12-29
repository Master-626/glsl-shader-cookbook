#ifndef CB_NOISE_GLSL
#define CB_NOISE_GLSL
// GLSL ES 3.00 | highp float and int | no textures

// One repeatable sample in [0,1). Integer overflow is intentional.
// Drop the low nine bits before conversion so the largest result stays below 1.
float cbRandom(uvec2 cell, uint seed) {
    uint bits = (cell.x + 0x54e62d13u) * 0x72b561edu;
    bits ^= cell.y * 0xc3a5c85du;
    bits += seed * 0xd47b913bu;
    bits = (bits ^ (bits >> 15u)) * 0xb41d629fu;
    bits = (bits ^ (bits >> 12u)) * 0x985e73adu;
    bits ^= bits >> 16u;
    return float(bits >> 9u) * (1.0 / 8388608.0);
}

// p is measured in lattice cells. Each period must be a power of two
// or zero (no explicit repeat on that axis). Mask BOTH corners at seams.
float cbValue2(vec2 p, uvec2 period, uint seed) {
    uvec2 mask = period - 1u;
    uvec2 a = uvec2(ivec2(floor(p))) & mask;
    uvec2 b = (a + 1u) & mask;
    vec2 w = smoothstep(vec2(0.0), vec2(1.0), fract(p));
    float lower = mix(cbRandom(a, seed), cbRandom(uvec2(b.x, a.y), seed), w.x);
    float upper = mix(cbRandom(uvec2(a.x, b.y), seed), cbRandom(b, seed), w.x);
    return mix(lower, upper, w.y);
}

// Normalized octave sum in [0,1]. Double the repeat count with frequency
// so all octaves close over the same tile in the original coordinates.
// Always samples at least one octave. For a footprint-based cutoff that
// can discard every octave see foamField in the lagoon example.
float cbFbm2(vec2 p, uvec2 period, uint seed, int octaves, float gain) {
    int count = clamp(octaves, 1, 6);
    float decay = clamp(gain, 0.0, 1.0);
    float weight = 1.0;
    float total = 0.0;
    float sum = 0.0;
    for (int i = 0; i < 6; ++i) {
        if (i >= count) break;
        sum += weight * cbValue2(p, period, seed + uint(i));
        total += weight;
        p *= 2.0;
        period *= 2u;
        weight *= decay;
    }
    return sum / total;
}
#endif
