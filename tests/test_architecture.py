"""Layering rules, checked on the source files (no database needed)."""

import ast
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "concierge"


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def test_repositories_do_not_commit():
    """Only the Unit of Work owns the transaction."""
    for path in (SRC / "db" / "repositories").glob("*.py"):
        assert ".commit(" not in path.read_text(), f"{path.name} must not commit"


def test_cli_and_services_do_not_touch_the_database_driver():
    """Commands and use cases reach the database only through repositories / Database()."""
    for package in ("cli", "services"):
        files = list((SRC / package).rglob("*.py"))
        assert files, f"{package} package not found"
        for path in files:
            offenders = {
                m for m in imported_modules(path) if m.split(".")[0] in {"sqlalchemy", "psycopg"}
            }
            assert not offenders, f"{package}/{path.name} imports {offenders}"


def test_services_do_not_print_or_use_typer():
    for path in (SRC / "services").rglob("*.py"):
        assert "typer" not in imported_modules(path), f"{path.name} must not import typer"
        assert "print(" not in path.read_text(), f"{path.name} must not print"


def test_the_source_uses_pydantic_not_dataclasses():
    """One way to define data in this project: pydantic models."""
    files = list(SRC.rglob("*.py"))
    assert len(files) > 20, "source tree not found"
    for path in files:
        assert "dataclasses" not in imported_modules(path), f"{path.name} uses dataclasses"


def test_the_public_surface_of_services_defines_no_pydantic_models():
    """Request, report and result models live in `concierge.schemas`; services only use them.

    The public surface is a service module, a service package's `__init__.py` and its
    `service.py`. Private modules of a package (e.g. `ingestion/rows.py`) may define internal
    models that never cross a layer boundary.
    """
    services = SRC / "services"
    public = [
        *services.glob("*.py"),
        *services.glob("*/__init__.py"),
        *services.glob("*/service.py"),
    ]
    assert any(p.parent.name == "ingestion" for p in public), "ingestion package not found"
    for path in public:
        tree = ast.parse(path.read_text())
        defined = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            and any(getattr(base, "id", None) == "BaseModel" for base in node.bases)
        ]
        assert not defined, f"{path.name} defines models {defined}: move them to concierge/schemas"


def test_repositories_use_statements_not_legacy_session_methods():
    """Queries are built with select/insert/update/delete and run with execute/scalars."""
    legacy = (".get(self.model", ".add(", ".delete(obj", ".merge(", ".refresh(", ".query(")
    for path in (SRC / "db" / "repositories").glob("*.py"):
        text = path.read_text()
        for call in legacy:
            assert f"session{call}" not in text, (
                f"{path.name} uses session{call}...: build a statement"
            )


def test_importing_schemas_does_not_load_the_database_layer():
    """Schemas are plain models: an agent tool that needs `IngestRequest` must not import the ORM.

    Checked at runtime in a fresh interpreter, so transitive imports count too.
    """
    code = (
        "import sys, concierge.schemas; "
        "print(sorted(m for m in sys.modules if m == 'sqlalchemy' or m.startswith('concierge.db')))"
    )
    result = subprocess.run(  # noqa: S603 - fixed command, no outside input
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]", f"concierge.schemas loads: {result.stdout.strip()}"


def test_only_entry_points_open_the_database():
    """`Database` (the composition root) is opened by an entry point, never by a command or service.

    Today that is `cli/runner.py`; a server's startup hook will be the second one.
    """
    allowed = {SRC / "bootstrap.py", SRC / "cli" / "runner.py"}
    for path in SRC.rglob("*.py"):
        if path not in allowed:
            assert "concierge.bootstrap" not in imported_modules(path), (
                f"{path.relative_to(SRC)} imports concierge.bootstrap: use run_with_database"
            )


def test_utils_are_leaves():
    """`utils` (HTML cleaning, PII masking, language detection) is reused wherever raw text could
    leave the process (before an LLM, before a trace). It must not depend on the database, the
    services, the CLI or tracing, and nothing that sees raw text may send it to LangSmith."""
    forbidden = {"sqlalchemy", "psycopg", "typer", "langsmith", "langchain", "langchain_core"}
    forbidden_inside = {"concierge.db", "concierge.services", "concierge.cli", "concierge.schemas"}
    files = list((SRC / "utils").rglob("*.py"))
    assert len(files) >= 5, "utils package not found"
    for path in files:
        modules = imported_modules(path)
        assert not {m for m in modules if m.split(".")[0] in forbidden}, path.name
        assert not {m for m in modules if any(m.startswith(f) for f in forbidden_inside)}, path.name
        assert "dataclasses" not in modules, f"{path.name} uses dataclasses"
        assert "print(" not in path.read_text(), f"{path.name} must not print"


def test_importing_the_masker_does_not_load_the_language_model():
    """The `__init__` files in `utils` have no imports, so the masker does not load py3langid and
    numpy. Checked at runtime in a fresh interpreter."""
    heavy = ("py3langid", "numpy", "concierge.utils.text.language")
    code = (
        "import sys, concierge.utils.text.pii; "
        f"print(sorted(m for m in {heavy!r} if m in sys.modules))"
    )
    result = subprocess.run(  # noqa: S603 - fixed command, no outside input
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]", f"the masker loads: {result.stdout.strip()}"


def test_ingestion_never_traces_the_text_it_reads():
    """Raw reviews pass through ingestion: no LangSmith or LangChain import may live there."""
    for path in (SRC / "services" / "ingestion").rglob("*.py"):
        offenders = {
            m for m in imported_modules(path) if m.split(".")[0] in {"langsmith", "langchain"}
        }
        assert not offenders, f"{path.name} imports {offenders}"


def test_indexing_reads_only_the_masked_review_text():
    """Review text leaves Postgres for an external API only in its masked form."""
    from concierge.db.repositories import ReviewRepository

    selected = {c.name for c in ReviewRepository.texts_statement("en").selected_columns}
    assert selected == {"listing_id", "id", "date", "comment_masked"}


def test_only_the_vectorstore_package_imports_the_qdrant_client():
    """Qdrant is reached through `concierge.vectorstore`, the way Postgres is through `db`."""
    inside = SRC / "vectorstore"
    assert any(inside.rglob("*.py")), "vectorstore package not found"
    for path in SRC.rglob("*.py"):
        if inside in path.parents:
            continue
        offenders = {m for m in imported_modules(path) if m.split(".")[0] == "qdrant_client"}
        assert not offenders, (
            f"{path.relative_to(SRC)} imports {offenders}: use concierge.vectorstore"
        )


def test_vectorstore_is_a_leaf_below_the_services():
    forbidden = {"concierge.db", "concierge.services", "concierge.cli", "concierge.schemas"}
    heavy = {"sqlalchemy", "langchain", "langchain_core", "langchain_openai", "langsmith"}
    for path in (SRC / "vectorstore").rglob("*.py"):
        modules = imported_modules(path)
        assert not {m for m in modules if any(m.startswith(f) for f in forbidden)}, path.name
        assert not {m for m in modules if m.split(".")[0] in heavy}, path.name
        assert "print(" not in path.read_text(), f"{path.name} must not print"


def test_indexing_does_not_trace():
    """Indexing sends hundreds of thousands of texts: none of them may become a trace."""
    files = [*(SRC / "services" / "indexing").rglob("*.py"), *(SRC / "vectorstore").rglob("*.py")]
    assert len(files) >= 10, "indexing and vectorstore packages not found"
    for path in files:
        offenders = {
            m
            for m in imported_modules(path)
            if m.split(".")[0] == "langsmith" or m == "concierge.tracing"
        }
        assert not offenders, f"{path.name} imports {offenders}"
