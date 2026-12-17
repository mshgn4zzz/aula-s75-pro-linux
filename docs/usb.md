# USB, 2.4 GHz and profile formats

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
| `26` | Read the Fn layer for a checked shortcut change. |
| `15` | Replace the macro library. |
| `17`, `28` | Keyboard settings and local clock. |
| `72` | Start a display transfer. Pixel data uses the dedicated interface. |

## Live lighting and the receiver

USB supports independent RGB frames. The 2.4 GHz receiver has a separate transport. Saving per-key colors repeatedly to animate a scene would cause repeated writes to device memory. Studio never uses that method. See the [AULA Toolkit connection table](https://github.com/livvaa/AulaToolkit#what-works-over-which-connection), the [S75 Pro packet layouts](https://github.com/tahmidxp96/aula-s75-pro-web-driver/blob/e67a48a001c4ff02f72308f7ce9942de96a1fb01/src/protocol/s75pro/perkey.ts) and [open-aula's protocol notes](https://github.com/paulcoding810/open-aula/blob/main/web/PROTOCOL.md).

**Still frame** is available for timed scenes. Stopping a live stream happens before the dialog opens. The timeline samples the scene locally, without reading keypresses. Confirming sends a single static layout with master brightness already applied. Over USB, Studio compares all 80 colors with a readback. The receiver acknowledges packets without revealing the resulting RGB values. The editor keeps the animation and both lighting drafts.

### Receiver protocol

The tested receiver is `05ac:024f` with product string `2.4G Dongle`, interface 3, usage page `ff60` and usage `61`. A second candidate ID `0c45:fefe` follows the same checks but has no hardware verification here. USB IDs alone are ambiguous. The receiver handle and device node are checked again at transaction start. Before any write, a battery response and model signature matching the S75 Pro are required.

Each 32-byte report has a three-byte header, 28 data bytes and the low byte of the sum of the preceding 31 bytes. HID writes include a leading zero report ID. A reply must match the request header and checksum. The editor filters unrelated replies and times out instead of sending the next operation blindly.

| Radio operation | Use |
| --- | --- |
| `20` | Battery percentage. This opcode has a different meaning on USB. |
| `02` | Model and firmware identification. The verified model prefix is `40 30 00 00 45 0c 0a 80`. |
| `05` and `14` | Save one native lighting block or mode 128 followed by 21 chunks of static key colors. |
| `0b` | Volatile columns. Two firmware color indices, brightness and 15 heights from 0 to 6. |
| `0c` | Set local date and time. |
| `7f`, then `80` and above | Begin display upload and send numbered image chunks. |

Wireless **Columns** uses a moving wave or fits a height to each column of the rendered scene by minimizing color error. The firmware limits the color choices. The two-color wave and the original 80-key scene are distinct. Wireless playback is opt-in. Studio does not send column frames just because a receiver is present.

### Fn + Backspace and background playback

The checked USB change reads nine 64-byte Fn pages plus the protocol trailer. Studio validates the checksum, slot and block format, repeats the read before changing anything and verifies the result. The target is index 103, offset 412. A default slot may be assigned `03 ca 02 00`, a Consumer Page usage reported as Linux key code 611. A conflicting action is rejected. Removing the shortcut restores an empty slot. The ordinary Backspace binding is unchanged.

When enabled, the helper selects matching consumer event nodes under the same USB device. It verifies the device number, installs `EVIOCSMASK` and reads back `EVIOCGMASK` before accepting the shortcut. It watches only the dedicated press and release signal. Key repeat never starts a second timer. No text or ordinary keyboard events are required for background playback.

Each lit key represents roughly 10%. The USB buckets are visualized using 5, 20, 40, 60, 90 and 100%. The radio meter uses the reported percent rounded up to a segment. USB can light either row in isolation. On the receiver, a threshold of five lights the top row only. Four also includes the digits.

The helper takes a per-user single-instance lock. Foreground operations request priority and wait for the renderer to yield at a frame boundary. A successful key lighting upload clears the saved motion without disabling the shortcut. A case-only update leaves the motion intact. A hold during playback temporarily replaces the output and release renders the next frame using the running clock. The shortcut path never writes a lighting preset or a color table. With no live scene, USB restores the actual RGB snapshot and radio stops sending columns. Firmware determines when native motion resumes.

## Preview and restoration

An ordinary preview starts by capturing all 80 colors and inspecting the saved effect. A live palette uses five 64-byte reports per frame when possible. The conservative path uses eight. A refusal can trigger fallback. Missing data, ambiguous replies and incomplete frames do not justify an extra end command. Live playback stops at a frame boundary.

When a saved animated preset is valid, still matches the active lighting and is unchanged at stop time, Studio can reselect that **same** preset with `13`. This restoration step can write to the saved-light page. For static or unavailable presets, Studio sends the captured colors as a volatile frame. Firmware may keep that frame for roughly five seconds before resuming motion. Changed profiles are left alone. The hardware verification script deliberately forbids persistent writes and tests the snapshot path.

The case and key modes share a write operation. On the tested firmware a case change can erase the saved key block. Studio checks the existing block first, applies the case mode and reads the key block again before restoring any verified key preset. It never writes an erased or unknown key block. The top strip is independent. See [AULA's shortcut table](https://www.aulastar.com/uploads/soft/20260612/1-260612163240251.pdf#page=4).

## Live effects

Custom animation palettes and mixed per-key effects run on the host. Garland combines the 18 per-key modes, with timed pulses in place of input events. It has no input-device dependency. A static gradient can instead be expanded to 80 RGB values and saved to the keyboard.

For a live reactive scene, Studio finds event nodes under the same USB device in sysfs, checks identity and device numbers, then installs kernel event masks for the selected keys. It processes press events in memory, ignores repeats and releases, and expires pulses after 2.2 seconds. It closes the descriptors when a scene drops its triggers or playback ends. No typing history or text is stored. The [optional rule](install.md#reactive-effects) itself grants broader access than the application's filter.

## Display and files

The display input is 135 × 240 RGB. A 256-byte header stores the frame count and 2 ms duration units. Pixel data is RGB565 little-endian. The address range from `0x750000` to `0xffffff` allows 140 complete frames. The encoder checks the padded size too. Durations range from 30 to 500 ms. USB uses 4096-byte blocks. Radio uses 28-byte chunks. A 120-frame animation needs 277,724 radio chunks. The estimate uses the observed 23.7 ms per chunk and updates from elapsed time during transfer.

The radio start packet carries the total count in three little-endian bytes. Image chunk headers contain `80 | high`, `low`, `middle` of the index. Only an intermediate timeout can retry the identical numbered chunk. A lost final acknowledgement is reported as uncertain. Uploads request a temporary sleep inhibitor through `systemd-inhibit` if available. Progress reaches 100 only at completion. A failed transfer can leave a partial image. Keep the original file and a USB cable available.

JSON profiles use UTF-8. Input is bounded to 1 MiB. Duplicate fields, noncanonical key indices, invalid RGB components and unsupported schemas are rejected before applying a draft.

| Profile | Version | Contents |
| --- | --- | --- |
| Built-in lighting | 1 | Mode, primary HEX color, rainbow flag, brightness, speed, direction and case mode. |
| Studio lighting | 2 | Garland or a custom palette of 2–8 HEX colors. The first entry matches the primary color. |
| `rgb` | 1–4 | Static RGB, then animated effects in v2, optional second color in v3, and up to six additional colors in v4. |
| `mapping` | 1 | Two complete draft layers. Unspecified keys revert to defaults when that layer is written. |
| `macro-project` | 1 | Two assignment layers and a library of up to 100 slots. Incomplete press/release pairs can be edited but cannot be sent. |
| `background.json` | 1 | Shortcut state and row, optional timed lighting profile, opt-in wireless columns and wave selection. |

Macro memory is limited to 3584 bytes including the slot table, records, padding and terminator. Both payloads are validated before sending a combined project. A layer failure after the library succeeds is reported as a partial update. Neither USB transactions nor multiple profile files have a cross-file rollback mechanism.
