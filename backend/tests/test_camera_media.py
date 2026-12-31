from pathlib import Path
from unittest.mock import patch

from zems.web.camera_media import CameraMedia, LIVE_NAME, RECORD_NAME


class Process:
    def __init__(self):
        self.returncode = None
    def poll(self):
        return self.returncode
    def terminate(self):
        self.returncode = 0
    def wait(self, timeout=None):
        return self.returncode


def test_live_lifecycle_and_secret_output(tmp_path):
    manager = CameraMedia(tmp_path)
    row = {'id': 1, 'enabled': True, 'rtsp_url': 'rtsp://user:password@example.invalid/stream'}
    with patch('zems.web.camera_media.subprocess.Popen', return_value=Process()) as spawn:
        assert not manager.start_live(row)
        argv = spawn.call_args.args[0]
        assert isinstance(argv, list)
        assert spawn.call_args.kwargs['stderr'] is not None
        (manager._dir('live', 1) / 'playlist.m3u8').write_text('#EXTM3U')
        assert manager.start_live(row)
        manager.start_live({**row, 'enabled': False})
        assert not manager.live
    manager.close()


def test_recordings_only_completed_and_pruned(tmp_path):
    manager = CameraMedia(tmp_path)
    directory = manager._dir('record', 1)
    name = 'record-' + 'a' * 32 + '-000000000.mp4'
    (directory / name).write_bytes(b'1234')
    assert not manager._completed(1)
    (directory / ('a' * 32 + '.csv')).write_text(name + ',0,60\n')
    assert manager._completed(1) == {name}
    manager.disk_budget = 1
    manager._prune()
    assert not (directory / name).exists()
    assert not LIVE_NAME.fullmatch('../playlist.m3u8')
    assert not RECORD_NAME.fullmatch('../' + name)


def test_streams_share_and_release_independently(tmp_path):
    manager = CameraMedia(tmp_path)
    row = {'id': 1, 'enabled': True}
    processes = [Process(), Process()]
    with patch('zems.web.camera_access.live_source', side_effect=lambda r, c, s: f'rtsp://example/{c}/{s}', create=True), patch('zems.web.camera_media.subprocess.Popen', side_effect=processes):
        assert not manager.start_stream(row, '1', 'main', 'a')
        assert not manager.start_stream(row, '1', 'main', 'b')
        assert not manager.start_stream(row, '2', 'sub', 'c')
        manager.release_stream((1, '1', 'main'), 'a')
        assert processes[0].poll() is None
        manager.release_stream((1, '1', 'main'), 'b')
        assert processes[0].poll() == 0
        assert processes[1].poll() is None
        manager.close()
        assert processes[1].poll() == 0
