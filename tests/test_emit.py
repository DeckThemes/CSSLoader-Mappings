import unittest

from mappings import emit, verify
from mappings.builds import Build, Module

CHAINS = [{"chain": "AAAAAAAA", "name": "dialog", "first": "100"}, {"chain": "BBBBBBBB", "name": None, "first": "100"}]


def build(version, branch, a_field, b_title="_1TitleTitleTitleTitle1"):
    return Build(version, branch, {
        "AAAAAAAA": Module("1", {"Field": a_field, "BreakNarrow": "800px", "Text": "Hello world"}),
        "BBBBBBBB": Module("2", {"Title": b_title}),
    })


class EmitTest(unittest.TestCase):
    def setUp(self):
        # stable 100 -> beta 150 renames Field -> stable 200 keeps the old class
        self.builds = [build("100", "stable", "_1FieldFieldFieldField1"),
                       build("150", "beta", "fieldfield1-"),
                       build("200", "stable", "_1FieldFieldFieldField1")]
        self.branches = emit.version_branches(self.builds)
        self.data = emit.classname_mappings(self.builds, CHAINS, ignore=["Title"], legacy={}, generated="t", log=lambda *_: None)

    def test_breakpoints_and_strings_are_not_mapped(self):
        keys = self.data["module_mappings"]["AAAAAAAA"]["classname_mappings"]
        self.assertEqual(set(keys), {"Field"})

    def test_each_branch_keeps_its_own_entries(self):
        # without per-branch entries, a stable client would fall back to the newest value: the beta's class
        field = self.data["module_mappings"]["AAAAAAAA"]["classname_mappings"]["Field"]
        self.assertEqual(field, {"100": "_1FieldFieldFieldField1", "150": "fieldfield1-"})

    def test_names_ids_and_ignored_keys(self):
        b = self.data["module_mappings"]["BBBBBBBB"]
        self.assertIsNone(b["name"])
        self.assertEqual(b["ignore_webpack_keys"], ["Title"])
        self.assertEqual(self.data["module_mappings"]["AAAAAAAA"]["ids"], {"100": "1", "150": "1", "200": "1"})
        self.assertEqual(self.data["versions"], {"100": "stable", "150": "beta", "200": "stable"})

    def test_older_translations_are_folded_into_the_chain_that_knows_them(self):
        legacy = {"uuid": ["dialog_Field_Old", "_1FieldFieldFieldField1"]}
        data = emit.classname_mappings(self.builds, CHAINS, [], legacy, generated="t", log=lambda *_: None)
        field = data["module_mappings"]["AAAAAAAA"]["classname_mappings"]["Field"]
        self.assertEqual(field["0"], "dialog_Field_Old")

    def test_legacy_lists_map_every_entry_to_the_branch_class(self):
        beta = emit.legacy_lists(self.data, 150, "beta", self.branches)["AAAAAAAA_Field"]
        stable = emit.legacy_lists(self.data, 200, "stable", self.branches)["AAAAAAAA_Field"]
        self.assertEqual(beta, ["_AAAAAAAA_Field", "dialog_Field", "_1FieldFieldFieldField1", "fieldfield1-"])
        # stable 200 kept the class it had at 100; the beta class between them must not become its target
        self.assertEqual(stable, ["_AAAAAAAA_Field", "dialog_Field", "fieldfield1-", "_1FieldFieldFieldField1"])

    def test_ties_become_their_first_class_in_the_legacy_files(self):
        builds = [build("100", "stable", "_1FieldFieldFieldField1"), build("150", "beta", "aaaaaaaaaa1- aaaaaaaaaa2-")]
        data = emit.classname_mappings(builds, CHAINS, [], {}, generated="t", log=lambda *_: None)
        lists = emit.legacy_lists(data, 150, "beta", emit.version_branches(builds))
        self.assertEqual(lists["AAAAAAAA_Field"][-1], "aaaaaaaaaa1-")

    def test_latest_versions(self):
        self.assertEqual(emit.latest_versions(self.branches), {"beta": 150, "stable": 200})


OLD, NEW = "_1FieldFieldFieldField1", "fieldfield1-"


class SharedVersionTest(unittest.TestCase):
    """Valve ships one version on both branches while the beta is the stable release."""

    def emit(self, *builds):
        data = emit.classname_mappings(list(builds), CHAINS, [], {}, generated="t", log=lambda *_: None)
        return data, emit.version_branches(list(builds))

    def test_both_clients_get_the_classes_of_a_release_on_both_branches(self):
        # stable 100 -> beta 150 renames Field -> 200 is that beta, released on both branches
        data, branches = self.emit(build("100", "stable", OLD), build("150", "beta", NEW),
                                   build("200", "stable", NEW), build("200", "beta", NEW))
        self.assertEqual(data["versions"], {"100": "stable", "150": "beta", "200": "stable"})
        self.assertEqual(emit.latest_versions(branches), {"beta": 200, "stable": 200})
        for branch in ("stable", "beta"):
            self.assertEqual(verify.resolve(data, "200", branch)["dialog_Field"], NEW)
            self.assertEqual(emit.legacy_lists(data, 200, branch, branches)["AAAAAAAA_Field"][-1], NEW)

    def test_a_value_new_to_the_beta_only_keeps_its_entry(self):
        # The beta renamed Field, the release went back to the stable class, and the next beta (250) kept it. A beta
        # client on 200 reads the 200 entry; one on 250 can't see 200 (it is listed as stable), so 250 needs its own.
        data, branches = self.emit(build("100", "stable", OLD), build("150", "beta", NEW), build("200", "stable", OLD),
                                   build("200", "beta", OLD), build("250", "beta", OLD))
        field = data["module_mappings"]["AAAAAAAA"]["classname_mappings"]["Field"]
        self.assertEqual(field, {"100": OLD, "150": NEW, "200": OLD, "250": OLD})
        for version in ("200", "250"):
            self.assertEqual(verify.resolve(data, version, "beta")["dialog_Field"], OLD)
        self.assertEqual(emit.legacy_lists(data, 250, "beta", branches)["AAAAAAAA_Field"][-1], OLD)

    def test_the_two_builds_of_one_version_must_agree(self):
        with self.assertRaises(SystemExit):
            self.emit(build("200", "stable", OLD), build("200", "beta", NEW))


if __name__ == "__main__":
    unittest.main()
