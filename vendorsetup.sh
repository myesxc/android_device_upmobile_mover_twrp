#
# This file is part of the OrangeFox Recovery Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

FDEVICE="mover"

fox_get_target_device() {
    local chkdev
    chkdev=$(echo "$BASH_SOURCE" | grep -w "$FDEVICE")
    if [ -n "$chkdev" ]; then
        FOX_BUILD_DEVICE="$FDEVICE"
    else
        chkdev=$(set | grep BASH_ARGV | grep -w "$FDEVICE")
        [ -n "$chkdev" ] && FOX_BUILD_DEVICE="$FDEVICE"
    fi
}

if [ -z "$1" ] && [ -z "$FOX_BUILD_DEVICE" ]; then
    fox_get_target_device
fi

if [ "$1" = "$FDEVICE" ] || [ "$FOX_BUILD_DEVICE" = "$FDEVICE" ]; then
    if [ -z "$BASH_VERSION" ]; then
        echo "ERROR! This script requires bash. Run '/bin/bash' and build again."
        return 1 2>/dev/null || exit 1
    fi

    if [ -f "$HOME/Magisk/Magisk.zip" ]; then
        export FOX_USE_SPECIFIC_MAGISK_ZIP="$HOME/Magisk/Magisk.zip"
    fi

    export FOX_VIRTUAL_AB_DEVICE=1
    export FOX_ENABLE_APP_MANAGER=1
    export FOX_RECOVERY_SYSTEM_PARTITION="/dev/block/mapper/system"
    export FOX_RECOVERY_VENDOR_PARTITION="/dev/block/mapper/vendor"
    export FOX_RECOVERY_VENDOR_BOOT_PARTITION="/dev/block/by-name/vendor_boot"
    export FOX_VENDOR_BOOT_RECOVERY=1
    export FOX_USE_BASH_SHELL=1
    export FOX_ASH_IS_BASH=1
    export FOX_USE_TAR_BINARY=1
    export FOX_USE_LZ4_BINARY=1
    export FOX_USE_SED_BINARY=1
    export FOX_USE_XZ_UTILS=1
    export FOX_USE_ZSTD_BINARY=1
    export FOX_USE_NANO_EDITOR=1
    export FOX_USE_UPDATED_MAGISKBOOT=1
    export FOX_USE_DATE_BINARY=1
    export FOX_TARGET_DEVICES="mover"
    export TARGET_DEVICE_ALT="Mover_Edition"
    export FOX_INSTALLER_DISABLE_AUTOREBOOT=1
    export FOX_DELETE_AROMAFM=1
    export FOX_MAINTAINER_PATCH_VERSION="${FOX_MAINTAINER_PATCH_VERSION:-6}"
    export FOX_VARIANT="A14"
fi
