"""Reproduce raw recognition of a regression phrase across two models."""
import json
import time
import wave
import unicodedata
from pathlib import Path
from voice_client.recognition import OfflineRecognizer


def run(model, method, wav="build/qa/project-workflow.wav", expected="个人项目通用工作流"):
    started = time.perf_counter()
    recognizer = OfflineRecognizer(str(model), decoding_method=method)
    loaded = time.perf_counter()
    updates = []
    with wave.open(wav, "rb") as source:
        assert (source.getframerate(), source.getnchannels(), source.getsampwidth()) == (16000, 1, 2)
        while pcm := source.readframes(1600):
            text, endpoint = recognizer.accept(pcm)
            if not updates or text != updates[-1]:
                updates.append(text)
    result = recognizer.finish()
    recognizer.close()
    normalize = lambda value: "".join(c for c in value if not unicodedata.category(c).startswith("P") and not c.isspace())
    return {"model": model.name, "method": method, "load_seconds": loaded-started,
            "decode_seconds": time.perf_counter()-loaded, "raw_updates": updates,
            "wav": wav, "final": result, "expected": expected, "exact_match": result == expected,
            "normalized_match": normalize(result) == normalize(expected)}


results = [run(Path("models") / model, method)
           for model in ["sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20", "sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30"]
           for method in ["greedy_search", "modified_beam_search"]]
for index, expected in enumerate(["个人项目通用工作流", "请看看这个项目，人人都能使用", "我们明天开会讨论项目方案"]):
    for model in ["sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20", "sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30"]:
        results.append(run(Path("models") / model, "greedy_search", f"build/qa/phrase-{index}.wav", expected))
report = {"input": "SAPI synthetic project-workflow.wav; not human speech accuracy evaluation", "runs": results}
Path("docs/validation/model-comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
