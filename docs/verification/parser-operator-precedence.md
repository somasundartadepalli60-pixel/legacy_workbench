# Verification plan: parser operator precedence

## Source references

- workbench/parse_base.py
- workbench/parse_basic.py
- workbench/parse_c.py

## Topic-specific verification

- [ ] Identify behavior related to operator-precedence.
- [ ] Record a reproducible input example.
- [ ] Define the expected result.
- [ ] Add relevant regression tests.
- [ ] Verify failure handling.
- [ ] Compare behavior before and after changes.
- [ ] Record actual test results.

## Existing tests

tests/test_workbench.py

## Test command

python -m unittest discover -s tests -v

## Status

Topic-specific verification pending.
No new test results are claimed.
