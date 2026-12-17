# S75 Studio for Linux

[Русский](README.ru.md) · [Download 0.7.0](https://github.com/mshgn4zzz/aula-s75-pro-linux/releases/tag/v0.7.0) · [Linux tests](https://github.com/mshgn4zzz/aula-s75-pro-linux/actions/workflows/ci.yml) · [Device protocol](docs/usb.md)

A local editor for the **AULA S75 Pro**. Set a color or effect on each key, save lighting to the keyboard, check the battery and send a GIF to the display. English and Russian are included.

![S75 Studio showing WASD selected, the Flow effect and three editable colors](docs/images/per-key-en.png)

## Compatibility

This independent beta was [tested on one S75 Pro](docs/verification.md) with firmware 1.10 on CachyOS. Connect one keyboard at a time. USB takes priority. For 2.4 GHz, unplug the data cable, select the paired receiver and tap Shift to wake the keyboard. You can edit profiles offline. Bluetooth, the regular S75 and other models are outside the tested scope. The app does not flash firmware.

| Feature | USB | 2.4 GHz receiver |
| --- | --- | --- |
| Built-in effects and static per-key colors | Save to keyboard | Save to keyboard |
| Live effects | 80 independent RGB keys, including Garland | Optional moving columns with a limited palette |
| Battery | Estimated range | Reported percentage |
| Fn + Backspace battery meter | Assign once and use | Use the saved shortcut |
| Display and clock | Full upload and local time | Experimental upload and local time |
| Read colors, case mode, settings, layers and macros | Supported | Use USB |

## Install

Use [uv](https://docs.astral.sh/uv/guides/tools/) for an isolated installation, or follow the [Python and pip instructions](docs/install.md). The wheel needs Linux, Python 3.11 or newer and the Qt platform libraries for your desktop.

```sh
uv tool install --upgrade --python 3.13 https://github.com/mshgn4zzz/aula-s75-pro-linux/releases/download/v0.7.0/aula_s75_pro_linux-0.7.0-py3-none-any.whl
"$(uv tool dir --bin)/s75-studio" --install-launcher
"$(uv tool dir --bin)/s75-studio" --diagnose
```

Open **S75 Studio** in the application menu. Run it as your own user. If Linux denies access, follow the instructions for [USB](docs/install.md#usb-access) or the [receiver](docs/install.md#receiver-access). Diagnostics only inspect interfaces and permissions. Studio verifies the keyboard model before sending changes through the receiver.

## Choose where the effect runs

- **On the keyboard**. Use **Apply** for a built-in effect, static colors or a gradient. For custom animations open **On keyboard**. Pick a named built-in effect with a single color or rainbow, or switch to **Static colors** for a layout made from your palette. **Still frame** stores a single moment from the timeline. These options work without a running computer.
- **Over USB**. Choose **Lighting → Profiles → Garland · Violet and cyan** and click **Start**. Garland combines 18 effects and timed sparks. Edit while it runs and press Esc to stop. **Preview** plays briefly and restores the previous lighting. **Read colors** captures one frame in the per-key editor.
- **After closing the window**. Open **Profiles → Background playback**, choose **From editor**, optionally enable **Start at login** and save. This works with animations that run without key presses. **Stop** ends background lighting and keeps the battery shortcut. Applying a different key lighting profile also ends background playback.
- **Live on 2.4 GHz**. Choose **Columns** for a wave or a moving approximation of your animation. The receiver accepts 15 heights and two color choices per frame. The preview shows the limited palette. This mode consumes more battery. Leave it off to keep the keyboard's own lighting after unplugging.

[Watch Garland](docs/images/garland-en.webp) · [Keyboard memory](docs/images/onboard-en.png) · [Wireless columns](docs/images/columns-en.png) · [Still frame](docs/images/still-en.png)

## Pick 2–8 colors per key

1. Open **Lighting → Per key**. Click one key, Ctrl-click several or drag across a group.
2. Choose **2–8 colors**. Off and solid keys start cycling through the colors using Spectrum. Keys with an effect keep it. Pick another effect on the left at any time.
3. Use **+** and **−** to add and remove colors. Double-click a swatch for the picker or select a number and use the hue strip or HEX field. Drag to reorder the colors.
4. Save the editable JSON in **Profiles**. Flash runs through the palette during one keypress. Live reactions to typing need [optional input access](docs/install.md#reactive-effects).

[See a full eight-color palette](docs/images/eight-colors-en.png)

## Battery shortcut

Open **Keys → Fn + Backspace** with USB connected. Enable the meter, select F1–F10 or 1–0, save and confirm the binding. Studio checks the Fn layer before writing. A different existing assignment is preserved. The chord is stored on the keyboard. Displaying the meter requires the [background helper and input access](docs/install.md#battery-shortcut).

Hold the chord to see roughly 10% per lit key. Release to resume the active effect. Live playback continues on the next frame and the shortcut can be used again immediately. With onboard effects, the firmware can take several seconds to resume motion or clear a radio overlay. On 2.4 GHz, choosing 1–0 also lights F keys above the numbers. The **Battery** button works without the shortcut and leaves the display image in place.

## Display and other controls

**Display** accepts local GIF, PNG, JPEG and WebP files, up to 140 frames at 135 × 240. Preview, pause or scrub before confirming. Upload replaces the only slot. Keep your original file. Wireless uploads offer all frames, fewer frames with adjusted timing, or only the selected frame. A single frame took about 55 seconds on the tested receiver. For long animations use USB. Keep the computer awake and the connection stable until completion. **Sync clock** sets the local time and date.

**Case lighting** changes the built-in mode. Use Fn + / for color and Fn + Z for the strip by the display. See the [AULA shortcut table](https://www.aulastar.com/uploads/soft/20260612/1-260612163240251.pdf#page=4). **Keys and macros** replace whole layers or an entire macro library. Keep your project files. Open the layer file in Macros before adding bindings you want to keep together.

## Development

[Build and test](CONTRIBUTING.md) · [Protocol and profile formats](docs/usb.md) · [Report a bug](https://github.com/mshgn4zzz/aula-s75-pro-linux/issues/new/choose)

Screenshots use a sample profile and a simulated connection. No keyboard dumps, personal configurations or display images are bundled.

## License and credits

[GPL-3.0-or-later](LICENSE). A modified edition of [AULA Studio for Linux 0.5.1 by CESRB Creative LLC](https://github.com/CESRB-Creative-LLC/aula-linux/tree/ae1fa62b335ec758d77024a7fe4bec755c7a356b), with protocol work from [livvaa/AulaToolkit](https://github.com/livvaa/AulaToolkit). See [NOTICE](NOTICE) for attribution and other references. This project is independent of AULA. Distributed without warranty.
