#!/bin/bash
# recon.sh "A slug" "B slug" ...: every recon analysis, recorded in mixer/repro.json
S=/home/claude/work/feature-mixer/scripts
R="python3 $S/repro.py run --manifest mixer/repro.json --"
ids=()
for s in "$@"; do set -- $s; d=mixer/sources/$1-$2; mkdir -p $d; ids+=("$1=$d/intel.json")
  $R scan_source.py sources/$2 --out $d/security-scan.json
  $R index_repo.py sources/$2 --out $d/index.json
  $R code_intel.py scan sources/$2 --out $d/intel.json --md $d/intel.md --app $1
  $R security_audit.py sources/$2 --intel $d/intel.json --out $d/security-audit.json --md $d/security-audit.md
done
$R code_intel.py compare "${ids[@]}" --out mixer/compat/cross-intel.json --md mixer/compat/cross-intel.md
$R dep_graph.py --mixer mixer/ --out mixer/compat/dep-graph.json --md mixer/compat/dep-graph.md --mermaid mixer/compat/dep-graph.mmd
