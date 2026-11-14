from unittest.mock import Mock, patch
import pytest
from voice_client.online import OnlineRecognizer


@pytest.mark.parametrize('url', ['http://example.com', 'ws://example.com', 'wss://user:secret@example.com'])
def test_invalid_endpoint_never_connects(url):
    with patch('voice_client.online.connect') as connect:
        with pytest.raises(ValueError):
            OnlineRecognizer(url)
        connect.assert_not_called()


def test_stream_audio_and_results():
    ws = Mock()
    ws.recv.side_effect = ['{"text":"你好","final":false}', TimeoutError()]
    with patch('voice_client.online.connect', return_value=ws):
        recognizer = OnlineRecognizer('wss://example.com/asr')
        assert recognizer.accept(b'\x00\x00') == ('你好', False)
        assert ws.send.call_args.args == (b'\x00\x00',)
        recognizer.close()
        ws.close.assert_called_once()


def test_remote_error_does_not_surface_remote_payload():
    ws = Mock()
    ws.recv.return_value = '{"type":"error","text":"secret-token"}'
    with patch('voice_client.online.connect', return_value=ws):
        recognizer = OnlineRecognizer('wss://example.com/asr')
        with pytest.raises(RuntimeError) as exc:
            recognizer.accept(b'\x00\x00')
        assert 'secret-token' not in str(exc.value)


def test_finish_waits_for_done_after_segment_final():
    ws = Mock()
    ws.recv.side_effect = [
        '{"text":"前半句","final":true}',
        '{"type":"done","text":"前半句和最后一句"}',
    ]
    with patch('voice_client.online.connect', return_value=ws):
        recognizer = OnlineRecognizer('wss://example.com/asr')
        assert recognizer.finish() == '前半句和最后一句'
    assert ws.recv.call_count == 2
