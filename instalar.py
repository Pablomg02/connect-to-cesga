"""Instala la skill y su lanzador para el usuario actual, sin sudo."""
import argparse
from datetime import datetime
import filecmp
import os
from pathlib import Path
import shutil
import tempfile

home = Path.home()
src = Path(__file__).resolve().parent / "skill" / "cesga"
dst = home / ".claude" / "skills" / "cesga"
cli = home / ".local" / "bin" / "cesga"
target = dst / "scripts" / "ft3.py"
files = ("SKILL.md", "scripts/ft3.py", "references/conexion.md", "references/normas.md",
         "references/trabajos.md", "container/.containerignore", "container/Containerfile", "container/route-ft3", "container/vpn")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actualizar", action="store_true", help="Guarda copia de la versión anterior")
    args = parser.parse_args()
    if os.getuid() == 0:
        raise SystemExit("Instala como usuario normal, sin sudo.")
    os.umask(0o077)
    if os.path.lexists(cli) and not (cli.is_symlink() and os.readlink(cli) == str(target)):
        raise SystemExit(f"Ya existe otro lanzador en {cli}. No se ha tocado.")
    if dst.is_symlink() or (dst.exists() and not dst.is_dir()):
        raise SystemExit("Destino no válido. Revisa ~/.claude/skills/cesga.")
    same = dst.exists() and all((dst / p).is_file() and not (dst / p).is_symlink()
                                and filecmp.cmp(src / p, dst / p, shallow=False) for p in files)
    if dst.exists() and not same and not args.actualizar:
        raise SystemExit("Ya existe la skill. Para conservar una copia y actualizar usa ./cesga instalar --actualizar")
    cli.parent.mkdir(parents=True, exist_ok=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not same:
        with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
            stage = Path(tmp) / "cesga"
            for rel in files:
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src / rel, stage / rel)
                (stage / rel).chmod(0o700 if os.access(src / rel, os.X_OK) else 0o600)
            backup = None
            if dst.exists():
                backup = home / ".local/state/connect-to-cesga" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(backup))
                print("Copia anterior:", backup)
            try:
                stage.rename(dst)
            except OSError:
                if backup:
                    shutil.move(str(backup), str(dst))
                raise
    if not cli.is_symlink():
        cli.symlink_to(target)
    print(f"Skill /cesga instalada. Siguiente paso: {cli} doctor")
    if shutil.which("cesga") != str(cli):
        print('Usa ~/.local/bin/cesga o añade ~/.local/bin al PATH de la terminal.')


if __name__ == "__main__":
    main()
