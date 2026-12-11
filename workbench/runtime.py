"""Runtime support code embedded in every generated program (and used by the interpreter)."""

BUILTINS = {'abs', 'int', 'trunc', 'sqrt', 'len', 'left', 'right', 'mid', 'str', 'val',
            'chr', 'asc', 'sgn', 'sin', 'cos', 'pow'}
ALIASES = {'fabs': 'abs', 'strlen': 'len', 'floor': 'int'}

PY_PRELUDE = r'''import sys, math

_tok = None
def _inp(numeric):
    global _tok
    if _tok is None:
        _tok = sys.stdin.read().split()[::-1]
    if not _tok:
        raise EOFError("input exhausted")
    v = _tok.pop()
    if not numeric:
        return v
    f = float(v)
    return int(f) if f == int(f) else f

def _out(s):
    sys.stdout.write(s)

def _fmt(v):
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, float):
        if not math.isfinite(v):
            return str(v)
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        r = round(v, 10)
        return str(int(r)) if r == int(r) else repr(r)
    return str(v)

def _tdiv(a, b):
    return int(abs(a) // abs(b)) * (1 if (a < 0) == (b < 0) else -1)

def _tmod(a, b):
    return a - b * _tdiv(a, b)

def _printf(fmt, *args):
    _out(fmt % args)

def _f_abs(x): return abs(x)
def _f_int(x): return math.floor(x)
def _f_trunc(x): return int(x)
def _f_sqrt(x): return math.sqrt(x)
def _f_len(s): return len(s)
def _f_left(s, n): return s[:int(n)]
def _f_right(s, n): return s[-int(n):] if n > 0 else ""
def _f_mid(s, a, n=None): return s[int(a) - 1:] if n is None else s[int(a) - 1:int(a) - 1 + int(n)]
def _f_str(x): return _fmt(x)
def _f_chr(n): return chr(int(n))
def _f_asc(s): return ord(s[0]) if s else 0
def _f_sgn(x): return (x > 0) - (x < 0)
def _f_sin(x): return math.sin(x)
def _f_cos(x): return math.cos(x)
def _f_pow(a, b): return a ** b
def _f_val(s):
    try:
        f = float(s)
        return int(f) if f == int(f) else f
    except ValueError:
        return 0
'''

JS_PRELUDE = r'''const _fs = require('fs');
let _tok = null;
function _out(s) { process.stdout.write(s); }
function _inp(numeric) {
  if (_tok === null) _tok = _fs.readFileSync(0, 'utf8').split(/\s+/).filter(Boolean).reverse();
  if (!_tok.length) throw new Error('input exhausted');
  const v = _tok.pop();
  return numeric ? Number(v) : v;
}
function _fmt(v) {
  if (typeof v === 'boolean') return String(+v);
  if (typeof v === 'number') {
    if (Number.isInteger(v)) return String(v);
    if (!Number.isFinite(v)) return String(v);
    return String(parseFloat(v.toFixed(10)));
  }
  return String(v);
}
function _tdiv(a, b) { return Math.trunc(a / b); }
function _tmod(a, b) { return a % b; }
function _printf(fmt, ...a) {
  let i = 0;
  _out(fmt.replace(/%([-+ 0#]*)(\d+)?(?:\.(\d+))?(?:ll|l|h)?([dicsfuxX%])/g, (m, fl, w, p, t) => {
    if (t === '%') return '%';
    let v = a[i++];
    if (typeof v === 'boolean') v = +v;
    let s;
    switch (t) {
      case 'd': case 'i': case 'u': s = String(Math.trunc(Number(v))); break;
      case 'c': s = typeof v === 'number' ? String.fromCharCode(v) : String(v); break;
      case 's': s = String(v); if (p !== undefined) s = s.slice(0, +p); break;
      case 'f': s = Number(v).toFixed(p === undefined ? 6 : +p); break;
      case 'x': s = Math.trunc(v).toString(16); break;
      default: s = Math.trunc(v).toString(16).toUpperCase();
    }
    if (w) { const W = +w; s = fl.includes('-') ? s.padEnd(W) : (fl.includes('0') && t !== 's' && t !== 'c' ? s.padStart(W, '0') : s.padStart(W)); }
    return s;
  }));
}
const _f_abs = Math.abs, _f_int = Math.floor, _f_trunc = Math.trunc, _f_sqrt = Math.sqrt;
const _f_len = s => s.length;
const _f_left = (s, n) => s.slice(0, n);
const _f_right = (s, n) => n > 0 ? s.slice(-n) : '';
const _f_mid = (s, a, n) => n === undefined ? s.slice(a - 1) : s.slice(a - 1, a - 1 + n);
const _f_str = _fmt;
const _f_chr = n => String.fromCharCode(n);
const _f_asc = s => s.length ? s.charCodeAt(0) : 0;
const _f_sgn = x => Math.sign(x) || 0;
const _f_sin = Math.sin, _f_cos = Math.cos, _f_pow = Math.pow;
const _f_val = s => { const f = parseFloat(s); return isNaN(f) ? 0 : f; };
'''
