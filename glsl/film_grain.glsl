#ifndef CB_FILM_GRAIN_GLSL
#define CB_FILM_GRAIN_GLSL
// GLSL ES 3.00 | place noise.glsl first for cbRandom

// Signed grain in (-1,1). A fixed frame locks the pattern to the raster.
float cbGrain(uvec2 pixel, uint frame) {
    uint key = frame * 2u;
    return cbRandom(pixel, key) - cbRandom(pixel, key + 1u);
}

// Apply to display-encoded sRGB. peak is a maximum change in code value
// normalized to [0,1]. One shared offset keeps neutral colors neutral.
vec3 cbFilmGrain(vec3 encoded, uvec2 pixel, uint frame, float peak) {
    vec3 c = clamp(encoded, 0.0, 1.0);
    float level = dot(c, vec3(0.25, 0.5, 0.25));
    float response = 4.0 * level * (1.0 - level);
    float offset = cbGrain(pixel, frame) * max(peak, 0.0) * response;
    return clamp(c + offset, 0.0, 1.0);
}
#endif
