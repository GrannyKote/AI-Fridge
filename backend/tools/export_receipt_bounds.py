"""Offline H1 conversion only. Never import torch from the inference service."""
import argparse
from hashlib import sha256
from pathlib import Path


def load_heads(paths):
    import torch
    from torch import nn
    from torchvision.models import mobilenet_v3_small

    class Head(nn.Module):
        def __init__(self):
            super().__init__()
            self.reduce = nn.Conv2d(576, 16, 1)
            self.out = nn.Linear(16 * 7 * 7, 4)

        def forward(self, x):
            return self.out(self.reduce(x).relu().flatten(1)).sigmoid()

    class Bounds(nn.Module):
        def __init__(self):
            super().__init__()
            self.features = mobilenet_v3_small(weights=None).features
            self.first = Head()
            self.second = Head()

        def forward(self, image):
            maps = self.features(image)
            return (self.first(maps) + self.second(maps)) * 0.5

    model = Bounds()
    a, b = [torch.load(path, map_location="cpu", weights_only=True) for path in paths]
    model.features.load_state_dict(a["features"])
    if (a["features"].keys() != b["features"].keys()
            or not all(torch.equal(t, b["features"][k]) for k, t in a["features"].items())):
        raise ValueError("H1 feature extractors differ")
    model.first.load_state_dict(a["head"])
    model.second.load_state_dict(b["head"])
    return model.eval()


def export(paths, destination):
    import io
    import onnx
    import torch

    torch.set_num_threads(1)
    model = load_heads(paths)
    buf = io.BytesIO()
    torch.onnx.export(model, (torch.zeros(1, 3, 224, 224),), buf, input_names=["image"],
                      output_names=["bounds"], opset_version=17, dynamo=False)
    data = buf.getvalue()
    onnx.checker.check_model(data)
    with destination.open("xb") as output:
        output.write(data)
    print(f"bytes={len(data)} sha256={sha256(data).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", nargs=2, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    export(args.weights, args.output)
