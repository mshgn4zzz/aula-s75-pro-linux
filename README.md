# S75 Studio for Linux

[Русский](README.ru.md) · [Download 0.6.1](https://github.com/mshgn4zzz/aula-s75-pro-linux/releases/tag/v0.6.1) · [Linux tests](https://github.com/mshgn4zzz/aula-s75-pro-linux/actions/workflows/ci.yml) · [USB notes](docs/usb.md)

A desktop editor for the **AULA S75 Pro**. Click a key, choose a color or effect, and see the result on the keyboard. You can also edit both key layers, create macros and load an animation onto the small display. Runs locally in English or Russian.

![S75 Studio showing WASD selected, the Flow effect and three editable colors](docs/images/per-key-en.png)

## Compatibility

This independent beta targets **one wired S75 Pro** with USB ID `0c45:800a`. Set the keyboard to USB mode and use a data cable. The editor works offline, including with the keyboard unplugged. Bluetooth, the 2.4 GHz receiver, the regular S75 and other models are outside the tested scope.

Tested on a physical S75 Pro, firmware 1.10, on CachyOS. The [test notes](docs/verification.md) distinguish USB readback from simulated writes. The app does not flash firmware.

## Install

Use [uv](https://docs.astral.sh/uv/guides/tools/) for an isolated installation, or follow the [Python and pip instructions](docs/install.md). The wheel needs Python 3.11 or newer, Linux and the Qt platform libraries for your desktop.

```sh
uv tool install --upgrade --python 3.13 https://github.com/mshgn4zzz/aula-s75-pro-linux/releases/download/v0.6.1/aula_s75_pro_linux-0.6.1-py3-none-any.whl
"$(uv tool dir --bin)/s75-studio" --install-launcher
"$(uv tool dir --bin)/s75-studio" --diagnose
```

Open **S75 Studio** in the application menu. If both interfaces show `OK`, you are ready. If access is denied, review and install the [USB rule](src/s75/udev/70-aula-s75pro.rules), then unplug and reconnect the cable.

```sh
"$(uv tool dir --bin)/s75-studio" --udev-rule usb > 70-aula-s75pro.rules
sudo install -m 0644 70-aula-s75pro.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

Only installing a system rule needs administrator access. Run the app as your own user. [Optional input access](docs/install.md#reactive-effects) is needed for live effects that react to your typing. Garland works with the basic USB rule.

## Pick 2–8 colors per key

1. Choose **Lighting → Per key**. Click one key, Ctrl-click several or drag across a group.
2. Choose **2–8 colors**. Off and solid keys start cycling smoothly through the colors using Spectrum. Keys with an effect keep it. Pick another effect on the left at any time.
3. Use **+** and **−** to add and remove colors. Double-click a numbered swatch for the picker, or select its number and use the hue strip or HEX field. Drag to reorder the colors.
4. Click **Start** to play. Edit while it runs, then press **Esc** to stop.

[See a full eight-color palette](docs/images/eight-colors-en.png)

Flash runs through the palette during one keypress. When every key except Fn is reactive, **All** lets you change the group's palette while preserving Fn.

## Try Garland

Go to **Lighting → Profiles → Garland · Violet and cyan**. It combines 18 effects and timed sparks in a violet and cyan palette. Choose **Start** to play it.

[Watch the animation](docs/images/garland-en.webp) · [See the controls](docs/images/garland-en.png)

### Wireless use

Studio streams Garland over a USB cable. Live playback through a 2.4 GHz receiver is unsupported. The [AULA Toolkit connection table](https://github.com/livvaa/AulaToolkit#what-works-over-which-connection) lists built-in effects and streaming separately.

To keep **static lighting**, connect the keyboard over USB and click **Still frame** above the keyboard. [Scrub the timeline](docs/images/still-en.png) and click **Write frame**. This replaces all 80 key colors. The animation stays in Studio. Cancel to leave the stored colors alone.

| Control | What happens |
| --- | --- |
| Preview | Plays briefly and restores the previous lighting. On some profiles the colors return first and motion resumes about five seconds later. |
| Start | Streams live RGB over USB while the app stays open. Use this for mixed effects and custom animation palettes of 2–8 colors. |
| Apply | Writes a built-in effect, static colors or a static gradient to keyboard memory. |
| Read colors | Captures one frame of 80 colors in the per-key editor. It cannot recover an animation or a complete profile. |

**Per key** supports Ctrl-click, drag selection, WASD, arrows, F1–F12 and the full board. Use Ctrl+C / Ctrl+V to copy settings and Ctrl+Z / Ctrl+Shift+Z to undo and redo. **Profiles** saves editable JSON files.

## Other controls

- **Case lighting** sends a native case mode. In single-color mode use Fn + / for color. Fn + Z changes the strip by the display. The firmware shortcuts are in the [AULA manual](https://www.aulastar.com/uploads/soft/20260612/1-260612163240251.pdf#page=4).
- **Battery** requests an estimated charge range on demand. It leaves the display image in place. There is no verified command for displaying charge on the strip.
- **Keys and macros** write whole layers or an entire macro library. Keep your project files. Open the layer file in Macros before adding bindings you want to keep together. Fn is reserved. The app cannot back up existing hardware keymaps.
- **Display** accepts local GIF, PNG, JPEG and WebP files. Preview, pause or scrub up to 141 frames at 135 × 240, then confirm the upload. A new upload replaces the existing image. Keep the cable connected. **Sync clock** sets the local time and date.
- **Help** includes the shortcut reference. Alt+1 through Alt+5 switch pages. The language menu takes effect at the next launch. Light and dark themes switch immediately.

## Development

[Build and test](CONTRIBUTING.md) · [Protocol and profile formats](docs/usb.md) · [Report a bug](https://github.com/mshgn4zzz/aula-s75-pro-linux/issues/new/choose)

Screenshots use a sample profile and a simulated connection. No keyboard dumps, personal configurations or display images are bundled.

## License and credits

[GPL-3.0-or-later](LICENSE). A modified edition of [AULA Studio for Linux 0.5.1 by CESRB Creative LLC](https://github.com/CESRB-Creative-LLC/aula-linux/tree/ae1fa62b335ec758d77024a7fe4bec755c7a356b), with protocol work from [livvaa/AulaToolkit](https://github.com/livvaa/AulaToolkit). See [NOTICE](NOTICE) for attribution and other references. This project is independent of AULA. Distributed without warranty.
