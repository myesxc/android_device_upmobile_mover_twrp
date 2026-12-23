#!/usr/bin/env python3
"""Patch TWRP/OrangeFox libfscrypt EnsurePolicy() to tolerate unencrypted non-empty /data/media/*."""
import os
import pathlib
import re
import sys


def patch_fscrypt_source(src: str):
    if "Allowing unencrypted non-empty media dir in recovery" in src:
        return src, 1
    repl = (
        "if (errno == ENOTEMPTY) {\n"
        "        log_ls(directory.c_str());\n"
        '        if (directory.rfind("/data/media/", 0) == 0) {\n'
        '            LOG(INFO) << "Allowing unencrypted non-empty media dir in recovery: " << directory;\n'
        "            return true;\n"
        "        }\n"
        "    }"
    )
    pat_braced = r"if\s*\(\s*errno\s*==\s*ENOTEMPTY\s*\)\s*\{\s*log_ls\s*\(\s*directory\.c_str\(\)\s*\)\s*;\s*\}"
    new_src, n = re.subn(pat_braced, lambda _m: repl, src, count=1)
    if n == 0:
        pat_unbraced = r"if\s*\(\s*errno\s*==\s*ENOTEMPTY\s*\)\s*log_ls\s*\(\s*directory\.c_str\(\)\s*\)\s*;"
        new_src, n = re.subn(pat_unbraced, lambda _m: repl, src, count=1)
    return new_src, n


def self_test():
    s1 = "bool EnsurePolicy() {\n    if (errno == ENOTEMPTY) {\n        log_ls(directory.c_str());\n    }\n    return false;\n}\n"
    s2 = "bool EnsurePolicy() {\n    if (errno == ENOTEMPTY)\n        log_ls(directory.c_str());\n    return false;\n}\n"
    for idx, s in enumerate((s1, s2), 1):
        out, n = patch_fscrypt_source(s)
        assert n == 1, f"Self-test {idx} did not match!"
        assert out.count("{") == out.count("}"), f"Unbalanced braces in self-test {idx}: {out}"
    print("[OK] patch_fscrypt.py self-test passed!")


def main():
    if "--self-test" in sys.argv:
        self_test()
        return

    fox_root = os.environ.get("FOX_ROOT", "")
    branch = os.environ.get("MANIFEST_BRANCH", "12.1")
    assert fox_root, "FOX_ROOT environment variable is empty!"
    fox_src = pathlib.Path(fox_root) / f"fox_{branch}"
    print(f"[INFO] Scanning for libfscrypt under {fox_src}")

    candidates = [
        fox_src / "vendor/twrp/libfscrypt/fscrypt.cpp",
        fox_src / "bootable/recovery/crypto/fscrypt/fscrypt.cpp",
        fox_src / "system/extras/libfscrypt/fscrypt.cpp",
    ]
    for extra in fox_src.glob("**/libfscrypt/fscrypt.cpp"):
        if "/out/" not in extra.as_posix() and extra not in candidates:
            candidates.append(extra)

    patched = 0
    for fp in candidates:
        if not fp.is_file():
            continue
        print(f"[INFO] Found candidate: {fp}")
        src = fp.read_text(encoding="utf-8")
        new_src, n = patch_fscrypt_source(src)
        if n == 1:
            if new_src != src:
                fp.write_text(new_src, encoding="utf-8")
            print(f"[OK] Patched EnsurePolicy in {fp}")
            idx = new_src.find("Allowing unencrypted non-empty media dir")
            print(new_src[max(0, idx - 160):min(len(new_src), idx + 220)])
            patched += 1
        else:
            print(f"[WARN] EnsurePolicy ENOTEMPTY pattern did not match in {fp}")

    assert patched >= 1, f"Failed to patch EnsurePolicy in libfscrypt under {fox_src}!"


if __name__ == "__main__":
    main()
