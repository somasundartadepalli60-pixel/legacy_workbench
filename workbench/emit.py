"""Code generators: structured output where possible, CFG state-machine output for residual GOTO code."""
import builtins
import json
import keyword
from .cfg import build_cfg
from .ir import *
from .runtime import PY_PRELUDE, JS_PRELUDE

PREC = {'or': 1, 'and': 2, '==': 3, '!=': 3, '<': 4, '>': 4, '<=': 4, '>=': 4, '+': 5, '-': 5, '*': 6, '/': 6, '**': 8}
PY_RESERVED = set(dir(builtins)) | {'sys', 'math'}
JS_RESERVED = set('''abstract arguments await boolean break byte case catch char class const continue debugger default
delete do double else enum eval export extends false final finally float for function goto if implements import in
instanceof int interface let long native new null package private protected public return short static super switch
synchronized this throw throws transient true try typeof var void volatile while with yield Math String Number process
require console Array Object undefined NaN Infinity'''.split())


class Gen:
    def __init__(self, prog, lang):
        self.p, self.js, self.lines = prog, lang == 'js', []

    def w(self, ind, t):
        self.lines.append('    ' * ind + t)

    def nm(self, n):
        if self.js:
            return n + '_' if n in JS_RESERVED else n
        return n + '_' if keyword.iskeyword(n) or n in PY_RESERVED else n

    def q(self, s):
        return json.dumps(s, ensure_ascii=False) if self.js else repr(s)

    # ---- expressions
    def ex(self, e, pp=0):
        k = e.k
        if k == 'num':
            t = repr(e.v)
            return f'({t})' if e.v < 0 and pp > 7 else t
        if k == 'str':
            return self.q(e.v)
        if k == 'var':
            return self.nm(e.name)
        if k == 'idx':
            return f'{self.nm(e.name)}[{self.ex(e.index)}]'
        if k == 'call':
            args = ', '.join(self.ex(a) for a in e.args)
            if getattr(e, 'user', False) or e.name in self.p_funcs():
                return f'{self.nm(e.name)}({args})'
            return f'_f_{canon_builtin(e.name)}({args})'
        if k == 'un':
            if e.op == '-':
                s, p = '-' + self.ex(e.e, 7), 7
            elif self.js:
                s, p = '!' + self.ex(e.e, 7), 7
            else:
                s, p = 'not ' + self.ex(e.e, 3), 3
            return f'({s})' if p < pp else s
        if k == 'bin':
            o = e.op
            if o in ('tdiv', 'tmod'):
                return f'_{o}({self.ex(e.l)}, {self.ex(e.r)})'
            p = PREC[o]
            if o == '**':
                ls, rs = self.ex(e.l, p + 1), self.ex(e.r, p)
            elif p in (3, 4):
                ls, rs = self.ex(e.l, p + 1), self.ex(e.r, p + 1)
            else:
                ls, rs = self.ex(e.l, p), self.ex(e.r, p + 1)
            ot = {'and': '&&', 'or': '||'}[o] if self.js and o in ('and', 'or') else o
            s = f'{ls} {ot} {rs}'
            return f'({s})' if p < pp else s
        raise ValueError(k)

    def p_funcs(self):
        return self.p.funcs if self.p is not None else {}

    def cond(self, e):
        if e.k == 'num':
            return ('true' if self.js else 'True') if e.v else ('false' if self.js else 'False')
        return self.ex(e)

    def target(self, t):
        return self.nm(t.name) if t.k == 'var' else f'{self.nm(t.name)}[{self.ex(t.index)}]'

    # ---- statements
    def t(self, ind, text):
        self.w(ind, text + (';' if self.js else ''))

    def simple(self, s, ind):
        k = s.k
        if k == 'assign':
            self.t(ind, f'{self.target(s.target)} = {self.ex(s.expr)}')
        elif k == 'print':
            parts = []
            for i, a in enumerate(s.args):
                parts.append(self.q(a.v) if a.k == 'str' else f'_fmt({self.ex(a)})')
                if i < len(s.seps) and s.seps[i]:
                    parts.append(self.q(s.seps[i]))
            if s.nl:
                parts.append(self.q('\n'))
            self.t(ind, f"_out({' + '.join(parts) if parts else self.q('')})")
        elif k == 'printf':
            self.t(ind, '_printf(' + ', '.join([self.q(s.fmt)] + [self.ex(a) for a in s.args]) + ')')
        elif k == 'input':
            flag = ('true' if s.numeric else 'false') if self.js else str(bool(s.numeric))
            self.t(ind, f'{self.target(s.target)} = _inp({flag})')
        elif k == 'dim':
            init = self.q(s.init) if isinstance(s.init, str) else repr(s.init)
            if self.js:
                self.t(ind, f'{self.nm(s.name)} = new Array({self.ex(s.size)}).fill({init})')
            else:
                self.t(ind, f'{self.nm(s.name)} = [{init}] * {self.ex(s.size, 6)}')
        elif k == 'expr':
            self.t(ind, self.ex(s.e))

    def block(self, body, ind):
        n0 = len(self.lines)
        for x in body:
            self.stmt(x, ind)
        if len(self.lines) == n0 and not self.js:
            self.w(ind, 'pass')

    def stmt(self, s, ind):
        k = s.k
        if k in ('assign', 'print', 'printf', 'input', 'dim', 'expr'):
            return self.simple(s, ind)
        if k == 'if':
            c = f'if ({self.cond(s.cond)}) {{' if self.js else f'if {self.cond(s.cond)}:'
            self.w(ind, c)
            self.block(s.then, ind + 1)
            e = s.els
            while len(e) == 1 and e[0].k == 'if':
                if self.js:
                    self.w(ind, f'}} else if ({self.cond(e[0].cond)}) {{')
                else:
                    self.w(ind, f'elif {self.cond(e[0].cond)}:')
                self.block(e[0].then, ind + 1)
                e = e[0].els
            if e:
                self.w(ind, '} else {' if self.js else 'else:')
                self.block(e, ind + 1)
            if self.js:
                self.w(ind, '}')
        elif k == 'while':
            self.w(ind, f'while ({self.cond(s.cond)}) {{' if self.js else f'while {self.cond(s.cond)}:')
            self.block(s.body, ind + 1)
            if self.js:
                self.w(ind, '}')
        elif k == 'break':
            self.t(ind, 'break')
        elif k in ('return', 'end'):
            e = getattr(s, 'expr', None)
            self.t(ind, 'return' + (f' {self.ex(e)}' if e is not None else ''))
        else:
            raise ValueError(f"unexpected {k} in structured code")

    def dispatch(self, f, ind):
        g = build_cfg(f)
        order = sorted(g.reachable())
        num_ = {b: i for i, b in enumerate(order)}
        self.t(ind, 'let _pc = 0, _stack = []' if self.js else '_pc = 0')
        if not self.js:
            self.w(ind, '_stack = []')
        self.w(ind, 'while (true) {' if self.js else 'while True:')
        for bid in order:
            b = g.blocks[bid]
            tag = f'  # line {b.line}' if b.line else ''
            if self.js:
                tag = f'  // line {b.line}' if b.line else ''
                self.w(ind + 1, f'if (_pc === {num_[bid]}) {{{tag}')
            else:
                self.w(ind + 1, f'if _pc == {num_[bid]}:{tag}')
            for s in b.stmts:
                self.simple(s, ind + 2)
            t = b.term
            go = lambda i, target: (self.t(i, f'_pc = {num_[target]}'), self.t(i, 'continue'))
            if t[0] == 'jump':
                go(ind + 2, t[1])
            elif t[0] == 'branch':
                self.w(ind + 2, f'if ({self.cond(t[1])}) {{' if self.js else f'if {self.cond(t[1])}:')
                go(ind + 3, t[2])
                if self.js:
                    self.w(ind + 2, '}')
                    go(ind + 2, t[3])
                else:
                    self.w(ind + 2, 'else:')
                    go(ind + 3, t[3])
            elif t[0] == 'ret':
                self.t(ind + 2, 'return' + (f' {self.ex(t[1])}' if t[1] is not None else ''))
            elif t[0] == 'end':
                self.t(ind + 2, 'return')
            elif t[0] == 'gosub':
                self.t(ind + 2, f"_stack.{'push' if self.js else 'append'}({num_[t[2]]})")
                go(ind + 2, t[1])
            else:
                self.t(ind + 2, '_pc = _stack.pop()')
                self.t(ind + 2, 'continue')
            if self.js:
                self.w(ind + 1, '}')
        if self.js:
            self.w(ind, '}')

    def func(self, f):
        params = ', '.join(self.nm(p) for p in f.params)
        if self.js:
            self.w(0, f'function {self.nm(f.name)}({params}) {{')
            loc = [self.nm(n) for n in f.locals if n not in f.params]
            if loc:
                self.w(1, 'let ' + ', '.join(loc) + ';')
        else:
            self.w(0, f'def {self.nm(f.name)}({params}):')
            gl = sorted(assigned_names(f.body) - set(f.locals) - set(f.params))
            if gl:
                self.w(1, 'global ' + ', '.join(self.nm(n) for n in gl))
        if has_jumps(f):
            self.dispatch(f, 1)
        else:
            self.block(f.body, 1)
        if self.js:
            self.w(0, '}')
        self.w(0, '')

    def program(self, note):
        p = self.p
        c = '//' if self.js else '#'
        self.w(0, f'{c} Generated by Legacy Refactoring Workbench ({note})')
        self.lines += (JS_PRELUDE if self.js else PY_PRELUDE).strip().splitlines()
        self.w(0, '')
        names = sorted(set(p.gtypes) | set(p.garrays))
        if self.js:
            if names:
                if p.lang == 'basic':
                    self.w(0, 'let ' + ', '.join(f"{self.nm(n)} = {self.q('' if p.gtypes.get(n) == 'str' else 0) if n in p.gtypes else 'null'}" for n in names) + ';')
                else:
                    self.w(0, 'let ' + ', '.join(self.nm(n) for n in names) + ';')
        elif p.lang == 'basic':
            for n in sorted(p.gtypes):
                self.w(0, f"{self.nm(n)} = {self.q('') if p.gtypes[n] == 'str' else 0}")
        for s in p.globals:
            self.simple(s, 0)
        self.w(0, '')
        for f in p.funcs.values():
            self.func(f)
        self.w(0, f'{self.nm(p.entry)}();' if self.js else f'if __name__ == "__main__":\n    {self.nm(p.entry)}()')
        return '\n'.join(self.lines) + '\n'


def gen_python(prog):
    return Gen(prog, 'py').program(f'{prog.lang} -> python')


def gen_js(prog):
    return Gen(prog, 'js').program(f'{prog.lang} -> javascript')


def expr_str(e):
    return Gen(None, 'py').ex(e)


def stmt_str(s):
    g = Gen(None, 'py')
    if s.k in ('if', 'while'):
        return f'{s.k} {g.ex(s.cond)}'
    if s.k in ('goto', 'gosub'):
        return f'{s.k} {s.label}'
    if s.k == 'label':
        return f'label {s.n}'
    if s.k in ('end', 'break', 'retsub'):
        return s.k
    if s.k == 'return':
        return 'return' + (f' {g.ex(s.expr)}' if s.expr is not None else '')
    g.simple(s, 0)
    return ' ; '.join(l.strip() for l in g.lines)
