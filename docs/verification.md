# Verification for 0.7.0

Tested on 17 December 2026 on one AULA S75 Pro with firmware 1.10, USB `0c45:800a`, a paired `05ac:024f` receiver and CachyOS x86-64. These results cover this specific setup.

## Physical receiver

| Check | Observation |
| --- | --- |
| Identity and battery | Model response matched the S75 Pro. The receiver reported 100%. This does not establish charge accuracy. |
| Temporary lighting | 100 column reports were acknowledged in 6.50 s. A person at the keyboard confirmed a moving wave. |
| Persistent lighting | The receiver acknowledged the mode and 21 color reports. The alternating layout was confirmed visually. After switching to USB, all 80 keys matched the requested colors within two PWM levels. |
| Display | One 135 × 240 still image used 2,324 data reports and took 55.08 s. The image was confirmed on the keyboard. |
| Shortcut | A physical Fn + Backspace hold was detected on the receiver with the dedicated event filter. The initial meter lit the digits and the F row above them. |

The full 120-frame animation was restored over USB in 214.52 s using 1,899 payload blocks. A complete 120-frame **wireless** upload was not attempted. Its roughly 110-minute estimate comes from the measured single-frame transfer. The image slot has no verified readback. The radio clock packet, alternate receiver ID and recovery from an interrupted image upload still need hardware testing.

## Physical USB

The shortcut change was verified by reading the Fn layer again. A physical hold and release were observed with the keyboard connected over USB and again over radio. After selecting F1–F10, the USB test compared all 80 RGB values with the expected indicator and returning animation across rapid repeats. Separate scripted holds tested a static keyboard layout, Flow and Garland. Each release returned to the matching layout or the next frame of that scene. No persistent lighting write occurred during those checks.

A longer live session accepted 14,765 frames with no refused attempts. A separate background helper run sampled complete 80-key readbacks and yielded the device to foreground jobs. In the following opt-in test the hardware guard blocked persistent writes. The test used an offscreen Qt window, isolated profiles and synthetic presses for reactive effects.

| Run | Accepted frames | Refused attempts | Sampled frames matching all keys |
| --- | ---: | ---: | ---: |
| Preset preview | 32 | 0 | 3 |
| Per-key preview | 52 | 0 | 5 |
| Mixed effects, live edit and stop | 99 | 0 | 9 |
| Flash, eight colors and synthetic presses on 79 keys | 52 | 0 | 5 |
| Garland, live change from two to eight colors | 100 | 0 | 10 |

All five restored snapshots matched. The initial stored lighting was static and the saved block was unchanged at the end. Frame delivery times measure host transfers and acknowledgements. They do not measure switch travel or LED response time. The F-only radio threshold is covered by packet and layout tests. The physical receiver check above used the two-row threshold.

## Automated checks

The offline suite covers USB rejection and recovery, receiver identity and checksum validation, disconnects, input filtering, rapid release and re-press, background handoff, per-key rendering, palette editing, concurrent drafts, keyboard navigation, media conversion, clock packets, interrupted transfers, packaging and localization. Layer and macro replacement, application settings and failure paths use simulated devices. The [Linux workflow](https://github.com/mshgn4zzz/aula-s75-pro-linux/actions/workflows/ci.yml) tests wheel installations without hardware.

Additional offscreen checks exercise English and Russian, both themes, USB and 2.4 GHz, scale factors 1, 1.5 and 2, and five window sizes between 850 × 600 and 1600 × 920.

## Reproduce the hardware checks

Review [verify_device.py](../scripts/verify_device.py) and [verify_radio.py](../scripts/verify_radio.py). Close other keyboard utilities. From a checkout with the package installed in your active environment, connect one S75 Pro and use the read-only status check for its current connection.

```sh
python scripts/verify_device.py
```

For the receiver, disconnect the cable, select 2.4 GHz and tap Shift first.

```sh
python scripts/verify_radio.py
```

The following opt-in commands temporarily change the key LEDs and include animated flashes. Use only the command for your current connection. Neither writes the display or saved settings.

```sh
python scripts/verify_device.py --preview --seconds 6
python scripts/verify_radio.py --columns
```

Frame counts during timed playback depend on latency. The wired test checks readbacks and restoration. The radio test checks acknowledgements and needs visual confirmation. Neither script collects raw input events.
