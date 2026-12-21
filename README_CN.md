# Up_Mobile Mover Edition (`mover` / `Mover_Edition`) — 原生 OrangeFox (`fox_12.1`) 设备树

本仓库用于为 **Up_Mobile Mover Edition**（联发科 MT6895 / 天玑 8200，Android 14，`vendor_boot` Header v4）从源码原生编译 **OrangeFox Recovery R11.3 (`fox_12.1`)**。

## 已整合的实机验证修复（对应移植版 v12–v17）

- **FBEv2 + Metadata 解密（TrustKernel TEE）**：
  - 使用原机 TrustKernel `teed` + `keymint-service.trustkernel`（AIDL V1）+ `gatekeeper.trustkernel.so` + `libteec.so`。
  - 移除导致 `libkm_compat.so` 崩溃的遗留 Keymaster 4.0/4.1 HIDL 清单与预置旧版 `keystore2`，采用 `fox_12.1` 原生编译的 `keystore2` 并在 `vendor.keymint-trustkernel` 就绪后启动。
  - 原生 `fox_12.1` `init` 支持 `install_keyring` 创建 `fscrypt` 会话 keyring；保留 `foxdsu.sh` + `metadata-mask.fstab` 在内存中遮蔽遗留 `/metadata/gsi/dsu` 标记。
  - 安全补丁级别对齐原厂 `2024-11-05`，避免触发 KeyMint 密钥版本强制升级影响主系统开机。
- **触摸与防变砖保护**：
  - `lib/modules/modules.load` 与 `modules.load.recovery` 严格保持原厂列表（**不含** `icnl9922c.ko`，防止正常启动时与系统触控驱动冲突导致无限重启）；仅在 `init.recovery.mt6895.rc` 进入 recovery 时 `insmod /lib/modules/icnl9922c.ko`。
- **界面显示与无卡顿响应**：
  - 像素格式修正为原机面板所需的 `RGBX_8888`（1080×2460）。
  - 关闭小米专有的 `TW_SUPPORT_INPUT_AIDL_HAPTICS`（`IVibrator/vibratorfeature`），从源码层消除每次点击/输入 PIN 码 5 秒的同步服务等待延迟。
- **USB / MTP 与持久存储**：
  - 在 `init.recovery.usb.rc` 中无冲突补齐 `ffs.mtp` FunctionFS 挂载、`MSFT100` OS 描述符、`f2/f3` 链接清理及 `sys.usb.ffs.mtp.ready=1` 绑定等待。
  - 使用真实分区挂载（无实验性 RAM-COW 隔离），支持内部存储持久备份与刷机；`userdata` 去除开机强制 `check`（避免每次进 recovery 卡 60 秒 `fsck.f2fs`），`nvdata`/`nvcfg` 默认只读挂载保护。

## GitHub Actions 云端编译步骤

1. 在 GitHub 上新建一个 **Public（公开）仓库**（公开仓库使用 GitHub Actions 免计费且不限构建时长）。
2. 在本目录推送代码到该仓库：
   ```bash
   git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
   git push -u origin fox_12.1
   ```
3. 打开 GitHub 仓库页面 → **Actions** → 左侧点击 **Build OrangeFox Recovery (fox_12.1)** → 右侧点击 **Run workflow** 启动编译（约 50–70 分钟）。
4. 编译完成后，可在 **Releases**（或该次 Action 运行页面的 **Artifacts**）下载 `vendor_boot.img`、`OrangeFox-*.zip` 与 `SHA256SUMS.txt`。

## 刷入方法

```bash
fastboot flash vendor_boot_a vendor_boot.img
fastboot reboot recovery
```
