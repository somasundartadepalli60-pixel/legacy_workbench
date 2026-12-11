"""Front-end for a practical C subset: scalar/array vars, functions, if/while/for/do, printf/scanf."""
import copy
import re
from .ir import *
from .lexer import tokenize
from .parse_base import Base

BASE = {'int': 'int', 'long': 'int', 'short': 'int', 'char': 'int', 'unsigned': 'int', 'signed': 'int',
        'float': 'float', 'double': 'float', 'void': 'void'}
QUAL = {'const', 'static', 'extern', 'register', 'volatile'}
UNSUPPORTED = {'struct', 'union', 'enum', 'typedef', 'switch', 'goto', 'continue', 'sizeof'}
BINOPS = {'||': ('or', 1), '&&': ('and', 2), '==': ('==', 3), '!=': ('!=', 3), '<': ('<', 4), '>': ('>', 4),
          '<=': ('<=', 4), '>=': ('>=', 4), '+': ('+', 5), '-': ('-', 5), '*': ('*', 6), '/': ('/', 6), '%': ('%', 6)}
FLOAT_FUNCS = {'sqrt', 'sin', 'cos', 'pow'}


class CParser(Base):
    def __init__(self, toks):
        super().__init__(toks)
        self.macros, self.rtypes, self.gsyms, self.lsyms, self.func = {}, {}, {}, None, None
        self.prog = Program('c')
        depth = 0
        for i, t in enumerate(toks):
            if t.t == 'OP' and t.v == '{':
                depth += 1
            elif t.t == 'OP' and t.v == '}':
                depth -= 1
            elif depth == 0 and t.t == 'ID' and i > 0 and toks[i + 1].t == 'OP' and toks[i + 1].v == '(' \
                    and toks[i - 1].t == 'ID' and toks[i - 1].v in BASE:
                self.rtypes[t.v] = BASE[toks[i - 1].v]

    # ---- types / symbols
    def is_type(self, o=0):
        t = self.peek(o)
        return t.t == 'ID' and (t.v in BASE or t.v in QUAL)

    def ctype(self):
        t = self.peek()
        if t.t == 'ID' and t.v in UNSUPPORTED:
            raise SourceError(f"unsupported C construct: {t.v}", t.line)
        res, seen = 'int', False
        while self.is_type():
            w = self.nxt().v
            if w in QUAL:
                continue
            seen = True
            res = 'float' if (w in ('float', 'double') or res == 'float') else ('void' if w == 'void' else res)
        if not seen:
            raise SourceError(f"expected a type, found {self.peek().v!r}", self.peek().line)
        if self.at('OP', '*'):
            raise SourceError("pointers are not supported", self.peek().line)
        return res

    def declare(self, name, kind, ct, line):
        if ct == 'void':
            raise SourceError("variable cannot be void", line)
        if self.func is not None:
            self.lsyms[name] = (kind, ct)
            self.func.locals[name] = ct
        else:
            self.gsyms[name] = (kind, ct)
            (self.prog.gtypes if kind == 'var' else self.prog.garrays)[name] = ct

    def sym(self, name, line):
        if self.lsyms is not None and name in self.lsyms:
            return self.lsyms[name]
        if name in self.gsyms:
            return self.gsyms[name]
        raise SourceError(f"undeclared identifier '{name}'", line)

    def ty(self, e):
        k = e.k
        if k == 'num':
            return 'int' if isinstance(e.v, int) else 'float'
        if k == 'str':
            return 'str'
        if k in ('var', 'idx'):
            return self.sym(e.name, e.line)[1]
        if k == 'un':
            return 'int' if e.op == 'not' else self.ty(e.e)
        if k == 'bin':
            if e.op in ('==', '!=', '<', '>', '<=', '>=', 'and', 'or', 'tdiv', 'tmod'):
                return 'int'
            return 'float' if 'float' in (self.ty(e.l), self.ty(e.r)) else 'int'
        if k == 'call':
            if e.name in self.rtypes:
                return self.rtypes[e.name]
            c = canon_builtin(e.name)
            if c in FLOAT_FUNCS:
                return 'float'
            return self.ty(e.args[0]) if c == 'abs' and e.args else 'int'
        return 'int'

    # ---- expressions
    def binop(self):
        t = self.peek()
        if t.t == 'OP' and t.v in BINOPS:
            op, p = BINOPS[t.v]
            return (op, p, False)

    def mk_bin(self, op, l, r, line):
        if op == '/':
            op = 'tdiv' if self.ty(l) == 'int' and self.ty(r) == 'int' else '/'
        elif op == '%':
            op = 'tmod'
        return bin_(op, l, r, line)

    def prefix(self):
        t = self.nxt()
        if t.t == 'NUM':
            return num(t.v, t.line)
        if t.t == 'STR':
            return strc(t.v, t.line)
        if t.t == 'OP' and t.v == '(':
            if self.is_type():
                ct = self.ctype()
                self.expect('OP', ')')
                e = self.expr(7)
                if ct == 'int':
                    return call('trunc', [e], t.line) if self.ty(e) == 'float' else e
                return bin_('+', e, num(0.0), t.line) if self.ty(e) == 'int' else e
            e = self.expr()
            self.expect('OP', ')')
            return e
        if t.t == 'OP' and t.v in ('-', '+', '!'):
            e = self.expr(7)
            return un('not' if t.v == '!' else '-', e, t.line) if t.v != '+' else e
        if t.t == 'OP' and t.v == '&':
            raise SourceError("address-of (&) is only supported inside scanf", t.line)
        if t.t == 'ID':
            if t.v in UNSUPPORTED:
                raise SourceError(f"unsupported C construct: {t.v}", t.line)
            if t.v in self.macros:
                return num(self.macros[t.v], t.line)
            if self.at('OP', '('):
                self.nxt()
                args = []
                if not self.at('OP', ')'):
                    args.append(self.expr())
                    while self.accept('OP', ','):
                        args.append(self.expr())
                self.expect('OP', ')')
                return call(t.v, args, t.line)
            kind, _ = self.sym(t.v, t.line)
            if self.accept('OP', '['):
                i = self.expr()
                self.expect('OP', ']')
                if kind != 'arr':
                    raise SourceError(f"'{t.v}' is not an array", t.line)
                return idx(t.v, i, t.line)
            if kind == 'arr':
                raise SourceError(f"array '{t.v}' used without an index", t.line)
            return var(t.v, t.line)
        raise SourceError(f"unexpected {t.v!r} in expression" if t.t != 'EOF' else "unexpected end of input", t.line)

    # ---- statements
    def lvalue(self):
        t = self.expect('ID')
        kind, _ = self.sym(t.v, t.line)
        if self.accept('OP', '['):
            i = self.expr()
            self.expect('OP', ']')
            return idx(t.v, i, t.line)
        return var(t.v, t.line)

    def coerce(self, tgt, e):
        return call('trunc', [e], e.line) if self.ty(tgt) == 'int' and self.ty(e) == 'float' else e

    def simple(self):
        t = self.peek()
        if t.t == 'OP' and t.v in ('++', '--'):
            self.nxt()
            tg = self.lvalue()
            return [assign(tg, bin_(t.v[0], copy.deepcopy(tg), num(1), t.line), t.line)]
        if t.t == 'ID' and self.at('OP', '(', 1):
            return [Node('expr', t.line, e=self.expr())]
        tg = self.lvalue()
        o = self.nxt()
        if o.v in ('++', '--'):
            return [assign(tg, bin_(o.v[0], copy.deepcopy(tg), num(1), t.line), t.line)]
        if o.v == '=':
            return [assign(tg, self.coerce(tg, self.expr()), t.line)]
        if o.v in ('+=', '-=', '*=', '/=', '%='):
            e = self.mk_bin(o.v[0], copy.deepcopy(tg), self.expr(), t.line)
            return [assign(tg, self.coerce(tg, e), t.line)]
        raise SourceError(f"expected assignment, found {o.v!r}", o.line)

    def decl(self):
        line = self.peek().line
        ct = self.ctype()
        out = []
        while True:
            name = self.expect('ID').v
            if self.accept('OP', '['):
                size = self.expect('NUM').v
                self.expect('OP', ']')
                self.declare(name, 'arr', ct, line)
                out.append(Node('dim', line, name=name, size=num(size), init=0.0 if ct == 'float' else 0))
                if self.accept('OP', '='):
                    self.expect('OP', '{')
                    i = 0
                    while not self.at('OP', '}'):
                        out.append(assign(idx(name, num(i)), self.expr(), line))
                        i += 1
                        if not self.accept('OP', ','):
                            break
                    self.expect('OP', '}')
            else:
                self.declare(name, 'var', ct, line)
                tg = var(name, line)
                init = self.coerce(tg, self.expr()) if self.accept('OP', '=') else num(0.0 if ct == 'float' else 0)
                out.append(assign(tg, init, line))
            if not self.accept('OP', ','):
                break
        self.expect('OP', ';')
        return out

    def block_or_stmt(self):
        return self.stmt()

    def stmt(self):
        t = self.peek()
        line = t.line
        if t.t == 'OP' and t.v == '{':
            self.nxt()
            out = []
            while not self.at('OP', '}'):
                if self.at('EOF'):
                    raise SourceError("missing closing brace", line)
                out += self.stmt()
            self.nxt()
            return out
        if t.t == 'OP' and t.v == ';':
            self.nxt()
            return []
        if t.t == 'ID':
            v = t.v
            if v in UNSUPPORTED:
                raise SourceError(f"unsupported C construct: {v}", line)
            if v == 'if':
                self.nxt(); self.expect('OP', '(')
                c = self.expr(); self.expect('OP', ')')
                th = self.stmt()
                el = self.stmt() if self.accept('ID', 'else') else []
                return [Node('if', line, cond=c, then=th, els=el)]
            if v == 'while':
                self.nxt(); self.expect('OP', '(')
                c = self.expr(); self.expect('OP', ')')
                return [Node('while', line, cond=c, body=self.stmt())]
            if v == 'do':
                self.nxt()
                body = self.stmt()
                self.expect('ID', 'while'); self.expect('OP', '(')
                c = self.expr(); self.expect('OP', ')'); self.expect('OP', ';')
                body.append(Node('if', line, cond=un('not', c, line), then=[Node('break', line)], els=[]))
                return [Node('while', line, cond=num(1), body=body)]
            if v == 'for':
                self.nxt(); self.expect('OP', '(')
                if self.at('OP', ';'):
                    self.nxt(); init = []
                elif self.is_type():
                    init = self.decl()
                else:
                    init = self.simple(); self.expect('OP', ';')
                cond = num(1) if self.at('OP', ';') else self.expr()
                self.expect('OP', ';')
                step = [] if self.at('OP', ')') else self.simple()
                self.expect('OP', ')')
                body = self.stmt()
                return init + [Node('while', line, cond=cond, body=body + step)]
            if v == 'return':
                self.nxt()
                e = None if self.at('OP', ';') else self.expr()
                if e is not None and self.func.rtype == 'int' and self.ty(e) == 'float':
                    e = call('trunc', [e], line)
                self.expect('OP', ';')
                return [Node('return', line, expr=e)]
            if v == 'break':
                self.nxt(); self.expect('OP', ';')
                return [Node('break', line)]
            if self.is_type():
                return self.decl()
            if v in ('printf', 'puts', 'putchar') and self.at('OP', '(', 1):
                self.nxt(); self.expect('OP', '(')
                if v == 'putchar':
                    node = Node('printf', line, fmt='%c', args=[self.expr()])
                else:
                    fmt = self.expect('STR').v
                    args = []
                    while self.accept('OP', ','):
                        args.append(self.expr())
                    node = Node('printf', line, fmt=fmt + ('\n' if v == 'puts' else ''), args=args)
                self.expect('OP', ')'); self.expect('OP', ';')
                return [node]
            if v == 'scanf' and self.at('OP', '(', 1):
                self.nxt(); self.expect('OP', '(')
                self.expect('STR')
                out = []
                while self.accept('OP', ','):
                    self.expect('OP', '&')
                    out.append(Node('input', line, target=self.lvalue(), numeric=True))
                self.expect('OP', ')'); self.expect('OP', ';')
                return out
        out = self.simple()
        self.expect('OP', ';')
        return out

    # ---- top level
    def function(self, rtype, name, line):
        f = Func(name, rtype=rtype)
        f.line = line
        self.func, self.lsyms = f, {}
        self.expect('OP', '(')
        if self.at('ID', 'void') and self.at('OP', ')', 1):
            self.nxt()
        while not self.at('OP', ')'):
            ct = self.ctype()
            p = self.expect('ID')
            if self.at('OP', '['):
                raise SourceError("array parameters are not supported", p.line)
            self.lsyms[p.v] = ('var', ct)
            f.params.append(p.v)
            f.ptypes.append(ct)
            if not self.accept('OP', ','):
                break
        self.expect('OP', ')')
        if self.accept('OP', ';'):
            self.func, self.lsyms = None, None
            return
        self.expect('OP', '{')
        body = []
        while not self.at('OP', '}'):
            if self.at('EOF'):
                raise SourceError(f"missing closing brace for function {name}", line)
            body += self.stmt()
        self.nxt()
        f.body = body
        self.prog.funcs[name] = f
        self.func, self.lsyms = None, None

    def parse(self):
        while not self.at('EOF'):
            t = self.peek()
            if t.t == 'PP':
                self.nxt()
                m = re.match(r'#\s*define\s+(\w+)\s+(-?\d+(?:\.\d+)?)\s*$', t.v)
                if m:
                    v = m.group(2)
                    self.macros[m.group(1)] = float(v) if '.' in v else int(v)
                continue
            save = self.i
            ct = self.ctype()
            name = self.expect('ID')
            if self.at('OP', '('):
                self.function(ct, name.v, name.line)
            else:
                self.i = save
                self.prog.globals += self.decl()
        validate(self.prog)
        return self.prog


def parse_c(src):
    return CParser(tokenize(src, 'c')).parse()
