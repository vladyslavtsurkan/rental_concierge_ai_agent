"""Generic repository: the basic queries every table needs, written once.

A repository hides SQLAlchemy from the rest of the code and never commits: the Unit of Work owns
the transaction. Subclasses add only queries that are specific to one table.

Inputs are dicts. Filters use Django-style keys, `<column>` or `<column>__<lookup>`:
`{"id__in": [1, 2], "name__icontains": "loft", "last_checked_at__isnull": True}`.
Only real columns and the lookups in `BaseRepository.LOOKUPS` are accepted; anything else raises
`ValueError`. Values are always bound parameters; text lookups escape `%` and `_`. There is no
relationship traversal: write a query in the subclass for joins. A subclass may extend `LOOKUPS`.
Never pass a dict built by an LLM straight in: a tool defines its own typed inputs and maps them
to a filter dict, so the model cannot filter on columns the tool does not expose.
"""

import itertools
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar

from sqlalchemy import Column, ColumnElement, String, func, or_, select
from sqlalchemy import delete as delete_statement
from sqlalchemy import insert as insert_statement
from sqlalchemy import update as update_statement
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from concierge.db.models.base import Base

_AUTO_TIMESTAMPS = {"created_at", "updated_at"}

type Lookup = Callable[[Column[Any], Any], ColumnElement[bool]]


def _sequence(value: Any, lookup: str) -> Sequence[Any]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence | set | frozenset):
        raise ValueError(f"{lookup!r} needs a list, tuple or set, got {type(value).__name__}")
    return list(value)


def _text(column: Column[Any], value: Any, lookup: str) -> str:
    if not isinstance(column.type, String):
        raise ValueError(f"{lookup!r} works only on text columns; {column.name!r} is not text")
    if not isinstance(value, str):
        raise ValueError(f"{lookup!r} needs a string, got {type(value).__name__}")
    return value


def _range(column: Column[Any], value: Any) -> ColumnElement[bool]:
    bounds = _sequence(value, "range")
    if len(bounds) != 2:
        raise ValueError("'range' needs exactly two values: (low, high), both included")
    return column.between(bounds[0], bounds[1])


def _isnull(column: Column[Any], value: Any) -> ColumnElement[bool]:
    if not isinstance(value, bool):
        raise ValueError("'isnull' needs True or False")
    return column.is_(None) if value else column.is_not(None)


class BaseRepository[ModelT: Base]:
    model: type[ModelT]

    # A subclass extends this with a copy, never in place (that would change every repository):
    # LOOKUPS = {**BaseRepository.LOOKUPS, "near": ...}
    LOOKUPS: ClassVar[dict[str, Lookup]] = {
        "exact": lambda c, v: c == v,  # `== None` becomes IS NULL
        "ne": lambda c, v: c != v,
        "lt": lambda c, v: c < v,
        "lte": lambda c, v: c <= v,
        "gt": lambda c, v: c > v,
        "gte": lambda c, v: c >= v,
        "in": lambda c, v: c.in_(_sequence(v, "in")),
        "not_in": lambda c, v: c.not_in(_sequence(v, "not_in")),
        "range": _range,
        "isnull": _isnull,
        "contains": lambda c, v: c.contains(_text(c, v, "contains"), autoescape=True),
        "icontains": lambda c, v: c.icontains(_text(c, v, "icontains"), autoescape=True),
        "startswith": lambda c, v: c.startswith(_text(c, v, "startswith"), autoescape=True),
        "istartswith": lambda c, v: c.istartswith(_text(c, v, "istartswith"), autoescape=True),
        "endswith": lambda c, v: c.endswith(_text(c, v, "endswith"), autoescape=True),
        "iendswith": lambda c, v: c.iendswith(_text(c, v, "iendswith"), autoescape=True),
    }

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @classmethod
    def build_where(cls, filters: Mapping[str, Any]) -> list[ColumnElement[bool]]:
        """Turn a filter dict into `WHERE` conditions; the caller joins them with AND."""
        columns = cls.model.__table__.columns
        conditions = []
        for key, value in filters.items():
            name, _, lookup = key.partition("__")
            lookup = lookup or "exact"
            if name not in columns:
                raise ValueError(
                    f"{cls.model.__tablename__} has no column {name!r} (filter {key!r})"
                )
            if lookup not in cls.LOOKUPS:
                raise ValueError(
                    f"unknown lookup {lookup!r} in {key!r}; known: {', '.join(cls.LOOKUPS)}"
                )
            conditions.append(cls.LOOKUPS[lookup](columns[name], value))
        return conditions

    @property
    def table_name(self) -> str:
        return self.model.__tablename__

    def _pk_clause(self, pk: Any) -> list[ColumnElement[bool]]:
        """`WHERE` conditions for a primary key. A composite key is a tuple in key-column order."""
        columns = list(self.model.__table__.primary_key.columns)
        values = pk if isinstance(pk, tuple) else (pk,)
        if len(values) != len(columns):
            raise ValueError(
                f"{self.table_name} has a key of {len(columns)} column(s) "
                f"({', '.join(c.name for c in columns)}); got {len(values)} value(s)"
            )
        return [column == value for column, value in zip(columns, values, strict=True)]

    async def get(self, pk: Any) -> ModelT | None:
        """One row by primary key. For a composite key pass a tuple in key-column order."""
        stmt = select(self.model).where(*self._pk_clause(pk))
        return (await self.session.scalars(stmt)).one_or_none()

    async def get_all(
        self, filters: Mapping[str, Any] | None = None, *, limit: int, offset: int = 0
    ) -> Sequence[ModelT]:
        """
        Rows matching `filters`, e.g. `{"id__in": [...], "name__icontains": "x"}`.
        """
        if limit < 1:
            raise ValueError("limit must be at least 1")
        pk_columns = list(self.model.__table__.primary_key.columns)
        stmt = (
            select(self.model)
            .where(*self.build_where(filters or {}))
            .order_by(*pk_columns)  # stable order, so offset paging does not skip or repeat rows
            .limit(limit)
            .offset(offset)
        )
        return (await self.session.scalars(stmt)).all()

    async def create(self, values: Mapping[str, Any]) -> ModelT:
        """INSERT ... RETURNING: the row comes back with its server defaults (uuid, timestamps)."""
        self._check_columns(values)
        stmt = insert_statement(self.model).values(dict(values)).returning(self.model)
        return (await self.session.scalars(stmt)).one()

    async def update(self, pk: Any, values: Mapping[str, Any]) -> ModelT | None:
        """UPDATE ... RETURNING by primary key; `None` if there is no such row."""
        self._check_columns(values)
        if not values:
            return await self.get(pk)
        stmt = (
            update_statement(self.model)
            .where(*self._pk_clause(pk))
            .values(dict(values))
            .returning(self.model)
        )
        return (await self.session.scalars(stmt)).one_or_none()

    async def delete(self, pk: Any) -> bool:
        """DELETE by primary key; `True` if a row was deleted."""
        key_column = next(iter(self.model.__table__.primary_key.columns))
        stmt = delete_statement(self.model).where(*self._pk_clause(pk)).returning(key_column)
        return (await self.session.execute(stmt)).first() is not None

    def _check_columns(self, values: Mapping[str, Any]) -> None:
        for name in values:
            if name not in self.model.__table__.columns:
                raise ValueError(f"{self.table_name} has no column {name!r}")

    async def upsert(
        self,
        values: Mapping[str, Any],
        *,
        conflict_columns: Sequence[str] | None = None,
    ) -> ModelT:
        """Insert one row, or update the existing one with the same key; returns the row.

        Same rules as `upsert_many`: only the columns you send are compared and updated, and an
        unchanged row is not rewritten. Postgres returns nothing from `RETURNING` when the
        `WHERE ... IS DISTINCT FROM` guard skips the update, so the row is then read with a
        SELECT. That SELECT cannot miss: ON CONFLICT locks the conflicting row until commit.
        """
        stmt, conflict = self._upsert_statement(
            pg_insert(self.model), set(values), conflict_columns
        )
        stmt = stmt.values(dict(values)).returning(self.model)

        # populate_existing: an object already loaded in this session gets the new values
        row = (
            await self.session.scalars(stmt, execution_options={"populate_existing": True})
        ).one_or_none()

        if row is not None:
            return row
        unchanged = select(self.model).where(*self.build_where({c: values[c] for c in conflict}))

        return (await self.session.scalars(unchanged)).one()

    async def upsert_many(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        conflict_columns: Sequence[str] | None = None,
        chunk_size: int = 5000,
    ) -> None:
        """INSERT ... ON CONFLICT DO UPDATE, only where a value really changed.

        Core `executemany`, not ORM objects: the ORM tracks every object, which is far too slow
        and memory-hungry for ~700k calendar rows. All rows must have the same keys.
        Only the columns you send are compared and updated. A column you leave out (an `id`
        with a server default, say) is never touched: otherwise its freshly generated default
        would differ from the stored value and every row would be rewritten, keys included.
        The `WHERE ... IS DISTINCT FROM` part means a re-run rewrites nothing (no dead tuples).
        `conflict_columns` defaults to the primary key.
        """
        if not rows:
            return
        stmt, _ = self._upsert_statement(
            pg_insert(self.model.__table__), set(rows[0]), conflict_columns
        )
        await self._execute_in_chunks(stmt, rows, chunk_size)

    async def insert_missing(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        conflict_columns: Sequence[str] | None = None,
        chunk_size: int = 5000,
    ) -> None:
        """INSERT ... ON CONFLICT DO NOTHING: rows whose key exists are left exactly as they are.

        For append-only data where the first version wins. Same checks and chunking as
        `upsert_many`.
        """
        if not rows:
            return
        conflict = self._conflict_columns(set(rows[0]), conflict_columns)
        stmt = pg_insert(self.model.__table__).on_conflict_do_nothing(index_elements=conflict)
        await self._execute_in_chunks(stmt, rows, chunk_size)

    async def _execute_in_chunks(
        self, stmt: Any, rows: Sequence[Mapping[str, Any]], chunk_size: int
    ) -> None:
        for chunk in itertools.batched(rows, chunk_size):
            if any(row.keys() != rows[0].keys() for row in chunk):
                raise ValueError("all rows passed to a bulk write must have the same keys")
            await self.session.execute(stmt, [dict(row) for row in chunk])

    def _conflict_columns(
        self, sent: set[str], conflict_columns: Sequence[str] | None
    ) -> list[str]:
        """The key of a write, after checking the sent columns exist and include the key."""
        table = self.model.__table__
        if unknown := sent - set(table.columns.keys()):
            raise ValueError(f"{self.table_name} has no columns {sorted(unknown)}")

        conflict = list(conflict_columns or (c.name for c in table.primary_key.columns))
        if missing := [name for name in conflict if name not in sent]:
            # without the key the INSERT can never conflict: every call would add a new row
            raise ValueError(f"upsert on {self.table_name} needs the key column(s) {missing}")

        return conflict

    def _upsert_statement(
        self, stmt: Any, sent: set[str], conflict_columns: Sequence[str] | None
    ) -> tuple[Any, list[str]]:
        """Add ON CONFLICT ... DO UPDATE ... WHERE <a sent value changed> to an INSERT."""
        table = self.model.__table__
        conflict = self._conflict_columns(sent, conflict_columns)

        skipped = {*conflict, *_AUTO_TIMESTAMPS}  # keys never change; timestamps are not "data"
        compared = [c.name for c in table.columns if c.name in sent and c.name not in skipped]
        if not compared:
            return stmt.on_conflict_do_nothing(index_elements=conflict), conflict

        set_: dict[str, Any] = {name: stmt.excluded[name] for name in compared}
        if "updated_at" in table.columns:
            set_["updated_at"] = func.now()  # `onupdate` does not run for ON CONFLICT

        stmt = stmt.on_conflict_do_update(
            index_elements=conflict,
            set_=set_,
            where=or_(*(table.c[n].is_distinct_from(stmt.excluded[n]) for n in compared)),
        )

        return stmt, conflict
