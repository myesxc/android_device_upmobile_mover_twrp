#!/usr/bin/env python3
"""Static & post-build verifier for Up_Mobile Mover Edition OrangeFox device tree."""
import argparse
import os
import struct
import sys
from pathlib import Path


def parse_elf_needed(data: bytes):
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2:
        return []
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<2H", data, 54)
    loads, dyn = [], None
    for i in range(e_phnum):
        pt, pf, po, pv, pp, pfs, pms, pa = struct.unpack_from("<2I6Q", data, e_phoff + i * e_phentsize)
        if pt == 1:
            loads.append((pv, pfs, po))
        elif pt == 2:
            dyn = (po, pfs)
    if not dyn:
        return []
    needed, strtab = [], None
    for off in range(dyn[0], dyn[0] + dyn[1], 16):
        dt, dv = struct.unpack_from("<qQ", data, off)
        if dt == 0:
            break
        elif dt == 1:
            needed.append(dv)
        elif dt == 5:
            strtab = dv
    if strtab is None:
        return []
    foff = next((fo + (strtab - va) for va, fs, fo in loads if va <= strtab < va + fs), None)
    if foff is None:
        return []
    res = []
    for n in needed:
        end = data.find(b"\x00", foff + n)
        res.append(data[foff + n:end].decode("utf-8", errors="replace"))
    return res


def check_tree(tree_dir: Path):
    root = tree_dir / "recovery/root"
    assert (tree_dir / "prebuilt/dtb").stat().st_size == 313681, "DTB size mismatch!"
    bc = (tree_dir / "BoardConfig.mk").read_text(encoding="utf-8")
    assert "TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888" in bc, "Pixel format must be RGBX_8888 (DRM_FORMAT_XBGR8888)!"
    rc_mtk = (root / "init.recovery.mt6895.rc").read_text(encoding="utf-8")
    assert "on property:twrp.modules.loaded=true" not in rc_mtk and "start teed-recovery" in rc_mtk, "teed-recovery must start in post-fs without waiting for twrp.modules.loaded!"
    assert "TW_SUPPORT_INPUT_AIDL_HAPTICS :=" not in bc, "Blocking Xiaomi haptics macro must stay disabled!"
    assert "PLATFORM_SECURITY_PATCH := 2024-11-05" in bc, "Security patch must match stock 2024-11-05!"

    dm = (tree_dir / "device.mk").read_text(encoding="utf-8")
    assert "miui_releasekey" not in dm, "Missing miui_releasekey still referenced in device.mk!"
    assert "mi_ext" not in dm, "Xiaomi mi_ext partition still in device.mk!"

    icpp = (tree_dir / "init/init_mover.cpp").read_text(encoding="utf-8")
    assert "Redmi" not in icpp and "Xiaomi" not in icpp and "pearl" not in icpp, "Xiaomi pearl props leaked in init_mover.cpp!"
    assert "Mover_Edition" in icpp and "2024-11-05" in icpp

    for ml in ["lib/modules/modules.load", "lib/modules/modules.load.recovery"]:
        content = (root / ml).read_text(encoding="utf-8")
        assert "icnl9922c.ko" not in content, f"CRITICAL: icnl9922c.ko found in {ml} (normal bootloop risk)!"

    assert (root / "lib/modules/icnl9922c.ko").is_file(), "Missing icnl9922c.ko!"
    assert (root / "system/lib64/libteec.so").is_file(), "Missing TrustKernel libteec.so!"
    assert not (root / "system/bin/keystore2").exists(), "Prebuilt A14 keystore2 should not shadow fox_12.1 keystore2!"
    assert not (root / "system/etc/vintf/manifest/android.hardware.keymaster@4.1-hidl.xml").exists(), "Legacy keymaster 4.1 HIDL XML must not exist!"

    for exec_rel in [
        "system/bin/busybox",
        "system/bin/foxdsu.sh",
        "system/bin/sync_rom_props.sh",
        "system/bin/teed",
        "system/bin/vendor_watchdog",
        "system/bin/hw/android.hardware.gatekeeper@1.0-service",
        "system/bin/hw/android.hardware.security.keymint-service.trustkernel",
    ]:
        p = root / exec_rel
        assert p.is_file() and os.access(p, os.X_OK), f"{exec_rel} missing or not executable!"

    oversized = [p for p in tree_dir.rglob("*") if ".git" not in p.parts and p.is_file() and p.stat().st_size >= 95 * 1024 * 1024]
    assert not oversized, f"Files >= 95MB block GitHub push: {oversized}"
    usb_rc = (root / "init.recovery.usb.rc").read_text(encoding="utf-8")
    assert "0x4EE2" in usb_rc and "0xFF48" not in usb_rc, "USB MTP+ADB must use Google composite PID 0x4EE2!"
    tflags = (root / "system/etc/twrp.flags").read_text(encoding="utf-8")
    assert "Mount_In_TWRP" not in tflags and "/init_boot" in tflags, "twrp.flags must include /init_boot without Mount_In_TWRP!"
    for ln in tflags.splitlines():
        if ln.strip().startswith("/logo"):
            assert "slotselect" not in ln, "/logo is non-slotted and must not carry slotselect!"
    fox_mk = (root.parent.parent / "fox_mover.mk").read_text(encoding="utf-8")
    for ln in fox_mk.splitlines():
        s = ln.strip()
        if s.startswith(("OF_DEFAULT_TIMEZONE", "OF_QUICK_BACKUP_LIST", "OF_MAINTAINER")):
            assert '"' not in s, f"Makefile variable must not contain literal quotes (orangefox.mk wraps CFLAGS): {s}"
    for ln in tflags.splitlines():
        s_ln = ln.strip()
        if s_ln.startswith("/system_root"):
            assert "flashimg=1" not in s_ln, "/system_root (ext4) must not carry flashimg=1 (use /system_image emmc)!"
    assert "/system_image" in tflags and "/dev/block/mapper/system" in tflags, "Missing emmc /system_image flash target in twrp.flags!"
    foxdsu_txt = (root / "system/bin/foxdsu.sh").read_text(encoding="utf-8")
    assert "umount -l /metadata/gsi/dsu" in foxdsu_txt and "dmctl delete" in foxdsu_txt, "foxdsu.sh must auto-unmount /metadata/gsi/dsu and clean inactive-slot super dm mappings!"
    assert "start sync-rom-props" in rc_mtk and "on property:vendor.mover.rom_props_synced=1" in rc_mtk, "Pre-KeyMint sync-rom-props chain missing in init.recovery.mt6895.rc!"
    for patcher in ["tools/patch_fscrypt.py", "tools/patch_super_autoresize.py"]:
        pp = tree_dir / patcher
        assert pp.is_file() and os.access(pp, os.X_OK), f"{patcher} missing or not executable!"
    print("[OK] Static device tree verification passed!")


def check_built_root(built_root: Path):
    libs = {p.name for p in built_root.rglob("*.so") if "first_stage_ramdisk" not in p.parts}
    targets = [
        "system/bin/teed",
        "system/bin/hw/android.hardware.security.keymint-service.trustkernel",
        "system/bin/hw/android.hardware.gatekeeper@1.0-service",
        "system/lib64/hw/gatekeeper.trustkernel.so",
        "system/bin/keystore2",
        "system/bin/recovery",
    ]
    missing_any = False
    for rel in targets:
        fp = built_root / rel
        if not fp.is_file():
            print(f"[WARN] {rel} not found in {built_root}")
            continue
        needed = parse_elf_needed(fp.read_bytes())
        miss = [x for x in needed if x not in libs]
        print(f"[ELF] {rel}: needed={len(needed)} missing={miss}")
        if miss:
            missing_any = True
    if missing_any:
        sys.exit("ERROR: Missing shared library dependencies in built recovery/root!")
    print("[OK] Built recovery/root ELF dependency check passed!")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--built-root", type=Path, default=None)
    args = ap.parse_args()
    check_tree(args.tree)
    if args.built_root is not None and args.built_root.is_dir():
        check_built_root(args.built_root)


if __name__ == "__main__":
    main()
