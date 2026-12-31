#!/usr/bin/env python3
"""Conecta con FinisTerrae III desde Linux mediante Podman y OpenSSH."""
import argparse
import os
import platform
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys

HOST = "ft3.cesga.es"
DIR = Path.home() / ".ssh" / "cesga-claude"
SOCK = DIR / "ft3"
PROOF = "hostname -s && command -v sbatch && command -v squeue"
QUERIES = {
    "comprobar": PROOF,
    "limites": "batchlim",
    "cuota": "myquota",
    "cola": """squeue -u "$(id -un)" -o '%.18i %.9P %.10T %.10M %.10l %.4C %R'""",
    "particiones": """sinfo -s -o '%P %a %l %F'""",
    "rutas": """printf 'HOME=%s\\nSTORE=%s\\nLUSTRE=%s\\n' "$HOME" "$STORE" "$LUSTRE" """.strip(),
    "modulos": "module spider pytorch 2>&1 && module spider cuda 2>&1",
}
QUERIES["resumen"] = " && ".join(QUERIES[k] for k in ("comprobar","limites","cuota","cola"))
GUIDE = "https://cesga-docs.gitlab.io/ft3-user-guide/how_to_connect.html"
KEYS = """Huellas publicadas para ft3.cesga.es (23-12-2026)
ED25519 SHA256:2QLXlyJxRDrYBXd8b8kn6J7fvnWKC4W2iheCxOsGch0
ECDSA   SHA256:LeEPzn5dC89HQ/54mnSKnAqam/cLNiiNqZS/MosZ7VY
RSA     SHA256:maE6AwVacZ5B8Drm/XfMdvJ1ebaqEf7BnDD4hZL2WHA"""
BASE = ["ssh", "-F", "/dev/null", "-S", str(SOCK), "-p", "22", "-a", "-x",
        "-o", "ClearAllForwardings=yes", "-o", "UpdateHostKeys=no"]


def fail(message, code=1):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def private_dir(create):
    if create:
        os.umask(0o077)
        DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not os.path.lexists(DIR):
        return False
    info = DIR.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        fail(f"Se necesita una carpeta privada propia, sin enlaces y con modo 700 en {DIR}.")
    if os.path.lexists(SOCK):
        target = SOCK.lstat()
        if not stat.S_ISSOCK(target.st_mode) or target.st_uid != os.getuid():
            fail("Ruta de sesión ocupada por un objeto inesperado. Revisa la ruta sin sobrescribirla.")
        return True
    return False


def active():
    return subprocess.run(BASE + ["-O", "check", HOST], timeout=5,
                          stdin=subprocess.DEVNULL, capture_output=True).returncode == 0


def start(direct):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        fail("Ejecuta abrir personalmente en una terminal local interactiva.")
    proxy = []
    if not direct:
        if tunnel_check():
            fail("Inicia cesga vpn en otra terminal y espera a que se conecte. Para una red ya autorizada usa abrir --directo.")
        proxy = ["-o", "ProxyCommand=" + shlex.join(PROXY + ["connect"])]
    print("El usuario de FT3 se pide solo en esta terminal.")
    user = input("Usuario corto del CESGA (sin @dominio): ").strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", user):
        fail("Identificador no válido. Usa solo el nombre corto del CESGA.")
    print(KEYS, GUIDE, "Comprueba la huella antes de aceptar. Si difiere, cancela y consulta al CESGA.",
          "Esta terminal abre una sesión SSH normal. Otros procesos de tu usuario local pueden reutilizarla.",
          "Cuando aparezca el prompt remoto, vuelve a Claude. Para cerrar la sesión, escribe exit aquí.",
          sep="\n", flush=True)
    os.execvp("ssh", BASE + proxy + ["-M", "-t", "-o", "ControlPersist=no",
                            "-o", "StrictHostKeyChecking=ask", "-o", "FingerprintHash=sha256",
                            "-o", "ConnectTimeout=12", "-o", "ConnectionAttempts=1",
                            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
                            "-o", "NumberOfPasswordPrompts=1", "-l", user, HOST])


IMAGE = "localhost/connect-to-cesga:6.9.0"
BOX = "connect-to-cesga"
CONTEXT = Path(__file__).resolve().parents[1] / "container"
PODMAN = ["podman", "--remote=false"]
PROXY = PODMAN + ["exec", "-i", "--user", "65534:65534", BOX, "/usr/local/bin/route-ft3"]
MUX = BASE + ["-T", "-o", "BatchMode=yes", "-o", "ControlMaster=no",
              "-o", "StrictHostKeyChecking=yes", "-o", "ProxyCommand=false"]
# snx-rs 6.9 writes four per-interface sysctls after creating cesga0.
# Podman's read-only mount covers /proc/sys, not its individual children.
# Keep both invocations rootless, with a private network and no host mounts.
RUNTIME = PODMAN + ["run", "--rm", "--pull=never", "--device=/dev/net/tun",
                    "--cap-drop=all", "--cap-add=NET_ADMIN", "--cap-add=NET_RAW",
                    "--security-opt=unmask=/proc/sys",
                    "--security-opt=no-new-privileges", "--log-driver=none",
                    "--http-proxy=false", "--ulimit=core=0:0"]
TUN_TEST = r"""set -eu
snx-rs --version
test -w /etc/resolv.conf
ip tuntap add dev cesga0 mode tun
ip addr add 192.0.2.10/32 dev cesga0
for setting in rp_filter=2 promote_secondaries=1 forwarding=0 disable_policy=0; do
    path=/proc/sys/net/ipv4/conf/cesga0/${setting%=*}
    value=${setting#*=}
    printf '%s\n' "$value" > "$path"
    test "$(cat "$path")" = "$value" || { echo "Valor inesperado en $path" >&2; exit 1; }
done
ip link set dev cesga0 up
ip tuntap del dev cesga0 mode tun
echo 'TUN y los cuatro parámetros IPv4 de cesga0 verificados. Sin conexión al CESGA.'
"""


def require_rootless():
    if os.getuid() == 0:
        fail("Ejecuta Podman como tu usuario habitual, sin sudo.")
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        fail("La imagen de VPN requiere Linux x86_64. Sigue disponible la vía web.")
    if not shutil.which("podman"):
        fail("Falta Podman. Consulta los requisitos del README.")
    result = subprocess.run(PODMAN + ["info", "--format", "{{.Host.Security.Rootless}}"],
                            capture_output=True, text=True, timeout=30)
    if result.returncode or result.stdout.strip() != "true":
        print(result.stderr.strip(), file=sys.stderr)
        if "newuidmap" in result.stderr or "uid_map" in result.stderr:
            print("Fallo al crear el espacio de usuario. Revisa subuid, subgid y uidmap.", file=sys.stderr)
        fail("Podman rootless no disponible aquí. Prueba en una terminal normal del equipo sin sudo.")


def doctor():
    print(f"Sistema {platform.system()} {platform.machine()} · Python {platform.python_version()}")
    missing = False
    for cmd in ("podman", "ssh", "rsync", "slirp4netns"):
        print(cmd, shutil.which(cmd) or "FALTA")
        missing |= not bool(shutil.which(cmd))
    tun = Path("/dev/net/tun")
    ok = tun.is_char_device() and os.access(tun, os.R_OK | os.W_OK)
    print("TUN", "disponible" if ok else "sin acceso a /dev/net/tun")
    status = Path("/proc/self/status")
    if status.exists() and re.search(r"^NoNewPrivs:\s+1$", status.read_text(), re.M):
        print("NoNewPrivs está activo. Puede impedir que newuidmap funcione en esta terminal.")
    require_rootless()
    print("Podman rootless disponible.")
    if missing or not ok:
        fail("Revisa los requisitos antes de construir.")
    built = subprocess.run(PODMAN + ["image", "exists", IMAGE]).returncode == 0
    print("Siguiente paso:", "cesga verificar" if built else "cesga construir")
    return 0


def container(action, tcpt):
    require_rootless()
    if action == "construir":
        result = subprocess.run(PODMAN + ["build", "--pull=newer", "-t", IMAGE, str(CONTEXT)])
        if result.returncode:
            return result.returncode
    if action in ("construir", "verificar"):
        return subprocess.run(RUNTIME + ["--network=none", "--entrypoint=/bin/sh", IMAGE, "-c", TUN_TEST]).returncode
    if action == "ruta":
        return tunnel_check()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        fail("Inicia la VPN personalmente desde tu terminal.")
    command = RUNTIME + ["--network=slirp4netns:allow_host_loopback=false", "--name", BOX,
                         "-it", IMAGE, "tcpt" if tcpt else "udp"]
    os.execvp("podman", command)


def tunnel_check():
    return subprocess.run(PROXY + ["check"], stdin=subprocess.DEVNULL, timeout=15).returncode


def transfer(args):
    """Copia a una carpeta nueva. Sin --aplicar ni siquiera crea directorios."""
    if not shutil.which("rsync"):
        fail("Falta rsync local.")
    upload = args.accion == "subir"
    local, run = args.paths if upload else reversed(args.paths)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", run):
        fail("El identificador debe tener 1-63 letras ASCII, números, guiones o guiones bajos.")
    path = Path(local).expanduser()
    if path.is_symlink() or not path.name or (not local.strip()):
        fail("Indica una carpeta concreta, sin enlaces simbólicos.")
    path = path.resolve()
    home = Path.home().resolve()
    if upload and (not path.is_dir() or path == home or path in home.parents):
        fail("Selecciona una carpeta dedicada al experimento.")
    if not upload and (path.exists() or not path.parent.is_dir()):
        fail("El destino local debe ser nuevo y su carpeta padre debe existir.")
    query = r'''printf "CESGA_PATH=%s\n" "$LUSTRE"'''
    resp = subprocess.run(MUX + ["-n", HOST, query], capture_output=True, text=True, timeout=20)
    lines = [line[11:] for line in resp.stdout.splitlines() if line.startswith("CESGA_PATH=")]
    if resp.returncode or len(lines) != 1 or not re.fullmatch(r"/[A-Za-z0-9_./-]+", lines[0]):
        fail("No se pudo determinar una ruta remota LUSTRE válida. Comprueba cesga rutas.")
    base = Path(lines[0])
    if not base.name or ".." in base.parts:
        fail("Ruta LUSTRE inesperada.")
    remote = str(base / ("cesga-" + run))
    if upload:
        check = f"test ! -e {remote} && test ! -L {remote}"
        if args.aplicar:
            check += f" && mkdir -m 700 -- {remote}"
        if subprocess.run(MUX + ["-n", HOST, check], timeout=20).returncode:
            fail("No se puede reservar el destino remoto. Comprueba la conexión y usa un identificador nuevo.")
    elif args.aplicar:
        path.mkdir(mode=0o700)
    opts = ["rsync", "-rt", "--itemize-changes", "--stats", "--ignore-existing", "--no-links",
            "-e", shlex.join(MUX)]
    for pattern in (".*", "*.pem", "*.key", "*.p12", "*.pfx", "id_*", "credentials*", "secrets*",
                    "__pycache__", "node_modules", "venv"):
        opts += ["--exclude", pattern]
    if not args.aplicar:
        print("SIMULACIÓN. Revisa la lista y añade --aplicar solo si procede.", flush=True)
        opts.append("--dry-run")
    paths = [str(path) + "/", HOST + ":" + remote + "/"]
    if not upload:
        paths.reverse()
    print(" → ".join(paths), flush=True)
    result = subprocess.run(opts + ["--", *paths])
    if result.returncode:
        fail("Copia incompleta. Revisa el destino antes de usarlo. No se borró ningún archivo.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog="cesga")
    parser.add_argument("accion", choices=["doctor", "construir", "verificar", "vpn", "ruta", "estado",
                                         "abrir", "cerrar", *QUERIES, "subir", "bajar"])
    parser.add_argument("paths", nargs="*", help="subir CARPETA ID o bajar ID CARPETA")
    parser.add_argument("--portal", action="store_true", help="Imprime la consulta para pegar en FT3.")
    parser.add_argument("--directo", action="store_true", help="abrir desde red autorizada o VPN del sistema.")
    parser.add_argument("--tcpt", action="store_true", help="vpn por TCP si la red bloquea UDP.")
    parser.add_argument("--aplicar", action="store_true", help="Ejecuta la copia en vez de simularla.")
    args = parser.parse_args()
    action = args.accion
    if len(args.paths) != (2 if action in ("subir", "bajar") else 0):
        parser.error("Se esperan dos argumentos solo para subir o bajar.")
    if (args.tcpt and action != "vpn") or (args.directo and action != "abrir") or (
            args.aplicar and action not in ("subir", "bajar")):
        parser.error("Opción incompatible con la acción solicitada.")
    if args.portal:
        if action not in QUERIES:
            parser.error("--portal solo admite consultas de lectura.")
        print(QUERIES[action])
        return 0
    if action == "doctor":
        return doctor()
    if action in ("construir", "verificar", "vpn", "ruta"):
        return container(action, args.tcpt)
    if os.name != "posix" or not shutil.which("ssh"):
        fail("Hace falta OpenSSH en Linux, macOS o WSL. Alternativa sin conexión local: --portal.")
    if len(os.fsencode(SOCK)) > 100 or "%" in str(SOCK):
        fail("Ruta local incompatible con ControlPath. Usa --portal.")
    exists = private_dir(action == "abrir")
    if action == "abrir":
        if exists:
            fail("Sesión ya abierta." if active() else "Existe un socket sin respuesta. Revisa la sesión anterior.")
        start(args.directo)
    if not exists or not active():
        if action == "cerrar" and not exists:
            print("No hay sesión que cerrar.")
            return 0
        fail("Sin sesión SSH reutilizable. Si usas Podman, inicia cesga vpn. En otra terminal ejecuta " +
             shlex.join(["python3", str(Path(__file__).resolve()), "abrir"]) +
             " o usa el portal web.", 3)
    if action == "estado":
        print("Hay una sesión local de OpenSSH. Usa comprobar para verificar que FT3 responde.")
        return 0
    if action == "cerrar":
        return subprocess.run(BASE + ["-O", "exit", HOST], timeout=8).returncode
    # Si el socket desaparece, no iniciar otra conexión ni pedir credenciales.
    if action in ("subir", "bajar"):
        return transfer(args)
    # FT3 ya carga el entorno en SSH. Una segunda shell de login oculta /usr/bin.
    remote = QUERIES[action]
    result = subprocess.run(MUX + ["-n", HOST, remote], timeout=60)
    if result.returncode:
        print("Consulta incompleta. Revisa la sesión o las herramientas de FT3. No se reintenta.", file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.TimeoutExpired:
        fail("Tiempo agotado. Comprueba la red y la terminal interactiva antes de repetir.", 124)
    except (KeyboardInterrupt, EOFError):
        fail("Operación interrumpida.", 130)
    except OSError as error:
        fail(f"Error local de OpenSSH o de la ruta de sesión: {error}")
