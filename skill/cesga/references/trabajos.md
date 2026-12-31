# Slurm, aprendizaje por refuerzo y almacenamiento en FT3

## Antes de dimensionar un entrenamiento

1. Para una consulta al centro, comprueba `batchlim`, `myquota` y la cola propia. Para una revisión local, usa solo la información disponible. Distingue restricciones de usuario y grupo, número simultáneo de GPU, trabajos simultáneos, envíos y tiempo. Si no consta el acceso a GPU, déjalo pendiente de verificar. No prometas disponibilidad, gratuidad ni tiempos de espera. El centro contabiliza núcleos reservados por tiempo transcurrido, también los que quedan inutilizables por la memoria pedida.
2. Para RL con simuladores CPU y redes pequeñas, mide pasos por segundo en una prueba corta. Reserva una GPU si el cálculo lo justifica. Para comparar semillas o configuraciones independientes, considera un [array de trabajos](https://cesga-docs.gitlab.io/ft3-user-guide/batch_job_array.html). Por ejemplo, `--array=0-4%2` son cinco ejecuciones y hasta dos a la vez. Aísla las salidas por índice y registra semilla, código, dependencias, métricas y parámetros.
3. FT3 puede cargar `cesga/2020` al abrir un canal SSH. Para examinar el árbol más reciente observado, ejecuta `module load cesga/2025 && module -t avail 2>&1 | grep -Ei '^(pytorch|cuda)/'` en una misma shell remota. El 23 de diciembre de 2026 se listaban `pytorch/2.9.0-just-whl` y `cuda/12.9.1`. Verifica las versiones antes de usarlas. Un módulo de ruedas Python disponible no garantiza que PyTorch se pueda importar. El script de un trabajo debe cargar su propio entorno.
4. Adapta el tiempo a la prueba. El planificador asigna partición y calidad de servicio según recursos. Evita forzar ambas sin motivo. Una ejecución real consume recursos aunque dure poco.

## Que un trabajo no pierda horas

- **Prueba una tarea del envío real.** En un caso real, una prueba corta salió bien, después cambió el código y se lanzaron cuatro tareas de 32 núcleos a la vez. Ninguna escribió resultados y se perdieron 6,4 horas de núcleo. Con una sola tarea habrían sido 1,6. Usa `cesga lanzar ID --array 0 --tope HORAS`.
- **Escribe cada resultado en cuanto exista.** En Python usa `flush=True`, `f.flush()` o `python3 -u`. Si no, la salida puede quedarse en memoria y el trabajo parece parado.
- **Haz que se pueda reanudar.** Guarda un resultado por unidad de trabajo y, al empezar, salta los que ya existan.
- **Usa el disco local para muchos archivos pequeños.** Dentro de un trabajo, FT3 define `$TMPDIR` en `/scratch`. Copia allí el código, sobre todo si compila o guarda caché como numba, y escribe allí los temporales. Copia los resultados a LUSTRE cada cierto tiempo y al terminar, porque ese disco es temporal. `cesga trabajo` no ve lo que aún no se haya copiado.
- **Compara dentro de la misma máquina.** Los cálculos en coma flotante pueden variar un poco entre procesadores, más con opciones como `fastmath`. Si mezclas FT3 y otro equipo en una comparación, repite algunos casos en los dos y dilo.
- **Limpia al acabar.** Un entorno de Python con numpy, scipy y numba ocupó unos 10.500 archivos y 491 MB. Propón borrarlo cuando ya no haga falta. No lo borres sin permiso.

Dos medidas que engañan:

- `nproc` devuelve 1 si `OMP_NUM_THREADS=1`, aunque el trabajo tenga más núcleos. Mira `$SLURM_CPUS_PER_TASK`, que existe si el script fija `--cpus-per-task`.
- FT3 mide la memoria cada 30 segundos. En un trabajo de 25 segundos el informe indicó 308 KB. No recortes `--mem` a partir de una prueba tan corta.

## Python reciente

`python/3.10.8` carga con `cesga/2022` y no con `cesga/2025` (comprobado el 31 de diciembre de 2026). `module spider python/3.10.8` indica qué árbol necesita cada versión.

Para Python 3.12, esta receta funcionó ese día. Descarga e instala dentro de la carpeta del trabajo, sin tocar el resto de la cuenta. Necesita permiso del usuario para instalar. Ejecútala una vez en el nodo de entrada, que tiene acceso a PyPI, desde `$LUSTRE/cesga-ID` y con un `requisitos.txt` con versiones fijas.

```bash
set -euo pipefail
module load cesga/2022 python/3.10.8
export UV_CACHE_DIR="$PWD/uvcache" UV_PYTHON_INSTALL_DIR="$PWD/py" PIP_CACHE_DIR="$PWD/uvcache/pip" UV_LINK_MODE=copy
python3 -m venv arranque
arranque/bin/pip -q install uv
arranque/bin/uv venv -q --python 3.12 entorno
arranque/bin/uv pip install -q --python entorno/bin/python -r requisitos.txt
rm -rf "$PWD/uvcache"
```

En el script del trabajo, evita que se mezcle con el Python de los módulos:

```bash
module purge >/dev/null 2>&1 || true
unset PYTHONPATH PYTHONHOME LD_LIBRARY_PATH
export PATH="$SLURM_SUBMIT_DIR/entorno/bin:$PATH"
```

## Validación sin reservar GPU

Para una revisión sin conexión, usa `bash -n prueba.sbatch` y revisa las directivas por separado. Bash trata las líneas `#SBATCH` como comentarios.

Si el usuario solicita validar la planificación en FT3, este ejemplo se comprobó en Slurm 21.08.2. Se ejecuta en la terminal remota, sin subir archivos.

```bash
/usr/bin/sbatch --test-only --nodes=1 --ntasks=1 --cpus-per-task=32 --mem=64G --gres=gpu:a100:1 --time=06:00:00 --wrap=true
```

[Slurm documenta que `--test-only` no envía el trabajo](https://slurm.schedmd.com/sbatch.html#OPT_test-only). Puede mostrar un número, un nodo y una hora estimada. No acreditan una reserva, una ejecución ni un máximo de GPU simultáneas. Si falla la simulación, detente y explica el motivo. Nunca retires `--test-only` como alternativa.

## Plantilla de prueba de GPU

El ejemplo consulta la GPU en un nodo asignado. No entrena ni instala paquetes. Guardarlo localmente no lo envía. La guía de los nodos estándar con dos A100 exige 32 núcleos por GPU. Para otros nodos o cantidades verifica las [reglas de GPU](https://cesga-docs.gitlab.io/ft3-user-guide/gpu_nodes.html) y los [ejemplos de FT3](https://cesga-docs.gitlab.io/ft3-user-guide/batch_examples.html).

```bash
#!/bin/bash
#SBATCH --job-name=ft3-prueba
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --gres=gpu:a100:1
#SBATCH --mem=64G
#SBATCH --time=00:05:00
#SBATCH --output=ft3-prueba-%j.out

set -euo pipefail
nvidia-smi --query-gpu=name,memory.total --format=csv
```

Con autorización de envío, sube la carpeta con el script revisado y usa `cesga lanzar ID --tope HORAS`, primero sin `--aplicar`. Para este ejemplo el gasto máximo es de 2,67 horas de núcleo. `cesga trabajo ID` muestra después el estado, el uso y el final del registro. Un número de trabajo solo acredita la recepción. Si se corta la conexión antes de verlo, consulta la cola y la contabilidad antes de valorar reenviar. Una vez aceptado, el trabajo por lotes puede seguir con el PC apagado si todos los recursos necesarios están en el centro. No lances Python intensivo en el nodo de entrada.

## Transferencias pequeñas

El lanzador personal `~/.local/bin/cesga` usa la sesión de FT3 existente en este equipo. Funciona igual en el portátil y en el sobremesa. Ejemplo desde una terminal local:

```bash
cesga subir ./paquete ensayo01
cesga subir ./paquete ensayo01 --aplicar
cesga bajar ensayo01 ./resultados-ensayo01
cesga bajar ensayo01 ./resultados-ensayo01 --aplicar
```

La primera orden de cada pareja solo simula, pero necesita conexión y envía a rsync los metadatos de los archivos que se van a comparar. La segunda copia a una carpeta nueva. El directorio remoto es `$LUSTRE/cesga-ensayo01`. Bajar incluye el código y los resultados de esa carpeta, y también un entorno de Python instalado en ella. Para traer solo los resultados añade `--solo resultados`. Esa descarga se puede repetir sobre el mismo destino. Se excluyen archivos ocultos, enlaces, entornos locales y ciertos nombres de claves. No es un detector de secretos. Si falla una copia, revisa posibles archivos parciales y elige otro destino. No mezcles ejecuciones entre máquinas. Para grandes volúmenes usa los DTN de la guía de datos en una conexión separada.

## Datos

- `$HOME` para código y configuración. `$STORE` para resultados. `$LUSTRE` para E/S intensa y checkpoints. Usa la salida real de `myquota` para espacio y archivos. Planifica por debajo de la cuota ordinaria, aunque el tope duro sea superior.
- `$LOCAL_SCRATCH` y `$LUSTRE_SCRATCH` son temporales. Antes de terminar, guarda fuera de ellos lo necesario para reanudar. Ni STORE ni LUSTRE sustituyen una copia independiente. Conserva los resultados autorizados en el NAS del proyecto si procede.
- Para SCP, SFTP o rsync usa `ft3.cesga.es` para archivos pequeños y `dtn.srv.cesga.es` para grandes volúmenes. Comprueba por separado la identidad del DTN. El canal del ayudante es solo para FT3. Verifica rutas remotas reales y sentido de la copia. No expandas localmente variables del clúster. Para rsync empieza con `--dry-run --itemize-changes`, limita los archivos al proyecto, excluye secretos y evita `--delete`. Verifica tamaño e integridad antes de darla por terminada.

Fuentes del CESGA: [límites](https://cesga-docs.gitlab.io/ft3-user-guide/batch_partitions.html), [calidad de servicio](https://cesga-docs.gitlab.io/ft3-user-guide/batch_qos.html), [almacenamiento](https://cesga-docs.gitlab.io/ft3-user-guide/storage.html), [temporales](https://cesga-docs.gitlab.io/ft3-user-guide/scratch_dirs.html) y [transferencia](https://cesga-docs.gitlab.io/ft3-user-guide/data_transfer.html).
