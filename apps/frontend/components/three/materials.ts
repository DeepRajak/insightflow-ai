import { Color, DoubleSide, PlaneGeometry, ShaderMaterial, Vector2, Vector4, type Texture } from "three"

/**
 * Print, not plastic. Tone comes from engraved hatching instead of lights:
 * tops are bare paper, fronts are solid ink, flanks are ruled lines, and cast shadows are
 * ruled onto the page. Colours are written straight out in sRGB so paper matches the CSS paper.
 */
const raw = (hex: string) => {
  const n = parseInt(hex.slice(1), 16)
  return new Color().setRGB(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255)
}
// setRGB above assumes linear working space, and nothing converts on the way out, so values pass through.
const PAPER = raw("#FAF7F2")
/** Fades end in the page colour itself, so read it from the page. */
export function matchPaper() {
  const rgb = getComputedStyle(document.body).backgroundColor.match(/[\d.]+/g)
  if (rgb && rgb.length >= 3) PAPER.setRGB(+rgb[0] / 255, +rgb[1] / 255, +rgb[2] / 255)
}
const CARD = raw("#FFFEFB")
const INK = raw("#0A0A0A")
const RED = raw("#D2391E")

const LINES = /* glsl */ `
  uniform vec4 uVeil; // strength, 1 when the caption sits on top instead of left, canvas size in px
  // Clears the side of the picture where the caption is printed.
  float veil() {
    vec2 at = gl_FragCoord.xy / uVeil.zw;
    float left = 1.0 - smoothstep(0.37, 0.52, at.x);
    float above = smoothstep(0.545, 0.61, at.y);
    return uVeil.x * mix(left, above, uVeil.y);
  }
  // Ruled line with soft edges. Falls back to its average tone when lines get finer than a pixel.
  float ruled(float c, float duty) {
    float w = fwidth(c);
    float d = abs(fract(c) - 0.5) * 2.0;
    float line = 1.0 - smoothstep(duty - w * 1.6, duty + w * 1.6, d);
    return mix(line, duty, smoothstep(0.28, 0.7, w));
  }
`

const INSTANCE = /* glsl */ `
  attribute vec4 aLook; // red, fade, cut, unused
`

export type Veil = { value: Vector4 }

export function makeBlockMaterial(uVeil: Veil) {
  return new ShaderMaterial({
    uniforms: {
      uVeil,
      uPaper: { value: PAPER }, uCard: { value: CARD }, uInk: { value: INK }, uRed: { value: RED },
      uFog: { value: new Vector2(17, 30) },
      uDpr: { value: 1 },
    },
    vertexShader: /* glsl */ `
      ${INSTANCE}
      varying vec3 vLocal; varying vec3 vSize; varying vec3 vNormalW; varying vec3 vWorld;
      varying vec4 vLook; varying float vDist;
      void main() {
        vSize = vec3(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz), length(instanceMatrix[2].xyz));
        vLocal = position + 0.5;
        vNormalW = normal;
        vLook = aLook;
        vec4 world = instanceMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        vec4 view = viewMatrix * world;
        vDist = -view.z;
        gl_Position = projectionMatrix * view;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uPaper; uniform vec3 uCard; uniform vec3 uInk; uniform vec3 uRed;
      uniform vec2 uFog; uniform float uDpr;
      varying vec3 vLocal; varying vec3 vSize; varying vec3 vNormalW; varying vec3 vWorld;
      varying vec4 vLook; varying float vDist;
      ${LINES}
      float edge(float l, float size) {
        float d = min(l, 1.0 - l) * size;
        float w = fwidth(l * size);
        return 1.0 - smoothstep(w * 0.7 * uDpr, w * 1.5 * uDpr, d);
      }
      float lowEdge(float l, float size) {
        float w = fwidth(l * size);
        return 1.0 - smoothstep(w * 0.7 * uDpr, w * 1.5 * uDpr, l * size);
      }
      void main() {
        vec3 n = abs(vNormalW);
        vec3 pen = mix(uInk, uRed, vLook.x);
        vec3 col;
        float line;
        if (n.y > 0.5) {
          col = uCard;
          line = max(edge(vLocal.x, vSize.x), edge(vLocal.z, vSize.z));
        } else {
          float across = n.z > 0.5 ? vLocal.x : vLocal.z;
          float acrossSize = n.z > 0.5 ? vSize.x : vSize.z;
          float run = n.z > 0.5 ? vWorld.x : vWorld.z;
          float hatch = n.z > 0.5
            ? mix(1.0, ruled((run + vWorld.y) * 9.0, 0.62), vLook.x)
            : ruled((vWorld.y - run * 0.35) * 13.0, mix(0.56, 0.3, vLook.x));
          col = mix(uCard, pen, hatch);
          float low = lowEdge(vLocal.y, vSize.y) * vLook.z;
          float high = lowEdge(1.0 - vLocal.y, vSize.y);
          // On solid ink a cut has to be drawn in paper to show.
          col = mix(col, uCard, low * (1.0 - vLook.x) * step(0.01, vWorld.y) * n.z);
          line = max(edge(across, acrossSize), high);
        }
        col = mix(col, pen, line);
        float fog = smoothstep(uFog.x, uFog.y, vDist) * 0.94;
        col = mix(col, uPaper, 1.0 - (1.0 - vLook.y) * (1.0 - fog) * (1.0 - veil()));
        gl_FragColor = vec4(col, 1.0);
      }`,
  })
}

/** The same boxes, pressed flat along the light so they fall on the page as ruled shadow. */
export function makeShadowMaterial(uVeil: Veil) {
  return new ShaderMaterial({
    uniforms: { uVeil, uPaper: { value: PAPER }, uInk: { value: INK }, uFog: { value: new Vector2(15, 27) } },
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
    side: DoubleSide,
    vertexShader: /* glsl */ `
      ${INSTANCE}
      varying vec3 vWorld; varying vec4 vLook; varying float vDist; varying float vLift;
      void main() {
        vec4 world = instanceMatrix * vec4(position, 1.0);
        vLift = instanceMatrix[3].y - length(instanceMatrix[1].xyz) * 0.5;
        world.x += world.y * 0.42;
        world.z -= world.y * 0.2;
        world.y = 0.003;
        vWorld = world.xyz; vLook = aLook;
        vec4 view = viewMatrix * world;
        vDist = -view.z;
        gl_Position = projectionMatrix * view;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uPaper; uniform vec3 uInk; uniform vec2 uFog;
      varying vec3 vWorld; varying vec4 vLook; varying float vDist; varying float vLift;
      ${LINES}
      void main() {
        float tone = 0.07 + ruled(vWorld.z * 11.0, 0.3) * 0.32;
        tone *= (1.0 - smoothstep(uFog.x, uFog.y, vDist)) * (1.0 - vLook.y) * (1.0 - veil());
        tone *= 1.0 - smoothstep(0.0, 6.0, vLift) * 0.9;
        gl_FragColor = vec4(mix(uPaper, uInk, tone), 1.0);
      }`,
  })
}

/** Ledger rules on the page, fading out well before the plane ends. */
export function makeGroundMaterial(uVeil: Veil) {
  return new ShaderMaterial({
    uniforms: { uVeil, uInk: { value: INK } },
    transparent: true,
    depthWrite: false,
    vertexShader: /* glsl */ `
      varying vec3 vWorld;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        gl_Position = projectionMatrix * viewMatrix * world;
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 uInk; varying vec3 vWorld;
      ${LINES}
      void main() {
        float c = (vWorld.z - 0.33) / 2.1;
        float w = fwidth(c);
        float rule = 1.0 - smoothstep(w * 0.6, w * 1.4, abs(fract(c + 0.5) - 0.5));
        float fade = 1.0 - smoothstep(7.0, 19.0, length((vWorld.xz - vec2(-3.0, 0.0)) * vec2(0.85, 1.35)));
        gl_FragColor = vec4(uInk, rule * fade * 0.2 * (1.0 - veil()));
      }`,
  })
}

/** Ink impression left on the page by a stamp. */
export function makeStampMaterial(map: Texture) {
  return new ShaderMaterial({
    uniforms: { uMap: { value: map }, uInk: { value: INK }, uShow: { value: 0 } },
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -1,
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D uMap; uniform vec3 uInk; uniform float uShow; varying vec2 vUv;
      void main() { gl_FragColor = vec4(uInk, texture2D(uMap, vUv).a * uShow * 0.92); }`,
  })
}

/** A strip of paper feeding up out of the page, with a curl at the free end. */
export function makeReceiptMaterial(map: Texture, height: number) {
  return new ShaderMaterial({
    uniforms: { uMap: { value: map }, uPrint: { value: 0 }, uH: { value: height }, uInk: { value: INK }, uPaper: { value: PAPER } },
    side: DoubleSide,
    vertexShader: /* glsl */ `
      uniform float uPrint; uniform float uH;
      varying vec2 vUv; varying float vY; varying float vCurl;
      void main() {
        vUv = uv;
        vec3 p = position;
        p.y = (uv.y - 1.0 + uPrint) * uH;
        float k = clamp(p.y / uH, 0.0, 1.0);
        // Tight curl while it is short, relaxing as the strip gets its full length.
        float curl = mix(1.5, 0.5, uPrint);
        p.z -= curl * k * k + sin(k * 3.1416) * 0.12;
        vY = p.y; vCurl = curl * k;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D uMap; uniform vec3 uInk; uniform vec3 uPaper;
      varying vec2 vUv; varying float vY; varying float vCurl;
      void main() {
        if (vY < 0.0) discard;
        // Torn-off top edge.
        float tooth = abs(fract(vUv.x * 26.0) - 0.5) * 0.012;
        if (vUv.y > 1.0 - tooth) discard;
        vec3 col = gl_FrontFacing ? texture2D(uMap, vUv).rgb : uPaper * 0.93;
        col *= 1.0 - vCurl * 0.05;
        float side = min(vUv.x, 1.0 - vUv.x);
        float w = fwidth(vUv.x);
        float top = 1.0 - tooth - vUv.y;
        float wy = fwidth(vUv.y);
        float line = max(1.0 - smoothstep(w * 0.8, w * 1.8, side), 1.0 - smoothstep(wy * 0.8, wy * 1.8, top));
        col = mix(col, uInk, line);
        gl_FragColor = vec4(col, 1.0);
      }`,
  })
}

export const makeReceiptGeometry = (w: number, h: number) => new PlaneGeometry(w, h, 1, 48)
