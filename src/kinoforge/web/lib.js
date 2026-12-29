export const $ = (s) => document.querySelector(s);

export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  const { value, ...rest } = props ?? {};
  for (const [k, v] of Object.entries(value === undefined ? rest : { ...rest, value })) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k in e && k !== "list") e[k] = v;
    else if (v !== undefined) e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return e;
}

export async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json()).error);
  return r;
}
export const call = async (tool, args = {}) => (await (await post("/api/call", { tool, args })).json()).result;

export function toast(text, err = false) {
  const t = h("div", { class: `toast${err ? " err" : ""}` }, text);
  const box = $("#toasts");
  box.append(t);
  if (box.matches(":popover-open")) box.hidePopover();
  box.showPopover(); // above any open dialog
  setTimeout(() => t.remove(), err ? 9000 : 3500);
}
/** Call a tool, reporting failures to the user. Resolves to undefined on failure. */
export async function run(tool, args) {
  try { return (await call(tool, args)) ?? true; } catch (e) { toast(e.message, true); }
}

export function popup(anchor, items) {
  document.querySelector(".pop")?.remove();
  const r = anchor.getBoundingClientRect();
  const p = h("div", { class: "pop", role: "menu" }, items.map((i) =>
    typeof i === "string" ? h("b", {}, i) : h("button", { role: "menuitem", onclick: () => { p.remove(); i[1](); } }, i[0])));
  document.body.append(p);
  p.style.left = `${Math.min(r.left, innerWidth - p.offsetWidth - 8)}px`;
  p.style.top = `${Math.max(8, Math.min(r.bottom + 4, innerHeight - p.offsetHeight - 8))}px`;
  p.querySelector("button")?.focus();
  const close = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !p.contains(e.target)) { p.remove(); removeEventListener("pointerdown", close); removeEventListener("keydown", close); } };
  setTimeout(() => { addEventListener("pointerdown", close); addEventListener("keydown", close); });
}

export function dialog(title, ...body) {
  const d = h("dialog", { onclose: () => d.remove() }, h("h2", {}, title), ...body);
  document.body.append(d);
  d.showModal();
  return d;
}

/** Ask for a file or folder path on this computer. */
export function pickFile({ title, save = false, name = "", ext = [] }) {
  return new Promise((done) => {
    const at = h("input", { "aria-label": "Folder" }), list = h("div", { class: "list" }), file = h("input", { value: name, "aria-label": "File name" });
    let cur = localStorage.kfDir || "";
    const finish = (v) => { done(v); d.close(); };
    const ok = () => { if (file.value.trim()) { localStorage.kfDir = cur; finish(file.value.startsWith("/") ? file.value : `${cur}/${file.value.trim()}`); } };
    async function go(dir) {
      const r = await fetch(`/api/files?dir=${encodeURIComponent(dir)}`), j = await r.json();
      if (!r.ok) return dir ? go("") : toast(j.error, true);
      cur = j.dir; at.value = cur;
      list.replaceChildren(h("button", { onclick: () => go(j.parent) }, "Up one folder"), ...j.items
        .filter((i) => i.dir || !ext.length || ext.some((x) => i.name.toLowerCase().endsWith(x)))
        .map((i) => h("button", { class: i.dir ? "dim" : "", onclick: () => i.dir ? go(`${cur}/${i.name}`) : (file.value = i.name), ondblclick: () => !i.dir && ok() }, i.dir ? `${i.name}/` : i.name)));
    }
    at.onchange = () => go(at.value);
    file.onkeydown = (e) => e.key === "Enter" && ok();
    const d = dialog(title, at, list, file, h("div", { class: "end" }, h("button", { onclick: () => d.close() }, "Cancel"), h("button", { class: "primary", onclick: ok }, save ? "Save" : "Open")));
    d.addEventListener("close", () => done(null));
    go(cur);
  });
}

/** Number field: type, or drag sideways to scrub. Commits once. */
export function num(value, commit, { step = 0.05, digits = 3, label = "" } = {}) {
  const f = (v) => String(+(+v).toFixed(digits));
  const i = h("input", { class: "num", value: f(value ?? 0), inputMode: "decimal", "aria-label": label });
  let drag = null, last = i.value;
  const send = () => { if (i.value !== last && !Number.isNaN(+i.value)) { last = i.value; commit(+i.value); } else i.value = last; };
  i.onchange = send;
  i.onpointerdown = (e) => { if (document.activeElement !== i) { e.preventDefault(); drag = { x: e.clientX, v: +i.value, moved: false }; i.setPointerCapture(e.pointerId); } };
  i.onpointermove = (e) => { if (drag && (drag.moved ||= Math.abs(e.clientX - drag.x) > 3)) i.value = f(drag.v + (e.clientX - drag.x) * step * (e.shiftKey ? 0.1 : 1)); };
  i.onpointerup = () => { const d = drag; drag = null; if (d?.moved) send(); else if (d) { i.focus(); i.select(); } };
  i.onkeydown = (e) => { if (e.key === "Enter") i.blur(); e.stopPropagation(); };
  return i;
}
export const field = (label, ...ctl) => h("div", { class: "field" }, h("label", {}, label), ctl.length === 1 ? ctl[0] : h("div", { class: "row" }, ctl));
export const vec = (v, commit, o) => h("div", { class: "vec" }, v.map((x, i) => num(x, (n) => { const c = [...v]; c[i] = n; commit(c); }, { ...o, label: `${o?.label ?? ""} ${"XYZ"[i]}` })));
export const choose = (value, options, commit, label = "") => h("select", { onchange: (e) => commit(e.target.value), "aria-label": label },
  options.map((o) => h("option", { value: o[0] ?? o, selected: (Array.isArray(o) ? o[0] : o) === value }, Array.isArray(o) ? o[1] : o)));
