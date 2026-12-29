#version 300 es
precision highp float;
precision highp int;
uniform vec2 uAxis;
#ifdef CB_INTEGER_BLOOM
// @use integer_bloom
uniform highp usampler2D uSource;
out uvec4 fragColor;
#else
// @use bloom
uniform highp sampler2D uSource;
in vec2 vUV;
out vec4 fragColor;
#endif

void main() {
#ifdef CB_INTEGER_BLOOM
    vec3 glow = cbBloomBlurUint(uSource, ivec2(gl_FragCoord.xy), ivec2(uAxis));
    fragColor = cbPackLight(glow);
#else
    fragColor = vec4(cbBloomBlur(uSource, vUV, uAxis), 1.0);
#endif
}
