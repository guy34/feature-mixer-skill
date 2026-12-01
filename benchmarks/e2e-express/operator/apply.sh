#!/bin/bash
# apply.sh ID: validate, show scope, grant apply-patch for exactly that scope, apply
S=/home/claude/work/feature-mixer/scripts; P="python3 $S/patches.py"; id=$1
$P build --mixer mixer/ --id $id | tail -1
$P validate --mixer mixer/ --id $id | tail -1
CMD=$($P scope --mixer mixer/ --id $id | grep -o "\-\-command-json '[^']*'" | sed "s/--command-json '//; s/'$//")
python3 $S/approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json "$CMD" --granted-by "e2e operator (stands in for the user)" --user-confirmed --uses 1 | tail -1
AID=$(python3 -c "import json;print([a['id'] for a in json.load(open('mixer/project.json'))['approvals'] if a['action']=='apply-patch'][-1])")
$P apply --mixer mixer/ --id $id --approval $AID | cut -c1-140
