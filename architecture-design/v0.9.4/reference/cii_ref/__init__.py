"""CII architecture package 0.9.3 — executable reference models.

These modules are *executable specifications*, not application code. They exist so that the
normative algorithms in the architecture package (G §2.1, G §5.3, G §5.3.1, specs/*.yaml) can be
exercised by tests and checked for determinism and internal consistency. The production
implementation lives in `cii/` (not yet written) and must reproduce the behaviour asserted by
`tests/` in this package.

Parameters are read from the package's own YAML specs (never duplicated here) so that a change
to a spec is immediately visible to the tests.
"""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
SPECS = PACKAGE_ROOT / "specs"
