#!/usr/bin/env python3
import json, collections, sys
from pathlib import Path

p = Path(sys.argv[1] if len(sys.argv) > 1 else "derived/patches/15.17.1/abilities-ddragon-unresolved.jsonl")
by_token = collections.Counter()
by_champ = collections.Counter()

for line in p.read_text(encoding="utf-8").splitlines():
    row = json.loads(line)
    by_champ[row["champion"]] += 1
    for t in row.get("leftovers", []):
        by_token[t] += 1

print("\nTop leftover tokens:")
for tok, c in by_token.most_common(20):
    print(f"{tok:>30}  x{c}")

print("\nTop affected champions:")
for ch, c in by_champ.most_common(20):
    print(f"{ch:>20}  x{c}")
