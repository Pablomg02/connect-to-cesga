"""Pruebas offline. DNS, SSH, Slurm y Podman nunca se dirigen a un servidor real."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skill/cesga/scripts/ft3.py"
spec = importlib.util.spec_from_file_location("ft3", SCRIPT)
ft3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft3)


class TestCesga(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.lustre = self.root / "lustre"
        self.lustre.mkdir()
        edit = patch.dict(os.environ, HOME=tmp.name, LUSTRE=str(self.lustre),
                          PATH=f"{self.tools}:/usr/bin:/bin", PYTHONDONTWRITEBYTECODE="1")
        edit.start()
        self.addCleanup(edit.stop)
        self.stub("ssh", "exit 97")
        self.stub("podman", "exit 98")

    def stub(self, name, body):
        path = self.tools / name
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def cli(self, *args, status=0):
        proc = subprocess.run([ROOT / 'cesga', *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=10)
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc.stdout

    def test_portal(self):
        for action in ft3.QUERIES:
            cmd = self.cli(action, "--portal")
            subprocess.run(["bash", "-n", "-c", cmd], check=True)
        self.assertEqual(self.cli("limites", "--portal"), "batchlim\n")
        self.cli("abrir", "--portal", status=2)
        self.cli("resumen", "--aplicar", status=2)
        self.cli("cola", "; echo NO", status=2)
        self.cli("abrir", status=1)
        self.cli("estado", status=3)

    def test_installer(self):
        self.cli("instalar")
        self.cli("instalar")
        launcher = self.root / ".local/bin/cesga"
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertEqual(subprocess.check_output([launcher, "cuota", "--portal"]), b"myquota\n")
        installed = self.root / ".claude/skills/cesga"
        tree = lambda top: {str(p.relative_to(top)) for p in top.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(tree(installed), tree(ROOT / "skill/cesga"))
        existing = installed / "SKILL.md"
        existing.write_text("antigua")
        self.cli("instalar", status=1)
        self.cli("instalar", "--actualizar")
        copies = list((self.root / ".local/state/connect-to-cesga").glob("*/SKILL.md"))
        self.assertEqual([p.read_text() for p in copies], ["antigua"])

    @unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64", "La imagen es solo para Linux x86-64")
    def test_no_root_or_mounts(self):
        self.assertIn("--cap-drop=all", ft3.RUNTIME)
        self.assertIn("--security-opt=no-new-privileges", ft3.RUNTIME)
        self.assertEqual([opt for opt in ft3.RUNTIME if "unmask" in opt],
                         ["--security-opt=unmask=/proc/sys"])
        self.assertFalse(set(ft3.RUNTIME) & {"--privileged", "--net=host", "--network=host", "-v", "--mount"})
        self.stub("podman", """case "$2" in
        info) echo true ;;
        build) echo build ;;
        run) echo "$@" ;;
        *) exit 99 ;;
        esac""")
        out = self.cli("construir")
        self.assertIn("--network=none", out)
        self.assertIn("ip tuntap", out)
        self.stub("podman", "echo false")
        self.cli("construir", status=1)

    def test_tun_settings(self):
        self.stub("ip", "exit 0")
        probe = ft3.TUN_TEST.replace("/proc/sys/net/ipv4/conf/cesga0", str(self.root))
        probe = probe.replace("snx-rs --version", ":").replace("test -w /etc/resolv.conf", ":")
        subprocess.run(["sh", "-c", probe], check=True, capture_output=True)
        for name, value in {"rp_filter": "2", "promote_secondaries": "1",
                            "forwarding": "0", "disable_policy": "0"}.items():
            self.assertEqual((self.root / name).read_text().strip(), value)
        # A read-only /proc/sys or failed write must never produce a success message.
        bad = probe.replace(str(self.root), str(self.root / "missing"))
        failed = subprocess.run(["sh", "-c", bad], capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn(b"verificados", failed.stdout)

    def test_route(self):
        # Ejecutar la misma lógica con una interfaz ficticia, sin abrir sockets.
        route = (ft3.CONTEXT / "route-ft3").read_text().replace("/sys/class/net/cesga0", str(self.root))
        self.stub("getent", "echo '192.0.2.1 STREAM ft3.cesga.es'")
        self.stub("nc", 'echo "$@"')
        self.stub("ip", "echo '192.0.2.1 dev eth0 src 192.0.2.2'")
        args = ["sh", "-c", route, "route-ft3", "connect"]
        denied = subprocess.run(args, capture_output=True)
        self.assertEqual(denied.returncode, 1)
        self.assertFalse(denied.stdout)
        self.stub("ip", "echo '192.0.2.1 dev cesga0 src 192.0.2.2'")
        self.assertEqual(subprocess.check_output(args), b"-4 -n -N 192.0.2.1 22\n")

    @unittest.skipUnless(shutil.which("rsync"), "Falta rsync")
    def test_rsync(self):
        # Los dos extremos de rsync corren localmente sobre los datos de este test.
        self.stub("ssh", """while [ "$1" != "ft3.cesga.es" ]; do shift; done
shift
case "$1" in
  printf*) printf 'CESGA_PATH=%s\\n' "$LUSTRE" ;;
  test*) exec sh -c "$1" ;;
  rsync) exec "$@" ;;
  *) exit 90 ;;
esac""")
        src = self.root / "origen con espacios"
        src.mkdir()
        (src / "train.py").write_text("print(42)")
        (src / ".env").write_text("fake")
        (src / "test.key").write_text("example")
        (src / "link").symlink_to(src / "train.py")
        remote = self.lustre / "cesga-run01"
        dest = self.root / "bajada"

        def run(*args):
            with patch.object(ft3, "private_dir", return_value=True), patch.object(ft3, "active", return_value=True), \
                 patch.object(sys, "argv", ["cesga", *map(str, args)]):
                self.assertEqual(ft3.main(), 0)
        run("subir", src, "run01")
        self.assertFalse(remote.exists())
        run("subir", src, "run01", "--aplicar")
        self.assertEqual([f.name for f in remote.iterdir()], ["train.py"])
        with self.assertRaises(SystemExit):
            run("subir", src, "run01", "--aplicar")
        run("bajar", "run01", dest)
        self.assertFalse(dest.exists())
        run("bajar", "run01", dest, "--aplicar")
        self.assertEqual((dest / "train.py").read_text(), "print(42)")
        for args in [("bajar", "run01", dest), ("subir", src, "../otro"), ("subir", self.root, "run02")]:
            with self.assertRaises(SystemExit):
                run(*args, "--aplicar")
        alias = self.root.parent / (self.root.name + "-enlace")
        alias.symlink_to(self.root)
        self.addCleanup(alias.unlink)
        with patch.dict(os.environ, HOME=str(alias)), self.assertRaises(SystemExit):
            run("subir", self.root, "run03", "--aplicar")

    def remote(self, *args, status=0):
        """Ejecuta una acción como si hubiera sesión. ssh corre las órdenes en este equipo."""
        out = io.StringIO()
        code = 0
        with patch.object(ft3, "private_dir", return_value=True), patch.object(ft3, "active", return_value=True), \
             patch.object(sys, "argv", ["cesga", *map(str, args)]), redirect_stdout(out), redirect_stderr(out):
            try:
                code = ft3.main()
            except SystemExit as stop:
                code = stop.code
        self.assertEqual(code, status, out.getvalue())
        return out.getvalue()

    def slurm(self, script, cores=32):
        """Carpeta remota ficticia con un script y un Slurm simulado que anota cada envío."""
        self.stub("ssh", """while [ "$1" != "ft3.cesga.es" ]; do shift; done
shift
case "$1" in rsync) exec "$@" ;; *) exec bash -c "$1" ;; esac""")
        self.stub("sbatch", f"""test -z "${{SBATCH_ARRAY_INX:-}}" || {{ echo variable heredada >&2; exit 9; }}
echo "$@" >> "{self.root}/sbatch.log"
case "$1" in
  --test-only) echo 'sbatch: Job 5 to start at 2026-12-31T15:00:00 using {cores} processors on nodes c1 in partition short' >&2 ;;
  *) echo '777;finisterrae3' ;;
esac""")
        self.stub("sinfo", """case "$2" in
  -N) printf 'c1|64|252928\\nc1|64|252928\\n' ;;
  *) printf '(null)|64|252928\\n(null)|48|184320\\n(null)|64|2059264\\ngpu:a100:8(S:0-1)|64|506880\\n' ;;
esac""")
        folder = self.lustre / "cesga-sim01"
        folder.mkdir()
        (folder / "lote.sbatch").write_text(script)
        return folder

    def sent(self):
        log = self.root / "sbatch.log"
        return [line for line in log.read_text().splitlines() if "--test-only" not in line] if log.exists() else []

    LOTE = "#!/bin/bash\n# nota\n#SBATCH --time=00:20:00 # tope\n#SBATCH --array=0-3\n#SBATCH --mem=32G\n\nset -e\n./sim\n"

    def test_launch(self):
        folder = self.slurm(self.LOTE)
        with patch.dict(os.environ, SBATCH_ARRAY_INX="0-99"):
            out = self.remote("lanzar", "sim01", "--tope", "45")
            self.assertIn("32 núcleos × 4 tareas × 20 min = 42.667 horas", out)
            self.assertIn("SIMULACIÓN", out)
            self.assertIn("Supera el tope", self.remote("lanzar", "sim01", "--tope", "42", "--aplicar", status=1))
            self.assertEqual(self.sent(), [])
            self.assertEqual([f.name for f in folder.iterdir()], ["lote.sbatch"])
            self.assertIn("Trabajo 777 enviado", self.remote("lanzar", "sim01", "--tope", "45", "--aplicar"))
        self.assertEqual(self.sent(), ["--parsable --no-requeue --time=00:20:00 --mem=32G --array=0-3 lote.sbatch"])
        self.assertEqual((folder / ft3.JOBS).read_text(), "777\n")
        self.assertFalse((folder / ft3.LOCK).exists())
        self.assertIn("ya lanzó", self.remote("lanzar", "sim01", "--tope", "45", "--aplicar", status=1))
        self.assertEqual(len(self.sent()), 1)
        self.remote("lanzar", "sim01", "lote.sbatch", "--tope", "45", "--repetir", "--aplicar")
        self.assertEqual(len(self.sent()), 2)
        for tope in ("0", "nan", "inf", "-1"):
            self.remote("lanzar", "sim01", f"--tope={tope}", "--repetir", "--aplicar", status=2)
        self.remote("lanzar", "sim01", "--repetir", "--aplicar", status=2)
        self.remote("lanzar", "sim01", "../otro.sbatch", "--tope", "45", "--repetir", "--aplicar", status=1)
        self.remote("lanzar", "nohay", "--tope", "45", "--aplicar", status=1)
        self.assertEqual(len(self.sent()), 2)

    def test_launch_some_tasks(self):
        folder = self.slurm(self.LOTE.replace("0-3", "0-3%2"))
        # Una sola tarea cabe en un tope en el que no cabe el array entero.
        self.remote("lanzar", "sim01", "--tope", "11", "--aplicar", status=1)
        out = self.remote("lanzar", "sim01", "--array", "0", "--tope", "11", "--aplicar")
        self.assertIn("32 núcleos × 1 tareas × 20 min = 10.667 horas", out)
        self.assertIn("Solo las tareas 0 de 0-3%2", out)
        self.remote("lanzar", "sim01", "--array", "1-3", "--tope", "31", "--repetir", "--aplicar", status=1)
        self.remote("lanzar", "sim01", "--array", "1-3", "--tope", "32", "--aplicar", status=1)
        self.remote("lanzar", "sim01", "--array", "1-3", "--tope", "32", "--repetir", "--aplicar")
        self.remote("lanzar", "sim01", "--array", "1-3%1", "--tope", "32", "--repetir", "--aplicar")
        self.assertEqual([line.split()[4] for line in self.sent()], ["--array=0%2", "--array=1-3%2", "--array=1-3%1"])
        for tasks in ("4", "0-4", "", "$(id)", "0 --exclusive"):
            self.remote("lanzar", "sim01", f"--array={tasks}", "--tope", "99", "--repetir", "--aplicar", status=1)
        (folder / "lote.sbatch").write_text(self.LOTE.replace("#SBATCH --array=0-3\n", ""))
        self.remote("lanzar", "sim01", "--array", "0", "--tope", "99", "--repetir", "--aplicar", status=1)
        self.remote("trabajo", "sim01", "--array", "0", status=2)
        self.assertEqual(len(self.sent()), 3)

    @unittest.skipUnless(platform.system() == "Linux", "Las consultas usan date y find de GNU, como FT3")
    def test_usage_and_progress(self):
        def day(ago):
            return subprocess.check_output(["date", "-d", f"{ago} days ago", "+%FT12:00:00"], text=True).strip()
        rows = "\n".join([f"{day(0)}|3600", f"{day(0)}|1800", f"{day(6)}|3600", f"{day(7)}|7200", f"{day(29)}|3600",
                          f"{day(30)}|360000", "Unknown|0", "|"])
        self.stub("sacct", f"cat <<'E'\n{rows}\nE")
        out = subprocess.check_output(["bash", "-c", ft3.QUERIES["consumo"]], text=True)
        self.assertIn("hoy: 1.50\n  últimos 7 días: 2.50\n  últimos 30 días: 5.50\n", out)
        self.stub("sacct", "exit 1")
        self.assertNotEqual(subprocess.run(["bash", "-c", ft3.QUERIES["consumo"]], capture_output=True).returncode, 0)

        folder = self.slurm(self.LOTE)
        self.remote("lanzar", "sim01", "--tope", "45", "--aplicar")
        self.stub("squeue", "exit 0")
        self.stub("sacct", "echo '777_0|RUNNING|0:0|90|32|00:00:00|'")
        old = 1.7e9
        for name, text, when in [("res/a.out", "", None), ("res/b.json", "x" * 2048, old), ("venv/lib/c.py", "x", None),
                                 ("res/__pycache__/d.pyc", "x", None), (".oculto/e", "x", None),
                                 ("entorno/lib/python3/f.py", "x", None)]:
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            if when:
                os.utime(path, (when, when))
        os.utime(folder / "lote.sbatch", (old - 9, old - 9))
        out = self.remote("trabajo", "sim01").split("modificados:\n")[1].splitlines()
        self.assertRegex(out[0], r"^  res/a\.out · 0 B · hace \d s$")
        self.assertRegex(out[1], r"^  res/b\.json · 2\.0 KB · hace \d+ h$")
        self.assertRegex(out[2], r"^  lote\.sbatch · ")
        self.assertIn("No hay ningún registro", out[3])

    def test_launch_memory(self):
        # 1 núcleo con toda la memoria de un nodo cuenta como el nodo entero.
        folder = self.slurm("", cores=1)
        script = folder / "lote.sbatch"

        def launch(memory, tope, status=0):
            script.write_text(f"#!/bin/bash\n#SBATCH --time=60\n#SBATCH {memory}\n./sim\n")
            return self.remote("lanzar", "sim01", "--tope", tope, "--aplicar", status=status)
        self.assertIn("bloquea hasta 64", launch("--mem=247G", "63", 1))
        self.assertIn("bloquea hasta 11", launch("--mem-per-cpu 40GB", "10", 1))
        for memory in ("--job-name=x", "--mem=0", "--mem=mucha", "--mem=4G --mem-per-cpu=4G", "--mem-per-gpu=4G",
                       "--mem=3000G"):
            launch(memory, "1000", 1)
        self.assertEqual(self.sent(), [])
        self.stub("sinfo", "exit 1")
        self.assertIn("No se pudo consultar", launch("--mem=4G", "1000", 1))
        self.assertEqual(self.sent(), [])
        kinds = {(64, 252928), (48, 184320)}
        for cores, nodes, found, expected in [
                (32, 1, {"mem": "32G"}, 32), (1, 1, {"mem": "3G"}, 1), (1, 1, {"mem": "8192"}, 3),
                (64, 1, {"mem-per-cpu": "3G"}, 64), (32, 2, {"mem-per-cpu": "7500M"}, 63 + 1),
                (64, 2, {"mem": "1G"}, 64), (16, 2, {"mem": "64G"}, 16 + 2 * 17), (128, 2, {"mem": "247G"}, 128)]:
            self.assertEqual(ft3.reserved_cores(cores, nodes, kinds, found), expected, found)

    def test_launch_uncertain(self):
        folder = self.slurm(self.LOTE)
        good = (self.tools / "sbatch").read_text()

        def broken(message):
            (self.tools / "sbatch").write_text(good.replace("*) echo '777;finisterrae3' ;;",
                                                            f"*) echo '{message}' >&2; exit 1 ;;"))
        # Un rechazo claro permite reintentar. Sin respuesta de Slurm, el trabajo podría existir.
        broken("sbatch: error: Batch job submission failed: Invalid qos specification")
        self.assertIn("rechazó", self.remote("lanzar", "sim01", "--tope", "45", "--aplicar", status=1))
        self.assertFalse((folder / ft3.LOCK).exists())
        broken("sbatch: error: Batch job submission failed: Socket timed out on send/recv operation")
        self.assertIn("No se sabe", self.remote("lanzar", "sim01", "--tope", "45", "--aplicar", status=1))
        self.assertTrue((folder / ft3.LOCK).exists())
        (self.tools / "sbatch").write_text(good)
        before = len(self.sent())
        self.assertIn("sin confirmar", self.remote("lanzar", "sim01", "--tope", "45", "--aplicar", "--repetir", status=1))
        self.assertEqual(len(self.sent()), before)

    def test_launch_cost(self):
        for text, expected in {"20": 1200, "20:30": 1230, "1:00:00": 3600, "1-0": 86400, "1-02:03": 93780,
                               "00:01:17.123": 77, "UNLIMITED": None, "": None}.items():
            self.assertEqual(ft3.seconds(text), expected, text)
        for text, expected in {"0-9": 10, "5": 1, "0-9:2,15%4": 6, "1,1,2": 2}.items():
            self.assertEqual(len(ft3.array_indices(text)), expected, text)
        for line, expected in {"--array=0-3": "0-3", "--array 0-3": "0-3", "--arr=0-3": "0-3", "-a 0-3": "0-3",
                               "-a0-3": "0-3", "-c 4 -a '0-3'": "0-3", "-c 4 # --array=0-3": None,
                               "--comment=a#b --array=0-3": "0-3"}.items():
            self.assertEqual(ft3.directives(f"#!/bin/bash\n#SBATCH {line}\n")[0].get("array"), expected, line)
        for line in ("-Ha 0-3", "hetjob", "--exclusive", "--wait", "-W", "--comment='x",
                     "--nodes=1-4", "--nodes 1-4", "-N1-4", "-N 1-4"):
            with self.assertRaises(SystemExit, msg=line), redirect_stderr(io.StringIO()):
                ft3.directives(f"#!/bin/bash\n#SBATCH {line}\n")
        for text in ("0-", "3-1", "0-9:0", "$(id)", "", "٣"):
            with self.assertRaises(SystemExit, msg=text), redirect_stderr(io.StringIO()):
                ft3.array_indices(text)
        for text in ("./sim\n#SBATCH --array=0-9", "#PBS -J 0-9", "#SLURM --array=0-9"):
            with self.assertRaises(SystemExit, msg=text), redirect_stderr(io.StringIO()):
                ft3.directives(f"#!/bin/bash\n{text}\n")

    def test_job(self):
        folder = self.slurm(self.LOTE)
        self.assertIn("No hay trabajos", self.remote("trabajo", "sim01", status=1))
        self.remote("lanzar", "sim01", "--tope", "45", "--aplicar")
        self.stub("squeue", "echo '777_[2-3] PENDING (Priority)'")
        self.stub("sacct", "exit 1")
        self.assertIn("Priority", self.remote("trabajo", "sim01"))
        self.stub("sacct", """cat <<'E'
777_0|COMPLETED|0:0|25|4|01:17.123|
777_0.batch|COMPLETED|0:0|25|4|01:17.123|2097152K
777_1|OUT_OF_MEMORY|0:125|10|4|00:10|
777_[2-3]|PENDING|0:0|0|4|00:00:00|
E""")
        (folder / "salida-777_0.out").write_text("bien\n")
        (folder / "salida-777_1.out").write_text("".join(f"paso {n}\n" for n in range(30)) + "sin memoria\x1b[2J\n\n" + "*" * 77 + "\n*" + " " * 75 +
                                               "*\n*          JOB EFFICIENCY REPORT (seff 777)          *\nCores: 4\n")
        out = self.remote("trabajo", "sim01")
        self.assertIn("COMPLETED 1, OUT_OF_MEMORY 1, PENDING 1", out)
        self.assertIn("CPU usada 77 % · memoria 2.00 GB", out)
        self.assertIn("asignados: 0.039", out)
        # Enseña el registro de la tarea que falló y sin secuencias de control.
        self.assertIn("salida-777_1.out\npaso 11\n", out)
        self.assertTrue(out.endswith("paso 29\nsin memoria\n"), out)

    @unittest.skipUnless(shutil.which("rsync"), "Falta rsync")
    def test_partial_download(self):
        folder = self.slurm(self.LOTE)
        (folder / "entorno").mkdir()
        (folder / "entorno/python").write_text("grande")
        (folder / "resultados").mkdir()
        a, b = folder / "resultados/a.json", folder / "resultados/b.json"
        a.write_text("1")
        dest = self.root / "res"
        # rsync escribe en la salida real, por eso no se comprueba su texto.
        self.remote("bajar", "sim01", dest, "--solo", "resultados")
        self.assertFalse(dest.exists())
        self.remote("bajar", "sim01", dest, "--solo", "resultados", "--aplicar")
        self.assertEqual(sorted(f.name for f in dest.iterdir()), [".cesga-origen", "a.json"])
        (dest / "a.json").write_text("editado")
        os.utime(dest / "a.json", (1.9e9, 1.9e9))  # Edición local posterior a la descarga.
        b.write_text("2")
        self.remote("bajar", "sim01", dest, "--solo", "resultados", "--aplicar")
        self.assertEqual([(dest / n).read_text() for n in ("a.json", "b.json")], ["editado", "2"])
        b.write_text("cambiado")
        os.utime(b, (2e9, 2e9))
        self.remote("bajar", "sim01", dest, "--solo", "resultados", "--aplicar")
        self.assertEqual((dest / "b.json").read_text(), "cambiado")
        # Otra procedencia o una carpeta ajena se rechazan.
        self.remote("bajar", "sim01", dest, "--solo", "entorno", "--aplicar", status=1)
        self.remote("bajar", "sim01", self.root, "--solo", "resultados", "--aplicar", status=1)
        for sub in ("../x", "/etc", "a/../b", "", "$(id)"):
            self.remote("bajar", "sim01", self.root / "otra", f"--solo={sub}", "--aplicar", status=1)
        self.remote("subir", dest, "sim02", "--solo", "resultados", status=2)

    def test_ft3_uses_original_ssh_environment(self):
        # FT3 pierde Slurm al ejecutar una segunda shell de inicio.
        with patch.object(ft3, "private_dir", return_value=True), patch.object(ft3, "active", return_value=True), \
             patch.object(sys, "argv", ["cesga", "resumen"]), patch.object(ft3.subprocess, "run") as call:
            call.return_value.returncode = 0
            self.assertEqual(ft3.main(), 0)
            self.assertEqual(call.call_args.args[0][-2:], [ft3.HOST, ft3.QUERIES["resumen"]])

    def test_ssh_closed(self):
        self.assertIn("ProxyCommand=false", ft3.MUX)
        self.assertIn("BatchMode=yes", ft3.MUX)
        self.assertEqual(ft3.PROXY[-1], "/usr/local/bin/route-ft3")
        for cmd in ft3.QUERIES.values():
            self.assertNotIn("scancel", shlex.split(cmd))
