# Linux installation

[Home](../README.md) · [На русском](../README.ru.md)

Use one installation method. The menu launcher records the Python environment that created it. If you move or reinstall that environment, run `--install-launcher` again.

## Python and pip

Use Python 3.11 or newer. On Debian or Ubuntu you may need `python3-venv`. Download the [release wheel and checksums](https://github.com/mshgn4zzz/aula-s75-pro-linux/releases/tag/v0.6.1) into one directory and run these commands from that directory.

```sh
sha256sum --check --ignore-missing SHA256SUMS
venv="$HOME/.local/share/s75-studio/venv"
python3 -m venv "$venv"
"$venv/bin/python" -m pip install ./aula_s75_pro_linux-0.6.1-py3-none-any.whl
studio="$venv/bin/s75-studio"
"$studio" --install-launcher
"$studio" --diagnose
```

If you followed the [uv instructions](../README.md#install), use `studio="$(uv tool dir --bin)/s75-studio"` instead. The command `"$studio"` launches the editor directly.

## USB access

Use a data cable, switch the keyboard to wired mode, and disconnect other S75 Pro keyboards. `"$studio" --diagnose` inspects discovery and file permissions. It never writes a command.

If either interface reports a permission error, inspect the [USB rule](../src/s75/udev/70-aula-s75pro.rules). It requests active-seat access to the display and control HID interfaces of `0c45:800a`. It leaves the keyboard and media input interfaces alone.

```sh
"$studio" --udev-rule usb > 70-aula-s75pro.rules
sudo install -m 0644 70-aula-s75pro.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

Reconnect the keyboard and repeat the diagnostic. This setup targets [udev](https://www.freedesktop.org/software/systemd/man/latest/udev.html) with active-session access control. A remote shell or a system without a seat manager may need different device permissions. Avoid running the GUI as root or granting world access to HID devices.

## Reactive effects

Most features need only USB access. **Only live reactions to physical key presses** need Linux [evdev](https://docs.kernel.org/input/input.html#evdev) access. Try a reactive effect before installing anything extra.

The [optional rule](../src/s75/udev/70-aula-s75pro-reactive.rules) grants the active local user access to the S75 Pro keyboard event nodes. **Other processes running as that user could also read this keyboard, including passwords.** Leave this rule uninstalled if you do not want that permission. Built-in firmware reactions, Garland and ordinary color animations still work.

To opt in after reviewing the rule, run these commands and reconnect the cable.

```sh
"$studio" --udev-rule reactive > 70-aula-s75pro-reactive.rules
sudo install -m 0644 70-aula-s75pro-reactive.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

To revoke the optional grant, close the app, remove only the optional rule you installed, reload the rules and reconnect. Permissions granted by other rules or groups are independent.

```sh
sudo unlink /etc/udev/rules.d/70-aula-s75pro-reactive.rules
sudo udevadm control --reload-rules
```

## Local data

| Data | Default path |
| --- | --- |
| Lighting drafts and preferences | `~/.config/aula-studio/` |
| Rotating error log | `~/.local/state/s75-studio/studio.log` |
| Desktop entry | `~/.local/share/applications/s75-studio.desktop` |
| USB lock | `$XDG_RUNTIME_DIR/.aula-studio-usb.lock` or your home directory |

The app follows XDG overrides. Lighting drafts retain the earlier AULA Studio location. Back up these files before switching between versions. New multicolor drafts require S75 Studio 0.6.0 or later. Maps and macro projects are saved only when you export them. Keep copies of those files and of any image you upload. The keyboard cannot serve as a project backup.

Use `"$studio" --language ru` or `"$studio" --language en` to override the language for one launch. Theme choices are `--theme light`, `--theme dark` and `--theme system`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No USB device | Confirm the physical switch, cable and `lsusb -d 0c45:800a`. A shared USB ID alone does not establish the model. |
| Keyboard busy | Stop live playback with Esc and close other keyboard utilities. Retry after a few seconds. |
| Image upload failed | Check the display interface, reconnect the cable, select the image again and retry. |
| Qt platform plugin error | Check [Qt's Linux dependencies](https://doc.qt.io/qt-6/linux-requirements.html). On X11, check `libxcb-cursor0` and `libxkbcommon-x11-0` on Debian-based distributions. |
| A profile cannot be saved | Export to a new file. A damaged draft or an external edit is preserved instead of being overwritten. |

## Uninstall

For uv use `uv tool uninstall aula-s75-pro-linux`. For a virtual environment remove the dedicated environment created above. Remove the `s75-studio.desktop` launcher and only the udev rules you installed, then reload the rules and reconnect. Leave `~/.config/aula-studio` in place if you want to keep your drafts.
