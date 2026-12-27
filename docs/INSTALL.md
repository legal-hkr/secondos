# Installing SecondOS on the Montblanc Summit 3

This guide takes the watch from Wear OS to SecondOS, and back. Read it to the end before running the first command.

SecondOS replaces three partitions: `system`, `system_ext` and `product`. The bootloader, the kernel, the recovery, the firmware and the `vendor` partition stay stock and are never written. The only other partition written is `vbmeta`, so that the watch stops verifying the three replaced partitions.

## Risks

- **Unlocking the bootloader erases the watch**, and so does going back to Wear OS.
- **The watch no longer verifies its system.** An unlocked bootloader with verification off starts whatever is flashed.
- **Only the author has done this so far**, on one watch. If something here doesn’t match what you see, stop and ask before going on.
- **Never flash firmware older than the version the watch runs** (`sbl1`, `rpm`, `tz`, `aboot`, `modem` and the like). It can damage the watch permanently. Nothing in this guide does it.
- **Never hold both side buttons while the watch starts.** That opens Qualcomm’s emergency download mode, in which the watch looks dead until it is restarted.

## What you need

- A Montblanc Summit 3 on the stock firmware **`RWR8.220615.001.DBW5.074`** (Settings › System › About). If the watch has an older version, update it in Wear OS first.
- The watch’s USB cradle and a computer running Linux with `adb`, `fastboot` and `avbtool` (Android’s platform tools), `python3`, `gcc` and `brotli`.
- The images of a SecondOS release: `system.img`, `system_ext.img`, `product.img`, `SHA256SUMS`.
- The stock images of the firmware named above (see step 2).

## 1. Turn on ADB

On the watch: Settings › System › About, tap “Build number” seven times. Then turn on ADB debugging in the developer options, connect the watch to the computer and accept the computer’s key. On the computer, run:

```
adb devices
adb shell getprop ro.build.fingerprint
adb shell getprop ro.boot.vbmeta.digest
```

The fingerprint must contain `RWR8.220615.001.DBW5.074`. Keep the digest: step 2 checks the stock images against it.

If the watch doesn’t ask for authorization, revoke the authorizations and turn off ADB on the watch, run `adb kill-server` on the computer, turn ADB on again and run `adb devices`.

## 2. Get the stock images

You need them for `vbmeta` now and for the way back later. Montblanc doesn’t publish images, so they are rebuilt from the watch’s official update packages: the full package of version 045 and the four incremental ones that follow it.

| Package | SHA-1 (also in its file name) |
|---|---|
| 045, full | `6d778bb1b89c3743e8239efece097141fd909121` |
| 045 to 057 | `28bb68c40c00f71364403403390f734b522c91c6` |
| 057 to 067 | `b4c06e581addef5c7903f06874e04774cb71a9fc` |
| 067 to 072 | `1bbc5d472201f8a9a58dc067d96d47d0fbc0faf6` |
| 072 to 074 | `98096b9c4142a1cbc31ddd1fc8472b6d46718b28` |

Download them from Google’s update server, the same one the watch uses, where each is stored under its SHA-1:

```
mkdir ota && cd ota
base=https://android.googleapis.com/packages/ota-api/package
curl -o RWR8.220615.001.DBW5.045-full-6d778bb1b89c3743e8239efece097141fd909121.zip $base/6d778bb1b89c3743e8239efece097141fd909121.zip
curl -o RWR8.220615.001.DBW5.045-to-RWR8.220615.001.DBW5.057-incremental-28bb68c40c00f71364403403390f734b522c91c6.zip $base/28bb68c40c00f71364403403390f734b522c91c6.zip
curl -o RWR8.220615.001.DBW5.057-to-RWR8.220615.001.DBW5.067-incremental-b4c06e581addef5c7903f06874e04774cb71a9fc.zip $base/b4c06e581addef5c7903f06874e04774cb71a9fc.zip
curl -o RWR8.220615.001.DBW5.067-to-RWR8.220615.001.DBW5.072-incremental-1bbc5d472201f8a9a58dc067d96d47d0fbc0faf6.zip $base/1bbc5d472201f8a9a58dc067d96d47d0fbc0faf6.zip
curl -o RWR8.220615.001.DBW5.072-to-RWR8.220615.001.DBW5.074-incremental-98096b9c4142a1cbc31ddd1fc8472b6d46718b28.zip $base/98096b9c4142a1cbc31ddd1fc8472b6d46718b28.zip
cd ..
```

The packages take up about 1.4 GB in total.

With the five packages in `ota/`, the tools in `tools/ota` of this repository rebuild the images and check every hash in the packages, then the signatures and the digest of your watch. Replace `DIGEST_FROM_STEP_1` with the digest from step 1:

```
for f in ota/*.zip; do echo "$(sha1sum "$f" | cut -c1-40)  $f"; done
python3 -I tools/ota/ota_rebuild.py --work work --out stock-074 \
  ota/*045-full-*.zip ota/*045-to-*057*.zip ota/*057-to-*067*.zip ota/*067-to-*072*.zip ota/*072-to-*074*.zip
python3 -I tools/ota/avb_verify.py stock-074 --expect-digest DIGEST_FROM_STEP_1
( cd stock-074 && avbtool verify_image --image vbmeta.img --follow_chain_partitions )
chmod a-w stock-074/*
```

`ota_rebuild.py` stops at the first hash that doesn’t match and then writes nothing. `avb_verify.py` must end with “vbmeta digest matches the device”, which means that the images are bit-for-bit identical to what your watch runs. **Use only these 074 images, never any from 045.**

## 3. Learn to open the bootloader without ADB

With the watch switched off, hold the **lower** side button and press the crown. The watch shows FASTBOOT MODE. In its menu, a short press of the crown moves to the next item and a long press selects it.

Try it now, and leave by selecting “START”. Once the system is replaced, this is the way in when ADB doesn’t respond.

## 4. Unlock the bootloader

**This erases the watch.**

```
adb reboot bootloader
fastboot flashing unlock
```

On the watch, move to “UNLOCK THE BOOTLOADER” with short presses of the crown and confirm with a long one. The watch erases its data. Open the bootloader again (step 3) and check:

```
fastboot getvar unlocked
```

The result must be `unlocked: yes`.

## 5. Turn off verification

The watch’s `vbmeta` partition holds a signed list of what the system partitions must contain. At every start, the bootloader and Android check the partitions against it. SecondOS partitions don’t match that list, so the check has to be turned off with two flags in the image’s header: “hashtree disabled” and “verification disabled”. On an unlocked watch, the bootloader accepts an image with these flags, and Android mounts the partitions without checking them. Nothing else in the image changes, and flashing the stock image again restores the check.

In the bootloader (FASTBOOT MODE), flash the stock `vbmeta`. `fastboot` sets the two flags while flashing:

```
fastboot --disable-verity --disable-verification flash vbmeta stock-074/vbmeta.img
```

**Note:** On the author’s watch, the flags were set in the image file before flashing. The command above is the usual way to get the same bytes, but it hasn’t been run on a Summit 3 yet.

## 6. Flash SecondOS

The three partitions are inside `super` and are written by fastbootd, which the stock recovery provides. Run these commands in the folder with the SecondOS images:

```
fastboot reboot fastboot
fastboot getvar is-userspace
sha256sum -c SHA256SUMS
fastboot flash system system.img
fastboot flash system_ext system_ext.img
fastboot flash product product.img
```

Before flashing, make sure that `is-userspace` is `yes`, the watch shows “fastbootd” and all the checksums match. In the bootloader’s own fastboot, the three flash commands fail with “partition table doesn’t exist” and write nothing.

## 7. Reset the data

```
fastboot reboot recovery
```

When the watch shows the robot and “No command”, hold the crown and briefly press the upper button. Select “Wipe data/factory reset”, then “Reboot system now”.

**Reset the data only here.** `fastboot -w` and `fastboot erase userdata` format the data in a way that keeps the watch from starting.

The first start takes a few minutes. The watch shows “SecondOS is starting” and then guides you through the setup.

## Updating SecondOS

To install a newer version, only step 6 is needed. With SecondOS running, run these commands in the folder with the new images:

```
adb reboot bootloader
fastboot reboot fastboot
fastboot getvar is-userspace
sha256sum -c SHA256SUMS
fastboot flash system system.img
fastboot flash system_ext system_ext.img
fastboot flash product product.img
fastboot reboot
```

The data is kept, unless the release notes say that a reset is needed. ADB is off in a new installation of SecondOS. To turn it on, tap the build number seven times in Settings › About, turn on ADB in the developer options and authorize the computer on the watch. Without ADB, open the bootloader as in step 3.

## Going back to Wear OS

**This erases the watch.** Open the bootloader (step 3) and run:

```
( cd stock-074 && sha256sum -c SHA256SUMS )
fastboot flash vbmeta stock-074/vbmeta.img
fastboot reboot fastboot
fastboot getvar is-userspace
fastboot flash system stock-074/system.img
fastboot flash system_ext stock-074/system_ext.img
fastboot flash product stock-074/product.img
fastboot reboot recovery
```

Reset the data in the recovery, as in step 7. After a few minutes, Wear OS starts with its setup. The bootloader stays unlocked.

**Locking the bootloader again has not been tried.** A locked bootloader starts only what the stock `vbmeta` verifies, so a watch whose partitions aren’t exactly the stock ones may no longer start once locked. Leave the bootloader unlocked until this guide says otherwise.
