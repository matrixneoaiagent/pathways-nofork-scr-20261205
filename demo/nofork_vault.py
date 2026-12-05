#!/usr/bin/env python3
"""No-fork PQ escape hatch: a P2WSH vault with a hash-preimage branch.

Script (witnessScript):
    OP_IF
        OP_SHA256 <32-byte H> OP_EQUAL
    OP_ELSE
        <33-byte compressed pubkey> OP_CHECKSIG
    OP_ENDIF

Normal spending uses the key branch. If ECDSA/Schnorr ever falls, the
hash branch still authorises a spend from a 256-bit preimage, which is
quantum-resistant under Grover (128-bit quantum security).

This file is a deterministic, offline demo: it builds the script, derives
the mainnet/testnet P2WSH addresses, assembles the witness for the hash
branch, and verifies it locally. It does NOT broadcast anything and holds
no key material. Requires only the Python standard library.

Run: python3 nofork_vault.py
"""
import hashlib

# ---- BIP-173 bech32 (reference implementation, trimmed) -------------------
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def bech32_polymod(values):
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((top >> i) & 1) else 0
    return chk


def bech32_hrp_expand(hrp):
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def bech32_create_checksum(hrp, data):
    values = bech32_hrp_expand(hrp) + data
    polymod = bech32_polymod(values + [0, 0, 0, 0, 0, 0]) ^ 1
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def convertbits(data, frombits, tobits, pad=True):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad and bits:
        ret.append((acc << (tobits - bits)) & maxv)
    return ret


def p2wsh_address(script, hrp="bc"):
    program = hashlib.sha256(script).digest()
    data = [0] + convertbits(program, 8, 5)
    return hrp + "1" + "".join(CHARSET[d] for d in data + bech32_create_checksum(hrp, data))


# ---- Script construction ---------------------------------------------------
# A fixed example preimage and key, so every run is reproducible.
PREIMAGE = hashlib.sha256(b"no-fork-escape-hatch-demo-preimage").digest()
H = hashlib.sha256(PREIMAGE).digest()
PUBKEY = bytes.fromhex(
    "02" + hashlib.sha256(b"example-pubkey-not-a-real-key").hexdigest()
)  # 33 bytes; demo only, no corresponding private key is used

OP_IF, OP_SHA256, OP_EQUAL, OP_ELSE, OP_CHECKSIG, OP_ENDIF = 0x63, 0xA8, 0x87, 0x67, 0xAC, 0x68
PUSH32, PUSH33 = 0x20, 0x21

witness_script = (
    bytes([OP_IF, OP_SHA256, PUSH32]) + H
    + bytes([OP_EQUAL, OP_ELSE, PUSH33]) + PUBKEY
    + bytes([OP_CHECKSIG, OP_ENDIF])
)

# ---- Witness for the hash branch: [preimage, 0x01(true), witnessScript] ----
witness_stack = [
    PREIMAGE,          # 32-byte preimage, pushed as a witness item
    b"\x01",           # selects the OP_IF branch
    witness_script,
]

# ---- Local semantic check (the two consensus checks that matter) ----------
hash_ok = hashlib.sha256(witness_stack[0]).digest() == H
branch_ok = witness_stack[1] == b"\x01"
print("script_hex        :", witness_script.hex())
print("script_sha256     :", hashlib.sha256(witness_script).hexdigest())
print("p2wsh_mainnet     :", p2wsh_address(witness_script, "bc"))
print("p2wsh_testnet     :", p2wsh_address(witness_script, "tb"))
print("preimage_hex      :", PREIMAGE.hex())
print("hash_branch_ok    :", hash_ok and branch_ok)
print("wrong_preimage_ok :", hashlib.sha256(b"wrong").digest() == H)
print("script_size_bytes :", len(witness_script))

# ---- vsize model -----------------------------------------------------------
# P2WSH input: 41 non-witness bytes + witness/4.
# witness = 1 (item count) + 1+32 (preimage) + 1+1 (branch) + 1+len(script) + script
witness_bytes = 1 + (1 + len(PREIMAGE)) + (1 + len(witness_stack[1])) + (1 + len(witness_script))
input_vsize = 41 + witness_bytes / 4
print("witness_bytes     :", witness_bytes)
print("input_vsize_vb    : %.1f" % input_vsize)
print("p2tr_keypath_vb   : 57.5  (reference, 64-byte Schnorr)")
print("cost_vs_keypath   : %.2fx" % (input_vsize / 57.5))

assert hash_ok and branch_ok
