"""Install the pinned Daniela ONNX model and configuration during image build."""

import hashlib
import sys
from pathlib import Path
from urllib.request import urlopen

BASE = ("https://huggingface.co/rhasspy/piper-voices/resolve/"
        "670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/es/es_AR/daniela/high/")
FILES = {
    "es_AR-daniela-high.onnx": "7ceb1fc0dab349418c5b54a639ae9ee595212d7c9ea422220d8419163d5cc985",
    "es_AR-daniela-high.onnx.json": (
        "aedbf69647e1d754c62ecf8e0366ca5f16af3e768e3c6b5329af6eb6bde3852b"
    ),
}


def install(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = directory / name
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            with urlopen(BASE + name, timeout=90) as source, temporary.open("wb") as output:
                digest = hashlib.sha256()
                while data := source.read(1024 * 1024):
                    digest.update(data)
                    output.write(data)
            if digest.hexdigest() != expected:
                raise RuntimeError(f"Checksum inválido para {name}")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    install(Path(sys.argv[1]))
