"""Prueba de integración CPU con datos sintéticos, sin dependencias externas."""
import json
import os
from pathlib import Path
from random import Random

rng = Random(42)
samples = 10000
hits = sum(rng.random()**2 + rng.random()**2 < 1 for _ in range(samples))
job = os.environ.get("SLURM_JOB_ID", "local")
output = Path(f"resultado-{job}.json")
with output.open("x") as f:
    json.dump({"semilla": 42, "muestras": samples, "pi": 4 * hits / samples}, f)
print(output)
