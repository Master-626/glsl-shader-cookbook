#ifndef CB_WATER_GLSL
#define CB_WATER_GLSL
// GLSL ES 3.00 | Y up | linear RGB | intended for a view from above

// A traveling height wave. k is direction * (2*pi / wavelength) in
// radians per world unit. phase is angular speed * time, in radians.
// Add wave triples BEFORE making a normal. Order is (height, dh/dx, dh/dz).
vec3 cbWave(vec2 xz, vec2 k, float amplitude, float phase) {
    float angle = dot(xz, k) - phase;
    return amplitude * vec3(sin(angle), k * cos(angle));
}

vec3 cbWaterNormal(vec2 gradient) {
    return normalize(vec3(-gradient.x, 1.0, -gradient.y));
}

// Fifth-power approximation. Both N and V point out of the surface.
// f0 is normal-incidence reflectance, roughly 0.02 for air to water.
float cbReflectance(float nDotV, float f0) {
    float grazing = 1.0 - clamp(nDotV, 0.0, 1.0);
    float square = grazing * grazing;
    return mix(clamp(f0, 0.0, 1.0), 1.0, square * square * grazing);
}

// submergedLength covers only the path in water. extinction is RGB per
// world unit. deep is the limiting color for channels with positive loss.
vec3 cbWaterBody(vec3 bed, vec3 deep, vec3 extinction, float submergedLength) {
    vec3 t = exp(-max(extinction, vec3(0.0)) * max(submergedLength, 0.0));
    return mix(deep, bed, t);
}

// Distance into the water from the shore, in the same units as width.
// breakup is a noise value in [0,1]. A nonpositive width disables foam.
float cbShoreFoam(float shoreDistance, float width, float breakup) {
    if (width <= 0.0) return 0.0;
    float reach = width * mix(0.35, 1.0, clamp(breakup, 0.0, 1.0));
    return 1.0 - smoothstep(0.0, reach, max(shoreDistance, 0.0));
}
#endif
