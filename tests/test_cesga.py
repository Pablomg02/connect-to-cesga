"""Pruebas offline. DNS, SSH y Podman nunca se dirigen a un servidor real."""
import importlib.util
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
        existing = self.root / ".claude/skills/cesga/SKILL.md"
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
