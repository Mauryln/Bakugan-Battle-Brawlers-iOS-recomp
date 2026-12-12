"""Declare Bakugan hook destinations for the link-only synthetic fixture."""

import re
import sys
from pathlib import Path

port, fixture = map(Path, sys.argv[1:])
header = fixture / "ppu_recomp.h"
source = header.read_text(encoding="utf-8")
pattern = r"\bfunc_[0-9a-fA-F]{8}\b"
existing = set(re.findall(pattern, source))
references = set()
for path in port.glob("*"):
    if path.suffix in {".h", ".cpp"}:
        references.update(re.findall(pattern, path.read_text(encoding="utf-8")))
functions = sorted(references - existing)
with header.open("a", encoding="utf-8") as file:
    for function in functions:
        file.write(f"\nvoid {function}(ppu_context*);")
    file.write("\n")

definitions = ['#include "ppu_recomp.h"', "#include <cstdlib>", ""]
definitions.extend(f"void {function}(ppu_context*) {{ std::abort(); }}" for function in functions)
(fixture / "title_hook_fixture.cpp").write_text("\n".join(definitions) + "\n", encoding="utf-8")
