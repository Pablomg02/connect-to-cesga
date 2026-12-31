"""Comprueba la red del contenedor y arranca cesga vpn con un usuario no válido."""
import os
from pathlib import Path
import pty
import subprocess
import sys

skill = Path.home() / ".claude/skills/cesga/scripts"
sys.path.insert(0, str(skill))
import ft3  # noqa: E402

# Misma red que cesga vpn, con un destino ajeno al CESGA.
subprocess.run(ft3.RUNTIME + ["--network=slirp4netns:allow_host_loopback=false", "--entrypoint=/bin/sh",
                              ft3.IMAGE, "-c", "nc -4 -z -w 15 github.com 443"], check=True, timeout=60)
print("El contenedor tiene DNS y salida a Internet.", flush=True)

pid, fd = pty.fork()
if pid == 0:
    os.execv(sys.executable, [sys.executable, str(skill / "ft3.py"), "vpn"])
out, sent = b"", False
while True:
    try:
        data = os.read(fd, 4096)
    except OSError:
        break
    if not data:
        break
    out += data
    if not sent and b"para la VPN: " in out:
        os.write(fd, b"-\n")  # El guion inicial se rechaza antes de ejecutar snx-rs.
        sent = True
code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
print(out.decode(errors="replace"))
if code != 2 or b"Introduce solo el usuario corto" not in out:
    sys.exit(f"cesga vpn no llegó al diálogo de usuario (código {code}).")
print("cesga vpn arranca y muestra el diálogo de usuario.")
