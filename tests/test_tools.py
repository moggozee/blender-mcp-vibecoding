"""python3 -m unittest discover tests   First-run checks, offline: a dropped download, and the daily autopilot with a stand-in Blender."""
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = bytes(range(256)) * 20000


class Server(http.server.BaseHTTPRequestHandler):
    cut = False  # drop the connection half way

    def do_GET(self):
        m = re.match(r"bytes=(\d+)-", self.headers.get("Range") or "")
        a = int(m.group(1)) if m else 0
        if a >= len(DATA):
            self.send_response(416); self.end_headers(); return
        self.send_response(206 if m else 200)
        self.send_header("Content-Length", str(len(DATA) - a)); self.end_headers()
        self.wfile.write(DATA[a:len(DATA) // 2] if Server.cut else DATA[a:])

    def log_message(self, *a):
        pass


class Tools(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="홍 길동 ")

    def test_a_dropped_download_goes_on_where_it_stopped(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        man = os.path.join(self.dir, "m.json")
        with open(man, "w") as f:
            json.dump({"base_url": "http://127.0.0.1:%d/" % srv.server_port, "scenes": [{"id": "s", "file": "s.blend", "release_asset": "s.blend",
                      "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest(), "title_en": "S"}]}, f)
        get = lambda: subprocess.run([sys.executable, os.path.join(ROOT, "tools", "get_scene.py"), "s", "--manifest", man, "--out", self.dir], capture_output=True, text=True)
        dest = os.path.join(self.dir, "s.blend")
        Server.cut = True
        r = get()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(os.path.getsize(dest + ".part"), len(DATA) // 2, r.stdout)  # kept, so the next run needs only the rest
        Server.cut = False
        self.assertEqual(get().returncode, 0)
        os.replace(dest, dest + ".part")  # stopped after the last byte, before the rename
        r = get()
        self.assertEqual(r.returncode, 0, r.stdout)
        srv.shutdown()

    def test_the_tools_show_commands_that_run_as_written(self):
        # a Mac has no `python` command: every command we show starts with uv, like the README
        shown = {n: subprocess.run([sys.executable, os.path.join(ROOT, "tools", n), *a], capture_output=True, text=True).stdout for n, a in (("get_scene.py", []), ("render_scene.py", ["--help"]))}
        self.assertIn("uv run tools/get_scene.py <scene-id|all>", shown["get_scene.py"])
        for n, out in shown.items():
            with open(os.path.join(ROOT, "tools", n), encoding="utf-8") as f:
                self.assertNotRegex(out + f.read(), r"\bpython3? tools/", n)

    @unittest.skipIf(os.name == "nt", "bash script")
    def test_run_daily_says_what_is_missing_and_encodes_only_this_run(self):
        bin_ = os.path.join(self.dir, "bin"); os.makedirs(bin_)
        out = os.path.join(self.dir, "out")

        def tool(name, body):
            p = os.path.join(bin_, name)
            with open(p, "w") as f:
                f.write("#!/bin/bash\n" + body)
            os.chmod(p, 0o755)
            return p
        scene = os.path.join(self.dir, "villa.blend")
        env = dict(os.environ, PATH=bin_ + ":/usr/bin:/bin", TMPDIR=self.dir, OUT=out, SCENE=scene, BLENDER=os.path.join(bin_, "none"))
        run = lambda *a: subprocess.run(["/bin/bash", os.path.join(ROOT, "autopilot", "run_daily.sh")] + list(a), env=env, capture_output=True, text=True)
        r = run()
        self.assertNotEqual(r.returncode, 0); self.assertIn("Blender not found", r.stdout + r.stderr)
        env.pop("BLENDER")  # Linux: blender on the PATH
        if not os.path.exists("/Applications/Blender.app"):
            tool("blender", "exit 0\n"); r = run()
            self.assertIn("get_scene.py", r.stdout + r.stderr)  # the scene is not downloaded yet
        open(scene, "w").close()
        env["BLENDER"] = tool("bl", "echo 'Error: bad scene'; exit 1\n"); r = run()
        self.assertNotEqual(r.returncode, 0); self.assertIn("bad scene", r.stdout + r.stderr)
        env["BLENDER"] = tool("bl", 'D="$(ls -d "$OUT"/*/)"; echo \'{"frames": [\n    73,\n    144\n  ]}\' > "$D/params.json"\n')
        tool("ffmpeg", 'printf "%s\\n" "$@" > "$OUT/ffmpeg.txt"\n')
        lock = os.path.join(self.dir, "blender_mcp_vibecoding.lock")
        open(lock, "w").close(); os.utime(lock, (time.time() - 86400 * 2,) * 2)  # left by a power cut two days ago
        r = run(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        a = open(os.path.join(out, "ffmpeg.txt")).read().split("\n")
        self.assertEqual(a[a.index("-start_number") + 1], "73"); self.assertEqual(a[a.index("-frames:v") + 1], "72")
        open(lock, "w").close()
        self.assertIn("GPU busy", run().stdout)


if __name__ == "__main__":
    unittest.main()
