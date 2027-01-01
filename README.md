# connect-to-cesga

Accede a **FinisTerrae III** desde un portátil y un sobremesa con Ubuntu o Debian x86-64. La VPN se ejecuta en Podman sin sudo. OpenSSH, rsync y Claude Code se quedan en tu equipo. Puedes trabajar desde la terminal aunque no tengas Claude instalado.

```text
Claude Code /cesga ─┐
Terminal cesga ─────┼─ OpenSSH local ── Podman (cesga0 → VPN) ── FT3
rsync local ────────┘
```

El contenedor no necesita tus carpetas ni tus claves SSH. La imagen se construye en cada equipo. GitHub solo guarda la herramienta y el ejemplo. Los experimentos se transfieren directamente al CESGA.

## Instalación en cada equipo

Necesitas una cuenta activa con acceso a FT3. Para descargar el repositorio no hace falta una cuenta de GitHub.

```bash
sudo apt update
sudo apt install git python3 podman uidmap slirp4netns fuse-overlayfs openssh-client rsync
git clone https://github.com/Pablomg02/connect-to-cesga.git
cd connect-to-cesga
./cesga instalar
./cesga doctor
./cesga construir
```

Solo la instalación de paquetes usa sudo. Recomendado Linux x86-64 con Python 3.9 o posterior y Podman 4 o 5. Si tu usuario no tiene rangos de UID y GID subordinados, pide al administrador que configure Podman rootless para tu cuenta.

El instalador coloca una copia de la skill en `~/.claude/skills/cesga` y un enlace al cliente en `~/.local/bin/cesga`. Si ya tenías una versión distinta, usa `./cesga instalar --actualizar`. Conserva la versión anterior en `~/.local/state/connect-to-cesga/`. Si tu terminal no encuentra `cesga`, escribe `~/.local/bin/cesga` o usa `./cesga` desde el repositorio.

`cesga construir` descarga la imagen base y el cliente, comprueba el SHA-256 de snx-rs y realiza una prueba de TUN dentro de un contenedor sin red. Para repetir solo esa prueba, ejecuta `cesga verificar`. Ninguna de las dos órdenes requiere credenciales del CESGA. El éxito de esta prueba todavía no acredita una conexión al centro.

## Dónde funciona

La conexión completa, con VPN y sesión SSH en FT3, solo se ha probado en **Ubuntu 26.04 x86-64**. Las demás filas indican hasta dónde llegan las pruebas.

| Sistema | Estado | Qué se ha comprobado |
|---|---|---|
| Ubuntu 26.04 x86-64 (Podman 5.7) | Probado | Uso real con el CESGA y pruebas automáticas |
| Ubuntu 24.04 x86-64 (Podman 4.9) | Debería funcionar | Pruebas automáticas, sin conectar al CESGA |
| Debian 12 y 13, Fedora 44, x86-64 (Podman 4.3, 5.4 y 5.8) | Debería funcionar | Pruebas automáticas dentro de un contenedor, sin conectar al CESGA |
| WSL2 con una de esas distribuciones | Sin probar | Nada. Requiere Podman rootless y `/dev/net/tun` |
| Linux ARM64 y macOS | Sin la VPN de esta herramienta | Pruebas locales sin conexión. `cesga abrir --directo` necesita una red autorizada o la VPN del sistema |
| Ubuntu 22.04 | La VPN no funciona | Su Podman 3.4 no puede construir la imagen |
| Podman 6, incluido en Fedora 45 | La VPN no funciona | Podman 6 retiró `slirp4netns`, que usa `cesga vpn` |
| Windows sin WSL | No funciona | Usa el [portal web](https://portalusuarios.cesga.es/tools/web_ssh) |

Las [pruebas automáticas](https://github.com/Pablomg02/connect-to-cesga/actions/workflows/pruebas.yml) instalan la herramienta, construyen la imagen, comprueban TUN y la salida a Internet, y arrancan `cesga vpn` hasta que pide el usuario. No inician sesión ni contactan con el CESGA. En ARM64 y macOS solo ejecutan las pruebas locales.

## Conectarte desde casa

**Terminal A · VPN**. Ejecuta lo siguiente y mantén la terminal abierta.

```bash
cesga vpn
```

Introduce el usuario corto del CESGA. Responde a la solicitud de contraseña del cliente VPN en esa terminal. Espera a que se establezca el túnel. Evita pegar contraseñas en Claude, en scripts o en la línea de comandos.

**Terminal B · sesión SSH**. Con la VPN activa, abre otra terminal del mismo usuario.

```bash
cesga ruta
cesga abrir
```

La primera orden comprueba la ruta hacia FT3 y la segunda repite la comprobación antes de conectar. Escribe tu usuario corto otra vez. Si OpenSSH muestra una clave de host nueva, contrasta su huella SHA256 con la [guía del CESGA](https://cesga-docs.gitlab.io/ft3-user-guide/how_to_connect.html) antes de aceptar. Si difiere, cancela. Deja abierto el prompt remoto de FT3.

**Terminal C · equipo local**. Comprueba tus límites y consulta trabajos.

```bash
cesga comprobar
cesga resumen
```

Si estás en una red institucional autorizada o ya usas la VPN del sistema, puedes omitir A y ejecutar `cesga abrir --directo` en B. No hay cambio automático a la ruta directa ante un fallo de la VPN. También puedes usar el [portal web](https://portalusuarios.cesga.es/tools/web_ssh) sin VPN local. Una sesión web no abre el canal de este cliente.

**Para salir**, termina primero las transferencias, escribe `exit` en B y pulsa Ctrl+C en A. El contenedor se elimina al salir. Los trabajos ya aceptados por Slurm son independientes de ambas sesiones. Para trabajar desde el otro equipo inicia una sesión allí. Evita dejar la VPN abierta en ambos al cambiar de equipo.

## Primer experimento de principio a fin

El ejemplo calcula una estimación de π con una semilla fija. Solo necesita Python 3. Reserva un núcleo, 1 GB de RAM y hasta dos minutos **únicamente si decides enviar el trabajo**. Revisa antes el proyecto autorizado y tus límites.

**En el portátil, terminal C**, desde la carpeta del repositorio:

```bash
cesga limites
cesga cuota
cesga subir ./examples/prueba piloto01
```

La última orden simula la subida y muestra los archivos. Si todo es correcto, repítela con `--aplicar`.

```bash
cesga subir ./examples/prueba piloto01 --aplicar
```

**En la misma terminal C**, calcula cuánto gastaría como máximo. El tope son las horas de núcleo que autorizas.

```bash
cesga lanzar piloto01 --tope 0.1
```

Esta orden muestra las directivas del script y simula el envío, sin reservar nada. El ejemplo gasta como máximo 0,03 horas de núcleo. Envíalo solo si quieres usar cuota:

```bash
cesga lanzar piloto01 --tope 0.1 --aplicar
```

**En un equipo conectado, terminal C**, consulta el estado y, al terminar, recupera los archivos. Puede ser el sobremesa aunque el trabajo se haya enviado desde el portátil.

```bash
cesga trabajo piloto01
cesga bajar piloto01 ./resultados-piloto01
cesga bajar piloto01 ./resultados-piloto01 --aplicar
```

Comprueba que el estado es `COMPLETED` y revisa `prueba-NÚMERO.out` y `resultado-NÚMERO.json` antes de considerar que la prueba salió bien. No ejecutes simulaciones en el nodo de acceso.

### Lanzar con un tope

- `cesga lanzar ID [SCRIPT] --tope HORAS` multiplica los núcleos reservados por las tareas del array y por el tiempo de `--time`. Si el resultado supera el tope, no envía nada, tampoco con `--aplicar`. El tope se aplica a cada envío, no a la suma de todos.
- La memoria también cuenta. Según la [política del CESGA](https://www.cesga.es/comunidad/solicitud-de-servicios/politica-general-uso-computacion/), si un trabajo pide 1 núcleo y toda la memoria de un nodo, se contabilizan todos los núcleos de ese nodo. En los nodos normales hay algo menos de 4 GB por núcleo. El cálculo reparte la memoria en proporción y toma el tipo de nodo más desfavorable, así que es una estimación por arriba y no la factura del centro. Con `--mem` en varios nodos puede pasarse bastante. Ahí conviene `--mem-per-cpu`.
- El script tiene que estar en la raíz de la carpeta y fijar `#SBATCH --time` y `--mem` o `--mem-per-cpu`. No se admiten `--mem-per-gpu`, `--exclusive`, `--wait`, rangos de nodos ni trabajos heterogéneos. El trabajo no se vuelve a encolar solo si falla un nodo, para que no gaste dos veces.
- Si el script es un array, `--array 0` lanza solo esa tarea. Sirve para comprobar que escribe resultados antes de gastar en las demás, que se lanzan después con `--array 1-9 --repetir`. Solo admite tareas que ya estén en el script, y el gasto se calcula con las elegidas.
- Una carpeta que ya lanzó un trabajo no lanza otro sin `--repetir`. Si se corta la conexión durante el envío, la carpeta queda bloqueada hasta que compruebes con `cesga cola` si el trabajo existe.
- El tope no controla lo que haga el propio script, por ejemplo si llama a `sbatch`. Léelo antes de autorizarlo.

### Transferir tus propios experimentos

- Prepara una carpeta que contenga solo lo que vayas a enviar. Usa un ID distinto para cada ejecución, por ejemplo `portatil-ppo-01` o `torre-ppo-02`. El cliente usa `$LUSTRE/cesga-ID` y exige destinos nuevos en ambos sentidos.
- Sin `--aplicar`, rsync compara metadatos y nombres sin copiar contenido. En ambos sentidos se omiten enlaces simbólicos, archivos ocultos, entornos locales y ciertos nombres de claves. Revisa la lista igualmente. La herramienta no identifica secretos por su contenido.
- La descarga incluye código y resultados. Para traer solo una subcarpeta usa `cesga bajar ID CARPETA --solo resultados`. Puedes repetirla con el mismo destino. Trae lo nuevo y lo que haya cambiado en FT3, y respeta los archivos que hayas modificado después en tu equipo. Si una copia se interrumpe, revisa el directorio parcial y elige otro destino. No hay borrado automático ni sincronización continua.
- Para grandes volúmenes usa los [nodos de transferencia del CESGA](https://cesga-docs.gitlab.io/ft3-user-guide/data_transfer.html) por separado. El contenedor de esta versión dirige el proxy exclusivamente a FT3 en el puerto 22. Conserva otra copia de los resultados importantes. Lustre no tiene backup.

## Usarlo en Claude Code

Abre una sesión local de Claude Code después de instalar. Prueba alguna de estas peticiones.

```text
/cesga Comprueba la conexión y resume mis límites de GPU y disco.
/cesga Consulta los trabajos que esperan en la cola y explica el motivo.
/cesga Prepara un entrenamiento con cinco semillas y dos ejecuciones simultáneas sin enviarlo.
/cesga Dime cuánto gastaría como máximo lanzar la carpeta ppo-01.
```

El ayudante solo lanza trabajos con `--aplicar` y un tope de horas, y Claude tiene instrucciones de pedirte ambos antes. No incluye una orden para cancelar. El socket privado de OpenSSH permite a los procesos de tu usuario local reutilizar una sesión con tus permisos reales. No es un control de permisos para otras herramientas. Cierra la sesión al terminar y evita que Claude reciba información del proyecto que no puedas compartir con terceros.

## Normas y cómo citar al CESGA

Al usar tu cuenta aceptas las [condiciones del CESGA](https://www.cesga.es/comunidad/solicitud-de-servicios/politica-general-uso-computacion/). Léelas enteras. Estas son las que más afectan al trabajo diario:

- **Usa los recursos solo para lo que te autorizaron.** Si dudas de que un proyecto esté cubierto, pregunta antes al responsable de tu cuenta.
- **No subas datos personales.** Tienen que estar anonimizados.
- **No compartas la cuenta.** Respondes de todo lo que se haga con ella, también de lo que haga Claude.
- **Cita al CESGA en lo que publiques con sus recursos.** Hace falta una descripción breve de los recursos usados y el agradecimiento, que tiene un [texto oficial en español, gallego e inglés](https://cesga-docs.gitlab.io/ft3-user-guide/publicity.html). Puedes adaptarlo si mantienes los datos mínimos, incluidos los códigos de financiación.

Incumplirlas puede suponer la suspensión del servicio. El [resumen completo](skill/cesga/references/normas.md) explica también de dónde sacar los datos para el artículo. Con Claude puedes pedir:

```text
/cesga Prepara el agradecimiento al CESGA y los recursos usados en ppo-01 para mi artículo.
```

## Referencia rápida

| Orden local | Uso |
|---|---|
| `cesga doctor` | Comprobar herramientas, acceso a TUN y Podman rootless |
| `cesga construir` / `cesga verificar` | Construir y probar, o solo probar la imagen |
| `cesga vpn` / `cesga vpn --tcpt` | Conectar por IPsec sobre UDP o probar TCP si UDP está bloqueado |
| `cesga ruta` | Comprobar la ruta del contenedor hacia FT3 |
| `cesga estado` / `cesga comprobar` | Comprobar el socket local o consultar el servidor |
| `cesga limites` / `cesga cuota` | Consultar batchlim o myquota |
| `cesga cola` / `cesga particiones` | Ver trabajos propios o estado global |
| `cesga lanzar ID [SCRIPT] --tope HORAS` | Calcular el gasto máximo y simular. Con `--aplicar`, enviar |
| `cesga lanzar ID --array 0 --tope HORAS` | Lo mismo, solo con esa tarea del array |
| `cesga trabajo ID` | Ver estado, uso, últimos archivos y registro del último trabajo de esa carpeta |
| `cesga consumo` | Sumar tus horas de núcleo de hoy, 7 y 30 días, sin los núcleos bloqueados por la memoria |
| `cesga subir CARPETA ID` / `cesga bajar ID CARPETA` | Simular una copia. Con `--aplicar`, copiar |
| `cesga rutas` / `cesga modulos` | Consultar directorios o versiones de PyTorch y CUDA |
| `cesga limites --portal` | Imprimir el comando para la terminal web sin conexión local |
| `cesga cerrar` | Cerrar el canal SSH compartido, incluidas las transferencias activas |

## Diagnóstico y mantenimiento

- **Read-only file system (os error 30) al configurar la VPN**. Actualiza el cliente con `git pull --ff-only` y `./cesga instalar --actualizar`. Ejecuta `cesga verificar` antes de iniciar otra sesión. Si ya tienes la imagen 6.9.0, este cambio del lanzador no requiere reconstruirla.
- **Permisos de red**. [snx-rs 6.9.0](https://github.com/ancwrd1/snx-rs/blob/v6.9.0/crates/snxcore/src/platform/linux/net.rs#L225-L242) escribe cuatro parámetros IPv4 de la interfaz virtual. Podman monta `/proc/sys` en solo lectura y no acepta excepciones efectivas para esta interfaz por separado. El lanzador usa `--security-opt=unmask=/proc/sys` para ese árbol completo dentro del contenedor rootless con red privada. Conserva las demás restricciones, incluido `no-new-privileges`. No lo uses con la red del anfitrión. La prueba local reproduce las cuatro escrituras y comprueba los valores.
- **Aviso de D-Bus**. La imagen no monta el bus de sistema del equipo. El aviso de monitorización no acredita un fallo del túnel. Comprueba `cesga ruta` desde otro terminal si la VPN sigue en ejecución.
- **newuidmap o uid_map**. Prueba `cesga doctor` en una terminal normal del escritorio. Una aplicación con `NoNewPrivs` puede impedir que se apliquen los rangos de usuario. Comprueba que existen uidmap y las asignaciones de tu usuario en `/etc/subuid` y `/etc/subgid`. No desactives protecciones del sistema.
- **No aparece cesga0**. Comprueba la terminal A. Si falla UDP por restricciones de la red, cierra el intento y prueba `cesga vpn --tcpt`. Ante errores de certificado o contraseña detente y consulta al CESGA.
- **FT3 no sale por cesga0**. El proxy bloquea la conexión si el destino no tiene ruta por el túnel. Revisa DNS y VPN. No añadas `--privileged` ni compartas la red del equipo.
- **No hay sesión reutilizable**. Mantén B abierta y comprueba que las consultas se ejecutan localmente con el mismo usuario. La VPN puede necesitar renovación. No repitas un envío a Slurm sin revisar la cola.
- **Actualizar**. En cada clon ejecuta `git pull --ff-only`, revisa los cambios y ejecuta `./cesga instalar --actualizar` y `cesga construir`. No ejecutes estas órdenes con sudo.
- **Pruebas locales**. Desde la raíz, `python3 -B -m unittest discover -s tests -v` comprueba la instalación, las consultas, la ruta y las copias con rsync local. No requiere credenciales ni un CESGA activo.

La VPN usa [snx-rs v6.9.0](https://github.com/ancwrd1/snx-rs/releases/tag/v6.9.0), cliente compatible con Check Point recomendado en la [guía para Linux](https://cesga-docs.gitlab.io/ft3-user-guide/how_to_connect.html). Esta integración usa una red privada de [Podman](https://docs.podman.io/en/latest/markdown/podman-run.1.html), TUN y transporte en espacio de usuario. Es una adaptación independiente. Consulta la [política del CESGA](https://www.cesga.es/comunidad/solicitud-de-servicios/politica-general-uso-computacion/), la [guía de conexiones](skill/cesga/references/conexion.md) y las [notas de Slurm y datos](skill/cesga/references/trabajos.md).

## Licencia

Este proyecto se distribuye bajo la [licencia MIT](LICENSE).
