import os
import secrets
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

import database as db
from pokeapi import AppError, find_pokemon


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.getenv("POKEDEX_DATABASE") or str(Path(app.instance_path) / "pokedex.sqlite3"),
        SECRET_KEY=os.getenv("POKEDEX_SECRET") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=16_384,
    )
    app.config.update(config or {})
    with app.app_context():
        db.init_db()

    @app.context_processor
    def form_token():
        return {"csrf_token": lambda: session.setdefault("csrf", secrets.token_hex(24))}

    @app.before_request
    def check_form_token():
        if request.method == "POST" and not request.path.startswith("/api/"):
            token = session.get("csrf")
            submitted = request.form.get("csrf", "")
            if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
                raise AppError("Оновіть сторінку й надішліть форму ще раз.", 400)

    @app.errorhandler(AppError)
    @app.errorhandler(HTTPException)
    def handle_error(error):
        if isinstance(error, AppError):
            status, message = error.status, str(error)
        else:
            status, message = error.code, error.description
        if request.path.startswith("/api/"):
            return {"error": message, "status": status}, status
        return render_template("error.html", message=message, status=status), status

    @app.get("/")
    def index():
        query = request.args.get("q")
        if query is None:
            return render_template("index.html")
        try:
            pokemon = find_pokemon(query)
        except AppError as error:
            return render_template("index.html", query=query, error=str(error)), error.status
        return render_template("index.html", query=query, pokemon=pokemon)

    @app.get("/collection")
    def collection():
        query, pokemon_type = filters()
        return render_template("collection.html", pokemon_list=db.list_pokemon(query, pokemon_type),
                               types=db.list_types(), query=query, pokemon_type=pokemon_type)

    @app.post("/collection")
    def add_to_collection():
        create_record(request.form, external_key="query")
        flash("Pokémon додано до колекції.")
        return redirect(url_for("collection"), code=303)

    @app.route("/collection/<local_id>/edit", methods=["GET", "POST"])
    def edit(local_id):
        local_id = parse_id(local_id)
        pokemon = require_record(db.get_pokemon(local_id))
        if request.method == "POST":
            fields = edit_fields(request.form)
            require_record(db.update_pokemon(local_id, fields))
            flash("Зміни збережено.")
            return redirect(url_for("collection"), code=303)
        return render_template("edit.html", pokemon=pokemon)

    @app.post("/collection/<local_id>/delete")
    def remove(local_id):
        require_record(db.delete_pokemon(parse_id(local_id)))
        flash("Запис видалено з колекції.")
        return redirect(url_for("collection"), code=303)

    @app.get("/api/pokemon")
    def api_list():
        return {"items": db.list_pokemon(*filters())}

    @app.post("/api/pokemon")
    def api_create():
        data = json_body({"external_id", "nickname", "notes"})
        pokemon = create_record(data)
        return pokemon, 201, {"Location": url_for("api_detail", local_id=pokemon["id"])}

    @app.get("/api/pokemon/<local_id>")
    def api_detail(local_id):
        return require_record(db.get_pokemon(parse_id(local_id)))

    @app.patch("/api/pokemon/<local_id>")
    def api_update(local_id):
        local_id = parse_id(local_id)
        data = json_body({"nickname", "notes"})
        return require_record(db.update_pokemon(local_id, edit_fields(data)))

    @app.delete("/api/pokemon/<local_id>")
    def api_delete(local_id):
        require_record(db.delete_pokemon(parse_id(local_id)))
        return {"deleted": True}

    return app


def filters():
    query = request.args.get("q", "").strip()
    pokemon_type = request.args.get("type", "").strip().lower()
    if len(query) > 100 or len(pokemon_type) > 100:
        raise AppError("Параметр фільтра має містити до 100 символів.", 400)
    return query, pokemon_type


def parse_id(raw):
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
        raise AppError("Локальний ID має бути цілим додатним числом.", 400)
    local_id = int(raw)
    if not 0 < local_id <= 2**63 - 1:
        raise AppError("Локальний ID поза допустимим діапазоном.", 400)
    return local_id


def require_record(record):
    if not record:
        raise AppError("Запису в локальній колекції не знайдено.", 404)
    return record


def json_body(allowed):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload or payload.keys() - allowed:
        raise AppError("Надішліть JSON-об’єкт із підтримуваними полями.", 400)
    return payload


def edit_fields(data):
    fields = {}
    for key, limit in (("nickname", 60), ("notes", 500)):
        if key in data:
            value = data[key]
            if not isinstance(value, str) or len(value.strip()) > limit or "\x00" in value:
                raise AppError(f"Поле {key} має бути текстом до {limit} символів.", 400)
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise AppError(f"Поле {key} містить некоректний Unicode.", 400) from exc
            fields[key] = value.strip()
    return fields


def create_record(data, external_key="external_id"):
    fields = edit_fields(data)
    key = data.get(external_key)
    if external_key == "external_id" and (type(key) is not int or not 0 < key <= 999_999_999):
        raise AppError("Поле external_id має бути додатним цілим числом до 999999999.", 400)
    saved = db.save_pokemon(find_pokemon(key), **fields)
    if saved is None:
        raise AppError("Цей Pokémon уже є в колекції.", 409)
    return saved


if __name__ == "__main__":
    create_app().run()

