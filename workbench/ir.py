"""Intermediate representation shared by every front-end, analysis and back-end."""
from .runtime import BUILTINS, ALIASES


class SourceError(Exception):
    def __init__(self, msg, line=0):
        super().__init__(msg)
        self.msg, self.line = msg, line

    def __str__(self):
        return f"line {self.line}: {self.msg}" if self.line else self.msg


class Node:
    def __init__(self, k, line=0, **kw):
        self.k, self.line = k, line
        self.__dict__.update(kw)

    def __repr__(self):
        return f"Node({self.k})"

    def to_dict(self):
        d = {'k': self.k, 'line': self.line}
        for key, v in self.__dict__.items():
            if key not in ('k', 'line'):
                d[key] = _td(v)
        return d


def _td(v):
    if isinstance(v, Node):
        return v.to_dict()
    if isinstance(v, (list, tuple)):
        return [_td(x) for x in v]
    return v


class Func:
    def __init__(self, name, params=None, body=None, rtype='int'):
        self.name, self.params, self.body, self.rtype = name, params or [], body or [], rtype
        self.ptypes, self.locals = [], {}


class Program:
    def __init__(self, lang):
        self.lang, self.globals, self.funcs = lang, [], {}
        self.gtypes, self.garrays, self.entry = {}, {}, 'main'

    def to_dict(self):
        return {'lang': self.lang, 'globals': [s.to_dict() for s in self.globals],
                'funcs': {n: {'params': f.params, 'body': [s.to_dict() for s in f.body]}
                          for n, f in self.funcs.items()}}


def num(v, line=0): return Node('num', line, v=v)
def strc(v, line=0): return Node('str', line, v=v)
def var(n, line=0): return Node('var', line, name=n)
def idx(n, i, line=0): return Node('idx', line, name=n, index=i)
def bin_(op, l, r, line=0): return Node('bin', line, op=op, l=l, r=r)
def un(op, e, line=0): return Node('un', line, op=op, e=e)
def call(n, args, line=0): return Node('call', line, name=n, args=args)
def assign(t, e, line=0): return Node('assign', line, target=t, expr=e)


def canon_builtin(name):
    n = name.lower().rstrip('$')
    if n in BUILTINS:
        return n
    return ALIASES.get(n)


def iter_expr(e):
    yield e
    k = e.k
    if k == 'idx':
        yield from iter_expr(e.index)
    elif k == 'bin':
        yield from iter_expr(e.l)
        yield from iter_expr(e.r)
    elif k == 'un':
        yield from iter_expr(e.e)
    elif k == 'call':
        for a in e.args:
            yield from iter_expr(a)


def expr_vars(e):
    return {x.name for x in iter_expr(e) if x.k in ('var', 'idx')}


def stmt_exprs(s):
    k = s.k
    if k == 'assign':
        return ([s.target.index] if s.target.k == 'idx' else []) + [s.expr]
    if k in ('print', 'printf'):
        return list(s.args)
    if k == 'input':
        return [s.target.index] if s.target.k == 'idx' else []
    if k in ('if', 'while'):
        return [s.cond]
    if k == 'return':
        return [s.expr] if s.expr is not None else []
    if k == 'expr':
        return [s.e]
    if k == 'dim':
        return [s.size]
    return []


def map_exprs(s, fn):
    k = s.k
    if k == 'assign':
        if s.target.k == 'idx':
            s.target.index = fn(s.target.index)
        s.expr = fn(s.expr)
    elif k in ('print', 'printf'):
        s.args = [fn(a) for a in s.args]
    elif k == 'input':
        if s.target.k == 'idx':
            s.target.index = fn(s.target.index)
    elif k in ('if', 'while'):
        s.cond = fn(s.cond)
    elif k == 'return':
        if s.expr is not None:
            s.expr = fn(s.expr)
    elif k == 'expr':
        s.e = fn(s.e)
    elif k == 'dim':
        s.size = fn(s.size)


def walk_stmts(body):
    for s in body:
        yield s
        if s.k == 'if':
            yield from walk_stmts(s.then)
            yield from walk_stmts(s.els)
        elif s.k == 'while':
            yield from walk_stmts(s.body)


def map_lists(body, fn):
    """Apply fn to a statement list, then recurse into the (possibly new) nested lists."""
    body = fn(body)
    for s in body:
        if s.k == 'if':
            s.then = map_lists(s.then, fn)
            s.els = map_lists(s.els, fn)
        elif s.k == 'while':
            s.body = map_lists(s.body, fn)
    return body


def is_pure(e):
    return all(not (x.k == 'call' and (getattr(x, 'user', False) or canon_builtin(x.name) is None))
               for x in iter_expr(e))


def has_jumps(func):
    return any(s.k in ('goto', 'label', 'gosub', 'retsub') for s in walk_stmts(func.body))


def assigned_names(body):
    out = set()
    for s in walk_stmts(body):
        if s.k in ('assign', 'input') and s.target.k == 'var':
            out.add(s.target.name)
        elif s.k == 'dim':
            out.add(s.name)
    return out


def collect_vars(prog):
    scalars, arrays = {}, {}
    for body in [prog.globals] + [f.body for f in prog.funcs.values()]:
        for s in walk_stmts(body):
            if s.k == 'dim':
                arrays[s.name] = 1
            if s.k in ('assign', 'input'):
                t = s.target
                (scalars if t.k == 'var' else arrays)[t.name] = 1
            for e in stmt_exprs(s):
                for x in iter_expr(e):
                    if x.k == 'var':
                        scalars[x.name] = 1
                    elif x.k == 'idx':
                        arrays[x.name] = 1
            if s.k in ('if', 'while'):
                pass
    return ({n: ('str' if n.endswith('_s') else 'num') for n in scalars},
            {n: ('str' if n.endswith('_s') else 'num') for n in arrays})


def refresh_basic_vars(prog):
    if prog.lang == 'basic':
        prog.gtypes, prog.garrays = collect_vars(prog)


def validate(prog):
    for body in [prog.globals] + [f.body for f in prog.funcs.values()]:
        for s in walk_stmts(body):
            for e in stmt_exprs(s):
                for x in iter_expr(e):
                    if x.k == 'call':
                        x.user = x.name in prog.funcs
                        if not x.user and canon_builtin(x.name) is None:
                            raise SourceError(f"call to unknown function '{x.name}'", s.line)
    if prog.entry not in prog.funcs:
        raise SourceError("program has no main function")
