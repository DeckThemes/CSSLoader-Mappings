import unittest

from mappings.esm import css, matcher, report

# The same source compiled twice: webpack-style names in the old build, module-build names in the new one, with
# the new minifier's habits (reordered declarations, hex colors, logical properties).
OLD = (
    "._1AAAAAAAAAAAAAAAAAAAAA{display:flex;color:rgba(255, 0, 0, 1)}"
    "._1BBBBBBBBBBBBBBBBBBBBB{width:10px;height:10px}"      # same rules as the next class: only order tells them apart
    "._1CCCCCCCCCCCCCCCCCCCCC{width:10px;height:10px}"
    "._1DDDDDDDDDDDDDDDDDDDDD{position:absolute;right:4px}"
    ".DialogButton{cursor:pointer}"
    "._1EEEEEEEEEEEEEEEEEEEEE{opacity:.5}"                   # two identical candidates in another file: a tie
    "@keyframes _1KKKKKKKKKKKKKKKKKKKKK{0%{opacity:0}to{opacity:1}}"
)
NEW = (
    ".aaaaaaaaaaa-{color:#f00;display:flex}"
    ".bbbbbbbbbbb-{height:10px;width:10px}"
    ".ccccccccccc-{height:10px;width:10px}"
    ".ddddddddddd-{inset-inline-end:4px;position:absolute}"
    ".DialogButton{cursor:pointer}"
    "@keyframes kkkkkkkkkkk-{0%{opacity:0}to{opacity:1}}"
)
NEW_OTHER_FILE = ".eeeeeeeeee1-{opacity:.5}.eeeeeeeeee2-{opacity:.5}"


def index(**files):
    built = css.StyleIndex()
    for name, text in files.items():
        built.add(name, text)
    return built


class MatcherTest(unittest.TestCase):
    def setUp(self):
        self.old = index(**{"sp.css": OLD})
        self.new = index(**{"chunk~1.css": NEW, "chunk~2.css": NEW_OTHER_FILE})
        self.result = matcher.match(self.old, self.new)

    def test_unique_signatures(self):
        self.assertEqual(self.result.map["_1AAAAAAAAAAAAAAAAAAAAA"], "aaaaaaaaaaa-")
        self.assertEqual(self.result.map["_1DDDDDDDDDDDDDDDDDDDDD"], "ddddddddddd-")

    def test_rule_order_breaks_ties_between_anchors(self):
        self.assertEqual(self.result.map["_1BBBBBBBBBBBBBBBBBBBBB"], "bbbbbbbbbbb-")
        self.assertEqual(self.result.map["_1CCCCCCCCCCCCCCCCCCCCC"], "ccccccccccc-")
        self.assertEqual(self.result.source["_1BBBBBBBBBBBBBBBBBBBBB"], "neighbour")

    def test_readable_names_are_not_in_the_table(self):
        self.assertNotIn("DialogButton", self.result.map)

    def test_unbreakable_tie_becomes_one_to_many(self):
        self.assertEqual(self.result.multi["_1EEEEEEEEEEEEEEEEEEEEE"], ["eeeeeeeeee1-", "eeeeeeeeee2-"])

    def test_keyframes(self):
        self.assertEqual(self.result.keyframes, {"_1KKKKKKKKKKKKKKKKKKKKK": "kkkkkkkkkkk-"})

    def test_js_objects_join_on_readable_keys_and_win_over_css_order(self):
        old_dump = {"100": {"Big": "_1BBBBBBBBBBBBBBBBBBBBB", "Small": "_1CCCCCCCCCCCCCCCCCCCCC", "Row": "_1AAAAAAAAAAAAAAAAAAAAA"}}
        js_maps = [{"Big": "ccccccccccc-", "Small": "bbbbbbbbbbb-", "Row": "aaaaaaaaaaa-"}]
        result = matcher.match(self.old, self.new, js_maps, old_dump)
        self.assertEqual(result.map["_1BBBBBBBBBBBBBBBBBBBBB"], "ccccccccccc-")
        self.assertEqual(result.source["_1BBBBBBBBBBBBBBBBBBBBB"], "js")


    def test_js_declaration_order_fills_the_gap_between_matched_keys(self):
        # Middle has no CSS at all, and Tied has two identical candidates: only the constants' order places them
        old_dump = {"200": {"First": "_1AAAAAAAAAAAAAAAAAAAAA", "Middle": "_1GGGGGGGGGGGGGGGGGGGGG",
                            "Tied": "_1EEEEEEEEEEEEEEEEEEEEE", "Last": "_1DDDDDDDDDDDDDDDDDDDDD", "Gap": "16px"}}
        constants = {"chunk~1.js": ["aaaaaaaaaaa-", "ggggggggggg-", "eeeeeeeeee2-", "ddddddddddd-"]}
        result = matcher.match(self.old, self.new, [], old_dump, constants)
        self.assertEqual(result.map["_1GGGGGGGGGGGGGGGGGGGGG"], "ggggggggggg-")
        self.assertEqual(result.map["_1EEEEEEEEEEEEEEEEEEEEE"], "eeeeeeeeee2-")
        self.assertEqual(result.source["_1EEEEEEEEEEEEEEEEEEEEE"], "js-order")
        self.assertNotIn("_1EEEEEEEEEEEEEEEEEEEEE", result.multi)

    def test_js_declaration_order_needs_as_many_constants_as_keys(self):
        old_dump = {"200": {"First": "_1AAAAAAAAAAAAAAAAAAAAA", "One": "_1GGGGGGGGGGGGGGGGGGGGG",
                            "Two": "_1HHHHHHHHHHHHHHHHHHHHH", "Last": "_1DDDDDDDDDDDDDDDDDDDDD"}}
        constants = {"chunk~1.js": ["aaaaaaaaaaa-", "ggggggggggg-", "ddddddddddd-"]}
        result = matcher.match(self.old, self.new, [], old_dump, constants)
        self.assertNotIn("_1GGGGGGGGGGGGGGGGGGGGG", result.map)
        self.assertNotIn("_1HHHHHHHHHHHHHHHHHHHHH", result.map)


class OverlapTest(unittest.TestCase):
    # one of the class's four rules was edited between the builds, so no whole signature matches any more
    OLD = ("._1PPPPPPPPPPPPPPPPPPPPP{display:flex}._1PPPPPPPPPPPPPPPPPPPPP:hover{color:#111111}"
           "._1PPPPPPPPPPPPPPPPPPPPP svg{width:1px}._1PPPPPPPPPPPPPPPPPPPPP.Big{height:2px}")
    NEW = (".ppppppppppp-{display:flex}.ppppppppppp-:hover{color:#111111}"
           ".ppppppppppp- svg{width:1px}.ppppppppppp-.Big{height:3px;top:0}")

    def test_most_rules_shared_is_a_match(self):
        result = matcher.match(index(**{"a.css": self.OLD}), index(**{"chunk~1.css": self.NEW + ".qqqqqqqqqqq-{display:flex}"}))
        self.assertEqual(result.map["_1PPPPPPPPPPPPPPPPPPPPP"], "ppppppppppp-")
        self.assertEqual(result.source["_1PPPPPPPPPPPPPPPPPPPPP"], "overlap-strict")

    def test_two_equally_good_partners_are_not_a_match(self):
        twin = self.NEW.replace("ppppppppppp-", "rrrrrrrrrrr-")
        result = matcher.match(index(**{"a.css": self.OLD}), index(**{"chunk~1.css": self.NEW, "chunk~2.css": twin}))
        self.assertNotIn("_1PPPPPPPPPPPPPPPPPPPPP", result.map)


class SharedKeyframesNameTest(unittest.TestCase):
    def test_keyframes_follow_the_class_with_the_same_name(self):
        # .spin and @keyframes spin share one hashed name in both builds. The two animations have identical bodies
        # and swap places in the new file, so only the class match can tell which is which.
        old = index(**{"sp.css": "._1SSSSSSSSSSSSSSSSSSSSS{color:#123456}"
                                  "@keyframes _1SSSSSSSSSSSSSSSSSSSSS{to{opacity:1}}"
                                  "@keyframes _1TTTTTTTTTTTTTTTTTTTTT{to{opacity:1}}"})
        new = index(**{"chunk~1.css": ".sssssssssss-{color:#123456}"
                                      "@keyframes ttttttttttt-{to{opacity:1}}"
                                      "@keyframes sssssssssss-{to{opacity:1}}"})
        result = matcher.match(old, new)
        self.assertEqual(result.map["_1SSSSSSSSSSSSSSSSSSSSS"], "sssssssssss-")
        self.assertEqual(result.keyframes["_1SSSSSSSSSSSSSSSSSSSSS"], "sssssssssss-")


class ReportTest(unittest.TestCase):
    def test_new_dump_proves_pairs_through_shared_keys(self):
        old_dump = {"1": {"Field": "_1AAAAAAAAAAAAAAAAAAAAA", "Label": "_1BBBBBBBBBBBBBBBBBBBBB", "Gap": "16px"}}
        new_dump = {"chunk~1.js#.M": {"Field": "aaaaaaaaaaa-", "Label": "bbbbbbbbbbb-", "Gap": "16px"}}
        proven = report.proven_pairs(new_dump, old_dump)
        self.assertEqual(proven, {"_1AAAAAAAAAAAAAAAAAAAAA": "aaaaaaaaaaa-", "_1BBBBBBBBBBBBBBBBBBBBB": "bbbbbbbbbbb-"})
        check = report.check_proven({"_1AAAAAAAAAAAAAAAAAAAAA": "aaaaaaaaaaa-", "_1BBBBBBBBBBBBBBBBBBBBB": "xxxxxxxxxxx-"}, proven)
        self.assertEqual((check["covered"], check["wrong"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
