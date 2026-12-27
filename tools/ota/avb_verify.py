#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify a directory of partition images against Android Verified Boot (AVB 1.x) metadata.

Usage:
    avb_verify.py IMAGES_DIR [--expect-digest HEX]

Starts at vbmeta.img, checks its RSA signature, then every descriptor:
  hash       – SHA of the whole partition image (boot, dtbo, ...)
  hashtree   – dm-verity root digest and the tree stored in the image (system, vendor, ...)
  chain      – the chained vbmeta (from <name>.img or its AVB footer), its key and signature
Finally prints the vbmeta digest the bootloader passes as ro.boot.vbmeta.digest and,
with --expect-digest, compares it. Exit code 0 only when everything matches.
Images named <partition>.img. Pure Python, no avbtool needed.
"""

import argparse
import hashlib
import os
import struct
import sys

ALGS = {0: ("NONE", None), 1: ("SHA256_RSA2048", "sha256"), 2: ("SHA256_RSA4096", "sha256"),
        3: ("SHA256_RSA8192", "sha256"), 4: ("SHA512_RSA2048", "sha512"),
        5: ("SHA512_RSA4096", "sha512"), 6: ("SHA512_RSA8192", "sha512")}
DIGEST_INFO = {"sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
               "sha512": bytes.fromhex("3051300d060960864801650304020305000440")}

failures = []


def check(ok, what):
    print(f"  [{'OK' if ok else 'FAIL'}] {what}")
    if not ok:
        failures.append(what)


def read_vbmeta_blob(images, name):
    """vbmeta struct for a partition: whole file for vbmeta*, else from the AVB footer."""
    data = open(os.path.join(images, name + ".img"), "rb").read()
    if data[:4] == b"AVB0":
        return data
    footer = data[-64:]
    if footer[:4] != b"AVBf":
        raise SystemExit(f"{name}.img: no vbmeta and no AVB footer")
    _, _, orig_size, off, size = struct.unpack(">II QQQ", footer[4:36])
    return data[off:off + size]


def parse_vbmeta(blob):
    h = blob[:256]
    if h[:4] != b"AVB0":
        raise SystemExit("bad vbmeta magic")
    (auth_size, aux_size, alg, hash_off, hash_size, sig_off, sig_size, pk_off, pk_size,
     _pkm_off, _pkm_size, desc_off, desc_size, rollback, flags, rb_loc) = struct.unpack(
        ">QQIQQQQQQQQQQQII", h[12:128])
    release = h[128:176].split(b"\0")[0].decode()
    auth = blob[256:256 + auth_size]
    aux = blob[256 + auth_size:256 + auth_size + aux_size]
    return dict(size=256 + auth_size + aux_size, alg=alg, header=h, auth=auth, aux=aux,
                hash=auth[hash_off:hash_off + hash_size], sig=auth[sig_off:sig_off + sig_size],
                pubkey=aux[pk_off:pk_off + pk_size], desc=aux[desc_off:desc_off + desc_size],
                rollback=rollback, flags=flags, rb_loc=rb_loc, release=release)


def rsa_modulus(pubkey):
    bits, _n0inv = struct.unpack(">II", pubkey[:8])
    return int.from_bytes(pubkey[8:8 + bits // 8], "big"), bits // 8


def verify_signature(vb, label):
    name, halg = ALGS.get(vb["alg"], ("?", None))
    if halg is None:
        check(False, f"{label}: unsigned or unknown algorithm {name}")
        return
    digest = hashlib.new(halg, vb["header"] + vb["aux"]).digest()
    check(digest == vb["hash"], f"{label}: header+aux {halg} matches stored hash")
    n, k = rsa_modulus(vb["pubkey"])
    em = pow(int.from_bytes(vb["sig"], "big"), 65537, n).to_bytes(k, "big")
    t = DIGEST_INFO[halg] + digest
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    check(em == expected, f"{label}: RSA signature ({name}) valid")


def descriptors(desc):
    p = 0
    while p < len(desc):
        tag, nbf = struct.unpack(">QQ", desc[p:p + 16])
        yield tag, desc[p + 16:p + 16 + nbf]
        p += 16 + nbf


def hashtree_root(image, size, block, halg, salt):
    """Compute dm-verity tree levels; returns (root digest, serialized tree)."""
    dsize = hashlib.new(halg).digest_size
    pad = (1 << (dsize - 1).bit_length()) - dsize
    levels = []
    data = memoryview(image)[:size]
    level_input, unit = data, block
    while True:
        hashes = bytearray()
        for p in range(0, len(level_input), unit):
            hashes += hashlib.new(halg, salt + bytes(level_input[p:p + unit])).digest() + bytes(pad)
        if len(hashes) % block:
            hashes += bytes(block - len(hashes) % block)
        levels.append(bytes(hashes))
        if len(hashes) == block:
            break
        level_input, unit = memoryview(bytes(hashes)), block
    root = hashlib.new(halg, salt + levels[-1]).digest()
    return root, b"".join(reversed(levels))


def verify(images, name, vb, chain):
    print(f"{name}: rollback index {vb['rollback']} (location {vb['rb_loc']}), flags {vb['flags']}, "
          f"release '{vb['release']}', vbmeta {vb['size']} B")
    verify_signature(vb, name)
    for tag, body in descriptors(vb["desc"]):
        if tag == 0:  # property
            klen, vlen = struct.unpack(">QQ", body[:16])
            print(f"  property {body[16:16 + klen].decode()} = {body[17 + klen:17 + klen + vlen].decode(errors='replace')}")
        elif tag == 3:  # kernel cmdline
            _flags, clen = struct.unpack(">II", body[:8])
            print(f"  cmdline: {body[8:8 + clen].decode()}")
        elif tag == 2:  # hash
            size = struct.unpack(">Q", body[:8])[0]
            halg = body[8:40].split(b"\0")[0].decode()
            nlen, slen, dlen, _fl = struct.unpack(">IIII", body[40:56])
            p = 116
            part = body[p:p + nlen].decode()
            salt = body[p + nlen:p + nlen + slen]
            want = body[p + nlen + slen:p + nlen + slen + dlen]
            img = open(os.path.join(images, part + ".img"), "rb").read()
            got = hashlib.new(halg, salt + img[:size]).digest()
            check(got == want, f"hash {part}: {halg} over {size} B")
        elif tag == 1:  # hashtree
            (_ver, size, tree_off, tree_size, dbs, hbs, _roots, _fec_off, _fec_size) = struct.unpack(
                ">IQQQIIIQQ", body[:56])
            halg = body[56:88].split(b"\0")[0].decode()
            nlen, slen, rlen, _fl = struct.unpack(">IIII", body[88:104])
            p = 164
            part = body[p:p + nlen].decode()
            salt = body[p + nlen:p + nlen + slen]
            want = body[p + nlen + slen:p + nlen + slen + rlen]
            img = open(os.path.join(images, part + ".img"), "rb").read()
            if dbs != hbs:
                check(False, f"hashtree {part}: data block {dbs} != hash block {hbs}, not supported")
                continue
            root, tree = hashtree_root(img, size, dbs, halg, salt)
            check(root == want, f"hashtree {part}: root digest over {size} B")
            check(len(tree) == tree_size and img[tree_off:tree_off + tree_size] == tree,
                  f"hashtree {part}: stored tree ({tree_size} B at {tree_off}) matches")
        elif tag == 4:  # chain partition
            rb_loc, nlen, klen = struct.unpack(">III", body[:12])
            p = 76
            part = body[p:p + nlen].decode()
            key = body[p + nlen:p + nlen + klen]
            child = parse_vbmeta(read_vbmeta_blob(images, part))
            check(child["pubkey"] == key, f"chain {part}: public key matches (rollback location {rb_loc})")
            chain.append((part, child))
        else:
            print(f"  descriptor tag {tag} ignored")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images")
    ap.add_argument("--expect-digest")
    a = ap.parse_args()

    top = parse_vbmeta(read_vbmeta_blob(a.images, "vbmeta"))
    print(f"vbmeta public key sha256: {hashlib.sha256(top['pubkey']).hexdigest()}")
    chain = []
    verify(a.images, "vbmeta", top, chain)
    structs = [top]
    i = 0
    while i < len(chain):
        part, vb = chain[i]
        verify(a.images, part, vb, chain)
        structs.append(vb)
        i += 1

    blobs = []
    for vb in structs:
        blobs.append(vb["header"] + vb["auth"] + vb["aux"])
    digest = hashlib.sha256(b"".join(blobs)).hexdigest()
    total = sum(len(b) for b in blobs)
    print(f"vbmeta digest (sha256): {digest}, size {total}")
    if a.expect_digest:
        check(digest == a.expect_digest.lower(), "vbmeta digest matches the device (ro.boot.vbmeta.digest)")

    print()
    if failures:
        print(f"FAILED: {len(failures)} check(s)")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
