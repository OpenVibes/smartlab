"""Stands in for Google's Colab CLI in tests: each session is a folder, `exec` runs the code locally with
/content pointing into that folder. Usage: fake_colab.py <state-dir> --auth adc <command> …"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

STATE = Path(sys.argv[1])
args = sys.argv[2:]


def log(entry):
    with open(STATE / "calls.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def vm(name):
    return STATE / "vm" / name


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    assert args[:2] == ["--auth", "adc"], args
    creds = json.loads(Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]).read_text())
    if creds.get("refresh_token") != "test-refresh" or creds.get("type") != "authorized_user":
        print("[colab] Error: Failed to refresh token")
        sys.exit(1)
    cmd, rest = args[2], args[3:]
    sess = rest[rest.index("-s") + 1] if "-s" in rest else None
    log({"cmd": cmd, "args": rest, "home": os.environ.get("HOME")})
    if cmd == "sessions":
        for d in sorted((STATE / "vm").glob("*")) if (STATE / "vm").exists() else []:
            if not (d / ".stopped").exists():
                print(f"[{d.name}] ep-{d.name} | Hardware: T4 | Shape: Standard | Variant: GPU")
    elif cmd == "new":
        if "h100" in rest:
            print("[colab] Backend rejected accelerator 'H100'. You may not have quota or entitlement for this accelerator.")
            sys.exit(1)
        (vm(sess) / "content").mkdir(parents=True, exist_ok=True)
        print(f"[colab] Creating session '{sess}'...\n[colab] Session READY.")
    elif cmd == "upload":
        local, remote = [a for a in rest if a not in ("-s", sess)]
        dst = vm(sess) / remote
        if not dst.parent.is_dir():      # like Jupyter's contents API on Colab: no folder, HTTP 500
            print("[colab] Upload failed: 500 Server Error: Internal Server Error for url: https://8080-m-x.prod.r.colab.dev/"
                  f"api/contents/{remote}?authuser=0&colab-runtime-proxy-token=eyJsecret")
            sys.exit(1)
        shutil.copy(local, dst)
        print(f"[colab] Uploaded '{local}' to '{remote}'")
    elif cmd == "download":
        remote, local = [a for a in rest if a not in ("-s", sess)]
        shutil.copy(vm(sess) / remote, local)
        print(f"[colab] Downloaded '{remote}' to '{local}'")
    elif cmd == "exec":
        code = sys.stdin.read().replace("/content", str(vm(sess) / "content"))
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
        sys.stdout.write(p.stdout)
        sys.stderr.write(p.stderr)
        sys.exit(p.returncode)
    elif cmd == "stop":
        (vm(sess) / ".stopped").write_text("1")
        print("[colab] Session terminated.")
    else:
        print(f"[colab] unknown command {cmd}")
        sys.exit(2)


main()
