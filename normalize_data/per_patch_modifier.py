#!/usr/bin/env python3
import argparse, json, re, math
from pathlib import Path

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
HTML_TAG_RE = re.compile(r"</?[^>]+>")
NESTED_LIMIT = 4  # safety: nested placeholder expansion passes

STAT_LABEL = {
    "spelldamage": "AP",
    "attackdamage": "AD",
    "bonusattackdamage": "bonus AD",
    "armor": "Armor",
    "spellblock": "MR",
    "health": "Max Health",
    "bonushealth": "Bonus Health",
    "mana": "Max Mana",
    "movespeed": "Move Speed",
}

def strip_markup(s: str) -> str:
    return HTML_TAG_RE.sub("", s or "")

def fmt_num(x):
    if isinstance(x, str):
        return x
    if isinstance(x, (int,)):
        return str(x)
    if isinstance(x, float):
        # trim trailing zeros
        s = f"{x:.6f}".rstrip("0").rstrip(".")
        return s if s else "0"
    if isinstance(x, (list, tuple)):
        return "/".join(fmt_num(v) for v in x)
    return str(x)

def load_champion_blob(data_dir: Path):
    full = data_dir / "championFull.json"
    if full.exists():
        blob = json.loads(full.read_text(encoding="utf-8"))
        return blob["data"]
    data = {}
    for p in (data_dir / "champion").glob("*.json"):
        obj = json.loads(p.read_text(encoding="utf-8"))
        data.update(obj["data"])
    return data

def build_varmap_from_vars(spell):
    # legacy aN/fN map (keep, just in case)
    m = {}
    for v in spell.get("vars", []):
        key = v.get("key")  # "a1", "f1"
        link = v.get("link")
        coeff = v.get("coeff")
        label = STAT_LABEL.get(link, link or "")
        if isinstance(coeff, list):
            coeff_str = "/".join(fmt_num(c) for c in coeff)
        else:
            coeff_str = fmt_num(coeff)
        m[key] = f"{coeff_str} {label}".strip()
    return m

def normalize_spell_name(s):
    # "Glacial Storm" -> "glacialstorm"
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def value_lookup_simple(key, spell, champ, all_spells):
    """
    Try to find a value for a simple key (no arithmetic) from:
      - datavalues
      - effectBurn/effect indices (e1..e10)
      - top-level convenience fields (cooldownBurn, rangeBurn, costBurn)
      - cross-spell refs: "spell.<ref>:<datakey>" where <ref> is spell name token
    Returns None if not found.
    """
    # 1) datavalues
    dv = spell.get("datavalues") or {}
    if key in dv:
        return dv[key]

    # 2) effect/effectBurn shorthand: e1..e10
    if key.startswith("e") and key[1:].isdigit():
        idx = int(key[1:])
        effectBurn = spell.get("effectBurn") or []
        effect = spell.get("effect") or []
        if idx < len(effectBurn) and effectBurn[idx]:
            return effectBurn[idx]
        if idx < len(effect) and effect[idx] is not None:
            val = effect[idx]
            return "/".join(fmt_num(x) for x in val) if isinstance(val, list) else fmt_num(val)

    # 3) direct fields
    direct = {
        "cost": spell.get("costBurn"),
        "cooldown": spell.get("cooldownBurn"),
        "range": spell.get("rangeBurn"),
        "abilityresourcename": champ.get("partype") or "",  # Mana, Energy, etc.
        "gamemodeinteger": 1,  # default SR
    }
    if key in direct and direct[key] is not None:
        return direct[key]

    # 4) cross-spell refs like "spell.glacialstorm:slowamount"
    m = re.match(r"^spell\.([a-z0-9_]+):([a-zA-Z0-9_]+)$", key)
    if m:
        ref_name = m.group(1)
        data_key = m.group(2)
        # match by normalized UI name
        for sp in all_spells:
            if normalize_spell_name(sp.get("name")) == ref_name:
                dv2 = sp.get("datavalues") or {}
                if data_key in dv2:
                    return dv2[data_key]
        # last resort: search any spell that carries that datakey
        for sp in all_spells:
            dv2 = sp.get("datavalues") or {}
            if data_key in dv2:
                return dv2[data_key]

    return None

def apply_op(val, op, rhs):
    # val may be "a/b/c" or a list or number; rhs is float
    def numify(v):
        try:
            return float(v)
        except Exception:
            return None

    def op_one(v):
        x = numify(v)
        if x is None:
            return v
        if op == "*":
            return fmt_num(x * rhs)
        if op == "/":
            return fmt_num(x / rhs if rhs != 0 else x)
        if op == "+":
            return fmt_num(x + rhs)
        if op == "-":
            return fmt_num(x - rhs)
        return fmt_num(x)

    if isinstance(val, list):
        return "/".join(op_one(v) for v in val)
    if isinstance(val, str) and "/" in val:
        return "/".join(op_one(v) for v in val.split("/"))
    return op_one(val)

def eval_placeholder(expr, spell, champ, all_spells, varmap):
    """
    Evaluate one placeholder token.
    Supports:
      - plain keys: "totaldamage", "a1", "e2", "cooldown", ...
      - arithmetic: "<key> * 100", "<key>*-100", "<key>/2", "<key>+5", "<key>-5"
      - we also strip known no-op/localization placeholders
    """
    token = expr.strip()

    # no-op/localization tokens we just drop
    if token in ("spellmodifierdescriptionappend",):
        return ""
    if token.startswith("Spell_"):  # e.g., Spell_AkshanW_Tooltip_1
        return ""
    if token.startswith("Passive_"):
        return ""

    # a1/f1 mapping (already formatted)
    if token in varmap:
        return varmap[token]

    # arithmetic?
    m = re.match(r"^([A-Za-z0-9_.:]+)\s*([*+\-/])\s*(-?\d+(?:\.\d+)?)$", token)
    if m:
        key = m.group(1)
        op = m.group(2)
        rhs = float(m.group(3))
        base = value_lookup_simple(key, spell, champ, all_spells)
        if base is None:
            return "{{" + expr + "}}"
        return apply_op(base, op, rhs)

    # plain key
    base = value_lookup_simple(token, spell, champ, all_spells)
    if base is not None:
        return fmt_num(base)

    # last chance: datavalues might contain computed prefix variants (calc_*, total*)
    dv = spell.get("datavalues") or {}
    for k, v in dv.items():
        if k.lower() == token.lower():
            return fmt_num(v)

    # unknown → leave it as-is for the unresolved report
    return "{{" + expr + "}}"

def resolve_tooltip(spell, champ, all_spells):
    tooltip = spell.get("tooltip") or ""
    # Build combined var map (a1/f1) for legacy template vars
    varmap = build_varmap_from_vars(spell)

    # we resolve repeatedly to handle nested placeholders
    resolved = tooltip
    for _ in range(NESTED_LIMIT):
        prev = resolved
        resolved = PLACEHOLDER_RE.sub(
            lambda m: str(eval_placeholder(m.group(1), spell, champ, all_spells, varmap)),
            resolved
        )
        if resolved == prev:
            break

    resolved = strip_markup(resolved).strip()

    # Also resolve the "resource" string the same way
    resource = spell.get("resource", "")
    res_resolved = resource
    for _ in range(NESTED_LIMIT):
        prev = res_resolved
        res_resolved = PLACEHOLDER_RE.sub(
            lambda m: str(eval_placeholder(m.group(1), spell, champ, all_spells, varmap)),
            res_resolved
        )
        if res_resolved == prev:
            break
    res_resolved = strip_markup(res_resolved).strip()

    # collect any leftovers for debugging/QA
    leftovers = sorted(set([t.strip() for t in PLACEHOLDER_RE.findall(resolved) + PLACEHOLDER_RE.findall(res_resolved)]))

    return resolved, res_resolved, leftovers

def main():
    ap = argparse.ArgumentParser(description="Resolve DDragon champion tooltips into concrete numbers (v2).")
    ap.add_argument("data_dir", help=".../data/<lang> (e.g., raw_data/patches/<ver>/<ver>/data/en_US)")
    ap.add_argument("--patch", required=True)
    ap.add_argument("--out", default="derived/abilities-ddragon.jsonl")
    ap.add_argument("--unresolved_out", default="derived/abilities-ddragon-unresolved.jsonl")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    champs = load_champion_blob(data_dir)

    outp = Path(args.out); outp.parent.mkdir(parents=True, exist_ok=True)
    out_unres = Path(args.unresolved_out); out_unres.parent.mkdir(parents=True, exist_ok=True)

    unresolved_count = 0
    total_spells = 0

    with outp.open("w", encoding="utf-8") as f, out_unres.open("w", encoding="utf-8") as fu:
        for champ_key, champ in champs.items():
            name = champ.get("name") or champ_key
            passive = champ.get("passive", {})
            spells = champ.get("spells", [])

            rows = []
            for i, sp in enumerate(spells):
                total_spells += 1
                tt_res, res_res, leftovers = resolve_tooltip(sp, champ, spells)
                if leftovers:
                    unresolved_count += 1
                    fu.write(json.dumps({
                        "champion": name,
                        "patch": args.patch,
                        "slot": ["Q","W","E","R"][i] if i < 4 else f"S{i}",
                        "name": sp.get("name",""),
                        "leftovers": leftovers
                    }, ensure_ascii=False) + "\n")

                rows.append({
                    "slot": ["Q","W","E","R"][i] if i < 4 else f"S{i}",
                    "name": sp.get("name",""),
                    "tooltip_resolved": tt_res,
                    "tooltip_raw": sp.get("tooltip",""),
                    "cooldown": sp.get("cooldown"),
                    "cooldownBurn": sp.get("cooldownBurn"),
                    "cost": sp.get("cost"),
                    "costBurn": sp.get("costBurn"),
                    "range": sp.get("range"),
                    "rangeBurn": sp.get("rangeBurn"),
                    "effect": sp.get("effect"),
                    "effectBurn": sp.get("effectBurn"),
                    "datavalues": sp.get("datavalues", {}),
                    "vars": sp.get("vars", []),
                    "resource": res_res or (sp.get("resource","") or "").strip(),
                })

            rec = {
                "champion": name,
                "champion_id": champ.get("key"),
                "patch": args.patch,
                "partype": champ.get("partype",""),
                "passive": {
                    "name": passive.get("name",""),
                    "description": strip_markup(passive.get("description","")),
                },
                "spells": rows,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"Resolved {total_spells} spells. Leftover placeholder sets on {unresolved_count} spells (see {out_unres}).")

if __name__ == "__main__":
    main()
