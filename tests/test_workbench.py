import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
os.environ['WB_DB'] = os.path.join(tempfile.mkdtemp(), 't.db')
from workbench import db
from workbench.analysis import analyze_program
from workbench.interp import Interp
from workbench.ir import SourceError
from workbench.lexer import tokenize
from workbench.parse_basic import parse_basic
from workbench.parse_c import parse_c
from workbench.pipeline import run_pipeline, detect
from workbench.samples import SAMPLES
from workbench.transform import optimize


class Lexer(unittest.TestCase):
    def test_basic_rem_and_strings(self):
        t = tokenize('10 REM hello \'x\n20 PRINT "a;b"', 'basic')
        self.assertEqual([x.v for x in t if x.t == 'STR'], ['a;b'])

    def test_c_comments_and_chars(self):
        t = tokenize("int x = 'A'; /* c */ // d\n", 'c')
        self.assertIn(65, [x.v for x in t])

    def test_bad_char(self):
        with self.assertRaises(SourceError):
            tokenize('10 PRINT ~', 'basic')


class Parsers(unittest.TestCase):
    def test_errors_have_lines(self):
        with self.assertRaises(SourceError) as c:
            parse_basic('10 GOTO 99\n')
        self.assertIn('99', str(c.exception))
        with self.assertRaises(SourceError):
            parse_basic('10 FOR I = 1 TO 3\n')
        with self.assertRaises(SourceError):
            parse_c('int main() { int *p; return 0; }')
        with self.assertRaises(SourceError):
            parse_c('int main() { return y; }')

    def test_c_int_division_truncates(self):
        p = parse_c('int main(){ printf("%d %d\\n", -7/2, -7%3); return 0; }')
        self.assertEqual(Interp(p).run()['stdout'], '-3 -1\n')

    def test_detect(self):
        self.assertEqual(detect('10 PRINT 1'), 'basic')
        self.assertEqual(detect('int main(){}'), 'c')


class Transforms(unittest.TestCase):
    def test_goto_sample_becomes_structured(self):
        p = parse_basic(SAMPLES["BASIC: sum & factorial (GOTO loops)"][1])
        o, log = optimize(p)
        self.assertEqual(analyze_program(o)['metrics']['gotos'], 0)
        self.assertTrue(any(l['rule'] == 'goto-to-do-while' for l in log))

    def test_gosub_program_keeps_semantics(self):
        p = parse_basic(SAMPLES["BASIC: primality with GOSUB"][1])
        o, _ = optimize(p)
        for n in ['0', '1', '2', '9', '97']:
            self.assertEqual(Interp(p, [n]).run()['stdout'], Interp(o, [n]).run()['stdout'])

    def test_constant_fold_and_dead_store(self):
        p = parse_basic('10 LET A = 2 * 3\n20 LET B = 5\n30 PRINT A + 0\n')
        o, log = optimize(p)
        rules = {l['rule'] for l in log}
        self.assertIn('constant-fold', rules)
        self.assertIn('dead-store', rules)
        self.assertEqual(Interp(o).run()['stdout'], '6\n')


class Pipeline(unittest.TestCase):
    def test_all_samples_verify(self):
        for name, (lang, src) in SAMPLES.items():
            with self.subTest(name):
                r = run_pipeline(src, lang)
                self.assertTrue(r['verify']['all_passed'], r['verify']['rows'])
                self.assertGreater(len(r['vectors']), 2)
                self.assertLessEqual(r['after']['metrics']['debt_score'], r['before']['metrics']['debt_score'])


class Database(unittest.TestCase):
    def test_roundtrip(self):
        pid = db.save_project('x', 'basic', '10 PRINT 1')
        lang, src = SAMPLES["BASIC: bubble sort (arrays, FOR/NEXT)"]
        db.save_run(pid, run_pipeline(src, lang))
        self.assertIsNotNone(db.get_project(pid)['result'])
        self.assertEqual(len(db.history(pid)), 1)
        db.delete_project(pid)
        self.assertIsNone(db.get_project(pid))


if __name__ == '__main__':
    unittest.main()
