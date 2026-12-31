#!/usr/bin/env python3
"""Conecta con FinisTerrae III desde Linux mediante Podman y OpenSSH."""
import argparse
from collections import Counter
import math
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
    # Suma lo asignado a cada trabajo propio según el día en que empezó.
    "consumo": """(datos=$(sacct -X -n -P -S "$(date -d '29 days ago' +%F)" --format=Start,CPUTimeRAW) && printf '%s\\n' "$datos" |
LC_ALL=C awk -F'|' -v hoy="$(date +%F)" -v semana="$(date -d '6 days ago' +%F)" -v mes="$(date -d '29 days ago' +%F)" '
$1 ~ /^[0-9]/ { h = $2 / 3600; if ($1 >= mes) m += h; if ($1 >= semana) s += h; if ($1 >= hoy) d += h }
END { printf "Horas de núcleo asignadas a tus trabajos\\n  hoy: %.2f\\n  últimos 7 días: %.2f\\n  últimos 30 días: %.2f\\n", d, s, m
print "No incluye los núcleos bloqueados por la memoria." }')""",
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


def ask(command, timeout=60):
    return subprocess.run(MUX + ["-n", HOST, command], capture_output=True, text=True,
                          errors="replace", timeout=timeout)


def remote_dir(run):
    """Ruta de $LUSTRE/cesga-ID. Solo contiene caracteres seguros para la shell remota."""
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", run):
        fail("El identificador debe tener 1-63 letras ASCII, números, guiones o guiones bajos.")
    resp = ask(r'''printf "CESGA_PATH=%s\n" "$LUSTRE"''', 20)
    lines = [line[11:] for line in resp.stdout.splitlines() if line.startswith("CESGA_PATH=")]
    if resp.returncode or len(lines) != 1 or not re.fullmatch(r"/[A-Za-z0-9_./-]+", lines[0]):
        fail("No se pudo determinar una ruta remota LUSTRE válida. Comprueba cesga rutas.")
    base = Path(lines[0])
    if not base.name or ".." in base.parts:
        fail("Ruta LUSTRE inesperada.")
    return str(base / ("cesga-" + run))


def transfer(args):
    """Copia a una carpeta nueva. Sin --aplicar ni siquiera crea directorios.

    bajar --solo puede repetirse sobre la misma carpeta, que queda marcada con su origen.
    """
    if not shutil.which("rsync"):
        fail("Falta rsync local.")
    upload = args.accion == "subir"
    local, run = args.paths if upload else reversed(args.paths)
    if args.solo is not None and not re.fullmatch(r"\w[\w.-]*(/\w[\w.-]*)*", args.solo, re.ASCII):
        fail("--solo admite una subcarpeta relativa, por ejemplo resultados o resultados/cache.")
    path = Path(local).expanduser()
    if path.is_symlink() or not path.name or (not local.strip()):
        fail("Indica una carpeta concreta, sin enlaces simbólicos.")
    path = path.resolve()
    home = Path.home().resolve()
    if upload and (not path.is_dir() or path == home or path in home.parents):
        fail("Selecciona una carpeta dedicada al experimento.")
    origin = path / ".cesga-origen"
    source = f"{run}/{args.solo}\n"
    again = bool(args.solo) and origin.is_file() and origin.read_text() == source
    if not upload and not again and (path.exists() or not path.parent.is_dir()):
        fail("El destino local debe ser nuevo y su carpeta padre debe existir." +
             (" Solo se puede repetir sobre una carpeta creada con el mismo ID y --solo." if args.solo else ""))
    remote = remote_dir(run)
    if upload:
        check = f"test ! -e {remote} && test ! -L {remote}"
        if args.aplicar:
            check += f" && mkdir -m 700 -- {remote}"
        if subprocess.run(MUX + ["-n", HOST, check], timeout=20).returncode:
            fail("No se puede reservar el destino remoto. Comprueba la conexión y usa un identificador nuevo.")
    elif args.aplicar and not again:
        path.mkdir(mode=0o700)
        if args.solo:
            origin.write_text(source)
    # --update trae lo nuevo y lo cambiado en FT3, y respeta lo modificado después en local.
    opts = ["rsync", "-rt", "--itemize-changes", "--stats", "--no-links",
            "--update" if args.solo else "--ignore-existing",
            "-e", shlex.join(MUX)]
    for pattern in (".*", "*.pem", "*.key", "*.p12", "*.pfx", "id_*", "credentials*", "secrets*",
                    "__pycache__", "node_modules", "venv"):
        opts += ["--exclude", pattern]
    if not args.aplicar:
        print("SIMULACIÓN. Revisa la lista y añade --aplicar solo si procede.", flush=True)
        opts.append("--dry-run")
    paths = [str(path) + "/", HOST + ":" + remote + (f"/{args.solo}/" if args.solo else "/")]
    if not upload:
        paths.reverse()
    print(" → ".join(paths), flush=True)
    result = subprocess.run(opts + ["--", *paths])
    if result.returncode:
        fail("Copia incompleta. Revisa el destino antes de usarlo. No se borró ningún archivo.")
    return 0


def seconds(text):
    """Duración con formato de Slurm: M, M:S, H:M:S, D-H, D-H:M o D-H:M:S."""
    match = re.fullmatch(r"(?:(\d+)-)?(\d+(?::\d+){0,2})(?:\.\d+)?", text)
    if not match:
        return None
    parts = [int(n) for n in match[2].split(":")]
    if match[1] is not None:
        parts += [0] * (3 - len(parts))
    elif len(parts) < 3:
        parts = [0] + parts + [0] * (2 - len(parts))
    return int(match[1] or 0) * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]


def array_indices(text):
    """Tareas de un --array, por ejemplo 0-9:2,15%4."""
    if not re.fullmatch(r"\d+(-\d+(:\d+)?)?(,\d+(-\d+(:\d+)?)?)*(%\d+)?", text, re.ASCII):
        fail(f"No se entiende --array={text}.")
    indices = set()
    for part in text.split("%")[0].split(","):
        first, last, step = re.fullmatch(r"(\d+)(?:-(\d+)(?::(\d+))?)?", part).groups()
        first, last, step = int(first), int(last or first), int(step or 1)
        if last < first or step < 1 or last > 10**6:
            fail(f"Rango no válido en --array={text}.")
        indices.update(range(first, last + 1, step))
    return indices


def megabytes(text):
    match = re.fullmatch(r"(\d+)([KMGT]?)B?", text.upper(), re.ASCII)
    if not match or not int(match[1]):
        fail(f"Indica una cantidad de memoria concreta, por ejemplo 4G, en lugar de «{text}».")
    return math.ceil(int(match[1]) * 1024 ** ("KMGT".index(match[2] or "M") - 1))


def reserved_cores(cores, nodes, kinds, found):
    """Núcleos que cuenta el CESGA: los asignados y los que bloquea la memoria pedida.

    kinds son pares (núcleos, MB) de los nodos posibles. Se toma el más desfavorable.
    """
    memory = megabytes(found.get("mem") or found["mem-per-cpu"])
    fits = [(c, mb) for c, mb in kinds if mb >= memory]
    if not fits:
        fail("Ningún nodo de la partición tiene tanta memoria.")
    if "mem-per-cpu" in found:
        blocked = max(-(-cores * memory * c // mb) for c, mb in fits)
        return cores if blocked <= cores else blocked + nodes - 1
    each = max(-(-memory * c // mb) for c, mb in fits)
    if nodes == 1:
        return max(cores, each)
    # No se sabe cómo se reparten los núcleos entre nodos, así que es una cota superior.
    return min(cores + nodes * (each - 1), nodes * max(c for c, _ in fits))


def directives(text):
    """Lee --time, --array y la memoria. Rechaza lo que impediría calcular el gasto máximo."""
    found, shown, code = {}, [], False
    for line in text.splitlines():
        if line.startswith(("#SLURM", "#PBS", "#BSUB")):
            fail("sbatch también interpreta las líneas #SLURM, #PBS y #BSUB. Usa solo #SBATCH.")
        if not line.startswith("#SBATCH"):
            code |= bool(line.strip()) and not line.startswith("#")
            continue
        if code:
            fail("Hay líneas #SBATCH después de la primera orden. Slurm las ignora. Muévelas al principio.")
        try:
            words = shlex.split(line[7:])
        except ValueError:
            fail(f"No se entiende la directiva: {line}")
        # Para sbatch solo hay comentario si # empieza una palabra, no en a#b.
        words = words[:next((i for i, word in enumerate(words) if word.startswith("#")), None)]
        shown.append(" ".join(words))
        for i, word in enumerate(words):
            following = words[i + 1] if i + 1 < len(words) else ""
            if word.lower() in ("hetjob", "packjob"):
                fail("Los trabajos heterogéneos no están admitidos.")
            if re.match(r"(--nodes=?|-N)\d*-", word) or (word in ("--nodes", "-N") and "-" in following):
                fail("Fija un número exacto de nodos. Con un rango, el gasto puede cambiar.")
            if word.startswith("--"):
                name, equals, value = word[2:].partition("=")
                value = value if equals else following
                # sbatch acepta nombres abreviados.
                if len(name) > 1 and "array".startswith(name):
                    found["array"] = value
                elif name in ("time", "mem"):
                    found[name] = value
                elif name.startswith("mem-per-c"):
                    found["mem-per-cpu"] = value
                elif name.startswith("mem-per-g"):
                    fail("Usa --mem o --mem-per-cpu en lugar de --mem-per-gpu.")
                elif name.startswith("exclus") or name == "wait":
                    fail(f"--{name} no está admitido: no permite calcular el gasto o bloquea el envío.")
            elif re.match("-[a-zA-Z]", word):
                if word[1] in "at":
                    found["array" if word[1] == "a" else "time"] = word[2:] or following
                elif word[1] == "W" or (word[1] in "HhIkOQsvV" and len(word) > 2):
                    fail(f"Opción no admitida: {word}. Escribe cada opción por separado y no uses -W.")
    return found, shown


JOBS, LOCK = ".cesga-trabajos", ".cesga-enviando"
# Las variables SBATCH_* tienen prioridad sobre el script y podrían cambiar el gasto.
CLEAN = r'''for v in $(env | sed -n 's/^\(SBATCH_[A-Z0-9_]*\)=.*/\1/p'); do unset "$v"; done'''


def job_state(folder):
    """Trabajos registrados por lanzar y si quedó un envío a medias."""
    resp = ask(f"cd {folder} && {{ cat {JOBS} 2>/dev/null; test ! -e {LOCK} || echo A_MEDIAS; }}")
    if resp.returncode:
        fail(f"No se puede leer {folder}. Comprueba el identificador y la conexión.")
    lines = resp.stdout.split()
    return [line for line in lines if re.fullmatch(r"\d+", line)], "A_MEDIAS" in lines


def launch(args):
    """Calcula el gasto máximo y simula. Solo envía con --aplicar y dentro del tope."""
    if args.tope is None or not math.isfinite(args.tope) or args.tope <= 0:
        fail("Indica --tope con las horas de núcleo autorizadas, por ejemplo --tope 45.", 2)
    folder = remote_dir(args.paths[0])
    previous, halfway = job_state(folder)
    if halfway:
        fail(f"Hay un envío sin confirmar. Mira cesga cola. Si el trabajo no está, borra {folder}/{LOCK} en FT3.")
    if previous and not args.repetir:
        fail(f"Esta carpeta ya lanzó el trabajo {previous[-1]}. Para lanzar otro añade --repetir.")
    script = args.paths[1] if len(args.paths) == 2 else None
    if script is None:
        names = ask(f"cd {folder} && ls -1 | grep '[.]sbatch$'").stdout.splitlines()
        if len(names) != 1:
            fail("Indica el script: " + (", ".join(names) or "no hay ningún .sbatch en la carpeta") + ".")
        script = names[0]
    if not re.fullmatch(r"\w[\w.-]*", script, re.ASCII):
        fail("El script debe estar en la raíz de la carpeta y usar solo letras ASCII, números, puntos y guiones.")
    resp = ask(f"cat {folder}/{script}")
    if resp.returncode:
        fail(f"No se puede leer {script} en FT3.")
    found, shown = directives(clean_text(resp.stdout))
    limit = seconds(found.get("time", ""))
    if not limit:
        fail("El script necesita una línea #SBATCH --time con una duración concreta.")
    if ("mem" in found) == ("mem-per-cpu" in found):
        fail("El script necesita #SBATCH --mem o --mem-per-cpu, y solo una de las dos.")
    # El tiempo, la memoria y el array calculados se pasan a sbatch, así que son los que se aplican.
    kind = "mem" if "mem" in found else "mem-per-cpu"
    megabytes(found[kind])
    options = f"--no-requeue --time={found['time']} --{kind}={found[kind]}"
    tasks = 1
    if "array" in found:
        indices = array_indices(found["array"])
        if args.array is not None:
            chosen_tasks = array_indices(args.array)
            if not chosen_tasks <= indices:
                fail(f"--array solo puede elegir tareas del script, que son {found['array']}.")
            shown.append(f"Solo las tareas {args.array} de {found['array']}")
            # Conserva el máximo de tareas simultáneas que fija el script.
            throttle = "" if "%" in args.array else "".join(found["array"].partition("%")[1:])
            found["array"], indices = args.array + throttle, chosen_tasks
        tasks = len(indices)
        options += f" --array={found['array']}"
    elif args.array is not None:
        fail("El script no tiene #SBATCH --array, así que no hay tareas que elegir.")
    resp = ask(f"cd {folder} || exit 20; {CLEAN}; sbatch --test-only {options} {script} 2>&1")
    match = re.search(r"using (\d+) processors on nodes ([\w\[\],.-]+) in partition ([\w-]+)", resp.stdout, re.ASCII)
    if resp.returncode or not match:
        fail("Slurm no aceptó la simulación. No se ha enviado nada.\n" + clean_text(resp.stdout))
    asked = int(match[1])
    # Los nodos con GPU solo cuentan si la simulación ha elegido uno.
    info = ask(f"sinfo -h -N -n '{match[2]}' -o '%N|%c|%m' && sinfo -h -e -p {match[3]} -o '%G|%c|%m'")
    rows = [line.split("|") for line in info.stdout.splitlines() if re.fullmatch(r"[^|]+\|\d+\+?\|\d+\+?", line)]
    chosen = {row[0] for row in rows if re.fullmatch(r"[\w.-]+", row[0], re.ASCII)}
    kinds = {(int(c.rstrip("+")), int(mb.rstrip("+"))) for name, c, mb in rows if name in chosen or name == "(null)"}
    if info.returncode or not chosen:
        fail("No se pudo consultar la memoria de los nodos. No se ha enviado nada.")
    cores = reserved_cores(asked, len(chosen), kinds, found)
    if cores > asked:
        print(f"Pide {asked} núcleos, pero la memoria bloquea hasta {cores}. El CESGA cuenta los bloqueados.")
    # Slurm redondea el límite al minuto siguiente.
    hours = cores * tasks * math.ceil(limit / 60) / 60
    print("Directivas:", *shown, sep="\n  ")
    print(clean_text(resp.stdout).strip())
    print(f"Gasto máximo: {cores} núcleos × {tasks} tareas × {math.ceil(limit / 60)} min = "
          f"{hours:.3f} horas de núcleo. Tope: {args.tope:g}.", flush=True)
    if hours > args.tope:
        fail("Supera el tope. No se ha enviado nada.")
    if not args.aplicar:
        print("SIMULACIÓN. No se ha enviado nada. Añade --aplicar solo con la autorización del titular.")
        return 0
    unsure = f"No se sabe si Slurm aceptó el trabajo. No repitas el envío sin mirar cesga cola. Puede quedar la marca {LOCK}."
    try:
        resp = ask(f"""cd {folder} || exit 20
mkdir {LOCK} 2>/dev/null || exit 21
if [ -s {JOBS} ] && [ {int(args.repetir)} = 0 ]; then rmdir {LOCK}; exit 22; fi
{CLEAN}
id=$(sbatch --parsable {options} {script}) || exit 23
id=${{id%%;*}}
printf 'CESGA_ID=%s\\n' "$id"
printf '%s\\n' "$id" >> {JOBS} && rmdir {LOCK}""")
    except subprocess.TimeoutExpired:
        fail(unsure, 124)
    if resp.returncode in (20, 21, 22):
        fail("Otro proceso ha lanzado o está lanzando esta carpeta. No se ha enviado nada desde aquí.")
    sent = re.search(r"^CESGA_ID=(\d+)$", resp.stdout, re.M)
    if sent:
        print(f"Trabajo {sent[1]} enviado. Consulta su estado con cesga trabajo {args.paths[0]}")
        if resp.returncode:
            fail(f"No se pudo anotar en {folder}/{JOBS}. Guarda el número del trabajo.")
        return 0
    print(clean_text(resp.stderr).strip(), file=sys.stderr)
    # Un rechazo expreso permite reintentar. Un fallo de comunicación con Slurm, no.
    if resp.returncode == 23 and "submission failed" in resp.stderr and "timed out" not in resp.stderr:
        if ask(f"rmdir {folder}/{LOCK}").returncode == 0:
            fail("Slurm rechazó el trabajo. No se ha enviado nada.")
    fail(unsure)


def clean_text(text):
    """Quita secuencias de control de las salidas remotas."""
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


def size(text):
    match = re.fullmatch(r"([\d.]+)([KMGT]?)", text)
    return float(match[1]) * 1024 ** " KMGT".index(match[2] or " ") if match else 0


def progress(folder):
    """Últimos archivos escritos en la carpeta. Un resultado vacío o parado se ve aquí."""
    # Tres niveles bastan para los resultados y evitan recorrer un entorno de Python completo.
    resp = ask(f"""cd {folder} && date +%s && find . -maxdepth 3 \\( -name '.?*' -o -name __pycache__ -o -name node_modules \\
-o -name venv \\) -prune -o -type f -printf '%T@|%s|%P\\n' 2>/dev/null | sort -rn | head -n 5""")
    now, *lines = clean_text(resp.stdout).splitlines() or [""]
    rows = [line.split("|", 2) for line in lines if re.fullmatch(r"\d+(\.\d+)?\|\d+\|.+", line, re.ASCII)]
    if not rows or not now.isdigit():
        return
    print("Últimos archivos modificados:")
    for when, length, name in rows:
        age, length = max(0, int(now) - int(float(when))), int(length)
        age = f"{age} s" if age < 120 else f"{age // 60} min" if age < 7200 else f"{age // 3600} h"
        print(f"  {name} · {f'{length} B' if length < 1024 else f'{length / 1024:.1f} KB'} · hace {age}")


def job(args):
    """Estado, uso y final del registro del último trabajo lanzado desde una carpeta."""
    folder = remote_dir(args.paths[0])
    jobs, halfway = job_state(folder)
    if halfway:
        print("Aviso: hay un envío sin confirmar. Mira cesga cola.")
    if not jobs:
        fail("No hay trabajos lanzados con cesga lanzar en esta carpeta.")
    last = jobs[-1]
    print(f"Trabajo {last}" + (f" · anteriores: {', '.join(jobs[:-1])}" if jobs[:-1] else ""))
    resp = ask(f"sacct -j {last} -n -P --format=JobID,State,ExitCode,ElapsedRaw,AllocCPUS,TotalCPU,MaxRSS")
    tasks, memory = [], Counter()
    for line in resp.stdout.splitlines():
        row = line.split("|")
        if len(row) != 7:
            continue
        name = row[0].split(".")[0]
        memory[name] = max(memory[name], size(row[6]))
        if "." not in row[0]:
            tasks.append(row)
    queue = ask(f"squeue -h -j {last} -o '%i %T %R' 2>/dev/null").stdout
    if resp.returncode or not tasks:
        print(clean_text(queue).strip() or "Slurm todavía no muestra datos de este trabajo. Repite en un minuto.")
        return 0
    states = Counter(row[1].split()[0] for row in tasks)
    print("Estado:", ", ".join(f"{state} {n}" for state, n in states.items()))
    waiting = ("PENDING", "RUNNING", "COMPLETING", "SUSPENDED", "REQUEUED")
    failed = [row for row in tasks if row[1].split()[0] not in waiting + ("COMPLETED",)]
    spent = 0
    for row in tasks:
        spent += int(row[3] or 0) * int(row[4] or 0)
    for name, state, code, elapsed, cpus, total, _ in (failed + [r for r in tasks if r not in failed])[:20]:
        text = f"  {name} {state} · salida {code} · {elapsed or 0} s · {cpus or 0} núcleos"
        reserved = int(elapsed or 0) * int(cpus or 0)
        if state.split()[0] not in waiting and reserved:
            text += f" · CPU usada {100 * (seconds(total) or 0) / reserved:.0f} %"
            text += f" · memoria {memory[name] / 1024 ** 3:.2f} GB"
        print(text)
    if len(tasks) > 20:
        print(f"  … y {len(tasks) - 20} más")
    print(f"Horas de los núcleos asignados: {spent / 3600:.3f}. No incluye los bloqueados por la memoria. En trabajos cortos la memoria medida puede quedarse corta.")
    if states["PENDING"]:
        print("Espera:", clean_text(queue).strip())
    progress(folder)
    key = failed[0][0] if failed and re.fullmatch(r"[\d_]+", failed[0][0]) else last
    log = ask(f"""cd {folder} && f=$(ls -1td -- *{key}* 2>/dev/null | head -n 1) && [ -f "$f" ] &&
printf '%s\\n' "$f" && tail -n 60 -- "$f" | tail -c 8000""").stdout
    # El CESGA añade al final un informe seff, que taparía la salida del programa.
    log = re.split(r"\n\*{20,}\n[*\s]*JOB EFFICIENCY REPORT", clean_text(log))[0].strip().splitlines()
    print("Final del registro " + "\n".join(log[:1] + log[1:][-20:]) if log else "No hay ningún registro con el número del trabajo.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog="cesga")
    parser.add_argument("accion", choices=["doctor", "construir", "verificar", "vpn", "ruta", "estado",
                                         "abrir", "cerrar", *QUERIES, "subir", "bajar", "lanzar", "trabajo"])
    parser.add_argument("paths", nargs="*", help="subir CARPETA ID, bajar ID CARPETA, lanzar ID [SCRIPT] o trabajo ID")
    parser.add_argument("--portal", action="store_true", help="Imprime la consulta para pegar en FT3.")
    parser.add_argument("--directo", action="store_true", help="abrir desde red autorizada o VPN del sistema.")
    parser.add_argument("--tcpt", action="store_true", help="vpn por TCP si la red bloquea UDP.")
    parser.add_argument("--aplicar", action="store_true", help="Ejecuta la copia o el envío en vez de simularlos.")
    parser.add_argument("--solo", metavar="SUBCARPETA", help="bajar solo esa subcarpeta. Se puede repetir.")
    parser.add_argument("--tope", type=float, metavar="HORAS", help="lanzar: máximo de horas de núcleo autorizadas.")
    parser.add_argument("--array", metavar="TAREAS", help="lanzar: solo esas tareas del array del script, por ejemplo 0.")
    parser.add_argument("--repetir", action="store_true", help="lanzar otro trabajo desde una carpeta ya usada.")
    args = parser.parse_args()
    action = args.accion
    if len(args.paths) not in {"subir": (2,), "bajar": (2,), "lanzar": (1, 2), "trabajo": (1,)}.get(action, (0,)):
        parser.error("Número de argumentos incorrecto. Usa subir CARPETA ID, bajar ID CARPETA, "
                     "lanzar ID [SCRIPT] o trabajo ID.")
    if (args.tcpt and action != "vpn") or (args.directo and action != "abrir") or (
            args.aplicar and action not in ("subir", "bajar", "lanzar")) or (
            args.solo is not None and action != "bajar") or (
            (args.tope is not None or args.repetir or args.array is not None) and action != "lanzar"):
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
    if action == "lanzar":
        return launch(args)
    if action == "trabajo":
        return job(args)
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
