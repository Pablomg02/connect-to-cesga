#!/bin/sh
# Prepara un contenedor de pruebas con un usuario normal y el Podman de la distribución.
set -eu
if command -v apt-get >/dev/null; then
    apt-get update
    apt-get install -y --no-install-recommends ca-certificates python3 podman uidmap slirp4netns \
        fuse-overlayfs openssh-client rsync passt
else
    dnf install -y python3 podman shadow-utils util-linux slirp4netns fuse-overlayfs openssh-clients rsync
    rpm --setcaps shadow-utils
fi
useradd --create-home --shell /bin/sh prueba
chmod 666 /dev/net/tun
cp -r /repo /home/prueba/repo
chown -R prueba: /home/prueba/repo
exec su - prueba -c 'cd repo && sh .github/scripts/probar.sh'
