#version 300 es
precision highp float;

// One triangle, three vertices, no attributes.
out vec2 vUV;
void main() {
    const vec2 corners[3] = vec2[3](
        vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0)
    );
    vec2 xy = corners[gl_VertexID];
    vUV = 0.5 * xy + 0.5;
    gl_Position = vec4(xy, 0.0, 1.0);
}
