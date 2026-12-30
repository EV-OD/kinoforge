import { $, h, call, run, post, toast, popup, dialog, pickFile, num, field, vec, choose } from "./lib.js";
import { voiceDialog, soundDialog, rightsDialog } from "./audio.js";
import { vp, invalidate, draw, frameSelected, setView } from "./viewport.js";
import { keyTimeline, stripTimeline } from "./timeline.js";

const SPACES = { scene: "Scene", animate: "Animate", edit: "Edit", script: "Script", tools: "Tools" };
const VIDEO = [".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"], AUDIO = [".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"], IMAGE = [".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".exr"];
const MODEL = [".glb", ".gltf", ".fbx", ".obj", ".stl", ".ply", ".abc", ".usd", ".usda", ".usdc", ".usdz", ".svg", ".bvh", ".spz", ".blend"];
let S = null, tools = [], info = null, infoKey = "", lastMsg = 0, lastPage = "", timer = null;

const sel = () => S.editor.selected, edit = () => S.editor.workspace === "edit";
const fps = () => (edit() ? S.edit.fps ?? 24 : S.fps);
const range = () => (edit() ? [1, Math.max(1, Math.round((S.edit.duration ?? 0) * fps()))] : S.frame_range);
const remember = (body) => { Object.assign(S.editor, body); render(); invalidate(); post("/api/select", body).catch((e) => toast(e.message, true)); };
const select = (n) => { if (n !== sel()) { vp.bone = null; infoKey = ""; } remember({ selected: n }); loadInfo(); };
vp.onSelect = select;
vp.onBone = (b) => { vp.bone = b; draw(); drawRight(); };

// ---- state
async function poll() {
  let rev = -1, down = false;
  for (;;) {
    try {
      const r = await fetch(`/api/state?rev=${rev}`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? "The studio stopped");
      const s = await r.json();
      if (down) { down = false; toast("Reconnected"); }
      if (s.same) continue;
      rev = s.rev; S = vp.state = s; infoKey = "";
      if (vp.frame === null || !vp.playing) vp.frame = edit() ? vp.frame ?? 1 : s.frame;
      if (s.editor.message && s.editor.message.id > lastMsg) { if (lastMsg || s.editor.message.id === rev) toast(s.editor.message.text); lastMsg = s.editor.message.id; }
      if (!tools.length || s.tool_count !== tools.length) tools = await (await fetch("/api/tools")).json();
      render(); invalidate(); loadInfo();
    } catch (e) {
      if (!down) { down = true; toast("Lost the studio. Unsaved work is kept in ~/.kinoforge/autosave. Reopen with: kinoforge app", true); }
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}
async function loadInfo() {
  const n = sel();
  if (!n || edit() || !S.items.some((i) => i.n === n)) { info = null; return drawRight(); }
  const k = `${S.rev}:${n}`;
  if (k === infoKey) return;
  infoKey = k;
  try { const r = await call("object_info", { name: n }); if (infoKey === k) { info = r; drawRight(); } } catch { info = null; }
}

// ---- playback
export function goto(f, commit = true) {
  const [a, b] = range();
  vp.frame = Math.round(Math.max(edit() ? 1 : Math.min(a, 0), Math.min(Math.max(b, a), f)));
  drawTime(); bottom?.draw(); invalidate(true);
  clearTimeout(timer);
  if (commit) timer = setTimeout(() => { if (edit()) run("frame_goto", { seconds: (vp.frame - 1) / fps() }); else run("frame_set", { frame: vp.frame }); }, 160);
}
function play(on = !vp.playing) {
  vp.playing = on;
  drawTime();
  if (!on) return goto(vp.frame);
  const [a, b] = range(), from = vp.frame >= b ? a : Math.max(a, vp.frame), t0 = performance.now();
  const tick = () => {
    if (!vp.playing) return;
    vp.frame = a + ((from - a + Math.floor((performance.now() - t0) / 1000 * fps())) % (b - a + 1));
    drawTime(); bottom?.draw(); invalidate();
    requestAnimationFrame(tick);
  };
  tick();
}
// The timeline preview is silent and skips frames to keep up. This makes a real clip, with sound, and plays it.
let watched = null;
async function watch(b) {
  play(false);
  const { playhead, ...e } = S.edit, live = e.strips.some((s) => /scene/i.test(s.type)), key = JSON.stringify([S.project, e]);
  if (live || watched?.key !== key) {
    b.disabled = true; b.textContent = "Preparing";
    let j = await run("render_video", { quality: live ? "preview" : "good" });
    while (j?.state === "running") {
      await new Promise((r) => setTimeout(r, 500));
      j = (await run("render_status", { id: j.id }))?.[0];
      if (j?.frames_total) b.textContent = `Preparing ${Math.round(100 * j.frames_done / j.frames_total)}%`;
    }
    b.disabled = false; b.textContent = "Watch";
    if (j?.state !== "done") { if (j) toast(j.error ?? "Could not prepare the film", true); return; }
    watched = { key, path: j.output };
  }
  const v = h("video", { controls: true, autoplay: true, class: "watch", src: `/media?path=${encodeURIComponent(watched.path)}` });
  const d = dialog("Watch", v);
  v.addEventListener("loadedmetadata", () => { v.currentTime = Math.min(Math.max(0, ((vp.frame ?? 1) - 1) / fps()), Math.max(0, v.duration - 1)); }, { once: true });
  (d ?? v.closest("dialog"))?.addEventListener("close", () => v.pause());
}
const clock = (f) => { const t = Math.max(0, (f - 1) / fps()), p = (n) => String(Math.floor(n)).padStart(2, "0"); return `${p(t / 60)}:${p(t % 60)}:${p(Math.round((t % 1) * fps()) % Math.round(fps()))}`; };
function drawTime() {
  const e = $("#clock"); if (!e) return;
  e.textContent = edit() ? clock(vp.frame ?? 1) : `Frame ${vp.frame}`;
  $("#play").textContent = vp.playing ? "Pause" : "Play";
}

// ---- layout
function render() {
  const w = S.editor.workspace, page = w === "script" || w === "tools";
  $("#project").textContent = (S.project ? S.project.split("/").pop().replace(".blend", "") : "Untitled") + (S.unsaved_changes ? " (edited)" : "");
  document.title = `${$("#project").textContent} - KinoForge`;
  $("#spaces").replaceChildren(...Object.entries(SPACES).map(([k, v]) => h("button", { class: k === w ? "on" : "", "aria-current": k === w ? "page" : undefined, onclick: () => { vp.playing = false; vp.frame = k === "edit" ? Math.round((S.edit.playhead ?? 0) * (S.edit.fps ?? 24)) + 1 : S.frame; remember({ workspace: k }); } }, v)));
  $("#undo").disabled = S.undo[0] <= 0; $("#redo").disabled = S.undo[0] >= S.undo[1] - 1;
  for (const s of ["#left", "#stage", "#right", "#bottom"]) $(s).hidden = page;
  $("#page").hidden = !page;
  $("#gpu").textContent = `${S.gpu.backend === "CPU" ? "CPU rendering" : `${S.gpu.backend} on ${S.gpu.devices[0]}`}`;
  const last = S.log[S.log.length - 1];
  $("#activity").textContent = last ? `${last.tool}${last.ok ? "" : " failed"}  ${last.ms} ms` : "Ready";
  $("#jobs").replaceChildren(...S.jobs.slice(-3).map((j) => h("button", { onclick: showJobs }, `${j.output.split("/").pop()}: ${j.state === "running" ? `${j.frames_done}/${j.frames_total}` : j.state}`)));
  if (page) { if (lastPage !== w) { lastPage = w; (w === "script" ? scriptPage : toolsPage)(); } return; }
  lastPage = "";
  drawBar(); drawLeft(); drawRight(); drawBottom(); hint();
}

function hint() {
  const e = $("#hint");
  const show = edit() ? !S.edit.strips.length : !S.items.length;
  if (!show && !(S.editor.camera_view && !S.camera && !edit())) return e.replaceChildren();
  if (show && edit()) e.replaceChildren(h("div", {}, "The timeline is empty. Import footage, or cut in one of your scenes."), h("div", { class: "row", style: "justify-content:center" }, h("button", { class: "primary", onclick: importMedia }, "Import media"), h("button", { onclick: (x) => addScene(x.target) }, "Add a scene")));
  else if (show) e.replaceChildren(h("div", {}, "This scene is empty."), h("div", { class: "row", style: "justify-content:center" }, h("button", { class: "primary", onclick: () => run("preset_apply", { name: "scene_starter" }) }, "Add a lit starter set"), h("button", { onclick: (x) => addMenu(x.target) }, "Add an object")));
  else e.replaceChildren(h("div", {}, "This scene has no camera."), h("button", { onclick: () => run("camera_add") }, "Add a camera"));
}

function drawBar() {
  const b = $("#viewbar");
  if (b.contains(document.activeElement) && document.activeElement.tagName === "SELECT") return;
  if (edit()) return b.replaceChildren(h("span", { class: "dim" }, `${(S.edit.resolution ?? [1920, 1080]).join(" x ")} at ${S.edit.fps ?? 24} fps`));
  b.replaceChildren(
    choose(S.scene, S.scenes.filter((s) => s !== "Edit"), (name) => run("scene_manage", { action: "switch", name }), "Scene"),
    h("button", { class: "quiet", title: "New scene", onclick: () => run("scene_manage", { action: "add", name: `Shot ${S.scenes.length + 1}` }) }, "New scene"),
    h("span", { class: "grow" }),
    h("button", { class: S.editor.camera_view ? "on" : "", title: "Look through the camera (0)", onclick: () => remember({ camera_view: !S.editor.camera_view }) }, "Camera"),
    h("button", { title: "Frame selection (F)", onclick: frameSelected }, "Frame"),
    h("button", { onclick: (e) => popup(e.target, [["Front (1)", () => setView(0, 0)], ["Right (3)", () => setView(Math.PI / 2, 0)], ["Top (7)", () => setView(0, 1.55)], ["Perspective", () => setView(-0.75, 0.42)]]) }, "View"),
    choose(S.editor.shading, [["eevee", "EEVEE preview"], ["cycles", "Cycles preview"], ["workbench", "Solid preview"]], (shading) => remember({ shading }), "Preview quality"),
  );
}

// ---- left
function addMenu(anchor) {
  const o = (shape) => () => run("object_add", { shape, location: [0, 0, shape === "plane" || shape === "grid" ? 0 : 0.5] });
  popup(anchor, ["Shapes", ...["cube", "sphere", "cylinder", "cone", "torus", "plane", "monkey", "empty"].map((s) => [s[0].toUpperCase() + s.slice(1), o(s)]),
    ["3D text", () => run("text_add", { text: "Text", location: [0, 0, 1] })], ["Character", () => run("character_create", { name: uniq("Human") })],
    "Light and camera", ["Area light", () => run("light_add", { type: "AREA" })], ["Point light", () => run("light_add", { type: "POINT" })], ["Spot light", () => run("light_add", { type: "SPOT" })], ["Sun", () => run("light_add", { type: "SUN" })], ["Camera", () => run("camera_add")],
    "2D", ["Set up a 2D canvas", () => run("canvas_2d").then(() => remember({ camera_view: true }))], ["Rectangle", () => run("shape_2d", { shape: "rect", radius: 0.2 })], ["Star", () => run("shape_2d", { shape: "star", color: "#f4c430" })], ["Flat text", () => run("text_2d", { text: "Text" })], ["Picture", async () => { const path = await pickFile({ title: "Add a picture", ext: [...IMAGE, ...VIDEO] }); if (path) run("image_plane", { path }); }],
    "Effects", ...["fire", "smoke", "fog", "clouds"].map((k) => [k[0].toUpperCase() + k.slice(1), () => run("volume_add", { kind: k })]), ...["sparks", "snow", "rain", "confetti"].map((k) => [k[0].toUpperCase() + k.slice(1), () => run("particles_emit", { preset: k })]), ["Ocean", () => run("ocean_add")],
    "Presets", ...S.presets.filter((p) => !Object.values(p.params).includes(null)).map((p) => [p.name.replaceAll("_", " "), () => run("preset_apply", { name: p.name })])]);
}
const uniq = (n) => { let k = n, i = 2; while (S.items.some((x) => x.n === k)) k = `${n} ${i++}`; return k; };
const importModel = async () => { const path = await pickFile({ title: "Import a model, mocap or drawing", ext: MODEL }); if (path) run("import_file", { path }); };

function drawLeft() {
  const L = $("#left"), top = L.scrollTop;
  if (edit()) {
    L.replaceChildren(h("div", { class: "row wrap" }, h("button", { class: "primary", onclick: importMedia }, "Import"), h("button", { onclick: (e) => popup(e.target, [
      ...["title", "lower_third", "caption", "subtitle"].map((style) => [{ title: "Title", lower_third: "Lower third", caption: "Caption", subtitle: "Subtitle" }[style], () => run("video_add_text", { text: "Your text", style, start: (vp.frame - 1) / fps() })]),
      ["Music and sound", () => soundDialog(() => (vp.frame - 1) / fps())], ["Check rights and credits", rightsDialog], ["Solid colour", () => run("video_add_color", {})], ["Scene", () => addScene(e.target)], ["Subtitles (.srt)", async () => { const path = await pickFile({ title: "Import subtitles", ext: [".srt", ".vtt"] }); if (path) run("subtitles_import", { path }); }],
      "Over the whole edit", ...["vignette", "grain", "teal_orange", "bloom"].map((effect) => [effect.replace("_", " and "), () => run("video_adjustment", { effect })])]) }, "Add")),
      h("h2", { style: "margin-top:16px" }, "Clips"),
      h("ul", { class: "tree" }, S.edit.strips.map((s) => h("li", {}, h("button", { class: s.name === S.editor.strip ? "sel" : "", onclick: () => { remember({ strip: s.name }); goto(Math.round(s.start * fps()) + 1); } }, h("span", {}, s.name), h("span", { class: "dim" }, `${s.duration.toFixed(1)}s`))))));
  } else {
    const kids = new Map(), rows = [], names = new Set(S.items.map((i) => i.n));
    for (const i of S.items) { const p = names.has(i.p) ? i.p : null; if (!kids.has(p)) kids.set(p, []); kids.get(p).push(i); }
    const walk = (p, d) => { for (const i of kids.get(p) ?? []) { rows.push(h("li", {}, h("button", { class: `${i.n === sel() ? "sel" : ""} ${i.h ? "off" : ""}`, style: `padding-left:${10 + d * 14}px`, onclick: () => select(i.n) }, h("span", {}, i.n), h("span", { class: "dim" }, KIND[i.t] ?? i.t.toLowerCase())))); walk(i.n, d + 1); } };
    walk(null, 0);
    L.replaceChildren(h("div", { class: "row wrap" }, h("button", { class: "primary", onclick: (e) => addMenu(e.target) }, "Add"), h("button", { onclick: importModel }, "Import")), h("h2", { style: "margin-top:16px" }, `Objects (${S.items.length}${S.truncated ? "+" : ""})`), h("ul", { class: "tree" }, rows));
  }
  L.scrollTop = top;
}
const KIND = { MESH: "mesh", CAMERA: "camera", LIGHT: "light", ARMATURE: "rig", FONT: "text", GREASEPENCIL: "drawing", EMPTY: "empty", CURVE: "curve", VOLUME: "volume" };

// ---- right
function drawRight() {
  const R = $("#right");
  if (!S || R.hidden || (R.contains(document.activeElement) && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName) && document.activeElement.type !== "range" && R.dataset.for === `${edit()}${sel()}${S.editor.strip}${vp.bone}`)) return;
  R.dataset.for = `${edit()}${sel()}${S.editor.strip}${vp.bone}`;
  const top = R.scrollTop;
  R.replaceChildren(...(edit() ? stripPanel() : info ? objectPanel() : scenePanel()).flat().filter(Boolean));
  R.scrollTop = top;
}

function scenePanel() {
  const set = (k) => (v) => run("scene_settings", { [k]: v });
  return [
    h("h2", {}, "Scene"),
    field("Engine", choose(S.engine, [["eevee", "EEVEE"], ["cycles", "Cycles"], ["workbench", "Workbench"]], set("engine_name"))),
    field("Samples", num(S.samples, set("samples"), { step: 1, digits: 0 })),
    field("Size", num(S.resolution[0], set("width"), { step: 2, digits: 0 }), num(S.resolution[1], set("height"), { step: 2, digits: 0 })),
    field("Frame rate", num(S.fps, set("fps"), { step: 0.1 })),
    field("Frames", num(S.frame_range[0], set("start"), { step: 0.3, digits: 0 }), num(S.frame_range[1], set("end"), { step: 0.3, digits: 0 })),
    h("h2", {}, "Look"),
    h("div", { class: "row wrap" }, h("button", { onclick: (e) => popup(e.target, S.presets.filter((p) => /^look_/.test(p.name)).map((p) => [p.name.slice(5).replaceAll("_", " "), () => run("preset_apply", { name: p.name })])) }, "Add a look"), h("button", { onclick: (e) => popup(e.target, ["bloom", "vignette", "grain", "teal_orange", "chromatic_aberration", "contrast", "saturation", "painterly", "pixelate"].map((x) => [x.replaceAll("_", " "), () => run("comp_effect", { effect: x })])) }, "Add effect"), h("button", { onclick: () => run("comp_clear") }, "Clear")),
    h("h2", {}, "Environment"),
    h("div", { class: "row wrap" }, h("button", { onclick: () => run("world_set", { sky: true }) }, "Sky"), h("button", { onclick: async () => { const hdri = await pickFile({ title: "Choose an HDRI", ext: [".hdr", ".exr"] }); if (hdri) run("world_set", { hdri }); } }, "HDRI"), h("input", { type: "color", value: "#0b0d12", style: "width:60px", "aria-label": "Background colour", onchange: (e) => run("world_set", { color: e.target.value }) })),
    h("p", { class: "dim" }, "Select an object to edit it. Drag to orbit, Shift-drag to pan, scroll to zoom."),
  ];
}

function objectPanel() {
  const i = info, name = i.name, xf = (k) => (v) => run("object_transform", { name, [k]: v }), item = S.items.find((x) => x.n === name);
  const mv = i.material_values, loc = i.location, world = !!i.parent;
  const out = [
    h("h2", {}, name),
    field("Name", h("input", { value: name, onchange: (e) => e.target.value.trim() && run("object_edit", { name, new_name: e.target.value.trim() }) })),
    field("Position", vec(loc, (v) => run("object_transform", { name, location: v, ...(world && { space: "world" }) }), { step: 0.02, label: "Position" })),
    field("Rotation", vec(i.rotation, xf("rotation"), { step: 0.5, digits: 1, label: "Rotation" })),
    field("Scale", vec(i.scale, xf("scale"), { step: 0.01, label: "Scale" })),
    h("div", { class: "row wrap" },
      h("button", { title: "Key position, rotation and scale here (I)", onclick: keySelected }, "Key"),
      h("button", { onclick: () => run("object_duplicate", { name, offset: [1, 0, 0] }) }, "Duplicate"),
      h("button", { onclick: () => run("object_edit", { name, hide: !item?.h }) }, item?.h ? "Show" : "Hide"),
      h("button", { onclick: () => run("object_delete", { names: [name] }) }, "Delete")),
  ];
  if (["MESH", "CURVE", "FONT", "META"].includes(i.type)) out.push(h("h2", {}, "Material"),
    field("Preset", choose("", [["", i.materials[0] ?? "None"], ...S.material_presets.map((m) => [m, m.replaceAll("_", " ")])], (m) => m && run("material_assign", { object: name, material: m }))),
    mv && field("Colour", h("input", { type: "color", value: mv.color, "aria-label": "Colour", onchange: (e) => run("material_set", { name: i.materials[0], color: e.target.value }) })),
    ...(mv ? ["metallic", "roughness", "transmission", "emission_strength"].map((k) => field(k === "emission_strength" ? "Glow" : k[0].toUpperCase() + k.slice(1), h("input", { type: "range", min: 0, max: k === "emission_strength" ? 30 : 1, step: 0.01, value: mv[k], "aria-label": k, onchange: (e) => run("material_set", { name: i.materials[0], [k]: +e.target.value }) }))) : []));
  if (i.type === "MESH") out.push(h("h2", {}, "Shape"), h("div", { class: "row wrap" },
    h("button", { onclick: (e) => popup(e.target, [["Smooth", "SUBSURF", { levels: 2, render_levels: 2 }], ["Bevel", "BEVEL", { width: 0.03, segments: 3 }], ["Array", "ARRAY", { count: 3 }], ["Mirror", "MIRROR"], ["Thickness", "SOLIDIFY", { thickness: 0.05 }], ["Wireframe", "WIREFRAME", { thickness: 0.02 }], ["Twist", "SIMPLE_DEFORM", { deform_method: "TWIST" }], ["Wave", "WAVE"], ["Decimate", "DECIMATE", { ratio: 0.5 }]].map(([l, type, settings]) => [l, () => run("modifier_add", { object: name, type, ...(settings && { settings }) })])) }, "Add modifier"),
    h("button", { onclick: (e) => popup(e.target, [["Falls and collides", "active"], ["Fixed collider", "passive"], ["Cloth", "cloth"], ["Soft body", "soft_body"], ["Remove physics", "remove"]].map(([l, kind]) => [l, () => run("physics_add", { object: name, kind })])) }, "Physics")),
    ...i.modifiers.map((m) => h("div", { class: "row" }, h("span", { class: "grow" }, m.name), h("button", { class: "quiet", onclick: () => run("modifier_edit", { object: name, modifier: m.name, action: "remove" }) }, "Remove"))));
  if (i.type === "LIGHT") out.push(h("h2", {}, "Light"), field("Power", num(i.energy, (v) => run("raw_set", { path: `D.objects[${JSON.stringify(name)}].data.energy`, value: v }), { step: 2, digits: 1 })), field("Colour", h("input", { type: "color", value: i.color, "aria-label": "Colour", onchange: (e) => { const c = e.target.value, l = [1, 3, 5].map((k) => (parseInt(c.slice(k, k + 2), 16) / 255) ** 2.2); run("raw_set", { path: `D.objects[${JSON.stringify(name)}].data.color`, value: l }); } })));
  if (i.type === "CAMERA") out.push(h("h2", {}, "Camera"), field("Lens (mm)", num(i.lens, (lens) => run("camera_set", { name, lens }), { step: 0.3, digits: 1 })), field("Blur (f-stop)", num(i.fstop, (fstop) => run("camera_set", { name, fstop }), { step: 0.02 })), h("div", { class: "row wrap" }, h("button", { onclick: () => run("camera_set", { name, active: true }) }, "Make active"), h("button", { onclick: () => run("camera_frame", { name }) }, "Fit everything"),
    h("button", { onclick: (e) => popup(e.target, ["orbit", "dolly_in", "dolly_out", "truck_left", "crane_up", "zoom_in", "dolly_zoom", "handheld"].map((move) => [move.replaceAll("_", " "), () => run("camera_move", { move, name })])) }, "Animate move")));
  if (i.type === "ARMATURE") out.push(...rigPanel(i, item));
  if (i.type === "GREASEPENCIL") out.push(h("h2", {}, "Drawing"), h("button", { onclick: (e) => popup(e.target, ["build", "boil", "outline", "smooth"].map((effect) => [effect, () => run("draw_effect", { drawing: name, effect })])) }, "Add effect"));
  if (i.type !== "ARMATURE") out.push(h("h2", {}, "Motion"), h("div", { class: "row wrap" }, h("button", { onclick: (e) => popup(e.target, ["pop_in", "slide_in", "drop_in", "spin", "float", "pulse", "shake", "swing", "bounce", "squash_stretch"].map((preset) => [preset.replaceAll("_", " "), () => run("motion_preset", { object: name, preset, start: vp.frame })])) }, "Add motion"), i.animated.length > 0 && h("button", { onclick: () => run("animation_clear", { target: name }) }, "Clear keys")));
  return out;
}

let pose = {};
function rigPanel(i, item) {
  const arm = i.name, b = vp.bone, out = [h("h2", {}, "Rig"), field("Bone", choose(b ?? "", [["", "Pick a bone"], ...i.bones.map((x) => x.name)], (v) => vp.onBone(v || null), "Bone"))];
  if (b) {
    const v = pose[`${arm}:${b}:${S.rev}`];
    if (!v) call("pose_get", { armature: arm, changed_only: false }).then((p) => { pose = {}; for (const [k, x] of Object.entries(p)) pose[`${arm}:${k}:${S.rev}`] = x; drawRight(); }).catch(() => {});
    else {
      const set = (o) => run("pose_set", { armature: arm, bones: { [b]: o } });
      out.push(field("Bend", vec(v.rotation, (rotation) => set({ rotation }), { step: 0.5, digits: 1, label: "Bone rotation" })), field("Offset", vec(v.location, (location) => set({ location }), { step: 0.005, label: "Bone offset" })),
        h("div", { class: "row wrap" }, h("button", { onclick: () => run("pose_set", { armature: arm, bones: { [b]: v }, frame: vp.frame }) }, "Key bone"), h("button", { onclick: () => run("pose_reset", { armature: arm, bones: [b] }) }, "Reset bone"), h("button", { onclick: () => run("ik_add", { armature: arm, bone: b }) }, "Add IK")));
    }
  }
  out.push(h("div", { class: "row wrap", style: "margin-top:8px" }, h("button", { onclick: async () => { const bones = await run("pose_get", { armature: arm, changed_only: false }); if (bones && await run("pose_set", { armature: arm, bones, frame: vp.frame })) toast(`Pose keyed at frame ${vp.frame}`); } }, "Key whole pose"), h("button", { onclick: () => run("pose_reset", { armature: arm }) }, "Rest pose"), h("button", { onclick: () => run("pose_mirror", { armature: arm }) }, "Mirror"),
    i.bones.some((x) => x.name === "thigh.L") && h("button", { onclick: (e) => popup(e.target, ["walk", "run", "sneak", "march"].map((style) => [style, () => run("walk_cycle", { armature: arm, style, start: S.frame_range[0], end: S.frame_range[1] })])) }, "Walk cycle")));
  if (i.bones.some((x) => (x.name ?? x) === "index.1.L")) {
    const line = h("textarea", { rows: 4, placeholder: 'walks to (1, -2), waves and says "Hello there!"', "aria-label": "Stage directions", style: "width:100%" });
    line.addEventListener("keydown", (e) => e.stopPropagation());
    const at = () => vp.frame;
    out.push(h("h2", {}, "Act"), line, h("div", { class: "row wrap" },
      h("button", { class: "primary", onclick: () => line.value.trim() && run("perform", { character: arm, script: line.value, start: at() }) }, "Perform"),
      h("button", { onclick: () => line.value.trim() && run("speak", { character: arm, text: line.value.replaceAll('"', ""), start: at() }) }, "Speak"),
      h("button", { onclick: () => voiceDialog(arm) }, "Voice")),
      h("div", { class: "row wrap" },
        h("button", { onclick: (e) => popup(e.target, ["neutral", "happy", "joy", "tender", "wonder", "surprised", "thinking", "determined", "mischief", "sad", "afraid", "angry", "disgusted", "sleepy"].map((expression) => [expression, () => run("face_set", { character: arm, expression, frame: at() })])) }, "Expression"),
        h("button", { onclick: (e) => popup(e.target, ["wave", "offer", "heart", "think", "shrug", "explain", "cheer", "clap", "stop", "beckon", "thumbs_up", "point_up", "plead", "hips", "gasp", "salute"].map((name) => [name.replaceAll("_", " "), () => run("gesture", { character: arm, name, start: at() })])) }, "Gesture"),
        h("button", { onclick: (e) => popup(e.target, ["jump", "crouch", "sit", "stand_up", "nod", "shake_head", "bow", "sigh", "tilt_head"].map((action) => [action.replaceAll("_", " "), () => run("body_action", { character: arm, action, start: at() })])) }, "Action")));
  }
  return out;
}

function stripPanel() {
  const s = S.edit.strips.find((x) => x.name === S.editor.strip);
  if (!s) return [h("h2", {}, "Clip"), h("p", { class: "dim" }, "Select a clip to change it. S splits at the playhead, Delete removes and closes the gap.")];
  const name = s.name, tf = (k, f = (v) => v) => (v) => run("video_transform", { name, [k]: f(v) }), at = (vp.frame - 1) / fps();
  const slide = (label, min, max, value, commit) => field(label, h("input", { type: "range", min, max, step: (max - min) / 100, value, "aria-label": label, onchange: (e) => commit(+e.target.value) }));
  const out = [h("h2", {}, name),
    field("Start (s)", num(s.start, (start) => run("video_move", { name, start }), { step: 0.02 })), field("Length (s)", num(s.duration, (d) => run("video_trim", { name, end: s.start + d, ripple: true }), { step: 0.02 })), field("Channel", num(s.channel, (channel) => run("video_move", { name, channel }), { step: 0.05, digits: 0 })),
    h("div", { class: "row wrap" }, h("button", { onclick: () => run("video_split", { name, at }) }, "Split"), h("button", { onclick: () => run("video_fade", { name, fade_in: 0.5, fade_out: 0.5 }) }, "Fade"), h("button", { onclick: () => run("video_transform", { name, mute: !s.muted }) }, s.muted ? "Unmute" : "Mute"), h("button", { onclick: () => removeStrip(true) }, "Delete"))];
  if (s.type === "TEXT") out.push(h("h2", {}, "Text"), h("textarea", { rows: 3, value: s.text, "aria-label": "Text", onkeydown: (e) => e.stopPropagation(), onchange: (e) => run("video_transform", { name, settings: { text: e.target.value } }) }));
  if (s.type === "SOUND") out.push(h("h2", {}, "Sound"), slide("Volume", 0, 2, s.volume, tf("volume")), h("button", { onclick: (e) => popup(e.target, ["normalize", "echo", "pitch", "lowpass", "highpass", "reverse"].map((effect) => [effect, () => run("video_audio_effect", { name, effect })])) }, "Add effect"));
  else {
    out.push(h("h2", {}, "Picture"), slide("Opacity", 0, 1, s.opacity ?? 1, tf("opacity")), field("Resize", num(1, tf("scale"), { step: 0.005 })), field("Blend", choose(s.blend, [...new Set([s.blend, "ALPHA_OVER", "ADD", "SCREEN", "MULTIPLY", "OVERLAY", "SOFT_LIGHT", "LIGHTEN", "DARKEN"])], tf("blend"))));
    if (["MOVIE", "SCENE", "IMAGE"].includes(s.type)) out.push(field("Speed", num(1, (factor) => run("video_speed", { name, factor }), { step: 0.01 })));
    out.push(h("div", { class: "row wrap" }, h("button", { onclick: (e) => popup(e.target, [...S.presets.filter((p) => p.name.startsWith("grade_")).map((p) => [p.name.slice(6).replaceAll("_", " "), () => run("preset_apply", { name: p.name, params: { clip: name } })]), ["Remove grade", () => run("video_grade", { name, clear: true })]]) }, "Grade"),
      h("button", { onclick: (e) => popup(e.target, ["chroma_key", "blur", "bloom", "vignette", "grain", "sharpen", "pixelate", "chromatic_aberration"].map((effect) => [effect.replaceAll("_", " "), () => run("video_effect", { name, effect })])) }, "Add effect"),
      h("button", { onclick: (e) => { const nx = S.edit.strips.filter((x) => x.start > s.start && !["SOUND", "TEXT"].includes(x.type) && !x.inputs).sort((a, b) => a.start - b.start)[0]; if (!nx) return toast("There is no clip after this one", true); popup(e.target, ["cross", "dip", "wipe", "iris", "clock"].map((kind) => [kind, () => run("video_transition", { first: name, second: nx.name, kind })])); } }, "Transition")));
  }
  return out;
}

// ---- bottom
let bottom = null, bottomKind = "";
function drawBottom() {
  const kind = edit() ? "edit" : "keys", B = $("#bottom");
  document.documentElement.style.setProperty("--bottom", kind === "edit" ? "270px" : S.editor.workspace === "animate" ? "300px" : "170px");
  if (bottomKind !== kind) {
    bottomKind = kind;
    const zoom = h("input", { type: "range", min: 0, max: 100, value: 0, style: "width:110px", "aria-label": "Timeline zoom", oninput: () => bottom.zoom(+zoom.value / 100) });
    const tools_ = kind === "edit" ? [h("button", { title: "Play the film smoothly, with sound", onclick: (e) => watch(e.currentTarget) }, "Watch"), h("button", { title: "Split at playhead (S)", onclick: split }, "Split"), h("button", { onclick: () => removeStrip(true) }, "Delete")] : [h("button", { title: "Key the selection (I)", onclick: keySelected }, "Key selection"), h("span", { class: "dim" }, "Drag a key to move it, double-click to delete it")];
    B.replaceChildren(h("div", { class: "tbar" }, h("button", { id: "play", title: "Play or pause (Space)", onclick: () => play() }, "Play"), h("button", { onclick: () => goto(range()[0]) }, "To start"), h("span", { class: "time", id: "clock" }), ...tools_, h("span", { class: "grow" }), h("span", { class: "dim" }, "Zoom"), zoom), h("div", { class: "tracks" }));
    const o = { el: B.lastChild, goto, state: () => S, range, fps };
    bottom = kind === "edit" ? stripTimeline({ ...o, select: (strip) => remember({ strip }) }) : keyTimeline(o);
  }
  drawTime(); bottom.draw();
}

// ---- actions
async function keySelected() {
  const n = sel();
  if (!n) return toast("Select an object to key", true);
  if (vp.bone) return void document.querySelectorAll("#right button").forEach((b) => b.textContent === "Key bone" && b.click());
  const i = await call("object_info", { name: n }).catch(() => null);
  if (!i) return;
  const f = vp.frame, r = await run("python", { code: `o = D.objects[${JSON.stringify(n)}]\nfor p in ("location", "rotation_euler", "scale"):\n    o.keyframe_insert(p, frame=${f})` });
  if (r) toast(`${n} keyed at frame ${f}`);
}
const split = () => (S.editor.strip ? run("video_split", { name: S.editor.strip, at: (vp.frame - 1) / fps() }) : toast("Select a clip to split", true));
const removeStrip = (ripple) => S.editor.strip && run("video_delete", { names: [S.editor.strip, ...S.edit.strips.filter((s) => s.name === `${S.editor.strip} audio`).map((s) => s.name)], ripple });
async function importMedia() {
  const path = await pickFile({ title: "Import video, sound or a picture", ext: [...VIDEO, ...AUDIO, ...IMAGE] });
  if (!path) return;
  const x = path.slice(path.lastIndexOf(".")).toLowerCase();
  run(VIDEO.includes(x) ? "video_import" : AUDIO.includes(x) ? "video_add_audio" : "video_add_image", { path });
}
const addScene = (a) => popup(a, S.scenes.filter((s) => s !== "Edit").map((scene) => [scene, () => run("video_add_scene", { scene })]));
async function save(as) {
  if (S.project && !as) return (await run("project_save")) && toast("Saved");
  const path = await pickFile({ title: "Save project", save: true, name: "untitled.blend" });
  if (path && await run("project_save", { path })) toast("Saved");
}
function guarded(then) {
  if (!S.unsaved_changes) return then();
  const d = dialog("Save your changes first?", h("p", {}, "Unsaved changes will be lost."), h("div", { class: "end" }, h("button", { onclick: () => d.close() }, "Cancel"), h("button", { onclick: () => { d.close(); then(); } }, "Discard changes"), h("button", { class: "primary", onclick: async () => { d.close(); await save(); if (!S.unsaved_changes) then(); } }, "Save")));
}

function renderDialog() {
  const src = h("select", { "aria-label": "What to render" }, (S.edit.strips.length ? [["edit", "The edit"]] : []).concat(S.scenes.filter((s) => s !== "Edit").map((s) => [s, `Scene: ${s}`])).map(([v, t]) => h("option", { value: v, selected: edit() ? v === "edit" : v === S.scene }, t)));
  const kind = h("select", { "aria-label": "Output" }, [[".mp4", "Video (MP4)"], [".mov", "Video (ProRes)"], [".webm", "Video (WebM)"], ["_####.png", "PNG sequence"], ["_####.exr", "EXR sequence"], [".png", "Still of this frame"]].map(([v, t]) => h("option", { value: v }, t)));
  const eng = h("select", { "aria-label": "Engine" }, [["", "Scene's own engine"], ["eevee", "EEVEE"], ["cycles", "Cycles"], ["workbench", "Workbench"]].map(([v, t]) => h("option", { value: v }, t)));
  const q = h("select", { "aria-label": "Quality" }, [["preview", "Preview, fastest"], ["draft", "Draft, half size"], ["good", "Good"], ["master", "Master"]].map(([v, t]) => h("option", { value: v, selected: v === "good" }, t)));
  const path = h("input", { value: `${localStorage.kfOut || "~/Movies"}/${$("#project").textContent.replace(" (edited)", "") || "render"}`, "aria-label": "Save as" });
  const d = dialog("Render", field("Source", src), field("Output", kind), field("Engine", eng), field("Quality", q), field("Save as", path), h("div", { class: "end" }, h("button", { onclick: () => d.close() }, "Cancel"), h("button", { class: "primary", onclick: async () => {
    const p = path.value.replace(/\.\w{3,4}$/, ""), e = eng.value ? { engine_name: eng.value } : {};
    localStorage.kfOut = p.slice(0, p.lastIndexOf("/")); d.close();
    if (kind.value === ".png") { toast("Rendering a still"); const r = await run("render_still", { path: `${p}.png`, source: src.value, frame: vp.frame, ...e }); if (r) toast(`Saved ${r.image}`); }
    else if (await run("render_video", { path: p + kind.value, source: src.value, quality: q.value, ...e })) showJobs();
  } }, "Render")));
}
function showJobs() {
  const body = h("div"), d = dialog("Renders", body, h("div", { class: "end" }, h("button", { onclick: () => d.close() }, "Close")));
  const seen = new Set();
  const t = setInterval(() => (d.open ? up() : clearInterval(t)), 500);
  function up() {
    for (const j of S.jobs) {
      const key = `${j.id}${j.state}`;
      let row = body.querySelector(`[data-id="${j.id}"]`);
      if (!row) { row = h("div", { "data-id": j.id, style: "margin-bottom:14px" }); body.prepend(row); }
      if (j.state === "running") row.replaceChildren(h("div", { class: "row" }, h("span", { class: "grow" }, j.output.split("/").pop()), h("span", { class: "dim" }, j.eta_s ? `${Math.ceil(j.eta_s)} s left` : "Starting"), h("button", { onclick: () => run("render_cancel", { id: j.id }) }, "Cancel")), h("progress", { max: j.frames_total, value: j.frames_done }));
      else if (!seen.has(key)) { seen.add(key); row.replaceChildren(h("div", {}, `${j.output}: ${j.state === "done" ? `done in ${j.elapsed_s} s` : j.state}`), ...(j.error ? [h("pre", { class: "err" }, j.error)] : []), ...(j.state === "done" && /\.(mp4|webm|mov)$/.test(j.output) ? [h("video", { controls: true, src: `/media?path=${encodeURIComponent(j.output)}` })] : [])); }
    }
    if (!S.jobs.length) body.textContent = "Nothing has been rendered yet.";
  }
  up();
}

// ---- pages
function scriptPage() {
  const code = h("textarea", { class: "code", spellcheck: false, "aria-label": "Python script", value: localStorage.kfScript ?? 'for i in range(5):\n    kf.object_add(shape="cube", location=[i * 1.5, 0, 0.5], material="gold")\n' });
  const out = h("pre", { hidden: true }), log = h("pre");
  const go = async () => { localStorage.kfScript = code.value; out.hidden = false; out.className = ""; out.textContent = "Running"; try { const r = await call("python", { code: code.value }); out.textContent = [r.output, r.result != null ? JSON.stringify(r.result, null, 1) : ""].filter(Boolean).join("\n") || "Done"; } catch (e) { out.className = "err"; out.textContent = e.message; } };
  code.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); go(); } if (e.key === "Tab") { e.preventDefault(); code.setRangeText("    ", code.selectionStart, code.selectionEnd, "end"); } };
  const history = () => { log.textContent = S.log.filter((l) => l.ok && !["undo", "redo", "python"].includes(l.tool)).map((l) => `kf.call("${l.tool}", ${JSON.stringify(l.args)})`).join("\n") || "Nothing yet"; };
  history();
  $("#page").replaceChildren(h("div", { class: "pad" }, h("p", { class: "desc" }, "Python with full engine access. kf has every tool; bpy, scene, D and C are ready to use. Set result to print a value."), code, h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "primary", onclick: go }, "Run"), h("button", { onclick: async () => { const path = await pickFile({ title: "Run a script (Python, JS, shell and more)" }); if (path) { out.hidden = false; const r = await run("script_run", { path }); out.textContent = JSON.stringify(r, null, 1); } } }, "Run a file"), h("span", { class: "dim" }, "Cmd or Ctrl+Enter runs")), out, h("h2", { style: "margin-top:22px" }, "What happened in this project"), h("div", { class: "row" }, h("button", { onclick: history }, "Refresh"), h("button", { onclick: () => navigator.clipboard.writeText(log.textContent).then(() => toast("Copied")) }, "Copy as script")), log));
}

function toolsPage(open) {
  const list = h("div"), main = h("div"), q = h("input", { placeholder: "Search tools", "aria-label": "Search tools", oninput: () => fill(), onkeydown: (e) => e.stopPropagation() });
  const fill = () => {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean), groups = {};
    for (const t of tools) if (words.every((w) => `${t.name} ${t.category} ${t.description}`.toLowerCase().includes(w))) (groups[t.category] ??= []).push(t);
    list.replaceChildren(...(S.panels.length && !words.length ? [h("h2", {}, "Plugin panels"), h("ul", { class: "tree" }, S.panels.map((p) => h("li", {}, h("button", { onclick: () => main.replaceChildren(h("iframe", { src: p.url, title: p.title })) }, h("span", {}, p.title)))))] : []), ...Object.entries(groups).flatMap(([c, ts]) => [h("h2", {}, c[0].toUpperCase() + c.slice(1)), h("ul", { class: "tree" }, ts.map((t) => h("li", {}, h("button", { onclick: () => show(t) }, h("span", {}, t.name.replaceAll("_", " "))))))]));
  };
  const show = (t) => main.replaceChildren(toolForm(t));
  $("#page").replaceChildren(h("div", { class: "split" }, h("div", {}, q, list), main));
  fill();
  const t = tools.find((x) => x.name === open);
  t ? show(t) : main.replaceChildren(h("p", { class: "desc" }, "Pick a tool to run it with a form. Agents, scripts and the command line use these same tools, and any tool you or an agent adds shows up here."));
}
function toolForm(t) {
  const get = {}, res = h("div", { class: "result" }), req = t.inputSchema.required ?? [];
  const rows = Object.entries(t.inputSchema.properties ?? {}).map(([k, s]) => {
    let c;
    if (s.enum) { c = h("select", {}, (req.includes(k) ? [] : [""]).concat(s.enum).map((o) => h("option", { value: o, selected: o === s.default }, o || "Default"))); get[k] = () => c.value || undefined; }
    else if (s.type === "boolean") { c = h("input", { type: "checkbox", checked: !!s.default }); get[k] = () => (c.checked !== !!s.default || req.includes(k) ? c.checked : undefined); }
    else if (s.type === "integer" || s.type === "number") { c = h("input", { inputMode: "decimal", placeholder: s.default ?? "" }); get[k] = () => (c.value === "" ? undefined : +c.value); }
    else if (s.type === "string") { c = k === "code" || k === "body" ? h("textarea", { rows: 8, class: "code" }) : h("input", { placeholder: s.default ?? "" }); get[k] = () => c.value || undefined; }
    else { c = h("input", { placeholder: s.default ? JSON.stringify(s.default) : s.type === "array" ? "[1, 2, 3]" : s.type === "object" ? '{"key": "value"}' : "" }); get[k] = () => { if (!c.value) return undefined; try { return JSON.parse(c.value); } catch { if (s.type === "array" || s.type === "object") throw new Error(`${k} needs JSON`); return c.value; } }; }
    c.setAttribute("aria-label", k); c.addEventListener("keydown", (e) => e.stopPropagation());
    return h("div", { class: "field" }, h("label", {}, k.replaceAll("_", " ") + (req.includes(k) ? " (required)" : "")), h("div", {}, c, s.description && h("small", {}, s.description)));
  });
  const go = async () => {
    try {
      const args = Object.fromEntries(Object.entries(get).map(([k, f]) => [k, f()]).filter(([, v]) => v !== undefined));
      res.replaceChildren(h("p", { class: "dim" }, "Running"));
      const r = await call(t.name, args);
      res.replaceChildren(h("pre", {}, typeof r === "string" ? r : JSON.stringify(r, null, 1)), ...(r?.image ? [h("img", { src: `/media?path=${encodeURIComponent(r.image)}`, alt: "Result" })] : []));
    } catch (e) { res.replaceChildren(h("pre", { class: "err" }, e.message)); }
  };
  return h("form", { class: "toolform", onsubmit: (e) => { e.preventDefault(); go(); } }, h("h2", {}, t.name), h("p", { class: "desc" }, t.description), ...rows, h("div", { class: "row", style: "margin:12px 0" }, h("button", { class: "primary", type: "submit" }, "Run")), res);
}
function palette() {
  const list = h("div", { class: "list" }), q = h("input", { placeholder: "What do you want to do?", "aria-label": "Search tools" });
  let found = [], at = 0;
  const open = (t) => { d.close(); lastPage = "tools"; remember({ workspace: "tools" }); toolsPage(t.name); };
  const fill = () => { const w = q.value.toLowerCase().split(/\s+/).filter(Boolean); found = tools.map((t) => [t, w.reduce((n, x) => n + (t.name.includes(x) ? 3 : t.description.toLowerCase().includes(x) ? 1 : -9), 0)]).filter((x) => x[1] >= 0).sort((a, b) => b[1] - a[1]).slice(0, 40).map((x) => x[0]); at = 0; paint(); };
  const paint = () => { list.replaceChildren(...found.map((t, i) => h("button", { class: i === at ? "sel" : "", onclick: () => open(t) }, t.name.replaceAll("_", " "), h("span", { class: "dim" }, `  ${t.description.split("\n")[0]}`)))); list.children[at]?.scrollIntoView({ block: "nearest" }); };
  q.oninput = fill;
  q.onkeydown = (e) => { e.stopPropagation(); if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); at = Math.max(0, Math.min(found.length - 1, at + (e.key === "ArrowDown" ? 1 : -1))); paint(); } if (e.key === "Enter" && found[at]) open(found[at]); if (e.key === "Escape") d.close(); };
  const d = dialog("Find a tool", q, list);
  fill(); q.focus();
}

// ---- wiring
$("#menu").onclick = (e) => popup(e.currentTarget, [["New project", () => guarded(() => run("project_new"))], ["Open", () => guarded(async () => { const path = await pickFile({ title: "Open a project", ext: [".blend"] }); if (path) run("project_open", { path }); })], ["Save", () => save()], ["Save as", () => save(true)], "Exchange", ["Import a model", importModel], ["Export", async () => { const path = await pickFile({ title: "Export as .glb, .fbx, .usdz, .obj or .abc", save: true, name: "scene.glb" }); if (path && await run("export_file", { path })) toast("Exported"); }], "Extend", ["Plugins", () => { lastPage = "tools"; remember({ workspace: "tools" }); toolsPage("plugin_manage"); }], ["Renders", showJobs]]);
$("#undo").onclick = () => run("undo"); $("#redo").onclick = () => run("redo");
$("#find").onclick = palette; $("#render").onclick = renderDialog;
addEventListener("keydown", (e) => {
  const mod = e.metaKey || e.ctrlKey, k = e.key.toLowerCase();
  if (mod && k === "k") { e.preventDefault(); return void (document.querySelector("dialog") || palette()); }
  if (mod && k === "s") { e.preventDefault(); return void save(); }
  if (!S || document.querySelector("dialog, .pop") || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  if (mod && k === "z") { e.preventDefault(); return void run(e.shiftKey ? "redo" : "undo"); }
  if (mod || ["script", "tools"].includes(S.editor.workspace)) return;
  const act = { " ": () => play(), arrowleft: () => goto(vp.frame - 1), arrowright: () => goto(vp.frame + 1), home: () => goto(range()[0]), end: () => goto(range()[1]),
    ...(edit() ? { s: split, delete: () => removeStrip(true), backspace: () => removeStrip(true) } : { f: frameSelected, i: keySelected, 0: () => remember({ camera_view: !S.editor.camera_view }), 1: () => setView(0, 0), 3: () => setView(Math.PI / 2, 0), 7: () => setView(0, 1.55), delete: () => sel() && run("object_delete", { names: [sel()] }), backspace: () => sel() && run("object_delete", { names: [sel()] }), escape: () => select(null) }) }[k];
  if (act && !(k === " " && e.target.tagName === "BUTTON")) { e.preventDefault(); act(); }
});
addEventListener("resize", () => bottom?.draw());
poll();
