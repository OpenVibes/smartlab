"""The one cell that turns a Google Colab runtime into a Smart Lab runtime.

Smart Lab is private to your tailnet, so the cell first joins it: it installs Tailscale in userspace mode
(no TUN device needed), logs in with an ephemeral auth key you made for this, then starts smartlab-worker
with Tailscale's local HTTP proxy. The Colab machine shows up as an ephemeral node that disappears when the
runtime is recycled. With Tailnet Lock on, the auth key has to be pre-signed: `tailscale lock sign <key>`.
"""

from __future__ import annotations

CELL = r'''#@title Smart Lab · connect this Colab runtime
# Runs smartlab-worker here so Smart Lab can run notebooks on this Colab GPU. Keep this tab open.
SERVER  = "__SERVER__"
TOKEN   = "__TOKEN__"
AUTHKEY = "__AUTHKEY__"   # ephemeral Tailscale auth key (pre-signed if Tailnet Lock is on)
LABEL   = "__LABEL__"

import os, subprocess, sys, time, urllib.request
from IPython.display import clear_output
def sh(cmd):
    return subprocess.run(cmd, shell=True, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout
if subprocess.run("command -v tailscale", shell=True, stdout=subprocess.DEVNULL).returncode != 0:
    print("Installing Tailscale…"); sh("curl -fsSL https://tailscale.com/install.sh | sh")
subprocess.run("pkill -f 'tailscaled --tun=userspace' || true", shell=True)
subprocess.Popen(["tailscaled", "--tun=userspace-networking", "--state=mem:", "--socket=/tmp/tailscaled.sock",
                  "--outbound-http-proxy-listen=localhost:1056"],
                 stdout=subprocess.DEVNULL, stderr=open("/tmp/tailscaled.log", "w"))
time.sleep(3)
sh(f"tailscale --socket=/tmp/tailscaled.sock up --auth-key={AUTHKEY} --hostname=colab-smartlab --accept-dns=false --timeout=60s")
PROXY = "http://localhost:1056"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY}))
open("/content/smartlab-worker.py", "wb").write(opener.open(SERVER + "/worker.py", timeout=60).read())
env = dict(os.environ, http_proxy=PROXY, HTTP_PROXY=PROXY, no_proxy="localhost,127.0.0.1")
subprocess.run("pkill -f smartlab-worker.py || true", shell=True)
log = open("/content/smartlab-worker.log", "w")
subprocess.Popen([sys.executable, "/content/smartlab-worker.py", "--server", SERVER, "--token", TOKEN,
                  "--label", LABEL, "--workdir", "/content/smartlab"], env=env, stdout=log, stderr=log)
for _ in range(90):
    time.sleep(2)
    text = open("/content/smartlab-worker.log").read()
    if "Connected to Smart Lab" in text:
        clear_output(); print("✓ Connected. Smart Lab can run notebooks on this Colab runtime now. Keep this tab open.")
        break
else:
    print("The worker didn't connect yet. Its log:\n" + open("/content/smartlab-worker.log").read()[-3000:])
'''


def cell(server: str, token: str, authkey: str, label: str) -> str:
    for ch in ('"', "\\", "\n"):
        if ch in server + token + authkey + label:
            raise ValueError("unexpected character in the Colab cell values")
    return (CELL.replace("__SERVER__", server).replace("__TOKEN__", token)
            .replace("__AUTHKEY__", authkey or "tskey-auth-PASTE-YOUR-KEY").replace("__LABEL__", label))
