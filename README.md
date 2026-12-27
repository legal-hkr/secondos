# SecondOS

A de-Googled operating system for smartwatches, built from the Android Open Source Project.

**Current version**: 0.2

Source code and releases: [git.hnet.sh/hkr/secondos](https://git.hnet.sh/hkr/secondos)

Bug reports and feature requests: [github.com/legal-hkr/secondos](https://github.com/legal-hkr/secondos/issues)

## Overview

SecondOS gives a Wear OS watch a second life without Google. It is plain AOSP 11 on top of the watch’s stock kernel and vendor partition, with its own launcher, settings, keyboard, health and workout apps, and an app for the phone. Nothing in it connects to Google or to the watch’s maker, and it needs neither an account nor a phone. When a phone is paired, the two communicate over Bluetooth with their own encryption.

Today it runs on one watch, the **Montblanc Summit 3** (`bluefish`), but it is built so that other watches can follow.

SecondOS is an independent project. It is not affiliated with, endorsed by or supported by Montblanc or Google.

## Features

### On the watch

- **Watch faces**: The watch’s original faces and the SecondOS face, with a picker, settings for each face, and steps, battery and the day of the week on the face
- **Tiles**: Beside the face, as on Wear OS: the player, the day’s progress, workouts and tiles from any app, in the order you choose
- **Notifications**: Groups, actions, replies, previews over whatever is on the screen, and Do not disturb
- **Quick settings**: Wi-Fi, Bluetooth, airplane mode, Do not disturb, battery saver, flashlight, brightness and the power menu
- **Screen**: Always-on mode with the face’s own dimmed look, automatic brightness, and waking with a wrist raise or a tap
- **Screen lock**: A PIN; the watch stays unlocked on the wrist and locks when taken off
- **Health**: Steps, distance, active energy, hours on the move and heart rate, with three daily goals
- **Workouts**: 13 activities, GPS, heart rate, auto-pause, strength training with sets and rests, and music controls during a workout
- **Keyboard**: QWERTY with gesture typing, T9, a number pad and a trackpad for the cursor, in English and Polish
- **Settings**: Made for a round screen: networks, Bluetooth, display, vibration, battery, apps and permissions, security, date and time, and developer options
- **Network sign-in**: Sign-in pages of Wi-Fi networks, common in hotels and cafés (captive portals)

### With a phone

The [SecondOS app](https://git.hnet.sh/hkr/secondos-bridge) for Android:

- **Pairing**: With a QR code or a typed code, over a connection encrypted with the devices’ own keys
- **Notifications**: The phone’s notifications on the watch, with actions, replies, pictures and avatars
- **Music controls**: For whatever is playing on the phone
- **Watch setup**: The watch’s settings, faces and tiles managed from the phone, with a backup
- **Health Connect**: Steps, distance, active energy, heart rate and workouts with their routes, saved to Health Connect on the phone; the app reads nothing from it
- **Privacy**: No Internet permission on either side of the connection

## Supported watches

| Watch | Codename | Required stock firmware | Status |
|---|---|---|---|
| Montblanc Summit 3 | `bluefish` | Wear OS 3.2, build `RWR8.220615.001.DBW5.074` | In daily use by the author |

All the hardware that SecondOS uses works: the touchscreen, the crown and both buttons, vibration, Wi-Fi, Bluetooth, GPS, the heart rate sensor, the step counter and other motion sensors, the light sensor and charging. Hardware that SecondOS doesn’t use yet, such as NFC and the microphone, is **not tested**.

## Before you install

- **Unlocking the bootloader erases the watch**, and so does going back to Wear OS.
- **This is early software for one watch**, tested by one person. Keep the stock images, so that you can go back.
- **Security patches are limited**: The Android part includes AOSP’s fixes up to December 2023 (`android-security-11.0.0_r76`). The kernel, the firmware and the vendor partition stay as they were in the maker’s last update.
- **No over-the-air updates**: New versions are flashed from a computer.
- **No clock, alarm, timer, stopwatch, calendar or calls yet**: They are planned for the next version.
- **No app store**: Other apps are installed with `adb install`.

## Installing

[docs/INSTALL.md](docs/INSTALL.md) describes the whole procedure for the Montblanc Summit 3, from Wear OS to SecondOS and back: the stock images, unlocking, flashing and updating.

For other watches, [docs/PORTING.md](docs/PORTING.md) explains which ones can work and what a port requires.

## Repositories

| Repository | Contents |
|---|---|
| [secondos-vendor](https://git.hnet.sh/hkr/secondos-vendor) | The part of the system shared by all watches: product configuration, overlays, SystemUI with the watch’s PIN pad, time zones, building and signing |
| [secondos-device-bluefish](https://git.hnet.sh/hkr/secondos-device-bluefish) | Support for the Montblanc Summit 3 |
| [secondos-launcher](https://git.hnet.sh/hkr/secondos-launcher) | The launcher: faces, tiles, app list, quick settings, notifications and always-on screen |
| [secondos-settings](https://git.hnet.sh/hkr/secondos-settings) | Settings and the system’s dialogs |
| [secondos-keyboard](https://git.hnet.sh/hkr/secondos-keyboard) | The keyboard |
| [secondos-health](https://git.hnet.sh/hkr/secondos-health) | Health and Workout |
| [secondos-portal](https://git.hnet.sh/hkr/secondos-portal) | Network sign-in (captive portals) |
| [secondos-bridge](https://git.hnet.sh/hkr/secondos-bridge) | The connection to the phone: the protocol, the watch service and the phone app |

## Building

The system is built in an AOSP tree; [secondos-vendor](https://git.hnet.sh/hkr/secondos-vendor) describes the tree, the build and the signing with your own keys. Each app is an ordinary Gradle project, and its README explains how it gets into the image.

Some comments in the code refer to “SPEC”, “LOGIKA” or numbered decisions (“D35”). These are the project’s design documents and decision log, which aren’t part of the repositories.

## Contributing

Development happens on [git.hnet.sh](https://git.hnet.sh/hkr/secondos), where releases are also published. The [GitHub repositories](https://github.com/legal-hkr) are read-only mirrors, updated on every push, and the place to report problems:

- **Issues**: Open them on [GitHub](https://github.com/legal-hkr/secondos/issues) and include the SecondOS version and the watch model
- **Pull requests**: Welcome on GitHub as well, but they can’t be merged there. Accepted changes are applied on git.hnet.sh and reach the mirror from there, so the pull request itself is closed rather than merged
- **Ports to other watches**: See [docs/PORTING.md](docs/PORTING.md)

## License

[GPL-3.0](https://www.gnu.org/licenses/gpl-3.0.en.html), with an additional permission: apps and watch faces that only run on SecondOS may be under any license. The images also contain the Android Open Source Project and other works under their own licenses, listed on the watch in Settings › About › Licenses. The source code of the parts under the GPL and the LGPL is published with each release.

## Acknowledgments

- [Android Open Source Project](https://source.android.com) – the system SecondOS is built from
- [GrapheneOS](https://grapheneos.org) – its connectivity check servers, which the watch uses instead of Google’s
- [Claude](https://claude.ai) by Anthropic – AI assistant that provided valuable support during the development process, helping with code implementation, architecture decisions and documentation
