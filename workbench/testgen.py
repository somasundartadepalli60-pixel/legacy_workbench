"""Coverage-guided test-suite synthesizer. Golden outputs come from the reference interpreter."""
import json
import random
import time
from .analysis import static_edges
from .interp import Interp
from .ir import walk_stmts

INTS = [0, 1, -1, 2, 3, 5, 7, 10, 13, 97, 100, -7, 1000]
FLOATS = [0.5, 2.5, -3.25]
STRS = ['abc', 'hello', 'x', 'Zed']


def has_input(prog):
    return any(s.k == 'input' for f in prog.funcs.values() for s in walk_stmts(f.body))


def gen_vectors(prog, seed=7, max_vectors=24, budget=6.0):
    rng = random.Random(seed)
    total = static_edges(prog)
    covered, vectors, discarded, attempts = set(), [], 0, 0
    t0 = time.time()

    def candidates():
        yield 'const', lambda: (lambda n: (lambda numeric: INTS[0] if numeric else STRS[0]))(0)
        for v in INTS:
            yield f'boundary {v}', (lambda v=v: (lambda numeric: v if numeric else STRS[1]))
        for base in range(len(INTS)):
            def mk(base=base):
                c = [0]
                def f(numeric):
                    c[0] += 1
                    return INTS[(base + c[0]) % len(INTS)] if numeric else STRS[c[0] % len(STRS)]
                return f
            yield f'ramp {base}', mk
        for _ in range(400):
            def mk():
                r = random.Random(rng.random())
                def f(numeric):
                    if not numeric:
                        return r.choice(STRS)
                    x = r.random()
                    return r.choice(INTS[:8]) if x < .6 else r.choice(INTS) if x < .9 else r.choice(FLOATS)
                return f
            yield 'random', mk

    if not has_input(prog):
        res = Interp(prog, [], 100000)
        out = res.run()
        if out['status'] == 'ok':
            vectors.append({'stdin': '', 'stdout': out['stdout'], 'reason': 'no input', 'new_edges': len(res.cov)})
            covered |= res.cov
        cand = iter(())
    else:
        cand = candidates()
    stale = 0
    for reason, mk in cand:
        if len(vectors) >= max_vectors or time.time() - t0 > budget or stale > 40:
            break
        attempts += 1
        it = Interp(prog, mk(), 40000)
        out = it.run()
        if out['status'] != 'ok':
            discarded += 1
            continue
        new = it.cov - covered
        keep = bool(new) or (reason.startswith('boundary') and len(vectors) < 6)
        if keep and not any(v['stdin'] == ' '.join(it.consumed) + '\n' for v in vectors):
            covered |= it.cov
            vectors.append({'stdin': ' '.join(it.consumed) + '\n', 'stdout': out['stdout'],
                            'reason': reason if not new else f'{reason}: +{len(new)} edges', 'new_edges': len(new)})
            stale = 0
        else:
            stale += 1
    cov = len(covered & total)
    return vectors, {'edges_total': len(total), 'edges_covered': cov,
                     'coverage_pct': round(100 * cov / len(total), 1) if total else 100.0,
                     'attempts': attempts, 'discarded': discarded}


def render_tests(vectors, target='transpiled.py'):
    data = json.dumps([{'stdin': v['stdin'], 'stdout': v['stdout']} for v in vectors], indent=1)
    return f'''"""Auto-generated regression tests. Golden outputs were recorded from the original legacy program."""
import json, pathlib, subprocess, sys, unittest

TARGET = pathlib.Path(__file__).with_name({target!r})
VECTORS = json.loads(r\'\'\'{data}\'\'\')


class GeneratedTests(unittest.TestCase):
    def test_vectors(self):
        for i, v in enumerate(VECTORS):
            with self.subTest(vector=i, stdin=v["stdin"]):
                r = subprocess.run([sys.executable, str(TARGET)], input=v["stdin"], capture_output=True,
                                   text=True, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, v["stdout"])


if __name__ == "__main__":
    unittest.main()
'''
