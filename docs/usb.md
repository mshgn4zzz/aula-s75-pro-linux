# USB behavior and profile formats

[Install](install.md) · [Verification](verification.md) · [Contributing](../CONTRIBUTING.md)

These notes describe the implementation and observations on an AULA S75 Pro with firmware 1.10. Other revisions may behave differently. The initial protocol references were [AulaToolkit](https://github.com/livvaa/AulaToolkit), [AULA Studio](https://github.com/CESRB-Creative-LLC/aula-linux) and the [S75 Pro web driver](https://github.com/tahmidxp96/aula-s75-pro-web-driver).

## Device boundaries

The target USB ID is `0c45:800a`. Discovery checks the model string, HID interface and vendor-defined usage page. It rejects ambiguous matches. The control interface is 3 with usage page `0xff13`. The display interface is 2 with usage page `0xff68`. The editor uses a nonblocking file lock across a transaction. Competing programs that ignore this lock can still interfere with the device.

A feature report has a zero report ID and 64 payload bytes. Command bytes start with `04` and the operation code. The optional block count is a little-endian 16-bit value at offset 8. Reply checks include length, operation and status. Status `ff` can mean busy. Consumers should avoid guessing how to resume partial writes.

| Operation | Purpose |
| --- | --- |
| `f5` | Read nine reports and extract 80 indexed RGB values. |
| `f6` | Read a battery bucket, 0 through 5. Ranges in the app are estimates. No percentage or charging flag is inferred outside those buckets. |
| `12` | Read the saved lighting block. Both observed reply orders are accepted with structural and checksum validation. |
| `20` | Volatile RGB frame. Stream 80 records of index, red, green and blue. |
| `02` | Finish an accepted transfer. |
| `13` | Write a built-in light preset or a case mode. |
| `23` | Write static per-key colors after enabling mode 128. |
| `11`, `27` | Replace the base or Fn layer. |
| `15` | Replace the macro library. |
| `17`, `28` | Keyboard settings and local clock. |
| `72` | Start a display transfer. Pixel data uses the dedicated interface. |

## Live lighting and the receiver

The desktop editor uses the wired HID feature reports for live lighting. The 2.4 GHz receiver uses a different transport. A saved per-key color block is a persistent write. Repeating that operation to animate a scene would cause repeated writes to device memory. Studio never uses that method. See the [AULA Toolkit connection table](https://github.com/livvaa/AulaToolkit#what-works-over-which-connection) and the [S75 Pro packet layouts](https://github.com/tahmidxp96/aula-s75-pro-web-driver/blob/e67a48a001c4ff02f72308f7ce9942de96a1fb01/src/protocol/s75pro/perkey.ts).

**Still frame** is available for timed scenes. The initial frame is copied from the rendered keyboard. Stopping a live stream happens before the dialog opens. The timeline samples the scene locally, without reading keypresses. Confirming sends a single static layout over the cable. The frame already includes master brightness. After sending, Studio compares all 80 colors with a readback. The editor keeps the animation and both lighting drafts.

## Preview and restoration

An ordinary preview starts by capturing all 80 colors and inspecting the saved effect. A live palette uses five 64-byte reports per frame when possible. The conservative path uses eight. A refusal can trigger fallback. Missing data, ambiguous replies and incomplete frames do not justify an extra end command. Live playback stops at a frame boundary.

When a saved animated preset is valid, still matches the active lighting and is unchanged at stop time, Studio can reselect that **same** preset with `13`. This restoration step can write to the saved-light page. For static or unavailable presets, Studio sends the captured colors as a volatile frame. Firmware may keep that frame for roughly five seconds before resuming motion. Changed profiles are left alone. The hardware verification script deliberately forbids persistent writes and tests the snapshot path.

The case and key modes share a write operation. On the tested firmware a case change can erase the saved key block. Studio checks the existing block first, applies the case mode and reads the key block again before restoring any verified key preset. It never writes an erased or unknown key block. The top strip is independent. See [AULA's shortcut table](https://www.aulastar.com/uploads/soft/20260612/1-260612163240251.pdf#page=4).

## Live effects

Custom animation palettes and mixed per-key effects run on the host. Garland combines the 18 per-key modes, with timed pulses in place of input events. It has no input-device dependency. A static gradient can instead be expanded to 80 RGB values and saved to the keyboard.

For a live reactive scene, Studio finds event nodes under the same USB device in sysfs, checks identity and device numbers, then installs kernel event masks for the selected keys. It processes press events in memory, ignores repeats and releases, and expires pulses after 2.2 seconds. It closes the descriptors when a scene drops its triggers or playback ends. No typing history or text is stored. The [optional rule](install.md#reactive-effects) itself grants broader access than the application's filter.

## Display and files

The display input is 135 × 240 RGB. A 256-byte header stores the frame count and 2 ms duration units. Pixel data is RGB565 little-endian, padded to a multiple of 4096 bytes. Frames are limited to 141 and durations to 30–500 ms. Progress reaches 100 only after transfer completion. A failed transfer can leave a partial image. Keep the original file.

JSON profiles use UTF-8. Input is bounded to 1 MiB. Duplicate fields, noncanonical key indices, invalid RGB components and unsupported schemas are rejected before applying a draft.

| Profile | Version | Contents |
| --- | --- | --- |
| Built-in lighting | 1 | Mode, primary HEX color, rainbow flag, brightness, speed, direction and case mode. |
| Studio lighting | 2 | Garland or a custom palette of 2–8 HEX colors. The first entry matches the primary color. |
| `rgb` | 1–4 | Static RGB, then animated effects in v2, optional second color in v3, and up to six additional colors in v4. |
| `mapping` | 1 | Two complete draft layers. Unspecified keys revert to defaults when that layer is written. |
| `macro-project` | 1 | Two assignment layers and a library of up to 100 slots. Incomplete press/release pairs can be edited but cannot be sent. |

Macro memory is limited to 3584 bytes including the slot table, records, padding and terminator. Both payloads are validated before sending a combined project. A layer failure after the library succeeds is reported as a partial update. Neither USB transactions nor multiple profile files have a cross-file rollback mechanism.
