"""CPU-only streaming Chinese recognition; audio never leaves the process."""
from pathlib import Path
from functools import lru_cache


@lru_cache(maxsize=1)
def _load_model(tokens, encoder, decoder, joiner, method, file_versions):
    import sherpa_onnx
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=tokens, encoder=encoder, decoder=decoder, joiner=joiner,
        num_threads=2, sample_rate=16000, feature_dim=80,
        decoding_method=method, max_active_paths=4, provider="cpu",
        enable_endpoint_detection=True,
    )


class OfflineRecognizer:
    def __init__(self, model_dir: str, decoding_method: str = "greedy_search"):
        import sherpa_onnx
        folder = Path(model_dir)
        def model(part):
            paths = sorted(folder.glob(f"{part}*.onnx"), key=lambda p: ("int8" not in p.name, p.name))
            if not paths:
                raise FileNotFoundError(f"模型目录缺少 {part}*.onnx：{folder}")
            return str(paths[0])
        tokens = folder / "tokens.txt"
        if not tokens.is_file():
            raise FileNotFoundError(f"模型目录缺少 tokens.txt：{folder}")
        paths = [str(tokens.resolve()), model("encoder"), model("decoder"), model("joiner")]
        paths = [str(Path(path).resolve()) for path in paths]
        versions = tuple((Path(path).stat().st_mtime_ns, Path(path).stat().st_size) for path in paths)
        self.recognizer = _load_model(*paths, decoding_method, versions)
        self.stream = self.recognizer.create_stream()
        self.prefix = ""
        self.ended = False
        self.last = ""

    def _decode(self):
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)
        return self.recognizer.get_result(self.stream).strip()

    def accept(self, pcm: bytes) -> tuple[str, bool]:
        import numpy as np
        if self.ended:
            raise RuntimeError("识别会话已结束")
        if len(pcm) % 2:
            raise ValueError("PCM16 数据长度必须为偶数")
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        self.stream.accept_waveform(16000, samples)
        text = self._decode()
        endpoint = self.recognizer.is_endpoint(self.stream)
        self.last = self.prefix + text
        if endpoint:
            self.prefix = self.last
            self.recognizer.reset(self.stream)
        return self.last, endpoint

    def finish(self) -> str:
        import numpy as np
        if not self.ended:
            self.stream.accept_waveform(16000, np.zeros(8000, dtype=np.float32))
            self.stream.input_finished()
            self.last = self.prefix + self._decode()
            self.ended = True
        return self.last

    def close(self):
        self.ended = True
        self.stream = None
        self.recognizer = None
