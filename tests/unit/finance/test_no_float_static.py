"""FIN-U-05: Decimal only — a static check that no binary float exists in the engine (N §3).

``test_engine_semantics.test_no_float_appears_in_results_or_traces`` checks results at run time;
this test checks the source: the calculation path (``cii.finance``) and the fact projection and
selection it depends on (``cii.xbrl``) contain no float literal, no ``float(...)`` call, no
``float`` annotation and no ``math`` floating-point function. ``cii.xbrl.companyfacts`` converts
an incoming binary float (only possible if a caller parsed JSON without ``parse_float=Decimal``)
through ``repr`` into ``Decimal``; that single defensive ``isinstance(value, float)`` branch is
the documented exception.

What a static scan cannot see: ``int / int`` true division yields a float without the word
``float`` appearing. The runtime complement is
``test_engine_semantics.test_no_float_appears_in_results_or_traces``; a manual audit at the
2026-11-26 review found every ``/`` in the scanned path to be ``Decimal`` arithmetic or a
``pathlib.Path`` join.
"""

from __future__ import annotations

import ast
from pathlib import Path

import cii

PACKAGE = Path(cii.__file__).parent
SCANNED = [PACKAGE / "finance", PACKAGE / "xbrl"]
# (file, line text fragment) pairs that may mention ``float`` for the reason in the docstring.
ALLOWED = {("companyfacts.py", "isinstance(value, float)")}
_MATH_FLOAT = {"sqrt", "exp", "log", "log10", "pow", "fsum", "floor", "ceil", "isclose"}


def _violations(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    found: list[str] = []
    for node in ast.walk(ast.parse(source, filename=str(path))):
        line = getattr(node, "lineno", 0)
        text = lines[line - 1] if line else ""
        if any(path.name == name and fragment in text for name, fragment in ALLOWED):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{path.name}:{line} float literal {node.value!r}")
        elif isinstance(node, ast.Name) and node.id == "float":
            found.append(f"{path.name}:{line} uses float")
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "math"
            and node.attr in _MATH_FLOAT
        ):
            found.append(f"{path.name}:{line} math.{node.attr}")
    return found


def test_no_binary_float_in_the_calculation_path() -> None:
    files = sorted(
        p for root in SCANNED for p in root.rglob("*.py") if "__pycache__" not in p.parts
    )
    assert len(files) >= 10
    violations = [v for path in files for v in _violations(path)]
    assert not violations, "binary floats in the Decimal-only path (FIN-U-05):\n" + "\n".join(
        violations
    )


def test_the_scanner_detects_floats(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("x = 0.5\ny = float('1')\nimport math\nz = math.sqrt(4)\n", encoding="utf-8")
    assert len(_violations(probe)) == 3
