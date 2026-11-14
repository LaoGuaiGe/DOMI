"""Explicit user-configured streaming gateway; no implicit cloud fallback."""
import json
import time
from urllib.parse import urlsplit
from websockets.sync.client import connect


class OnlineRecognizer:
    def __init__(self, endpoint):
        parsed = urlsplit(endpoint)
        if parsed.scheme != 'wss' and not (parsed.scheme == 'ws' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')):
            raise ValueError('在线网关必须使用 wss://；仅本机调试允许 ws://')
        if parsed.username or parsed.password:
            raise ValueError('地址不能包含用户名或密钥')
        self.ws = connect(endpoint, open_timeout=10, close_timeout=1, max_size=1024*1024)
        self.ws.send(json.dumps({'type':'start', 'sample_rate':16000, 'format':'pcm_s16le', 'language':'zh'}))
        self.text = ''

    def accept(self, pcm):
        self.ws.send(pcm)
        final = False
        while True:
            try:
                data = json.loads(self.ws.recv(timeout=0))
            except TimeoutError:
                break
            if data.get('type') == 'error':
                raise RuntimeError('在线识别服务返回错误')
            self.text = str(data.get('text', self.text))
            final = bool(data.get('final', False))
        return self.text, final

    def finish(self):
        self.ws.send(json.dumps({'type':'finish'}))
        deadline = time.monotonic() + 15
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('在线识别收尾超时')
            data = json.loads(self.ws.recv(timeout=min(10, remaining)))
            if data.get('type') == 'error':
                raise RuntimeError('在线识别服务返回错误')
            self.text = str(data.get('text', self.text))
            if data.get('type') == 'done':
                return self.text

    def close(self):
        self.ws.close()
