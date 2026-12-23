#!/usr/bin/env python3
"""InterfaceImpl / parent-chain scan of synthetic 719 global-metadata.dat.

Parses TypeDefinition (88B), interfaces section (TypeIndex array, resolved
via each typedef's byvalTypeIndex), parentIndex, method definitions (36B).
Writes ../interface-impl-scan.json. Read-only w.r.t. inputs.
"""
import collections, hashlib, json, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "artifacts-719" / "uma719_global-metadata.dat"
OUT = ROOT / "interface-impl-scan.json"

d = META.read_bytes()
def sec(i): return struct.unpack_from("<II", d, 8 + i * 8)
magic, version = struct.unpack_from("<II", d, 0)
assert magic == 0xFAB11BAF, hex(magic)
str_off, str_size = sec(2)
def s(idx):
    if idx < 0: return ""
    e = d.index(b"\x00", str_off + idx)
    return d[str_off + idx:e].decode("utf-8", "replace")

td_off, td_size = sec(19); N = td_size // 88
T = []
for ti in range(N):
    a = struct.unpack_from("<22i", d, td_off + ti * 88)
    T.append(dict(idx=ti, name=s(a[0]), ns=s(a[1]), byval=a[2], declaring=a[3],
                  parent=a[4], flags=a[7], fieldStart=a[8], methodStart=a[9],
                  interfacesStart=a[13], vtableStart=a[14], ifOffStart=a[15],
                  method_count=a[16] & 0xFFFF, field_count=a[17] & 0xFFFF,
                  vtable_count=(a[18] >> 16) & 0xFFFF,
                  interfaces_count=a[19] & 0xFFFF,
                  ifoff_count=(a[19] >> 16) & 0xFFFF, token=a[21] & 0xFFFFFFFF))
byval = {t["byval"]: t["idx"] for t in T}
for t in T:
    t["fqn"] = (t["ns"] + "." if t["ns"] else "") + t["name"]
    t["parent_idx"] = byval.get(t["parent"]) if t["parent"] >= 0 else None

if_off, if_size = sec(16)
ifaces = struct.unpack_from(f"<{if_size // 4}i", d, if_off)
impl = collections.defaultdict(list)
for t in T:
    lst = []
    if t["interfacesStart"] >= 0:
        for k in range(t["interfaces_count"]):
            ii = byval[ifaces[t["interfacesStart"] + k]]
            lst.append(ii); impl[ii].append(t["idx"])
    t["interfaces"] = lst

children = collections.defaultdict(list)
for t in T:
    if t["parent_idx"] is not None:
        children[t["parent_idx"]].append(t["idx"])

im_off, im_size = sec(20)
images = []
for i in range(im_size // 40):
    a = struct.unpack_from("<10i", d, im_off + i * 40)
    images.append((s(a[0]), a[2], a[3]))
def image_of(ti):
    for name, start, count in images:
        if start <= ti < start + count: return name
    return "?"

m_off, _ = sec(5)
def methods_of(t):
    out = []
    for k in range(t["method_count"]):
        a = struct.unpack_from("<9i", d, m_off + (t["methodStart"] + k) * 36)
        out.append(s(a[0]))
    return out

def desc(root):
    out, stack = set(), list(children.get(root, []))
    while stack:
        c = stack.pop()
        if c not in out:
            out.add(c); stack.extend(children.get(c, []))
    return out

def effective(iface_idx):
    """Direct implementers + their descendants + sub-interface implementers."""
    eff, frontier, seen = set(), [iface_idx], set()
    while frontier:
        cur = frontier.pop()
        for cand in impl.get(cur, []):
            eff.add(cand); eff |= desc(cand)
            if T[cand]["flags"] & 0x20 and cand not in seen:
                seen.add(cand); frontier.append(cand)
    return eff

def brief(ti):
    t = T[ti]
    return dict(idx=ti, fqn=t["fqn"], image=image_of(ti), flags=hex(t["flags"]),
                abstract=bool(t["flags"] & 0x80), interface=bool(t["flags"] & 0x20),
                methodStart_meta=t["methodStart"], method_count=t["method_count"],
                parent=T[t["parent_idx"]]["fqn"] if t["parent_idx"] is not None else None)

ss_ifaces = []
for t in T:
    if t["ns"] == "StandaloneSimulator" and t["flags"] & 0x20:
        eff = effective(t["idx"])
        ss_ifaces.append(dict(
            interface=brief(t["idx"]), methods=methods_of(t),
            direct_implementers=[brief(i) for i in impl.get(t["idx"], [])],
            effective_count=len(eff),
            concrete_implementers=[brief(i) for i in sorted(eff)
                                   if not T[i]["flags"] & 0x80 and not T[i]["flags"] & 0x20]))

bases = {}
for name in ["Gallop.HorseRaceAIBase", "Gallop.HorseRaceInfo", "Gallop.RaceManager",
             "Gallop.SkillManager", "Gallop.RaceHorseManagerBase", "Gallop.CourseManager",
             "Gallop.RaceViewBase", "StandaloneSimulator.SkillTriggerBase",
             "StandaloneSimulator.TargetLaneStrategyBase"]:
    for t in T:
        if t["fqn"] == name:
            bases[name] = dict(base=brief(t["idx"]),
                               descendants=[brief(i) for i in sorted(desc(t["idx"]))])

st_root = next(t for t in T if t["fqn"] == "StandaloneSimulator.SkillTriggerBase")
st_types = [st_root["idx"]] + sorted(desc(st_root["idx"]))
st_methods = collections.Counter(m for i in st_types for m in methods_of(T[i]))

result = dict(
    metadata=dict(path=str(META.relative_to(ROOT)), size=len(d), version=version,
                  sha256=hashlib.sha256(d).hexdigest(),
                  types=N, images=len(images),
                  interfaces_section_entries=len(ifaces),
                  sum_interfaces_count=sum(t["interfaces_count"] for t in T),
                  unresolved_interface_entries=sum(1 for x in ifaces if x not in byval),
                  types_with_interfaces=sum(1 for t in T if t["interfaces_count"] > 0),
                  interface_types=sum(1 for t in T if t["flags"] & 0x20),
                  declaring_type_nonempty=sum(1 for t in T if t["declaring"] >= 0)),
    standalone_simulator_interfaces=ss_ifaces,
    abstract_base_descendants=bases,
    skill_trigger=dict(types=len(st_types), method_name_counts=dict(st_methods),
                       abstract=sum(1 for i in st_types if T[i]["flags"] & 0x80)),
    calculator_named_types_umamusume=[brief(t["idx"]) for t in T
                                      if "Calculator" in t["name"] and t["idx"] < 32571],
    gallop_replay_named_types=[brief(t["idx"]) for t in T
                               if t["ns"] == "Gallop" and "Replay" in t["name"] and t["idx"] < 32571],
)
OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"types={N} interfaces_entries={len(ifaces)} ss_interfaces={len(ss_ifaces)} -> {OUT}")
for row in ss_ifaces:
    conc = [c["fqn"] for c in row["concrete_implementers"]]
    print(row["interface"]["idx"], row["interface"]["fqn"], "direct",
          len(row["direct_implementers"]), "effective", row["effective_count"], "concrete", conc[:4])
