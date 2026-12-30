import { h, run, call, toast, dialog, field, choose, pickFile } from "./lib.js";

const media = (path) => `/media?path=${encodeURIComponent(path)}&v=${Date.now()}`;
const LANG = new Intl.DisplayNames(["en"], { type: "language" });
const langName = (c) => { try { return LANG.of(c); } catch { return c; } };
const SLIDERS = [["age", "Age", "child", "elderly", -1], ["gender", "Gender", "masculine", "feminine", -1], ["tone", "Tone", "deeper", "higher", -1], ["melody", "Melody", "flat", "sing-song", -1],
  ["lively", "Lively", "even", "lively", 0], ["chatty", "Chatty", "careful", "chatty", 0], ["soft", "Soft", "", "soft", 0], ["raspy", "Raspy", "", "raspy", 0], ["whisper", "Whisper", "", "whisper", 0], ["shout", "Shout", "", "shout", 0]];
const MOODS = ["neutral", "happy", "joy", "tender", "calm", "proud", "surprised", "sad", "afraid", "angry", "confused", "disgusted", "embarrassed", "relieved"];

function slider(label, value, min, max, step, set, low = "", high = "") {
  const out = h("output", {}, (+value).toFixed(2));
  const i = h("input", { type: "range", min, max, step, value, "aria-label": label, title: low || high ? `${low || "off"} to ${high}` : label, oninput: () => { out.value = (+i.value).toFixed(2); set(+i.value); } });
  return field(label, h("div", { class: "slide" }, i, out));
}

/** Voice packs still to be installed, with their progress. */
function packRow(p, again) {
  const st = p.install;
  if (st?.state === "installing") return h("p", { class: "desc" }, `${p.label}: ${st.step}`);
  return h("div", { class: "pack" }, h("div", {}, h("b", {}, p.label), h("p", { class: "desc" }, `${p.note}. About ${p.size_mb >= 1000 ? `${(p.size_mb / 1000).toFixed(1)} GB` : `${p.size_mb} MB`}.${st?.error ? ` Last try failed: ${st.error}` : ""}`)),
    h("button", { onclick: async () => { if (await run("voice_pack", { action: "install", pack: p.pack })) again(); } }, "Install"));
}

export async function voiceDialog(character) {
  let v = { style: {} }, mood = "neutral", timer;
  const box = h("div", {}), player = h("audio", { controls: true, style: "width:100%;margin-top:8px", hidden: true });
  const line = h("textarea", { rows: 2, value: "Hello, little star. Are you lost?", "aria-label": "Test line", style: "width:100%" });
  const d = dialog(`${character}'s voice`, box);
  d.addEventListener("close", () => clearTimeout(timer));
  const args = () => Object.fromEntries(Object.entries({ voice: v.voice, engine: v.engine, language: v.language, speed: v.speed, pitch: v.pitch, size: v.size, style: v.style }).filter(([, x]) => x !== undefined && x !== null && x !== ""));
  const clean = () => { v.style = Object.fromEntries(Object.entries(v.style).filter(([, x]) => x)); };
  async function preview(b) {
    if (!line.value.trim()) return;
    clean(); b.disabled = true; b.textContent = "Speaking";
    const r = await run("voice_say", { text: line.value, emotion: mood, ...args() });
    b.disabled = false; b.textContent = "Listen";
    if (r?.path) { player.hidden = false; player.src = media(r.path); player.play().catch(() => {}); }
  }
  async function draw() {
    const packs = await call("voice_pack").catch((e) => { toast(e.message, true); return []; });
    const ready = packs.filter((p) => p.ready);
    if (!v.engine || !ready.some((p) => p.pack === v.engine)) v.engine = ready.find((p) => p.pack === "zonos3")?.pack ?? ready[0]?.pack;
    const pack = ready.find((p) => p.pack === v.engine);
    const voices = pack ? (await call("voice_list", { engine: v.engine }).catch(() => [])) : [];
    if (!d.open) return;
    const langs = [...new Set(voices.map((x) => x.language))].sort((a, b) => langName(a).localeCompare(langName(b)));
    const owner = voices.find((x) => x.name === v.voice);
    if (!owner) v.voice = undefined;
    const lang = v._lang ?? owner?.language ?? langs.find((l) => l === "en-US") ?? langs[0];
    const shown = voices.filter((x) => x.language === lang || x.language === "any");
    const pick = voices.find((x) => x.name === v.voice) ?? null;
    const has = (k) => pack?.controls.includes(k);
    const seed = v.style.seed ?? 0;
    const missing = pick && pick.installed === false;
    const say = h("button", { onclick: (e) => preview(e.target) }, "Listen");
    box.replaceChildren(h("div", {},
      ready.length ? field("Voice pack", choose(v.engine, ready.map((p) => [p.pack, p.label]), (x) => { v.engine = x; v.voice = v.language = v._lang = undefined; draw(); }, "Voice pack")) : h("p", {}, "No voices yet. Install a voice pack to begin."),
      langs.length > 0 && field("Language", choose(lang, langs.map((l) => [l, langName(l)]), (x) => { v._lang = x; v.voice = undefined; draw(); }, "Language")),
      shown.length > 0 && field("Voice", choose(v.voice ?? "", [["", "Pick a voice"], ...shown.map((x) => [x.name, `${x.name}${x.character ? `, ${x.character}` : ""}${x.installed === false ? ` (${x.size_mb} MB download)` : ""}`])], (x) => { v.voice = x || undefined; draw(); }, "Voice")),
      pick && pick.publish !== true && h("p", { class: "warn" }, pick.publish === false ? `Drafts only. This voice may not be used in films you share. (${pick.license})` : `Read this voice's licence before you share a film: ${pick.license}`),
      missing && h("button", { class: "primary", onclick: async () => { if (await run("voice_pack", { action: "install", pack: v.engine, voices: [v.voice] })) draw(); } }, "Download this voice"),
      ...(pack ? [h("h2", {}, "Try it"), line, h("p", { class: "desc" }, "Direct a line with cues, as in [whispers] or [laughing], and stress a *word* with stars."),
        h("div", { class: "row wrap" }, say, has("emotion") && choose(mood, MOODS, (x) => { mood = x; }, "Mood for this test"), has("emotion") && h("button", { onclick: () => { v.style.seed = seed + 1; draw().then(() => box.querySelector("button.listen")?.click()); }, title: "The same line, spoken another way" }, `Another take${seed ? ` (${seed + 1})` : ""}`)), player,
        h("h2", {}, "Shape the voice"), slider("Speed", v.speed ?? 1, 0.6, 1.6, 0.05, (x) => { v.speed = x; }), slider("Pitch", v.pitch ?? 1, 0.7, 1.4, 0.02, (x) => { v.pitch = x; }), slider("Body size", v.size ?? 1, 0.7, 1.3, 0.02, (x) => { v.size = x; }, "small", "giant"),
        ...SLIDERS.filter(([k]) => has(k)).map(([k, label, lo, hi, min]) => slider(label, v.style[k] ?? 0, min, 1, 0.05, (x) => { v.style[k] = x; }, lo, hi)),
        has("accent") && field("Accent", choose(v.style.accent ?? "", [["", "Its own"], ..."british american scottish irish australian indian welsh".split(" ").map((a) => [a, a[0].toUpperCase() + a.slice(1)])], (x) => { v.style.accent = x; }, "Accent"))] : []),
      ...packs.filter((p) => p.installable && (!p.ready || p.install?.state === "installing")).map((p) => packRow(p, draw)),
      h("div", { class: "end" }, h("button", { onclick: () => d.close() }, "Cancel"), pack && h("button", { class: "primary", disabled: Boolean(missing), onclick: async () => { clean(); if (await run("voice_cast", { character, ...args() })) { toast(`${character} has a voice`); d.close(); } } }, "Use this voice"))));
    say.classList.add("listen");
    clearTimeout(timer);
    if (packs.some((p) => p.install?.state === "installing")) timer = setTimeout(draw, 1500);
  }
  const now = await call("voice_cast", { character }).catch(() => ({}));
  v = { ...v, ...Object.fromEntries(["voice", "engine", "language", "speed", "pitch", "size"].filter((k) => now[k]).map((k) => [k, now[k]])), style: now.style ?? {} };
  draw();
}

/** Music and effects: listen, then place at the playhead. */
export function soundDialog(at) {
  const q = h("input", { type: "search", placeholder: "Search, or a mood: calm, magic, sad, tense, happy, epic", "aria-label": "Search sounds" }), list = h("div", { class: "sounds" }), player = h("audio", { controls: true, hidden: true, style: "width:100%" });
  let source = "library", kind = "any", turn = 0;
  const place = async (s) => { if (s.downloaded === false) toast("Downloading, this can take half a minute"); if (await run("sound_add", { id: s.id, start: at(), ...(s.kind === "music" ? { volume: 0.4, fade_in: 1, fade_out: 2 } : {}) })) { toast(`${s.title} added${s.license === "by" ? ". It needs a credit: see Credits" : ""}`); } };
  const hear = async (s, b) => { b.disabled = true; if (!s.downloaded) b.textContent = "Downloading"; const r = await run("sound_get", { ids: [s.id] }); b.disabled = false; b.textContent = "Listen"; s.downloaded = Boolean(r); if (r?.[0]?.path) { player.hidden = false; player.src = media(r[0].path); player.play().catch(() => {}); } };
  async function find() {
    const mine = ++turn;
    if (source !== "library" && !q.value.trim()) return list.replaceChildren(h("p", { class: "desc" }, "Type what you are looking for, then press Enter."));
    list.replaceChildren(h("p", { class: "desc" }, "Searching"));
    const r = await call("sound_search", { query: q.value, kind, source, limit: 60 }).catch((e) => e);
    if (mine !== turn) return;
    if (r instanceof Error) return list.replaceChildren(h("p", { class: "warn" }, r.message));
    list.replaceChildren(...(r.length ? r.map((s) => h("div", { class: "sound" }, h("div", {}, h("b", {}, s.title), h("p", { class: "desc" }, `${s.creator}, ${Math.round(s.seconds)} s${s.mood ? `, ${s.mood}` : ""}, ${{ by: "credit needed", mine: "yours", other: "check its licence" }[s.license] ?? "free to use"}`)),
      h("button", { onclick: (e) => hear(s, e.target) }, "Listen"), h("button", { class: "primary", onclick: () => place(s) }, "Add"))) : [h("p", { class: "desc" }, "Nothing found. Try another word or place to look.")]));
  }
  q.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") find(); };
  const make = h("div", { class: "row wrap" }, "whoosh riser impact sparkle chime pop click wind rain ocean fire thunder heartbeat footsteps crickets laser tick creak grind rip snap knock wings breath drop rustle rattle pluck bell".split(" ").map((k) => h("button", { onclick: async () => { const r = await run("sound_make", { kind: k, seed: Math.floor(Math.random() * 999) }); if (r) { player.hidden = false; player.src = media(r.path); player.play().catch(() => {}); source = "library"; place({ ...r, title: k, kind: "effect", license: "mine" }); } } }, k)));
  dialog("Music and sound", h("div", { class: "row" }, q, choose(kind, [["any", "All"], ["music", "Music"], ["effect", "Effects"]], (x) => { kind = x; find(); }, "Kind"), choose(source, [["library", "Library"], ["commons", "Wikimedia Commons"], ["openverse", "Openverse"]], (x) => { source = x; find(); }, "Where to look")), list, player,
    h("h2", {}, "Make an effect"), h("p", { class: "desc" }, "Each click makes a new one and adds it at the playhead."), make,
    h("div", { class: "end" }, h("button", { onclick: async () => { const path = await pickFile({ title: "Add your own sound", ext: [".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"] }); if (path && await run("sound_import", { path })) find(); } }, "Add your own"), h("button", { onclick: rightsDialog }, "Credits")));
  find();
}

export async function rightsDialog() {
  const r = await run("rights_check");
  if (!r) return;
  const rows = (title, xs) => xs.length ? [h("h2", {}, title), h("ul", {}, xs.map((x) => h("li", {}, x.line ? `${x.what}: “${x.line}”` : x.what, h("p", { class: "desc" }, x.license))))] : [];
  dialog("May this film be shared?", h("p", { class: r.can_publish ? "" : "warn" }, r.can_publish ? "Yes, as far as the stated licences go." : r.not_allowed.length ? "Not yet. Replace the sounds listed first." : "Check the licences below first."),
    ...rows("Not allowed", r.not_allowed), ...rows("Check yourself", r.check_yourself), ...(r.credits.length ? [h("h2", {}, "Credits to show"), h("textarea", { rows: 5, readOnly: true, value: r.credits.join("\n"), style: "width:100%", "aria-label": "Credits" })] : []), ...rows("Fine", r.fine));
}
