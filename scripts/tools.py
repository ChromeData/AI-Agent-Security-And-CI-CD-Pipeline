"""Fetch the exact tool versions this repo uses. Each file must match the SHA-256 written here."""

import hashlib
import platform
import stat
import sys
import urllib.request
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / ".lab" / "bin"
OPA = "https://github.com/open-policy-agent/opa/releases/download/v1.23.3/"
FILES = {
    "Windows": ("opa_windows_amd64.exe", "1e437b6baad831479e3a87a269095cfd2886c1e0c2fe50b017137e25beee650e"),
    "Linux": ("opa_linux_amd64_static", "eb9f15fa31dcef64b0becae753dbd3e27ec6fe7641748614d4ea7903af50bd1c"),
}


def main():
    name, want = FILES[platform.system()]
    out = BIN / ("opa.exe" if platform.system() == "Windows" else "opa")
    if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == want:
        print("opa is already here")
        return
    with urllib.request.urlopen(OPA + name, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != want:
        sys.exit("opa does not match its pinned fingerprint, refusing to use it")
    BIN.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    out.chmod(out.stat().st_mode | stat.S_IEXEC)
    print("opa is ready")


if __name__ == "__main__":
    main()
