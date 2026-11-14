from unittest.mock import Mock, patch
from voice_client import app


def test_duplicate_instance_never_constructs_window(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr('sys.argv', ['DOMI'])
    lock = Mock()
    lock.tryLock.return_value = False
    with patch.object(app, 'QApplication'), patch.object(app, 'QLockFile', return_value=lock), \
            patch.object(app, 'QMessageBox') as message, patch.object(app, 'Window') as window:
        assert app.main() == 0
        window.assert_not_called()
        message.information.assert_called_once()
