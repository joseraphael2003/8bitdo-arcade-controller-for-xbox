# Project state

**Last reviewed: 2026-12-28 · [Version 0.1.0](https://github.com/joseraphael2003/8bitdo-arcade-controller-for-xbox/releases/tag/v0.1.0), pre-release · App and command line proven on one real controller over USB**

`arcadectl` configures the 8BitDo Arcade Controller for Xbox (`2dc8:202c`) natively on Linux. `arcade-gui` is the app, `arcadectl` the command line. Both find, lock and open the controller themselves, without `sudo`, through a udev rule. The protocol is in [PROTOCOL.md](PROTOCOL.md), and the evidence and method in [research](../research/README.md).

**Status: mostly done.** Everything planned for this controller works, and no further work is scheduled. The developer has only this one controller, so what comes next depends on [reports from others](https://github.com/joseraphael2003/8bitdo-arcade-controller-for-xbox/issues).

## Keeping this file true

Read this before starting work. It describes the project as it is now; it is not a specification or a log. Evidence outranks this document.

- Update it in the same change that alters the project's state, and the review date only after checking the affected claims.
- Replace superseded conclusions and remove finished steps. Mark guesses. Say what was tested, and on which device or version.
- Never add 8BitDo's software, artwork, font or decompiled code, or a controller's serial number.

## Confirmed on hardware

One controller, device revision 1.01, on CachyOS, 2026-12-22 to 2026-12-28:

- Read, write, save and clear. A saved profile survives unplugging and a full power-off.
- Mapping P1, P2, LSB and RSB; all 12 key colours; all four SOCD modes.
- In the app: syncing each kind of change, loading a profile and a backup, unplugging with unsaved changes, and Factory Setting followed by a byte-for-byte restore. `xpad` came back every time.
- Version 0.1.0's code from a fresh download, set up with the README's steps (Git and PySide6 were already installed): first start without saved data, Factory Setting, a new setup, and restoring a backup byte for byte.

**Input reports only flow while a program has the gamepad open**, so a passive USB recording stays empty otherwise. A job in the app also closes the gamepad for programs that had it open; they must open it again.

## Not tested or unknown

- Disabling an ordinary button, and View and Menu as targets. The app greys out View and Menu.
- The two unknown lighting bytes, so effects cannot be set from the PC.
- Configuration over wireless, other firmware versions and other distributions' desktops.
- The app's warning when input does not come back after a job.

Firmware updates are out of scope.

## Code

Python standard library plus system `libusb`; the GUI also needs PySide6. Tests, no hardware needed: `python3 -B -m unittest discover -s tests` (Debian and Ubuntu also need `python3-pyside6.qttest`). GitHub runs them on Debian 13 and Fedora 44 for every push.

- `src/record.py`: record codec. `seal()` fills in the CRC the way the firmware does. `decode()` returns `None` only for all zeros after byte `0x02`; data it cannot interpret raises `Unrecognised`, and a mapping code without a name is kept as its number.
- `src/session.py`: read, write, save and the guards. Distinct exceptions tell "nothing written", "controller changed", "not saved" and "result unknown" apart. Takes any link object, so tests use a simulated controller. The simulation buffers unsaved writes and fills in the CRC, as the real controller does.
- `src/usb_link.py`: `libusb` link that borrows the interface from `xpad`.
- `src/device.py`: finds the controller in `/sys`, takes a lock shared by both programs, opens it, and checks that `xpad` came back. A caller can insist on the device path it read from, so a write never reaches a swapped controller.
- `src/store.py`: backups and saved profiles, in `backups/` and `profiles/` under `~/.local/share/arcadectl/` (or `$XDG_DATA_HOME/arcadectl/`).
- `src/settings.py`: the `name=value` form of single settings.
- `arcadectl` / `src/cli.py`: `dump`, `set`, `write` use the controller; `show` and `plan` never do. `set` reads the record, changes only what is named (starting from the app's defaults if the profile is empty), and only previews without `--save`. `-v` prints the configuration packets, not status or gameplay reports. `plan` is a preview: a real write keeps the controller's current on/off byte.
- `arcade-gui` / `src/gui.py`: window, presence check once a second (reads `/sys` only) and one worker thread for jobs. It reads once per connection, on Refresh and as part of a sync; it never polls the controller.
- `src/model.py`: what is being edited and which status and buttons to show; no Qt. `src/photo_pages.py`, `src/row_pages.py`: the four pages. `src/theme.py`: colours, buttons and cards. `src/drawings.py`: our own pictures, used unless the original's were imported. `fonts/`: Barlow Semi Condensed, under the SIL Open Font License.
- `src/assets.py`: copies the original's artwork and font from the user's own app package to `~/.local/share/arcadectl/assets/`. They belong to 8BitDo and must never enter this project. Everything works without them.
- `packaging/`: the udev rule, and `install-launcher`, which adds the app to the user's menu. The entry holds this folder's full path, so run it again if the project moves.

**Permission:** `packaging/70-8bitdo-arcade.rules` gives the logged-in user access to this one USB device. The commands to install it are in the app's **Help** and in the error `arcadectl` prints.

**Untested mapping codes** are kept if the controller already holds them on that button, but are never written to another one. `guarded_write` enforces this for both programs.

**Write guards:** only read, write and save commands can be built. A write first backs up the current record, reads it twice, and refuses unless it equals `--expect` (default: empty; `set` expects what it just read). The CRC and the profile state are left out of these comparisons, because the firmware and the profile button can change them. A configured record always takes over the controller's current on/off byte. No write or save is retried. Save is sent only with `--save`, and only after the controller confirms every chunk's offset and length. The saved record is then read back and compared, so a bad write is caught only after saving. Without `--save`, the data stays in the controller's buffer and cannot be read back.

`Session.sync()` absorbs the first reply after claiming the interface, which is often lost (see the protocol). With it, 8 of 8 consecutive reads worked, 7 of them after losing that reply.
