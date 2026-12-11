"""Control-flow graph construction. Structured and unstructured (GOTO/GOSUB) code lower to the same CFG."""
from .ir import SourceError

SIMPLE = {'assign', 'print', 'printf', 'input', 'dim', 'expr'}


class Block:
    def __init__(self, bid):
        self.id, self.stmts, self.term, self.line = bid, [], None, 0


class CFG:
    def __init__(self, fname):
        self.fname, self.blocks, self.entry, self.retsites = fname, [], 0, []

    def succs(self, bid):
        t = self.blocks[bid].term
        k = t[0]
        if k == 'jump':
            return [t[1]]
        if k == 'branch':
            return [t[2], t[3]] if t[2] != t[3] else [t[2]]
        if k == 'gosub':
            return [t[1]]
        if k == 'retsub':
            return list(self.retsites)
        return []

    def edges(self):
        out = []
        for b in self.blocks:
            t = b.term
            if t[0] == 'jump':
                out.append((b.id, t[1], 'jump'))
            elif t[0] == 'branch':
                out.append((b.id, t[2], 'true'))
                out.append((b.id, t[3], 'false'))
            elif t[0] == 'gosub':
                out.append((b.id, t[1], 'call'))
            elif t[0] == 'retsub':
                out += [(b.id, r, 'return') for r in self.retsites]
        return out

    def reachable(self):
        seen, stack = {self.entry}, [self.entry]
        while stack:
            for s in self.succs(stack.pop()):
                if s not in seen:
                    seen.add(s)
                    stack.append(s)
        return seen


def build_cfg(func):
    g = CFG(func.name)
    labels, defined, loops = {}, set(), []

    def nb():
        b = Block(len(g.blocks))
        g.blocks.append(b)
        return b

    def lab(n):
        if n not in labels:
            labels[n] = nb()
        return labels[n]

    st = {'cur': nb()}

    def cur():
        if st['cur'] is None:
            st['cur'] = nb()
        return st['cur']

    def term(t, line=0):
        c = cur()
        c.term = t
        c.line = c.line or line
        st['cur'] = None

    def jump_to(b):
        if st['cur'] is not None:
            st['cur'].term = ('jump', b.id)

    def one(s):
        k = s.k
        if k in SIMPLE:
            c = cur()
            c.stmts.append(s)
            c.line = c.line or s.line
        elif k == 'if':
            c = cur()
            c.line = c.line or s.line
            tb, join = nb(), nb()
            fb = nb() if s.els else join
            c.term = ('branch', s.cond, tb.id, fb.id)
            st['cur'] = tb
            lower(s.then)
            jump_to(join)
            if s.els:
                st['cur'] = fb
                lower(s.els)
                jump_to(join)
            st['cur'] = join
        elif k == 'while':
            head, body, ex = nb(), nb(), nb()
            head.line = s.line
            term(('jump', head.id), s.line)
            head.term = ('branch', s.cond, body.id, ex.id)
            loops.append(ex)
            st['cur'] = body
            lower(s.body)
            jump_to(head)
            loops.pop()
            st['cur'] = ex
        elif k == 'break':
            if not loops:
                raise SourceError("break outside loop", s.line)
            term(('jump', loops[-1].id), s.line)
        elif k == 'return':
            term(('ret', s.expr), s.line)
        elif k == 'goto':
            term(('jump', lab(s.label).id), s.line)
        elif k == 'label':
            b = lab(s.n)
            defined.add(s.n)
            jump_to(b)
            st['cur'] = b
            b.line = b.line or s.line
        elif k == 'gosub':
            c = cur()
            r = nb()
            c.term = ('gosub', lab(s.label).id, r.id)
            g.retsites.append(r.id)
            st['cur'] = r
        elif k == 'retsub':
            term(('retsub',), s.line)
        elif k == 'end':
            term(('end',), s.line)
        else:
            raise SourceError(f"cannot lower statement '{k}'", s.line)

    def lower(body):
        for s in body:
            one(s)

    lower(func.body)
    if st['cur'] is not None and st['cur'].term is None:
        st['cur'].term = ('ret', None)
    for b in g.blocks:
        if b.term is None:
            b.term = ('ret', None)
    missing = set(labels) - defined
    if missing:
        raise SourceError(f"jump to undefined line {sorted(missing)[0]}")
    return g
