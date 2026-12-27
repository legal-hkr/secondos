# Porting SecondOS to another watch

SecondOS is plain AOSP 11 on top of a watch’s own kernel and `vendor` partition, which is how Android’s Treble allows a system to be replaced. A port is therefore small: a device repository with a few files that describe the watch, and one profile in the launcher. This guide is based on the port to the Montblanc Summit 3 (`bluefish`), written as steps for the next watch.

No other watch has been ported yet, so expect to run into things this guide doesn’t cover.

## Which watches can work

- **Wear OS 3 on Android 11** with a `vendor` partition of API level 30. SecondOS is Android 11; a vendor partition from a newer Android won’t work with it. Check `ro.vendor.build.version.sdk` and `ro.product.first_api_level`.
- **A bootloader that can be unlocked** (`fastboot flashing get_unlock_ability` returns 1) and opened with the buttons alone.
- **Dynamic partitions** (`super`) that contain `system`, `system_ext` and `product`, and a recovery that provides fastbootd. The Summit 3 has no A/B partitions, and a watch that has them is untested.
- **The stock images of the exact version the watch runs**, so that you can go back. Don’t start without them.
- **A 32-bit system with a 64-bit binder**, like the Summit 3. Other combinations are set in `BoardConfig.mk`, but are untested.

## 1. Get to know the watch before flashing anything

While the watch still runs Wear OS, turn on ADB, then collect and keep:

- **Properties**: `adb shell getprop`, above all the firmware version, `ro.boot.vbmeta.digest`, `ro.sf.lcd_density`, `ro.product.cpu.abilist` and `ro.vndk.version`.
- **Partitions**: `adb reboot bootloader`, then `fastboot getvar all` (the bootloader’s list, `unlocked`, `get_unlock_ability`). Run it again later in fastbootd for the logical partitions and the size of `super`.
- **System files** that SecondOS has to provide once the stock `system`, `system_ext` and `product` are gone: `/system/usr/idc`, `/system/usr/keylayout`, the hardware features in `/system/etc/permissions` and `/product/etc/permissions` (`pm list features`) and the SELinux policy in `/system_ext/etc/selinux`.
- **The framework’s values** for the screen, from the stock `framework-res.apk`: the automatic brightness curve, the dim and doze brightness, and whether the screen is round.
- **Input devices**: `adb shell getevent -lp`, and the key codes that the buttons and the crown send.
- **Sensors**: `adb shell dumpsys sensorservice`, above all the step counter, the heart rate sensor, the wrist gesture and the off-body detector, with their types and whether they are wake-up sensors.

Then get the stock images of that exact version and verify them against `ro.boot.vbmeta.digest`. The tools in `tools/ota` of this repository rebuild them from block-based update packages and check every hash and signature.

**Find out how to open the bootloader with the buttons, and try it.** Before pressing other button combinations, read what the bootloader does with them.

Unlocking the bootloader erases the watch. Once it’s unlocked, make a full copy of its storage before the first flash. It’s worth the hour it takes.

## 2. The device repository

Copy [secondos-device-bluefish](https://git.hnet.sh/hkr/secondos-device-bluefish) to `device/<maker>/<codename>` and go through it file by file:

- **`AndroidProducts.mk`, `secondos_<codename>.mk`**: The product. Inherits `vendor/secondos/config/secondos.mk`, names the watch, sets the display density (`ro.sf.lcd_density`, the stock value) and copies the files below. The boot animation in `vendor/secondos/bootanimation` is made for a round screen of 416 × 416 px.
- **`BoardConfig.mk`**: The architecture as in the stock system, `TARGET_USES_64_BIT_BINDER` as in the vendor partition, `BOARD_VNDK_VERSION := current`, and the dynamic partitions exactly as on the watch: the size of `super`, and the name and size of its group (from `getvar all` in fastbootd). No kernel, bootloader, recovery or `vendor` (`TARGET_NO_*`), and verified boot off.
- **`sepolicy/system_ext/`**: The part that takes the longest. The stock `vendor` policy refers to types that the stock `system_ext` defined (on the Summit 3, the HALs and properties of Wear OS and Qualcomm). Without them, the policy doesn’t compile at boot and nothing runs. Declare each of these types in `public/` and label the HIDL services and properties in `private/`. Don’t add any rules, because the vendor’s own rules do the work. To find the types, check the mapping file of the stock `system_ext` (`system_ext/etc/selinux/mapping/30.0.cil`) and the names used in the vendor’s `.cil` files.
- **`input/`**: The input device configurations and key layouts from the stock `system` partition, for the crown and the touchscreen (`touch.wake = 1` if a tap should wake the watch). A button that Android 11 doesn’t treat as a wake key needs a key layout with the `WAKE` flag.
- **`permissions/<codename>-hardware.xml`**: The hardware features that the stock system declared and the vendor partition doesn’t. For example, without `android.hardware.bluetooth`, Android doesn’t start Bluetooth. **Leave out `android.hardware.type.watch`**, because on Android 11 it turns on parts of Wear OS that SecondOS doesn’t have.
- **`overlay/`**: The framework’s values for this hardware: the round screen, the automatic brightness curve with the stock values (the maker’s calibration stays unchanged) and, if the panel and the kernel support it, the two “decouple” flags that let the processor sleep while the always-on screen is lit.

## 3. The launcher profile

In `secondos-launcher`, add `app/src/main/res/xml/device_<name>.xml` and register it by codename in `device/DeviceProfile.kt`. The profile contains:

- The watch faces offered first: those in the stock `vendor` partition that are made with androidx.wear.watchface, if there are any. They are used in place and never copied
- The maker’s apps to leave out of the app list
- The key codes of the buttons
- The sensor type of the wrist gesture
- The brightness of the always-on screen for different light levels

A watch without such faces shows the SecondOS face. The other apps need no profile, because they ask Android for sensors by type.

## 4. Build

The tree, the build and the signing with your own keys are described in [secondos-vendor](https://git.hnet.sh/hkr/secondos-vendor):

```
vendor/secondos/build.sh <codename>
```

Before the first flash, check that the three images fit within the group’s size limit, that `build.prop` is correct and that the whole SELinux policy, yours together with the stock vendor’s, compiles. Use `secilc`, as the watch’s `init` does at every start.

## 5. First flash

Follow the order that [INSTALL.md](INSTALL.md) describes for the Summit 3: unlock the bootloader, flash the stock `vbmeta` with verification off, flash the three images in fastbootd and reset the data in the stock recovery.

For the first attempts, build a development image that trusts your computer for ADB from the first start (`SECONDOS_ADB_KEYS`, see `secondos-vendor`). If the watch doesn’t get as far as showing anything on the screen, the log is all you have.

## 6. What to check

In this order:

1. The watch starts and shows its first setup, `adb logcat` shows no service restarting in a loop, and `dmesg` shows no SELinux denials for the vendor’s services.
2. Touch, turning and pressing the crown, each button and the edges of the round screen work.
3. Wi-Fi and Bluetooth find networks and devices.
4. The list of sensors matches the stock one, steps are counted, the heart rate is measured, the wrist gesture wakes the watch and taking it off locks it.
5. Vibration, manual and automatic brightness and the always-on screen work, and the watch really sleeps (check the battery use overnight).
6. GPS, charging and the battery level work.
7. Pairing with the phone app, notifications and music controls work.
8. Going back to the stock system works. Try it once before relying on the port.

## What stays stock

The kernel, the firmware and the `vendor` partition are not rebuilt and get no fixes. Closed-source apps and watch faces in the `vendor` partition are used in place and must not be copied into a repository.

## Contributing a port

Working ports are welcome. Share the device files as a separate repository and the launcher profile as a change to `secondos-launcher`. See “Contributing” in the [README](../README.md).
