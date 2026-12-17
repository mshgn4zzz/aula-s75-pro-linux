import argparse
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "images"


def render(language: str, animate: bool):
    from PySide6.QtGui import QImage

    from s75 import app
    from s75.device import usb
    from s75.pages.background import BackgroundDialog
    from s75.pages.onboard import OnboardDialog
    from s75.pages.still import StillDialog
    from s75.rgb.onboard import Onboard
    from s75.rgb.palette import GARLAND
    from s75.rgb.presets import studio_profile
    from s75.storage import DATA

    if DATA.parent != Path(os.environ["XDG_CONFIG_HOME"]):
        raise RuntimeError("Run with a temporary config directory")
    gui = app.create_app()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (
        patch.object(app, "find_port", return_value=b"/dev/demo-s75"),
        patch.object(usb, "open_port", side_effect=AssertionError),
    ):
        window = app.Window()
        window.resize(1176, 792)
        window.poll.stop()
        window.show()
        lights = window.lights
        editor = lights.editor

        def frame(t):
            lights.animation.stop()
            gui.processEvents()
            lights.board.set_colors(lights.frame(t))
            gui.processEvents()
            return window.grab()

        def save(name, t=0.9):
            frame(t)
            path = OUTPUT / f"{name}-{language}.png"
            if not frame(t).save(str(path)):
                raise OSError(path)

        lights.switch(1)
        lights.mix_example()
        editor.select({39, 56, 57, 58})
        editor.pick_mode(16)
        editor.pick_scheme(1)
        editor.set_color("#ff9756")
        editor.pick_target(0)
        editor.set_color("#ff4874")
        editor.add_color()
        editor.set_color("#ba65ff")
        lights.touches.clear()
        save("per-key")

        for color in ("#51bcff", "#42f9ab", "#ffcd48", "#f84776", "#2f7ae4"):
            editor.picker.bar.add.click()
            editor.set_color(color)
        editor.pick_target(3)
        save("eight-colors")

        lights.use_studio_profile(studio_profile(GARLAND))
        save("garland", 1.71)
        dialog = StillDialog(lights, lights.frame(1.71), lights.stream_scene(), 1.71)
        dialog.show()
        dialog.timeline.setValue(42)
        gui.processEvents()
        if not dialog.grab().save(str(OUTPUT / f"still-{language}.png")):
            raise OSError("Could not save frame dialog image")
        dialog.reject()
        for name, view in (
            ("onboard", OnboardDialog(window, Onboard.from_profile(lights.profile()))),
            ("columns", BackgroundDialog(window, lights.profile(), wireless=True)),
        ):
            view.show()
            if name == "onboard":
                view.switch(0)
            gui.processEvents()
            view.timer.stop()
            if name == "columns":
                view.shortcut.setChecked(True)
                view.timer.stop()
                view.board.set_colors(view.motion.radio_frame(0.65).preview())
            gui.processEvents()
            if not view.grab().save(str(OUTPUT / f"{name}-{language}.png")):
                raise OSError("Could not save dialog image")
            view.reject()
        if animate:
            window.resize(980, 672)
            frames = []
            for index in range(84):
                image = frame(index / 15).toImage().convertToFormat(QImage.Format_RGB888)
                frames.append(
                    Image.frombytes(
                        "RGB",
                        image.size().toTuple(),
                        bytes(image.constBits()),
                        "raw",
                        "RGB",
                        image.bytesPerLine(),
                    )
                )
            frames[0].save(
                OUTPUT / f"garland-{language}.webp",
                save_all=True,
                append_images=frames[1:],
                duration=67,
                loop=0,
                quality=91,
                method=5,
            )
        window.close()


def main():
    parser = argparse.ArgumentParser(
        description="Render examples with an isolated, offscreen Qt application."
    )
    parser.add_argument("--language", choices=("en", "ru"), default="en")
    parser.add_argument("--animate", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(
            QT_QPA_PLATFORM="offscreen",
            QT_SCALE_FACTOR="1",
            XDG_CONFIG_HOME=temp,
            XDG_RUNTIME_DIR=temp,
            S75_THEME="dark",
            S75_LANGUAGE=args.language,
        )
        render(args.language, args.animate)


if __name__ == "__main__":
    main()
