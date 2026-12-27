#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild partition images offline from a chain of block-based (non-A/B) Android OTA packages.

Usage:
    ota_rebuild.py --work DIR --out DIR FULL.zip [INCREMENTAL.zip ...]

The full package is applied to empty images, then every incremental package in the given order.
Every hash the packages carry is checked: range_sha1() source checks from updater-script,
source and target SHA-1 of each transfer-list command, and source and target SHA-1 of each
patch_partition() call. Any mismatch stops the run and nothing is written to --out.

Needs: python3, gcc (builds bsapply.c into --work), brotli CLI for *.new.dat.br.
"""

import argparse
import bz2
import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
import zlib

BS = 4096
HERE = os.path.dirname(os.path.abspath(__file__))


class RebuildError(Exception):
    pass


def log(msg):
    print(msg, flush=True)


def sha1(data):
    return hashlib.sha1(data).hexdigest()


# ---------------------------------------------------------------- bspatch / imgpatch

_lib = None


def load_lib(work):
    global _lib
    so = os.path.join(work, "libbsapply.so")
    src = os.path.join(HERE, "bsapply.c")
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(src):
        subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", so, src], check=True)
    _lib = ctypes.CDLL(so)
    _lib.bsapply.restype = ctypes.c_int
    _lib.bsapply.argtypes = [ctypes.c_char_p, ctypes.c_int64] * 4 + [ctypes.c_void_p, ctypes.c_int64]


def offtin(b):
    y = int.from_bytes(b[:8], "little") & 0x7FFFFFFFFFFFFFFF
    return -y if b[7] & 0x80 else y


def _decompress(alg, data):
    """Decompress one stream from the start of data; trailing bytes are ignored."""
    if alg == 0:
        return bytes(data)
    if alg == 1:
        d = bz2.BZ2Decompressor()
        out = d.decompress(data)
        if not d.eof:
            raise RebuildError("truncated bz2 stream in patch")
        return out
    if alg == 2:
        return subprocess.run(["brotli", "-d", "-c"], input=bytes(data), stdout=subprocess.PIPE, check=True).stdout
    raise RebuildError(f"unknown bsdiff compression {alg}")


def bspatch(old, patch):
    """Apply a BSDIFF40 or BSDF2 patch. patch may continue past the end of this patch."""
    patch = memoryview(patch)
    magic = bytes(patch[:8])
    if magic == b"BSDIFF40":
        algs = (1, 1, 1)
    elif magic[:5] == b"BSDF2":
        algs = tuple(magic[5:8])
    else:
        raise RebuildError(f"unknown bsdiff header {magic!r}")
    ctrl_len, diff_len, new_size = offtin(patch[8:16]), offtin(patch[16:24]), offtin(patch[24:32])
    p = 32
    ctrl = _decompress(algs[0], patch[p:p + ctrl_len])
    p += ctrl_len
    diff = _decompress(algs[1], patch[p:p + diff_len])
    p += diff_len
    extra = _decompress(algs[2], patch[p:])
    old = bytes(old)
    out = ctypes.create_string_buffer(new_size)
    rc = _lib.bsapply(old, len(old), ctrl, len(ctrl), diff, len(diff), extra, len(extra), out, new_size)
    if rc != 0:
        raise RebuildError(f"bspatch failed ({rc})")
    return out.raw


def imgpatch(old, patch):
    """Apply an IMGDIFF2 patch (chunks: normal, deflate, raw)."""
    patch = memoryview(patch)
    if bytes(patch[:8]) != b"IMGDIFF2":
        raise RebuildError("not an IMGDIFF2 patch")

    def i32(p):
        return int.from_bytes(patch[p:p + 4], "little", signed=True)

    def i64(p):
        return int.from_bytes(patch[p:p + 8], "little", signed=True)

    count = i32(8)
    pos = 12
    out = []
    for _ in range(count):
        kind = i32(pos)
        pos += 4
        if kind == 0:  # CHUNK_NORMAL
            start, length, poff = i64(pos), i64(pos + 8), i64(pos + 16)
            pos += 24
            out.append(bspatch(old[start:start + length], patch[poff:]))
        elif kind == 3:  # CHUNK_RAW
            length = i32(pos)
            pos += 4
            out.append(bytes(patch[pos:pos + length]))
            pos += length
        elif kind == 2:  # CHUNK_DEFLATE
            start, length, poff, expanded, target = (i64(pos + 8 * k) for k in range(5))
            pos += 40
            level, method, wbits, memlevel, strategy = (i32(pos + 4 * k) for k in range(5))
            pos += 20
            src = zlib.decompressobj(-15).decompress(old[start:start + length])
            if len(src) != expanded:
                raise RebuildError("deflate chunk: unexpected expanded size")
            tgt = bspatch(src, patch[poff:])
            if len(tgt) != target:
                raise RebuildError("deflate chunk: unexpected target size")
            c = zlib.compressobj(level, method, wbits, memlevel, strategy)
            out.append(c.compress(tgt) + c.flush())
        else:
            raise RebuildError(f"unknown imgdiff chunk type {kind}")
    return b"".join(out)


def apply_patch(old, patch):
    head = bytes(patch[:8])
    if head == b"IMGDIFF2":
        return imgpatch(old, patch)
    return bspatch(old, patch)


# ---------------------------------------------------------------- transfer lists

def parse_ranges(s):
    nums = [int(x) for x in s.split(",")]
    if nums[0] != len(nums) - 1 or nums[0] % 2:
        raise RebuildError(f"bad range set {s[:60]}")
    return list(zip(nums[1::2], nums[2::2]))


def range_blocks(rs):
    return sum(b - a for a, b in rs)


class NewData:
    """Sequential reader of *.new.dat or *.new.dat.br."""

    def __init__(self, path):
        if path.endswith(".br"):
            self.proc = subprocess.Popen(["brotli", "-d", "-c", path], stdout=subprocess.PIPE)
            self.f = self.proc.stdout
        else:
            self.proc = None
            self.f = open(path, "rb")

    def read(self, n):
        data = self.f.read(n)
        if len(data) != n:
            raise RebuildError("new data stream ended early")
        return data

    def close(self):
        rest = self.f.read(1)
        self.f.close()
        if self.proc:
            self.proc.wait()
        if rest:
            raise RebuildError("new data stream has unused bytes")


class Image:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)

    def read(self, rs):
        out = bytearray()
        for a, b in rs:
            chunk = os.pread(self.fd, (b - a) * BS, a * BS)
            if len(chunk) != (b - a) * BS:
                raise RebuildError(f"read past end of image at block {a}")
            out += chunk
        return bytes(out)

    def write(self, rs, data):
        p = 0
        for a, b in rs:
            n = (b - a) * BS
            os.pwrite(self.fd, data[p:p + n], a * BS)
            p += n
        if p != len(data):
            raise RebuildError("write size does not match ranges")

    def close(self):
        os.close(self.fd)


def apply_transfer_list(img_path, tl_text, new_path, patch_path):
    lines = tl_text.splitlines()
    version = int(lines[0])
    if version < 3:
        raise RebuildError(f"transfer list version {version} not supported")
    img = Image(img_path)
    new = NewData(new_path) if new_path else None
    patch_data = open(patch_path, "rb").read() if patch_path else b""
    stash = {}
    counts = {}

    def place(buf, rs, data):
        p = 0
        for a, b in rs:
            n = (b - a) * BS
            buf[a * BS:a * BS + n] = data[p:p + n]
            p += n

    def load_src(tok):
        buf = bytearray(int(tok[0]) * BS)
        rest = tok[2:]
        if tok[1] != "-":
            data = img.read(parse_ranges(tok[1]))
            if rest and ":" not in rest[0]:
                place(buf, parse_ranges(rest[0]), data)
                rest = rest[1:]
            else:
                buf[:len(data)] = data
        for item in rest:
            sid, rs = item.split(":", 1)
            if sid not in stash:
                raise RebuildError(f"missing stash {sid}")
            place(buf, parse_ranges(rs), stash[sid])
        return bytes(buf)

    for n, line in enumerate(lines[4:], 5):
        tok = line.split()
        if not tok:
            continue
        cmd = tok[0]
        counts[cmd] = counts.get(cmd, 0) + 1
        try:
            if cmd == "new":
                rs = parse_ranges(tok[1])
                img.write(rs, new.read(range_blocks(rs) * BS))
            elif cmd in ("zero", "erase"):
                rs = parse_ranges(tok[1])
                img.write(rs, bytes(range_blocks(rs) * BS))
            elif cmd == "stash":
                data = img.read(parse_ranges(tok[2]))
                if sha1(data) != tok[1]:
                    raise RebuildError("stash source hash mismatch")
                stash[tok[1]] = data
            elif cmd == "free":
                stash.pop(tok[1], None)
            elif cmd == "move":
                tgt = parse_ranges(tok[2])
                src = load_src(tok[3:])
                if sha1(src) != tok[1]:
                    raise RebuildError("move source hash mismatch")
                img.write(tgt, src)
            elif cmd in ("bsdiff", "imgdiff"):
                off, length = int(tok[1]), int(tok[2])
                src_hash, tgt_hash = tok[3], tok[4]
                tgt = parse_ranges(tok[5])
                src = load_src(tok[6:])
                if sha1(src) != src_hash:
                    raise RebuildError(f"{cmd} source hash mismatch")
                patch = memoryview(patch_data)[off:off + length]
                out = bspatch(src, patch) if cmd == "bsdiff" else imgpatch(src, patch)
                if len(out) != range_blocks(tgt) * BS or sha1(out) != tgt_hash:
                    raise RebuildError(f"{cmd} target hash mismatch")
                img.write(tgt, out)
            else:
                raise RebuildError(f"unsupported command {cmd}")
        except RebuildError as e:
            raise RebuildError(f"{os.path.basename(img_path)}: line {n} ({cmd}): {e}") from None
    if new:
        new.close()
    img.close()
    return counts


# ---------------------------------------------------------------- packages

RE_TARGET = re.compile(r'ui_print\("Target: ([^"]+)"\)')
RE_SOURCE = re.compile(r'ui_print\("Source: ([^"]+)"\)')
RE_BIU = re.compile(r'block_image_update\(map_partition\("(\w+)"\), package_extract_file\("([^"]+)"\), "([^"]+)", "([^"]+)"\)')
RE_UPDATE_DP = re.compile(r'update_dynamic_partitions\(package_extract_file\("([^"]+)"\)\)')
RE_RANGE_SHA1 =re.compile(r'range_sha1\(map_partition\("(\w+)"\), "([\d,]+)"\) == "([0-9a-f]{40})"')
RE_EXTRACT = re.compile(r'package_extract_file\("([^"]+)", "/dev/block/bootdevice/by-name/(\w+)"\)')
RE_PATCH = re.compile(r'(?m)^\s*patch_partition\((.*?)package_extract_file\("([^"]+)"\)\)', re.S)
RE_EMMC = re.compile(r'by-name/(\w+)"?,?\s*"?:(\d+):([0-9a-f]{40})')


def apply_op_list(text, sizes, images_dir):
    for line in text.splitlines():
        tok = line.split()
        if not tok or tok[0].startswith("#"):
            continue
        op = tok[0]
        if op == "remove_all_groups":
            for name in list(sizes):
                os.remove(os.path.join(images_dir, name + ".img"))
                del sizes[name]
        elif op == "add":
            sizes[tok[1]] = 0
            open(os.path.join(images_dir, tok[1] + ".img"), "wb").close()
        elif op == "remove":
            os.remove(os.path.join(images_dir, tok[1] + ".img"))
            del sizes[tok[1]]
        elif op == "resize":
            sizes[tok[1]] = int(tok[2])
            os.truncate(os.path.join(images_dir, tok[1] + ".img"), int(tok[2]))
        elif op in ("add_group", "resize_group", "remove_group", "move"):
            pass
        else:
            raise RebuildError(f"unknown dynamic partition op {op}")


def process_package(zip_path, work, images_dir, sizes, state):
    name = os.path.basename(zip_path)
    pkg_dir = os.path.join(work, "pkg", os.path.splitext(name)[0][:60])
    shutil.rmtree(pkg_dir, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(pkg_dir)
    script = open(os.path.join(pkg_dir, "META-INF/com/google/android/updater-script")).read()

    target = RE_TARGET.search(script).group(1)
    source = RE_SOURCE.search(script)
    log(f"== {name}")
    log(f"   target {target}")
    if source:
        if source.group(1) != state.get("fingerprint"):
            raise RebuildError(f"package expects {source.group(1)}, images are {state.get('fingerprint')}")
        # Source checks the device runs before changing anything.
        for part, rs, want in RE_RANGE_SHA1.findall(script):
            got = sha1(Image(os.path.join(images_dir, part + ".img")).read(parse_ranges(rs)))
            if got != want:
                raise RebuildError(f"{part}: range_sha1 source check failed")
            log(f"   {part}: source check ok")
    elif state.get("fingerprint"):
        raise RebuildError("full package given after the first one")

    # Follow the script order: partitions that shrink are patched before the
    # dynamic partition metadata update, the others after it.
    steps = [(m.start(), m.groups()) for m in RE_BIU.finditer(script)]
    m = RE_UPDATE_DP.search(script)
    if m:
        steps.append((m.start(), None))
    for _, step in sorted(steps, key=lambda s: s[0]):
        if step is None:
            apply_op_list(open(os.path.join(pkg_dir, m.group(1))).read(), sizes, images_dir)
            continue
        part, tl, new, patch = step
        counts = apply_transfer_list(
            os.path.join(images_dir, part + ".img"),
            open(os.path.join(pkg_dir, tl)).read(),
            os.path.join(pkg_dir, new),
            os.path.join(pkg_dir, patch))
        summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        log(f"   {part}: {sizes[part]} B, {summary}")

    for src, part in RE_EXTRACT.findall(script):
        shutil.copyfile(os.path.join(pkg_dir, src), os.path.join(images_dir, part + ".img"))
        log(f"   {part}: written from {src}")

    for args, patch_file in RE_PATCH.findall(script):
        refs = RE_EMMC.findall(args)
        if len(refs) != 2:
            raise RebuildError(f"cannot parse patch_partition for {patch_file}")
        (part, tsize, thash), (_, ssize, shash) = refs
        path = os.path.join(images_dir, part + ".img")
        old = open(path, "rb").read()
        if sha1(old[:int(ssize)]) != shash:
            raise RebuildError(f"{part}: source hash mismatch before patch")
        out = apply_patch(old[:int(ssize)], open(os.path.join(pkg_dir, patch_file), "rb").read())
        if len(out) != int(tsize) or sha1(out) != thash:
            raise RebuildError(f"{part}: target hash mismatch after patch")
        with open(path, "wb") as f:
            f.write(out)
        log(f"   {part}: patched, sha1 {thash} ok")

    state["fingerprint"] = target
    shutil.rmtree(pkg_dir)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", required=True, help="scratch directory (several GB)")
    ap.add_argument("--out", required=True, help="final directory, must not exist")
    ap.add_argument("packages", nargs="+", help="full package first, then incrementals in order")
    a = ap.parse_args()

    if os.path.exists(a.out):
        sys.exit(f"{a.out} already exists")
    os.makedirs(a.work, exist_ok=True)
    load_lib(a.work)
    images_dir = os.path.join(a.work, "images")
    shutil.rmtree(images_dir, ignore_errors=True)
    os.makedirs(images_dir)

    sizes, state = {}, {}
    try:
        for p in a.packages:
            process_package(os.path.abspath(p), a.work, images_dir, sizes, state)
    except RebuildError as e:
        sys.exit(f"ERROR: {e}")

    os.makedirs(a.out)
    rows = []
    for fn in sorted(os.listdir(images_dir)):
        shutil.move(os.path.join(images_dir, fn), os.path.join(a.out, fn))
        data = open(os.path.join(a.out, fn), "rb").read()
        rows.append((fn, len(data), hashlib.sha1(data).hexdigest(), hashlib.sha256(data).hexdigest()))
    with open(os.path.join(a.out, "SHA256SUMS"), "w") as f:
        for fn, _, _, h in rows:
            f.write(f"{h}  {fn}\n")
    with open(os.path.join(a.out, "MANIFEST.txt"), "w") as f:
        f.write(f"fingerprint\t{state['fingerprint']}\n")
        f.write("packages\t" + " ".join(os.path.basename(p) for p in a.packages) + "\n\n")
        f.write("file\tsize\tsha1\tsha256\n")
        for row in rows:
            f.write("\t".join(str(x) for x in row) + "\n")
    log(f"done: {state['fingerprint']}")
    log(f"images in {a.out}")


if __name__ == "__main__":
    main()
