// Plays one exported shot. Plants are drawn as copies; every frame only the copies the camera can see are sent to the GPU.
import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js'

const $ = id => document.getElementById(id)
const q = new URLSearchParams(location.search)
const base = `./data/${(q.get('shot') || 'in').replace(/[^\w-]/g, '')}/`
const t0 = performance.now()
const [doc, bin] = await Promise.all([fetch(base + 'scene.json').then(r => r.json()), fetch(base + 'data.bin').then(r => r.arrayBuffer())])
const kinds = { float32: Float32Array, uint32: Uint32Array, uint8: Uint8Array, int8: Int8Array }
const arr = ([at, n, kind]) => new kinds[kind](bin, at, n)

const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: q.has('shots') })
renderer.shadowMap.enabled = true
renderer.shadowMap.type = THREE.PCFShadowMap
renderer.info.autoReset = false
$('view').append(renderer.domElement)
const scene = new THREE.Scene()
const camera = new THREE.PerspectiveCamera(50, 16 / 9, .03, 120)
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
function material(d) {
  const L = d.layers || [], a = L[0], over = L.slice(1)
  const flat = !a && !d.bake
  const m = new THREE.MeshStandardMaterial({ color: new THREE.Color(...(flat ? d.color : [1, 1, 1])), roughness: d.rough ?? .7, metalness: 0, side: d.leaf || d.hair ? THREE.DoubleSide : THREE.FrontSide })
  if (d.emit) m.emissive.setRGB(...d.emit)
  if (d.tint && a) m.color.setScalar(d.tint[2])
  if (d.bake || d.paint) m.vertexColors = true
  if (d.glass) m.roughness = .1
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
    if (d.bake) s.vertexShader = s.vertexShader.replace('#include <color_vertex>', '#include <color_vertex>\n vColor.rgb *= vColor.rgb;')  // stored as square roots
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying vec3 vW; varying vec3 vO; varying vec3 vN; varying vec3 vNw; varying float vR; uniform float fD, fT, under; uniform vec3 fL, fH;
        ${a?.box ? 'uniform sampler2D tA; uniform float sA;' : ''} ${u.nA ? 'uniform sampler2D nA;' : ''} ${over.map((_, i) => `uniform sampler2D tB${i};`).join(' ')}
        ${noise} ${triplanar}`)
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
        ${d.name.startsWith('Tara') || d.name.startsWith('Jugnu') ? '' : 'reflectedLight.directDiffuse *= under; reflectedLight.directSpecular *= under * .5;'}
        reflectedLight.indirectDiffuse *= mix(.30, 1., smoothstep(-.05, 1.6, vW.z)); reflectedLight.indirectSpecular *= mix(.2, 1., smoothstep(0., 1.6, vW.z));`)
      .replace('#include <opaque_fragment>', '#include <opaque_fragment>\n' + fogGLSL)
    if (kids) { Object.assign(s.uniforms, { sunC, sunD }); s.fragmentShader = s.fragmentShader.replace('uniform vec3 fL', 'uniform vec3 sunC, sunD, fL') }
  }
  m.customProgramCacheKey = () => JSON.stringify([d.name, L.length])
  return m
}
const under = { value: .5 }  // plants shade each other more than the few shadow maps can show; matched by eye and number to the film's frame
const sunC = { value: new THREE.Color() }, sunD = { value: new THREE.Vector3() }
const mats = doc.materials.map(material)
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
const gm = p => { const l = p.groups.map(x => mats[x[2]]); if (!p.color && p.groups.some(x => doc.materials[x[2]].bake)) return l.map(m => { const c = m.clone(); c.vertexColors = false; c.onBeforeCompile = m.onBeforeCompile; c.customProgramCacheKey = m.customProgramCacheKey; return c }); return l }

const fields = []  // every group of copies: all their matrices, and one drawable per level of detail
for (const x of doc.instances) {
  const M = doc.meshes[x.mesh], m = arr(x.m), n = x.n, c = new Float32Array(n * 4), v = new THREE.Vector3(), mm = new THREE.Matrix4()
  for (let i = 0; i < n; i++) { mm.fromArray(m, i * 16); v.set(...M.lods[0].mid).applyMatrix4(mm); c.set([v.x, v.y, v.z, M.lods[0].rad * mm.getMaxScaleOnAxis()], i * 4) }
  const lods = M.lods.map(p => { const o = new THREE.InstancedMesh(geometry(p), gm(p), n); o.frustumCulled = false; o.castShadow = o.receiveShadow = true; o.instanceMatrix.setUsage(THREE.DynamicDrawUsage); scene.add(o); return o })
  fields.push({ here: x.here, n, m, c, lods, tris: M.lods.map(p => p.tris) })
}
const byMesh = new Map()  // moving things that share a shape (the fireflies) are one drawable too
doc.moving.forEach(x => byMesh.set(x.mesh, [...(byMesh.get(x.mesh) || []), { m: arr(x.m), n: x.n }]))
const movers = [...byMesh].map(([k, list]) => { const p = doc.meshes[k].lods[0], o = new THREE.InstancedMesh(geometry(p), gm(p), list.length); o.frustumCulled = false; scene.add(o); return { o, list } })

// ---- the character: bone matrices come straight from the film
const boneFrames = arr(doc.bone_frames), nb = doc.bones
const bones = Array.from({ length: nb }, () => { const b = new THREE.Bone(); b.matrixAutoUpdate = b.matrixWorldAutoUpdate = false; return b })
const skeleton = new THREE.Skeleton(bones, bones.map(() => new THREE.Matrix4()))
const actors = doc.character.map(p => {
  const g = geometry(p)
  g.setAttribute('skinIndex', new THREE.BufferAttribute(arr(p.joint), 4))
  g.setAttribute('skinWeight', new THREE.BufferAttribute(arr(p.weight), 4, true))
  if (p.morphs?.length) { g.morphAttributes.position = p.morphs.map(m => new THREE.BufferAttribute(arr(m), 3)); g.morphTargetsRelative = true }
  const o = new THREE.SkinnedMesh(g, gm(p)); o.bindMode = 'detached'; o.bind(skeleton, new THREE.Matrix4()); o.frustumCulled = false; o.castShadow = o.receiveShadow = true
  scene.add(o); return { o, v: p.morph_values && arr(p.morph_values) }
})

// ---- light
const LF = arr(doc.light_frames), LW = 19
const lamps = doc.lights.map((l, i) => {
  let on = 0
  for (let f = 0; f < doc.frames; f++) for (let k = 0; k < 3; k++) on = Math.max(on, LF[(f * doc.lights.length + i) * LW + 16 + k])
  if (!on) return null
  const o = l.type === 'SUN' ? new THREE.DirectionalLight() : l.type === 'POINT' ? new THREE.PointLight() : new THREE.SpotLight(0xffffff, 1, 0, 1.3, 1, 2)
  if (l.type === 'SUN') { o.castShadow = true; o.shadow.mapSize.set(2048, 2048); o.shadow.bias = -.0006; o.shadow.normalBias = .02; o.shadow.radius = 3; Object.assign(o.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 50 }); scene.add(o.target) }
  if (o.isSpotLight) scene.add(o.target)
  return { l, i, o }
}).filter(Boolean)
// lamps of far-off sets add cost and no light
const P = new THREE.Vector3()
const near = lamps.filter(({ l, i }) => l.type === 'SUN' || P.fromArray(LF, i * LW + 12).distanceTo(new THREE.Vector3().fromArray(arr(doc.camera), 12)) < 25)
near.forEach(x => scene.add(x.o))
// big lamps shine through the plants: their shadows are drawn once per shot, because plants stand still
const once = near.filter(x => x.o.isSpotLight && x.l.name !== 'Key').map(x => x.o)
once.forEach(o => { o.castShadow = true; o.shadow.mapSize.set(1024, 1024); o.shadow.bias = -.002; o.shadow.normalBias = .03; o.shadow.radius = 5; o.shadow.camera.near = .3; o.shadow.camera.far = 40; o.shadow.autoUpdate = false })
const settle = () => { const a = $('cull').checked, on = actors.map(x => x.o.castShadow); $('cull').checked = false; actors.forEach(x => { x.o.castShadow = false }); once.forEach(o => { o.shadow.needsUpdate = true }); draw(Math.floor(at)); actors.forEach((x, i) => { x.o.castShadow = on[i] }); $('cull').checked = a }
const sky = new THREE.Mesh(new THREE.SphereGeometry(60, 24, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, fog: false, uniforms: { a: { value: new THREE.Color(...doc.sky[0]) }, b: { value: new THREE.Color(...doc.sky[1]) } },
  vertexShader: 'varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
  fragmentShader: 'varying vec3 d; uniform vec3 a, b; void main(){ gl_FragColor = vec4(mix(a, b, clamp((normalize(d).z + .06) / .48, 0., 1.)), 1.); }' }))
sky.frustumCulled = false; sky.renderOrder = -1
{ const s = new THREE.Scene(); s.add(sky.clone()); scene.environment = new THREE.PMREMGenerator(renderer).fromScene(s, 0, .1, 100).texture }
scene.add(sky)
scene.environmentIntensity = .4

// ---- finishing: glow, film tone, soft dark corners
const target = new THREE.WebGLRenderTarget(16, 9, { type: THREE.HalfFloatType, samples: 4 })
const comp = new EffectComposer(renderer, target)
const pass = new RenderPass(scene, camera), bloom = new UnrealBloomPass(new THREE.Vector2(16, 9), .35, .55, 1.0)
const tone = new ShaderPass({ uniforms: { tDiffuse: { value: null }, toneMappingExposure: { value: 2 ** doc.exposure * .88 }, power: { value: 1.35 }, sat: { value: 1.05 } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
  fragmentShader: `varying vec2 vUv; uniform sampler2D tDiffuse; uniform float power, sat;
${THREE.ShaderChunk.tonemapping_pars_fragment}
    void main(){ vec3 c = AgXToneMapping(texture2D(tDiffuse, vUv).rgb);
      vec2 p = (vUv - .5) / .5; c *= mix(1., .72, smoothstep(.55, 1.45, length(p)));
      c = pow(max(c, 0.), vec3(1. / 2.2)); c = .5 * pow(c / .5, vec3(power)); c = mix(vec3(dot(c, vec3(.2126, .7152, .0722))), c, sat); gl_FragColor = vec4(clamp(c, 0., 1.), 1.); }` })
comp.addPass(pass); comp.addPass(bloom); comp.addPass(tone)
if (q.get('fx') === '0') bloom.enabled = false

function size() {
  const w = Math.min(innerWidth, (innerHeight - 58) * 16 / 9), h = w * 9 / 16
  const px = q.has('w') ? +q.get('w') / w : Math.min(devicePixelRatio, 1280 / w)
  renderer.setPixelRatio(px); renderer.setSize(w, h); comp.setPixelRatio(px); comp.setSize(w, h)
}
addEventListener('resize', size); size()

// ---- one frame
const camF = arr(doc.camera), fogF = arr(doc.fog), orbit = new OrbitControls(camera, renderer.domElement)
orbit.enabled = false
const frustum = new THREE.Frustum(), pv = new THREE.Matrix4(), S = new THREE.Sphere()
const stat = { copies: 0, all: 0, tris: 0, full: 0, calls: 0, cpu: 0 }
function visible() {
  pv.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse); frustum.setFromProjectionMatrix(pv)
  const cull = $('cull').checked, lod = $('lod').checked, all = $('all').checked, e = camera.matrixWorld.elements, F = 1 / Math.tan(camera.fov * Math.PI / 360)
  stat.copies = stat.all = stat.full = 0
  for (const f of fields) {
    const k = f.lods.map(() => 0)
    if (f.here || all) for (let i = 0; i < f.n; i++) {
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
const M4 = new THREE.Matrix4(), D = new THREE.Vector3()
function draw(f) {
  const a = performance.now()
  if (!$('free').checked) {
    M4.fromArray(camF, f * 17); M4.decompose(camera.position, camera.quaternion, camera.scale); camera.fov = camF[f * 17 + 16] * 180 / Math.PI; camera.updateProjectionMatrix()
  }
  camera.updateMatrixWorld()
  bones.forEach((b, i) => b.matrixWorld.fromArray(boneFrames, (f * nb + i) * 16))
  actors.forEach(({ o, v }) => { if (v) { const n = o.morphTargetInfluences.length; for (let i = 0; i < n; i++) o.morphTargetInfluences[i] = v[f * n + i] } })
  movers.forEach(({ o, list }) => { list.forEach(({ m, n }, i) => { const a = (n > 1 ? f : 0) * 16; o.instanceMatrix.array.set(m.subarray(a, a + 16), i * 16) }); o.instanceMatrix.needsUpdate = true })
  near.forEach(({ l, i, o }) => {
    const p = (f * doc.lights.length + i) * LW; M4.fromArray(LF, p); M4.decompose(o.position, o.quaternion, o.scale); o.scale.setScalar(1)
    const k = l.type === 'SUN' ? 1 : l.type === 'POINT' ? 1 / (4 * Math.PI) : 1 / Math.PI
    o.color.setRGB(LF[p + 16] * k, LF[p + 17] * k, LF[p + 18] * k); o.intensity = 1
    if (o.isSpotLight) { o.target.position.set(0, 0, -1).applyQuaternion(o.quaternion).add(o.position); o.quaternion.identity() }
    if (l.type === 'SUN') { D.set(0, 0, 1).applyQuaternion(o.quaternion); sunD.value.copy(D); sunC.value.copy(o.color)
      const c = new THREE.Vector3(0, 0, -4).applyQuaternion(camera.quaternion).add(camera.position); c.set(Math.round(c.x * 40) / 40, Math.round(c.y * 40) / 40, 1); o.target.position.copy(c); o.position.copy(c).addScaledVector(D, 25); o.quaternion.identity() }
  })
  fog.density.value = fogF[f * 7]; fog.low.value.setRGB(fogF[f * 7 + 1], fogF[f * 7 + 2], fogF[f * 7 + 3]); fog.high.value.setRGB(fogF[f * 7 + 4], fogF[f * 7 + 5], fogF[f * 7 + 6]); fog.time.value = (doc.first + f) / 190
  sky.position.copy(camera.position); sky.material.uniforms.a.value.copy(fog.low.value); sky.material.uniforms.b.value.copy(fog.high.value)
  visible()
  renderer.info.reset(); comp.render()
  stat.tris = renderer.info.render.triangles; stat.calls = renderer.info.render.calls; stat.cpu = performance.now() - a
}

// ---- playing
const seek = $('seek'); seek.max = doc.frames - 1
let playing = true, at = 0, last = 0, shown = 0, fps = 0, tick = 0, busy = false
$('play').onclick = () => { playing = !playing; $('play').textContent = playing ? 'Pause' : 'Play' }
seek.oninput = () => { at = +seek.value }
$('free').onchange = () => { orbit.enabled = $('free').checked; D.set(0, 0, -3).applyQuaternion(camera.quaternion).add(camera.position); orbit.target.copy(D) }
addEventListener('keydown', e => { if (e.code === 'Space' && e.target === document.body) { e.preventDefault(); $('play').click() } })
function loop(t) {
  requestAnimationFrame(loop)
  if (busy) return
  if (playing) at = (at + Math.min(.1, (t - last) / 1000) * doc.fps) % doc.frames
  last = t; if (orbit.enabled) orbit.update()
  draw(Math.floor(at)); seek.value = Math.floor(at); shown++
  if (t - tick > 500) { fps = shown / (t - tick) * 1000; tick = t; shown = 0
    $('info').textContent = `${fps.toFixed(0)} frames a second\n${(stat.tris / 1e6).toFixed(2)} of ${(stat.full / 1e6).toFixed(2)} million triangles\n${stat.copies} of ${stat.all} plants and stones` }
}
const px = new Uint8Array(4)
// true cost per picture: waits for the GPU, so it does not depend on the screen's refresh rate
window.bench = async (n = 60) => {
  busy = true; const gl = renderer.getContext(), T = []
  for (let i = 0; i < n + 8; i++) { const a = performance.now(); draw(Math.floor(i * doc.frames / (n + 8))); renderer.setRenderTarget(null); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); if (i >= 8) T.push(performance.now() - a); if (i % 10 === 9) await new Promise(r => setTimeout(r)) }
  busy = false; T.sort((x, y) => x - y)
  return { ms: +T[n >> 1].toFixed(1), slow: +T[Math.floor(n * .95)].toFixed(1), cpu: +stat.cpu.toFixed(1), mtris: +(stat.tris / 1e6).toFixed(2), calls: stat.calls, copies: stat.copies, all: stat.all, size: [renderer.domElement.width, renderer.domElement.height] }
}
// how far the picture is from the film's own frame: average colour in a 16 x 9 grid
window.compare = async (src = base + 'ref.png') => {
  const im = new Image(); im.src = src; await im.decode()
  const g = x => { const c = document.createElement('canvas'); c.width = 16; c.height = 9; const k = c.getContext('2d'); k.imageSmoothingQuality = 'high'; k.drawImage(x, 0, 0, 16, 9); return k.getImageData(0, 0, 16, 9).data }
  const a = g(renderer.domElement), b = g(im), part = (r0, r1, p) => { const s = [0, 0, 0]; let n = 0; for (let y = r0; y < r1; y++) for (let x = 0; x < 16; x++) { n++; for (let k = 0; k < 3; k++) s[k] += p[(y * 16 + x) * 4 + k] } return s.map(v => Math.round(v / n)) }
  let e = 0; for (let i = 0; i < a.length; i++) if (i % 4 < 3) e += Math.abs(a[i] - b[i])
  return { off: +(e / 432).toFixed(1), top: [part(0, 3, a), part(0, 3, b)], middle: [part(3, 6, a), part(3, 6, b)], bottom: [part(6, 9, a), part(6, 9, b)] }
}
window.hold = f => { playing = false; at = f; draw(f) }
window.live = { scene, renderer, camera, doc, stat, mats, tone, bloom, fog, under, near, once, settle, scene_: scene }
await Promise.all(pics.map(t => new Promise(r => { const w = () => t.image?.complete !== false && t.image ? r() : setTimeout(w, 30); w() })))
settle(); draw(0); window.ready = performance.now() - t0
requestAnimationFrame(t => { last = tick = t; loop(t) })
