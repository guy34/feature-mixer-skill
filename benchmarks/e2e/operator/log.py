"""log.py decision|run "cells|..." - insert a row at the end of the right table in mixer/mixer-log.md."""
import sys
kind, cells = sys.argv[1], sys.argv[2].split("|")
p = "mixer/mixer-log.md"
lines = open(p).read().split("\n")
head = "## Decisions and approvals" if kind == "decision" else "## Integration log"
i = lines.index(head)
j = i + 1
while j < len(lines) and not lines[j].startswith("| ---"):
    j += 1
j += 1
while j < len(lines) and lines[j].startswith("|"):
    j += 1
lines.insert(j, "| " + " | ".join(c.strip() for c in cells) + " |")
open(p, "w").write("\n".join(lines))
