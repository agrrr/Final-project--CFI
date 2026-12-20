"""Build docs/data.json for the CCFI dashboard.

usage: python3 build_data.py <repo_root> <out_json> [trials]
Reads the SHA benchmark files from the repo (matlab/part1_compile and
Python_code/sha_opcode.txt), recomputes every signature with ccfi.py,
checks them against sha_flow_compiled.csv, and runs the attack simulations.
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ccfi  # noqa: E402


def main(repo, out, trials=20000, seed=2020):
    ops = ccfi.load_opcodes(os.path.join(repo, "matlab/part1_compile/sha_bin.txt"))
    blocks = ccfi.load_flow(os.path.join(repo, "matlab/part1_compile/sha_flow_compiled.csv"))
    dis = ccfi.load_disassembly(os.path.join(repo, "Python_code/sha_opcode.txt"))
    n = len(blocks)
    sig, pre, upd = ccfi.compile_signatures(ops, blocks)

    mismatches = [b["num"] for b in blocks
                  if "%04X" % sig[b["num"]] != b["hexSig"].zfill(4).upper()
                  or "%04X" % upd[b["num"]] != b["hexUpdate"].zfill(4).upper()]
    if mismatches:
        raise SystemExit("signature mismatch in blocks %s" % mismatches)

    out_blocks = []
    for b in blocks:
        num = b["num"]
        taken, not_taken = ccfi.successors(b, n)
        insts = [dis[r] for r in range(b["start"], b["end"]) if r in dis]
        out_blocks.append({
            "num": num, "startBy": b["startBy"], "endBy": b["endBy"],
            "cond": ccfi.is_cond(b), "taken": taken, "notTaken": not_taken,
            "start": b["start"], "end": b["end"], "size": b["size"],
            "words": ["%04x" % w for w in ccfi.block_words(ops, b)],
            "insts": insts,
            "sig": "%04X" % sig[num], "pre": "%04X" % pre[num], "upd": "%04X" % upd[num],
        })

    rng = random.Random(seed)

    def substitution(size, r):
        words = size // ccfi.K
        i = r.randrange(words)
        e = 0
        while e == 0:
            e = r.getrandbits(16)
        return e << (ccfi.K * (words - 1 - i))

    gens = [
        ("weight", ccfi.n_weight_error),
        ("burst", ccfi.burst_error),
        ("subst", substitution),
        ("random", ccfi.random_error),
        ("masked", ccfi.masked_error),
    ]
    stats = []
    for key, gen in gens:
        det = 0
        for _ in range(trials):
            path = ccfi.simulate_path(blocks, rng)
            if key == "masked":
                # a multiple of g needs more than r bits; one-word blocks can't hold one
                bb = rng.choice([x for x in path if blocks[x - 1]["size"] > ccfi.R])
            else:
                bb = rng.choice(path)
            b = blocks[bb - 1]
            s = ccfi.run_block(ops, b, pre[bb], gen(b["size"], rng))
            det += s != sig[bb]
        stats.append({"key": key, "trials": trials, "detected": det})

    # instruction skip: one halfword removed from the block
    det = 0
    for _ in range(trials):
        path = ccfi.simulate_path(blocks, rng)
        bb = rng.choice(path)
        b = blocks[bb - 1]
        words = ccfi.block_words(ops, b)
        i = rng.randrange(len(words))
        s = ccfi.block_signature(words[:i] + words[i + 1:], pre[bb])
        det += s != sig[bb]
    stats.append({"key": "skip", "trials": trials, "detected": det})

    # illegal jump: every (from, to) pair that is not an edge of the CFG, exact count.
    # A wrong entry signature stays wrong through the block (x is invertible mod g),
    # so the jump is caught iff the carried signature differs from the target's entry value.
    total = det = 0
    undetected = []
    for b in blocks:
        i = b["num"]
        legal = {x for x in ccfi.successors(b, n) if x}
        for j in range(1, n + 1):
            if j in legal:
                continue
            for carried in {sig[i], sig[i] ^ upd[i]}:
                total += 1
                if carried != pre[j]:
                    det += 1
                else:
                    undetected.append([i, j])
    stats.append({"key": "jump", "trials": total, "detected": det, "exhaustive": True,
                  "undetected": undetected[:20]})

    # block sizes: after splitting (compiled file) and before (merge 'split' chains)
    after = [b["size"] for b in blocks]
    before, acc = [], 0
    for b in blocks:
        acc += b["size"]
        if b["endBy"] != "split":
            before.append(acc)
            acc = 0

    n_upd = sum(1 for b in blocks if upd[b["num"]])
    fixed_bits = (ccfi.R + ccfi.R + 8) * n
    flex_bits = (1 + ccfi.R + 8) * n + ccfi.R * n_upd

    data = {
        "program": "sha.s (MiBench), ARMv7 Thumb-2, function sha_transform",
        "poly": "0x1A2EB", "polyText": "x^16+x^15+x^13+x^9+x^7+x^6+x^5+x^3+x+1",
        "r": ccfi.R, "k": ccfi.K, "d": 4, "maxBlockBits": 256,
        "blocks": out_blocks,
        "stats": stats, "seed": seed,
        "sizesAfter": after, "sizesBefore": before,
        "memory": {"blocks": n, "withUpdate": n_upd, "fixedBits": fixed_bits, "flexBits": flex_bits},
        "polyOptions": [
            {"poly": "0x1A2EB", "deg": 16, "d": 4, "maxK": 32751, "chosen": True},
            {"poly": "0x15935", "deg": 16, "d": 5, "maxK": 241, "chosen": False},
            {"poly": "0xAD0B5", "deg": 19, "d": 6, "maxK": 494, "chosen": False},
        ],
        "verified": "all %d signatures and update values match sha_flow_compiled.csv" % n,
    }
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(data["verified"])
    for s in stats:
        print("%-7s %6d / %6d  %.4f%%" % (s["key"], s["detected"], s["trials"], 100 * s["detected"] / s["trials"]))
    print("memory", data["memory"])


if __name__ == "__main__":
    repo, out = sys.argv[1], sys.argv[2]
    trials = int(sys.argv[3]) if len(sys.argv) > 3 else 20000
    main(repo, out, trials)
