"""Install a pinned LaMa model once for offline image repair."""
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

MODEL = Path(__file__).resolve().with_name("lama.onnx")
REVISION = "c3c0c9e468934d62e79c329e35d82dd09ff8c444"
URL = f"https://huggingface.co/Carve/LaMa-ONNX/resolve/{REVISION}/lama_fp32.onnx"
SHA256 = "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"
SIZE = 208044816


def valid(path):
    if not path.is_file() or path.stat().st_size != SIZE:
        return False
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == SHA256


def install():
    if valid(MODEL):
        print("LaMa is installed and verified.")
        return
    print("Downloading the 208 MB LaMa model from Hugging Face...", flush=True)
    with NamedTemporaryFile(dir=MODEL.parent, suffix=".part", delete=False) as temp:
        path = Path(temp.name)
    try:
        with urlopen(URL, timeout=90) as response, path.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                if out.tell() + len(chunk) > SIZE:
                    raise ValueError("Unexpected model size.")
                out.write(chunk)
                print(f"\r{out.tell() * 100 // SIZE}%", end="", flush=True)
        if not valid(path):
            raise ValueError("The downloaded model failed verification.")
        path.replace(MODEL)
        print("\nLaMa is installed and verified.")
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError) as error:
        raise SystemExit(f"Model setup failed. {error} Run python download_model.py to retry.") from error
