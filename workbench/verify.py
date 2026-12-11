"""Differential verification: original vs optimized IR vs generated Python vs generated JavaScript."""
import os
import shutil
import subprocess
import sys
import tempfile
from .interp import Interp


def run_target(cmd, code, suffix, stdin):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'prog' + suffix)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(code)
        try:
            r = subprocess.run(cmd + [path], input=stdin, capture_output=True, text=True, timeout=15)
        except subprocess.TimeoutExpired:
            return None, 'timeout'
        return r.stdout, (r.stderr.strip()[-200:] if r.returncode else '')


def verify_all(opt, py, js, vectors):
    node = shutil.which('node')
    rows, ok_counts = [], {'optimized_ir': 0, 'python': 0, 'javascript': 0}
    for i, v in enumerate(vectors):
        exp = v['stdout']
        o = Interp(opt, v['stdin'].split(), 200000).run()
        row = {'i': i, 'stdin': v['stdin'].strip(), 'optimized_ir': o['stdout'] == exp and o['status'] == 'ok'}
        out, err = run_target([sys.executable], py, '.py', v['stdin'])
        row['python'] = out == exp and not err
        if not row['python']:
            row['detail'] = f'python: {err or "output differs"}'
        if node:
            out, err = run_target([node], js, '.js', v['stdin'])
            row['javascript'] = out == exp and not err
            if not row['javascript']:
                row['detail'] = row.get('detail', '') + f' js: {err or "output differs"}'
        else:
            row['javascript'] = None
        for k in ok_counts:
            ok_counts[k] += bool(row[k])
        rows.append(row)
    n = len(vectors)
    return {'rows': rows, 'total': n, 'node_available': bool(node),
            'passed': {k: ok_counts[k] for k in ok_counts},
            'all_passed': n > 0 and ok_counts['optimized_ir'] == n and ok_counts['python'] == n
                          and (not node or ok_counts['javascript'] == n)}
