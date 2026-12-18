import unittest

from mappings.esm import css


class NormalizeTest(unittest.TestCase):
    def test_colors_compare_equal_across_minifiers(self):
        self.assertEqual(css.normalize_value("drop-shadow(0px 0px 4px rgba(87, 161, 28, 0.8))"),
                         css.normalize_value("drop-shadow(0 0 4px #57a11ccc)"))
        self.assertEqual(css.normalize_value("#fff"), css.normalize_value("white"))
        self.assertEqual(css.normalize_value("rgb(0 0 0 / 50%)"), css.normalize_value("#00000080"))

    def test_numbers(self):
        self.assertEqual(css.normalize_value("0.5s"), css.normalize_value(".5s"))
        self.assertEqual(css.normalize_value("500ms"), css.normalize_value(".5s"))
        self.assertEqual(css.normalize_value("0px"), "0")

    def test_declarations_undo_logical_properties_and_order(self):
        old = "position:absolute;right:10px;top:8px"
        new = "inset-inline-end:10px;position:absolute;top:8px"
        self.assertEqual(sorted(css.declarations(old)), sorted(css.declarations(new)))

    def test_selector_shape_hides_other_class_names(self):
        self.assertEqual(css.selector_shape(".Abc .Def:hover > span", "Def"), ".* .&:hover>span")
        self.assertEqual(css.selector_shape(".a::before", "a"), ".&:before")


class ParseTest(unittest.TestCase):
    def test_rules_media_and_keyframes(self):
        text = (
            "/* comment { } */.a{color:red}"
            "@media (max-width:800px){.b,.c .d{margin:0}}"
            "@keyframes spin{0%{opacity:0}to{opacity:1}}"
            ".e[data-x=\"{\"]{top:0}"
        )
        parsed = list(css.parse(text))
        self.assertEqual(parsed[0], ("rule", "", ".a", "color:red"))
        self.assertEqual(parsed[1], ("rule", "@media (max-width:800px)", ".b,.c .d", "margin:0"))
        self.assertEqual(parsed[2][:3], ("keyframes", "", "spin"))
        self.assertEqual(parsed[3][2], ".e[data-x=\"{\"]")

    def test_escaped_characters_are_not_syntax(self):
        # the on-screen keyboard has one class per key: .KeyTheme_\{ and .KeyTheme_\' must not open a block or a string
        text = r".kb .key.KeyTheme_\{{color:red}.kb .key.KeyTheme_\'{color:blue}.x{content:\}}.after{top:0}"
        rules = [(head, body) for kind, _, head, body in css.parse(text) if kind == "rule"]
        self.assertEqual(rules, [(r".kb .key.KeyTheme_\{", "color:red"), (r".kb .key.KeyTheme_\'", "color:blue"),
                                 (".x", r"content:\}"), (".after", "top:0")])

    def test_index_records_order_and_signatures(self):
        index = css.StyleIndex()
        index.add("x.css", ".one{color:red}.two{color:blue}.one:hover{color:green}")
        self.assertEqual(index.order["x.css"], ["one", "two"])
        self.assertEqual(sum(index.strict["one"].values()), 2)

    def test_media_context_ignores_query_syntax(self):
        self.assertEqual(css.context_key("@media (max-width: 800px)"), css.context_key("@media (width<=800px)"))


if __name__ == "__main__":
    unittest.main()
