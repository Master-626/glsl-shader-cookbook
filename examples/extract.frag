#version 300 es
precision highp float;
precision highp int;
#ifdef CB_INTEGER_SCENE
// @use integer_bloom
uniform highp usampler2D uScene;
#else
// @use bloom
uniform highp sampler2D uScene;
#endif
#ifdef CB_INTEGER_BLOOM
out uvec4 fragColor;
#else
out vec4 fragColor;
#endif

void main() {
#ifdef CB_INTEGER_SCENE
    vec3 glow = cbBloomDownUint(uScene, ivec2(gl_FragCoord.xy), 1.0, 0.25);
#ifdef CB_INTEGER_BLOOM
    fragColor = cbPackLight(glow);
#else
    // A common scale makes hardware filtering of the reduced targets valid.
    fragColor = vec4(glow / CB_LIGHT_RANGES.w, 1.0);
#endif
#else
    vec3 glow = cbBloomDown(uScene, ivec2(gl_FragCoord.xy), 1.0, 0.25);
    fragColor = vec4(glow, 1.0);
#endif
}
