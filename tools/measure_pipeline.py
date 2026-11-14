"""Paced WAV benchmark, not microphone or system-input latency measurement."""
import argparse
import hashlib
import json
import time
import wave
from pathlib import Path

from voice_client.recognition import OfflineRecognizer, _load_model
from voice_client.session import StableText


def measure(model, wav_path, method, hold_ms):
    loaded_at = time.perf_counter()
    recognizer = OfflineRecognizer(str(model), decoding_method=method)
    load_seconds = time.perf_counter() - loaded_at
    stable = StableText(hold_ms=hold_ms)
    first_asr = first_commit = None
    sent, conflicts = [], []
    start = time.perf_counter()
    with wave.open(str(wav_path), 'rb') as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError('Expected 16 kHz mono PCM16 WAV')
        duration = wav.getnframes() / 16000
        consumed = 0.0
        while pcm := wav.readframes(1600):
            consumed += len(pcm) / 32000
            # Deliver each block only when its full duration would be captured.
            time.sleep(max(0, start + consumed - time.perf_counter()))
            text, endpoint = recognizer.accept(pcm)
            elapsed = time.perf_counter() - start
            if text and first_asr is None:
                first_asr = elapsed
            delta, conflict = stable.update(text, final=endpoint, now=elapsed)
            if delta:
                sent.append(delta)
                if first_commit is None:
                    first_commit = elapsed
            if conflict:
                conflicts.append({'seconds': elapsed, 'text': text})
    audio_ended = time.perf_counter()
    final_text = recognizer.finish()
    elapsed = time.perf_counter() - start
    delta, conflict = stable.update(final_text, final=True, now=elapsed)
    if delta:
        sent.append(delta)
        if first_commit is None:
            first_commit = elapsed
    if conflict:
        conflicts.append({'seconds': elapsed, 'text': final_text})
    recognizer.close()
    return {
        'load_seconds': load_seconds, 'audio_seconds': duration,
        'first_asr_seconds': first_asr, 'first_commit_seconds': first_commit,
        'tail_seconds': time.perf_counter() - audio_ended,
        'total_pipeline_seconds': time.perf_counter() - start,
        'final_text': final_text, 'sent_concat': ''.join(sent),
        'sent_matches_final': ''.join(sent) == final_text,
        'conflicts': conflicts, 'commit_chunks': sent,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', type=Path, default=Path('models/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30'))
    parser.add_argument('--wav', type=Path, default=Path('tests/fixtures/project-workflow-synthetic.wav'))
    parser.add_argument('--method', default='greedy_search')
    parser.add_argument('--hold-ms', type=int, default=300)
    parser.add_argument('--output', type=Path, default=Path('docs/validation/0.2.0-pipeline.json'))
    args = parser.parse_args()
    _load_model.cache_clear()
    report = {
        'measurement': 'paced WAV, CPU, 100 ms blocks, no real microphone or system text injection',
        'latency_origin': 'first audio sample including leading silence; not speech-onset-normalized',
        'cold_definition': 'in-process model cache cleared; operating-system disk cache not cleared',
        'model': str(args.model), 'method': args.method, 'hold_ms': args.hold_ms,
        'wav': str(args.wav), 'wav_sha256': hashlib.sha256(args.wav.read_bytes()).hexdigest(),
        'cold': measure(args.model, args.wav, args.method, args.hold_ms),
        'warm': measure(args.model, args.wav, args.method, args.hold_ms),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
