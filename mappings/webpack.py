"""Read a webpack build's class-name modules straight from its JS, without running Steam.

Webpack compiles each CSS module to a JS module that exports a plain object:
    9:(e=>{e.exports={Ctn:"_3NIqIo6tGlpqtfGjHpyLie",Title:"_2sKfPS8ycNkqUnrTtGCEyR"}})
and larger string tables as JSON.parse(`{...}`). This collects every such object whose values are all strings,
with the same filters @decky/ui's classModuleMap applies, so the result matches CSS Loader's "Save Mappings" dump.
It also finds modules in chunks a running client never loaded, which a dump misses.
"""
from __future__ import annotations
import json
import os
import re

MODULE_START = re.compile(
    r"(\d+):\(?\s*(?:function\s*\(\s*([\w$]+)\s*\)|\(?\s*([\w$]+)\s*\)?\s*=>)\s*\{\s*(?:\2|\3)\.exports\s*=\s*"
)
IDENT = re.compile(r"[A-Za-z_$][\w$]*")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


class NotPlain(Exception):
    """The object is not a plain {key: "string"} literal."""


def read_string(text: str, i: int) -> tuple[str, int]:
    """Read the JS string literal starting at text[i] (', " or a template without ${}). Returns (value, end)."""
    quote = text[i]
    out = []
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == quote:
            return "".join(out), j + 1
        if quote == "`" and text.startswith("${", j):
            raise NotPlain("template with substitutions")
        if c == "\\":
            n = text[j + 1]
            if n in SIMPLE_ESCAPES and not (n == "0" and text[j + 2:j + 3].isdigit()):
                out.append(SIMPLE_ESCAPES[n])
                j += 2
            elif n == "x":
                out.append(chr(int(text[j + 2:j + 4], 16)))
                j += 4
            elif n == "u" and text[j + 2] == "{":
                end = text.index("}", j)
                out.append(chr(int(text[j + 3:end], 16)))
                j = end + 1
            elif n == "u":
                out.append(chr(int(text[j + 2:j + 6], 16)))
                j += 6
            elif n == "\n":
                j += 2  # line continuation
            else:
                out.append(n)
                j += 2
            continue
        out.append(c)
        j += 1
    raise NotPlain("unterminated string")


def _skip_space(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def read_object(text: str, i: int) -> tuple[dict[str, str], int]:
    """Read a {key: "string", ...} literal starting at text[i] == "{". Raises NotPlain for anything else."""
    out: dict[str, str] = {}
    i = _skip_space(text, i + 1)
    while True:
        if text[i] == "}":
            return out, i + 1
        if text[i] in "\"'`":
            key, i = read_string(text, i)
        else:
            m = IDENT.match(text, i) or NUMBER.match(text, i)
            if not m:
                raise NotPlain(f"unexpected key at {i}")
            key, i = m.group(0), m.end()
        i = _skip_space(text, i)
        if text[i] != ":":
            raise NotPlain("shorthand or method")
        i = _skip_space(text, i + 1)
        if text[i] not in "\"'`":
            raise NotPlain("non-string value")
        out[key], i = read_string(text, i)
        i = _skip_space(text, i)
        if text[i] == ",":
            i = _skip_space(text, i + 1)
        elif text[i] != "}":
            raise NotPlain("expected , or }")


def _exported_object(text: str, i: int) -> dict | None:
    try:
        if text[i] == "{":
            return read_object(text, i)[0]
        if text.startswith("JSON.parse(", i):
            raw, _ = read_string(text, _skip_space(text, i + len("JSON.parse(")))
            value = json.loads(raw)
            return value if isinstance(value, dict) else None
    except (NotPlain, ValueError, IndexError):
        return None
    return None


def _keep(module: dict) -> bool:
    """@decky/ui's classModuleMap filter: a non-empty object of strings, minus a few known non-class modules."""
    if not module or not all(isinstance(v, str) for v in module.values()):
        return False
    if len(module) == 1 and "version" in module:
        return False
    if len(module) > 1000 and "AboutSettings" in module:
        return False
    return True


def js_files(steamui: str) -> list[str]:
    return sorted(os.path.join(steamui, n) for n in os.listdir(steamui) if n.endswith(".js"))


def class_modules(steamui: str) -> dict[str, dict[str, str]]:
    """module id -> {readable key: class} for every class-name module in a webpack build's steamui folder."""
    found: dict[str, dict[str, str]] = {}
    for path in js_files(steamui):
        with open(path, encoding="utf-8", errors="replace") as fp:
            text = fp.read()
        if ".exports" not in text:
            continue
        for m in MODULE_START.finditer(text):
            module = _exported_object(text, m.end())
            if module is not None and _keep(module) and m.group(1) not in found:
                found[m.group(1)] = module
    return found
