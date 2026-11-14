"""In-memory timing only; never stores recognized text or audio."""
import time


class SessionMetrics:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.started = clock()
        self.first_result = self.first_commit = self.stop_requested = self.completed = None

    def result(self):
        if self.first_result is None:
            self.first_result = self.clock()

    def committed(self):
        if self.first_commit is None:
            self.first_commit = self.clock()

    def stopping(self):
        if self.stop_requested is None:
            self.stop_requested = self.clock()

    def finish(self):
        self.completed = self.clock()

    def summary(self):
        def elapsed(value, start):
            return None if value is None or start is None else round((value - start) * 1000)
        return dict(first_result_ms=elapsed(self.first_result, self.started),
                    first_commit_ms=elapsed(self.first_commit, self.started),
                    tail_ms=elapsed(self.completed, self.stop_requested))
