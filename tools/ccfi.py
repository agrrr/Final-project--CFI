"""CCFI core model in Python: a port of the project's MATLAB code.

Ports part1_compile (CRC_func, sigAndUpdateValue) and part3_attacker
(hardwareCRC, runSystem, error generators) so the dashboard data can be
rebuilt without MATLAB.

Signature of one 16-bit instruction word I, given previous signature s:
    S = (s * x^k + I * x^r) mod g(x),  k = r = 16
g(x) = 0x1A2EB = x^16+x^15+x^13+x^9+x^7+x^6+x^5+x^3+x+1  (d = 4)
"""
import csv
import random
import re

POLY = 0x1A2EB
R = 16  # signature width (degree of g)
K = 16  # instruction word width (Thumb-2 halfword)
COND = ("ble", "beq")  # conditional branches used when the signatures were built


def poly_mod(value: int, poly: int = POLY) -> int:
    """value mod poly over GF(2)."""
    deg = poly.bit_length() - 1
    while value.bit_length() - 1 >= deg:
        value ^= poly << (value.bit_length() - 1 - deg)
    return value


def crc_step(sig: int, word: int) -> int:
    """One hardware cycle: S = (s*x^k + I*x^r) mod g."""
    return poly_mod((sig << K) ^ (word << R))


def block_signature(words, start_sig: int = 0) -> int:
    s = start_sig
    for w in words:
        s = crc_step(s, w)
    return s


# ---------------------------------------------------------------- loading

def load_opcodes(path):
    """sha_bin.txt: header row, then one 16-bit halfword per row (1-based like MATLAB)."""
    words = []
    with open(path) as f:
        next(f)
        for line in f:
            tok = line.split(",")[0].strip()
            if tok:
                words.append(int(tok, 16))
    return words


def load_flow(path):
    blocks = []
    with open(path) as f:
        for row in csv.DictReader(f):
            nxt = row["next"].strip()
            blocks.append({
                "num": int(row["num"]),
                "startBy": row["startBy"].strip(),
                "endBy": row["endBy"].strip(),
                "next": None if nxt in ("", "NaN") else int(nxt),
                "start": int(row["start"]),
                "end": int(row["xEnd"]),  # exclusive, 1-based rows of sha_bin.txt
                "size": int(row["size"]),
                "hexSig": row.get("hexSig", "").strip(),
                "hexUpdate": row.get("hexUpdate", "").strip(),
            })
    return blocks


def load_disassembly(path):
    """objdump -d output -> {halfword row (1-based): (addr, hex, asm)} for the first halfword of each instruction."""
    out = {}
    pat = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{4}\s?)+)\s+(.*)$")
    with open(path) as f:
        for line in f:
            m = pat.match(line.rstrip("\n"))
            if not m:
                continue
            addr = int(m.group(1), 16)
            hexes = m.group(2).split()
            asm = m.group(3).split(";")[0].strip().replace("\t", " ")
            out[addr // 2 + 1] = {"addr": addr, "hex": " ".join(hexes), "asm": asm, "halfwords": len(hexes)}
    return out


def block_words(opcodes, b):
    return opcodes[b["start"] - 1: b["end"] - 1]


def is_cond(b):
    return b["endBy"][:3] in COND


# ---------------------------------------------------------------- compile (part1)

def compile_signatures(opcodes, blocks):
    """Port of sigAndUpdateValue.m: signature, entry signature and update value per block."""
    n = len(blocks)
    sig = [None] * (n + 1)
    pre = [None] * (n + 1)
    upd = [None] * (n + 1)
    pre[1] = 0

    def visit(bb, prev):
        if bb is None or bb > n:
            upd[prev] = 0
            return
        if sig[bb] is None:
            upd[prev] = 0
            b = blocks[bb - 1]
            s = block_signature(block_words(opcodes, b), pre[bb])
            sig[bb] = s
            succ = [bb + 1, b["next"]] if is_cond(b) else [b["next"]]
            for nb in succ:
                if nb is not None and nb <= n and pre[nb] is None:
                    pre[nb] = s
                visit(nb, bb)
        else:
            upd[prev] = sig[prev] ^ pre[bb]

    import sys
    sys.setrecursionlimit(10000)
    visit(1, 1)
    return sig, pre, upd


# ---------------------------------------------------------------- run time (part2/3)

def successors(b, n):
    """(taken, not_taken) as in runSystem.m."""
    if is_cond(b):
        return b["next"], (b["num"] + 1 if b["num"] < n else None)
    return b["next"], None


def run_block(opcodes, b, entry_sig, error_bits=0):
    """Compute one block's signature in hardware, with an optional error vector
    (int of b['size'] bits, MSB = first bit of the block) XORed onto the instruction stream."""
    words = block_words(opcodes, b)
    nbits = K * len(words)
    s = entry_sig
    for i, w in enumerate(words):
        e = (error_bits >> (nbits - K * (i + 1))) & 0xFFFF if error_bits else 0
        s = crc_step(s, w ^ e)
    return s


# error generators (part3_attacker), each returns an int of `size` bits

def n_weight_error(size, rng, wmin=1, wmax=3):
    w = rng.randint(wmin, wmax)
    e = 0
    for p in rng.sample(range(size), w):
        e |= 1 << p
    return e


def burst_error(size, rng, maxlen=R):
    m = rng.randint(2, maxlen)
    burst = (1 << (m - 1)) | 1
    for i in range(1, m - 1):
        if rng.random() < 0.5:
            burst |= 1 << i
    shift = rng.randint(0, size - m)
    return burst << shift


def random_error(size, rng):
    e = 0
    while e == 0:
        e = rng.getrandbits(size)
    return e


def masked_error(size, rng):
    """A multiple of g(x): q(x)*g(x) with deg < size. Needs size > r bits."""
    if size <= R:
        raise ValueError("block too short for a multiple of g")
    q = 0
    while q == 0:
        q = rng.getrandbits(size - R)
    prod = 0
    for i in range(q.bit_length()):
        if q >> i & 1:
            prod ^= POLY << i
    return prod


def simulate_path(blocks, rng, max_blocks=10000):
    """A random execution path (branch taken with p = 0.5, as in runSystem.m)."""
    n = len(blocks)
    bb, path = 1, []
    while bb is not None and len(path) < max_blocks:
        path.append(bb)
        b = blocks[bb - 1]
        taken, not_taken = successors(b, n)
        if is_cond(b):
            bb = taken if rng.random() > 0.5 else not_taken
        else:
            bb = taken
    return path
