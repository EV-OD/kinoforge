import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

KF = [sys.executable, "-m", "kinoforge"]


def cli(*a, **k):
    return subprocess.run([*KF, *a], capture_output=True, text=True, timeout=120, **k)


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    return dict(os.environ, KINOFORGE_HOME=str(tmp_path_factory.mktemp("home")))


@pytest.fixture(scope="module")
def studio(home):
    p = subprocess.Popen([*KF, "serve"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=home)
    for line in p.stdout:
        if line.startswith("http"):
            break
    s = json.load(open(home["KINOFORGE_HOME"] + "/session.json"))
    yield s
    subprocess.run([*KF, "object_add", "cube", "--name", "Unsaved"], env=home, check=True, capture_output=True, timeout=60)
    p.terminate()
    assert p.wait(20) == 0
    assert not os.path.exists(home["KINOFORGE_HOME"] + "/session.json")
    assert os.listdir(home["KINOFORGE_HOME"] + "/autosave")  # unsaved work was kept


def req(s, path, body=None, token=True, **headers):
    h = {"Content-Type": "application/json", **headers}
    if token:
        h["Authorization"] = f"Bearer {s['token']}"
    r = urllib.request.Request(s["url"] + path, headers=h, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_cli_project_file(tmp_path, home):
    p = str(tmp_path / "a.blend")
    r = cli("-p", p, "object_add", "cube", "--name", "Box", "--location", "1,2,3", "--material", "gold", env=home)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["location"] == [1, 2, 3]
    r = cli("-p", p, "object_list", env=home)
    assert json.loads(r.stdout)[0]["name"] == "Box"


def test_cli_path_can_be_a_property_or_a_curve(tmp_path, home):
    p = str(tmp_path / "a.blend")
    r = cli("-p", p, "raw_set", "--path", "scene.cycles.max_bounces", "--value", "5", env=home)
    assert r.returncode == 0, r.stderr
    r = cli("-p", p, "raw_get", "--path", "scene.cycles.max_bounces", env=home)
    assert r.returncode == 0 and json.loads(r.stdout) == 5, r.stderr
    r = cli("-p", p, "follow_path", "--object", "Nobody", "--path", "Track", env=home)
    assert r.returncode == 1 and str(tmp_path.cwd()) not in r.stderr


def test_cli_errors(home):
    r = cli("object_ad", env=home)
    assert r.returncode == 1 and "Did you mean" in r.stderr


def test_server_security(studio):
    assert req(studio, "/api/ping")[0] == 200
    assert req(studio, "/api/ping", token=False)[0] == 401
    assert req(studio, "/api/call", {"tool": "project_info"}, token=False)[0] == 401
    assert req(studio, "/api/ping", Host="evil.example")[0] == 403
    assert req(studio, "/api/call", {"tool": "project_info"}, Origin="http://evil.example")[0] == 403
    assert req(studio, "/media?path=/etc/hosts")[0] == 404
    assert req(studio, "/../server.py")[0] == 404
    assert req(studio, "/sdk/../server.py")[0] == 404


def test_live_session(studio, home, tmp_path):
    assert cli("object_add", "cube", "--name", "Live", env=home).returncode == 0
    st = json.loads(req(studio, "/api/state")[1])
    assert "Live" in [i["n"] for i in st["items"]]
    view = {"w": 160, "h": 90, "shading": "workbench", "fov": 0.8, "matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 5], [0, 0, 0, 1]]}
    code, img = req(studio, "/api/view", view)
    assert code == 200 and img[:2] == b"\xff\xd8"
    assert json.loads(req(studio, "/api/pick", {"o": [0, 0, 5], "d": [0, 0, -1]})[1])["name"] == "Live"
    js = tmp_path / "a.mjs"
    js.write_text('const { kf } = await import(process.env.KINOFORGE_SDK + "/kinoforge.mjs");\n'
                  'const r = await kf.object_add({ shape: "torus", name: "FromJS" });\nconsole.log(JSON.stringify({ made: r.name }));')
    import shutil

    if shutil.which("node"):
        r = cli("run", str(js), env=home)
        assert json.loads(r.stdout) == {"made": "FromJS"}, r.stderr


def rpc(env, *msgs, args=()):
    p = subprocess.run([*KF, "mcp", *args], input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, env=env, timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]
    return {m.get("id"): m for m in map(json.loads, p.stdout.splitlines())}


def m(i, method, **params):
    return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}


INIT = m(0, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "1"})


def test_mcp(tmp_path):
    env = dict(os.environ, KINOFORGE_HOME=str(tmp_path))
    steps = [{"tool": "object_add", "args": {"shape": "cube", "name": "A"}}, {"tool": "camera_add", "args": {}},
             {"tool": "render_still", "args": {"engine_name": "workbench", "scale": 0.1}}]
    r = rpc(env, INIT, {"jsonrpc": "2.0", "method": "notifications/initialized"}, m(1, "tools/list"),
            m(2, "tools/call", name="batch", arguments={"calls": steps}), m(3, "nope"), m(4, "prompts/list"),
            m(5, "tools/call", name="object_info", arguments={"name": "zzz"}), m(6, "resources/read", uri="kinoforge://project"))
    assert r[0]["result"]["protocolVersion"] == "2025-06-18"
    tools = r[1]["result"]["tools"]
    assert len(tools) > 120 and all(t["inputSchema"]["type"] == "object" for t in tools)
    assert not r[2]["result"].get("isError")
    assert r[3]["error"]["code"] == -32601
    assert len(r[4]["result"]["prompts"]) >= 7
    assert r[5]["result"]["isError"]
    assert "frame_range" in r[6]["result"]["contents"][0]["text"]


def test_mcp_joins_studio_and_returns_images(studio, home):
    r = rpc(home, INIT, m(1, "tools/list"), args=["--compact"])
    assert len(r[1]["result"]["tools"]) < 20
    rpc(home, INIT, m(1, "tools/call", name="camera_add", arguments={}))
    r = rpc(home, INIT, m(1, "tools/call", name="render_still", arguments={"engine_name": "workbench", "scale": 0.2}))
    img = next(c for c in r[1]["result"]["content"] if c["type"] == "image")
    assert base64.b64decode(img["data"])[:4] == b"\x89PNG"
