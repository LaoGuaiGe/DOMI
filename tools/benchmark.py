"""Measure decode time on a real 16 kHz mono PCM16 WAV."""
import argparse
import json
import time
import wave
from pathlib import Path
from voice_client.recognition import OfflineRecognizer


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model")
    p.add_argument("wav")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    start = time.perf_counter()
    recognizer = OfflineRecognizer(args.model)
    loaded = time.perf_counter()
    with wave.open(args.wav, "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
            raise ValueError("需要 16kHz 单声道 PCM16 WAV")
        duration = f.getnframes() / 16000
        consumed = 0
        first_audio = None
        first_wall = None
        while data := f.readframes(1600):
            consumed += len(data) / 2 / 16000
            partial, _ = recognizer.accept(data)
            if partial and first_audio is None:
                first_audio = consumed
                first_wall = time.perf_counter() - loaded
    text = recognizer.finish()
    elapsed = time.perf_counter() - loaded
    result = {"load_seconds": loaded-start, "audio_seconds": duration,
        "decode_seconds": elapsed, "rtf": elapsed/duration if duration else None,
        "first_result_audio_seconds": first_audio, "first_result_wall_seconds": first_wall,
        "input_mode": "unpaced_wav_chunks_100ms_no_sleep",
        "note": "Not microphone latency or paced realtime latency; first result includes any leading silence.",
        "wav": args.wav, "text": text}
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    print(serialized)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    recognizer.close()


if __name__ == "__main__":
    main()
