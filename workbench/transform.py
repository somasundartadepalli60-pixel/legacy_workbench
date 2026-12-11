"""Semantics-preserving transformation rules. Every application is logged; verify.py proves equivalence on tests."""
import copy
from .analysis import dead_store_nodes
from .emit import expr_str, stmt_str
from .ir import *
from .runtime import PY_PRELUDE

_ns = {}
exec(PY_PRELUDE, _ns)
INV = {'<': '>=', '>': '<=', '<=': '>', '>=': '<', '==': '!=', '!=': '=='}
FOLDABLE = {'abs', 'int', 'trunc', 'sqrt', 'sgn', 'sin', 'cos', 'pow', 'len', 'left', 'right', 'mid', 'chr', 'asc', 'str', 'val'}
TERMINAL = {'return', 'break', 'goto', 'end', 'retsub'}


def negate(e):
    if e.k == 'bin' and e.op in INV:
        return bin_(INV[e.op], e.l, e.r, e.line)
    if e.k == 'un' and e.op == 'not':
        return e.e
    if e.k == 'num':
        return num(0 if e.v else 1, e.line)
    return un('not', e, e.line)


def _eval_bin(op, a, b):
    import operator as o
    try:
        if op == 'tdiv':
            return _ns['_tdiv'](a, b)
        if op == 'tmod':
            return _ns['_tmod'](a, b)
        if op == '**':
            return a ** b if abs(b) <= 64 and abs(a) < 1e6 else None
        r = {'+': o.add, '-': o.sub, '*': o.mul, '/': o.truediv, '==': o.eq, '!=': o.ne, '<': o.lt, '>': o.gt,
             '<=': o.le, '>=': o.ge, 'and': lambda x, y: x and y, 'or': lambda x, y: x or y}[op](a, b)
        return int(r) if isinstance(r, bool) else r
    except Exception:
        return None


def fold(e):
    k = e.k
    if k == 'bin':
        e.l, e.r = fold(e.l), fold(e.r)
        l, r = e.l, e.r
        if l.k == 'num' and r.k == 'num':
            v = _eval_bin(e.op, l.v, r.v)
            if v is not None and not isinstance(v, complex):
                return num(v, e.line)
        if l.k == 'str' and r.k == 'str' and e.op == '+':
            return strc(l.v + r.v, e.line)
        o = e.op
        rz, lz = r.k == 'num' and r.v == 0, l.k == 'num' and l.v == 0
        r1, l1 = r.k == 'num' and r.v == 1, l.k == 'num' and l.v == 1
        if o == '+' and rz: return l
        if o == '+' and lz: return r
        if o == '-' and rz: return l
        if o in ('*', 'tdiv') and r1: return l
        if o == '*' and l1: return r
        if o == '/' and r1: return l
        if o == '**' and r1: return l
        if o == '*' and ((rz and is_pure(l)) or (lz and is_pure(r))): return num(0, e.line)
        if o == '**' and r.k == 'num' and r.v == 2 and l.k == 'var': return bin_('*', l, copy.deepcopy(l), e.line)
        return e
    if k == 'un':
        e.e = fold(e.e)
        if e.op == '-' and e.e.k == 'num': return num(-e.e.v, e.line)
        if e.op == '-' and e.e.k == 'un' and e.e.op == '-': return e.e.e
        if e.op == 'not' and e.e.k == 'num': return num(0 if e.e.v else 1, e.line)
        if e.op == 'not' and e.e.k == 'bin' and e.e.op in INV: return negate(e.e)
        return e
    if k == 'idx':
        e.index = fold(e.index)
    elif k == 'call':
        e.args = [fold(a) for a in e.args]
        c = canon_builtin(e.name)
        if c in FOLDABLE and not getattr(e, 'user', False) and all(a.k in ('num', 'str') for a in e.args):
            try:
                v = _ns['_f_' + c](*[a.v for a in e.args])
                return strc(v, e.line) if isinstance(v, str) else num(v, e.line)
            except Exception:
                pass
    return e


def label_refs(f):
    refs = {}
    for s in walk_stmts(f.body):
        if s.k == 'goto':
            refs[s.label] = refs.get(s.label, 0) + 1
        elif s.k == 'gosub':
            refs[s.label] = refs.get(s.label, 0) + 100
    return refs


def _only_goto(s):
    return s.k == 'if' and not s.els and len(s.then) == 1 and s.then[0].k == 'goto'


def _targeted(seg, refs):
    return any(x.k == 'label' and refs.get(x.n) for x in walk_stmts(seg))


def goto_elim_list(f, body, log):
    """Recognise classic GOTO idioms: do-while, while, skip-forward, if/else."""
    changed = True
    while changed:
        changed = False
        refs = label_refs(f)
        n = len(body)
        for i in range(n):
            s = body[i]
            # A: label L ... IF c GOTO L   -> do { } while (c)
            if s.k == 'label' and refs.get(s.n) == 1:
                for j in range(i + 1, n):
                    t = body[j]
                    if _only_goto(t) and t.then[0].label == s.n and not _targeted(body[i + 1:j], refs):
                        brk = Node('if', t.line, cond=negate(t.cond), then=[Node('break', t.line)], els=[])
                        w = Node('while', s.line, cond=num(1), body=body[i + 1:j] + [brk])
                        body[i:j + 1] = [w]
                        log.append(dict(rule='goto-to-do-while', func=f.name, line=s.line,
                                        detail=f'backward jump at line {t.line} -> loop over lines {s.n}..{t.line}'))
                        changed = True
                        break
                if changed:
                    break
                # C: label L; IF c GOTO E; ...; GOTO L; label E  -> while (!c)
                if i + 1 < n and _only_goto(body[i + 1]):
                    e = body[i + 1].then[0].label
                    for j in range(i + 2, n - 1):
                        if (body[j].k == 'goto' and body[j].label == s.n and body[j + 1].k == 'label'
                                and body[j + 1].n == e and refs.get(e) == 1
                                and not _targeted(body[i + 2:j], refs)):
                            w = Node('while', s.line, cond=negate(body[i + 1].cond), body=body[i + 2:j])
                            body[i:j + 2] = [w]
                            log.append(dict(rule='goto-to-while', func=f.name, line=s.line,
                                            detail=f'loop header at line {s.n} exits to {e}'))
                            changed = True
                            break
                if changed:
                    break
            if s.k == 'if' and not s.els and s.then and s.then[-1].k == 'goto':
                m = s.then[-1].label
                if refs.get(m) != 1:
                    continue
                for j in range(i + 1, n):
                    if body[j].k == 'label' and body[j].n == m:
                        seg = body[i + 1:j]
                        if _targeted(seg, refs):
                            break
                        if len(s.then) == 1:      # B: forward skip
                            s2 = Node('if', s.line, cond=negate(s.cond), then=seg, els=[])
                            rule = 'goto-to-if'
                        else:                     # G: if/else diamond
                            s2 = Node('if', s.line, cond=s.cond, then=s.then[:-1], els=seg)
                            rule = 'goto-to-if-else'
                        body[i:j + 1] = [s2]
                        log.append(dict(rule=rule, func=f.name, line=s.line, detail=f'jump to {m} replaced by structured if'))
                        changed = True
                        break
                if changed:
                    break
    return body


def has_label(seg):
    return any(x.k == 'label' for x in walk_stmts(seg))


def prune_labels(f):
    refs = label_refs(f)
    f.body = map_lists(f.body, lambda b: [s for s in b if not (s.k == 'label' and s.n not in refs)])


def optimize(prog):
    p = copy.deepcopy(prog)
    log = []
    for _ in range(10):
        n0 = len(log)
        for f in p.funcs.values():
            f.body = map_lists(f.body, lambda b, f=f: goto_elim_list(f, b, log))
            prune_labels(f)
            for st in walk_stmts(f.body):
                before = [expr_str(e) for e in stmt_exprs(st)]
                map_exprs(st, fold)
                after = [expr_str(e) for e in stmt_exprs(st)]
                for a, b in zip(before, after):
                    if a != b:
                        log.append(dict(rule='constant-fold', func=f.name, line=st.line, detail=f'{a}  =>  {b}'))

            def simp(body, f=f):
                out = []
                for st in body:
                    if st.k == 'if':
                        c = st.cond
                        if c.k == 'num':
                            keep, drop = (st.then, st.els) if c.v else (st.els, st.then)
                            if not has_label(drop):
                                log.append(dict(rule='constant-branch', func=f.name, line=st.line,
                                                detail=f'condition is always {"true" if c.v else "false"}'))
                                out.extend(keep)
                                continue
                        if st.els and not st.then:
                            st.cond, st.then, st.els = negate(c), st.els, []
                            log.append(dict(rule='invert-empty-then', func=f.name, line=st.line, detail='empty then-branch'))
                        elif st.els and c.k == 'un' and c.op == 'not':
                            st.cond, st.then, st.els = c.e, st.els, st.then
                            log.append(dict(rule='swap-negated-if', func=f.name, line=st.line, detail='if not c ... else ...'))
                        if not st.then and not st.els and is_pure(st.cond):
                            log.append(dict(rule='remove-empty-if', func=f.name, line=st.line, detail='no effect'))
                            continue
                    elif st.k == 'while' and st.cond.k == 'num' and not st.cond.v and not has_label(st.body):
                        log.append(dict(rule='remove-dead-loop', func=f.name, line=st.line, detail='loop never runs'))
                        continue
                    out.append(st)
                return out
            f.body = map_lists(f.body, simp)

            def unr(body, f=f):
                out, dead = [], False
                for st in body:
                    if st.k == 'label':
                        dead = False
                    if dead:
                        log.append(dict(rule='unreachable-code', func=f.name, line=st.line, detail=stmt_str(st)))
                        continue
                    out.append(st)
                    dead = st.k in TERMINAL
                return out
            f.body = map_lists(f.body, unr)
            prune_labels(f)
            dead = dead_store_nodes(p, f)
            if dead:
                def rm(body):
                    out = []
                    for st in body:
                        if id(st) in dead:
                            log.append(dict(rule='dead-store', func=f.name, line=st.line, detail=stmt_str(st)))
                        else:
                            out.append(st)
                    return out
                f.body = map_lists(f.body, rm)
        for st in p.globals:
            map_exprs(st, fold)
        if len(log) == n0:
            break
    refresh_basic_vars(p)
    return p, log
