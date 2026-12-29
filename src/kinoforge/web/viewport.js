import { $, post, run, h, toast } from "./lib.js";

const img = $("#frame"), cv = $("#overlay"), view = $("#view"), g = cv.getContext("2d");
const sub = (a, b) => a.map((x, i) => x - b[i]), add = (a, b, k = 1) => a.map((x, i) => x + b[i] * k);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => { const l = Math.hypot(...a) || 1; return a.map((x) => x / l); };

export const cam = { yaw: -0.75, pitch: 0.42, dist: 9, target: [0, 0, 0.8], fov: 0.7 };
export const vp = { state: null, frame: null, playing: false, onSelect: () => {}, onBone: () => {}, bone: null };
let busy = false, dirty = true, moving = 0, lastMs = 0, tiny = null;

function basis() {
  const back = [Math.cos(cam.pitch) * Math.sin(cam.yaw), -Math.cos(cam.pitch) * Math.cos(cam.yaw), Math.sin(cam.pitch)];
  const right = unit(cross([0, 0, 1], back)), up = cross(back, right);
  return { back, right, up, eye: add(cam.target, back, cam.dist) };
}
const isEdit = () => vp.state?.editor.workspace === "edit";
const throughCam = () => !isEdit() && !!vp.state?.editor.camera_view;

/** World point to overlay pixels, or null behind the camera. */
function lens() {
  const W = view.clientWidth, H = view.clientHeight;
  let b, fy, W2 = W, H2 = H, ortho = 0;
  if (throughCam()) {
    const c = vp.state.items.find((i) => i.active);
    if (!c) return null;
    const m = c.m, col = (i) => unit([m[i], m[4 + i], m[8 + i]]);
    b = { right: col(0), up: col(1), back: col(2), eye: [m[3], m[7], m[11]] };
    const [rx, ry] = vp.state.resolution, k = Math.min(W / rx, H / ry);
    W2 = rx * k; H2 = ry * k;
    if (c.lens[2] === "ORTHO") ortho = c.lens[3] / Math.max(W2, H2);
    fy = W2 / 2 / Math.tan((rx >= ry ? c.lens[0] : c.lens[1]) / 2);
    if (rx < ry) fy = H2 / 2 / Math.tan(c.lens[0] / 2);
  } else { b = basis(); fy = H / 2 / Math.tan(cam.fov / 2); }
  return {
    ...b, fy, ortho, W, H,
    to(p) {
      const d = sub(p, b.eye), z = -dot(d, b.back);
      if (z < 0.02 && !ortho) return null;
      const k = ortho ? 1 / ortho : fy / z;
      return [W / 2 + dot(d, b.right) * k, H / 2 - dot(d, b.up) * k, z];
    },
    ray(x, y) {
      const k = ortho || 1 / fy, dx = (x - W / 2) * k, dy = -(y - H / 2) * k;
      const off = add(add([0, 0, 0], b.right, dx), b.up, dy);
      return ortho ? { o: add(b.eye, off), d: b.back.map((v) => -v) } : { o: b.eye, d: unit(add(off, b.back, -1)) };
    },
  };
}

export function invalidate(interacting = false) { dirty = true; if (interacting) moving = performance.now(); draw(); pump(); }

async function pump() {
  if (busy || !dirty || !vp.state || view.offsetParent === null) return;
  const st = vp.state, edit = isEdit(), W = view.clientWidth, H = view.clientHeight;
  if (W < 20 || H < 20) return;
  if ((edit && !st.edit.strips.length) || (throughCam() && !st.camera)) { img.hidden = true; return; }
  busy = true; dirty = false;
  const live = vp.playing || performance.now() - moving < 180, heavy = st.editor.shading === "cycles" || lastMs > 220;
  const dpr = Math.min(devicePixelRatio, 2), k = live ? 0.55 : Math.min(dpr, 1.5);
  let w = W, hh = H;
  if (edit || throughCam()) { const [rx, ry] = edit ? st.edit.resolution : st.resolution, s = Math.min(W / rx, H / ry); w = rx * s; hh = ry * s; }
  const b = basis(), body = {
    w: Math.round(w * k), h: Math.round(hh * k), edit, camera: throughCam(), frame: vp.frame, samples: live ? 1 : 16, fov: cam.fov,
    shading: live && heavy ? "workbench" : st.editor.shading,
    matrix: [0, 1, 2].map((i) => [b.right[i], b.up[i], b.back[i], b.eye[i]]).concat([[0, 0, 0, 1]]),
  };
  const t = performance.now();
  try {
    const blob = await (await post("/api/view", body)).blob();
    const url = URL.createObjectURL(blob);
    await new Promise((ok) => { img.onload = img.onerror = ok; img.src = url; });
    URL.revokeObjectURL(url);
    img.hidden = false;
    if (live && !(heavy && st.editor.shading !== "workbench")) lastMs = performance.now() - t;
  } catch (e) { toast(e.message, true); }
  busy = false;
  if (live && !vp.playing && !dirty) { clearTimeout(tiny); tiny = setTimeout(() => invalidate(), 200); }
  if (dirty) pump();
}

const AX = [[1, 0, 0], [0, 1, 0], [0, 0, 1]], AXC = ["#e0625a", "#79b356", "#5b8fd6"];
const pos = (i) => [i.m[3], i.m[7], i.m[11]];
const xf = (m, p) => [0, 1, 2].map((r) => m[r * 4] * p[0] + m[r * 4 + 1] * p[1] + m[r * 4 + 2] * p[2] + m[r * 4 + 3]);
let hits = [];

export function draw() {
  const d = devicePixelRatio, W = view.clientWidth, H = view.clientHeight;
  if (cv.width !== W * d || cv.height !== H * d) { cv.width = W * d; cv.height = H * d; }
  g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, W, H); hits = [];
  const st = vp.state;
  if (!st || isEdit() || vp.playing) return;
  const L = lens(); if (!L) return;
  const line = (a, b, c, w = 1) => { const p = L.to(a), q = L.to(b); if (p && q) { g.strokeStyle = c; g.lineWidth = w; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); } };
  const seg = (a, b, c) => { for (let i = 0; i < 8; i++) line(add(a, sub(b, a), i / 8), add(a, sub(b, a), (i + 1) / 8), c); };
  if (!throughCam()) {
    const s = 10 ** Math.max(0, Math.floor(Math.log10(cam.dist / 4)));
    for (let i = -10; i <= 10; i++) if (i) { seg([i * s, -10 * s, 0], [i * s, 10 * s, 0], "#ffffff16"); seg([-10 * s, i * s, 0], [10 * s, i * s, 0], "#ffffff16"); }
    seg([-10 * s, 0, 0], [10 * s, 0, 0], "#e0625a70"); seg([0, -10 * s, 0], [0, 10 * s, 0], "#79b35670");
  }
  for (const i of st.items) {
    if (i.h) continue;
    if (throughCam() && i.n !== st.editor.selected) continue; // the framed picture stays clean
    const sel = i.n === st.editor.selected, c = sel ? "#f4c430" : "#e6e6e4", p = L.to(pos(i));
    if (i.b && sel) {
      const [x0, y0, z0, x1, y1, z1] = i.b, q = [0, 1, 2, 3, 4, 5, 6, 7].map((n) => xf(i.m, [n & 1 ? x1 : x0, n & 2 ? y1 : y0, n & 4 ? z1 : z0]));
      for (const [a, b] of [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]]) line(q[a], q[b], c);
    }
    if (i.bones) for (const [n, ...v] of i.bones) {
      const a = xf(i.m, v.slice(0, 3)), b = xf(i.m, v.slice(3)), on = sel && vp.bone === n, A = L.to(a), B = L.to(b);
      line(a, b, on ? "#f4c430" : sel ? "#fff" : "#ffffff66", on ? 4 : 2);
      if (A && B) { g.fillStyle = on ? "#f4c430" : "#ddd"; g.beginPath(); g.arc(A[0], A[1], sel ? 3 : 2, 0, 7); g.fill(); hits.push({ x: (A[0] + B[0]) / 2, y: (A[1] + B[1]) / 2, r: 11, n: i.n, bone: n, a: A, b: B }); }
    }
    if (!p) continue;
    if (i.t === "LIGHT" || i.t === "EMPTY" || (i.t === "CAMERA" && !(i.active && throughCam()))) {
      g.strokeStyle = g.fillStyle = c; g.lineWidth = 1.5; g.beginPath();
      if (i.t === "LIGHT") { g.arc(p[0], p[1], 5, 0, 7); for (let k = 0; k < 8; k++) { const t = k * Math.PI / 4; g.moveTo(p[0] + 8 * Math.cos(t), p[1] + 8 * Math.sin(t)); g.lineTo(p[0] + 11 * Math.cos(t), p[1] + 11 * Math.sin(t)); } }
      else if (i.t === "EMPTY") { g.moveTo(p[0] - 6, p[1]); g.lineTo(p[0] + 6, p[1]); g.moveTo(p[0], p[1] - 6); g.lineTo(p[0], p[1] + 6); }
      g.stroke();
      if (i.t === "CAMERA") {
        const s = cam.dist * 0.05, tx = Math.tan(i.lens[0] / 2) * s, ty = Math.tan(i.lens[1] / 2) * s;
        const q = [[-tx, -ty, -s], [tx, -ty, -s], [tx, ty, -s], [-tx, ty, -s]].map((v) => xf(i.m, v));
        q.forEach((v, k) => { line(pos(i), v, c); line(v, q[(k + 1) % 4], c); });
      }
      hits.push({ x: p[0], y: p[1], r: 12, n: i.n });
    }
    if (sel && !vp.bone && !throughCam()) {
      const o = pos(i), s = p[2] * 0.12;
      AX.forEach((a, k) => {
        const e = add(o, a, s), q = L.to(e); if (!q) return;
        line(o, e, AXC[k], 3); g.fillStyle = AXC[k]; g.beginPath(); g.arc(q[0], q[1], 5.5, 0, 7); g.fill();
        hits.unshift({ x: q[0], y: q[1], r: 11, axis: k, n: i.n, o, s });
      });
    }
  }
}

let d = null;
const at = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
const seg2 = (x, y, a, b) => { const vx = b[0] - a[0], vy = b[1] - a[1], t = Math.max(0, Math.min(1, ((x - a[0]) * vx + (y - a[1]) * vy) / (vx * vx + vy * vy || 1))); return Math.hypot(x - a[0] - t * vx, y - a[1] - t * vy); };

cv.addEventListener("pointerdown", (e) => {
  view.focus();
  const [x, y] = at(e);
  const hit = e.button === 0 && !e.altKey ? hits.find((t) => t.axis !== undefined && Math.hypot(t.x - x, t.y - y) < t.r) : null;
  d = { x, y, sx: x, sy: y, moved: false, pan: e.shiftKey || e.button === 1 || e.button === 2, gizmo: hit };
  cv.setPointerCapture(e.pointerId);
});
cv.addEventListener("pointermove", (e) => {
  if (!d) return;
  const [x, y] = at(e), dx = x - d.x, dy = y - d.y;
  if (!d.moved && Math.hypot(x - d.sx, y - d.sy) < 4) return;
  d.moved = true; d.x = x; d.y = y;
  if (d.gizmo) {
    const L = lens(), a = L.to(d.gizmo.o), b = L.to(add(d.gizmo.o, AX[d.gizmo.axis], d.gizmo.s));
    const vx = b[0] - a[0], vy = b[1] - a[1], k = (dx * vx + dy * vy) / (vx * vx + vy * vy || 1) * d.gizmo.s;
    const it = vp.state.items.find((i) => i.n === d.gizmo.n);
    it.m[3 + 4 * d.gizmo.axis] += k; draw(); return;
  }
  if (isEdit() || throughCam()) return;
  if (d.pan) { const { right, up } = basis(), k = cam.dist * Math.tan(cam.fov / 2) * 2 / view.clientHeight; cam.target = add(add(cam.target, right, -dx * k), up, dy * k); }
  else { cam.yaw -= dx * 0.008; cam.pitch = Math.max(-1.55, Math.min(1.55, cam.pitch + dy * 0.008)); }
  invalidate(true);
});
cv.addEventListener("pointerup", async (e) => {
  const s = d; d = null;
  if (!s) return;
  if (s.gizmo && s.moved) return void run("object_transform", { name: s.gizmo.n, location: pos(vp.state.items.find((i) => i.n === s.gizmo.n)), space: "world" });
  if (s.moved || isEdit() || e.button !== 0) return;
  const L = lens(); if (!L) return;
  const icon = hits.find((t) => t.axis === undefined && !t.bone && Math.hypot(t.x - s.x, t.y - s.y) < t.r)
    ?? hits.filter((t) => t.bone).map((t) => ({ ...t, q: seg2(s.x, s.y, t.a, t.b) })).filter((t) => t.q < 8).sort((a, b) => a.q - b.q)[0];
  if (icon) { vp.onSelect(icon.n); vp.onBone(icon.bone ?? null); return; }
  try { const r = await (await post("/api/pick", L.ray(s.x, s.y))).json(); vp.onBone(null); vp.onSelect(r.name); } catch (err) { toast(err.message, true); }
});
cv.addEventListener("contextmenu", (e) => e.preventDefault());
cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  if (isEdit() || throughCam()) return;
  cam.dist = Math.max(0.05, Math.min(5000, cam.dist * Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)))); invalidate(true);
}, { passive: false });
new ResizeObserver(() => invalidate()).observe(view);

export function frameSelected() {
  const st = vp.state, s = st.items.find((i) => i.n === st.editor.selected), list = s ? [s] : st.items.filter((i) => i.b && i.n !== "Floor");
  if (!list.length) return;
  const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
  for (const i of list) for (const p of i.b ? [0, 1, 2, 3, 4, 5, 6, 7].map((n) => xf(i.m, [n & 1 ? i.b[3] : i.b[0], n & 2 ? i.b[4] : i.b[1], n & 4 ? i.b[5] : i.b[2]])) : [pos(i)])
    p.forEach((v, k) => { lo[k] = Math.min(lo[k], v); hi[k] = Math.max(hi[k], v); });
  cam.target = lo.map((v, k) => (v + hi[k]) / 2);
  cam.dist = Math.min(500, Math.max(1.5, Math.hypot(...sub(hi, lo)) * 1.7));
  if (throughCam()) return;
  invalidate();
}
export const setView = (yaw, pitch) => { Object.assign(cam, { yaw, pitch }); invalidate(); };
export { h };
