# Verification for 0.6.1

Tested on 17 December 2026. These observations apply to one wired AULA S75 Pro, firmware 1.10, on CachyOS x86-64. They do not establish compatibility with every hardware revision.

## Physical keyboard

The opt-in test used an offscreen Qt window, isolated profiles, synthetic key pulses and a transport guard that rejects persistent writes. The real keyboard received temporary RGB frames. The test read back all 80 RGB values on sampled frames, checked each restored snapshot, then compared the saved lighting block before and after the entire run.

| Run | Accepted frames | Refused attempts | Sampled frames matching all keys |
| --- | ---: | ---: | ---: |
| Built-in effect preview | 32 | 0 | 3 |
| Per-key preview | 52 | 0 | 5 |
| Mixed effects, live edit and stop | 169 | 0 | 16 |
| Flash, eight colors and synthetic presses on 79 keys | 52 | 0 | 5 |
| Garland, live change from two to eight colors | 170 | 0 | 16 |

The previous animation resumed. The saved lighting block was unchanged. USB discovery and the battery request also succeeded. A battery response confirms that a bucket was returned, not the physical accuracy of the charge estimate.

A separate repeat of the built-in preview saw one rejected transfer. The keyboard accepted all 32 frames and the restored snapshot matched. One exchange needed a retry, so the strict test stopped after that preview. The script now reports whether a rejection occurred during playback or restoration. The table shows the last complete run.

This run did not read real keystrokes or overwrite the clock, display, lighting presets, case mode, settings, key layers or macro library. Their encoders, transport ordering and failure paths are tested with simulated devices. Physical persistence across a power cycle and those writes still need independent testing on a spare board.

## Automated checks

The still-frame dialog was tested with an emulated transport, including cancellation, reconnect and mismatched readback. A persistent upload followed by wireless use has not been tested on this keyboard.

The offline suite covers USB rejection and recovery, validation before writes, bursty previews, input masks, per-key rendering, palette editing, profile migration, concurrent drafts, keyboard navigation, USB disconnects, clipboard operations, media decoding and interruption, clock packets, packaging and localization.

The installed wheel was tested with CPython 3.11, 3.13 and 3.14 using PySide6 Essentials 6.12.1, Pillow 13.0.0 and hidapi 0.16.0. A compatibility run used CPython 3.11, PySide6 Essentials 6.7.3, Pillow 10.3.0 and hidapi 0.14.0.post4. Prefer current dependency releases for day-to-day use. The [Linux workflow](https://github.com/mshgn4zzz/aula-s75-pro-linux/actions/workflows/ci.yml) tests fresh installations without USB access.

To reproduce the physical test, review [the verification script](../scripts/verify_device.py), close other keyboard utilities and connect one S75 Pro by USB. From a checkout with the package installed in your active environment, run the read-only check first.

```sh
python scripts/verify_device.py
```

The following opt-in command temporarily changes the key LEDs and includes animated flashes. It does not write the display or saved settings.

```sh
python scripts/verify_device.py --preview --seconds 10
```

Frame counts during timed playback depend on USB latency. A busy response, a mismatched readback or an unverified restoration fails the run. The test prints counts and status without collecting raw USB dumps.
