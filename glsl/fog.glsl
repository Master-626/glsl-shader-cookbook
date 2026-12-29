#ifndef CB_FOG_GLSL
#define CB_FOG_GLSL
// GLSL ES 3.00 | path lengths in world units, extinction in inverse units

// T is the fraction of the background that reaches the eye. Clear air = 1.
float cbFogT(float pathLength, float extinction) {
    return exp(-max(pathLength, 0.0) * max(extinction, 0.0));
}

// Integrate sigma(y) = extinction * exp(-falloff * max(y, 0)).
// Supply both endpoint heights relative to the layer base. The portion
// below that base has constant density. Either endpoint may be lower.
float cbHeightFogT(float pathLength, vec2 heights, float extinction, float falloff) {
    float low = min(heights.x, heights.y);
    float high = max(heights.x, heights.y);
    if (high <= 0.0 || falloff <= 0.0) return cbFogT(pathLength, extinction);

    float above = low < 0.0 ? high / (high - low) : 1.0;
    float start = max(0.0, low);
    float span = (high - start) * falloff;
    // The limit of (1 - exp(-x)) / x at zero is 1. Use its series near
    // horizontal to avoid dividing by zero or subtracting adjacent floats.
    float average = span < 0.01
        ? 1.0 - span * (0.5 - span / 6.0)
        : (1.0 - exp(-span)) / span;
    float density = mix(1.0, exp(-start * falloff) * average, above);
    return cbFogT(pathLength, extinction * density);
}

// Single layer of uniform airlight. All colors are linear.
vec3 cbFog(vec3 surface, vec3 airlight, float transmission) {
    return mix(airlight, surface, clamp(transmission, 0.0, 1.0));
}

// Optional front-to-back integration. Initialize state to (0,0,0,1).
// Supply the segment color BEFORE multiplying by opacity (1 - segmentT).
// Finish with state.rgb + state.a * background. Alpha stores remaining T.
void cbFogStep(inout vec4 state, vec3 airlight, float segmentT) {
    float t = clamp(segmentT, 0.0, 1.0);
    state.rgb += airlight * (state.a * (1.0 - t));
    state.a *= t;
}
#endif
