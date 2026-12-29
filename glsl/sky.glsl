#ifndef CB_SKY_GLSL
#define CB_SKY_GLSL
// GLSL ES 3.00 | Y up | normalized outward ray and direction TO the sun

// Art-directed daylight in linear HDR. The gradient holds its horizon
// color below y=0. A separate forward glow can exceed display white.
vec3 cbSky(vec3 ray, vec3 toSun, vec3 horizon, vec3 zenith, vec3 halo) {
    float height = clamp(ray.y, 0.0, 1.0);
    float blend = height * (2.0 - height);
    float away = max(0.0, 1.0 - dot(ray, toSun));
    return mix(horizon, zenith, blend) + halo * exp(-48.0 * away);
}

// Mask for a disk, kept separate so reflections can omit or soften it.
// radius and halfEdge are chord lengths on the unit sphere, approximately
// radians for small angles. Supply a positive half pixel for halfEdge.
float cbSunDisk(vec3 ray, vec3 toSun, float radius, float halfEdge) {
    if (radius <= 0.0) return 0.0;
    float edge = max(halfEdge, 1e-6);
    float d = length(ray - toSun);
    // Keep a minimum profile width. For unresolved disks approximate
    // coverage by area so the mask tends continuously to zero.
    float scale = min(radius, edge) / edge;
    float r = max(radius, edge);
    return scale * scale * (1.0 - smoothstep(r - edge, r + edge, d));
}
#endif
