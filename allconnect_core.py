from __future__ import annotations

import os
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


APP_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_DIR / "data" / "allconnect.sqlite3"
DEFAULT_NOTE_ROOTS = (
    Path(r"F:\my_workspace\study_note"),
    Path(r"F:\my_workspace\精读论文\notes"),
)
ROOT_GROUP = "（根目录）"


@dataclass(frozen=True)
class SourceCandidate:
    location: str
    title: str
    location_key: str


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize_path(value: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(os.path.expandvars(str(value)))))


def file_identity(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_dev}:{stat.st_ino}" if stat.st_ino else ""


def markdown_title(path: Path) -> str:
    return path.stem


def source_spec(location: str, require_file: bool = True) -> tuple[str, str, str]:
    location = location.strip()
    windows_path = bool(re.match(r"^[A-Za-z]:[\\/]", location) or location.startswith("\\\\"))
    parsed = urlsplit(location) if not windows_path else None
    if parsed and parsed.scheme:
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError("网页地址必须是完整的 HTTP 或 HTTPS 地址。")
        normalized = urlunsplit(
            (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.query, "")
        )
        return "web", normalized, normalized

    path = Path(os.path.expandvars(location)).expanduser()
    if not path.is_absolute():
        path = path.resolve()
    if require_file and not path.is_file():
        raise ValueError("本地来源文件不存在。")
    display = str(path)
    key = normalize_path(path)
    kind = "pdf" if path.suffix.lower() == ".pdf" else "file"
    return kind, display, key


class Database:
    def __init__(self, path: str | os.PathLike[str] = DEFAULT_DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA busy_timeout = 3000")
        self._create_schema()

    def _create_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS roots (
                id INTEGER PRIMARY KEY,
                path TEXT NOT NULL,
                path_key TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('note', 'source')),
                enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                UNIQUE(path_key, role)
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY,
                root_id INTEGER REFERENCES roots(id) ON DELETE SET NULL,
                path TEXT NOT NULL,
                path_key TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                custom_title TEXT NOT NULL DEFAULT '',
                file_key TEXT NOT NULL DEFAULT '',
                group_name TEXT NOT NULL DEFAULT '（根目录）',
                modified_ns INTEGER NOT NULL DEFAULT 0,
                available INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ('pdf', 'web', 'file')),
                location TEXT NOT NULL,
                location_key TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                available INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS links (
                id INTEGER PRIMARY KEY,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                locator TEXT NOT NULL DEFAULT '',
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(note_id, source_id)
            );

            CREATE TABLE IF NOT EXISTS group_links (
                id INTEGER PRIMARY KEY,
                root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                locator TEXT NOT NULL DEFAULT '',
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(root_id, group_name, source_id)
            );

            CREATE TABLE IF NOT EXISTS collections (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER REFERENCES collections(id) ON DELETE SET NULL,
                name TEXT NOT NULL CHECK (trim(name) <> ''),
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS collection_notes (
                collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                PRIMARY KEY(collection_id, note_id)
            );

            CREATE INDEX IF NOT EXISTS idx_notes_root_group
            ON notes(root_id, group_name);
            CREATE INDEX IF NOT EXISTS idx_links_source
            ON links(source_id);
            CREATE INDEX IF NOT EXISTS idx_group_links_source
            ON group_links(source_id);
            CREATE INDEX IF NOT EXISTS idx_collections_parent
            ON collections(parent_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_collections_root_name
            ON collections(name COLLATE NOCASE) WHERE parent_id IS NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_collections_sibling_name
            ON collections(parent_id, name COLLATE NOCASE) WHERE parent_id IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_collection_notes_note
            ON collection_notes(note_id);
            PRAGMA user_version = 4;
            """
        )
        note_columns = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(notes)").fetchall()
        }
        if "custom_title" not in note_columns:
            self.conn.execute(
                "ALTER TABLE notes ADD COLUMN custom_title TEXT NOT NULL DEFAULT ''"
            )
        self.conn.commit()

    def close(self) -> None:
        self.conn.execute("PRAGMA optimize")
        self.conn.close()

    def seed_default_roots(self) -> None:
        if self.conn.execute("SELECT COUNT(*) FROM roots").fetchone()[0]:
            return
        for path in DEFAULT_NOTE_ROOTS:
            if path.is_dir():
                self.add_root(path, "note")

    def add_root(self, path: str | os.PathLike[str], role: str) -> int:
        if role not in {"note", "source"}:
            raise ValueError("目录角色无效。")
        path = Path(path)
        if not path.is_dir():
            raise ValueError("目录不存在。")
        display = str(path.resolve())
        key = normalize_path(path)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO roots(path, path_key, role, enabled)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(path_key, role) DO UPDATE SET path=excluded.path, enabled=1
                """,
                (display, key, role),
            )
        return self.conn.execute(
            "SELECT id FROM roots WHERE path_key=? AND role=?", (key, role)
        ).fetchone()[0]

    def disable_root(self, root_id: int) -> None:
        row = self.conn.execute("SELECT role FROM roots WHERE id=?", (root_id,)).fetchone()
        if not row:
            return
        with self.conn:
            self.conn.execute("UPDATE roots SET enabled=0 WHERE id=?", (root_id,))
            if row["role"] == "note":
                self.conn.execute("UPDATE notes SET available=0 WHERE root_id=?", (root_id,))

    def list_roots(self, role: str | None = None, enabled_only: bool = True) -> list[sqlite3.Row]:
        clauses, params = [], []
        if role:
            clauses.append("role=?")
            params.append(role)
        if enabled_only:
            clauses.append("enabled=1")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return list(self.conn.execute(f"SELECT * FROM roots{where} ORDER BY role, path", params))

    def scan_notes(self) -> dict[str, int]:
        roots = sorted(self.list_roots("note"), key=lambda row: len(row["path_key"]), reverse=True)
        root_ids = [row["id"] for row in roots]
        if root_ids:
            placeholders = ",".join("?" for _ in root_ids)
            self.conn.execute(
                f"UPDATE notes SET available=0 WHERE root_id IN ({placeholders})", root_ids
            )

        seen: set[str] = set()
        scanned = 0
        renamed = 0
        with self.conn:
            for root in roots:
                root_path = Path(root["path"])
                if not root_path.is_dir():
                    continue
                for current, directories, files in os.walk(root_path, followlinks=False):
                    directories.sort(key=str.casefold)
                    files.sort(key=str.casefold)
                    for filename in files:
                        if Path(filename).suffix.lower() != ".md":
                            continue
                        path = Path(current) / filename
                        path_key = normalize_path(path)
                        if path_key in seen:
                            continue
                        seen.add(path_key)
                        try:
                            stat = path.stat()
                            identity = file_identity(path)
                            title = markdown_title(path)
                            relative = path.relative_to(root_path)
                        except (OSError, ValueError):
                            continue
                        group = relative.parts[0] if len(relative.parts) > 1 else ROOT_GROUP
                        existing = self.conn.execute(
                            "SELECT id FROM notes WHERE path_key=?", (path_key,)
                        ).fetchone()
                        if not existing and identity:
                            matches = self.conn.execute(
                                "SELECT id FROM notes WHERE file_key=? AND available=0 LIMIT 2",
                                (identity,),
                            ).fetchall()
                            if len(matches) == 1:
                                existing = matches[0]
                                renamed += 1
                        values = (
                            root["id"],
                            str(path),
                            path_key,
                            title,
                            identity,
                            group,
                            stat.st_mtime_ns,
                        )
                        if existing:
                            self.conn.execute(
                                """
                                UPDATE notes
                                SET root_id=?, path=?, path_key=?, title=?, file_key=?,
                                    group_name=?, modified_ns=?, available=1
                                WHERE id=?
                                """,
                                values + (existing["id"],),
                            )
                        else:
                            self.conn.execute(
                                """
                                INSERT INTO notes(
                                    root_id, path, path_key, title, file_key,
                                    group_name, modified_ns, available
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                                """,
                                values,
                            )
                        scanned += 1
        missing = self.conn.execute("SELECT COUNT(*) FROM notes WHERE available=0").fetchone()[0]
        return {"scanned": scanned, "missing": missing, "renamed": renamed}

    def scan_source_candidates(self) -> list[SourceCandidate]:
        candidates: dict[str, SourceCandidate] = {}
        for root in self.list_roots("source"):
            root_path = Path(root["path"])
            if not root_path.is_dir():
                continue
            for current, directories, files in os.walk(root_path, followlinks=False):
                directories.sort(key=str.casefold)
                files.sort(key=str.casefold)
                for filename in files:
                    if Path(filename).suffix.lower() != ".pdf":
                        continue
                    path = Path(current) / filename
                    key = normalize_path(path)
                    candidates.setdefault(key, SourceCandidate(str(path), path.stem, key))
        return sorted(candidates.values(), key=lambda item: item.title.casefold())

    def refresh_source_availability(self) -> None:
        with self.conn:
            for row in self.conn.execute("SELECT id, kind, location FROM sources").fetchall():
                available = 1 if row["kind"] == "web" or Path(row["location"]).is_file() else 0
                self.conn.execute(
                    "UPDATE sources SET available=? WHERE id=?", (available, row["id"])
                )

    def group_stats(self) -> list[dict]:
        rows = self.conn.execute(
            """
            WITH note_stats AS (
                SELECT n.root_id, r.path AS root_path, n.group_name,
                       COUNT(*) AS note_count,
                       SUM(CASE WHEN n.available=0 THEN 1 ELSE 0 END) AS missing_count
                FROM notes n
                JOIN roots r ON r.id=n.root_id AND r.role='note' AND r.enabled=1
                GROUP BY n.root_id, r.path, n.group_name
            ), group_sources AS (
                SELECT n.root_id, n.group_name, l.source_id
                FROM notes n JOIN links l ON l.note_id=n.id
                UNION
                SELECT root_id, group_name, source_id FROM group_links
            )
            SELECT s.root_id, s.root_path, s.group_name, s.note_count, s.missing_count,
                   COUNT(DISTINCT gs.source_id) AS source_count
            FROM note_stats s
            LEFT JOIN group_sources gs
              ON gs.root_id=s.root_id AND gs.group_name=s.group_name
            GROUP BY s.root_id, s.root_path, s.group_name, s.note_count, s.missing_count
            ORDER BY s.root_path, s.group_name
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def get_group(self, root_id: int, group_name: str) -> dict | None:
        row = self.conn.execute(
            """
            SELECT r.id AS root_id, r.path AS root_path, n.group_name,
                   COUNT(*) AS note_count,
                   SUM(CASE WHEN n.available=0 THEN 1 ELSE 0 END) AS missing_count
            FROM roots r JOIN notes n ON n.root_id=r.id
            WHERE r.id=? AND r.enabled=1 AND n.group_name=?
            GROUP BY r.id, r.path, n.group_name
            """,
            (root_id, group_name),
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["path"] = (
            result["root_path"]
            if group_name == ROOT_GROUP
            else str(Path(result["root_path"]) / group_name)
        )
        root_name = Path(result["root_path"]).name
        result["title"] = root_name if group_name == ROOT_GROUP else f"{root_name} / {group_name}"
        return result

    def group_edges(self) -> list[tuple[tuple[int, str], tuple[int, str], int]]:
        rows = self.conn.execute(
            """
            SELECT DISTINCT l.source_id, n.root_id, n.group_name
            FROM links l
            JOIN notes n ON n.id=l.note_id
            JOIN roots r ON r.id=n.root_id AND r.enabled=1
            UNION
            SELECT DISTINCT gl.source_id, gl.root_id, gl.group_name
            FROM group_links gl JOIN roots r ON r.id=gl.root_id AND r.enabled=1
            """
        ).fetchall()
        by_source: dict[int, set[tuple[int, str]]] = defaultdict(set)
        for row in rows:
            by_source[row["source_id"]].add((row["root_id"], row["group_name"]))
        weights: dict[tuple[tuple[int, str], tuple[int, str]], int] = defaultdict(int)
        for groups in by_source.values():
            for left, right in combinations(sorted(groups), 2):
                weights[(left, right)] += 1
        return [(left, right, count) for (left, right), count in weights.items()]

    def list_collections(self) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM collections child WHERE child.parent_id=c.id)
                       AS child_count,
                   (SELECT COUNT(*) FROM collection_notes cn WHERE cn.collection_id=c.id)
                       AS note_count
            FROM collections c
            ORDER BY c.name COLLATE NOCASE, c.id
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def get_collection(self, collection_id: int) -> dict | None:
        row = self.conn.execute(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM collections child WHERE child.parent_id=c.id)
                       AS child_count,
                   (SELECT COUNT(*) FROM collection_notes cn WHERE cn.collection_id=c.id)
                       AS note_count
            FROM collections c WHERE c.id=?
            """,
            (collection_id,),
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        ancestry = self.conn.execute(
            """
            WITH RECURSIVE ancestors(id, parent_id, name, depth) AS (
                SELECT id, parent_id, name, 0 FROM collections WHERE id=?
                UNION ALL
                SELECT c.id, c.parent_id, c.name, a.depth + 1
                FROM collections c JOIN ancestors a ON c.id=a.parent_id
            )
            SELECT name FROM ancestors ORDER BY depth DESC
            """,
            (collection_id,),
        ).fetchall()
        result["path"] = " / ".join(item["name"] for item in ancestry)
        return result

    def save_collection(
        self,
        name: str,
        description: str = "",
        parent_id: int | None = None,
        collection_id: int | None = None,
    ) -> int:
        name = name.strip()
        if not name:
            raise ValueError("栏目名称不能为空。")
        if parent_id is not None and not self.get_collection(parent_id):
            raise ValueError("父栏目不存在。")
        if collection_id is not None:
            if not self.get_collection(collection_id):
                raise ValueError("栏目不存在。")
            if parent_id == collection_id:
                raise ValueError("栏目不能成为自己的父栏目。")
            if parent_id is not None:
                creates_cycle = self.conn.execute(
                    """
                    WITH RECURSIVE descendants(id) AS (
                        SELECT id FROM collections WHERE parent_id=?
                        UNION ALL
                        SELECT c.id FROM collections c
                        JOIN descendants d ON c.parent_id=d.id
                    )
                    SELECT 1 FROM descendants WHERE id=? LIMIT 1
                    """,
                    (collection_id, parent_id),
                ).fetchone()
                if creates_cycle:
                    raise ValueError("不能把栏目移动到自己的子栏目中。")
        stamp = now_text()
        try:
            with self.conn:
                if collection_id is None:
                    collection_id = self.conn.execute(
                        """
                        INSERT INTO collections(parent_id, name, description, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (parent_id, name, description.strip(), stamp, stamp),
                    ).lastrowid
                else:
                    self.conn.execute(
                        """
                        UPDATE collections
                        SET parent_id=?, name=?, description=?, updated_at=?
                        WHERE id=?
                        """,
                        (parent_id, name, description.strip(), stamp, collection_id),
                    )
        except sqlite3.IntegrityError as error:
            raise ValueError("同一级中已经存在同名栏目。") from error
        return int(collection_id)

    def delete_collection(self, collection_id: int) -> None:
        collection = self.get_collection(collection_id)
        if not collection:
            return
        try:
            with self.conn:
                self.conn.execute(
                    "UPDATE collections SET parent_id=? WHERE parent_id=?",
                    (collection["parent_id"], collection_id),
                )
                self.conn.execute("DELETE FROM collections WHERE id=?", (collection_id,))
        except sqlite3.IntegrityError as error:
            raise ValueError("上一级已有与子栏目同名的栏目，请先移动或重命名子栏目。") from error

    def collection_note_ids(self, collection_id: int) -> set[int]:
        return {
            row["note_id"]
            for row in self.conn.execute(
                "SELECT note_id FROM collection_notes WHERE collection_id=?",
                (collection_id,),
            ).fetchall()
        }

    def set_collection_notes(self, collection_id: int, note_ids: list[int]) -> None:
        if not self.get_collection(collection_id):
            raise ValueError("栏目不存在。")
        unique_ids = sorted({int(note_id) for note_id in note_ids})
        stamp = now_text()
        try:
            with self.conn:
                self.conn.execute(
                    "DELETE FROM collection_notes WHERE collection_id=?", (collection_id,)
                )
                self.conn.executemany(
                    """
                    INSERT INTO collection_notes(collection_id, note_id, created_at)
                    VALUES (?, ?, ?)
                    """,
                    [(collection_id, note_id, stamp) for note_id in unique_ids],
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("部分笔记已经不存在，请刷新索引后重试。") from error

    def collections_for_note(self, note_id: int) -> list[dict]:
        rows = self.conn.execute(
            """
            SELECT c.* FROM collection_notes cn
            JOIN collections c ON c.id=cn.collection_id
            WHERE cn.note_id=? ORDER BY c.name COLLATE NOCASE
            """,
            (note_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def set_note_collections(self, note_id: int, collection_ids: list[int]) -> None:
        if not self.get_note(note_id):
            raise ValueError("笔记不存在。")
        unique_ids = sorted({int(collection_id) for collection_id in collection_ids})
        stamp = now_text()
        try:
            with self.conn:
                self.conn.execute("DELETE FROM collection_notes WHERE note_id=?", (note_id,))
                self.conn.executemany(
                    """
                    INSERT INTO collection_notes(collection_id, note_id, created_at)
                    VALUES (?, ?, ?)
                    """,
                    [(collection_id, note_id, stamp) for collection_id in unique_ids],
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("部分栏目已经不存在，请刷新后重试。") from error

    def collection_graph(
        self,
        expanded_collections: set[int] | None = None,
        expanded_notes: set[int] | None = None,
        limit: int = 150,
    ) -> dict:
        expanded_collections = {int(value) for value in (expanded_collections or set())}
        expanded_notes = {int(value) for value in (expanded_notes or set())}
        collection_rows = self.list_collections()
        children: dict[int | None, list[dict]] = defaultdict(list)
        for row in collection_rows:
            children[row["parent_id"]].append(row)

        membership_rows = self.conn.execute(
            """
            SELECT cn.collection_id, n.id, n.title, n.custom_title, n.path, n.available,
                   (SELECT COUNT(*) FROM links l WHERE l.note_id=n.id) AS source_count
            FROM collection_notes cn JOIN notes n ON n.id=cn.note_id
            ORDER BY COALESCE(NULLIF(n.custom_title, ''), n.title) COLLATE NOCASE, n.id
            """
        ).fetchall()
        members: dict[int, list[dict]] = defaultdict(list)
        for row in membership_rows:
            note = dict(row)
            note["title"] = note["custom_title"] or note["title"]
            members[row["collection_id"]].append(note)

        collections: list[dict] = []
        notes: dict[int, dict] = {}
        sources: dict[int, dict] = {}
        edges: list[tuple[str, int, str, int]] = []
        truncated = False

        def node_count() -> int:
            return len(collections) + len(notes) + len(sources)

        def add_collection(row: dict, level: int, parent_id: int | None = None) -> None:
            nonlocal truncated
            if node_count() >= limit:
                truncated = True
                return
            item = dict(row)
            item["level"] = level
            item["expanded"] = item["id"] in expanded_collections
            collections.append(item)
            if parent_id is not None:
                edges.append(("collection", parent_id, "collection", item["id"]))
            if not item["expanded"]:
                return
            for child in children.get(item["id"], []):
                add_collection(child, level + 1, item["id"])
            for note in members.get(item["id"], []):
                note_id = note["id"]
                if note_id not in notes:
                    if node_count() >= limit:
                        truncated = True
                        continue
                    notes[note_id] = {**note, "level": level + 1}
                else:
                    notes[note_id]["level"] = max(notes[note_id]["level"], level + 1)
                edges.append(("collection", item["id"], "note", note_id))

        for root in children.get(None, []):
            add_collection(root, 0)

        visible_expanded_notes = sorted(expanded_notes.intersection(notes))
        for note in notes.values():
            note["expanded"] = note["id"] in expanded_notes
        if visible_expanded_notes:
            placeholders = ",".join("?" for _ in visible_expanded_notes)
            link_rows = self.conn.execute(
                f"""
                SELECT l.id AS link_id, l.note_id, s.id AS source_id,
                       s.kind, s.location, s.title, s.available
                FROM links l JOIN sources s ON s.id=l.source_id
                WHERE l.note_id IN ({placeholders})
                ORDER BY s.title COLLATE NOCASE, s.id
                """,
                visible_expanded_notes,
            ).fetchall()
            for row in link_rows:
                note_id = row["note_id"]
                link_id = row["link_id"]
                if node_count() >= limit:
                    truncated = True
                    continue
                sources[link_id] = {
                    **dict(row),
                    "id": row["source_id"],
                    "graph_id": link_id,
                    "level": notes[note_id]["level"] + 1,
                }
                edges.append(("note", note_id, "source", link_id))

        return {
            "collections": collections,
            "notes": list(notes.values()),
            "sources": list(sources.values()),
            "edges": edges,
            "truncated": truncated,
        }

    def list_notes(
        self,
        query: str = "",
        root_id: int | None = None,
        group_name: str | None = None,
        limit: int = 5000,
    ) -> list[sqlite3.Row]:
        clauses = ["r.enabled=1", "r.role='note'"]
        params: list[object] = []
        if query.strip():
            clauses.append("(n.title LIKE ? OR n.custom_title LIKE ? OR n.path LIKE ?)")
            term = f"%{query.strip()}%"
            params.extend((term, term, term))
        if root_id is not None:
            clauses.append("n.root_id=?")
            params.append(root_id)
        if group_name is not None:
            clauses.append("n.group_name=?")
            params.append(group_name)
        params.append(limit)
        rows = self.conn.execute(
                f"""
                SELECT n.* FROM notes n JOIN roots r ON r.id=n.root_id
                WHERE {' AND '.join(clauses)}
                ORDER BY n.available DESC,
                         COALESCE(NULLIF(n.custom_title, ''), n.title) COLLATE NOCASE
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [self._display_note(row) for row in rows]

    def list_sources(self, query: str = "", limit: int = 5000) -> list[sqlite3.Row]:
        params: list[object] = []
        where = ""
        if query.strip():
            term = f"%{query.strip()}%"
            where = "WHERE title LIKE ? OR location LIKE ? OR note LIKE ?"
            params.extend((term, term, term))
        params.append(limit)
        return list(
            self.conn.execute(
                f"SELECT * FROM sources {where} ORDER BY available DESC, title COLLATE NOCASE LIMIT ?",
                params,
            )
        )

    @staticmethod
    def _display_note(row: sqlite3.Row) -> dict:
        note = dict(row)
        note["default_title"] = note["title"]
        note["title"] = note.get("custom_title", "").strip() or note["title"]
        return note

    def get_note(self, note_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return self._display_note(row) if row else None

    def update_note_title(self, note_id: int, title: str) -> None:
        row = self.conn.execute("SELECT path FROM notes WHERE id=?", (note_id,)).fetchone()
        if not row:
            raise ValueError("笔记不存在。")
        title = title.strip()
        default_title = Path(row["path"]).stem
        with self.conn:
            self.conn.execute(
                "UPDATE notes SET custom_title=? WHERE id=?",
                ("" if not title or title == default_title else title, note_id),
            )

    def get_source(self, source_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()

    def find_source_by_location(self, location: str) -> sqlite3.Row | None:
        _, _, key = source_spec(location, require_file=False)
        return self.conn.execute("SELECT * FROM sources WHERE location_key=?", (key,)).fetchone()

    def create_source(self, location: str, title: str = "", note: str = "") -> int:
        kind, display, key = source_spec(location)
        title = title.strip() or (
            Path(display).stem if kind != "web" else urlsplit(display).netloc
        )
        stamp = now_text()
        try:
            with self.conn:
                cursor = self.conn.execute(
                    """
                    INSERT INTO sources(
                        kind, location, location_key, title, note,
                        available, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (kind, display, key, title, note.strip(), stamp, stamp),
                )
            return cursor.lastrowid
        except sqlite3.IntegrityError as error:
            raise ValueError("该路径或网址已经存在于来源库中。") from error

    def update_source(self, source_id: int, location: str, title: str, note: str) -> None:
        kind, display, key = source_spec(location)
        title = title.strip() or (
            Path(display).stem if kind != "web" else urlsplit(display).netloc
        )
        try:
            with self.conn:
                self.conn.execute(
                    """
                    UPDATE sources
                    SET kind=?, location=?, location_key=?, title=?, note=?,
                        available=1, updated_at=?
                    WHERE id=?
                    """,
                    (kind, display, key, title, note.strip(), now_text(), source_id),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("另一个来源已经使用该路径或网址。") from error

    def save_link(self, note_id: int, source_id: int, locator: str, comment: str) -> int:
        stamp = now_text()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO links(note_id, source_id, locator, comment, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(note_id, source_id) DO UPDATE SET
                    locator=excluded.locator,
                    comment=excluded.comment,
                    updated_at=excluded.updated_at
                """,
                (note_id, source_id, locator.strip(), comment.strip(), stamp, stamp),
            )
        return self.conn.execute(
            "SELECT id FROM links WHERE note_id=? AND source_id=?", (note_id, source_id)
        ).fetchone()[0]

    def save_link_with_source(
        self,
        note_id: int,
        location: str,
        title: str,
        source_note: str,
        locator: str,
        comment: str,
    ) -> tuple[int, int]:
        kind, display, key = source_spec(location)
        title = title.strip() or (
            Path(display).stem if kind != "web" else urlsplit(display).netloc
        )
        existing = self.conn.execute(
            "SELECT id FROM sources WHERE location_key=?", (key,)
        ).fetchone()
        stamp = now_text()
        with self.conn:
            if existing:
                source_id = existing["id"]
            else:
                source_id = self.conn.execute(
                    """
                    INSERT INTO sources(
                        kind, location, location_key, title, note,
                        available, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (kind, display, key, title, source_note.strip(), stamp, stamp),
                ).lastrowid
            self.conn.execute(
                """
                INSERT INTO links(note_id, source_id, locator, comment, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(note_id, source_id) DO UPDATE SET
                    locator=excluded.locator,
                    comment=excluded.comment,
                    updated_at=excluded.updated_at
                """,
                (note_id, source_id, locator.strip(), comment.strip(), stamp, stamp),
            )
        link_id = self.conn.execute(
            "SELECT id FROM links WHERE note_id=? AND source_id=?", (note_id, source_id)
        ).fetchone()[0]
        return source_id, link_id

    def save_group_link(
        self,
        root_id: int,
        group_name: str,
        source_id: int,
        locator: str,
        comment: str,
    ) -> int:
        if not self.get_group(root_id, group_name):
            raise ValueError("该目录组当前不存在。")
        stamp = now_text()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO group_links(
                    root_id, group_name, source_id, locator, comment, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(root_id, group_name, source_id) DO UPDATE SET
                    locator=excluded.locator,
                    comment=excluded.comment,
                    updated_at=excluded.updated_at
                """,
                (root_id, group_name, source_id, locator.strip(), comment.strip(), stamp, stamp),
            )
        return self.conn.execute(
            """
            SELECT id FROM group_links
            WHERE root_id=? AND group_name=? AND source_id=?
            """,
            (root_id, group_name, source_id),
        ).fetchone()[0]

    def save_group_link_with_source(
        self,
        root_id: int,
        group_name: str,
        location: str,
        title: str,
        source_note: str,
        locator: str,
        comment: str,
    ) -> tuple[int, int]:
        if not self.get_group(root_id, group_name):
            raise ValueError("该目录组当前不存在。")
        kind, display, key = source_spec(location)
        title = title.strip() or (
            Path(display).stem if kind != "web" else urlsplit(display).netloc
        )
        existing = self.conn.execute(
            "SELECT id FROM sources WHERE location_key=?", (key,)
        ).fetchone()
        stamp = now_text()
        with self.conn:
            if existing:
                source_id = existing["id"]
            else:
                source_id = self.conn.execute(
                    """
                    INSERT INTO sources(
                        kind, location, location_key, title, note,
                        available, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (kind, display, key, title, source_note.strip(), stamp, stamp),
                ).lastrowid
            self.conn.execute(
                """
                INSERT INTO group_links(
                    root_id, group_name, source_id, locator, comment, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(root_id, group_name, source_id) DO UPDATE SET
                    locator=excluded.locator,
                    comment=excluded.comment,
                    updated_at=excluded.updated_at
                """,
                (root_id, group_name, source_id, locator.strip(), comment.strip(), stamp, stamp),
            )
        link_id = self.conn.execute(
            """
            SELECT id FROM group_links
            WHERE root_id=? AND group_name=? AND source_id=?
            """,
            (root_id, group_name, source_id),
        ).fetchone()[0]
        return source_id, link_id

    def get_link(self, link_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM links WHERE id=?", (link_id,)).fetchone()

    def get_link_between(self, note_id: int, source_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM links WHERE note_id=? AND source_id=?", (note_id, source_id)
        ).fetchone()

    def get_group_link(self, link_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM group_links WHERE id=?", (link_id,)
        ).fetchone()

    def get_group_link_between(
        self, root_id: int, group_name: str, source_id: int
    ) -> sqlite3.Row | None:
        return self.conn.execute(
            """
            SELECT * FROM group_links
            WHERE root_id=? AND group_name=? AND source_id=?
            """,
            (root_id, group_name, source_id),
        ).fetchone()

    def delete_link(self, link_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM links WHERE id=?", (link_id,))

    def delete_group_link(self, link_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM group_links WHERE id=?", (link_id,))

    def count_links_for_source(self, source_id: int) -> int:
        note_count = self.conn.execute(
            "SELECT COUNT(*) FROM links WHERE source_id=?", (source_id,)
        ).fetchone()[0]
        group_count = self.conn.execute(
            "SELECT COUNT(*) FROM group_links WHERE source_id=?", (source_id,)
        ).fetchone()[0]
        return note_count + group_count

    def delete_source(self, source_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM sources WHERE id=?", (source_id,))

    def links_for_note(self, note_id: int) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                """
                SELECT l.id AS link_id, l.locator, l.comment,
                       s.id AS source_id, s.kind, s.location, s.title,
                       s.note AS source_note, s.available
                FROM links l JOIN sources s ON s.id=l.source_id
                WHERE l.note_id=? ORDER BY s.title COLLATE NOCASE
                """,
                (note_id,),
            )
        )

    def links_for_source(self, source_id: int) -> list[dict]:
        rows = self.conn.execute(
                """
                SELECT l.id AS link_id, l.locator, l.comment,
                       n.id AS note_id, n.path, n.title AS default_title,
                       n.custom_title, n.available
                FROM links l JOIN notes n ON n.id=l.note_id
                WHERE l.source_id=?
                ORDER BY COALESCE(NULLIF(n.custom_title, ''), n.title) COLLATE NOCASE
                """,
                (source_id,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["title"] = item["custom_title"] or item["default_title"]
            result.append(item)
        return result

    def links_for_group(self, root_id: int, group_name: str) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                """
                SELECT gl.id AS link_id, gl.locator, gl.comment,
                       s.id AS source_id, s.kind, s.location, s.title,
                       s.note AS source_note, s.available
                FROM group_links gl JOIN sources s ON s.id=gl.source_id
                WHERE gl.root_id=? AND gl.group_name=?
                ORDER BY s.title COLLATE NOCASE
                """,
                (root_id, group_name),
            )
        )

    def group_links_for_source(self, source_id: int) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                """
                SELECT gl.id AS link_id, gl.locator, gl.comment,
                       gl.root_id, gl.group_name, r.path AS root_path,
                       COUNT(n.id) AS note_count
                FROM group_links gl
                JOIN roots r ON r.id=gl.root_id AND r.enabled=1
                LEFT JOIN notes n
                  ON n.root_id=gl.root_id AND n.group_name=gl.group_name
                WHERE gl.source_id=?
                GROUP BY gl.id, gl.locator, gl.comment,
                         gl.root_id, gl.group_name, r.path
                ORDER BY r.path, gl.group_name
                """,
                (source_id,),
            )
        )

    def bounded_graph(self, note_ids: list[int], limit: int = 150) -> dict:
        notes: list[dict] = []
        sources: dict[int, dict] = {}
        links: list[dict] = []
        truncated = False
        for index, note_id in enumerate(note_ids):
            note = self.get_note(note_id)
            if not note:
                continue
            note_links = self.links_for_note(note_id)
            if not note_links:
                continue
            if len(notes) + len(sources) >= limit:
                truncated = True
                break
            notes.append(dict(note))
            for row in note_links:
                new_source = row["source_id"] not in sources
                if new_source and len(notes) + len(sources) >= limit:
                    truncated = True
                    continue
                sources.setdefault(
                    row["source_id"],
                    {
                        "id": row["source_id"],
                        "kind": row["kind"],
                        "location": row["location"],
                        "title": row["title"],
                        "note": row["source_note"],
                        "available": row["available"],
                    },
                )
                links.append(
                    {
                        "id": row["link_id"],
                        "note_id": note_id,
                        "source_id": row["source_id"],
                        "locator": row["locator"],
                        "comment": row["comment"],
                    }
                )
            if index < len(note_ids) - 1 and len(notes) + len(sources) >= limit:
                truncated = True
        return {
            "notes": notes,
            "sources": list(sources.values()),
            "links": links,
            "truncated": truncated,
        }

    def counts(self) -> dict[str, int]:
        return {
            table: self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "notes",
                "sources",
                "links",
                "group_links",
                "collections",
                "collection_notes",
            )
        }
