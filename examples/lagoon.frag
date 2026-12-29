#version 300 es
precision highp float;
precision highp int;
// @use noise sky water fog
#ifdef CB_DIRECT_SDR
// @use tone_mapping
#ifndef CB_AUTO_SRGB
// @use film_grain
uniform uint uFrame;
#endif
#endif

uniform vec2 uSize;      // positive scene width and height in pixels
uniform float uSeconds;
in vec2 vUV;
#ifdef CB_INTEGER_SCENE
// @use shared_scale
out uvec4 fragColor;
#else
out vec4 fragColor;
#endif

vec3 background(vec3 dir, vec3 sun) {
    return cbSky(dir, sun, vec3(0.94, 0.62, 0.39), vec3(0.08, 0.23, 0.58),
                 vec3(1.8, 0.84, 0.26));
}

// q is in lattice cells and rho is cells per pixel at the first octave.
// Retire unresolved detail toward its assumed mean. The full weight sum
// stays fixed so a disappearing octave cannot amplify the coarser ones.
float foamField(vec2 q, float rho) {
    float delta = 0.0;
    float weight = 1.0;
    for (int i = 0; i < 3; ++i) {
        if (rho >= 0.5) break;
        float fade = 1.0 - smoothstep(0.25, 0.5, rho);
        delta += weight * fade * (cbValue2(q, uvec2(0u), 23u + uint(i)) - 0.5);
        q *= 2.0;
        rho *= 2.0;
        weight *= 0.5;
    }
    return 0.5 + delta / 1.75;
}

vec3 sceneLinear() {
    vec2 screen = (2.0 * vUV - 1.0) * vec2(uSize.x / uSize.y, 1.0);
    vec3 ray = normalize(vec3(screen.x, screen.y - 0.16, -1.65));
    vec3 sun = normalize(vec3(0.38, 0.13, -1.0));
    // Evaluate derivatives before any per-pixel branch.
    float pixel = max(length(dFdx(ray)), length(dFdy(ray)));
    vec3 airlight = background(ray, sun);
    if (ray.y >= -0.0001) {
        float disk = cbSunDisk(ray, sun, 0.025, 0.5 * pixel);
        return airlight + disk * vec3(9.0, 6.0, 3.5);
    }

    // Intersect y=0 from a camera two world units above it. Use the
    // gradients for shading only, fading fine slopes at grazing angles.
    float distanceToSea = 2.0 / -ray.y;
    vec2 p = distanceToSea * ray.xz;
    float footprint = distanceToSea * pixel / -ray.y;
    float detail = 1.0 - smoothstep(0.06, 0.38, footprint);
    vec3 waves = cbWave(p, vec2(0.8, 1.3), 0.075, 1.6 * uSeconds);
    waves += detail * cbWave(p, vec2(-4.4, 2.3), 0.021, 2.8 * uSeconds);
    vec3 n = cbWaterNormal(waves.yz * (1.0 - smoothstep(0.5, 2.5, footprint)));
    vec3 reflected = reflect(ray, n);
    vec3 mirror = background(reflected, sun); // omit the sharp disk

    // An illustrative sand bar. thickness is an estimated underwater path.
    float shore = abs(p.x + 2.4) + 0.12 * abs(p.y + 6.0);
    float thickness = 0.4 + 0.7 * shore;
    vec3 body = cbWaterBody(vec3(0.68, 0.62, 0.32), vec3(0.01, 0.11, 0.15),
                            vec3(0.82, 0.29, 0.19), thickness);
    float amount = cbReflectance(dot(n, -ray), 0.02);
    vec3 sea = mix(body, mirror, amount);
    if (shore < 1.4) {
        float flecks = foamField(p * 3.0 + uSeconds * 0.2, 3.0 * footprint);
        float foam = cbShoreFoam(shore, 1.4, flecks);
        sea = mix(sea, vec3(0.9, 0.94, 0.88), foam * flecks);
    }

    float t = cbHeightFogT(distanceToSea, vec2(2.0, 0.0), 0.025, 0.35);
    return cbFog(sea, airlight, t);
}

// Both sky and water exit here. Default output is the HDR scene for bloom.
void main() {
    vec3 rgb = sceneLinear();
#ifdef CB_DIRECT_SDR
    rgb = cbToneMap(rgb, 1.0, 0.6);
#ifndef CB_AUTO_SRGB
    rgb = cbLinearToSrgb(rgb);
    rgb = cbFilmGrain(rgb, uvec2(gl_FragCoord.xy), uFrame, 2.0 / 255.0);
#endif
#endif
#ifdef CB_INTEGER_SCENE
    fragColor = cbPackLight(rgb);
#else
    fragColor = vec4(rgb, 1.0);
#endif
}
