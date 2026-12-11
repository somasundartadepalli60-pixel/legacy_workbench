"""Command line: python -m workbench.cli FILE [--lang basic|c] [--out DIR]"""
import argparse
import os
from .pipeline import run_pipeline


def main():
    ap = argparse.ArgumentParser(description='Legacy code refactoring & transpilation (offline)')
    ap.add_argument('file')
    ap.add_argument('--lang', choices=['basic', 'c'])
    ap.add_argument('--out', default='out')
    a = ap.parse_args()
    src = open(a.file, encoding='utf-8').read()
    r = run_pipeline(src, a.lang)
    os.makedirs(a.out, exist_ok=True)
    for name, key in (('transpiled.py', 'python'), ('transpiled.js', 'javascript'), ('test_transpiled.py', 'tests_py')):
        open(os.path.join(a.out, name), 'w', encoding='utf-8').write(r[key])
    b, af = r['before']['metrics'], r['after']['metrics']
    print(f"debt score {b['debt_score']} -> {af['debt_score']} | gotos {b['gotos']} -> {af['gotos']} | "
          f"tests {r['verify']['passed']['python']}/{r['verify']['total']} | coverage {r['coverage']['coverage_pct']}%")
    print(f'wrote {a.out}/')


if __name__ == '__main__':
    main()
