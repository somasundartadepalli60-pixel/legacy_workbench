"""End-to-end pipeline: parse -> analyse -> refactor -> transpile -> synthesize tests -> verify."""
import io
import json
import re
import time
import zipfile
from .analysis import analyze_program
from .emit import gen_js, gen_python
from .ir import SourceError
from .lexer import tokenize
from .parse_basic import parse_basic
from .parse_c import parse_c
from .testgen import gen_vectors, render_tests
from .transform import optimize
from .verify import verify_all


def detect(src):
    return 'basic' if re.match(r'\s*\d', src) else 'c'


def parse_source(src, lang):
    return {'basic': parse_basic, 'c': parse_c}[lang](src)


def run_pipeline(source, lang=None, seed=7):
    t0 = time.time()
    lang = lang or detect(source)
    if lang not in ('basic', 'c'):
        raise SourceError(f"unsupported language {lang!r}")
    ntok = len(tokenize(source, lang)) - 1
    prog = parse_source(source, lang)
    before = analyze_program(prog)
    opt, log = optimize(prog)
    after = analyze_program(opt)
    py, js = gen_python(opt), gen_js(opt)
    vectors, cov = gen_vectors(prog, seed)
    verify = verify_all(opt, py, js, vectors)
    return {'lang': lang, 'tokens': ntok, 'lines': source.count('\n') + 1, 'before': before, 'after': after,
            'log': log, 'python': py, 'javascript': js, 'tests_py': render_tests(vectors),
            'vectors': vectors, 'coverage': cov, 'verify': verify, 'ir': json.dumps(opt.to_dict(), indent=1)[:60000],
            'seconds': round(time.time() - t0, 2)}


def build_bundle(name, result, source):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('original_source.txt', source)
        z.writestr('transpiled.py', result['python'])
        z.writestr('transpiled.js', result['javascript'])
        z.writestr('test_transpiled.py', result['tests_py'])
        z.writestr('refactor_log.json', json.dumps(result['log'], indent=1))
        z.writestr('report.json', json.dumps({'before': result['before']['metrics'], 'after': result['after']['metrics'],
                                              'findings': result['before']['findings'],
                                              'coverage': result['coverage']}, indent=1))
    return buf.getvalue()
