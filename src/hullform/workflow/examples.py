"""Export the three public hull inputs from the installed distribution."""

from importlib.resources import files
from pathlib import Path

EXAMPLE_FILES = ("monohull.yaml", "catamaran.yaml", "trimaran.yaml")


def export_examples(output: Path) -> None:
    bundle = files("hullform").joinpath("examples")
    payload = {name: bundle.joinpath(name).read_bytes() for name in EXAMPLE_FILES}
    output.mkdir(parents=True, exist_ok=False)
    written = []
    try:
        for name, content in payload.items():
            path = output / name
            with path.open("xb") as stream:
                written.append(path)
                stream.write(content)
    except OSError:
        for path in written:
            path.unlink()
        output.rmdir()
        raise
