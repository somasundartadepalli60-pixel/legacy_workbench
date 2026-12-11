from .ir import SourceError


class Base:
    def __init__(self, toks):
        self.toks, self.i = toks, 0

    def peek(self, o=0):
        return self.toks[min(self.i + o, len(self.toks) - 1)]

    def nxt(self):
        t = self.toks[self.i]
        self.i = min(self.i + 1, len(self.toks) - 1)
        return t

    def at(self, t, v=None, o=0):
        k = self.peek(o)
        return k.t == t and (v is None or k.v == v)

    def accept(self, t, v=None):
        return self.nxt() if self.at(t, v) else None

    def expect(self, t, v=None):
        if self.at(t, v):
            return self.nxt()
        k = self.peek()
        raise SourceError(f"expected {v or t}, found {k.v!r}" if k.t != 'EOF' else f"expected {v or t}, found end of input", k.line)

    def mk_bin(self, op, l, r, line):
        from .ir import bin_
        return bin_(op, l, r, line)

    def expr(self, minp=0):
        left = self.prefix()
        while True:
            info = self.binop()
            if not info or info[1] < minp:
                return left
            tok = self.nxt()
            op, prec, right = info
            rhs = self.expr(prec if right else prec + 1)
            left = self.mk_bin(op, left, rhs, tok.line)
