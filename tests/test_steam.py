import os
import tempfile
import unittest
import zipfile

from mappings import steam

MANIFEST = '''"win64"
{
	"version"		"1794536281"
	"steamui_websrc_all"
	{
		"file"		"steamui_websrc_all.zip.6b12af2378a42fe50e9fc3d8b636c5679e917581"
		"size"		"35981544"
		"sha2"		"c4ef0ef15369de9076657e67af5b218d95d71402ed3f92a1b3d096fb06a7b69b"
		"zipvz"		"steamui_websrc_all.zip.vz.3ed8681b2d4ad04b2de391ab3c8f2253e00d5c57_28971200"
	}
}'''


class SteamTest(unittest.TestCase):
    def test_parse_manifest(self):
        release = steam.parse_manifest(MANIFEST, "stable")
        self.assertEqual((release.version, release.size), ("1794536281", 35981544))
        self.assertEqual(release.package["file"], "steamui_websrc_all.zip.6b12af2378a42fe50e9fc3d8b636c5679e917581")

    def test_rejects_odd_package_names(self):
        with self.assertRaises(ValueError):
            steam.parse_manifest(MANIFEST.replace("steamui_websrc_all.zip.6b12", "../evil.6b12"), "stable")

    def test_extract_normalizes_backslashes_and_blocks_escapes(self):
        with tempfile.TemporaryDirectory() as work:
            good = os.path.join(work, "good.zip")
            with zipfile.ZipFile(good, "w") as z:
                z.writestr("steamui/", "")
                z.writestr("steamui\\css/", "")
                z.writestr("steamui/index.html", "<html>")
                z.writestr("steamui\\css\\sp.css", ".a{}")
            out = os.path.join(work, "out")
            steam.extract(good, out)
            self.assertTrue(os.path.isfile(os.path.join(out, "css", "sp.css")))

            bad = os.path.join(work, "bad.zip")
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("steamui/../../escape.txt", "x")
            with self.assertRaises(ValueError):
                steam.extract(bad, os.path.join(work, "out2"))

    def test_build_kind_and_clstamp(self):
        with tempfile.TemporaryDirectory() as ui:
            with open(os.path.join(ui, "index.html"), "w") as fp:
                fp.write('<script>globalThis.CLSTAMP="11255874";</script><script type="module" src="/library.js"></script>')
            self.assertTrue(steam.is_module_build(ui))
            self.assertEqual(steam.clstamp(ui), "11255874")


if __name__ == "__main__":
    unittest.main()
