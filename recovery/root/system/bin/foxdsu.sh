#!/system/bin/sh
# 纯内存看门狗：/metadata 一旦被挂载（不管是我们抢挂的还是 OF 挂的），
# 立刻用 tmpfs 盖掉遗留 DSU 标记目录 /metadata/gsi/dsu，使 fs_mgr 的
# /metadata/gsi/dsu/active 探测失败，metadata 密钥目录回落到 keydirectory 原值 → …/key
# 只涉及内存挂载，不写任何分区；重启即完全消失。
i=0
while [ $i -lt 4000 ]; do
    if grep -q ' /metadata ' /proc/mounts; then
        if ! grep -q ' /metadata/gsi/dsu ' /proc/mounts; then
            mount -t tmpfs tmpfs /metadata/gsi/dsu 2>/dev/null
        fi
    fi
    i=$((i+1))
    sleep 0.02
done
exit 0
