"""Control-flow / data-flow analyses: liveness, must-defined, reaching definitions, dominators, loops, metrics."""
from .cfg import build_cfg
from .emit import expr_str, stmt_str
from .ir import *


def defs_uses(s):
    uses = set()
    for e in stmt_exprs(s):
        uses |= expr_vars(e)
    defs, weak = set(), False
    if s.k in ('assign', 'input'):
        defs = {s.target.name}
        if s.target.k == 'idx':
            weak = True
            uses.add(s.target.name)
    elif s.k == 'dim':
        defs = {s.name}
    return defs, uses, weak


def term_uses(t):
    if t[0] == 'branch':
        return expr_vars(t[1])
    if t[0] == 'ret' and t[1] is not None:
        return expr_vars(t[1])
    return set()


def nesting(body):
    d = 0
    for s in body:
        if s.k == 'if':
            d = max(d, 1 + max(nesting(s.then), nesting(s.els)))
        elif s.k == 'while':
            d = max(d, 1 + nesting(s.body))
    return d


def always_live(prog):
    return set(prog.gtypes) | set(prog.garrays) if prog.lang == 'c' else set()


def analyze_function(prog, f):
    g = build_cfg(f)
    reach = g.reachable()
    R = sorted(reach)
    entry = g.entry
    preds = {b: [] for b in R}
    for b in R:
        for t in g.succs(b):
            if t in preds:
                preds[t].append(b)
    always = always_live(prog)

    # liveness (backward)
    live_in = {b: set() for b in R}
    changed = True
    while changed:
        changed = False
        for b in reversed(R):
            blk = g.blocks[b]
            live = set(term_uses(blk.term))
            for t in g.succs(b):
                live |= live_in.get(t, set())
            for st in reversed(blk.stmts):
                d, u, weak = defs_uses(st)
                if not weak:
                    live -= d
                live |= u
            if live != live_in[b]:
                live_in[b], changed = live, True
    dead = []
    for b in R:
        blk = g.blocks[b]
        live = set(term_uses(blk.term))
        for t in g.succs(b):
            live |= live_in.get(t, set())
        for st in reversed(blk.stmts):
            d, u, weak = defs_uses(st)
            if (st.k == 'assign' and st.target.k == 'var' and st.target.name not in live
                    and st.target.name not in always and is_pure(st.expr)):
                dead.append(st)
            if not weak:
                live -= d
            live |= u

    # must-defined (forward) -> use before assignment
    allv = set()
    for b in R:
        for st in g.blocks[b].stmts:
            d, u, _ = defs_uses(st)
            allv |= d | u
    init = set(f.params) | always
    IN = {b: set(allv) for b in R}
    IN[entry] = set(init)
    OUT = {}

    def walk(b, cur, report=None):
        for st in g.blocks[b].stmts:
            d, u, weak = defs_uses(st)
            if report is not None:
                for v in sorted(u - cur):
                    report.setdefault(v, st.line)
            cur |= d
        if report is not None:
            for v in sorted(term_uses(g.blocks[b].term) - cur):
                report.setdefault(v, g.blocks[b].line)
        return cur
    changed = True
    while changed:
        changed = False
        for b in R:
            if b != entry:
                ps = [OUT[p] for p in preds[b] if p in OUT]
                new = set.intersection(*ps) if ps else set(allv)
                if new != IN[b]:
                    IN[b], changed = new, True
            o = walk(b, set(IN[b]))
            if OUT.get(b) != o:
                OUT[b], changed = o, True
    uninit = {}
    for b in R:
        walk(b, set(IN[b]), uninit)

    # reaching definitions -> def-use chains
    by_var, defvar, defline = {}, {}, {}
    for b in R:
        for i, st in enumerate(g.blocks[b].stmts):
            d, _, _ = defs_uses(st)
            for v in d:
                by_var.setdefault(v, set()).add((b, i))
                defvar[(b, i)], defline[(b, i)] = v, st.line

    def sim(b, cur, chains=None):
        blk = g.blocks[b]
        for i, st in enumerate(blk.stmts):
            d, u, weak = defs_uses(st)
            if chains is not None:
                for did in cur:
                    if defvar[did] in u:
                        chains.add((defvar[did], defline[did], st.line))
            for v in d:
                if not weak:
                    cur -= by_var[v]
                cur.add((b, i))
        if chains is not None:
            for did in cur:
                if defvar[did] in term_uses(blk.term):
                    chains.add((defvar[did], defline[did], blk.line))
        return cur
    RIN, ROUT, changed = {b: set() for b in R}, {}, True
    while changed:
        changed = False
        for b in R:
            RIN[b] = set().union(*[ROUT.get(p, set()) for p in preds[b]]) if preds[b] else set()
            o = sim(b, set(RIN[b]))
            if ROUT.get(b) != o:
                ROUT[b], changed = o, True
    chains = set()
    for b in R:
        sim(b, set(RIN[b]), chains)

    # dominators, loops
    dom = {b: set(R) for b in R}
    dom[entry] = {entry}
    changed = True
    while changed:
        changed = False
        for b in R:
            if b == entry:
                continue
            ps = [dom[p] for p in preds[b]]
            new = {b} | (set.intersection(*ps) if ps else set())
            if new != dom[b]:
                dom[b], changed = new, True
    back = [(n, h) for n in R for h in g.succs(n) if h in dom[n]]
    loops = []
    for n, h in back:
        body, stack = {h, n}, [n]
        while stack:
            x = stack.pop()
            for p in preds[x]:
                if p not in body:
                    body.add(p)
                    stack.append(p)
        loops.append({'header': h, 'line': g.blocks[h].line, 'blocks': len(body)})
    color, retreat = {}, 0
    stack = [(entry, iter(g.succs(entry)))]
    color[entry] = 1
    while stack:
        n, it = stack[-1]
        for t in it:
            if color.get(t) == 1 and t not in dom[n]:
                retreat += 1
            if t not in color:
                color[t] = 1
                stack.append((t, iter(g.succs(t))))
                break
        else:
            color[n] = 2
            stack.pop()
    unreach = [b for b in g.blocks if b.id not in reach and (b.stmts or b.term[0] not in ('ret',))]
    edges = [(a, b, k) for a, b, k in g.edges() if a in reach]
    return {'cfg': g, 'reach': reach, 'dead': dead, 'uninit': uninit, 'chains': chains, 'loops': loops,
            'irreducible': retreat, 'unreachable': unreach, 'edges': edges, 'back': set(back),
            'cyclomatic': max(1, len(edges) - len(reach) + 2)}


def cfg_json(res):
    g = res['cfg']
    nodes = []
    keep = set(res['reach']) | {b.id for b in res['unreachable']}
    headers = {l['header'] for l in res['loops']}
    for b in g.blocks:
        if b.id not in keep:
            continue
        lab = [stmt_str(s) for s in b.stmts]
        t = b.term
        if t[0] == 'branch':
            lab.append('if ' + expr_str(t[1]))
        elif t[0] == 'ret' and t[1] is not None:
            lab.append('return ' + expr_str(t[1]))
        elif t[0] in ('end', 'retsub'):
            lab.append(t[0])
        elif t[0] == 'gosub':
            lab.append(f'gosub B{t[1]}')
        nodes.append({'id': b.id, 'line': b.line, 'lines': [x[:46] for x in lab[:6]] + (['…'] if len(lab) > 6 else []),
                      'dead': b.id not in res['reach'], 'loop': b.id in headers})
    edges = [{'from': a, 'to': t, 'kind': k, 'back': (a, t) in res['back']}
             for a, t, k in g.edges() if a in keep and t in keep]
    return {'nodes': nodes, 'edges': edges}


def analyze_program(prog):
    funcs, findings, tot = [], [], dict(gotos=0, gosubs=0, loops=0, cyc=0, dead=0, uninit=0, unreach=0,
                                        irr=0, depth=0, stmts=0, blocks=0)
    for f in prog.funcs.values():
        r = analyze_function(prog, f)
        for s in walk_stmts(f.body):
            tot['stmts'] += 1
            tot['gotos'] += s.k == 'goto'
            tot['gosubs'] += s.k == 'gosub'
        tot['loops'] += len(r['loops'])
        tot['cyc'] += r['cyclomatic']
        tot['dead'] += len(r['dead'])
        tot['uninit'] += len(r['uninit'])
        tot['unreach'] += len(r['unreachable'])
        tot['irr'] += r['irreducible']
        tot['depth'] = max(tot['depth'], nesting(f.body))
        tot['blocks'] += len(r['reach'])
        for s in r['dead']:
            findings.append({'severity': 'warn', 'kind': 'dead-store', 'line': s.line, 'func': f.name,
                             'message': f"value assigned by `{stmt_str(s)}` is never read"})
        for b in r['unreachable']:
            findings.append({'severity': 'warn', 'kind': 'unreachable', 'line': b.line, 'func': f.name,
                             'message': 'unreachable code'})
        for v, ln in r['uninit'].items():
            findings.append({'severity': 'info', 'kind': 'uninitialized', 'line': ln, 'func': f.name,
                             'message': f"'{v}' may be read before it is assigned (relies on implicit default)"})
        for l in r['loops']:
            findings.append({'severity': 'info', 'kind': 'loop', 'line': l['line'], 'func': f.name,
                             'message': f"natural loop with {l['blocks']} basic blocks"})
        if r['irreducible']:
            findings.append({'severity': 'error', 'kind': 'irreducible', 'line': 0, 'func': f.name,
                             'message': f"{r['irreducible']} irreducible jump(s): control enters a loop from outside"})
        if r['cyclomatic'] > 10:
            findings.append({'severity': 'warn', 'kind': 'complexity', 'line': 0, 'func': f.name,
                             'message': f"cyclomatic complexity {r['cyclomatic']}"})
        funcs.append({'name': f.name, 'cfg': cfg_json(r), 'cyclomatic': r['cyclomatic'],
                      'chains': [{'var': v, 'def': a, 'use': b} for v, a, b in sorted(r['chains'])][:400],
                      'loops': r['loops']})
    if tot['gotos'] + tot['gosubs']:
        findings.insert(0, {'severity': 'warn', 'kind': 'goto', 'line': 0, 'func': '',
                            'message': f"{tot['gotos']} GOTO and {tot['gosubs']} GOSUB jumps remain (unstructured control flow)"})
    score = min(100, tot['gotos'] * 4 + tot['gosubs'] * 3 + tot['irr'] * 12 + tot['unreach'] * 5 + tot['dead'] * 3
                + tot['uninit'] * 2 + max(0, tot['cyc'] - 10) * 2 + max(0, tot['depth'] - 3) * 3)
    metrics = {'statements': tot['stmts'], 'basic_blocks': tot['blocks'], 'gotos': tot['gotos'],
               'gosubs': tot['gosubs'], 'loops': tot['loops'], 'cyclomatic': tot['cyc'],
               'max_nesting': tot['depth'], 'dead_stores': tot['dead'], 'unreachable_blocks': tot['unreach'],
               'uninitialized_uses': tot['uninit'], 'irreducible_jumps': tot['irr'], 'debt_score': score}
    return {'metrics': metrics, 'functions': funcs, 'findings': findings}


def dead_store_nodes(prog, f):
    return {id(s) for s in analyze_function(prog, f)['dead']}


def static_edges(prog):
    out = set()
    for f in prog.funcs.values():
        g = build_cfg(f)
        for b in g.reachable():
            for t in g.succs(b):
                out.add((f.name, b, t))
    return out
