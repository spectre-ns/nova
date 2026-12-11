"""Nova's core (``nova/``) and modules (``modules/``) stay generic: nothing about one client's overlay or programme is
written there, not even in a comment, docstring, help text, example or changelog line. Such words live only in the
overlay that is about them (``overlays/``) and its tests. This reads files only (no database)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = {".py", ".json", ".js", ".css", ".html", ".md", ".toml", ".txt"}
FORBIDDEN = ("sbir", "openteams")


def test_core_and_modules_name_no_client_or_programme():
    hits = []
    for top in ("nova", "modules"):
        for path in sorted((ROOT / top).rglob("*")):
            if not path.is_file() or path.suffix.lower() not in TEXT or "__pycache__" in path.parts:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                low = line.lower()
                if any(word in low for word in FORBIDDEN):
                    hits.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()[:120]}")
    assert not hits, "client or programme words in the core or a module (use a neutral example):\n" + "\n".join(hits)
