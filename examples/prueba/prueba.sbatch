#!/bin/bash
#SBATCH --job-name=cesga-comprobacion
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:02:00
#SBATCH --output=prueba-%j.out

set -euo pipefail
python3 experimento.py
