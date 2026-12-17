import unittest

from mappings.builds import Build, parent_of


class ParentTest(unittest.TestCase):
    def setUp(self):
        self.builds = [Build("100", "stable", {}), Build("150", "beta", {}, kind="module"),
                       Build("160", "beta", {}, kind="module")]

    def test_module_build_is_carried_from_the_newest_module_build_of_either_branch(self):
        self.assertEqual(parent_of(self.builds, "stable", "200", "module").key, "beta/160")
        self.assertEqual(parent_of(self.builds, "beta", "200", "module").key, "beta/160")

    def test_webpack_build_is_carried_from_its_own_branch(self):
        self.assertEqual(parent_of(self.builds, "stable", "200").key, "stable/100")

    def test_first_module_build_is_carried_from_its_own_branch(self):
        self.assertEqual(parent_of(self.builds[:1], "stable", "200", "module").key, "stable/100")
        self.assertEqual(parent_of(self.builds[:1], "beta", "200", "module").key, "stable/100")

    def test_version_on_both_branches_gives_the_build_of_the_same_branch(self):
        builds = self.builds + [Build("200", "stable", {}, kind="module"), Build("200", "beta", {}, kind="module")]
        self.assertEqual(parent_of(builds, "stable", "250", "module").key, "stable/200")
        self.assertEqual(parent_of(builds, "beta", "250", "module").key, "beta/200")


if __name__ == "__main__":
    unittest.main()
