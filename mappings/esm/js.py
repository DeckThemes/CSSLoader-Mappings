"""Read the class-name maps that survive in Steam's ES-module build.

The module build no longer exports `{ReadableName: "hash"}` objects. Each class hash is a module-level
constant (var eNe=`tJCpCo5r9dY-`), and the objects that survived bundling reference those constants by name
(var M={Field:eNe,Label:tNe}). Many objects were inlined away completely; only the ones still present can
be read here.
"""
from __future__ import annotations
import os
import re

HASH = r"[A-Za-z0-9_-]{11,12}-"
IDENT = r"[A-Za-z_$][\w$]*"
CONSTANT = re.compile(rf"(?:\bvar |\blet |\bconst |,)\s*({IDENT})=[`\"']({HASH})[`\"']")
OBJECT_START = re.compile(rf"(?:\bvar |\blet |\bconst |,)\s*({IDENT})=\{{")
KEY = re.compile(rf"^(?:({IDENT})|\"([^\"]*)\"|'([^']*)')$")
HASH_LITERAL = re.compile(rf"^[`\"']({HASH})[`\"']$")
TEMPLATE_PARTS = re.compile(rf"\$\{{({IDENT})\}}|({HASH})")

MIN_HASHED_PROPERTIES = 3
MIN_HASHED_SHARE = 0.6
MAX_OBJECT_LENGTH = 50_000


def is_module_build(steamui: str) -> bool:
    with open(os.path.join(steamui, "index.html"), encoding="utf-8", errors="replace") as fp:
        return 'type="module"' in fp.read()


def chunk_files(steamui: str) -> list[str]:
    return sorted(
        os.path.join(steamui, name)
        for name in os.listdir(steamui)
        if name.endswith(".js") and (name.startswith("chunk~") or name == "library.js")
    )


def _object_body(text: str, start: int) -> str | None:
    """Return the text between the braces of the object literal opening at text[start] == '{'."""
    depth, i, end = 0, start, min(len(text), start + MAX_OBJECT_LENGTH)
    while i < end:
        c = text[i]
        if c in "\"'`":
            j = i + 1
            while j < end and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i]
        i += 1
    return None


def _split_top_level(body: str) -> list[str]:
    parts, depth, current, i = [], 0, [], 0
    while i < len(body):
        c = body[i]
        if c in "\"'`":
            j = i + 1
            while j < len(body) and body[j] != c:
                j += 2 if body[j] == "\\" else 1
            current.append(body[i : j + 1])
            i = j + 1
            continue
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
        if c == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(c)
        i += 1
    if current:
        parts.append("".join(current))
    return parts


def _resolve(value: str, constants: dict[str, str]) -> str | None:
    value = value.strip()
    if value in constants:
        return constants[value]
    literal = HASH_LITERAL.match(value)
    if literal:
        return literal.group(1)
    if value.startswith("`") and value.endswith("`"):
        # composed classes: `${a} ${b}` or `${a} xyz-`; the first class is the element's own class
        classes = []
        for ident, raw in TEMPLATE_PARTS.findall(value[1:-1]):
            if ident:
                if ident not in constants:
                    return None
                classes.append(constants[ident])
            else:
                classes.append(raw)
        return classes[0] if classes else None
    return None


def class_maps_in_text(text: str) -> list[dict[str, str]]:
    constants = {name: value for name, value in CONSTANT.findall(text)}
    found = []
    for match in OBJECT_START.finditer(text):
        body = _object_body(text, match.end() - 1)
        if not body:
            continue
        entries, total = {}, 0
        for part in _split_top_level(body):
            if ":" not in part:
                continue
            raw_key, raw_value = part.split(":", 1)
            key = KEY.match(raw_key.strip())
            if not key:
                continue
            total += 1
            resolved = _resolve(raw_value, constants)
            if resolved:
                entries[next(g for g in key.groups() if g is not None)] = resolved
        if len(entries) >= MIN_HASHED_PROPERTIES and len(entries) >= total * MIN_HASHED_SHARE:
            found.append(entries)
    return found


def class_maps(steamui: str) -> list[dict[str, str]]:
    """Every surviving {ReadableName: class} object in the module build's JS."""
    maps = []
    for path in chunk_files(steamui):
        with open(path, encoding="utf-8", errors="replace") as fp:
            text = fp.read()
        if "-`" not in text and "-\"" not in text:
            continue
        maps.extend(class_maps_in_text(text))
    return maps


def class_constants_in_text(text: str) -> list[str]:
    return [value for _, value in CONSTANT.findall(text)]


def class_constants(steamui: str) -> dict[str, list[str]]:
    """file name -> the class names it declares as constants, in order. The bundler writes one constant per class
    the JS still uses, in the order the CSS module defined them: the order of the old build's keys."""
    found = {}
    for path in chunk_files(steamui):
        with open(path, encoding="utf-8", errors="replace") as fp:
            names = class_constants_in_text(fp.read())
        if names:
            found[os.path.basename(path)] = names
    return found


HASH_LITERAL_ANYWHERE = re.compile(rf"[`\"']({HASH})[`\"']")


def hash_literals(steamui: str) -> set[str]:
    """Every module-build class name the JS mentions, including ones inlined as bare strings with no object around
    them. A class kept from the parent build is still valid if it appears here or in the CSS."""
    found: set[str] = set()
    for path in chunk_files(steamui):
        with open(path, encoding="utf-8", errors="replace") as fp:
            found.update(HASH_LITERAL_ANYWHERE.findall(fp.read()))
    return found
