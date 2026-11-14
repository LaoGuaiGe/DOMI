import json
import threading
from websockets.sync.client import connect
from voice_client.device_server import DeviceServer


def test_audio_roundtrip():
    events = []
    finished = threading.Event()
    server = DeviceServer('127.0.0.1', 0, 'test-secret',
                          lambda: events.append('start'),
                          lambda pcm: events.append(pcm),
                          lambda: finished.set(), events.append)
    server.start()
    try:
        with connect(f'ws://127.0.0.1:{server.port}') as client:
            client.send(json.dumps({'type': 'hello', 'token': 'test-secret'}))
            assert json.loads(client.recv())['type'] == 'ready'
            client.send('{"type":"start"}')
            client.send(b'\x01\x00' * 160)
            client.send('{"type":"finish"}')
            assert finished.wait(3)
            assert events == ['start', b'\x01\x00' * 160]
    finally:
        server.stop()


def test_bad_auth():
    server = DeviceServer('127.0.0.1', 0, 'secret', lambda: None,
                          lambda pcm: None, lambda: None, lambda err: None)
    server.start()
    try:
        with connect(f'ws://127.0.0.1:{server.port}') as client:
            client.send('{"type":"hello","token":"wrong"}')
            import pytest
            from websockets.exceptions import ConnectionClosed
            with pytest.raises(ConnectionClosed):
                client.recv()
    finally:
        server.stop()
