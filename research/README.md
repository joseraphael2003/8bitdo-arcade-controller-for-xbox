# Research

How the protocol was worked out, and the material behind [PROTOCOL.md](../docs/PROTOCOL.md). Reports for other controllers and firmware versions are welcome.

## What is not here

8BitDo's software, artwork and font, and any decompiled code. They belong to 8BitDo. To repeat the work, use your own copy of the app and check it against the hashes below.

| File | Version | SHA-256 |
|---|---|---|
| Ultimate Software X bundle, from the [Microsoft Store](https://apps.microsoft.com/detail/9pmc9mn3zz85) | 1.5.1.0 | `d8f36b4bc6bec74672cb885a30d481c446966b5b088c3e4f184e5dc2f52492c2` |
| `UWPAdvance.dll`, inside its x64 package | 1.5.1.0 | `cfabc67f05825336f4b896bcac5ce1ef4ba4a361584c6b9537c00be940419901` |
| `D4XGaming.Devices.dll`, same place | 1.5.1.0 | `faf80aed960f4bb78ef51ade061cce398fd249de597b87c0d9b4244200ebea18` |

Ultimate Software **V2** is a different program and does not support this controller.

## Method

1. A USB recording of Linux's own driver starting the controller showed the packet framing.
2. Ghidra showed how the app builds and parses its messages.
3. A read-only program confirmed the transport on the real controller.
4. Writes came last: zeros over an empty record, then the app's defaults, then one setting at a time, each checked by the owner of the controller.

## Where to look in the app

Addresses in `UWPAdvance.dll`, base `0x180000000`:

| Address | What it does |
|---|---|
| `180CC35A0` | Chooses the device type from vendor and product ID |
| `180C4BF00` | Builds a packet header |
| `180CACE40` | Parses a reply |
| `180CA4DD0` | Builds the read request |
| `180C89640` | Builds the write request |
| `180C80C60` | Builds the save request |
| `180CAB510` | Builds the key reporting request |
| `180C963C0` | Checksum |
| `1808EC540` | Converts the record to its 128 bytes |
| `180D4B290` | Names the mapping codes |
| `180C9C4E0` | Fills the lighting section, including `3F 04` |

`D4XGaming.Devices.dll` passes messages on to Windows. Its `SendMessageId` is at `180001AD0`.

## Scripts

- `TraceArcade.java`: Ghidra script that decompiles the functions at the given addresses, without a full analysis.

  ```bash
  mkdir -p out && JAVA_TOOL_OPTIONS="-Duser.home=$PWD/out" analyzeHeadless out project \
      -import UWPAdvance.dll -noanalysis -readonly \
      -scriptPath . -postScript TraceArcade.java 180c963c0    # writes out/trace.txt
  ```

- `watch_input.py`: prints button events from the controller's input device.
- `watch_dpad.py`: prints directions and A, B, X, Y from raw USB reports. It tells "neither" from "both", which the input device does not. It needs root, and something must have the gamepad open or no reports are sent:

  ```bash
  sudo modprobe usbmon
  python3 -B watch_input.py > /dev/null &
  sudo cat /sys/kernel/debug/usb/usbmon/BUSu | python3 -B watch_dpad.py BUS DEVICE
  ```

  `BUS` and `DEVICE` are the numbers `lsusb -d 2dc8:202c` prints, without leading zeros: `003` becomes `3`.

To see the configuration packets of a real read, run `./arcadectl -v dump`.

## Recordings

| File | Shows |
|---|---|
| `reconnect-usbmon.txt` | The controller being plugged in. Long packets are cut to 32 bytes by the recorder. Setup requests were removed because they contain a serial number. |
| `write-default-and-save.txt` | The configuration packets of a full write and save: read twice, write, save, read back |
| `mapping-p1.txt` | X, then `P1=A` pressed three times, then Y |
| `mapping-p2-lsb-rsb.txt` | `P2=B`, `LSB=Left`, `RSB=Right`, then Left held while Right is added, with last input priority |
| `socd-mode-0.txt` to `socd-mode-3.txt` | Left and Right held together, then Up and Down, starting from each side, for each mode. The order varies. An X means the round was started again. |
| `socd-mode-3b.txt` | Mode 3 again, tapping Y while both keys are held |
