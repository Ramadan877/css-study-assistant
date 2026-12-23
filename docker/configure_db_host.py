"""One-time edit: let existing Psycopg calls use the Compose database hostname."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "css_assistant"
SEARCH = APP / "retrieval" / "database_search.py"
HOST = 'os.getenv("CSS_DB_HOST", "127.0.0.1")'


def update(path):
    # Use byte offsets to preserve UTF-8, comments, line endings and unrelated code.
    data = path.read_bytes()
    prefix = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    data = data[len(prefix):]
    tree = ast.parse(data.decode("utf-8"), filename=str(path))
    offsets = [0]
    for line in data.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    edits = []
    calls = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or ast.unparse(node.func) != "psycopg.connect":
            continue
        calls += 1
        value = next((kw.value for kw in node.keywords if kw.arg == "host"), None)
        if value is None:
            raise SystemExit(f"No explicit host in {path.name}. Review manually.")
        if ast.unparse(value) == ast.unparse(ast.parse(HOST, mode="eval").body):
            continue
        if not isinstance(value, ast.Constant) or value.value not in ("127.0.0.1", "localhost"):
            raise SystemExit(f"Custom host in {path.name}:{node.lineno}. Review manually.")
        edits.append((offsets[value.lineno - 1] + value.col_offset,
                      offsets[value.end_lineno - 1] + value.end_col_offset))
    if path == SEARCH and not calls:
        raise SystemExit("No psycopg.connect calls in database_search.py. Review manually.")
    if edits and not any(isinstance(n, ast.Import) and any(
            a.name == "os" and a.asname in (None, "os") for a in n.names)
            for n in tree.body):
        raise SystemExit(f"Add 'import os' to {path.name}, save it, and retry.")
    for start, end in sorted(edits, reverse=True):
        data = data[:start] + HOST.encode() + data[end:]
    ast.parse(data.decode("utf-8"))
    return prefix + data, len(edits)


if __name__ == "__main__":
    if not SEARCH.is_file() or not (APP / "main.py").is_file():
        raise SystemExit("Extract the ZIP into the project root, alongside src and sql.")
    paths = [SEARCH, APP / "import_chunks.py", APP / "check_database.py"]
    changes = [(p, *update(p)) for p in paths if p.is_file()]
    for path, content, count in changes:
        if count:
            path.write_bytes(content)
        print(f"{path.relative_to(ROOT)}: {count} host setting(s) updated")
    print("Ready. Review the changes with git diff -- src/css_assistant")
