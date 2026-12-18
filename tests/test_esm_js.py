import unittest

from mappings.esm import js


class ClassMapsTest(unittest.TestCase):
    def test_object_referencing_hash_constants(self):
        text = "var a=`aaaaaaaaaaa-`,b=`_bbbbbbbbbbb-`,c=`ccccccccccc-`;var M={Field:a,Label:b,\"Item-x\":c,Other:`ddddddddddd-`};"
        self.assertEqual(js.class_maps_in_text(text), [
            {"Field": "aaaaaaaaaaa-", "Label": "_bbbbbbbbbbb-", "Item-x": "ccccccccccc-", "Other": "ddddddddddd-"}
        ])

    def test_composed_class_keeps_its_own_class(self):
        text = "var a=`aaaaaaaaaaa-`,b=`bbbbbbbbbbb-`;var M={One:a,Two:b,Both:`${a} ${b}`};"
        self.assertEqual(js.class_maps_in_text(text)[0]["Both"], "aaaaaaaaaaa-")

    def test_ordinary_objects_are_ignored(self):
        text = "var a=`aaaaaaaaaaa-`;var cfg={width:800,height:600,name:`steam`,theme:a};"
        self.assertEqual(js.class_maps_in_text(text), [])

    def test_nested_braces_and_strings_do_not_confuse_the_object_reader(self):
        text = "var a=`aaaaaaaaaaa-`,b=`bbbbbbbbbbb-`,c=`ccccccccccc-`;var M={A:a,B:b,C:c},N={fn(){return`}`}};"
        self.assertEqual(js.class_maps_in_text(text), [{"A": "aaaaaaaaaaa-", "B": "bbbbbbbbbbb-", "C": "ccccccccccc-"}])

    def test_class_constants_keep_their_declaration_order(self):
        text = "var b=`bbbbbbbbbbb-`,a=`aaaaaaaaaaa-`,n=`not a class`;function f(){}let c=\"_ccccccccccc-\";"
        self.assertEqual(js.class_constants_in_text(text), ["bbbbbbbbbbb-", "aaaaaaaaaaa-", "_ccccccccccc-"])


if __name__ == "__main__":
    unittest.main()
