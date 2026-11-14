"""Authenticated, single-device PCM transport. Callbacks run off the GUI thread."""
import hmac
import json
import threading


class DeviceServer:
    def __init__(self, host, port, token, on_start, on_audio, on_finish, on_error):
        if not token:
            raise ValueError('设备配对口令不能为空')
        self.host, self.port, self.token = host, port, token
        self.on_start, self.on_audio = on_start, on_audio
        self.on_finish, self.on_error = on_finish, on_error
        self._server = self._thread = self._active = None
        self._lock = threading.Lock()

    def start(self):
        from websockets.sync.server import serve
        if self._server is not None:
            raise RuntimeError('接收器已经启动')
        self._server = serve(self._handle, self.host, self.port,
                             max_size=65536, max_queue=8)
        self.port = self._server.socket.getsockname()[1]
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        daemon=True, name='device-server')
        self._thread.start()

    def _handle(self, connection):
        recording = False
        owned = False
        try:
            hello = json.loads(connection.recv(timeout=5))
            supplied = hello.get('token', '')
            if (hello.get('type') != 'hello' or not isinstance(supplied, str)
                    or not hmac.compare_digest(supplied.encode(), self.token.encode())):
                connection.close(1008, 'authentication failed')
                return
            with self._lock:
                if self._active is not None:
                    connection.close(1013, 'device busy')
                    return
                self._active, owned = connection, True
            connection.send(json.dumps({'type': 'ready', 'sample_rate': 16000}))
            for message in connection:
                if isinstance(message, bytes):
                    if not recording or len(message) % 2:
                        raise ValueError('音频必须位于会话内且为完整 PCM16 样本')
                    self.on_audio(message)
                    continue
                command = json.loads(message).get('type')
                if command == 'start' and not recording:
                    self.on_start()
                    recording = True
                elif command in ('finish', 'cancel') and recording:
                    recording = False
                    if command == 'cancel':
                        self.on_error('设备取消本次输入')
                    self.on_finish()
                else:
                    raise ValueError('未知消息或无效会话状态')
        except Exception as exc:
            self.on_error('设备连接异常：' + str(exc))
            connection.close(1008, 'invalid protocol')
        finally:
            if recording:
                self.on_finish()
            if owned:
                with self._lock:
                    self._active = None

    def stop(self):
        if self._server is None:
            return
        with self._lock:
            active = self._active
        if active is not None:
            active.close(1001, 'server stopping')
        self._server.shutdown()
        self._thread.join(timeout=5)
        self._server = self._thread = None
