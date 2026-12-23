# Slurm, aprendizaje por refuerzo y almacenamiento en FT3

## Antes de dimensionar un entrenamiento

1. Comprueba `batchlim`, `myquota` y la cola propia. Distingue restricciones de usuario y grupo, número simultáneo de GPU, trabajos simultáneos, envíos y tiempo. Si no consta el acceso a GPU, déjalo pendiente de verificar. No prometas disponibilidad, gratuidad ni tiempos de espera. El centro contabiliza núcleos reservados por tiempo transcurrido.
2. Para RL con simuladores CPU y redes pequeñas, mide pasos por segundo en una prueba corta. Reserva una GPU si el cálculo lo justifica. Para comparar semillas o configuraciones independientes, considera un [array de trabajos](https://cesga-docs.gitlab.io/ft3-user-guide/batch_job_array.html). Por ejemplo, `--array=0-4%2` son cinco ejecuciones y hasta dos a la vez. Aísla las salidas por índice y registra semilla, código, dependencias, métricas y parámetros.
3. Comprueba el entorno con `module spider pytorch` y `module spider cuda`. Si el portal anuncia el árbol `cesga/2025`, se puede examinar con `module load cesga/2025` y después `module spider pytorch` en la misma shell. Selecciona solo versiones comprobadas y compatibles. No supongas que los nodos de cálculo tienen salida a Internet o que los paquetes de la RTX local son portables.
4. Adapta el tiempo a la prueba. El planificador asigna partición y calidad de servicio según recursos. Evita forzar ambas sin motivo. Enviar incluso una prueba solicita recursos.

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

Con autorización de envío, sitúa el script revisado en una carpeta de trabajo remota con cuota suficiente. Desde esa carpeta, `sbatch --parsable prueba.sbatch` devuelve un identificador si Slurm acepta la solicitud. Comprueba el ID con `squeue -j ID` y, al terminar, `sacct -j ID --format=JobID,State,Elapsed,ExitCode,MaxRSS`. Un ID solo acredita la recepción. Si se corta la conexión antes de verlo, consulta la cola y la contabilidad antes de valorar reenviar. Una vez aceptado, el trabajo por lotes puede seguir con el PC apagado si todos los recursos necesarios están en el centro. No lances Python intensivo en el nodo de entrada.

## Transferencias pequeñas

El lanzador personal `~/.local/bin/cesga` usa la sesión de FT3 existente en este equipo. Funciona igual en el portátil y en el sobremesa. Ejemplo desde una terminal local:

```bash
cesga subir ./paquete ensayo01
cesga subir ./paquete ensayo01 --aplicar
cesga bajar ensayo01 ./resultados-ensayo01
cesga bajar ensayo01 ./resultados-ensayo01 --aplicar
```

La primera orden de cada pareja solo simula, pero necesita conexión y envía a rsync los metadatos de los archivos que se van a comparar. La segunda copia a una carpeta nueva. El directorio remoto es `$LUSTRE/cesga-ensayo01`. Bajar incluye el código y los resultados de esa carpeta. Se excluyen archivos ocultos, enlaces, entornos locales y ciertos nombres de claves. No es un detector de secretos. Si falla una copia, revisa posibles archivos parciales y elige otro destino. No mezcles ejecuciones entre máquinas. Para grandes volúmenes usa los DTN de la guía de datos en una conexión separada.

## Datos

- `$HOME` para código y configuración. `$STORE` para resultados. `$LUSTRE` para E/S intensa y checkpoints. Usa la salida real de `myquota` para espacio y archivos. Planifica por debajo de la cuota ordinaria, aunque el tope duro sea superior.
- `$LOCAL_SCRATCH` y `$LUSTRE_SCRATCH` son temporales. Antes de terminar, guarda fuera de ellos lo necesario para reanudar. Ni STORE ni LUSTRE sustituyen una copia independiente. Conserva los resultados autorizados en el NAS del proyecto si procede.
- Para SCP, SFTP o rsync usa `ft3.cesga.es` para archivos pequeños y `dtn.srv.cesga.es` para grandes volúmenes. Comprueba por separado la identidad del DTN. El canal del ayudante es solo para FT3. Verifica rutas remotas reales y sentido de la copia. No expandas localmente variables del clúster. Para rsync empieza con `--dry-run --itemize-changes`, limita los archivos al proyecto, excluye secretos y evita `--delete`. Verifica tamaño e integridad antes de darla por terminada.

Fuentes del CESGA: [límites](https://cesga-docs.gitlab.io/ft3-user-guide/batch_partitions.html), [calidad de servicio](https://cesga-docs.gitlab.io/ft3-user-guide/batch_qos.html), [almacenamiento](https://cesga-docs.gitlab.io/ft3-user-guide/storage.html), [temporales](https://cesga-docs.gitlab.io/ft3-user-guide/scratch_dirs.html) y [transferencia](https://cesga-docs.gitlab.io/ft3-user-guide/data_transfer.html).
