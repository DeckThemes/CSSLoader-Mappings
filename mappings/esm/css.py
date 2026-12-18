"""Parse Steam's CSS into per-class signatures that compare equal across the webpack and module builds.

The webpack build (stable) and the module build (beta from November 2026) compile the same CSS source with
different minifiers. The new one reorders declarations, rewrites colors (rgba(87, 161, 28, 0.8) -> #57a11ccc),
drops units on zeros and swaps physical properties for logical ones (right -> inset-inline-end). A signature
undoes those differences, so the same rule gets the same signature in both builds.
"""
from __future__ import annotations
import collections
import os
import re

CLASS = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")
KEYFRAMES = re.compile(r"^@(?:-[a-z]+-)?keyframes\s+(\S+)")

LOGICAL = {
    "inset-inline-start": "left", "inset-inline-end": "right",
    "inset-block-start": "top", "inset-block-end": "bottom",
    "margin-inline-start": "margin-left", "margin-inline-end": "margin-right",
    "margin-block-start": "margin-top", "margin-block-end": "margin-bottom",
    "padding-inline-start": "padding-left", "padding-inline-end": "padding-right",
    "padding-block-start": "padding-top", "padding-block-end": "padding-bottom",
    "border-inline-start": "border-left", "border-inline-end": "border-right",
    "border-start-start-radius": "border-top-left-radius", "border-start-end-radius": "border-top-right-radius",
    "border-end-start-radius": "border-bottom-left-radius", "border-end-end-radius": "border-bottom-right-radius",
    "grid-gap": "gap", "grid-row-gap": "row-gap", "grid-column-gap": "column-gap",
}
NAMED_COLORS = {"white": "#ffffffff", "black": "#000000ff", "transparent": "#00000000", "red": "#ff0000ff"}


# ---------- parsing ----------

def _skip_string(text: str, i: int) -> int:
    quote, j = text[i], i + 1
    while j < len(text) and text[j] != quote:
        j += 2 if text[j] == "\\" else 1
    return j + 1


def _block_end(text: str, open_brace: int) -> int:
    """Index just past the brace that closes text[open_brace] == '{'."""
    depth, j = 1, open_brace + 1
    while j < len(text) and depth:
        c = text[j]
        if c == "\\":                                   # an escaped character (.KeyTheme_\{) is not syntax
            j += 2
            continue
        if c in "\"'":
            j = _skip_string(text, j)
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        j += 1
    return j


def parse(text: str):
    """Yield ("rule", context, selector, body) and ("keyframes", context, name, body) in source order.

    context is the enclosing @media/@supports/@container preludes joined by spaces.
    """
    stack: list[str] = []
    i = start = 0
    while i < len(text):
        c = text[i]
        if c == "\\":                                   # an escaped character (.KeyTheme_\{) is not syntax
            i += 2
            continue
        if c in "\"'":
            i = _skip_string(text, i)
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = start = len(text) if end < 0 else end + 2
            continue
        if c == ";" and text[start:i].lstrip().startswith("@"):  # @import, @charset, @layer a,b;
            i = start = i + 1
            continue
        if c == "{":
            prelude = text[start:i].strip()
            keyframes = KEYFRAMES.match(prelude)
            if prelude.startswith("@") and not keyframes and not prelude.startswith("@font-face") and not prelude.startswith("@property"):
                stack.append(prelude)
                i = start = i + 1
                continue
            end = _block_end(text, i)
            body = text[i + 1 : end - 1]
            if keyframes:
                yield "keyframes", " ".join(stack), keyframes.group(1), body
            elif not prelude.startswith("@"):
                yield "rule", " ".join(stack), prelude, body
            i = start = end
            continue
        if c == "}":
            if stack:
                stack.pop()
            i = start = i + 1
            continue
        i += 1


# ---------- normalization ----------

def _hex(r, g, b, a=1.0) -> str:
    return "#%02x%02x%02x%02x" % (round(float(r)), round(float(g)), round(float(b)), round(float(a) * 255))


def _alpha(raw: str | None) -> float:
    if not raw:
        return 1.0
    return float(raw[:-1]) / 100 if raw.endswith("%") else float(raw)


def normalize_value(value: str) -> str:
    v = value.strip().lower().replace("!important", "!i")
    v = re.sub(r"\s*([,/()])\s*", r"\1", v)
    v = re.sub(r"\s+", " ", v)
    v = re.sub(
        r"rgba?\(([\d.]+)[ ,]([\d.]+)[ ,]([\d.]+)(?:[ ,/]([\d.]+%?))?\)",
        lambda m: _hex(m[1], m[2], m[3], _alpha(m[4])),
        v,
    )
    v = re.sub(r"#([0-9a-f])([0-9a-f])([0-9a-f])([0-9a-f])?\b", lambda m: "#" + "".join(c * 2 for c in m.groups(default="f")), v)
    v = re.sub(r"#([0-9a-f]{6})\b(?![0-9a-f])", r"#\1ff", v)
    v = re.sub(r"\b(white|black|transparent|red)\b", lambda m: NAMED_COLORS[m[1]], v)
    v = re.sub(r"(?<![\w.])0(?:px|em|rem|%|s|ms|deg|vh|vw)\b", "0", v)
    v = re.sub(r"(?<![\w.])(\d+)ms\b", lambda m: f"{int(m[1]) / 1000:g}s" if int(m[1]) % 100 == 0 else m[0], v)
    v = re.sub(r"(?<![\w.])0\.(\d)", r".\1", v)
    v = re.sub(r"(\d)\.0+\b", r"\1", v)
    return v


def declarations(body: str) -> list[tuple[str, str]]:
    out = []
    for decl in body.split(";"):
        if ":" not in decl:
            continue
        prop, value = decl.split(":", 1)
        prop = prop.strip().lower()
        prop = LOGICAL.get(prop, prop)
        if not prop or prop.startswith("-webkit-") or prop.startswith("-moz-") or prop.startswith("-ms-"):
            continue
        out.append((prop, normalize_value(value)))
    return out


def selector_shape(part: str, own_class: str) -> str:
    """The selector with own_class as & and every other class as *, so renamed neighbours don't matter."""
    # replace class names before lowercasing: class names are case-sensitive, the rest of a selector isn't
    shape = CLASS.sub(lambda m: ".&" if m.group(1) == own_class else ".*", part.strip()).lower()
    shape = re.sub(r"::(before|after|placeholder|selection|first-line|first-letter)", r":\1", shape)
    shape = re.sub(r"\s*([>+~])\s*", r"\1", shape)
    return re.sub(r"\s+", " ", shape)


def context_key(context: str) -> str:
    """Media queries get rewritten too ((max-width: 800px) -> (width<=800px)); keep only the numbers."""
    return re.sub(r"[^0-9]", "", context) if context else ""


def split_selector_list(selector: str) -> list[str]:
    parts, depth, current = [], 0, []
    for c in selector:
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(c)
    parts.append("".join(current))
    return parts


# ---------- per-build index ----------

class StyleIndex:
    """Every class and keyframes name in one build, with signatures and source order."""

    def __init__(self):
        self.strict: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.loose: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.order: dict[str, list[str]] = collections.defaultdict(list)
        self.file_of: dict[str, str] = {}
        self.keyframes: dict[str, tuple] = {}
        self.keyframes_order: dict[str, list[str]] = collections.defaultdict(list)
        self.keyframes_file: dict[str, str] = {}

    @classmethod
    def from_files(cls, paths: list[str]) -> "StyleIndex":
        index = cls()
        for path in paths:
            with open(path, encoding="utf-8", errors="replace") as fp:
                index.add(os.path.basename(path), fp.read())
        return index

    def add(self, file_name: str, text: str):
        for kind, context, head, body in parse(text):
            if kind == "keyframes":
                steps = tuple(sorted((step.strip(), tuple(sorted(declarations(inner)))) for step, inner in _keyframe_steps(body)))
                if head not in self.keyframes:
                    self.keyframes[head] = steps
                    self.keyframes_file[head] = file_name
                    self.keyframes_order[file_name].append(head)
                continue
            ctx = context_key(context)
            decls = declarations(body)
            strict_body = tuple(sorted(decls))
            loose_body = frozenset(p for p, _ in decls)
            for part in split_selector_list(head):
                for name in dict.fromkeys(CLASS.findall(part)):
                    shape = selector_shape(part, name)
                    self.strict[name][(ctx, shape, strict_body)] += 1
                    self.loose[name][(ctx, shape, loose_body)] += 1
                    if name not in self.file_of:
                        self.file_of[name] = file_name
                        self.order[file_name].append(name)

    def classes(self) -> set[str]:
        return set(self.strict)


def _keyframe_steps(body: str):
    i = start = 0
    while i < len(body):
        if body[i] == "{":
            end = _block_end(body, i)
            yield body[start:i], body[i + 1 : end - 1]
            i = start = end
            continue
        i += 1


def webpack_css_files(steamui: str) -> list[str]:
    """Every stylesheet in a webpack-build snapshot (css/*.css)."""
    css_dir = os.path.join(steamui, "css")
    return sorted(os.path.join(css_dir, n) for n in os.listdir(css_dir) if n.endswith(".css"))


def module_css_files(steamui: str) -> list[str]:
    """The stylesheets a module build references from index.html and its JS chunks.

    Steam doesn't delete the old webpack files when it updates, so the folder can hold both builds' CSS.
    """
    referenced = set()
    pattern = re.compile(r"css/([\w~.-]+\.css)")
    for name in os.listdir(steamui):
        if name == "index.html" or (name.endswith(".js") and (name.startswith("chunk~") or name == "library.js")):
            with open(os.path.join(steamui, name), encoding="utf-8", errors="replace") as fp:
                referenced.update(pattern.findall(fp.read()))
    css_dir = os.path.join(steamui, "css")
    return sorted(os.path.join(css_dir, n) for n in referenced if os.path.exists(os.path.join(css_dir, n)))


def read_clstamp(steamui: str) -> str | None:
    with open(os.path.join(steamui, "index.html"), encoding="utf-8", errors="replace") as fp:
        found = re.search(r"CLSTAMP\s*=\s*[\"'](\d+)[\"']", fp.read())
    return found.group(1) if found else None
