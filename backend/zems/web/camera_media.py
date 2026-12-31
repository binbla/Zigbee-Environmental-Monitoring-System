"""Authenticated camera media. RTSP addresses are private backend data."""
import csv
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from .auth import require_origin, require_user

router = APIRouter(prefix='/api/v1/cameras', dependencies=[Depends(require_user)])
LIVE_NAME = re.compile(r'(?:playlist\.m3u8|segment-[0-9]{9,20}\.ts)\Z')
RECORD_NAME = re.compile(r'record-[0-9a-f]{32}-[0-9]{9}\.mp4\Z')


class CameraMedia:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.live = {}
        self.recorders = {}
        self.failures = {}
        self.max_live = 4
        self.max_recorders = 8
        self.idle_seconds = 60
        self.disk_budget = 10 * 1024**3
        self.retention_seconds = 7 * 86400
        self.next_prune = 0

    def _dir(self, kind, camera_id):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        p = self.root / kind / str(int(camera_id))
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(p, 0o700)
        return p

    def _stop(self, entry):
        proc = entry['proc']
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def _start(self, row, kind, live_key=None):
        camera_id = int(row['id'])
        source = row.get('rtsp_url')
        if not source or not str(source).lower().startswith(('rtsp://', 'rtsps://')):
            return None
        now = time.monotonic()
        key = (kind, live_key if live_key is not None else camera_id)
        if now < self.failures.get(key, 0):
            return None
        directory = self._live_dir(live_key) if kind == 'live' and live_key is not None else self._dir(kind, camera_id)
        if kind == 'live':
            for path in directory.iterdir():
                if LIVE_NAME.fullmatch(path.name) and not path.is_symlink():
                    path.unlink(missing_ok=True)
        args = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'quiet', '-rtsp_transport', 'tcp', '-timeout', '5000000',
                '-protocol_whitelist', 'rtsp,rtsps,tcp,tls,rtp,udp,crypto', '-i', source,
                '-an', '-vf', "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=15",
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-threads', '2', '-preset', 'veryfast', '-b:v', '1200k', '-maxrate', '1500k', '-bufsize', '3000k', '-g', '30']
        if kind == 'live':
            args += ['-f', 'hls', '-hls_time', '2', '-hls_start_number_source', 'epoch', '-hls_list_size', '4', '-hls_flags', 'delete_segments+temp_file', '-hls_segment_filename', str(directory / 'segment-%09d.ts'), str(directory / 'playlist.m3u8')]
        else:
            token = uuid4().hex
            args += ['-f', 'segment', '-segment_time', '60', '-reset_timestamps', '1', '-segment_list', str(directory / (token + '.csv')), '-segment_list_type', 'csv', str(directory / ('record-' + token + '-%09d.mp4'))]
        try:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            self.failures[key] = now + 15
            return None
        return {'proc': proc, 'source': source, 'last': now, 'token': token if kind == 'record' else None}

    def _live_dir(self, key):
        camera_id, channel_id, stream_id = key
        directory = self._dir('live', camera_id) / channel_id / stream_id
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        return directory

    def start_stream(self, row, channel_id, stream_id, viewer_id):
        from . import camera_access
        key = (int(row['id']), channel_id, stream_id)
        with self.lock:
            self._refresh(self.live, 'live')
            source = camera_access.live_source(row, channel_id, stream_id) if row.get('enabled') else None
            entry = self.live.get(key)
            if entry and entry['source'] != source:
                self._stop(entry)
                del self.live[key]
                entry = None
            if not source:
                raise HTTPException(409, '通道或码流不可用')
            if not entry and len(self.live) < self.max_live:
                entry = self._start({**row, 'rtsp_url': source}, 'live', key)
                if entry:
                    entry['viewers'] = {}
                    self.live[key] = entry
            if entry:
                now = time.monotonic()
                entry['viewers'][viewer_id] = now
                entry['last'] = now
            return bool(entry and (self._live_dir(key) / 'playlist.m3u8').is_file())

    def release_stream(self, key, viewer_id):
        with self.lock:
            self._refresh(self.live, 'live')
            entry = self.live.get(key)
            if entry:
                entry['viewers'].pop(viewer_id, None)
                if not entry['viewers']:
                    self._stop(entry)
                    del self.live[key]

    def _refresh(self, entries, kind):
        now = time.monotonic()
        for camera_id, entry in list(entries.items()):
            if entry['proc'].poll() is not None:
                self.failures[(kind, camera_id)] = now + 15
                del entries[camera_id]
            elif kind == 'live' and 'viewers' in entry:
                entry['viewers'] = {v: t for v, t in entry['viewers'].items() if now - t <= self.idle_seconds}
                if not entry['viewers']:
                    self._stop(entry)
                    del entries[camera_id]
            elif kind == 'live' and now - entry['last'] > self.idle_seconds:
                self._stop(entry)
                del entries[camera_id]

    def start_live(self, row):
        with self.lock:
            self._refresh(self.live, 'live')
            camera_id = int(row['id'])
            entry = self.live.get(camera_id)
            if entry and (not row.get('enabled') or entry['source'] != row.get('rtsp_url')):
                self._stop(entry)
                del self.live[camera_id]
                entry = None
            if not row.get('enabled'):
                return False
            if not entry and len(self.live) < self.max_live:
                entry = self._start(row, 'live')
                if entry:
                    self.live[camera_id] = entry
            if entry:
                entry['last'] = time.monotonic()
            return bool(entry and (self._dir('live', camera_id) / 'playlist.m3u8').is_file())

    def reconcile(self, camera_rows):
        with self.lock:
            self._refresh(self.live, 'live')
            self._refresh(self.recorders, 'record')
            enabled = {int(row['id']): row for row in camera_rows if row['enabled']}
            for camera_id, entry in list(self.live.items()):
                from . import camera_access
                if isinstance(camera_id, tuple):
                    device, channel, stream = camera_id
                    source = camera_access.live_source(enabled[device], channel, stream) if device in enabled else None
                else:
                    source = enabled[camera_id].get('rtsp_url') if camera_id in enabled else None
                if source != entry['source']:
                    self._stop(entry)
                    del self.live[camera_id]
            rows = {camera_id: row for camera_id, row in enabled.items() if row['recording_enabled']}
            for camera_id, entry in list(self.recorders.items()):
                if camera_id not in rows or rows[camera_id].get('rtsp_url') != entry['source']:
                    self._stop(entry)
                    del self.recorders[camera_id]
            for camera_id, row in rows.items():
                if camera_id not in self.recorders and len(self.recorders) < self.max_recorders:
                    entry = self._start(row, 'record')
                    if entry:
                        self.recorders[camera_id] = entry
            now = time.monotonic()
            if now >= self.next_prune:
                self._prune()
                self.next_prune = now + 60

    def _completed(self, camera_id):
        directory = self._dir('record', camera_id)
        names = set()
        for index in directory.glob('*.csv'):
            if index.is_symlink():
                continue
            try:
                with index.open(newline='') as f:
                    names.update(Path(row[0]).name for row in csv.reader(f) if row and RECORD_NAME.fullmatch(Path(row[0]).name))
            except (OSError, csv.Error):
                continue
        return names

    def _prune(self):
        files = []
        indexes = []
        root = self.root / 'record'
        if not root.exists():
            return
        now = time.time()
        for directory in root.iterdir():
            if directory.is_symlink() or not directory.is_dir() or not directory.name.isdigit():
                continue
            camera_id = int(directory.name)
            entry = self.recorders.get(camera_id)
            active = entry['token'] if entry else None
            completed = self._completed(camera_id)
            for path in directory.iterdir():
                if path.is_symlink() or not path.is_file():
                    continue
                if path.suffix == '.csv' and re.fullmatch(r'[0-9a-f]{32}', path.stem):
                    if path.stem != active:
                        indexes.append(path)
                    continue
                if not RECORD_NAME.fullmatch(path.name):
                    continue
                if active and path.name.startswith(f'record-{active}-') and path.name not in completed:
                    continue
                stat = path.stat()
                files.append((stat.st_mtime, stat.st_size, path, path.name in completed))
        total = sum(size for _, size, _, _ in files)
        for modified, size, path, completed in sorted(files):
            lifetime = self.retention_seconds if completed else 3600
            if total > self.disk_budget or now - modified > lifetime:
                path.unlink(missing_ok=True)
                total -= size
        for index in indexes:
            if not any(index.parent.glob(f'record-{index.stem}-*.mp4')):
                index.unlink(missing_ok=True)

    def close(self):
        with self.lock:
            for entry in list(self.live.values()) + list(self.recorders.values()):
                self._stop(entry)
            self.live.clear()
            self.recorders.clear()


def _camera(request, camera_id):
    from .cameras import get_camera
    with request.app.state.engine.connect() as connection:
        row = get_camera(connection, camera_id)
    if row is None:
        raise HTTPException(404)
    return dict(row)


def _file(directory, name):
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404)
    content_types = {'.m3u8': 'application/vnd.apple.mpegurl', '.ts': 'video/mp2t', '.mp4': 'video/mp4'}
    return FileResponse(path, media_type=content_types[path.suffix],
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


def _stream_key(camera_id, channel_id, stream_id, viewer_id):
    if not re.fullmatch(r'(?:[1-9]|1[0-6])', channel_id) or stream_id not in ('main', 'sub'):
        raise HTTPException(404)
    try:
        viewer = str(UUID(viewer_id))
    except (ValueError, AttributeError):
        raise HTTPException(422, '无效的 viewer_id')
    return (camera_id, channel_id, stream_id), viewer


@router.post('/{camera_id}/channels/{channel_id}/streams/{stream_id}/live')
def stream_start(camera_id: int, channel_id: str, stream_id: str, viewer_id: str, request: Request):
    require_origin(request)
    key, viewer = _stream_key(camera_id, channel_id, stream_id, viewer_id)
    row = _camera(request, camera_id)
    if not shutil.which('ffmpeg'):
        raise HTTPException(503, '服务端尚未安装 FFmpeg')
    ready = request.app.state.camera_media.start_stream(row, channel_id, stream_id, viewer)
    return {'ready': ready, 'url': f'/api/v1/cameras/{camera_id}/channels/{channel_id}/streams/{stream_id}/live/{viewer}/playlist.m3u8'}


@router.delete('/{camera_id}/channels/{channel_id}/streams/{stream_id}/live')
def stream_release(camera_id: int, channel_id: str, stream_id: str, viewer_id: str, request: Request):
    require_origin(request)
    key, viewer = _stream_key(camera_id, channel_id, stream_id, viewer_id)
    _camera(request, camera_id)
    request.app.state.camera_media.release_stream(key, viewer)
    return {'ok': True}


@router.get('/{camera_id}/channels/{channel_id}/streams/{stream_id}/live/{viewer_id}/{filename}')
def stream_file(camera_id: int, channel_id: str, stream_id: str, viewer_id: str, filename: str, request: Request):
    from . import camera_access
    key, viewer = _stream_key(camera_id, channel_id, stream_id, viewer_id)
    row = _camera(request, camera_id)
    manager = request.app.state.camera_media
    if not LIVE_NAME.fullmatch(filename):
        raise HTTPException(404)
    with manager.lock:
        manager._refresh(manager.live, 'live')
        entry = manager.live.get(key)
        source = camera_access.live_source(row, channel_id, stream_id) if row.get('enabled') else None
        if entry and entry['source'] != source:
            manager._stop(entry)
            del manager.live[key]
            entry = None
        if not entry or viewer not in entry['viewers']:
            raise HTTPException(404)
        entry['viewers'][viewer] = entry['last'] = time.monotonic()
        return _file(manager._live_dir(key), filename)


@router.post('/{camera_id}/live')
def live_start(camera_id: int, request: Request):
    require_origin(request)
    row = _camera(request, camera_id)
    if not row.get('enabled'):
        raise HTTPException(409, '摄像头已禁用')
    if not row.get('rtsp_url'):
        raise HTTPException(409, '请先配置 RTSP 地址')
    if not shutil.which('ffmpeg'):
        raise HTTPException(503, '服务端尚未安装 FFmpeg')
    ready = request.app.state.camera_media.start_live(row)
    return {'ready': ready, 'url': f'/api/v1/cameras/{camera_id}/live/playlist.m3u8'}


@router.get('/{camera_id}/live/{filename}')
def live_file(camera_id: int, filename: str, request: Request):
    row = _camera(request, camera_id)
    manager = request.app.state.camera_media
    if not row.get('enabled') or not LIVE_NAME.fullmatch(filename):
        raise HTTPException(404)
    with manager.lock:
        entry = manager.live.get(camera_id)
        if not entry or entry['proc'].poll() is not None or entry['source'] != row.get('rtsp_url'):
            raise HTTPException(404)
        entry['last'] = time.monotonic()
        return _file(manager._dir('live', camera_id), filename)


@router.get('/{camera_id}/recordings')
def recordings(camera_id: int, request: Request):
    _camera(request, camera_id)
    manager = request.app.state.camera_media
    with manager.lock:
        directory = manager._dir('record', camera_id)
        items = []
        for name in manager._completed(camera_id):
            path = directory / name
            if not path.is_symlink() and path.is_file():
                meta = path.stat()
                items.append({'name': name, 'url': f'/api/v1/cameras/{camera_id}/recordings/{name}',
                              'size': meta.st_size, 'created_at': datetime.fromtimestamp(meta.st_mtime, timezone.utc)})
        items.sort(key=lambda item: item['created_at'], reverse=True)
        entry = manager.recorders.get(camera_id)
        return {'items': items[:100], 'active': bool(entry and entry['proc'].poll() is None)}


@router.get('/{camera_id}/recordings/{filename}')
def recording_file(camera_id: int, filename: str, request: Request):
    _camera(request, camera_id)
    manager = request.app.state.camera_media
    with manager.lock:
        if not RECORD_NAME.fullmatch(filename) or filename not in manager._completed(camera_id):
            raise HTTPException(404)
        return _file(manager._dir('record', camera_id), filename)
