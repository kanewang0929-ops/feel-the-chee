#!/usr/bin/env sh
set -eu
mkdir -p phase7-preview/assets phase7-preview/data
cp phase7.html phase7-preview/index.html
cp assets/phase7.css assets/phase7.js assets/phase7-mixed.js phase7-preview/assets/
cp data/quantum-v3-report.json data/quantum-v3-experiment-memory.json \
   data/quantum-v3-mixed-comparison.json data/quantum-v3-mixed-memory.json phase7-preview/data/
