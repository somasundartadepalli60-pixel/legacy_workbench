"""Front-end for line-numbered legacy BASIC (GOTO/GOSUB, FOR/NEXT, WHILE/WEND, DIM, INPUT, PRINT)."""
from .ir import *
from .lexer import tokenize
from .parse_base import Base

BIN = {'=': ('==', 4, False), '<>': ('!=', 4, False), '<': ('<', 4, False), '>': ('>', 4, False),
       '<=': ('<=', 4, False), '>=': ('>=', 4, False), '+': ('+', 5, False), '-': ('-', 5, False),
       '*': ('*', 6, False), '/': ('/', 6, False), '\\': ('tdiv', 6, False), '^': ('**', 8, True)}
WORDOPS = {'MOD': ('tmod', 6, False), 'AND': ('and', 2, False), 'OR': ('or', 1, False)}
KEYWORDS = {'LET', 'PRINT', 'INPUT', 'IF', 'THEN', 'ELSE', 'GOTO', 'GOSUB', 'RETURN', 'END', 'STOP', 'FOR',
            'TO', 'STEP', 'NEXT', 'WHILE', 'WEND', 'DIM', 'MOD', 'AND', 'OR', 'NOT'}


def norm(n):
    return n.lower().replace('$', '_s')


def setline(s, n):
    s.line = n
    if s.k == 'if':
        for x in s.then + s.els:
            setline(x, n)


class BasicParser(Base):
    def __init__(self, toks):
        super().__init__(toks)
        self.tmp = 0

    # ---- expressions
    def binop(self):
        t = self.peek()
        if t.t == 'OP' and t.v in BIN:
            return BIN[t.v]
        if t.t == 'ID' and t.v in WORDOPS:
            return WORDOPS[t.v]

    def prefix(self):
        t = self.nxt()
        if t.t == 'NUM':
            return num(t.v, t.line)
        if t.t == 'STR':
            return strc(t.v, t.line)
        if t.t == 'OP' and t.v == '(':
            e = self.expr()
            self.expect('OP', ')')
            return e
        if t.t == 'OP' and t.v in '-+':
            e = self.expr(7)
            return un('-', e, t.line) if t.v == '-' else e
        if t.t == 'ID' and t.v == 'NOT':
            return un('not', self.expr(4), t.line)
        if t.t == 'ID' and t.v not in KEYWORDS:
            if self.at('OP', '('):
                self.nxt()
                if canon_builtin(t.v):
                    args = [self.expr()]
                    while self.accept('OP', ','):
                        args.append(self.expr())
                    self.expect('OP', ')')
                    return call(canon_builtin(t.v), args, t.line)
                i = self.expr()
                if self.at('OP', ','):
                    raise SourceError("multi-dimensional arrays are not supported", t.line)
                self.expect('OP', ')')
                return idx(norm(t.v), self.trunc(i), t.line)
            return var(norm(t.v), t.line)
        raise SourceError(f"unexpected {t.v!r} in expression" if t.t != 'EOF' else "unexpected end of line", t.line)

    @staticmethod
    def trunc(e):
        return e if e.k == 'num' else call('trunc', [e], e.line)

    # ---- statements
    def at_end(self):
        t = self.peek()
        return t.t in ('NL', 'EOF') or (t.t == 'OP' and t.v == ':') or (t.t == 'ID' and t.v == 'ELSE')

    def target(self):
        t = self.expect('ID')
        if t.v in KEYWORDS:
            raise SourceError(f"{t.v} cannot be used as a variable name", t.line)
        if self.accept('OP', '('):
            i = self.expr()
            self.expect('OP', ')')
            return idx(norm(t.v), self.trunc(i), t.line)
        return var(norm(t.v), t.line)

    def stmt(self):
        t = self.peek()
        if t.t != 'ID':
            raise SourceError(f"expected a statement, found {t.v!r}", t.line)
        if t.v in KEYWORDS:
            m = getattr(self, 'kw_' + t.v, None)
            if m is None:
                raise SourceError(f"unexpected keyword {t.v}", t.line)
            return m()
        return self.assignment()

    def assignment(self):
        tgt = self.target()
        self.expect('OP', '=')
        return [assign(tgt, self.expr(), tgt.line)]

    def kw_LET(self):
        self.nxt()
        return self.assignment()

    def kw_PRINT(self):
        t = self.nxt()
        args, seps, nl = [], [], True
        while not self.at_end():
            args.append(self.expr())
            if self.at('OP', ';') or self.at('OP', ','):
                sep = '' if self.nxt().v == ';' else ' '
                if self.at_end():
                    nl = False
                    break
                seps.append(sep)
            else:
                break
        return [Node('print', t.line, args=args, seps=seps, nl=nl)]

    def kw_INPUT(self):
        t = self.nxt()
        out = []
        if self.at('STR'):
            p = self.nxt()
            out.append(Node('print', t.line, args=[strc(p.v)], seps=[], nl=False))
            if not (self.accept('OP', ';') or self.accept('OP', ',')):
                raise SourceError("expected ; after INPUT prompt", t.line)
        while True:
            tg = self.target()
            out.append(Node('input', t.line, target=tg, numeric=not tg.name.endswith('_s')))
            if not self.accept('OP', ','):
                return out

    def branch(self):
        if self.at('NUM'):
            n = self.nxt()
            return [Node('goto', n.line, label=int(n.v))]
        out = []
        while True:
            out += self.stmt()
            if self.at('OP', ':') and not self.at('ID', 'ELSE', 1):
                self.nxt()
                continue
            break
        if any(x.k.startswith('m_') for x in out):
            raise SourceError("FOR/NEXT/WHILE/WEND cannot appear inside a single-line IF", self.peek().line)
        return out

    def kw_IF(self):
        t = self.nxt()
        cond = self.expr()
        if self.at('ID', 'THEN'):
            self.nxt()
        elif not self.at('ID', 'GOTO'):
            raise SourceError("IF needs THEN or GOTO", t.line)
        then, els = self.branch(), []
        if self.at('OP', ':') and self.at('ID', 'ELSE', 1):
            self.nxt()
        if self.accept('ID', 'ELSE'):
            els = self.branch()
        return [Node('if', t.line, cond=cond, then=then, els=els)]

    def _label_stmt(self, kind):
        t = self.nxt()
        n = self.expect('NUM')
        return [Node(kind, t.line, label=int(n.v))]

    def kw_GOTO(self): return self._label_stmt('goto')
    def kw_GOSUB(self): return self._label_stmt('gosub')
    def kw_RETURN(self): return [Node('retsub', self.nxt().line)]
    def kw_END(self): return [Node('end', self.nxt().line)]
    def kw_STOP(self): return [Node('end', self.nxt().line)]

    def kw_FOR(self):
        t = self.nxt()
        v = self.target()
        self.expect('OP', '=')
        start = self.expr()
        self.expect('ID', 'TO')
        end = self.expr()
        step = num(1)
        if self.accept('ID', 'STEP'):
            step = self.expr()
        if step.k == 'un' and step.e.k == 'num':
            step = num(-step.e.v)
        return [Node('m_for', t.line, var=v.name, start=start, end=end, step=step)]

    def kw_NEXT(self):
        t = self.nxt()
        n = 0
        while self.at('ID') and not self.at_end():
            self.nxt()
            n += 1
            self.accept('OP', ',')
        return [Node('m_next', t.line) for _ in range(max(n, 1))]

    def kw_WHILE(self):
        t = self.nxt()
        return [Node('m_while', t.line, cond=self.expr())]

    def kw_WEND(self): return [Node('m_wend', self.nxt().line)]

    def kw_DIM(self):
        t = self.nxt()
        out = []
        while True:
            n = self.expect('ID')
            self.expect('OP', '(')
            sz = self.expr()
            self.expect('OP', ')')
            out.append(Node('dim', t.line, name=norm(n.v), size=bin_('+', self.trunc(sz), num(1)),
                            init='' if n.v.endswith('$') else 0))
            if not self.accept('OP', ','):
                return out

    # ---- program
    def structure(self, seq):
        out, i = [], 0
        while i < len(seq):
            s = seq[i]
            if s.k in ('m_next', 'm_wend'):
                raise SourceError(f"{'NEXT' if s.k == 'm_next' else 'WEND'} without matching opener", s.line)
            if s.k not in ('m_for', 'm_while'):
                out.append(s)
                i += 1
                continue
            depth, j = 0, i
            while j < len(seq):
                if seq[j].k in ('m_for', 'm_while'):
                    depth += 1
                elif seq[j].k in ('m_next', 'm_wend'):
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            else:
                raise SourceError("FOR without NEXT" if s.k == 'm_for' else "WHILE without WEND", s.line)
            closer = seq[j]
            if (s.k, closer.k) not in (('m_for', 'm_next'), ('m_while', 'm_wend')):
                raise SourceError("mismatched loop terminator", closer.line)
            body = self.structure(seq[i + 1:j])
            out += self.build_loop(s, body)
            i = j + 1
        return out

    def build_loop(self, m, body):
        if m.k == 'm_while':
            return [Node('while', m.line, cond=m.cond, body=body)]
        self.tmp += 1
        v, pre, end, step = m.var, [], m.end, m.step
        pre.append(assign(var(v), m.start, m.line))
        if end.k != 'num':
            pre.append(assign(var(f'_fe{self.tmp}'), end, m.line))
            end = var(f'_fe{self.tmp}')
        if step.k != 'num':
            pre.append(assign(var(f'_fs{self.tmp}'), step, m.line))
            step = var(f'_fs{self.tmp}')
        if step.k == 'num':
            cond = bin_('<=' if step.v > 0 else '>=', var(v), end, m.line)
        else:
            cond = bin_('or', bin_('and', bin_('>', step, num(0)), bin_('<=', var(v), end)),
                        bin_('and', bin_('<', step, num(0)), bin_('>=', var(v), end)), m.line)
        body = body + [assign(var(v), bin_('+', var(v), step), m.line)]
        return pre + [Node('while', m.line, cond=cond, body=body)]

    def parse(self):
        lines = {}
        while True:
            while self.accept('NL'):
                pass
            if self.at('EOF'):
                break
            n = self.expect('NUM')
            if not isinstance(n.v, int):
                raise SourceError("line numbers must be integers", n.line)
            stmts = []
            while not (self.at('NL') or self.at('EOF')):
                stmts += self.stmt()
                if not self.accept('OP', ':'):
                    break
            if not (self.at('NL') or self.at('EOF')):
                raise SourceError(f"unexpected {self.peek().v!r}", self.peek().line)
            for x in stmts:
                setline(x, n.v)
            lines[n.v] = stmts
        targets = set()
        for ss in lines.values():
            for s in walk_stmts(ss):
                if s.k in ('goto', 'gosub'):
                    if s.label not in lines:
                        raise SourceError(f"{s.k.upper()} {s.label}: no such line", s.line)
                    targets.add(s.label)
        flat = []
        for n in sorted(lines):
            if n in targets:
                flat.append(Node('label', n, n=n))
            flat += lines[n]
        body = self.structure(flat)
        prog = Program('basic')
        f = Func('main', body=body)
        prog.funcs['main'] = f
        prog.gtypes, prog.garrays = collect_vars(prog)
        dimmed = {s.name for s in walk_stmts(body) if s.k == 'dim'}
        auto = [Node('dim', 0, name=a, size=num(11), init='' if a.endswith('_s') else 0)
                for a in prog.garrays if a not in dimmed]
        f.body = auto + body
        refresh_basic_vars(prog)
        validate(prog)
        return prog


def parse_basic(src):
    return BasicParser(tokenize(src, 'basic')).parse()
