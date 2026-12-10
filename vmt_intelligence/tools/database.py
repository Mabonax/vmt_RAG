"""Read-only SQLite query tool with a single-statement guard."""
import sqlite3
from pathlib import Path


class DatabaseTool:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve(strict=True)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)

    def query(self, sql: str, params: tuple = (), limit: int = 500) -> list[dict]:
        statement = sql.strip()
        if not statement or ";" in statement.rstrip(";"):
            raise ValueError("Provide exactly one SQL statement.")
        if not statement.lower().startswith(("select ", "with ", "pragma table_info")):
            raise PermissionError("Only read queries are allowed.")
        if limit < 1 or limit > 5000:
            raise ValueError("limit must be between 1 and 5000.")
        uri = self.path.as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            cursor = db.execute(statement, params)
            return [dict(row) for row in cursor.fetchmany(limit)]
