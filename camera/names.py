"""Russian to Latin spelling for interchange names, independent of OS locale."""
import re
import unicodedata

_letters = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
_values = "a b v g d e yo zh z i y k l m n o p r s t u f kh ts ch sh shch - y - e yu ya".split()
_table = {}
for letter, value in zip(_letters, _values):
    value = "" if value == "-" else value
    _table[ord(letter)] = value
    _table[ord(letter.upper())] = value.capitalize()


def latin(name):
    result = unicodedata.normalize("NFC", name).translate(_table)
    result = re.sub(r"[\u0400-\u052f]", "_", result)
    return result if result.strip() else "Item"


def slug(name):
    return re.sub("[^A-Za-z0-9_]+", "_", latin(name)).strip("_")[:48] or "Scene"


def unique(base, used):
    candidate = base
    i = 1
    while candidate.casefold() in used:
        i += 1
        candidate = f"{base}_{i}"
    used.add(candidate.casefold())
    return candidate


def labels(data):
    for group in ("cameras", "shots"):
        used = set()
        for item in data[group]:
            item["name"] = unique(latin(item["name"]), used)
