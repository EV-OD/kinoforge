import { run } from "./lib.js";
import { vp } from "./viewport.js";

const HEAD = 150, RULER = 22;
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

/** Shared canvas with ruler, playhead, zoom and horizontal scroll. */
function base(o, { rows, rowH, paint, down, move, up, dbl }) {
  const cv = document.createElement("canvas"), pad = document.createElement("div"), g = cv.getContext("2d");
  pad.style.cssText = "position:absolute;top:0;left:0;pointer-events:none";
  o.el.replaceChildren(cv, pad);
  let z = 0, drag = null;
  const t = {
    g, head: HEAD,
    span: () => { const [a, b] = o.range(); return [a, Math.max(b - a + 1, 24) * 1.04]; },
    scale: () => { const [, n] = t.span(); return ((o.el.clientWidth - HEAD - 12) / n) * (1 + z * z * 30); },
    x: (f) => HEAD + (f - t.span()[0]) * t.scale() - o.el.scrollLeft,
    f: (x) => (x - HEAD + o.el.scrollLeft) / t.scale() + t.span()[0],
    y: (r) => RULER + r * rowH - o.el.scrollTop,
    zoom(v) { z = v; t.draw(); },
    draw() {
      const W = o.el.clientWidth, H = o.el.clientHeight, d = devicePixelRatio;
      if (!W || !H) return;
      pad.style.width = `${HEAD + t.span()[1] * t.scale()}px`; pad.style.height = `${RULER + rows() * rowH + 10}px`;
      cv.width = W * d; cv.height = H * d; cv.style.width = `${W}px`; cv.style.height = `${H}px`;
      g.setTransform(d, 0, 0, d, 0, 0); g.font = "12px 'Avenir Next', Inter, sans-serif"; g.textBaseline = "middle";
      g.save(); paint(t, W, H); g.restore();
      g.fillStyle = css("--panel"); g.fillRect(HEAD, 0, W, RULER);
      const px = t.scale(), sec = o.fps(), units = o.seconds ? [1, sec / 2, sec, sec * 2, sec * 5, sec * 10, sec * 30, sec * 60, sec * 300] : [1, 5, 10, 25, 50, 100, 250, 500, 1000, 5000];
      const u = units.find((n) => n * px > 56) ?? units.at(-1), s0 = t.span()[0], from = o.seconds ? s0 : 0;
      g.fillStyle = css("--dim"); g.strokeStyle = "#ffffff14"; g.lineWidth = 1;
      for (let f = from + Math.floor((t.f(HEAD) - from) / u) * u; t.x(f) < W; f += u) {
        const x = t.x(f); if (x < HEAD - 1) continue;
        g.beginPath(); g.moveTo(x, RULER); g.lineTo(x, H); g.stroke();
        g.fillText(o.seconds ? `${+((f - s0) / sec).toFixed(2)}s` : String(Math.round(f)), x + 3, RULER / 2);
      }
      const x = t.x(vp.frame ?? 1);
      if (x >= HEAD) { g.fillStyle = css("--mark"); g.fillRect(x - 0.75, 0, 1.5, H); g.beginPath(); g.moveTo(x - 6, 0); g.lineTo(x + 6, 0); g.lineTo(x, 9); g.fill(); }
    },
  };
  const at = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  cv.onpointerdown = (e) => {
    const [x, y] = at(e);
    cv.setPointerCapture(e.pointerId);
    drag = y < RULER ? null : down(t, x, y);
    drag = drag ?? { scrub: true };
    if (drag.scrub && x > HEAD) o.goto(t.f(x));
  };
  cv.onpointermove = (e) => { const [x, y] = at(e); if (!drag) { cv.style.cursor = move(t, x, y, null) ?? "default"; return; } if (drag.scrub) { if (x > HEAD) o.goto(t.f(x)); } else { move(t, x, y, drag); t.draw(); } };
  cv.onpointerup = () => { const d = drag; drag = null; if (d && !d.scrub) up(t, d); t.draw(); };
  cv.ondblclick = (e) => dbl?.(t, ...at(e));
  o.el.onscroll = () => t.draw();
  t.dragging = () => drag;
  return t;
}

export function keyTimeline(o) {
  const H = 22;
  const rows = () => { const sel = o.state().editor.selected, a = o.state().animation; return [...a].sort((p, q) => (q.id === sel) - (p.id === sel)).flatMap((i) => Object.entries(i.channels).map(([c, k]) => ({ i, c, k }))); };
  const label = (r) => { const m = r.c.match(/pose\.bones\["(.+?)"\]\.(.+)/); return m ? `${m[1]} ${m[2].replace("_euler", "")}` : `${r.i.id} ${r.c.split(".").pop().replace("_euler", "").replace("default_value", "value")}`; };
  const near = (t, x, y) => { const n = Math.floor((y - t.y(0)) / H), r = rows()[n]; const k = r?.k.find((f) => Math.abs(t.x(f) - x) < 7); return k === undefined ? null : { r, n, from: k, to: k }; };
  const t = base(o, {
    rowH: H, rows: () => rows().length,
    paint(t, W) {
      const g = t.g, list = rows(), d = t.dragging();
      if (!list.length) { g.fillStyle = css("--dim"); g.fillText("No keys yet. Select an object, move the playhead and press I.", HEAD + 14, RULER + 22); }
      list.forEach((r, n) => {
        const y = t.y(n); if (y < 0 || y > o.el.clientHeight) return;
        if (r.i.id === o.state().editor.selected) { g.fillStyle = "#ffffff0a"; g.fillRect(0, y, W, H - 1); }
        for (const k of r.k) {
          const f = d?.r && d.n === n && d.from === k ? d.to : k, x = t.x(f); if (x < HEAD) continue;
          g.fillStyle = d?.n === n && d.from === k ? css("--mark") : "#d5d5d2"; g.beginPath(); g.moveTo(x, y + 5); g.lineTo(x + 5.5, y + 10.5); g.lineTo(x, y + 16); g.lineTo(x - 5.5, y + 10.5); g.fill();
        }
        g.fillStyle = css("--panel"); g.fillRect(0, y, HEAD, H - 1); g.save(); g.beginPath(); g.rect(0, y, HEAD - 6, H); g.clip(); g.fillStyle = css("--text"); g.fillText(label(r), 10, y + H / 2); g.restore();
      });
      g.fillStyle = css("--panel"); g.fillRect(0, 0, HEAD, RULER);
    },
    down: near,
    move(t, x, y, d) { if (!d) return near(t, x, y) ? "ew-resize" : undefined; d.to = Math.round(t.f(x)); },
    up(t, d) { if (d.to !== d.from) run("keyframe_edit", { id: d.r.i.id, kind: d.r.i.kind, channel: d.r.c, frame: d.from, to: d.to }); else o.goto(d.from); },
    dbl(t, x, y) { const d = near(t, x, y); if (d) run("keyframe_edit", { id: d.r.i.id, kind: d.r.i.kind, channel: d.r.c, frame: d.from, action: "delete" }); },
  });
  return t;
}

export function stripTimeline(o) {
  const H = 34, COL = { MOVIE: "--movie", IMAGE: "--movie", SCENE: "--scene", TEXT: "--text-strip", SOUND: "--sound", COLOR: "--color" };
  o.seconds = true;
  const list = () => o.state().edit.strips, top = () => Math.max(3, ...list().map((s) => s.channel)) + 1;
  const fr = (s) => s * o.fps() + 1, lane = (t, c) => t.y(top() - c);
  const hit = (t, x, y) => {
    for (const s of [...list()].reverse()) {
      const a = t.x(fr(s.start)), b = t.x(fr(s.end)), yy = lane(t, s.channel);
      if (x >= a - 3 && x <= b + 3 && y >= yy && y < yy + H - 2 && x > HEAD) return { s, mode: s.inputs ? "none" : x < a + 6 ? "in" : x > b - 6 ? "out" : "move", x0: x, y0: y, dt: 0, dc: 0 };
    }
    return null;
  };
  const snap = (t, d, sec) => {
    const edges = [0, (vp.frame - 1) / o.fps(), ...list().filter((s) => s !== d.s).flatMap((s) => [s.start, s.end])], tol = 7 / t.scale() / o.fps();
    const pts = d.mode === "move" ? [d.s.start + sec, d.s.end + sec] : [(d.mode === "in" ? d.s.start : d.s.end) + sec];
    for (const p of pts) for (const e of edges) if (Math.abs(p - e) < tol) return sec + e - p;
    return sec;
  };
  return base(o, {
    rowH: H, rows: () => top() + 1,
    paint(t, W) {
      const g = t.g, d = t.dragging();
      for (let c = 1; c <= top(); c++) { const y = lane(t, c); g.fillStyle = c % 2 ? "#ffffff07" : "#ffffff03"; g.fillRect(HEAD, y, W, H - 1); }
      for (const s of list()) {
        const m = d?.s?.name === s.name ? d : null;
        const a = t.x(fr(s.start + (m && m.mode !== "out" ? m.dt : 0))), b = t.x(fr(s.end + (m && m.mode !== "in" ? m.dt : 0))), y = lane(t, s.channel + (m?.dc ?? 0));
        g.save(); g.beginPath(); g.rect(HEAD, RULER, W, 9999); g.clip();
        g.globalAlpha = s.muted ? 0.4 : 1; g.fillStyle = css(COL[s.type] ?? "--fx"); g.beginPath(); g.roundRect(a, y + 1, Math.max(2, b - a - 1), H - 4, 4); g.fill();
        if (s.name === o.state().editor.strip) { g.strokeStyle = css("--mark"); g.lineWidth = 2; g.stroke(); }
        g.clip(); g.fillStyle = "#fff"; g.fillText(s.type === "TEXT" ? s.text : s.name, Math.max(a, HEAD) + 8, y + H / 2 - 1);
        g.restore();
      }
      g.fillStyle = css("--panel"); g.fillRect(0, 0, HEAD, 9999); g.fillStyle = css("--dim");
      for (let c = 1; c <= top(); c++) if (lane(t, c) > RULER - 8) g.fillText(`Channel ${c}`, 10, lane(t, c) + H / 2);
      g.fillStyle = css("--panel"); g.fillRect(0, 0, HEAD, RULER);
    },
    down(t, x, y) { const h = hit(t, x, y); if (h) o.select(h.s.name); return h; },
    move(t, x, y, d) {
      if (!d) { const h = hit(t, x, y); return h ? (h.mode === "move" ? "grab" : h.mode === "none" ? "pointer" : "ew-resize") : undefined; }
      if (d.mode === "none") return;
      if (Math.abs(x - d.x0) > 3 || d.dt) d.dt = snap(t, d, (x - d.x0) / t.scale() / o.fps());
      if (d.mode === "move") d.dc = Math.max(1 - d.s.channel, Math.round((d.y0 - y) / H));
    },
    up(t, d) {
      if (!d.dt && !d.dc) return;
      const name = d.s.name;
      if (d.mode === "move") run("video_move", { name, start: Math.max(0, d.s.start + d.dt), ...(d.dc && { channel: d.s.channel + d.dc }) });
      else run("video_trim", { name, [d.mode === "in" ? "start" : "end"]: Math.max(0, (d.mode === "in" ? d.s.start : d.s.end) + d.dt) });
    },
  });
}
