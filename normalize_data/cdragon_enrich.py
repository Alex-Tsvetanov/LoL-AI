#!/usr/bin/env python3
import argparse, json, os, re, urllib.request
from pathlib import Path

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
ARITH_RE = re.compile(r"^([A-Za-z0-9_.:]+)\s*([*+\-/])\s*(-?\d+(?:\.\d+)?)$")
NUM = (int, float)

def fmt_num(x):
    if isinstance(x, list):
        return "/".join(fmt_num(v) for v in x)
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        s = f"{x:.6f}".rstrip("0").rstrip(".")
        return s if s else "0"
    return str(x)

def norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", k.lower())

def download_cdragon(champ_id: str, patch: str, outdir: Path) -> Path:
    # CDragon path: /<patch>/plugins/rcp-be-lol-game-data/global/default/v1/champions/<id>.json
    outdir.mkdir(parents=True, exist_ok=True)
    dst = outdir / f"{champ_id}.json"
    if dst.exists():
        return dst
    url = f"https://raw.communitydragon.org/{patch}/plugins/rcp-be-lol-game-data/global/default/v1/champions/{champ_id}.json"
    with urllib.request.urlopen(url) as r, dst.open("wb") as f:
        f.write(r.read())
    return dst

def index_numeric_fields(obj, prefix="", out=None):
    if out is None:
        out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            newp = f"{prefix}.{k}" if prefix else k
            index_numeric_fields(v, newp, out)
    elif isinstance(obj, list):
        # lists: only index if fully numeric
        if all(isinstance(v, NUM) for v in obj) and obj:
            out[norm_key(prefix)] = obj
        else:
            for i, v in enumerate(obj):
                index_numeric_fields(v, f"{prefix}[{i}]", out)
    else:
        if isinstance(obj, NUM):
            out[norm_key(prefix)] = obj
    return out

def apply_op(val, op, rhs):
    def op1(x):
        if isinstance(x, str):
            try: x = float(x)
            except: return x
        if op == "*": return x * rhs
        if op == "/": return x / rhs if rhs != 0 else x
        if op == "+": return x + rhs
        if op == "-": return x - rhs
        return x
    if isinstance(val, list):
        return [op1(v) for v in val]
    return op1(val)

def try_resolve_token(token, idx_map):
    # strip known no-ops early
    if token in ("spellmodifierdescriptionappend",):
        return ""
    if token.startswith("Spell_") or token.startswith("Passive_"):
        return ""

    m = ARITH_RE.match(token)
    if m:
        base_key, op, rhs = m.groups()
        base = idx_map.get(norm_key(base_key))
        if base is None:
            return None
        out = apply_op(base, op, float(rhs))
        return fmt_num(out)

    base = idx_map.get(norm_key(token))
    if base is None:
        return None
    return fmt_num(base)

def resolve_text_with_index(text, idx_map):
    def repl(m):
        tok = m.group(1).strip()
        got = try_resolve_token(tok, idx_map)
        return got if got is not None else m.group(0)
    # a few passes just in case:
    prev = None
    for _ in range(3):
        if text == prev: break
        prev = text
        text = PLACEHOLDER_RE.sub(repl, text)
    return text

def main():
    ap = argparse.ArgumentParser(description="Enrich unresolved DDragon tooltips using CDragon numbers (best-effort).")
    ap.add_argument("--patch", required=True, help="CDragon patch path (e.g., 15.17 or latest)")
    ap.add_argument("--in", dest="infile", default="derived/patches/15.17.1/abilities-ddragon.jsonl")
    ap.add_argument("--unresolved", default="derived/patches/15.17.1/abilities-ddragon-unresolved.jsonl")
    ap.add_argument("--out", default="derived/patches/15.17.1/abilities-resolved-merged.jsonl")
    ap.add_argument("--cache", default="raw_data/cdragon/15.17/v1/champions")
    args = ap.parse_args()

    abilities = [json.loads(x) for x in Path(args.infile).read_text(encoding="utf-8").splitlines()]
    unresolved = [json.loads(x) for x in Path(args.unresolved).read_text(encoding="utf-8").splitlines()] if Path(args.unresolved).exists() else []

    # Build quick lookup: champion -> unresolved slots set
    need = {}
    for r in unresolved:
        need.setdefault(r["champion"], set()).add(r["slot"])

    out_lines = []
    cache_dir = Path(args.cache)

    for row in abilities:
        champ = row["champion"]
        champ_id = row.get("champion_id")
        wants = need.get(champ, set())
        idx_map = None

        if wants and champ_id:
            # fetch & index once per champion
            fp = download_cdragon(champ_id, args.patch, cache_dir)
            cdragon_obj = json.loads(fp.read_text(encoding="utf-8"))
            idx_map = index_numeric_fields(cdragon_obj)

        new_spells = []
        for sp in row["spells"]:
            if sp["slot"] in wants and idx_map:
                tt = sp.get("tooltip_resolved","")
                res = sp.get("resource","")
                tt2 = resolve_text_with_index(tt, idx_map)
                res2 = resolve_text_with_index(res, idx_map)
                sp = {**sp, "tooltip_resolved": tt2, "resource": res2}
            new_spells.append(sp)

        out_lines.append(json.dumps({**row, "spells": new_spells}, ensure_ascii=False))

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(out_lines), encoding="utf-8")
    print(f"Wrote {args.out}")

if __name__ == "__main__":
    main()
