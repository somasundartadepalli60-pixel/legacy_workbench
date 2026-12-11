# Automated Legacy Code Refactoring & Transpilation Workbench

100% local / offline. Python standard library only (no pip install). Optional: `node` for JavaScript verification.

## Run
    python run.py            # web UI at http://127.0.0.1:8765
    python -m workbench.cli examples/prime.bas --out out/     # command line
    python -m unittest discover -s tests                      # test suite

## Pipeline
| Stage | Module | What it does |
|---|---|---|
| Lexer | `lexer.py` | Table-driven tokenizer for line-numbered **BASIC** and a **C subset** |
| Parsers | `parse_basic.py`, `parse_c.py` | Pratt expression parsers lowering both languages to one shared IR (`ir.py`); FOR/NEXT, do-while, for desugar to `while` |
| CFG | `cfg.py` | Basic blocks for structured *and* GOTO/GOSUB code; dominators, natural loops, irreducible-jump detection |
| Data flow | `analysis.py` | Liveness (dead stores), must-defined (implicit init), reaching definitions (def-use chains), metrics + debt score |
| Transforms | `transform.py` | Constant folding/algebra, constant branches, unreachable code, dead-store removal, **GOTO elimination** (do-while, while, skip-forward, if/else idioms). Every rewrite is logged |
| Back-ends | `emit.py` | Python and JavaScript. Structured output when no jumps remain; otherwise a CFG state-machine dispatcher with a GOSUB stack |
| Test synthesis | `testgen.py` | Coverage-guided input generation (CFG edge coverage); golden outputs recorded from the *original* program via `interp.py` |
| Verification | `verify.py` | Compares original vs optimized IR vs generated Python vs generated JS on every vector |
| Storage | `db.py` | SQLite: projects, runs, test cases, rule log |

## Supported subset (be aware)
* BASIC: LET, PRINT (`;` `,`), INPUT, IF/THEN/ELSE (single line), GOTO, GOSUB/RETURN, FOR/NEXT/STEP, WHILE/WEND, DIM (1-D), END/STOP, string builtins.
* C: int/long/short/char/float/double, 1-D arrays, functions + recursion, if/else/while/for/do-while/break, printf/scanf/puts/putchar, `#define NAME number`.
* Not supported (reported with a line number, never silently mis-translated): pointers, structs, switch, goto/continue in C, multi-dim arrays, array parameters, assignment-as-expression.
* Booleans print as 1/0. Verification covers observable stdout for the generated test vectors; it is strong evidence, not a formal proof.
* Generated programs run locally via `subprocess` with a timeout; the server binds to 127.0.0.1 only.

## Extending
Add a language: write a lexer spec + parser producing `ir.Program`; every analysis, transform, back-end and test generator then works unchanged.
Add a target: subclass/extend `emit.Gen`. Add a rule: append to `optimize()` in `transform.py` and cover it with a test.
