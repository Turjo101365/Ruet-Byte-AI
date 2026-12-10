// Soffit: plain WebGL2 gradient, one fullscreen triangle. Settings are the shipped values;
// colours are read from the --gl-* tokens so they follow the site theme.
export const CONFIG = {
  scale: 0.2, speed: 0.33, tilt: 2.96, rock: 0.3, horizon: 0.15, breathe: 0.12, spread: -2.03,
  curve: 3.14, direct: 0.6, bounce: 0.64, bounceCurve: 2.2, spillCentre: 0.12, spillWidth: 1.91,
  spillFloor: 0.66, amount: 0.47, warp: 2.83, warpScale: 1.2, flow: 0.2, roughness: 0.53,
  lacunarity: 2.23, motes: 0.074, moteScale: 18, ambient: 0.16, contrast: 2.98, midpoint: 0.78,
  sink: 0.1, glow: 0.29, grain: 0, grainAnim: 0, dither: 1.11, vignette: 0.07, steer: -0.24,
  lift: 0.09, sweep: 0.32, cursor: 1, parallax: 0.01, maxDpr: 1,
}
const COLORS = { bgColor: '--gl-bg', colorA: '--gl-a', colorB: '--gl-b', colorC: '--gl-c', colorD: '--gl-d' }

const VERT = `#version 300 es
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`

const FRAG = `#version 300 es
precision highp float;
out vec4 fragColor;

uniform vec2  iResolution;
uniform float iTime;
uniform vec2  iMouse;
uniform float uScale;

uniform vec3  uBg, uColorA, uColorB, uColorC, uColorD;
uniform float uSpeed, uTilt, uRock, uHorizon, uBreathe, uSpread, uCurve, uDirect;
uniform float uBounce, uBounceCurve;
uniform float uSpillCentre, uSpillWidth, uSpillFloor;
uniform float uAmount, uWarp, uWarpScale, uFlow, uRoughness, uLacunarity, uMotes, uMoteScale;
uniform float uAmbient, uContrast, uMidpoint, uSink, uGlow;
uniform float uGrain, uDither, uVignette;
uniform float uSteer, uLift, uSweep, uParallax;

#define OCTAVES 4

vec2 hash2(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
}

float snoise(vec2 p) {
  const float K1 = 0.366025404, K2 = 0.211324865;
  vec2 i = floor(p + (p.x + p.y) * K1);
  vec2 a = p - i + (i.x + i.y) * K2;
  float m = step(a.y, a.x);
  vec2 o = vec2(m, 1.0 - m);
  vec2 b = a - o + K2;
  vec2 c = a - 1.0 + 2.0 * K2;
  vec3 h = max(0.5 - vec3(dot(a, a), dot(b, b), dot(c, c)), 0.0);
  vec3 n = h * h * h * h * vec3(dot(a, hash2(i)), dot(b, hash2(i + o)), dot(c, hash2(i + 1.0)));
  return dot(n, vec3(70.0));
}

float fbm(vec2 p) {
  float v = 0.0, amp = 0.5;
  for (int i = 0; i < OCTAVES; i++) {
    v += amp * snoise(p);
    p *= uLacunarity;
    amp *= uRoughness;
  }
  return v;
}

vec3 ramp4(float t) {
  vec3 c = mix(uColorA, uColorB, smoothstep(0.00, 0.36, t));
  c = mix(c, uColorC, smoothstep(0.32, 0.70, t));
  c = mix(c, uColorD, smoothstep(0.66, 1.00, t));
  return c;
}

float triDither(vec2 fc) {
  float a = fract(sin(dot(fc, vec2(12.9898, 78.233))) * 43758.5453);
  float b = fract(sin(dot(fc + 17.0, vec2(12.9898, 78.233))) * 43758.5453);
  return (a + b - 1.0) / 255.0;
}

uniform float uGrainAnim;
float houseGrain(vec2 fc) {
  uvec2 q = uvec2(fc) * uvec2(1597334677u, 3812015801u)
          + uint(floor(iTime * 24.0 * uGrainAnim)) * 2654435769u;
  uint n = q.x ^ q.y; n = n * 1664525u + 1013904223u; n ^= n >> 16u; n *= 2246822519u; n ^= n >> 13u;
  float a = float(n & 0xffffu) / 65535.0;
  n *= 3266489917u; n ^= n >> 16u;
  float b = float(n & 0xffffu) / 65535.0;
  return a + b - 1.0;
}
void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * iResolution) / iResolution.y;
  uv *= uScale;
  vec2 iM = iMouse * uScale;
  float t = iTime * uSpeed;

  vec2 p = uv - iM * uParallax;

  float tilt = uTilt + sin(t * 0.13) * uRock + iM.x * uSteer;
  vec2 dir = vec2(cos(tilt), sin(tilt));
  float axis = dot(p, dir);
  float across = dot(p, vec2(-dir.y, dir.x));

  vec2 q = vec2(fbm(p * uWarpScale + vec2(0.0, t * uFlow)),
                fbm(p * uWarpScale + vec2(5.2, 1.3) - t * uFlow * 0.7));
  float air = fbm(p + uWarp * q + vec2(t * 0.12, -t * 0.09)) * 0.5 + 0.5;

  float horizon = uHorizon + sin(t * 0.09 + 2.1) * uBreathe - iM.y * uLift;
  float alt = clamp(0.5 + (axis - horizon) * uSpread + (air - 0.5) * uAmount, 0.0, 1.0);

  float ac = (across - uSpillCentre - iM.x * uSweep) / max(0.05, uSpillWidth);
  float spill = mix(uSpillFloor, 1.0, exp(-ac * ac));

  float direct = pow(alt, max(0.05, uCurve)) * uDirect * spill;
  float bounce = uBounce * pow(1.0 - alt, max(0.05, uBounceCurve));

  float f = uAmbient + direct + bounce;
  f += uMotes * snoise(p * uMoteScale + vec2(-t * 0.5, t * 0.35)) * 0.5 * alt;

  f = clamp((f - uMidpoint) * uContrast + 0.5, 0.0, 1.0);

  vec3 col = ramp4(f);
  col += uColorD * uGlow * pow(f, 4.0);
  col = mix(uBg, col, smoothstep(0.0, max(0.01, uSink), f) * 0.90 + 0.10);

  col *= 1.0 - uVignette * dot(uv, uv);
  { float hgL = clamp(dot(col, vec3(0.299, 0.587, 0.114)), 0.0, 1.0);
    col += houseGrain(gl_FragCoord.xy) * uGrain * mix(1.0, 4.0 * hgL * (1.0 - hgL), 0.6); }
  col += triDither(gl_FragCoord.xy) * uDither;

  fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}`

const hexToVec3 = (hex) => { const n = parseInt(hex.trim().slice(1), 16); return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255] }
const uName = (k) => (k === 'bgColor' ? 'uBg' : 'u' + k[0].toUpperCase() + k.slice(1))

// Starts the gradient on `canvas`. Returns a stop function, or null when WebGL2 is unavailable.
// `onLost` runs if the GPU context is lost later, so the caller can show the CSS fallback.
export function startGradient(canvas, onLost) {
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance' })
  if (!gl) return null
  const compile = (type, src) => {
    const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh)
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh))
    return sh
  }
  const program = gl.createProgram()
  const vs = compile(gl.VERTEX_SHADER, VERT), fs = compile(gl.FRAGMENT_SHADER, FRAG)
  gl.attachShader(program, vs); gl.attachShader(program, fs)
  gl.linkProgram(program)
  gl.deleteShader(vs); gl.deleteShader(fs)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program))
  gl.useProgram(program)
  const vao = gl.createVertexArray()
  gl.bindVertexArray(vao)
  let dead = false

  const LOC = {}
  const loc = (n) => (n in LOC ? LOC[n] : (LOC[n] = gl.getUniformLocation(program, n)))
  const u1f = (n, v) => gl.uniform1f(loc(n), v)
  const u2f = (n, x, y) => gl.uniform2f(loc(n), x, y)

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, CONFIG.maxDpr)
    const w = Math.max(1, Math.round(innerWidth * dpr)), h = Math.max(1, Math.round(innerHeight * dpr))
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h }
    gl.viewport(0, 0, w, h)
    u2f('iResolution', w, h)
  }
  function applyColors() {
    const cs = getComputedStyle(document.documentElement)
    for (const [k, v] of Object.entries(COLORS)) gl.uniform3f(loc(uName(k)), ...hexToVec3(cs.getPropertyValue(v)))
  }
  for (const [k, v] of Object.entries(CONFIG)) if (k !== 'cursor' && k !== 'maxDpr') u1f(uName(k), v)
  applyColors(); resize()

  const mouse = { x: 0, y: 0, ax: 0, ay: 0, tx: 0, ty: 0 }
  let clock = 0, prevT = performance.now(), raf = 0
  const draw = () => { if (dead) return; u1f('iTime', clock); u2f('iMouse', mouse.x, mouse.y); gl.drawArrays(gl.TRIANGLES, 0, 3) }

  let resizeQueued = false
  const onResize = () => { if (resizeQueued) return; resizeQueued = true; rz = requestAnimationFrame(() => { resizeQueued = false; if (!dead) { resize(); draw() } }) }
  let rz = 0
  const lost = (e) => { e.preventDefault(); dead = true; onLost?.() }
  canvas.addEventListener('webglcontextlost', lost)
  const aim = (e) => { mouse.tx = (e.clientX / innerWidth - 0.5) * (innerWidth / innerHeight); mouse.ty = 0.5 - e.clientY / innerHeight }
  addEventListener('resize', onResize, { passive: true })
  addEventListener('pointermove', aim, { passive: true })
  addEventListener('pointerdown', aim, { passive: true })

  const html = document.documentElement
  const motion = matchMedia('(prefers-reduced-motion: reduce)')
  const still = () => motion.matches || html.classList.contains('still')
  const themeWatch = new MutationObserver(() => { applyColors(); draw() })
  themeWatch.observe(html, { attributes: true, attributeFilter: ['data-theme', 'class'] })

  function frame(now) {
    raf = requestAnimationFrame(frame)
    const raw = now - prevT; prevT = now
    if (document.hidden || still()) return // reduced motion and "still" keep the last frame
    const ms = raw > 50 ? 50 : raw < 4.167 ? 4.167 : raw
    const s = ms > 36.7 ? 2.2 : ms * 0.06
    clock += ms * 0.001
    const kLead = 0.105 * s, kBody = 0.043 * s
    mouse.ax += (mouse.tx - mouse.ax) * kLead; mouse.ay += (mouse.ty - mouse.ay) * kLead
    mouse.x += (mouse.ax - mouse.x) * kBody; mouse.y += (mouse.ay - mouse.y) * kBody
    draw()
  }
  draw()
  raf = requestAnimationFrame(frame)

  return () => {
    dead = true; cancelAnimationFrame(raf); cancelAnimationFrame(rz); themeWatch.disconnect()
    canvas.removeEventListener('webglcontextlost', lost)
    removeEventListener('resize', onResize); removeEventListener('pointermove', aim); removeEventListener('pointerdown', aim)
    gl.deleteVertexArray(vao); gl.deleteProgram(program) // no loseContext: StrictMode remounts reuse this canvas's context
  }
}
