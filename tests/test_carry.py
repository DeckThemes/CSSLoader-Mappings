import os
import tempfile
import unittest

from mappings import carry
from mappings.builds import Build, Module

A, B = "_1AAAAAAAAAAAAAAAAAAAAA", "_1BBBBBBBBBBBBBBBBBBBBB"


def steamui(root, name, index, css_name, css):
    folder = os.path.join(root, name)
    os.makedirs(os.path.join(folder, "css"))
    with open(os.path.join(folder, "index.html"), "w") as fp:
        fp.write(index)
    with open(os.path.join(folder, "css", css_name), "w") as fp:
        fp.write(css)
    return folder


class WebpackCarryTest(unittest.TestCase):
    def test_id_then_keys_then_other_branch_then_new(self):
        parent = Build("100", "stable", {
            "C1C1C1C1": Module("1", {"A": "a1", "B": "b1"}),
            "C2C2C2C2": Module("2", {"X": "x", "Y": "y", "Z": "z", "W": "w", "V": "v"}),
        })
        other = Build("90", "beta", {"C3C3C3C3": Module("9", {"Q": "q"})})
        found = {"1": {"A": "a2", "B": "b2"}, "7": {"X": "x", "Y": "y", "Z": "z", "W": "w", "V": "v"},
                 "9": {"Q": "q2"}, "8": {"New": "n"}}
        result = carry.carry_webpack(parent, other, found, "200", "stable", ["C1C1C1C1", "C2C2C2C2", "C3C3C3C3"])
        by_module = {m.id: c for c, m in result.modules.items()}
        self.assertEqual(by_module["1"], "C1C1C1C1")                       # same id
        self.assertEqual(by_module["7"], "C2C2C2C2")                       # moved: same keys
        self.assertEqual(by_module["9"], "C3C3C3C3")                       # other branch
        self.assertEqual(by_module["8"], carry.chain_id("200", "8", False))  # new
        self.assertEqual([c["chain"] for c in result.new_chains], [by_module["8"]])

    def test_unchanged_classes_break_ties_between_lookalike_modules(self):
        keys = {f"k{i}": f"_1Class{i}ParentParentParent" for i in range(5)}
        parent = Build("100", "stable", {"P1P1P1P1": Module("1", dict(keys))})
        lookalike = {k: v.replace("Parent", "Other0") for k, v in keys.items()}
        found = {"5": lookalike, "6": dict(keys)}
        result = carry.carry_webpack(parent, None, found, "200", "stable", ["P1P1P1P1"])
        self.assertEqual(result.modules["P1P1P1P1"].id, "6")


    def test_module_that_dropped_keys_keeps_its_chain(self):
        kept = {f"k{i}": f"_1Kept{i}ClassClassClass" for i in range(6)}
        dropped = {f"anim{i}": f"_1Anim{i}ClassClassClass" for i in range(8)}
        parent = Build("100", "stable", {"P1P1P1P1": Module("1", {"Break": "600px", **kept, **dropped})})
        found = {"5": {"Break": "600px", **kept}}                      # 7 of 15 keys: under MATCH_LIMIT
        result = carry.carry_webpack(parent, None, found, "200", "stable", ["P1P1P1P1"])
        self.assertEqual(result.modules["P1P1P1P1"].id, "5")
        self.assertEqual(result.new_chains, [])

    def test_kept_classes_needs_enough_class_names(self):
        parent = Build("100", "stable", {"P1P1P1P1": Module("1", {f"k{i}": f"_1C{i}" for i in range(20)})})
        found = {"5": {"Break": "600px", "k0": "_1C0", "k1": "_1C1"}}
        result = carry.carry_webpack(parent, None, found, "200", "stable", ["P1P1P1P1"])
        self.assertNotIn("P1P1P1P1", result.modules)

class TranslateTest(unittest.TestCase):
    TABLE = {"map": {A: "classmatch1-"}, "multi": {B: ["tied000001-", "tied000002-"]}, "keyframes": {A: "framematch1-"}}

    def test_translate(self):
        classes = {"Row": A, "Tie": B, "Same": "stillhere1-", "Gone": "_1ZZZZZZZZZZZZZZZZZZZZZ", "Gap": "16px"}
        out, counts = carry.translate_classes(classes, self.TABLE, present={"stillhere1-"})
        self.assertEqual(out, {"Row": "classmatch1-", "Tie": "tied000001-", "Same": "stillhere1-", "Gap": "16px"})
        self.assertEqual(counts, {"translated": 1, "kept": 2, "ties": 1, "dropped": 1})


class ModuleCarryTest(unittest.TestCase):
    def test_webpack_to_module_then_module_to_module(self):
        with tempfile.TemporaryDirectory() as root:
            old = steamui(root, "old", "<html>", "sp.css", f".{A}{{display:flex;color:red}}.{B}{{width:10px}}")
            module_index = '<script>globalThis.CLSTAMP="2";</script><script type="module" src="/library.js"></script><link href="/css/chunk~1.css">'
            new_css = ".aaaaaaaaaaa-{color:#f00;display:flex}.bbbbbbbbbbb-{width:10px}"
            new = steamui(root, "new", module_index, "chunk~1.css", new_css)
            newer = steamui(root, "newer", module_index.replace('"2"', '"3"'), "chunk~1.css", new_css + ".ccccccccccc-{top:0}")

            parent = Build("100", "stable", {"C1C1C1C1": Module("1", {"Row": A, "Box": B, "Gap": "16px"})})
            first = carry.carry_module(parent, old, new)
            self.assertEqual(first.modules["C1C1C1C1"].classes, {"Row": "aaaaaaaaaaa-", "Box": "bbbbbbbbbbb-", "Gap": "16px"})

            # between two module builds nothing is renamed; every class must survive
            beta = Build("150", "beta", first.modules, kind="module")
            second = carry.carry_module(beta, new, newer)
            self.assertEqual(second.modules["C1C1C1C1"].classes, first.modules["C1C1C1C1"].classes)


if __name__ == "__main__":
    unittest.main()
