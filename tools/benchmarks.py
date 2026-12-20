"""Build CCFI data for more MiBench programs, recompiled with the ARM GCC toolchain.

usage: python3 benchmarks.py <build_dir> <out_dir> [trials]

<build_dir> holds <name>.dis files made with
    arm-linux-gnueabihf-gcc -S prog.c -o name.s
    arm-linux-gnueabihf-as name.s -o name.o
    arm-linux-gnueabihf-objdump -d name.o > name.dis
(the same commands as the project book, section 4.1).

For every function the script builds basic blocks and the CFG from the
disassembly, splits blocks longer than 256 bits to an even size (as in the
book), computes signatures and update values with the same recursive walk as
sigAndUpdateValue.m, checks every legal edge, and runs the attack simulations.
Writes <out_dir>/<name>.json and <out_dir>/index.json.
"""
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ccfi  # noqa: E402

CONDS = {"eq", "ne", "cs", "cc", "hs", "lo", "mi", "pl", "vs", "vc", "hi", "ls", "ge", "lt", "gt", "le"}
MAX_WORDS = 16  # 256-bit blocks
LINE = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{4,8}\s)+)\s*(\S+)\s*(.*)$")
FUNC = re.compile(r"^([0-9a-f]+) <([^>]+)>:$")


def parse_dis(path):
    """objdump -d -> {function: [instr]} with instr = addr, halfwords, mnemonic, operands, asm, data."""
    funcs, cur = {}, None
    with open(path) as f:
        for raw in f:
            line = raw.rstrip("\n")
            m = FUNC.match(line)
            if m:
                cur = m.group(2)
                funcs[cur] = []
                continue
            m = LINE.match(line)
            if not m or cur is None:
                continue
            addr = int(m.group(1), 16)
            toks = m.group(2).split()
            mn = m.group(3)
            ops = re.split(r"\s[;@]\s", m.group(4))[0].strip()
            data = mn.startswith(".")
            hw = [] if data else [int(t, 16) for t in toks if len(t) == 4]
            funcs[cur].append({"addr": addr, "hw": hw, "mn": mn, "ops": ops, "data": data,
                               "asm": (mn + " " + ops).strip(), "hex": " ".join(toks)})
    return funcs


def classify(ins):
    """-> (kind, target) with kind in cond, jump, call, exit, None."""
    mn = re.sub(r"\.(n|w)$", "", ins["mn"])
    tgt = None
    m = re.match(r"(?:r\d+,\s*)?([0-9a-f]+)\s*<", ins["ops"])
    if m:
        tgt = int(m.group(1), 16)
    if mn in ("cbz", "cbnz"):
        return "cond", tgt
    if mn == "b":
        return "jump", tgt
    if mn.startswith("b") and len(mn) == 3 and mn[1:] in CONDS:
        return "cond", tgt
    if mn in ("bl", "blx"):
        return "call", tgt
    if mn == "bx":
        return "exit", None
    if mn in ("pop", "ldmia", "ldm", "ldmia.w", "pop.w") and "pc" in ins["ops"]:
        return "exit", None
    if mn.split(".")[0] in ("ldr", "mov", "add") and re.match(r"pc\b", ins["ops"]):
        return "exit", None
    return None, None


def build_function(name, instrs):
    code = [i for i in instrs if not i["data"]]
    if not code:
        return None
    addrs = {i["addr"] for i in code}
    lo, hi = instrs[0]["addr"], instrs[-1]["addr"]
    leaders = {code[0]["addr"]}
    prev_data = False
    for k, ins in enumerate(instrs):
        if ins["data"]:
            prev_data = True
            continue
        if prev_data:
            leaders.add(ins["addr"])
            prev_data = False
        kind, tgt = classify(ins)
        if kind in ("cond", "jump") and tgt is not None and tgt in addrs:
            leaders.add(tgt)
        if kind:
            nxt = next((j for j in instrs[k + 1:] if not j["data"]), None)
            if nxt:
                leaders.add(nxt["addr"])
    # raw blocks
    raw, curb = [], None
    for ins in code:
        if ins["addr"] in leaders or curb is None:
            curb = {"insts": []}
            raw.append(curb)
        curb["insts"].append(ins)
    # split long blocks to an even size at instruction boundaries
    blocks = []
    for rb in raw:
        n = sum(len(i["hw"]) for i in rb["insts"])
        parts = max(1, -(-n // MAX_WORDS))
        if parts == 1:
            blocks.append({"insts": rb["insts"], "split": False})
            continue
        target, chunk, acc, made = n / parts, [], 0, 0
        for idx, ins in enumerate(rb["insts"]):
            w = len(ins["hw"])
            size_now = sum(len(i["hw"]) for i in chunk)
            want = (made + 1) * target
            if chunk and made < parts - 1 and (acc + w > want + 0.5 or size_now + w > MAX_WORDS):
                blocks.append({"insts": chunk, "split": True})
                made += 1
                chunk = []
            chunk.append(ins)
            acc += w
        blocks.append({"insts": chunk, "split": False})
        # guarantee the limit (rare: uneven instruction widths)
    fixed = []
    for b in blocks:
        chunk = []
        for ins in b["insts"]:
            if chunk and sum(len(i["hw"]) for i in chunk) + len(ins["hw"]) > MAX_WORDS:
                fixed.append({"insts": chunk, "split": True})
                chunk = []
            chunk.append(ins)
        fixed.append({"insts": chunk, "split": b["split"]})
    blocks = fixed
    start_of = {b["insts"][0]["addr"]: k + 1 for k, b in enumerate(blocks)}
    words, out = [], []
    for k, b in enumerate(blocks):
        num = k + 1
        last = b["insts"][-1]
        kind, tgt = (None, None) if b["split"] else classify(last)
        nxt = num + 1 if num < len(blocks) else None
        tb = start_of.get(tgt) if tgt is not None else None
        if kind == "cond":
            taken, not_taken, cond = tb, nxt, True
            end_by = last["mn"].split(".")[0] + "->" + (("B%d" % tb) if tb else "out")
        elif kind == "jump":
            taken, not_taken, cond = tb, None, False
            end_by = "b->" + (("B%d" % tb) if tb else "out")
        elif kind == "exit":
            taken, not_taken, cond = None, None, False
            end_by = last["mn"].split(".")[0] + " (return)"
        elif kind == "call":
            taken, not_taken, cond = nxt, None, False
            callee = re.search(r"<([^>+]+)", last["ops"])
            end_by = "bl->" + (callee.group(1) if callee else "?")
        else:
            taken, not_taken, cond = nxt, None, False
            end_by = "split" if b["split"] else "falls through"
        start = len(words) + 1
        for ins in b["insts"]:
            words.extend(ins["hw"])
        first = b["insts"][0]
        out.append({
            "num": num, "startBy": "%s+0x%x" % (name, first["addr"] - lo) if first["addr"] != lo else name,
            "endBy": end_by, "cond": cond, "taken": taken, "notTaken": not_taken,
            "start": start, "end": len(words) + 1, "size": 16 * (len(words) + 1 - start),
            "insts": [{"addr": i["addr"], "hex": i["hex"], "asm": i["asm"], "halfwords": len(i["hw"])} for i in b["insts"]],
        })
    return {"name": name, "blocks": out, "words": words}


def compile_function(fn):
    """sigAndUpdateValue.m for a generic CFG; blocks no path from the entry reaches start from 0."""
    bl, words = fn["blocks"], fn["words"]
    n = len(bl)
    sig, pre, upd = [None] * (n + 1), [None] * (n + 1), [0] * (n + 1)
    sys.setrecursionlimit(100000)

    def visit(bb, prev):
        if bb is None:
            upd[prev] = 0
            return
        if sig[bb] is None:
            upd[prev] = 0
            b = bl[bb - 1]
            s = ccfi.block_signature(words[b["start"] - 1:b["end"] - 1], pre[bb])
            sig[bb] = s
            succ = [b["notTaken"], b["taken"]] if b["cond"] else [b["taken"]]
            for nb in succ:
                if nb is not None and pre[nb] is None:
                    pre[nb] = s
                visit(nb, bb)
        else:
            upd[prev] = sig[prev] ^ pre[bb]

    roots = 0
    for r in range(1, n + 1):
        if sig[r] is None:
            roots += 1
            pre[r] = 0 if pre[r] is None else pre[r]
            visit(r, r)
    for b in bl:
        k = b["num"]
        b.update({"words": ["%04x" % w for w in words[b["start"] - 1:b["end"] - 1]],
                  "sig": "%04X" % sig[k], "pre": "%04X" % pre[k], "upd": "%04X" % upd[k]})
    # check every legal edge: carried signature must equal the target's entry value
    bad = []
    for b in bl:
        k = b["num"]
        for nb, via_taken in ((b["taken"], True), (b["notTaken"], False)):
            if nb is None:
                continue
            carried = sig[k] ^ upd[k] if via_taken else sig[k]
            if carried != pre[nb]:
                bad.append([k, nb])
    return sig, pre, upd, roots, bad


def simulate(fn, sig, pre, upd, trials, rng):
    bl, words = fn["blocks"], fn["words"]
    counts = {k: [0, 0] for k in ("weight", "burst", "subst", "skip", "random", "masked")}
    big = [b for b in bl if b["size"] > ccfi.R]
    for _ in range(trials):
        b = rng.choice(bl)
        w = words[b["start"] - 1:b["end"] - 1]
        nb = len(w) * 16

        def run(err):
            s = pre[b["num"]]
            for i, x in enumerate(w):
                s = ccfi.crc_step(s, x ^ ((err >> (nb - 16 * (i + 1))) & 0xFFFF))
            return s
        for key, gen in (("weight", ccfi.n_weight_error), ("burst", ccfi.burst_error), ("random", ccfi.random_error)):
            counts[key][0] += run(gen(nb, rng)) != sig[b["num"]]
            counts[key][1] += 1
        i = rng.randrange(len(w))
        e = 0
        while e == 0:
            e = rng.getrandbits(16)
        counts["subst"][0] += run(e << (16 * (len(w) - 1 - i))) != sig[b["num"]]
        counts["subst"][1] += 1
        s = pre[b["num"]]
        for x in w[:i] + w[i + 1:]:
            s = ccfi.crc_step(s, x)
        counts["skip"][0] += s != sig[b["num"]]
        counts["skip"][1] += 1
        if big:
            m = rng.choice(big)
            mw = words[m["start"] - 1:m["end"] - 1]
            err, nbm = ccfi.masked_error(len(mw) * 16, rng), len(mw) * 16
            s = pre[m["num"]]
            for j, x in enumerate(mw):
                s = ccfi.crc_step(s, x ^ ((err >> (nbm - 16 * (j + 1))) & 0xFFFF))
            counts["masked"][0] += s != sig[m["num"]]
            counts["masked"][1] += 1
    # illegal jumps, exhaustive
    jt = jd = 0
    for b in bl:
        k = b["num"]
        legal = {b["taken"], b["notTaken"]}
        for carried in {sig[k], sig[k] ^ upd[k]}:
            for t in bl:
                if t["num"] in legal:
                    continue
                jt += 1
                jd += carried != pre[t["num"]]
    counts["jump"] = [jd, jt]
    return counts


def main(build, out, trials=3000, seed=2020):
    os.makedirs(out, exist_ok=True)
    rng = random.Random(seed)
    index = []
    for fname in sorted(os.listdir(build)):
        if not fname.endswith(".dis"):
            continue
        prog = fname[:-4]
        funcs = parse_dis(os.path.join(build, fname))
        res, tot = [], {}
        sizes_before, sizes_after, conflicts, roots_extra = [], [], 0, 0
        for name, instrs in funcs.items():
            fn = build_function(name, instrs)
            if not fn:
                continue
            sig, pre, upd, roots, bad = compile_function(fn)
            conflicts += len(bad)
            roots_extra += roots - 1
            n_fn = len(fn["blocks"])
            per = max(200, trials * n_fn // 100)
            c = simulate(fn, sig, pre, upd, min(per, trials), rng)
            for k, (d, t) in c.items():
                tot.setdefault(k, [0, 0])
                tot[k][0] += d
                tot[k][1] += t
            acc = 0
            for b in fn["blocks"]:
                sizes_after.append(b["size"])
                acc += b["size"]
                if b["endBy"] != "split":
                    sizes_before.append(acc)
                    acc = 0
            entries = 1 + sum((b["taken"] is not None) + (b["notTaken"] is not None) for b in fn["blocks"])
            n_upd = sum(1 for b in fn["blocks"] if b["upd"] != "0000")
            res.append({"name": name, "blocks": fn["blocks"], "entries": entries, "withUpdate": n_upd,
                        "conflicts": bad, "indirectRoots": roots - 1})
        res.sort(key=lambda f: -len(f["blocks"]))
        nb = len(sizes_after)
        n_upd = sum(f["withUpdate"] for f in res)
        data = {
            "program": prog, "functions": res,
            "stats": [{"key": k, "detected": v[0], "trials": v[1], "exhaustive": k == "jump"} for k, v in tot.items()],
            "sizesBefore": sizes_before, "sizesAfter": sizes_after,
            "memory": {"blocks": nb, "withUpdate": n_upd, "fixedBits": 40 * nb, "flexBits": 25 * nb + 16 * n_upd},
            "conflicts": conflicts,
        }
        with open(os.path.join(out, prog + ".json"), "w") as f:
            json.dump(data, f, separators=(",", ":"))
        avg = sum(sizes_before) / len(sizes_before)
        index.append({"program": prog, "functions": len(res), "blocks": nb, "blocksBefore": len(sizes_before),
                      "avgBlockBits": round(avg, 1), "conflicts": conflicts,
                      "conflictFunctions": [f["name"] for f in res if f["conflicts"]],
                      "jump": tot.get("jump", [0, 0]),
                      "faultRuns": sum(tot[k][1] for k in ("weight", "burst", "subst", "skip")),
                      "faultDetected": sum(tot[k][0] for k in ("weight", "burst", "subst", "skip")),
                      "largest": res[0]["name"], "file": "bench/%s.json" % prog})
        print("%-14s funcs %3d blocks %5d (before split %5d) avg %.1f bits conflicts %d"
              % (prog, len(res), nb, len(sizes_before), avg, conflicts))
    with open(os.path.join(out, "index.json"), "w") as f:
        json.dump({"compiler": compiler_version(), "programs": index}, f, indent=1)


def compiler_version():
    try:
        import subprocess
        return subprocess.run(["arm-linux-gnueabihf-gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    except Exception:
        return "arm-linux-gnueabihf-gcc"


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3000)
