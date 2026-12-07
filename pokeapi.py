import re
from functools import lru_cache

import requests


class AppError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def normalize_query(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str):
        raise AppError("Вкажіть назву або номер Pokémon.", 400)
    value = value.strip().lower()
    if not value:
        raise AppError("Введіть назву або номер Pokémon.", 400)
    if re.fullmatch(r"[0-9]{1,9}", value) and int(value) > 0:
        return str(int(value))
    if re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", value) and len(value) <= 100:
        return value
    raise AppError("Використайте англійську назву (наприклад, mr-mime) або цілий додатний номер.", 400)


def find_pokemon(query):
    return _fetch_pokemon(normalize_query(query))


@lru_cache(maxsize=128)
def _fetch_pokemon(key):
    try:
        response = requests.get(f"https://pokeapi.co/api/v2/pokemon/{key}/", timeout=(3, 6))
        if response.status_code == 404:
            raise AppError("Такого Pokémon у PokéAPI не знайдено.", 404)
        response.raise_for_status()
        data = response.json()
        sprites = data["sprites"]
        artwork = sprites.get("other", {}).get("official-artwork", {}).get("front_default")
        return {
            "external_id": data["id"],
            "name": data["name"],
            "height_dm": data["height"],
            "weight_hg": data["weight"],
            "types": [entry["type"]["name"] for entry in data["types"]],
            "artwork_url": artwork or sprites.get("front_default"),
        }
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise AppError("PokéAPI тимчасово недоступний. Спробуйте пошук пізніше.", 503) from exc

