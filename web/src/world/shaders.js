// Shaders of the world. Everything is a picture: the pieces and heroes are upright quads, lit
// by one small "light map" drawn on a canvas (red = warm lamp light on the ground, green = how
// open the ground is, 1 away from walls). No real-time lights: a phone runs this.

export const common = /* glsl */ `
uniform sampler2D uLight;
uniform vec4 uLightRect;   // x0, z0, 1/width, 1/depth
uniform vec3 uAmbient;     // the blue of the evening
uniform vec3 uWarm;        // the colour of the lamps
uniform vec3 uFog;
uniform vec2 uFogRange;
uniform float uTime;
uniform float uFlicker;
uniform vec3 uPulsePos;    // the burst of a hero's action
uniform vec4 uPulse;       // its colour and strength
vec3 lightAt(vec2 xz) { return texture2D(uLight, (xz - uLightRect.xy) * uLightRect.zw).rgb; }
`;

export const spriteVert = /* glsl */ `
uniform vec4 uFrame;   // offset.xy, scale.xy inside the atlas
uniform vec2 uAnchor;  // where the base point sits in the cell
uniform float uSway;
uniform float uPull;   // its depth alone is brought this far towards the lens (see rounds in main.js)
varying vec2 vUv;
varying vec3 vWorld;
varying float vDepth;
varying float vSide;
varying float vBaseZ;
void main() {
  vUv = uv * uFrame.zw + uFrame.xy;
  vBaseZ = modelMatrix[3].z;
  vec3 p = position;
  p.x += 0.5 - uAnchor.x + uSway * uv.y * uv.y;
  p.y -= 1.0 - uAnchor.y;
  vec4 w = modelMatrix * vec4(p, 1.0);
  vWorld = w.xyz;
  vSide = (w.x - modelMatrix[3].x) / max(0.001, 0.5 * length(modelMatrix[0].xyz));
  vec4 mv = viewMatrix * w;
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
  if (uPull != 0.0) { vec4 n = projectionMatrix * (viewMatrix * (w + vec4(0.0, 0.0, uPull, 0.0))); gl_Position.z = n.z / n.w * gl_Position.w; }
}
`;

export const spriteFrag = /* glsl */ `
${common}
uniform sampler2D map;
uniform float uGlow;   // how much its lit windows shine
uniform float uSide;   // 1 for heroes: the side turned to the lamp is brighter
uniform float uDim;
uniform float uOpacity; // lowered when a thrown thing fades out
uniform float uHoleK;   // 0 to 1: how far the window on the hero you play is open in this piece
uniform vec2 uNear;     // where a piece close to the lens starts and ends fading
uniform vec4 uHole;     // that window on screen, in pixels: centre, radii
varying vec2 vUv;
varying vec3 vWorld;
varying float vDepth;
varying float vSide;
varying float vBaseZ;
void main() {
  vec4 t = texture2D(map, vUv);
  // whatever stands between the lens and the hero fades away instead of filling the screen
  // (heroes never do: on a phone the lens is close, and a see-through hero reads as a fault)
  float close = mix(smoothstep(uNear.x, uNear.y, vDepth), 1.0, step(0.5, uSide)) * uOpacity;
  // and a round window opens in whatever stands in front of the hero you play. Its edge is
  // stippled, not blended: a blended pixel would still write its depth, and the blur would
  // take the hero behind it for something near the lens
  float open = uHoleK * (1.0 - smoothstep(0.84, 1.0, length((gl_FragCoord.xy - uHole.xy) / uHole.zw))); // a clean opening with a thin stippled rim: a wide one read as a screen door
  float stipple = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
  if (t.a * close < 0.04 || open > 0.04 + 0.92 * stipple) discard;
  vec3 c = t.rgb / t.a;
  t.a *= close;
  vec2 xz = vec2(vWorld.x, vBaseZ + 0.45);
  float warm = lightAt(xz).r * 2.0 * uFlicker / (1.0 + 0.16 * vWorld.y * vWorld.y);
  if (uSide > 0.0) {
    float dx = lightAt(xz + vec2(0.45, 0.0)).r - lightAt(xz - vec2(0.45, 0.0)).r;
    warm *= 1.0 + clamp(dx * 9.0, -0.7, 0.7) * clamp(vSide, -1.0, 1.0);
  }
  float d = distance(vWorld, uPulsePos);
  // heroes get a little more of the sky's light than the set, so they read in the dark corners
  vec3 lit = c * (uAmbient * (0.8 + 0.2 * smoothstep(0.0, 3.5, vWorld.y) + 1.25 * uSide) + uWarm * (warm + 0.05 * uSide) + uPulse.rgb * uPulse.a / (1.0 + 0.55 * d * d));
  // lit windows and lamps: bright orange pixels of the picture keep their own light
  float e = uGlow * smoothstep(0.45, 0.8, c.r) * (1.0 - smoothstep(0.16, 0.42, c.b / max(c.r, 0.001)));
  vec3 own = c * vec3(1.5, 1.0, 0.55) * (1.1 + 0.12 * sin(uTime * 2.3 + vWorld.x * 3.1 + vWorld.y * 2.0));
  lit = mix(lit, own, clamp(e, 0.0, 1.0));
  lit = mix(lit * uDim, uFog, smoothstep(uFogRange.x, uFogRange.y, vDepth) * 0.9);
  gl_FragColor = vec4(lit * t.a, t.a);
}
`;

// The shadow a figure throws: its own picture laid on the ground, away from the nearest lamps.
export const shadowVert = /* glsl */ `
uniform vec4 uFrame;
uniform float uFlip;
varying vec2 vUv;
varying float vV;
varying vec4 vBox;
void main() {
  vec2 u = vec2(mix(uv.x, 1.0 - uv.x, uFlip), uv.y);
  vUv = u * uFrame.zw + uFrame.xy;
  vBox = vec4(uFrame.xy, uFrame.xy + uFrame.zw);
  vV = uv.y;
  gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position, 1.0);
}
`;
export const shadowFrag = /* glsl */ `
uniform sampler2D map;
uniform float uStrength;
uniform vec4 uFrame;
varying vec2 vUv;
varying float vV;
varying vec4 vBox;
float a(vec2 o) {
  vec2 p = clamp(vUv + o * uFrame.zw, vBox.xy + 0.002, vBox.zw - 0.002);
  return texture2D(map, p).a;
}
void main() {
  float r = 0.012 + 0.05 * vV;
  float s = (a(vec2(0.0)) * 2.0 + a(vec2(r, 0.0)) + a(vec2(-r, 0.0)) + a(vec2(0.0, r)) + a(vec2(0.0, -r))) / 6.0;
  float k = s * uStrength * (1.0 - 0.5 * vV);
  gl_FragColor = vec4(0.0, 0.0, 0.04 * k, k);
}
`;

export const groundVert = /* glsl */ `
varying vec3 vWorld;
varying float vDepth;
void main() {
  vec4 w = modelMatrix * vec4(position, 1.0);
  vWorld = w.xyz;
  vec4 mv = viewMatrix * w;
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
}
`;
// Where the lawn is and where the snow lies, for the ground and for what is pressed into the snow.
const terrain = /* glsl */ `
uniform vec4 uSquare;   // centre x, z, half width, half depth of the paved square
uniform float uSnow;    // 1 in season: snow on the ground
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
// 0 on the paved square, 1 on the felt lawn around it, with a wobbly border
float lawnAt(vec2 xz) {
  float n = noise(xz * 1.3) * 0.6 + noise(xz * 4.0) * 0.25;
  vec2 q = abs(xz - uSquare.xy) - uSquare.zw + 1.2;
  float sd = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - 1.2 + (n - 0.4) * 0.5;
  return smoothstep(-0.12, 0.12, sd);
}
// the drifts: snow lies where this, a little helped by the lawn, passes one half
float driftAt(vec2 xz) {
  return noise(xz * 0.5 + 7.3) * 0.6 + noise(xz * 1.6 + 2.1) * 0.3 + noise(xz * 5.5) * 0.1 + 0.05 * noise(xz * 17.0);
}
float snowAt(float drift, float lawn) { return smoothstep(0.5, 0.56, drift + 0.16 * lawn); }
`;

export const groundFrag = /* glsl */ `
${common}
${terrain}
uniform sampler2D map;
uniform vec4 uRing;     // x, z, radius, strength
varying vec3 vWorld;
varying float vDepth;
void main() {
  vec2 xz = vWorld.xz;
  vec3 stone = texture2D(map, xz / 3.4).rgb;
  vec3 felt = vec3(0.16, 0.2, 0.1) * (0.7 + 0.6 * noise(xz * 9.0)) + 0.05 * noise(xz * 40.0);
  float lawn = lawnAt(xz);
  vec3 c = mix(stone * (0.85 + 0.3 * noise(xz * 0.7)), felt, lawn);
  // Snow, in season: drifts of cotton wool lying in patches, more of it on the lawn, and a
  // little caught in the joints between the stones around each drift. It is lit like the rest,
  // so it turns warm under the lamps and blue in the shade.
  if (uSnow > 0.0) {
    float edge = driftAt(xz);
    float cover = snowAt(edge, lawn);
    float joints = smoothstep(0.34, 0.16, dot(stone, vec3(0.3, 0.5, 0.2))) * smoothstep(0.36, 0.5, edge);
    float snow = uSnow * max(cover, 0.8 * joints);
    vec3 wool = vec3(0.64, 0.68, 0.76) * (0.86 + 0.1 * noise(xz * 26.0) + 0.1 * noise(xz * 3.0));
    wool *= 1.0 - 0.22 * (1.0 - smoothstep(0.56, 0.68, edge)) * cover;          // thinner, greyer at its rim
    c *= 1.0 - 0.28 * uSnow * smoothstep(0.44, 0.5, edge) * (1.0 - cover);       // the drift's own shade on the stones beside it
    c = mix(c, wool, snow);
  }
  vec3 lm = lightAt(xz);
  float d = distance(vWorld, uPulsePos);
  vec3 lit = c * (uAmbient + uWarm * lm.r * 2.0 * uFlicker + uPulse.rgb * uPulse.a / (1.0 + 0.55 * d * d)) * lm.g;
  float rd = distance(xz, uRing.xy);
  lit += uPulse.rgb * uRing.w * smoothstep(0.35, 0.0, abs(rd - uRing.z)) * (0.6 + 0.4 * stone.r);
  lit = mix(lit, uFog, smoothstep(uFogRange.x, uFogRange.y, vDepth) * 0.9);
  gl_FragColor = vec4(lit, 1.0);
}
`;

// Sky: a dusk gradient, far hills and a few stars, drawn behind everything.
export const skyVert = /* glsl */ `
varying vec2 vNdc;
void main() { vNdc = position.xy; gl_Position = vec4(position.xy, 1.0, 1.0); }
`;
export const skyFrag = /* glsl */ `
uniform float uHorizon;  // where the horizon is on screen, -1 to 1
uniform float uPerRad;   // screen units per radian
uniform float uPan;
uniform float uAspect;
uniform float uTime;
uniform vec3 uFog;
varying vec2 vNdc;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float n1(float x) { float i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f); return mix(hash(vec2(i, 0.0)), hash(vec2(i + 1.0, 0.0)), f); }
void main() {
  float el = (vNdc.y - uHorizon) / uPerRad;
  float x = vNdc.x * uAspect / uPerRad + uPan;
  vec3 low = vec3(0.95, 0.42, 0.22), mid = vec3(0.3, 0.16, 0.36), high = vec3(0.03, 0.04, 0.14);
  vec3 c = mix(low, mid, smoothstep(0.0, 0.16, el));
  c = mix(c, high, smoothstep(0.1, 0.5, el));
  vec2 g = vec2(x, el) * 60.0;
  vec2 cell = floor(g);
  float star = step(0.985, hash(cell)) * smoothstep(0.35, 0.0, length(fract(g) - 0.5));
  c += star * smoothstep(0.12, 0.3, el) * (0.6 + 0.4 * sin(uTime * 2.0 + hash(cell) * 40.0)) * 1.2;
  float far = 0.035 + 0.05 * n1(x * 3.0 + 4.0) + 0.02 * n1(x * 11.0);
  float near = 0.01 + 0.035 * n1(x * 5.0 + 20.0) + 0.012 * n1(x * 19.0);
  c = mix(c, mix(uFog, mid, 0.45), smoothstep(0.004, -0.004, el - far));
  c = mix(c, uFog, smoothstep(0.004, -0.004, el - near));
  gl_FragColor = vec4(c, 1.0);
}
`;

// Footprints in the snow: small dents laid on the ground, each one turned the way its walker
// went. They show only where snow lies (the same drifts as the ground's), and close up again
// after uLife seconds.
export const treadVert = /* glsl */ `
attribute vec4 aPlace;  // x, z, heading, the time it was pressed
uniform float uTime;
uniform vec2 uSize;     // width, length
varying vec2 vUv;
varying vec2 vXZ;
varying float vAge;
void main() {
  vUv = uv;
  vAge = uTime - aPlace.w;
  float c = cos(aPlace.z), s = sin(aPlace.z);
  vec2 p = position.xz * uSize;
  vXZ = aPlace.xy + vec2(c * p.x + s * p.y, c * p.y - s * p.x);
  gl_Position = projectionMatrix * viewMatrix * vec4(vXZ.x, 0.008, vXZ.y, 1.0);
}
`;
export const treadFrag = /* glsl */ `
${common}
${terrain}
uniform float uLife;
varying vec2 vUv;
varying vec2 vXZ;
varying float vAge;
void main() {
  float r = length((vUv - 0.5) * 2.0);
  float k = smoothstep(1.0, 0.55, r) * uSnow * snowAt(driftAt(vXZ), lawnAt(vXZ)) * smoothstep(uLife, uLife - 6.0, vAge) * step(0.0, vAge);
  if (k < 0.004) discard;
  // It multiplies the snow under it: pressed snow is darker and bluer. Under a lamp the snow is
  // far brighter than the screen can show, and half of that is still white: the brighter the
  // ground there, the deeper the print, so that it reads the same in the dark and in the light.
  vec3 lm = lightAt(vXZ);
  float light = dot(uAmbient + uWarm * lm.r * 2.0 * uFlicker, vec3(0.3, 0.5, 0.2)) * lm.g;
  float deep = clamp(0.3 / max(light, 0.01), 0.32, 0.58);
  gl_FragColor = vec4(mix(vec3(1.0), vec3(0.86, 0.95, 1.25) * deep, k), 1.0);
}
`;

// A soft disc of light, added over the picture: the halo of a lamp or a lantern.
export const haloVert = /* glsl */ `
varying vec2 vUv;
varying float vDepth;
void main() {
  vUv = uv;
  vec4 mv = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
  mv.xy += (position.xy) * vec2(length(modelMatrix[0].xyz), length(modelMatrix[1].xyz));
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
}
`;
// The same disc as an upright picture. A wide halo that faces the tilted camera leans back
// through the upright piece it belongs to, and the piece cuts it along a horizontal line.
export const haloFlatVert = /* glsl */ `
varying vec2 vUv;
varying float vDepth;
void main() {
  vUv = uv;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
}
`;
export const haloFrag = /* glsl */ `
uniform vec3 uColor;
uniform float uPower;
uniform vec2 uFogRange;
varying vec2 vUv;
varying float vDepth;
void main() {
  float r = length(vUv - 0.5) * 2.0;
  float k = pow(max(0.0, 1.0 - r), 2.2) * uPower * (1.0 - 0.6 * smoothstep(uFogRange.x, uFogRange.y, vDepth)) * smoothstep(1.6, 4.2, vDepth);
  gl_FragColor = vec4(uColor * k, 0.0);
}
`;

// Fireflies and dust in the lamplight, animated on the graphics card.
export const flyVert = /* glsl */ `
uniform float uTime;
uniform float uScale;
uniform vec3 uPulsePos;
uniform float uScatter;
attribute vec4 seed;
varying float vAlpha;
void main() {
  vec3 p = position;
  float t = uTime * (0.25 + seed.x * 0.4);
  p += vec3(sin(t + seed.y * 6.28) * 0.9, sin(t * 1.3 + seed.z * 6.28) * 0.35, cos(t * 0.8 + seed.w * 6.28) * 0.9);
  vec3 away = p - uPulsePos;
  p += normalize(away + 0.001) * uScatter * 2.2 / (1.0 + dot(away, away) * 0.25);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vAlpha = 0.35 + 0.65 * pow(0.5 + 0.5 * sin(uTime * (1.0 + seed.z * 2.0) + seed.w * 30.0), 3.0);
  gl_PointSize = uScale * (0.05 + seed.x * 0.06) / -mv.z;
  gl_Position = projectionMatrix * mv;
}
`;
export const flyFrag = /* glsl */ `
varying float vAlpha;
void main() {
  float r = length(gl_PointCoord - 0.5) * 2.0;
  float k = pow(max(0.0, 1.0 - r), 2.0) * vAlpha;
  gl_FragColor = vec4(vec3(1.0, 0.78, 0.36) * k * 1.6, 0.0);
}
`;

// Short-lived particles moved by the page: sparks, leaves, drops.
export const poolVert = /* glsl */ `
uniform float uScale;
attribute vec4 tint;   // rgb, life left 0..1
attribute float size;
varying vec4 vTint;
void main() {
  vTint = tint;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_PointSize = uScale * size / -mv.z;
  gl_Position = projectionMatrix * mv;
}
`;
export const poolFrag = /* glsl */ `
uniform float uAdd;
varying vec4 vTint;
void main() {
  float r = length(gl_PointCoord - 0.5) * 2.0;
  if (r > 1.0 || vTint.a <= 0.0) discard;
  float soft = mix(smoothstep(1.0, 0.7, r), pow(1.0 - r, 1.6), uAdd);
  float k = soft * min(1.0, vTint.a * 3.0);
  gl_FragColor = vec4(vTint.rgb * k * mix(1.0, 2.2, uAdd), k * (1.0 - uAdd));
}
`;

// A letter of light, always facing the lens: the fox's spell.
export const glyphVert = /* glsl */ `
uniform vec4 uFrame;
varying vec2 vUv;
void main() {
  vUv = uv * uFrame.zw + uFrame.xy;
  vec4 mv = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
  mv.xy += position.xy * vec2(length(modelMatrix[0].xyz), length(modelMatrix[1].xyz));
  gl_Position = projectionMatrix * mv;
}
`;
export const glyphFrag = /* glsl */ `
uniform sampler2D map;
uniform vec3 uColor;
uniform float uPower;
varying vec2 vUv;
void main() {
  float a = texture2D(map, vUv).a;
  gl_FragColor = vec4(uColor * a * uPower, 0.0);
}
`;
