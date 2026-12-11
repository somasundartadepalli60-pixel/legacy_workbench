"""Reference interpreter that executes the CFG. It defines the 'golden' behaviour of the legacy program."""
import operator as op
import sys
from .cfg import build_cfg
from .ir import canon_builtin
from .runtime import PY_PRELUDE

sys.setrecursionlimit(6000)
BIN = {'+': op.add, '-': op.sub, '*': op.mul, '/': op.truediv, '**': op.pow, '==': op.eq, '!=': op.ne,
       '<': op.lt, '>': op.gt, '<=': op.le, '>=': op.ge}


class Halt(Exception):
    pass


class RunError(Exception):
    pass


class Frame:
    def __init__(self, func):
        self.func, self.vars = func, {}


class Interp:
    def __init__(self, prog, inputs=(), max_steps=200000):
        self.prog, self.max, self.steps, self.depth = prog, max_steps, 0, 0
        self.out, self.consumed, self.cov, self.cfgs, self.g = [], [], set(), {}, {}
        self.ns = {}
        exec(PY_PRELUDE, self.ns)
        self.ns['_out'] = self.out.append
        self.inputs = inputs if callable(inputs) else list(inputs)

    def cfg(self, f):
        if f.name not in self.cfgs:
            self.cfgs[f.name] = build_cfg(f)
        return self.cfgs[f.name]

    def run(self):
        status, err = 'ok', ''
        try:
            if self.prog.lang == 'basic':
                for n, t in self.prog.gtypes.items():
                    self.g[n] = '' if t == 'str' else 0
            for s in self.prog.globals:
                self.simple(s, None)
            self.call(self.prog.entry, [])
        except Halt:
            pass
        except RunError as e:
            status, err = 'error', str(e)
        except StepLimit:
            status, err = 'timeout', 'step limit exceeded'
        except Exception as e:  # runtime faults of the legacy program itself
            status, err = 'error', f"{type(e).__name__}: {e}"
        return {'status': status, 'error': err, 'stdout': ''.join(self.out)}

    def tick(self):
        self.steps += 1
        if self.steps > self.max:
            raise StepLimit()

    def read(self, numeric):
        if callable(self.inputs):
            tok = self.inputs(numeric)
        elif self.inputs:
            tok = self.inputs.pop(0)
        else:
            raise RunError("input exhausted")
        self.consumed.append(str(tok))
        if not numeric:
            return str(tok)
        try:
            f = float(tok)
            return int(f) if f == int(f) else f
        except ValueError:
            raise RunError(f"bad numeric input {tok!r}")

    def store(self, name, f):
        return f.vars if f is not None and (name in f.func.locals or name in f.func.params) else self.g

    def get(self, name, f):
        d = self.store(name, f)
        if name not in d:
            raise RunError(f"undefined variable {name}")
        return d[name]

    def call(self, name, args):
        func = self.prog.funcs[name]
        self.depth += 1
        if self.depth > 150:
            raise RunError("recursion too deep")
        cfg, fr = self.cfg(func), Frame(func)
        for p, a in zip(func.params, args):
            fr.vars[p] = a
        bid, stack = cfg.entry, []
        while True:
            b = cfg.blocks[bid]
            self.tick()
            for s in b.stmts:
                self.tick()
                self.simple(s, fr)
            t = b.term
            k = t[0]
            if k == 'jump':
                nb = t[1]
            elif k == 'branch':
                nb = t[2] if self.ev(t[1], fr) else t[3]
            elif k == 'ret':
                self.depth -= 1
                return None if t[1] is None else self.ev(t[1], fr)
            elif k == 'end':
                raise Halt()
            elif k == 'gosub':
                stack.append(t[2])
                nb = t[1]
            else:
                if not stack:
                    raise RunError("RETURN without GOSUB")
                nb = stack.pop()
            self.cov.add((name, bid, nb))
            bid = nb

    def simple(self, s, f):
        k = s.k
        if k == 'assign':
            v = self.ev(s.expr, f)
            t = s.target
            if t.k == 'var':
                self.store(t.name, f)[t.name] = v
            else:
                self.get(t.name, f)[int(self.ev(t.index, f))] = v
        elif k == 'print':
            parts = []
            for i, a in enumerate(s.args):
                parts.append(self.ns['_fmt'](self.ev(a, f)))
                if i < len(s.seps):
                    parts.append(s.seps[i])
            if s.nl:
                parts.append('\n')
            self.out.append(''.join(parts))
        elif k == 'printf':
            self.ns['_printf'](s.fmt, *[self.ev(a, f) for a in s.args])
        elif k == 'input':
            v = self.read(s.numeric)
            t = s.target
            if t.k == 'var':
                self.store(t.name, f)[t.name] = v
            else:
                self.get(t.name, f)[int(self.ev(t.index, f))] = v
        elif k == 'dim':
            self.store(s.name, f)[s.name] = [s.init] * int(self.ev(s.size, f))
        elif k == 'expr':
            self.ev(s.e, f)

    def ev(self, e, f):
        k = e.k
        if k in ('num', 'str'):
            return e.v
        if k == 'var':
            return self.get(e.name, f)
        if k == 'idx':
            return self.get(e.name, f)[int(self.ev(e.index, f))]
        if k == 'bin':
            o = e.op
            l = self.ev(e.l, f)
            if o == 'and':
                return l and self.ev(e.r, f)
            if o == 'or':
                return l or self.ev(e.r, f)
            r = self.ev(e.r, f)
            if o == 'tdiv':
                return self.ns['_tdiv'](l, r)
            if o == 'tmod':
                return self.ns['_tmod'](l, r)
            return BIN[o](l, r)
        if k == 'un':
            v = self.ev(e.e, f)
            return (not v) if e.op == 'not' else -v
        if k == 'call':
            args = [self.ev(a, f) for a in e.args]
            if e.name in self.prog.funcs:
                return self.call(e.name, args)
            return self.ns['_f_' + canon_builtin(e.name)](*args)
        raise RunError(f"cannot evaluate {k}")


class StepLimit(Exception):
    pass
