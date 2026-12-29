#version 300 es
precision highp float;
precision highp int;
// @use bloom tone_mapping
#ifndef CB_AUTO_SRGB
// @use noise film_grain
uniform uint uFrame;
#endif

#ifdef CB_INTEGER_SCENE
// @use shared_scale
uniform highp usampler2D uScene;
#else
uniform highp sampler2D uScene;
#endif
#ifdef CB_INTEGER_BLOOM
uniform highp usampler2D uBlurred;
#else
uniform highp sampler2D uBlurred;
#endif
out vec4 fragColor;

void main() {
    vec2 center = gl_FragCoord.xy;
#ifdef CB_INTEGER_SCENE
    vec3 hdr = cbUnpackLight(texelFetch(uScene, ivec2(center), 0));
#else
    vec3 hdr = texelFetch(uScene, ivec2(center), 0).rgb;
#endif
#ifdef CB_INTEGER_BLOOM
    // Half the full pixel center already accounts for any padded edge.
    vec3 glow = cbBilinearLight(uBlurred, 0.5 * center);
#else
    vec3 glow = cbBloomSample(uBlurred, center);
#ifdef CB_INTEGER_SCENE
    glow *= CB_LIGHT_RANGES.w;
#endif
#endif
    hdr += 0.16 * glow;
    vec3 rgb = cbToneMap(hdr, 1.0, 0.6);
#ifndef CB_AUTO_SRGB
    rgb = cbLinearToSrgb(rgb);
    rgb = cbFilmGrain(rgb, uvec2(center), uFrame, 2.0 / 255.0);
#endif
    fragColor = vec4(rgb, 1.0);
}
