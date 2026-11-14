"""Bounded audio session queue. No Qt or platform dependencies."""
import queue
import threading
import time
import uuid


class AudioSession:
    def __init__(self, max_chunks=128):
        self.id = uuid.uuid4().hex
        self.queue = queue.Queue(maxsize=max_chunks)
        self.lock = threading.Lock()
        self.finished = False
        self.cancelled = False

    def push(self, pcm: bytes):
        if len(pcm) % 2:
            raise ValueError("PCM16 音频字节数必须为偶数")
        with self.lock:
            if self.finished or self.cancelled:
                return False
            try:
                self.queue.put_nowait(pcm)
            except queue.Full:
                self.cancelled = True
                raise RuntimeError("识别处理积压，已停止本次输入")
            return True

    def finish(self):
        with self.lock:
            self.finished = True

    def cancel(self):
        with self.lock:
            self.cancelled = True


class StableText:
    """Append prefixes seen twice and unchanged for a minimum hold interval.

    Ages belong to character positions, so appending a tentative suffix does not
    restart the stability timer of an unchanged prefix. No erasing is performed.
    """
    def __init__(self, hold_ms=300, clock=None):
        if hold_ms < 0:
            raise ValueError("hold_ms must be non-negative")
        self.hold_seconds = hold_ms / 1000.0
        self.clock = clock or time.monotonic
        self.previous = ""
        self.committed = ""
        self._since = []
        self._observations = []

    def update(self, text, final=False, now=None):
        now = self.clock() if now is None else now
        common = 0
        for left, right in zip(self.previous, text):
            if left != right:
                break
            common += 1
        self._since = self._since[:common] + [now] * (len(text) - common)
        self._observations = [count + 1 for count in self._observations[:common]] + [1] * (len(text) - common)
        self.previous = text

        # A provisional truncation is not a revision of absent characters.
        # A differing character within an already emitted prefix is unsafe.
        overlap = min(len(text), len(self.committed))
        if text[:overlap] != self.committed[:overlap]:
            return "", True
        if len(text) < len(self.committed):
            return "", bool(final)
        if final:
            stable_end = len(text)
        else:
            stable_end = len(self.committed)
            while stable_end < len(text):
                if (self._observations[stable_end] < 2 or
                        now - self._since[stable_end] + 1e-12 < self.hold_seconds):
                    break
                stable_end += 1
        delta = text[len(self.committed):stable_end]
        self.committed = text[:stable_end]
        return delta, False
