// What happens to the picture after the town is drawn: depth of field (the miniature look),
// bloom around the lamps and windows, then tone, vignette and grain. Four small passes
// written by hand, so the cost on a phone is known: one blur over the full picture, the rest
// at a quarter and an eighth of its size.

import * as THREE from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';

const vert = /* glsl */ `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const dofFrag = (taps) => /* glsl */ `
uniform sampler2D tColor;
uniform sampler2D tDepth;
uniform vec2 uTexel;
uniform float uNear, uFar, uFocus, uMaxBlur, uNearK;
varying vec2 vUv;
float viewZ(vec2 uv) {
  float z = texture2D(tDepth, uv).x * 2.0 - 1.0;
  return 2.0 * uNear * uFar / (uFar + uNear - z * (uFar - uNear));
}
// 0 in focus, 1 fully blurred; things nearer than the hero blur faster than things behind
float coc(vec2 uv) {
  float z = viewZ(uv);
  float c = z < uFocus ? (uFocus - z) / (uFocus * uNearK) : (z - uFocus) / (uFocus * 2.6);
  return clamp(c - 0.14, 0.0, 1.0);
}
void main() {
  float c = coc(vUv);
  vec4 centre = texture2D(tColor, vUv);
  float radius = c * uMaxBlur;
  if (radius < 0.6) { gl_FragColor = centre; return; }
  vec3 sum = centre.rgb;
  float total = 1.0;
  for (int i = 1; i <= ${taps}; i++) {
    float f = float(i);
    float a = f * 2.39996;
    vec2 uv = vUv + vec2(cos(a), sin(a)) * sqrt(f / ${taps}.0) * radius * uTexel;
    // a sharp neighbour must not smear into a blurred area
    float w = 0.15 + 0.85 * smoothstep(0.0, 0.25, coc(uv));
    sum += texture2D(tColor, uv).rgb * w;
    total += w;
  }
  gl_FragColor = vec4(sum / total, 1.0);
}`;

const brightFrag = /* glsl */ `
uniform sampler2D tColor;
uniform float uThreshold;
varying vec2 vUv;
void main() {
  vec3 c = texture2D(tColor, vUv).rgb;
  float l = max(c.r, max(c.g, c.b));
  gl_FragColor = vec4(c * smoothstep(uThreshold, uThreshold + 0.6, l), 1.0);
}`;

const blurFrag = /* glsl */ `
uniform sampler2D tColor;
uniform vec2 uStep;
varying vec2 vUv;
void main() {
  vec3 c = texture2D(tColor, vUv).rgb * 0.227;
  c += (texture2D(tColor, vUv + uStep * 1.385).rgb + texture2D(tColor, vUv - uStep * 1.385).rgb) * 0.316;
  c += (texture2D(tColor, vUv + uStep * 3.231).rgb + texture2D(tColor, vUv - uStep * 3.231).rgb) * 0.0703;
  gl_FragColor = vec4(c, 1.0);
}`;

const finalFrag = /* glsl */ `
uniform sampler2D tColor;
uniform sampler2D tBloomA;
uniform sampler2D tBloomB;
uniform float uBloom, uTime, uFade;
varying vec2 vUv;
vec3 film(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  vec3 c = texture2D(tColor, vUv).rgb;
  c += (texture2D(tBloomA, vUv).rgb * 0.55 + texture2D(tBloomB, vUv).rgb * 0.85) * uBloom;
  vec2 q = vUv - 0.5;
  c *= 1.0 - 0.55 * smoothstep(0.25, 0.95, length(q * vec2(1.0, 1.15)));
  c = film(c * 1.05);
  c = pow(c, vec3(1.0 / 2.2));
  c += (hash(vUv * 900.0 + fract(uTime) * 61.0) - 0.5) * 0.028;
  gl_FragColor = vec4(c * uFade, 1.0);
}`;

export class Post {
  constructor(renderer, { taps = 16 } = {}) {
    this.renderer = renderer;
    this.softness = 1;
    const float = renderer.extensions.has('EXT_color_buffer_half_float') || renderer.extensions.has('EXT_color_buffer_float');
    const type = float ? THREE.HalfFloatType : THREE.UnsignedByteType;
    const target = (depth) => {
      const t = new THREE.WebGLRenderTarget(4, 4, { type, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: depth });
      if (depth) t.depthTexture = new THREE.DepthTexture(4, 4, THREE.UnsignedIntType);
      return t;
    };
    this.scene = target(true);
    this.dof = target(false);
    this.a1 = target(false); this.a2 = target(false);
    this.b1 = target(false); this.b2 = target(false);
    const pass = (fragmentShader, uniforms) => new FullScreenQuad(new THREE.ShaderMaterial({ vertexShader: vert, fragmentShader, uniforms, depthTest: false, depthWrite: false }));
    this.pDof = pass(dofFrag(taps), {
      tColor: { value: this.scene.texture }, tDepth: { value: this.scene.depthTexture }, uTexel: { value: new THREE.Vector2() },
      uNear: { value: 0.1 }, uFar: { value: 100 }, uFocus: { value: 9 }, uMaxBlur: { value: 10 }, uNearK: { value: 0.5 },
    });
    this.pBright = pass(brightFrag, { tColor: { value: this.dof.texture }, uThreshold: { value: 0.85 } });
    this.pBlur = pass(blurFrag, { tColor: { value: null }, uStep: { value: new THREE.Vector2() } });
    this.pFinal = pass(finalFrag, {
      tColor: { value: this.dof.texture }, tBloomA: { value: this.a1.texture }, tBloomB: { value: this.b1.texture },
      uBloom: { value: 0.7 }, uTime: { value: 0 }, uFade: { value: 1 },
    });
  }

  setSize(w, h) {
    this.w = w; this.h = h;
    this.scene.setSize(w, h); this.dof.setSize(w, h);
    const q = (n) => [Math.max(2, Math.round(w / n)), Math.max(2, Math.round(h / n))];
    this.a1.setSize(...q(4)); this.a2.setSize(...q(4));
    this.b1.setSize(...q(8)); this.b2.setSize(...q(8));
    this.pDof.material.uniforms.uTexel.value.set(1 / w, 1 / h);
    // blur radius follows the picture's size; `softness` is set to 0 on a device that cannot keep up,
    // and a tall screen blurs its foreground less (there is a lot more of it)
    this.maxBlur = (h / 85) * this.softness * (w < h ? 0.7 : 1);
    this.pDof.material.uniforms.uMaxBlur.value = this.maxBlur;
    this.pDof.material.uniforms.uNearK.value = w < h ? 0.9 : 0.5;
  }

  blur(from, via, to) {
    const r = this.renderer, u = this.pBlur.material.uniforms;
    u.tColor.value = from.texture; u.uStep.value.set(1 / via.width, 0);
    r.setRenderTarget(via); this.pBlur.render(r);
    u.tColor.value = via.texture; u.uStep.value.set(0, 1 / to.height);
    r.setRenderTarget(to); this.pBlur.render(r);
  }

  render(scene, camera, focus, time, fade = 1) {
    const r = this.renderer;
    r.setRenderTarget(this.scene); r.clear(); r.render(scene, camera);
    const d = this.pDof.material.uniforms;
    d.uNear.value = camera.near; d.uFar.value = camera.far; d.uFocus.value = focus;
    r.setRenderTarget(this.dof); this.pDof.render(r);
    r.setRenderTarget(this.a2); this.pBright.render(r);
    this.blur(this.a2, this.a1, this.a2);
    // the wide glow: the quarter-size blur, blurred again at an eighth
    this.blur(this.a2, this.b2, this.b1); this.blur(this.b1, this.b2, this.b1);
    const f = this.pFinal.material.uniforms;
    f.tBloomA.value = this.a2.texture; f.tBloomB.value = this.b1.texture; f.uTime.value = time; f.uFade.value = fade;
    r.setRenderTarget(null); this.pFinal.render(r);
  }
}
