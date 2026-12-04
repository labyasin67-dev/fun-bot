"""Guard against the 2026-11-28 production crash class: a module-level name
used inside a function but never imported there (e.g. `text_layout` in
cogs/sessions.py send_dest, `time` in database.py save_youtube_token).

Uses symtable, so real Python scoping applies: function-local imports only
cover their own function, names bound in if/try blocks count, and
TYPE_CHECKING imports are allowlisted (annotations are strings).
"""

import ast
import builtins
import symtable
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILTINS = set(dir(builtins)) | {
    "__file__", "__name__", "__doc__", "__package__", "__loader__",
    "__spec__", "__cached__", "__annotations__", "__builtins__",
}
# (relative path, name): known non-bugs.
ALLOW = {
    ("cogs/uno.py", "self"),  # symtable reports the method parameter in the class table
    ("*", "SocializeBot"),  # TYPE_CHECKING import; annotations are strings
}


def module_bindings(tree: ast.AST) -> set[str]:
    bound: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                bound.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                bound.add(a.asname or a.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                for s in ast.walk(t):
                    if isinstance(s, ast.Name):
                        bound.add(s.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            bound.add(node.target.id)
        elif isinstance(node, ast.For):
            for s in ast.walk(node.target):
                if isinstance(s, ast.Name):
                    bound.add(s.id)
    return bound


def undefined_globals(path: Path) -> set[str]:
    src = path.read_text(errors="ignore")
    tree = ast.parse(src)
    bound = module_bindings(tree)
    table = symtable.symtable(src, str(path), "exec")
    bad: set[str] = set()

    def walk(tbl):
        for sym in tbl.get_symbols():
            name = sym.get_name()
            if (
                sym.is_global()
                and not sym.is_imported()
                and name not in bound
                and name not in BUILTINS
                and (str(path.relative_to(ROOT)), name) not in ALLOW
                and ("*", name) not in ALLOW
            ):
                bad.add(name)
        for child in tbl.get_children():
            walk(child)

    walk(table)
    return bad


class NoUndefinedGlobalsTests(unittest.TestCase):
    def test_no_undefined_globals(self):
        offenders: dict[str, list[str]] = {}
        files = sorted(ROOT.glob("*.py"))
        files += sorted((ROOT / "cogs").glob("*.py"))
        files += sorted((ROOT / "dashboard").glob("*.py"))
        for path in files:
            if path.name.startswith("__") or "_1.py" in path.name or "_2.py" in path.name:
                continue
            bad = undefined_globals(path)
            if bad:
                offenders[str(path.relative_to(ROOT))] = sorted(bad)
        self.assertEqual(offenders, {})


if __name__ == "__main__":
    unittest.main()
