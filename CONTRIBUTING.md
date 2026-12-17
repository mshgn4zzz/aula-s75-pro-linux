# Contributing to S75 Studio

English and Russian reports are welcome. Include the app version, Linux distribution, desktop, connection type, model, firmware if known, and steps to reproduce. `s75-studio --diagnose` checks USB and receiver access without sending a command. Remove usernames and other personal details from logs. Never post raw input events or private macros.

## Run locally

From the repository root, create a Python 3.11+ environment and install the project.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e . ruff==0.17.7 mypy==2.5.0 build
s75-studio --language en --theme dark
```

To test the release artifact, build it and install the wheel into a separate environment.

```sh
ruff check .
ruff format --check .
python -m mypy
python -m build
python3 -m venv .venv-wheel
.venv-wheel/bin/python -m pip install dist/*.whl
.venv-wheel/bin/python -m pip check
.venv-wheel/bin/python -m unittest discover -v
```

The suite runs Qt offscreen with temporary configuration and simulated USB devices. The [physical verification procedure](docs/verification.md) is a separate opt-in check. Never add a real device write to the default test suite or CI.

## Where changes belong

| Path | Responsibility |
| --- | --- |
| `src/s75/device` | HID transport, packet validation, display conversion, Linux input filtering |
| `src/s75/rgb` | Palette interpolation, scenes, profile compatibility and frame scheduling |
| `src/s75/pages` | User actions, selection, editing and confirmation dialogs |
| `src/s75/widgets` | Reusable controls, layout and keyboard drawing |
| `src/s75/assets` | Theme, icons and Russian translations |
| `src/s75/files.py` and `storage.py` | Bounded JSON I/O, atomic saves and draft conflict detection |
| `src/s75/udev` | Separate rules for USB, receiver control, shortcut and reactive input |
| `src/s75/background.py` and `daemon.py` | User preferences, foreground priority and headless rendering |
| `typings/hidraw.pyi` | Type signatures for the Linux HID functions used by the app |

## Engineering conventions

- Follow [PEP 8](https://peps.python.org/pep-0008/) and the [Ruff configuration](https://docs.astral.sh/ruff/configuration/) in `pyproject.toml`. Use precise names and put device observations in [USB notes](docs/usb.md).
- Keep packaging in the [PyPA src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/). Run tests against an installed wheel so that missing assets and undeclared dependencies fail early.
- Perform blocking USB and media work in [Qt worker threads](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QThread.html). Access widgets on the GUI thread. Use [scheduled widget updates](https://doc.qt.io/qt-6/qwidget.html#update) and stop unnecessary timers when hidden.
- Write local files with [QSaveFile](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QSaveFile.html). Preserve unknown, damaged and concurrently modified drafts. Test compatibility before changing a schema.
- Validate a complete payload before opening a write transaction. Test short transfers, cancellation and uncertain replies. Document which operations persist and how they were verified.
- Mark UI strings with `tr("English text")`. Add the corresponding entry to `assets/ru.json` with matching named placeholders. Check both languages at 850 × 600 and the default size.
- Keep CI permissions narrow and use full commit IDs for [GitHub Actions dependencies](https://docs.github.com/en/actions/reference/security/secure-use). Exclude personal profiles, display images, firmware and raw device logs from changes.

To refresh the examples with generated demo data and an isolated Qt instance, run `python scripts/render_examples.py --language en --animate` and `python scripts/render_examples.py --language ru`.
