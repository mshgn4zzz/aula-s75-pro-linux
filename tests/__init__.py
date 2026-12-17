import os
import tempfile

sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    QT_QPA_PLATFORM="offscreen",
    XDG_CONFIG_HOME=sandbox.name,
    XDG_RUNTIME_DIR=sandbox.name,
    S75_LANGUAGE="ru",
)
