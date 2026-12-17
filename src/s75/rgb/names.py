from s75.i18n import tr

EFFECTS = list(
    enumerate(
        (
            tr("Disabled"),
            tr("Steady light"),
            tr("Flash on press"),
            tr("Fade on press"),
            tr("Twinkle"),
            tr("Flutter"),
            tr("Kaleidoscope"),
            tr("Breathing"),
            tr("Spectrum"),
            tr("Outward"),
            tr("Scroll"),
            tr("Wave"),
            tr("Spin"),
            tr("Burst"),
            tr("Beam"),
            tr("Ripple"),
            tr("Flow"),
            tr("Pulse"),
            tr("Diagonal"),
            tr("Pendulum"),
        )
    )
)
EFFECT_NAMES = dict(EFFECTS)
BAR = [
    (32, tr("Rainbow flow")),
    (33, tr("Spectrum")),
    (34, tr("One color")),
    (35, tr("Breathing")),
    (36, tr("Disabled")),
]
