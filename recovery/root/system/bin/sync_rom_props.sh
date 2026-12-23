#!/system/bin/sh
# Sync ro.build.version.release and ro.build.version.security_patch from the
# active slot's installed system/build.prop BEFORE vendor.keymint-trustkernel
# starts. This prevents TrustKernel KeyMint TEE return -33 (INVALID_KEY_BLOB)
# when decrypting /metadata and FBEv2 keys created by newer Android 15/16/17+ ROMs.

finish() {
    setprop vendor.mover.rom_props_synced 1
}
trap finish EXIT

SLOT="$(getprop ro.boot.slot_suffix)"
SYS_DEV=""

i=0
while [ $i -lt 50 ]; do
    for cand in \
        "/dev/block/mapper/system${SLOT}" \
        "/dev/block/mapper/system" \
        "/dev/block/by-name/system${SLOT}" \
        "/dev/block/by-name/system"; do
        if [ -b "$cand" ]; then
            SYS_DEV="$cand"
            break 2
        fi
    done
    i=$((i + 1))
    sleep 0.1
done

if [ -z "$SYS_DEV" ]; then
    echo "sync_rom_props: system block device not found, keeping stock defaults" > /dev/kmsg 2>/dev/null
    exit 0
fi

MNT_DIR="/tmp/rom_sys_probe"
mkdir -p "$MNT_DIR" 2>/dev/null

MOUNTED=0
if mount -t ext4 -o ro,noload "$SYS_DEV" "$MNT_DIR" 2>/dev/null || \
   mount -t erofs -o ro "$SYS_DEV" "$MNT_DIR" 2>/dev/null || \
   mount -o ro "$SYS_DEV" "$MNT_DIR" 2>/dev/null; then
    MOUNTED=1
fi

if [ "$MOUNTED" -ne 1 ]; then
    rmdir "$MNT_DIR" 2>/dev/null
    echo "sync_rom_props: unable to mount $SYS_DEV ro, keeping stock defaults" > /dev/kmsg 2>/dev/null
    exit 0
fi

PROP_FILE=""
for pf in "$MNT_DIR/system/build.prop" "$MNT_DIR/build.prop"; do
    if [ -f "$pf" ]; then
        PROP_FILE="$pf"
        break
    fi
done

REL=""
PATCH=""
if [ -n "$PROP_FILE" ]; then
    REL="$(grep -m 1 '^ro\.build\.version\.release=' "$PROP_FILE" | cut -d= -f2- | tr -d '\r ')"
    if [ -z "$REL" ]; then
        REL="$(grep -m 1 '^ro\.system\.build\.version\.release=' "$PROP_FILE" | cut -d= -f2- | tr -d '\r ')"
    fi
    PATCH="$(grep -m 1 '^ro\.build\.version\.security_patch=' "$PROP_FILE" | cut -d= -f2- | tr -d '\r ')"
    if [ -z "$PATCH" ]; then
        PATCH="$(grep -m 1 '^ro\.system\.build\.version\.security_patch=' "$PROP_FILE" | cut -d= -f2- | tr -d '\r ')"
    fi
fi

umount "$MNT_DIR" 2>/dev/null || umount -l "$MNT_DIR" 2>/dev/null
rmdir "$MNT_DIR" 2>/dev/null

RESETPROP=""
for rp in /system/bin/resetprop /sbin/resetprop; do
    if [ -x "$rp" ]; then
        RESETPROP="$rp"
        break
    fi
done

if [ -z "$RESETPROP" ]; then
    exit 0
fi

case "$REL" in
    [0-9]* )
        "$RESETPROP" ro.build.version.release "$REL" 2>/dev/null
        ;;
esac

case "$PATCH" in
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] )
        "$RESETPROP" ro.build.version.security_patch "$PATCH" 2>/dev/null
        ;;
esac

echo "sync_rom_props: synced release=${REL:-default} security_patch=${PATCH:-default} from $SYS_DEV" > /dev/kmsg 2>/dev/null
exit 0
