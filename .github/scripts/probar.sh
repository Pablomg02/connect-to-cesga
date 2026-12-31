#!/bin/sh
# Recorre la instalación del README hasta el diálogo de la VPN. No contacta con el CESGA.
set -eu
. /etc/os-release
echo "$PRETTY_NAME · $(podman --version) · $(python3 --version) · $(ssh -V 2>&1)"
python3 -B -m unittest discover -s tests
./cesga instalar
"$HOME/.local/bin/cesga" doctor
"$HOME/.local/bin/cesga" construir
python3 -B .github/scripts/probar_vpn.py
