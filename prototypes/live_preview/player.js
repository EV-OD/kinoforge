// Plays an exported film live, in time with its sound. Plants are drawn as copies; every frame only the copies the camera can see are sent to the GPU.
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { Pass, FullScreenQuad } from 'three/addons/postprocessing/Pass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js'

const $ = id => document.getElementById(id)
const q = new URLSearchParams(location.search)
const film = (q.get('film') || 'jungle').replace(/[^\w-]/g, ''), base = `./data/${film}/`
const t0 = performance.now()
const get = async (n, kind) => { const x = await fetch(base + n); if (!x.ok) throw Error(`${n} is missing. Export the film first, see README.md`); return x[kind]() }
async function big(n) {  // with progress
  const x = await fetch(base + n), all = +x.headers.get('Content-Length'), out = new Uint8Array(all), rd = x.body.getReader()
  let at = 0
  for (;;) { const { done, value } = await rd.read(); if (done) return out.buffer; out.set(value, at); at += value.length; $('load').value = at / all * .8 }
}
const fail = e => { $('name').textContent = 'The preview could not start'; $('what').textContent = e.message; $('load').hidden = true; throw e }
const [doc, bin, edit, sound] = await Promise.all([get('scene.json', 'json'), big('data.bin'), get('edit.json', 'json'), get('sound.m4a', 'blob')]).catch(fail)
const opts = { cull: true, lod: true }
const kinds = { float32: Float32Array, uint32: Uint32Array, uint8: Uint8Array, int8: Int8Array }
const arr = ([at, n, kind]) => new kinds[kind](bin, at, n)

const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: q.has('shots') })
renderer.shadowMap.enabled = true
renderer.shadowMap.type = THREE.PCFShadowMap
renderer.info.autoReset = false
$('stage').prepend(renderer.domElement)
const scene = new THREE.Scene()
const camera = new THREE.PerspectiveCamera(50, 16 / 9, .04, 140)
camera.up.set(0, 0, 1)

// ---- mist, the same rule as in the film's materials
const fog = { density: { value: .05 }, low: { value: new THREE.Color() }, high: { value: new THREE.Color() }, time: { value: 0 } }
const noise = `
float h3(vec3 p){ p = fract(p * .3183099 + .1); p *= 17.; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float n3(vec3 x){ vec3 i = floor(x), f = fract(x); f = f * f * (3. - 2. * f);
  return mix(mix(mix(h3(i), h3(i + vec3(1,0,0)), f.x), mix(h3(i + vec3(0,1,0)), h3(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(h3(i + vec3(0,0,1)), h3(i + vec3(1,0,1)), f.x), mix(h3(i + vec3(0,1,1)), h3(i + vec3(1,1,1)), f.x), f.y), f.z); }`
const fogGLSL = `
  float fd = max(length(vW - cameraPosition) - 3., 0.);
  float flow = exp(-1.5 * max(vW.z, 0.)) * smoothstep(-1., -.1, vW.z) * (.25 + .5 * n3(vW * .32 + vec3(0, 0, fT)));
  float fa = 1. - exp(-fd * fD * (1. + 3.2 * flow));
  gl_FragColor.rgb = mix(gl_FragColor.rgb, mix(fL, fH, clamp((vW.z + .5) / 11.5, 0., 1.)), fa);`

// ---- materials
const loader = new THREE.TextureLoader()
const pics = []
const tex = (n, colour) => {
  const t = loader.load(base + n, () => {}); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 4; t.flipY = true
  if (colour) t.colorSpace = THREE.SRGBColorSpace
  pics.push(t); return t
}
const triplanar = `
vec4 tri(sampler2D m, vec3 p, vec3 n){ vec3 w = pow(abs(n), vec3(6.)); w /= w.x + w.y + w.z;
  return texture2D(m, p.yz) * w.x + texture2D(m, p.xz) * w.y + texture2D(m, p.xy) * w.z; }`
const ramp = (name, el) => `vec3 ${name}(float x){ vec3 c = vec3(${el[0].slice(1).map(v => v.toFixed(4))}); ${el.slice(1).map((e, i) => `c = mix(c, vec3(${e.slice(1).map(v => v.toFixed(4))}), clamp((x - ${el[i][0].toFixed(4)}) / ${(e[0] - el[i][0]).toFixed(4)}, 0., 1.));`).join(' ')} return c; }`
const v3 = a => `vec3(${a.map(v => v.toFixed(4))})`
const GROW = 'attribute float along; attribute vec3 core; uniform float grow;\n'
const grown = soft => `#include <begin_vertex>\n transformed = mix(core, transformed, smoothstep(0., ${soft.toFixed(4)}, grow - along));`
function beam(d) {  // a sunbeam: a soft cone, brightest where you look through its middle
  return new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.FrontSide, uniforms: { power: { value: d.power }, tint: { value: new THREE.Color(...d.beam) } },
    vertexShader: 'varying vec3 n, e; varying vec2 u; void main(){ u = uv; vec4 p = viewMatrix * modelMatrix * instanceMatrix * vec4(position, 1.); e = -p.xyz; n = (viewMatrix * modelMatrix * instanceMatrix * vec4(normal, 0.)).xyz; gl_Position = projectionMatrix * p; }',
    fragmentShader: 'varying vec3 n, e; varying vec2 u; uniform float power; uniform vec3 tint; void main(){ float f = abs(dot(normalize(n), normalize(e))); gl_FragColor = vec4(tint * power * pow(f, 2.6) * pow(max(u.y, 0.), 1.3), 1.); }' })
}
const uses = doc.materials.map(() => [])  // every three.js material made from one of the film's materials
function material(d, id, growth) {
  if (d.beam) { const m = beam(d); uses[id].push(m); return m }
  const L = d.layers || [], a = L[0], over = L.slice(1)
  const flat = !a && !d.bake, own = d.name.startsWith('Tara') || d.name.startsWith('Jugnu')
  const m = new THREE.MeshStandardMaterial({ color: new THREE.Color(...(flat ? d.color : [1, 1, 1])), roughness: d.rough ?? .7, metalness: 0, side: d.leaf || d.hair ? THREE.DoubleSide : THREE.FrontSide })
  if (d.emit) m.emissive.setRGB(...d.emit)
  if (d.tint && a) m.color.setScalar(d.tint[2])
  if (d.bake || d.paint) m.vertexColors = true
  if (d.glass) m.roughness = .1
  if (d.alpha) { m.transparent = true; m.opacity = d.alpha; m.depthWrite = false; m.side = THREE.DoubleSide }
  if (a && !a.box) { m.map = tex(a.map, true); m.map.repeat.setScalar(a.scale); if (a.alpha) { m.alphaMap = tex(a.alpha); m.alphaMap.repeat.setScalar(a.scale); m.alphaTest = .45 }
    if (a.normal) { m.normalMap = tex(a.normal); m.normalMap.repeat.setScalar(a.scale) } }
  const u = {}
  if (a?.box) { u.tA = { value: tex(a.map, true) }; u.sA = { value: a.scale }; if (a.normal) u.nA = { value: tex(a.normal) } }
  over.forEach((b, i) => { u['tB' + i] = { value: tex(b.map, true) } })
  const kids = d.leaf && !d.hair
  m.onBeforeCompile = s => {
    Object.assign(s.uniforms, u, { under, fD: fog.density, fL: fog.low, fH: fog.high, fT: fog.time })
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vW; varying vec3 vO; varying vec3 vN; varying vec3 vNw; varying float vR;')
      .replace('#include <project_vertex>', `#include <project_vertex>
        vec4 ww = vec4(transformed, 1.); vO = position; vN = normal; vNw = normal; vR = .5;
        #ifdef USE_INSTANCING
          ww = instanceMatrix * ww; vNw = normalize(mat3(instanceMatrix) * normal); vR = fract(sin(dot(instanceMatrix[3].xy, vec2(12.9, 78.2))) * 43758.5);
        #endif
        vW = (modelMatrix * ww).xyz;`)
    if (growth) { s.uniforms.grow = growth.now; s.vertexShader = GROW + s.vertexShader.replace('#include <begin_vertex>', grown(growth.soft)) }
    if (d.bake) s.vertexShader = s.vertexShader.replace('#include <color_vertex>', '#include <color_vertex>\n vColor.rgb *= vColor.rgb;')  // stored as square roots
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying vec3 vW; varying vec3 vO; varying vec3 vN; varying vec3 vNw; varying float vR; uniform float fD, fT, under; uniform vec3 fL, fH;
        ${a?.box ? 'uniform sampler2D tA; uniform float sA;' : ''} ${u.nA ? 'uniform sampler2D nA;' : ''} ${over.map((_, i) => `uniform sampler2D tB${i};`).join(' ')}
        ${noise} ${triplanar} ${d.rim ? ramp('heat', d.rim) : ''} ${d.core ? ramp('heat', d.core) : ''}`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
        ${d.rim ? 'totalEmissiveRadiance *= heat(1. - abs(dot(normal, normalize(vViewPosition))) + .5 * n3(vO * 9.));' : ''} ${d.core ? `totalEmissiveRadiance *= heat(length(vO * ${v3(d.core_scale)} + ${v3(d.core_at)}));` : ''}`)
      .replace('#include <color_fragment>', d.paint ? '' : '#include <color_fragment>').replace('#include <map_fragment>', `#include <map_fragment>
        ${a?.box ? 'diffuseColor.rgb *= tri(tA, vO * sA, vN).rgb;' : ''}
        ${over.map((b, i) => `{ float w = ${b.mask.paint ? `vColor.${{ Red: 'r', Green: 'g', Blue: 'b' }[b.mask.paint]} * vColor.${{ Red: 'r', Green: 'g', Blue: 'b' }[b.mask.paint]}` : '(vNw.z * .5 + .5)'} + .9 * (n3(vO * ${b.mask.noise.toFixed(3)}) * .65 + n3(vO * ${(b.mask.noise * 2.1).toFixed(3)}) * .35 - .5);
          diffuseColor.rgb = mix(diffuseColor.rgb, tri(tB${i}, vO * ${b.scale.toFixed(4)}, vN).rgb, clamp((w - ${b.mask.from.toFixed(3)}) / ${(b.mask.to - b.mask.from).toFixed(3)}, 0., 1.)); }`).join('\n')}
        ${kids ? 'diffuseColor.rgb *= .78 + .44 * vR;' : ''}`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        ${u.nA ? `{ vec3 t = tri(nA, vO * sA, vN).xyz * 2. - 1.; vec3 ax = normalize(abs(vN.z) > .7 ? vec3(1, 0, 0) : vec3(0, 0, 1)); vec3 tt = normalize(cross(vN, ax)), bb = cross(vN, tt);
          normal = normalize(normal + (viewMatrix * vec4(tt * t.x + bb * t.y, 0.)).xyz * .8); }` : ''}`)
      .replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
        ${kids ? 'reflectedLight.directDiffuse += diffuseColor.rgb * .10 * (sunC * max(dot(-normal, (viewMatrix * vec4(sunD, 0.)).xyz), 0.));' : ''}`)
      .replace('#include <aomap_fragment>', `#include <aomap_fragment>
        ${own ? '' : 'reflectedLight.directDiffuse *= under; reflectedLight.directSpecular *= under * .5;'}
        reflectedLight.indirectDiffuse *= mix(.30, 1., smoothstep(-.05, 1.6, vW.z)); reflectedLight.indirectSpecular *= mix(.2, 1., smoothstep(0., 1.6, vW.z));`)
      .replace('#include <opaque_fragment>', '#include <opaque_fragment>\n' + (d.nofog ? '' : fogGLSL))
    if (kids) { Object.assign(s.uniforms, { sunC, sunD }); s.fragmentShader = s.fragmentShader.replace('uniform vec3 fL', 'uniform vec3 sunC, sunD, fL') }
  }
  m.customProgramCacheKey = () => JSON.stringify([d.name, L.length, !!growth, m.vertexColors])
  uses[id].push(m); return m
}
const under = { value: .7 }  // plants shade each other more than the few shadow maps can show; matched, like the numbers for air, glow and tone, over all 38 shots of the jungle film
const sunC = { value: new THREE.Color() }, sunD = { value: new THREE.Vector3() }
const mats = doc.materials.map((d, i) => material(d, i))
doc.character.forEach(p => p.groups.forEach(x => { mats[x[2]].side = THREE.DoubleSide }))  // some parts are modelled inside out, which Blender forgives

// ---- meshes
function geometry(p) {
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(arr(p.pos), 3))
  g.setAttribute('normal', new THREE.BufferAttribute(arr(p.nor), 4, true))
  g.setAttribute('uv', new THREE.BufferAttribute(arr(p.uv), 2))
  if (p.color) g.setAttribute('color', new THREE.BufferAttribute(arr(p.color), 4, true))
  g.setIndex(new THREE.BufferAttribute(arr(p.index), 1))
  p.groups.forEach(([a, n], i) => g.addGroup(a, n, i))
  g.boundingSphere = new THREE.Sphere(new THREE.Vector3(...p.mid), p.rad)
  return g
}
const gm = p => { const l = p.groups.map(x => mats[x[2]]); if (!p.color && p.groups.some(x => doc.materials[x[2]].bake)) return l.map(m => { if (!m.vertexColors) return m; const c = m.clone(), i = mats.indexOf(m); c.vertexColors = false; c.onBeforeCompile = m.onBeforeCompile; c.customProgramCacheKey = () => m.customProgramCacheKey() + 'plain'; uses[i].push(c); return c }); return l }

const fields = []  // every group of copies: all their matrices, and one drawable per level of detail
for (const x of doc.instances) {
  const M = doc.meshes[x.mesh], m = arr(x.m), n = x.n, c = new Float32Array(n * 4), v = new THREE.Vector3(), mm = new THREE.Matrix4()
  for (let i = 0; i < n; i++) { mm.fromArray(m, i * 16); v.set(...M.lods[0].mid).applyMatrix4(mm); c.set([v.x, v.y, v.z, M.lods[0].rad * mm.getMaxScaleOnAxis()], i * 4) }
  const lods = M.lods.map(p => { const o = new THREE.InstancedMesh(geometry(p), gm(p), n); o.frustumCulled = false; o.castShadow = o.receiveShadow = true; o.instanceMatrix.setUsage(THREE.DynamicDrawUsage); scene.add(o); return o })
  fields.push({ set: x.set, n, m, c, lods, tris: M.lods.map(p => p.tris) })
}
const put12 = (to, i, a, j) => {  // 12 numbers in the file, 16 in a matrix
  const k = i * 16; to[k] = a[j]; to[k + 1] = a[j + 1]; to[k + 2] = a[j + 2]; to[k + 3] = 0; to[k + 4] = a[j + 3]; to[k + 5] = a[j + 4]; to[k + 6] = a[j + 5]; to[k + 7] = 0
  to[k + 8] = a[j + 6]; to[k + 9] = a[j + 7]; to[k + 10] = a[j + 8]; to[k + 11] = 0; to[k + 12] = a[j + 9]; to[k + 13] = a[j + 10]; to[k + 14] = a[j + 11]; to[k + 15] = 1
}
const byMesh = new Map()  // moving things that share a shape (the fireflies) are one drawable
doc.moving.forEach(x => { const k = x.mesh + (x.shadow ? 's' : ''); byMesh.set(k, [...(byMesh.get(k) || []), { ...x, m: arr(x.m) }]) })
const movers = [...byMesh.values()].map(list => {
  const p = doc.meshes[list[0].mesh].lods[0], o = new THREE.InstancedMesh(geometry(p), gm(p), list.length)
  o.frustumCulled = false; o.castShadow = list[0].shadow; o.receiveShadow = true; scene.add(o); return { o, list }
})
const growers = doc.growing.map(x => {
  const now = { value: 0 }, g = geometry(x), growth = { now, soft: x.soft }
  g.setAttribute('along', new THREE.BufferAttribute(arr(x.along), 1)); g.setAttribute('core', new THREE.BufferAttribute(arr(x.core), 3))
  const o = new THREE.Mesh(g, x.groups.map(y => material(doc.materials[y[2]], y[2], growth)))
  o.frustumCulled = false; o.castShadow = x.shadow; o.receiveShadow = true; o.matrixAutoUpdate = false
  o.customDepthMaterial = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking })
  o.customDepthMaterial.onBeforeCompile = s => { s.uniforms.grow = now; s.vertexShader = GROW + s.vertexShader.replace('#include <begin_vertex>', grown(x.soft)) }
  scene.add(o); return { o, now, x, m: arr(x.m), grow: arr(x.grow) }
})

// ---- the character: bone matrices come straight from the film
const boneFrames = arr(doc.bone_frames), nb = doc.bones
const bones = Array.from({ length: nb }, () => { const b = new THREE.Bone(); b.matrixAutoUpdate = b.matrixWorldAutoUpdate = false; return b })
const skeleton = new THREE.Skeleton(bones, bones.map(() => new THREE.Matrix4()))
const actors = doc.character.map(p => {
  const g = geometry(p)
  g.setAttribute('skinIndex', new THREE.BufferAttribute(arr(p.joint), 4))
  const w = arr(p.weight)  // rounded to bytes: give back what was lost, or parts far from the middle of the world tear away
  for (let i = 0; i < w.length; i += 4) w[i] += 255 - w[i] - w[i + 1] - w[i + 2] - w[i + 3]
  g.setAttribute('skinWeight', new THREE.BufferAttribute(w, 4, true))
  if (p.morphs?.length) { g.morphAttributes.position = p.morphs.map(m => new THREE.BufferAttribute(arr(m), 3)); g.morphTargetsRelative = true }
  const o = new THREE.SkinnedMesh(g, gm(p)); o.bindMode = 'detached'; o.bind(skeleton, new THREE.Matrix4()); o.frustumCulled = false; o.castShadow = o.receiveShadow = true
  scene.add(o); return { o, v: p.morph_values && arr(p.morph_values) }
})

// ---- light
const LF = arr(doc.light_frames), LW = 19, NL = doc.lights.length
const lit = (f, i) => { const p = (f * NL + i) * LW; return LF[p + 16] + LF[p + 17] + LF[p + 18] }
const sun = new THREE.DirectionalLight(), sunI = doc.lights.findIndex(l => l.type === 'SUN')
sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .02; sun.shadow.radius = 3
Object.assign(sun.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 50 }); scene.add(sun, sun.target)
// a fixed row of lamps that the film's lamps take turns in: a new number of lamps would mean compiling every material again
const spot = cast => {
  const o = new THREE.SpotLight(0xffffff, 1, 0, 1.3, 1, 2); scene.add(o, o.target)
  if (cast) { o.castShadow = true; o.shadow.mapSize.set(1024, 1024); o.shadow.bias = -.002; o.shadow.normalBias = .03; o.shadow.radius = 5; o.shadow.camera.near = .3; o.shadow.camera.far = 40; o.shadow.autoUpdate = false }
  return o
}
const wide = [spot(true), spot(true)], small = [spot(false), spot(false), spot(false), spot(false)]
const dots = [0, 1, 2, 3].map(() => { const o = new THREE.PointLight(); scene.add(o); return o })
let used = []  // [{ o, i }] lamps of the current shot
const skyF = arr(doc.sky)
const sky = new THREE.Mesh(new THREE.SphereGeometry(100, 24, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, uniforms: { a: { value: new THREE.Color() }, b: { value: new THREE.Color() } },
  vertexShader: 'varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
  fragmentShader: 'varying vec3 d; uniform vec3 a, b; void main(){ gl_FragColor = vec4(mix(a, b, clamp((normalize(d).z + .06) / .48, 0., 1.)), 1.); }' }))
sky.frustumCulled = false; sky.renderOrder = -1; scene.add(sky)
const bright = f => { let s = .0001; for (let i = 0; i < 6; i++) s += skyF[f * 6 + i]; return s }
const paint = f => { sky.material.uniforms.a.value.fromArray(skyF, f * 6); sky.material.uniforms.b.value.fromArray(skyF, f * 6 + 3) }
const pmrem = new THREE.PMREMGenerator(renderer), airs = new Map(), look = { air: .9 }
function air(n) {  // light from the sky, made once per shot from its brightest moment and dimmed from there
  if (!airs.has(n)) {
    const s = doc.shots[n], f = [s.from, (s.from + s.to) >> 1, s.to - 1].reduce((a, b) => bright(b) > bright(a) ? b : a), w = new THREE.Scene(), k = sky.clone()
    paint(f); k.position.set(0, 0, 0); w.add(k); airs.set(n, { t: pmrem.fromScene(w, 0, .1, 200).texture, v: bright(f) })
  }
  return airs.get(n)
}

// ---- finishing: lens blur, glow, film tone, soft dark corners
const quadV = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }'
class Lens extends Pass {  // draws the scene, then blurs what is out of focus
  constructor() {
    super()
    this.target = new THREE.WebGLRenderTarget(16, 9, { type: THREE.HalfFloatType, samples: 4, depthTexture: new THREE.DepthTexture(16, 9, THREE.UnsignedIntType) })
    this.u = { c: { value: this.target.texture }, z: { value: this.target.depthTexture }, near: { value: camera.near }, far: { value: camera.far }, sharp: { value: 1 }, k: { value: 0 }, big: { value: .03 } }
    this.quad = new FullScreenQuad(new THREE.ShaderMaterial({ uniforms: this.u, depthTest: false, depthWrite: false, vertexShader: quadV, fragmentShader: `varying vec2 vUv; uniform sampler2D c, z; uniform float near, far, sharp, k, big;
      float dist(vec2 p){ float d = texture2D(z, p).r; return near * far / (far - d * (far - near)); }
      float coc(float d){ return clamp(k * (d - sharp) / d * .5, -big, big); }
      void main(){ vec4 me = texture2D(c, vUv); if (k <= 0.) { gl_FragColor = me; return; }
        float r = coc(dist(vUv)), R = abs(r); vec2 as = vec2(9. / 16., 1.);
        for (int i = 0; i < 8; i++) { float a = float(i) * .7854; float q = coc(dist(vUv + vec2(cos(a), sin(a)) * as * big * .6)); if (q < 0.) R = max(R, -q); }
        if (R < .0008) { gl_FragColor = me; return; }
        vec3 s = me.rgb; float w = 1., o = 6.2832 * fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715))));
        for (int i = 0; i < 30; i++) { float t = sqrt((float(i) + .5) / 30.) * R, a = float(i) * 2.39996 + o; vec2 p = vUv + vec2(cos(a), sin(a)) * as * t;
          float q = coc(dist(p)); float m = q > r ? min(abs(q), max(abs(r), .0005)) : abs(q);
          float g = smoothstep(t - .0015, t + .0005, m); s += min(texture2D(c, p).rgb, vec3(12.)) * g; w += g; }
        gl_FragColor = vec4(s / w, 1.); }` }))
  }
  setSize(w, h) { this.target.setSize(w, h) }
  render(r, to) { r.setRenderTarget(this.target); r.render(scene, camera); r.setRenderTarget(this.renderToScreen ? null : to); this.quad.render(r) }
}
const lens = new Lens(), comp = new EffectComposer(renderer, new THREE.WebGLRenderTarget(16, 9, { type: THREE.HalfFloatType }))
const bloom = new UnrealBloomPass(new THREE.Vector2(16, 9), .05, .1, 1)
const tone = new ShaderPass({ uniforms: { tDiffuse: { value: null }, toneMappingExposure: { value: 2 ** doc.exposure * .71 }, power: { value: 1.21 }, sat: { value: 1.22 }, light: { value: 1 } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
  fragmentShader: `varying vec2 vUv; uniform sampler2D tDiffuse; uniform float power, sat, light;
${THREE.ShaderChunk.tonemapping_pars_fragment}
    void main(){ vec3 c = AgXToneMapping(texture2D(tDiffuse, vUv).rgb);
      vec2 p = (vUv - .5) / .5; c *= mix(1., .72, smoothstep(.55, 1.45, length(p)));
      c = pow(max(c, 0.), vec3(1. / 2.2)); c = .5 * pow(c / .5, vec3(power)); c = mix(vec3(dot(c, vec3(.2126, .7152, .0722))), c, sat); gl_FragColor = vec4(clamp(c, 0., 1.) * light, 1.); }` })
comp.addPass(lens); comp.addPass(bloom); comp.addPass(tone)
if (q.get('fx') === '0') bloom.enabled = false

function size() {
  const v = $('view').getBoundingClientRect(), w = Math.max(160, Math.floor(Math.min(v.width, v.height * 16 / 9))), h = w * 9 / 16
  const px = q.has('w') ? +q.get('w') / w : Math.min(devicePixelRatio, 1280 / w)
  $('stage').style.width = w + 'px'; $('stage').style.height = h + 'px'
  renderer.setPixelRatio(px); renderer.setSize(w, h); comp.setPixelRatio(px); comp.setSize(w, h); dirty = true
}
let dirty = true
new ResizeObserver(size).observe($('view'))

// ---- one frame
const CW = 19, camF = arr(doc.camera), fogF = arr(doc.fog), orbit = new OrbitControls(camera, renderer.domElement)
orbit.enabled = false
const frustum = new THREE.Frustum(), pv = new THREE.Matrix4(), S = new THREE.Sphere()
const stat = { copies: 0, all: 0, tris: 0, full: 0, calls: 0, cpu: 0 }
function visible() {
  pv.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse); frustum.setFromProjectionMatrix(pv)
  const { cull, lod } = opts, here = doc.shots[shot].set, e = camera.matrixWorld.elements, F = 1 / Math.tan(camera.fov * Math.PI / 360)
  stat.copies = stat.all = stat.full = 0
  for (const f of fields) {
    const k = f.lods.map(() => 0)
    if (f.set === here) for (let i = 0; i < f.n; i++) {
      const j = i * 4, x = f.c[j], y = f.c[j + 1], z = f.c[j + 2], r = f.c[j + 3], d = Math.hypot(x - e[12], y - e[13], z - e[14])
      stat.all++; stat.full += f.tris[0]
      if (cull) { S.center.set(x, y, z); S.radius = r + (d < 9 ? 1.2 : 0); if (!frustum.intersectsSphere(S)) continue }  // near things may still throw a shadow in
      let l = 0
      if (lod) { const big = r * F / Math.max(d - r, .05); l = big > .30 ? 0 : big > .09 ? 1 : 2; if (cull && big < .004) continue; l = Math.min(l, f.lods.length - 1) }
      f.lods[l].instanceMatrix.array.set(f.m.subarray(i * 16, i * 16 + 16), k[l]++ * 16); stat.copies++
    }
    f.lods.forEach((o, l) => { o.count = k[l]; o.visible = k[l] > 0; if (k[l]) { o.instanceMatrix.clearUpdateRanges(); o.instanceMatrix.addUpdateRange(0, k[l] * 16); o.instanceMatrix.needsUpdate = true } })
  }
}
const M4 = new THREE.Matrix4(), D = new THREE.Vector3(), glows = Object.entries(doc.glows).map(([i, v]) => ({ list: uses[i], d: doc.materials[i], v: arr(v) }))
let shot = 0, setDrawn = null
const shotAt = f => { let i = doc.shots.length - 1; while (i && doc.shots[i].from > f) i--; return i }
function lamp({ o, i }, f) {
  const p = (f * NL + i) * LW, k = o.isPointLight ? 1 / (4 * Math.PI) : 1 / Math.PI
  M4.fromArray(LF, p); M4.decompose(o.position, o.quaternion, o.scale); o.scale.setScalar(1)
  o.color.setRGB(LF[p + 16] * k, LF[p + 17] * k, LF[p + 18] * k)
  if (o.isSpotLight) { o.target.position.set(0, 0, -1).applyQuaternion(o.quaternion).add(o.position); o.quaternion.identity() }
}
function enter(n, f) {  // a new shot: hand out the lamps, and draw the shadows of the big ones again if the place changed
  shot = n
  const s = doc.shots[n], on = doc.lights.map((l, i) => ({ l, i })).filter(({ l, i }) => l.type !== 'SUN' && [0, .25, .5, .75, 1].some(t => lit(Math.floor(s.from + (s.to - 1 - s.from) * t), i) > 0))
  const areas = on.filter(x => x.l.type !== 'POINT'), back = areas.filter(x => /^(Rim|Back)/.test(x.l.name)), rest = areas.filter(x => !back.includes(x)), pts = on.filter(x => x.l.type === 'POINT')
  used = []
  for (const [slots, list] of [[wide, back], [small, rest], [dots, pts]]) slots.forEach((o, j) => { o.color.setRGB(0, 0, 0); if (list[j]) used.push({ o, i: list[j].i }) })
  small.forEach((o, j) => { o.visible = o.target.visible = rest.length > 1 || j === 0 })
  scene.environment = air(n).t
  if (s.set === setDrawn) return
  setDrawn = s.set
  used.forEach(x => lamp(x, f))
  const c = opts.cull; opts.cull = false; visible(); opts.cull = c
  const cast = [...actors, ...movers, ...growers].map(x => { const k = x.o.castShadow; x.o.castShadow = false; return () => { x.o.castShadow = k } })  // only what never moves
  wide.forEach(o => { o.shadow.needsUpdate = true }); scene.updateMatrixWorld(); renderer.setRenderTarget(tiny); renderer.render(scene, camera); renderer.setRenderTarget(null); cast.forEach(x => x())
}
const tiny = new THREE.WebGLRenderTarget(4, 4)
function draw(f) {
  const a = performance.now()
  if (!$('free').checked) {
    M4.fromArray(camF, f * CW); M4.decompose(camera.position, camera.quaternion, camera.scale); camera.fov = camF[f * CW + 16] * 180 / Math.PI; camera.updateProjectionMatrix()
    lens.u.sharp.value = camF[f * CW + 17]; lens.u.k.value = camF[f * CW + 18]
  } else lens.u.k.value = 0
  camera.updateMatrixWorld()
  bones.forEach((b, i) => put12(b.matrixWorld.elements, 0, boneFrames, (f * nb + i) * 12))
  actors.forEach(({ o, v }) => { if (v) { const n = o.morphTargetInfluences.length; for (let i = 0; i < n; i++) o.morphTargetInfluences[i] = v[f * n + i] } })
  movers.forEach(({ o, list }) => { let k = 0; for (const x of list) if (f >= x.from && f < x.to) put12(o.instanceMatrix.array, k++, x.m, x.n > 1 ? (f - x.from) * 12 : 0); o.count = k; o.visible = k > 0; o.instanceMatrix.needsUpdate = true })
  growers.forEach(({ o, now, x, m, grow }) => { now.value = grow[f]; o.visible = f >= x.from && f < x.to && grow[f] > .001; if (o.visible) { put12(o.matrix.elements, 0, m, x.n > 1 ? (f - x.from) * 12 : 0); o.matrixWorldNeedsUpdate = true } })
  glows.forEach(({ list, d, v }) => { const p = f * 6; for (const m of list) if (d.beam) m.uniforms.power.value = v[p]; else { m.emissive.setRGB(v[p], v[p + 1], v[p + 2]); if (!d.layers?.length && !d.bake) m.color.setRGB(v[p + 3], v[p + 4], v[p + 5]) } })
  const n = shotAt(f); if (n !== shot || !setDrawn) enter(n, f)
  used.forEach(x => lamp(x, f))
  { const p = (f * NL + sunI) * LW; M4.fromArray(LF, p); M4.decompose(sun.position, sun.quaternion, sun.scale); sun.scale.setScalar(1); sun.color.setRGB(LF[p + 16], LF[p + 17], LF[p + 18])
    D.set(0, 0, 1).applyQuaternion(sun.quaternion); sunD.value.copy(D); sunC.value.copy(sun.color)
    const c = P.set(0, 0, -4).applyQuaternion(camera.quaternion).add(camera.position); c.set(Math.round(c.x * 40) / 40, Math.round(c.y * 40) / 40, 1); sun.target.position.copy(c); sun.position.copy(c).addScaledVector(D, 25); sun.quaternion.identity() }
  fog.density.value = fogF[f * 7]; fog.low.value.setRGB(fogF[f * 7 + 1], fogF[f * 7 + 2], fogF[f * 7 + 3]); fog.high.value.setRGB(fogF[f * 7 + 4], fogF[f * 7 + 5], fogF[f * 7 + 6]); fog.time.value = (doc.first + f) / 190
  sky.position.copy(camera.position); paint(f); scene.environmentIntensity = look.air * bright(f) / air(n).v
  tone.uniforms.light.value = 1 - (edit.dark[f] || 0)
  visible()
  renderer.info.reset(); comp.render()
  stat.tris = renderer.info.render.triangles; stat.calls = renderer.info.render.calls; stat.cpu = performance.now() - a
}
const P = new THREE.Vector3()

// ---- playing: the sound is the clock
const audio = new Audio(URL.createObjectURL(sound)), seek = $('seek'), last = doc.frames - 1
seek.max = last; audio.preload = 'auto'
let at = 0, shown = -1, count = 0, tick = 0, busy = false, pending = null
const clock = f => { const s = f / doc.fps; return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` }
const go = f => { at = Math.max(0, Math.min(last, Math.round(f))); audio.currentTime = (at + .01) / doc.fps; dirty = true }
const play = on => { $('start').hidden = true; if (on) { if (at >= last) go(0); audio.play() } else audio.pause() }
audio.onplay = audio.onpause = () => { $('play').textContent = audio.paused ? 'Play' : 'Pause'; tick = performance.now(); count = 0; if (audio.paused) $('fps').textContent = '' }
$('play').onclick = () => play(audio.paused)
$('go').onclick = () => play(true)
seek.oninput = () => go(+seek.value)
$('prev').onclick = () => go(doc.shots[at - doc.shots[shotAt(at)].from > doc.fps ? shotAt(at) : Math.max(0, shotAt(at) - 1)].from)
$('next').onclick = () => go(doc.shots[Math.min(doc.shots.length - 1, shotAt(at) + 1)].from)
$('volume').oninput = () => { audio.volume = +$('volume').value }
$('full').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('view').requestFullscreen()
$('free').onchange = () => { orbit.enabled = $('free').checked; D.set(0, 0, -3).applyQuaternion(camera.quaternion).add(camera.position); orbit.target.copy(D); dirty = true }
$('caps').onchange = () => { dirty = true }
addEventListener('keydown', e => {
  if (e.target.matches('textarea, input[type=range], button') && e.code !== 'BracketLeft' && e.code !== 'BracketRight' || e.target.matches('textarea') || e.metaKey || e.ctrlKey) return
  const k = { Space: () => play(audio.paused), ArrowLeft: () => go(at - doc.fps), ArrowRight: () => go(at + doc.fps), BracketLeft: () => $('prev').click(), BracketRight: () => $('next').click() }[e.code]
  if (k) { e.preventDefault(); k() }
})
doc.shots.forEach(x => { const i = document.createElement('i'); i.style.left = x.from / last * 100 + '%'; $('marks').append(i) })

// ---- the review: a verdict and a note per shot, kept in a file beside the film
const review = await fetch(base + 'review.json').then(x => x.ok ? x.json() : {}).catch(() => ({}))
review.shots ||= {}
const rows = doc.shots.map((x, i) => {
  const li = document.createElement('li'), b = document.createElement('button'), name = edit.script[i]?.title || x.name
  b.append(Object.assign(document.createElement('span'), { textContent: i + 1 }), Object.assign(document.createElement('span'), { textContent: name }), document.createElement('span'), Object.assign(document.createElement('time'), { textContent: clock(x.from) }))
  b.onclick = () => go(x.from); li.append(b); $('shots').append(li); return li
})
const mine = n => review.shots[doc.shots[n].name] ||= { verdict: '', note: '' }
function list() {
  rows.forEach((li, i) => { li.querySelector('span:nth-child(3)').className = review.shots[doc.shots[i].name]?.verdict || '' })
  const v = doc.shots.map(x => review.shots[x.name]?.verdict), good = v.filter(x => x === 'ok').length, fix = v.filter(x => x === 'fix').length
  $('count').textContent = `${good} of ${doc.shots.length} marked good${fix ? `, ${fix} to change` : ''}`
}
function save() {
  list(); clearTimeout(pending); $('saved').textContent = 'Saving'
  pending = setTimeout(() => fetch(base + 'review.json', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(review) })
    .then(x => { $('saved').textContent = x.ok ? 'Saved on this computer' : 'Not saved. Start the page with serve.py' }, () => { $('saved').textContent = 'Not saved. The preview server has stopped' }), 400)
}
document.querySelectorAll('#verdict button').forEach(b => { b.onclick = () => { const m = mine(open); m.verdict = m.verdict === b.dataset.v ? '' : b.dataset.v; panel(open); save() } })
$('note').onfocus = () => { if (!audio.paused) play(false) }
$('note').oninput = () => { mine(open).note = $('note').value; save() }
let open = -1
function panel(n) {
  const turned = open !== n; open = n
  const s = edit.script[n], m = review.shots[doc.shots[n].name] || {}
  $('shot').textContent = `${n + 1}. ${s?.title || doc.shots[n].name}`
  document.querySelectorAll('#verdict button').forEach(b => b.setAttribute('aria-pressed', String(m.verdict === b.dataset.v)))
  if (!turned) return
  $('note').value = m.note || ''; $('saved').textContent = ''
  $('script').replaceChildren(...(s?.parts || []).map(([a, b]) => { const p = document.createElement('p'); p.append(Object.assign(document.createElement('b'), { textContent: a + ' ' }), b); return p }))
  rows.forEach((li, i) => i === n ? li.setAttribute('aria-current', 'true') : li.removeAttribute('aria-current'))
  const box = $('shots'), li = rows[n]; if (li.offsetTop < box.scrollTop + box.offsetTop || li.offsetTop + li.offsetHeight > box.scrollTop + box.offsetTop + box.clientHeight) box.scrollTop = li.offsetTop - box.offsetTop - box.clientHeight / 2
}
list()

function over(f) {  // title, captions, time
  const t = edit.titles.find(x => f >= x.from && f < x.from + x.alpha.length), s = $('title').firstElementChild
  $('title').style.opacity = t ? t.alpha[f - t.from] : 0
  if (t && s.textContent !== t.text) { s.textContent = t.text; s.style.cssText = `left:${t.x * 100}%;top:${(1 - t.y) * 100}%;font-size:${t.size * 100}cqh;color:rgb(${t.color.map(c => c * 255)})` }
  const c = $('caps').checked && edit.captions.find(x => f >= x.from && f < x.to), text = c ? c.text : ''
  if ($('caption').textContent !== text) $('caption').textContent = text
  $('time').textContent = `${clock(f)} / ${clock(doc.frames)}`; seek.value = f; seek.setAttribute('aria-valuetext', clock(f))
  panel(shotAt(f))
}
function loop(t) {
  requestAnimationFrame(loop)
  if (busy) return
  if (!audio.paused) {
    let f = Math.min(last, Math.floor(audio.currentTime * doc.fps))
    if ($('loop').checked && f >= doc.shots[open].to) { go(doc.shots[open].from); f = at }
    at = f; count++
    if (t - tick > 1000) { $('fps').textContent = `${Math.min(999, count / (t - tick) * 1000).toFixed(0)} frames a second`; tick = t; count = 0 }
  }
  if (orbit.enabled) { orbit.update(); dirty = true }
  if (at === shown && !dirty) return
  shown = at; dirty = false; draw(at); over(at)
}

// ---- for measuring, from the console
const px = new Uint8Array(4)
// true cost per picture: waits for the GPU, so it does not depend on the screen's refresh rate
window.bench = async (n = 60, from = 0, to = doc.frames) => {
  busy = true; const gl = renderer.getContext(), T = []
  for (let i = 0; i < n + 6; i++) { const a = performance.now(); draw(Math.floor(from + i * (to - from) / (n + 6))); renderer.setRenderTarget(null); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); if (i >= 6) T.push(performance.now() - a); if (i % 10 === 9) await new Promise(r => setTimeout(r)) }
  busy = false; dirty = true; T.sort((x, y) => x - y)
  return { ms: +T[n >> 1].toFixed(1), slow: +T[Math.floor(n * .95)].toFixed(1), cpu: +stat.cpu.toFixed(1), mtris: +(stat.tris / 1e6).toFixed(2), calls: stat.calls, copies: stat.copies, all: stat.all, size: [renderer.domElement.width, renderer.domElement.height] }
}
let movie
window.reference = async f => {  // the same frame in data/<film>/reference.mp4
  if (!movie) { movie = document.createElement('video'); movie.muted = true; movie.src = URL.createObjectURL(await get('reference.mp4', 'blob')); await new Promise(r => { movie.onloadeddata = r }) }
  await new Promise(r => { movie.onseeked = r; movie.currentTime = (f + .5) / doc.fps }); return movie
}
// how far the picture is from the film's: average colour in a 16 x 9 grid
window.compare = async f => {
  hold(f); const g = x => { const c = document.createElement('canvas'); c.width = 16; c.height = 9; const k = c.getContext('2d'); k.imageSmoothingQuality = 'high'; k.drawImage(x, 0, 0, 16, 9); return k.getImageData(0, 0, 16, 9).data }
  const a = g(renderer.domElement), b = g(await reference(f)), mean = p => [0, 1, 2].map(k => { let s = 0; for (let i = k; i < p.length; i += 4) s += p[i]; return Math.round(s / 144) })
  let e = 0; for (let i = 0; i < a.length; i++) if (i % 4 < 3) e += Math.abs(a[i] - b[i])
  return { off: +(e / 432).toFixed(1), live: mean(a), film: mean(b) }
}
window.hold = f => { audio.pause(); $('start').hidden = true; go(f); shown = f; dirty = false; draw(f); over(f) }
window.live = { scene, renderer, camera, doc, edit, opts, stat, mats, tone, bloom, lens, fog, under, look, movers, growers, actors, get used() { return used }, go, play, audio }

await Promise.all(pics.map(t => new Promise(r => { const w = () => t.image?.complete !== false && t.image ? r() : setTimeout(w, 30); w() })))
size()
$('what').textContent = 'Getting every shot ready'
for (let i = 0; i < doc.shots.length; i++) {  // draw each shot once, so nothing stops to prepare while the film plays
  draw(doc.shots[i].from); $('load').value = .8 + .2 * (i + 1) / doc.shots.length
  if (i % 2) await new Promise(r => setTimeout(r))
}
$('name').textContent = edit.title || film; $('what').textContent = `${clock(doc.frames)}, ${doc.shots.length} shots`; $('load').hidden = true; $('go').hidden = false; $('go').focus()
at = Math.min(last, 60); draw(at); at = 0; shown = 0; dirty = false; panel(0); window.ready = performance.now() - t0
requestAnimationFrame(loop)
