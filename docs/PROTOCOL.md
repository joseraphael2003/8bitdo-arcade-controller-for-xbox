# Configuration protocol

How the 8BitDo Arcade Controller for Xbox (`2dc8:202c`, wired USB, device revision 1.01) stores and transfers its setup.

**How we know:** "hardware" means seen on one real controller in December 2026. "App" means read from 8BitDo's Ultimate Software X 1.5.1.0 and not tried on hardware. See [research](../research/README.md) for recordings and method.

## Transport (hardware)

The controller has no HID interface. Interface 0 is vendor-specific (`ff:47:d0`) and normally owned by Linux's `xpad` driver. Interrupt OUT `0x01` and IN `0x81` carry packets of up to 64 bytes in Microsoft's GIP format: command, options, sequence number, payload length, payload.

Taking the interface from `xpad` stops normal input until it is given back. No initialisation beyond what `xpad` had already done was needed. A cold start without `xpad` is untested.

All multibyte fields are little-endian.

| Direction | GIP header | Payload |
|---|---|---|
| PC to controller | `13 20 SS 3C` | Prefix `04`, 16-byte header, data, zeros up to 60 bytes |
| Controller to PC | `12 00 SS LL` | 16-byte header **without** the prefix, then data |

- Replies are padded with zeros to 64 bytes. Use `LL`, not the transfer size, to find the end.
- The two sequence counters are independent.
- Status (`03`), Xbox button (`07`) and gameplay (`20`) packets can arrive in between. Ignore them.
- **The first reply after taking the interface is often lost.** This fits a USB data toggle mismatch. `arcadectl` does one throwaway read first.

The 16-byte header is five fields: command (2 bytes), parameter (2), chunk length (4), total length (4), offset (4).

## Commands

| Command | Meaning | Request | Reply |
|---|---|---|---|
| `2` | Read | `(2, 0, length, 128, offset)` | `(4, 2, length, 128, offset)` and the data |
| `1` | Write | `(1, 0, length, 128, offset)` and the data | `(4, 1, accepted, 128, offset)` and the accepted length again, 2 bytes |
| `6` | Save | `(6, 0, 0, 0, 0)` | `(4, 6, 0, T, 0)` and one zero byte; `T` was 0 once and 128 twice |
| `7` | Key reporting off or on (app) | Parameter `0` or `1` | Not needed; `arcadectl` never sends it |

A chunk holds at most 41 bytes, so the 128-byte record moves in four: offsets 0, 41, 82 and 123. Reply command `5` is an error (app). The app waits up to 3 s for a read, 300 s for a write and 2 s for a save.

- **Writes are buffered.** Until a save, reads still return the old record.
- **The controller calculates the checksum itself on save.**
- **Saved records are permanent.** They were identical after a full power-off.
- **Saving while the profile is on** applies the change at once.

## The record

One 128-byte record. There are no slots.

| Offset | Size | Content |
|---|---:|---|
| `00` | 2 | Checksum |
| `02` | 1 | Profile state: `1` on, `0` off |
| `03` | 1 | Unknown; `0` in every record seen |
| `04` | 4 | Marker `23 11 20 20` when configured |
| `08` | 4 | Marker, mapping section |
| `0C` | 64 | 16 mapping entries, 4 bytes each |
| `4C` | 4 | Marker, lighting section |
| `50` | 2 | Unknown lighting settings; the app always writes `3F 04` |
| `52` | 36 | 12 colours, 3 bytes each: red, green, blue |
| `76` | 2 | Unknown; `0` |
| `78` | 4 | Marker, SOCD section |
| `7C` | 1 | SOCD mode |
| `7D` | 3 | Unknown; `0` |

A new controller holds 128 zeros. Saving a record of zeros clears the profile, whether it is on or off. The profile button on the controller switches byte `02`, and does nothing while the record is empty. No command to switch it was found.

### Checksum (hardware)

CRC-16/MCRF4XX: reflected polynomial `0x8408`, initial value `0xFFFF`, no final XOR, over bytes `03` to `7F`. An empty record becomes `0x0E7F`, a default one `0xB4B3`. The app calculates its own value over all 128 bytes, which the controller replaces.

### Mapping

Entries are in this order. Each holds the code of the button it should act as; `0` disables it.

| # | Button | Code | # | Button | Code |
|---:|---|---|---:|---|---|
| 0 | LSB | `2` | 8 | A | `2000` |
| 1 | RSB | `4` | 9 | B | `1000` |
| 2 | P1 | `2000000` | 10 | X | `10` |
| 3 | P2 | `4000000` | 11 | Y | `20` |
| 4 | Up | `200` | 12 | LB | `400` |
| 5 | Down | `100` | 13 | RB | `800` |
| 6 | Left | `80` | 14 | LT | `4000` |
| 7 | Right | `40` | 15 | RT | `8000` |

By default every button maps to itself, and P1 and P2 to `0`. P1 and P2 are not valid targets.

- **Hardware:** `P1=A`, `P2=B`, `LSB=Left` and `RSB=Right` work.
- **Not tried:** disabling an ordinary button.
- **More targets (app), not tried:** View `8`; Menu `1`; Swap `8000000`, for P1 and P2; for the direction keys, left stick up, down, left, right `10000000`, `20000000`, `80000`, `100000` and right stick `8000001`, `8000002`, `8000004`, `8000008`.

### Colours (hardware)

Slot order: Left, Down, Right, X, Y, RB, LB, LT, RT, B, A, Up. `000000` turns the key's light off. P1, P2, LSB and RSB have no light.

### SOCD (hardware)

| Value | Up + Down | Left + Right |
|---:|---|---|
| 0 | Neither | Neither |
| 1 | Up | Neither |
| 2 | Last pressed; releasing it returns to the first | Same |
| 3 | First pressed | Same |

## Open questions

- **Bytes `50` and `51`.** `04` could mean the Fixed effect, fourth in the manual's list. That is a guess. The controller's RGB button cycles Echo Press, Ripple, Breathing, Fixed, Flow and Off without changing the record.
- **Wireless.** Not investigated.
- **Other firmware.** Only one controller was tested.
- **`2dc8:202d`.** The app treats it like `202c`. We have not seen one, and `arcadectl` ignores it.
