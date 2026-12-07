import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app


SCHEMA = """
CREATE TABLE IF NOT EXISTS pokemon (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id INTEGER NOT NULL UNIQUE CHECK (external_id > 0),
    name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(name) BETWEEN 1 AND 100),
    height_dm INTEGER NOT NULL CHECK (height_dm >= 0),
    weight_hg INTEGER NOT NULL CHECK (weight_hg >= 0),
    types TEXT NOT NULL CHECK (json_valid(types) AND json_type(types) = 'array'
                               AND json_array_length(types) > 0),
    artwork_url TEXT,
    nickname TEXT NOT NULL DEFAULT '' CHECK (length(nickname) <= 60),
    notes TEXT NOT NULL DEFAULT '' CHECK (length(notes) <= 500),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def connect():
    connection = sqlite3.connect(current_app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    connection.create_function("casefold", 1, str.casefold, deterministic=True)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    Path(current_app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript(SCHEMA)


def record(row):
    if row is None:
        return None
    pokemon = dict(row)
    pokemon["types"] = json.loads(pokemon["types"])
    return pokemon


def list_pokemon(query="", pokemon_type=""):
    with connect() as db:
        rows = db.execute("""
            SELECT * FROM pokemon
            WHERE (instr(lower(name), lower(?)) > 0 OR instr(casefold(nickname), ?) > 0)
              AND (? = '' OR EXISTS (SELECT 1 FROM json_each(types) WHERE value = ?))
            ORDER BY external_id
        """, (query, query.casefold(), pokemon_type, pokemon_type))
        return [record(row) for row in rows]


def list_types():
    with connect() as db:
        return [row[0] for row in db.execute(
            "SELECT DISTINCT value FROM pokemon, json_each(types) ORDER BY value"
        )]


def get_pokemon(local_id):
    with connect() as db:
        return record(db.execute("SELECT * FROM pokemon WHERE id = ?", (local_id,)).fetchone())


def save_pokemon(pokemon, nickname="", notes=""):
    with connect() as db:
        return record(db.execute("""
            INSERT INTO pokemon (external_id, name, height_dm, weight_hg, types,
                                 artwork_url, nickname, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING RETURNING *
        """, (pokemon["external_id"], pokemon["name"], pokemon["height_dm"],
              pokemon["weight_hg"], json.dumps(pokemon["types"]), pokemon["artwork_url"],
              nickname, notes)).fetchone())


def update_pokemon(local_id, fields):
    with connect() as db:
        return record(db.execute("""
            UPDATE pokemon SET nickname = coalesce(?, nickname), notes = coalesce(?, notes)
            WHERE id = ? RETURNING *
        """, (fields.get("nickname"), fields.get("notes"), local_id)).fetchone())


def delete_pokemon(local_id):
    with connect() as db:
        return db.execute("DELETE FROM pokemon WHERE id = ?", (local_id,)).rowcount == 1

