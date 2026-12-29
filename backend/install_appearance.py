"""Explicit, one-time installation of the Apache-2.0 ONNX Model Zoo MobileNet v2-12."""
import argparse
from pathlib import Path
from urllib.request import urlopen

from app.services.appearance import MAX_MODEL_BYTES, verified

URL = ("https://huggingface.co/onnxmodelzoo/mobilenetv2-12/resolve/"
       "23a2a25eaaa6fcd61865414c8a1acf13dda66b7a/mobilenetv2-12.onnx")


def install(destination):
    if destination.exists():
        raise FileExistsError("Выберите новый путь: файл уже существует.")
    with urlopen(URL, timeout=60) as response:
        weights = response.read(MAX_MODEL_BYTES + 1)
    if not verified(weights):
        raise ValueError("Контрольная сумма модели не совпадает. Файл не установлен.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as output:
        output.write(weights)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    install(parser.parse_args().destination)
