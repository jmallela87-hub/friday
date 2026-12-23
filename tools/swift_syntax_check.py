# Setup: python3 -m venv .venv && .venv/bin/pip install tree-sitter tree-sitter-swift
# Usage: .venv/bin/python tools/swift_syntax_check.py FRIDAY
"""Syntax-only check of Swift sources with tree-sitter-swift. NOT a compiler: no types, no imports resolved."""
import sys, pathlib
import tree_sitter_swift as tss
from tree_sitter import Language, Parser

parser = Parser(Language(tss.language()))
bad = 0
files = sorted(pathlib.Path(sys.argv[1]).rglob("*.swift"))
for f in files:
    src = f.read_bytes()
    tree = parser.parse(src)
    errs = []
    def walk(n):
        if n.type == "ERROR" or n.is_missing:
            errs.append(n)
        for c in n.children:
            walk(c)
    walk(tree.root_node)
    if errs:
        bad += 1
        for e in errs[:3]:
            line = e.start_point[0] + 1
            print(f"{f}:{line}: parse {'missing' if e.is_missing else 'error'} near: {src[e.start_byte:e.end_byte][:60]!r}")
print(f"checked {len(files)} files, {bad} with syntax errors")
sys.exit(1 if bad else 0)
