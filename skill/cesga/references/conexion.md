# Conectar con el CESGA

Rutas y documentación revisadas el 23 de diciembre de 2026. Destino de esta skill: FinisTerrae III. No extrapoles el acceso a Qmio, a la nube ni a servicios de otros centros.

## Qué vía elegir

- **Desde una red institucional autorizada**, conecta por OpenSSH a `ft3.cesga.es`, puerto 22, con el usuario corto del CESGA. No utilices el correo completo.
- **Desde casa o una red externa**, la guía pide conectarse primero a la VPN Check Point del CESGA en `secure.cesga.es`. La VPN institucional de una universidad no garantiza acceso a FT3. El portal sigue disponible sin VPN.
- **Desde el navegador**, la sesión de [Portal de usuarios](https://portalusuarios.cesga.es/) permite consultas y el acceso complementario a una terminal. No proporciona de por sí una sesión en la shell local de Claude.
- **Claude Code local** debe compartir el entorno de la terminal que abre el canal. Para WSL usa la misma distribución en ambas terminales. Una sesión Claude alojada en la nube no ve los sockets del ordenador.

## Portal sin VPN

En pantalla estrecha despliega el menú. El usuario inicia sesión y completa la verificación en el navegador. Accesos comprobados en el menú en español:

| Necesidad | Ruta |
|---|---|
| Disponibilidad y avisos | [Información → Estado actual](https://portalusuarios.cesga.es/info/status) |
| Uso y límites de disco por sistema de archivos | [Información → Cuota](https://portalusuarios.cesga.es/quota) → ft3.cesga.es → Mostrar |
| Trabajos propios | [Trabajos → En cola](https://portalusuarios.cesga.es/jobs/qstat) o [Finalizados](https://portalusuarios.cesga.es/jobs/finished) |
| Consumo | [Información → Mi consumo](https://portalusuarios.cesga.es/info/mi_consumo) |
| Terminal interactiva | [Herramientas → Terminal SSH](https://portalusuarios.cesga.es/tools/web_ssh) → Finis Terrae III |
| Escritorio Linux | [Herramientas → Visual. Remota FT-III](https://portalusuarios.cesga.es/tools/remote_vis) |

El portal puede mostrar datos en caché. Comprueba su hora de actualización. «Info colas» describe el sistema y no sustituye a `batchlim`. Genera el enlace a Gate One desde el portal cada vez. Si solicita otra autenticación, el usuario la completa. No automatices la verificación ni deduzcas que ya hay un prompt. Cierra la shell con `exit` cuando el usuario termine. Gate One puede reanudar sesiones.

## VPN en Linux, macOS y Windows

Consulta la [guía de conexión y huellas de FT3](https://cesga-docs.gitlab.io/ft3-user-guide/how_to_connect.html) antes de proponer cambios de sistema. En Linux reciente el CESGA documenta también snx-rs con el perfil `vpn_UP_UsuariosHPC` y servidor `secure.cesga.es`. En macOS y Windows sigue la sección de Check Point de la versión correspondiente. Mantén la validación del certificado. Utiliza el diálogo interactivo del cliente. Base64 no protege una contraseña. No escribas secretos en archivos, en comandos ni en la conversación. La guía advierte de renovaciones de VPN a las 24 horas. Si el cliente no está disponible, utiliza el portal o solicita asistencia al centro.

## VPN en Podman

En Linux x86_64 usa el lanzador `~/.local/bin/cesga` instalado por el repositorio. Con el usuario local, nunca con sudo:

1. `cesga doctor` detecta herramientas, TUN y acceso a Podman. `cesga construir` descarga dependencias, verifica la suma de snx-rs y realiza la prueba sin red. `cesga verificar` repite solo esa prueba. Si una terminal integrada está restringida y falla newuidmap, prueba en una terminal normal del equipo. No desactives protecciones.
2. En la terminal A el titular inicia `cesga vpn` e introduce personalmente usuario y contraseña. snx-rs se ejecuta en primer plano con IPsec y transporte UDP. Si la red bloquea UDP, tras cerrar el intento anterior se puede probar `cesga vpn --tcpt`. No uses un segundo intento para errores de credenciales o certificado.
3. En B, `cesga ruta` verifica la ruta interna. `cesga abrir` la comprueba también antes de solicitar el usuario. OpenSSH se ejecuta en el equipo y conecta por el contenedor. No se monta ninguna carpeta local. La sesión de SSH es independiente de la de VPN.
4. Si el usuario está en una red autorizada o la VPN ya funciona en el propio sistema, omite A y usa `cesga abrir --directo` en B.
5. Con el prompt de FT3 en B, usa la skill o una tercera terminal local para las consultas. Para terminar, en B escribe `exit` y en A pulsa Ctrl+C. Ctrl+C desconecta el contenedor, no los trabajos Slurm aceptados.

## Sesión local

Comando equivalente a `cesga abrir` desde la segunda terminal local con la instalación personal:

```bash
python3 ~/.claude/skills/cesga/scripts/ft3.py abrir
```

El usuario introduce su identificador en esa terminal. Antes de aceptar una clave nueva, contrasta algoritmo y huella SHA256 con la guía oficial enlazada arriba. Detente ante discrepancias. No borres entradas de known_hosts ni desactives la comprobación. El programa muestra las huellas publicadas en la fecha de revisión. Si cambian, verifica la rotación con el centro.

El ayudante usa OpenSSH con destino fijo y `-F /dev/null`, sin aplicar alias, saltos ni opciones personales de conexión. En modo contenedor, ProxyCommand usa podman exec para la conexión TCP a FT3. Respeta las claves de host conocidas. No crea claves de usuario ni configura la VPN. No reenvía agente SSH ni X11. El usuario puede usar normalmente la shell FT3 abierta. Las consultas usan el entorno que proporciona FT3 a cada canal SSH independiente. No heredan el directorio ni los módulos de la terminal interactiva. Evita anidar `bash -lc`, ya que en FT3 puede sacar Slurm del PATH.

La ruta de control es `~/.ssh/cesga-claude/ft3`, dentro de una carpeta privada. La sesión multiplexada tiene los permisos reales del titular y no está aislada de otros procesos del mismo usuario. La lista cerrada de consultas limita el ayudante, no las capacidades de OpenSSH. Usa un equipo de confianza, trabaja con una cuenta a la vez y cierra con `exit` en la terminal original al finalizar las consultas. `cerrar` interrumpe los canales de esa sesión, incluidas transferencias activas. No dejes la conexión abierta sin necesidad.

## Diagnóstico por síntoma

| Síntoma | Respuesta |
|---|---|
| `Read-only file system` después de la autenticación | Con snx-rs 6.9.0, actualiza el lanzador y ejecuta `cesga verificar`. La prueba local debe confirmar TUN y los cuatro parámetros IPv4 de cesga0. No uses `--privileged` ni compartas la red del anfitrión. |
| Aviso de D-Bus seguido de `Tunnel connected` | El contenedor no incluye el bus de sistema del anfitrión. Comprueba `cesga ruta` si se solicita verificar la conexión. La ruta por cesga0 y la autenticación SSH son comprobaciones distintas. |
| El portal funciona pero SSH agota el tiempo | Verifica red autorizada, VPN, DNS y avisos de mantenimiento. Si la red del agente está aislada, usa el portal. |
| Permission denied | Verifica usuario corto y que la cuenta tenga FT3. Para evitar bloqueos, no pruebes credenciales en bucle. |
| El socket no existe o no responde | Comprueba en qué terminal, usuario, equipo y distribución se abrió la sesión. No borres sockets ni reemplaces archivos automáticamente. |
| Error al reutilizar la conexión | Si el entorno restringe sockets Unix, usa la terminal del usuario o la ruta web. No abras una nueva conexión de fondo. |
| Falta batchlim, myquota o module | Prueba la consulta en la shell interactiva de FT3. Verifica el host y los perfiles cargados. |
| Windows muestra «Corrupted MAC on input» | Consulta la [FAQ oficial](https://cesga-docs.gitlab.io/ft3-user-guide/FAQ.html) solo para ese error. |

Para problemas de alta o permisos consulta [servicios y acceso](https://www.cesga.es/que-hacemos/computacion/) o Soporte del portal. Aplica la [política del CESGA](https://www.cesga.es/comunidad/solicitud-de-servicios/politica-general-uso-computacion/). La cuenta es personal y el uso se limita a la finalidad autorizada. No incluyas datos personales en supercomputación salvo autorización específica del centro. No envíes datos de investigación a servicios de IA externos sin comprobar que el proyecto lo permite.
