#!/usr/bin/env python3
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

WEB_ROOT = Path(__file__).resolve().parent.parent
LOCAL_DATA_ROOT = WEB_ROOT / '.local-pomodoro-sync'
STATE_DIR = LOCAL_DATA_ROOT / 'state'
HISTORY_DIR = LOCAL_DATA_ROOT / 'history'
USERDATA_DIR = WEB_ROOT / 'userdata'

STATE_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_DIR.mkdir(parents=True, exist_ok=True)


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def resolve_state_file(user_key: str) -> Path:
    return STATE_DIR / f'{user_key}.json'


def resolve_userdata_file(user_key: str) -> Path:
    return USERDATA_DIR / f'{user_key}.json'


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, PUT, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/pomodoro-sync/health':
            return self._json(200, {
                'ok': True,
                'mode': 'local-dev',
                'webRoot': str(WEB_ROOT),
                'dataRoot': str(LOCAL_DATA_ROOT),
            })
        if parsed.path.startswith('/pomodoro-sync/state/'):
            user_key = unquote(parsed.path.split('/pomodoro-sync/state/', 1)[1]).strip() or 'default'
            path = resolve_state_file(user_key)
            if not path.exists():
                fallback = resolve_userdata_file(user_key)
                if fallback.exists():
                    text = fallback.read_text(encoding='utf-8')
                    return self._raw_json(200, text)
                return self._json(404, {'ok': False, 'error': 'state_not_found', 'userKey': user_key})
            return self._raw_json(200, path.read_text(encoding='utf-8'))
        return super().do_GET()

    def do_PUT(self):
        parsed = urlparse(self.path)
        if not parsed.path.startswith('/pomodoro-sync/state/'):
            return self._json(405, {'ok': False, 'error': 'write_not_supported_for_static_paths'})
        user_key = unquote(parsed.path.split('/pomodoro-sync/state/', 1)[1]).strip() or 'default'
        length = int(self.headers.get('Content-Length', '0') or '0')
        raw = self.rfile.read(length) if length > 0 else b''
        try:
            payload = json.loads(raw.decode('utf-8') or '{}')
        except Exception:
            return self._json(400, {'ok': False, 'error': 'invalid_json'})
        payload.setdefault('savedAt', now_iso())
        text = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
        state_file = resolve_state_file(user_key)
        atomic_write(state_file, text)
        history_dir = HISTORY_DIR / user_key
        history_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime('%Y%m%d-%H%M%S')
        atomic_write(history_dir / f'{ts}.json', text)
        return self._json(200, {
            'ok': True,
            'mode': 'local-dev',
            'userKey': user_key,
            'statePath': str(state_file),
            'historyPath': str(history_dir / f'{ts}.json'),
            'savedAt': payload['savedAt'],
        })

    def _raw_json(self, code: int, text: str):
        body = text.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict):
        self._raw_json(code, json.dumps(payload, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    host = '127.0.0.1'
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(json.dumps({'ok': True, 'host': host, 'port': port, 'webRoot': str(WEB_ROOT), 'dataRoot': str(LOCAL_DATA_ROOT)}, ensure_ascii=False))
    httpd.serve_forever()
