"""Download the upstream small bilingual streaming model (manual invocation)."""
import argparse
import hashlib
import json
from pathlib import Path
import tarfile
import urllib.request
import shutil

NAME = "sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
HF_NAME = "sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20"
CHINESE_NAME = "sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30"


def download_huggingface(destination: Path, model_name=HF_NAME):
    repo = f"csukuangfj/{model_name}"
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true", timeout=30) as r:
        entries = json.load(r)
    root = destination / model_name
    manifest = []
    for item in entries:
        name = item["path"]
        if not (name.endswith(".int8.onnx") and name.startswith(("encoder", "decoder", "joiner")) or model_name == CHINESE_NAME and name == "decoder.onnx" or name == "tokens.txt" or name.startswith("test_wavs/") and name.endswith(".wav")):
            continue
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        expected = item.get("lfs", {}).get("oid")
        if not target.exists() or target.stat().st_size != item["size"]:
            partial = target.with_suffix(target.suffix + ".partial")
            print(f"Downloading {name} ({item['size']} bytes)", flush=True)
            offset = partial.stat().st_size if partial.exists() else 0
            request = urllib.request.Request(f"https://huggingface.co/{repo}/resolve/main/{name}?download=true", headers={"Range": f"bytes={offset}-"} if offset else {})
            with urllib.request.urlopen(request, timeout=45) as response, partial.open("ab" if offset and response.status == 206 else "wb") as out:
                shutil.copyfileobj(response, out)
            if partial.stat().st_size != item["size"]:
                raise ValueError(f"文件长度不符：{name}")
            partial.replace(target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if expected and digest != expected:
            raise ValueError(f"SHA256 不符：{name}")
        manifest.append({"path": name, "sha256": digest, "lfs_sha256": expected})
    (root / "model-source.json").write_text(json.dumps({"source": f"https://huggingface.co/{repo}", "files": manifest}, indent=2), encoding="utf-8")
    return root


def download(destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / f"{NAME}.tar.bz2"
    partial = archive.with_suffix(".partial")
    if not archive.exists():
        urllib.request.urlretrieve(URL, partial)
        partial.replace(archive)
    root = destination.resolve()
    with tarfile.open(archive, "r:bz2") as source:
        members = source.getmembers()
        for entry in members:
            target = (root / entry.name).resolve()
            if not target.is_relative_to(root) or not (entry.isfile() or entry.isdir()):
                raise ValueError(f"不安全的归档成员：{entry.name}")
        source.extractall(root, members=members)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (destination / "model-source.json").write_text(json.dumps({"url": URL, "sha256": digest,
        "note": "本地下载校验值，非上游签名。分发前确认上游模型许可。"}, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination / NAME


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, default=Path("models"))
    parser.add_argument("--source", choices=["huggingface", "github"], default="huggingface")
    parser.add_argument("--model", choices=["bilingual-2023", "chinese-2025"], default="bilingual-2023")
    args = parser.parse_args()
    if args.source == "github" and args.model != "bilingual-2023":
        parser.error("chinese-2025 is available from huggingface only")
    print(download_huggingface(args.destination, CHINESE_NAME if args.model == "chinese-2025" else HF_NAME) if args.source == "huggingface" else download(args.destination))
