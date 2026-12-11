"""Table-driven lexer shared by the BASIC and C front-ends."""
import re
from .ir import SourceError

NUM = r'(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?'
SPECS = {
    'basic': [
        ('COMMENT', r"(?i:REM(?![A-Za-z0-9$])[^\n]*)|'[^\n]*"),
        ('NUM', NUM), ('STR', r'"[^"\n]*"'), ('ID', r'[A-Za-z][A-Za-z0-9]*\$?'),
        ('OP', r'<>|<=|>=|[-+*/\\^=<>(),;:]'), ('NL', r'\n'), ('WS', r'[ \t\r]+')],
    'c': [
        ('COMMENT', r'//[^\n]*|/\*.*?\*/'), ('PP', r'#[^\n]*'), ('NUM', NUM + r'[fFlLuU]*'),
        ('STR', r'"(?:\\.|[^"\\\n])*"'), ('CHR', r"'(?:\\.|[^'\\\n])'"),
        ('ID', r'[A-Za-z_]\w*'),
        ('OP', r'\+\+|--|\+=|-=|\*=|/=|%=|==|!=|<=|>=|&&|\|\||[-+*/%=<>!&(){}\[\],;]'),
        ('NL', r'\n'), ('WS', r'[ \t\r]+')],
}
ESC = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '\\': '\\', '"': '"', "'": "'"}


class Tok:
    __slots__ = ('t', 'v', 'line', 'col')

    def __init__(self, t, v, line, col):
        self.t, self.v, self.line, self.col = t, v, line, col

    def __repr__(self):
        return f"Tok({self.t},{self.v!r},{self.line})"


def unescape(s):
    out, i = [], 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s):
            out.append(ESC.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return ''.join(out)


def tokenize(src, lang):
    rx = re.compile('|'.join(f'(?P<{n}>{p})' for n, p in SPECS[lang]), re.S)
    toks, pos, line, ls = [], 0, 1, 0
    while pos < len(src):
        m = rx.match(src, pos)
        if not m:
            raise SourceError(f"unexpected character {src[pos]!r}", line)
        kind, text = m.lastgroup, m.group()
        col = pos - ls + 1
        if kind == 'NUM':
            t = text.rstrip('fFlLuU') if lang == 'c' else text
            toks.append(Tok('NUM', float(t) if any(c in t for c in '.eE') else int(t), line, col))
        elif kind == 'STR':
            toks.append(Tok('STR', unescape(text[1:-1]) if lang == 'c' else text[1:-1], line, col))
        elif kind == 'CHR':
            toks.append(Tok('NUM', ord(unescape(text[1:-1])), line, col))
        elif kind == 'ID':
            toks.append(Tok('ID', text.upper() if lang == 'basic' else text, line, col))
        elif kind in ('OP', 'PP'):
            toks.append(Tok(kind, text, line, col))
        elif kind == 'NL' and lang == 'basic':
            toks.append(Tok('NL', '\n', line, col))
        nl = text.count('\n')
        if nl:
            line += nl
            ls = pos + text.rfind('\n') + 1
        pos = m.end()
    toks.append(Tok('EOF', '', line, 0))
    return toks
