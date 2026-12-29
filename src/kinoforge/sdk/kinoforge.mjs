// KinoForge JS/TS client. Works in Node 18+, Deno, Bun and editor panels.
//   import { kf } from "./kinoforge.mjs";
//   await kf.object_add({ shape: "cube", material: "gold" });
async function session() {
  if (typeof window !== "undefined") return { url: "", token: null }; // panel: cookie auth
  const env = globalThis.process?.env ?? {};
  if (env.KINOFORGE_URL) return { url: env.KINOFORGE_URL, token: env.KINOFORGE_TOKEN };
  const { readFile } = await import("node:fs/promises");
  const { homedir } = await import("node:os");
  const home = env.KINOFORGE_HOME ?? `${homedir()}/.kinoforge`;
  try {
    return JSON.parse(await readFile(`${home}/session.json`, "utf8"));
  } catch {
    throw new Error("No studio is running. Start one with: kinoforge app");
  }
}

let cached;
export async function call(tool, args = {}) {
  const s = (cached ??= await session());
  const headers = { "Content-Type": "application/json" };
  if (s.token) headers.Authorization = `Bearer ${s.token}`;
  const r = await fetch(`${s.url}/api/call`, { method: "POST", headers, body: JSON.stringify({ tool, args }) });
  const body = await r.json();
  if (!r.ok) throw new Error(body.error);
  return body.result;
}

export const kf = new Proxy({}, { get: (_, name) => (name === "then" ? undefined : (args) => call(name, args)) });
export default kf;
