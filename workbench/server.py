"""Local-only HTTP server (stdlib). Binds to 127.0.0.1; nothing leaves the machine."""
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from . import db
from .ir import SourceError
from .pipeline import build_bundle, run_pipeline
from .samples import SAMPLES

STATIC = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static')
MAX_BODY = 2_000_000


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json', extra=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > MAX_BODY:
            raise ValueError('request too large')
        return json.loads(self.rfile.read(n) or b'{}')

    def guarded(self, fn):
        try:
            fn()
        except SourceError as e:
            self.send(400, {'error': e.msg, 'line': e.line})
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            self.send(400, {'error': str(e)})
        except Exception as e:
            self.send(500, {'error': f'{type(e).__name__}: {e}'})

    def do_GET(self):
        self.guarded(self.get)

    def do_POST(self):
        self.guarded(self.post)

    def do_DELETE(self):
        self.guarded(self.delete)

    def get(self):
        path = urlparse(self.path).path
        if path == '/api/samples':
            return self.send(200, [{'name': n, 'lang': l, 'source': s} for n, (l, s) in SAMPLES.items()])
        if path == '/api/projects':
            return self.send(200, db.list_projects())
        m = re.fullmatch(r'/api/projects/(\d+)', path)
        if m:
            p = db.get_project(int(m[1]))
            return self.send(200, p) if p else self.send(404, {'error': 'not found'})
        m = re.fullmatch(r'/api/projects/(\d+)/history', path)
        if m:
            return self.send(200, db.history(int(m[1])))
        m = re.fullmatch(r'/api/export/(\d+)', path)
        if m:
            p = db.get_project(int(m[1]))
            if not p or not p['result']:
                return self.send(404, {'error': 'run the pipeline first'})
            name = re.sub(r'\W+', '_', p['name']) or 'project'
            return self.send(200, build_bundle(name, p['result'], p['source']), 'application/zip',
                             {'Content-Disposition': f'attachment; filename="{name}_bundle.zip"'})
        rel = 'index.html' if path == '/' else path.lstrip('/')
        full = os.path.realpath(os.path.join(STATIC, rel))
        if not full.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(full):
            return self.send(404, {'error': 'not found'})
        self.send(200, open(full, 'rb').read(), mimetypes.guess_type(full)[0] or 'application/octet-stream')

    def post(self):
        path = urlparse(self.path).path
        d = self.body()
        if path == '/api/pipeline':
            res = run_pipeline(d['source'], d.get('lang') or None)
            pid = d.get('project_id')
            if pid and db.get_project(int(pid)):
                res['run_id'] = db.save_run(int(pid), res)
            return self.send(200, res)
        if path == '/api/projects':
            lang = d.get('lang') or 'basic'
            pid = db.save_project(d.get('name') or 'Untitled', lang, d['source'], d.get('id'))
            return self.send(200, {'id': pid})
        self.send(404, {'error': 'not found'})

    def delete(self):
        m = re.fullmatch(r'/api/projects/(\d+)', urlparse(self.path).path)
        if not m:
            return self.send(404, {'error': 'not found'})
        db.delete_project(int(m[1]))
        self.send(200, {'ok': True})


def serve(port=8765):
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'Legacy Refactoring Workbench running on http://127.0.0.1:{port}  (Ctrl+C to stop)')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
