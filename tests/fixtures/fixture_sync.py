import sys
from pathlib import Path
assert "TEST_SECRET" in sys.stdin.read()
if sys.argv[1:]: sys.exit(0)
with open("/state/passes", "a") as f:
    f.write("x")
Path("/wiki/Index.md").touch()
Path("/wiki/English").mkdir(exist_ok=True)
Path("/wiki/English/private.md").write_text("private")
Path("/wiki/.hidden.md").touch()
