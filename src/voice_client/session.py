"""Bounded audio session queue. No Qt or platform dependencies."""
import queue
import threading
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
    """Commit only a common prefix; never erase text in another application."""
    def __init__(self):
        self.previous = ""
        self.committed = ""

    def update(self, text, final=False):
        if final:
            stable = text
        else:
            size = 0
            for left, right in zip(self.previous, text):
                if left != right:
                    break
                size += 1
            stable = text[:size]
        self.previous = text
        if not stable.startswith(self.committed):
            # A late revision cannot safely be applied through generic key input.
            return "", True
        delta = stable[len(self.committed):]
        self.committed = stable
        return delta, False
