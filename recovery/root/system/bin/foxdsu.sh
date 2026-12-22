#!/system/bin/sh
# 1. 启动解密期：仅当 /metadata/gsi/dsu 实际存在时，临时用 tmpfs 遮罩残留 DSU 标记，
#    使 fs_mgr 不受 /metadata/gsi/dsu/active 干扰，正常按原厂 keydirectory 解密 /data。
# 2. 初始化完成后（orangefox.postinit.status=1 且 /data 已挂载或已完成解密/未加密）：
#    立即卸载 /metadata/gsi/dsu 并清理非活动槽位动态分区映射（如 _a 槽位下的 system_b），
#    确保 GUI 内 Format Data 卸载 /metadata 与 libsnapshot 检查合并状态一次通过。

i=0
while [ $i -lt 4000 ]; do
    if grep -q ' /metadata ' /proc/mounts; then
        if [ -e /metadata/gsi/dsu ] && ! grep -q ' /metadata/gsi/dsu ' /proc/mounts; then
            mount -t tmpfs tmpfs /metadata/gsi/dsu 2>/dev/null
        fi
    fi
    if [ "$(getprop orangefox.postinit.status)" = "1" ]; then
        if grep -q ' /data ' /proc/mounts || [ "$(getprop twrp.decrypt.done)" = "true" ] || [ "$(getprop ro.crypto.state)" = "unencrypted" ]; then
            break
        fi
    fi
    i=$((i+1))
    sleep 0.02
done

if grep -q ' /metadata/gsi/dsu ' /proc/mounts; then
    umount -l /metadata/gsi/dsu 2>/dev/null
fi

slot="$(getprop ro.boot.slot_suffix)"
if [ "$slot" = "_a" ]; then
    inactive="_b"
elif [ "$slot" = "_b" ]; then
    inactive="_a"
else
    inactive=""
fi

if [ -n "$inactive" ]; then
    for p in odm_dlkm product system system_ext vendor vendor_dlkm; do
        if [ -e "/dev/block/mapper/${p}${inactive}" ]; then
            dmctl delete "${p}${inactive}" >/dev/null 2>&1
        fi
    done
fi

exit 0
