"""Downloads the look model (DINOv2 small, Apache 2.0) and checks that it is the exact file we tested."""
import hashlib
import sys
import urllib.request
from pathlib import Path

URL = ("https://huggingface.co/onnx-community/dinov2-small/resolve/"
       "8b1f705a3a7f6f062f6bdd21986c1583d3ef105d/onnx/model.onnx")
SHA256 = "f22797eabf810a75e41de68d378541ebea372122b25c4ce3ef25ff618250c20a"
TARGET = Path(__file__).resolve().parent.parent / "models" / "dinov2-small.onnx"


def main() -> int:
    if TARGET.exists() and hashlib.sha256(TARGET.read_bytes()).hexdigest() == SHA256:
        print("Model is already in place")
        return 0
    TARGET.parent.mkdir(exist_ok=True)
    with urllib.request.urlopen(URL, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        print("Downloaded model does not match the expected checksum", file=sys.stderr)
        return 1
    TARGET.write_bytes(data)
    print(f"Saved {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
