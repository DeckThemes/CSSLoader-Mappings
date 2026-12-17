"""The whole flow on a tiny repo: add a webpack build, then a module build carried from it, then emit."""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import mock

from mappings.cli import main

A, B = "_1AAAAAAAAAAAAAAAAAAAAA", "_1BBBBBBBBBBBBBBBBBBBBB"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fp:
        fp.write(text)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.repo = os.path.join(root, "repo")
        write(os.path.join(self.repo, "chains.json"), "[]")
        write(os.path.join(self.repo, "ignore.json"), "[]")
        write(os.path.join(self.repo, "legacy", "beta.orig.json"), "{}")
        self.stable_ui = os.path.join(root, "stable-ui")
        write(os.path.join(self.stable_ui, "index.html"), '<script>CLSTAMP="1"</script>')
        write(os.path.join(self.stable_ui, "sp.js"), f'{{1:e=>{{e.exports={{Row:"{A}",Box:"{B}"}}}}}}')
        write(os.path.join(self.stable_ui, "css", "sp.css"), f".{A}{{display:flex;color:red}}.{B}{{width:10px}}")
        self.beta_ui = os.path.join(root, "beta-ui")
        write(os.path.join(self.beta_ui, "index.html"),
              '<script>globalThis.CLSTAMP="2";</script><script type="module" src="/library.js"></script><link href="/css/chunk~1.css">')
        write(os.path.join(self.beta_ui, "css", "chunk~1.css"), ".aaaaaaaaaaa-{color:#f00;display:flex}.bbbbbbbbbbb-{width:10px}")
        self.env = mock.patch.dict(os.environ, {"MAPPINGS_ROOT": self.repo, "MAPPINGS_CACHE": os.path.join(root, "cache")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_cli(self, *args):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()):
            self.assertEqual(main(list(args)), 0)
        return out.getvalue()

    def test_update_then_emit(self):
        self.run_cli("update", "--steamui", self.stable_ui, "--branch", "stable", "--version", "100")
        report = self.run_cli("update", "--steamui", self.beta_ui, "--branch", "beta", "--version", "150")
        self.assertIn("beta/150 (module build, CLSTAMP 2)", report)
        self.assertTrue(os.path.exists(os.path.join(self.repo, "tables", "2.json")))

        out = os.path.join(self.tmp.name, "out")
        self.run_cli("emit", "--out", out)
        with open(os.path.join(out, "beta.json")) as fp:
            beta = json.load(fp)
        row = next(v for k, v in beta.items() if k.endswith("_Row"))
        self.assertEqual((row[-1], A in row), ("aaaaaaaaaaa-", True))   # the stable class maps to the beta class
        with open(os.path.join(out, "mappings.json")) as fp:
            self.assertEqual(json.load(fp)["versions"], {"100": "stable", "150": "beta"})

        explained = self.run_cli("explain", "aaaaaaaaaaa-")
        self.assertIn("_Row", explained)

    def test_release_on_both_branches(self):
        self.run_cli("update", "--steamui", self.stable_ui, "--branch", "stable", "--version", "100")
        self.run_cli("update", "--steamui", self.beta_ui, "--branch", "beta", "--version", "150")
        # the beta becomes the stable release, and the beta branch ships that same version
        report = self.run_cli("update", "--steamui", self.beta_ui, "--branch", "stable", "--version", "200")
        self.assertIn("Carried from: beta/150", report)   # the module build before it, not the webpack stable
        report = self.run_cli("update", "--steamui", self.beta_ui, "--branch", "beta", "--version", "200")
        self.assertIn("Same Steam version as stable/200", report)

        out = os.path.join(self.tmp.name, "out")
        self.run_cli("emit", "--out", out)
        for name in ("stable.json", "beta.json"):
            with open(os.path.join(out, name)) as fp:
                row = next(v for k, v in json.load(fp).items() if k.endswith("_Row"))
            self.assertEqual((name, row[-1], A in row), (name, "aaaaaaaaaaa-", True))
        with open(os.path.join(out, "mappings.json")) as fp:
            self.assertEqual(json.load(fp)["versions"], {"100": "stable", "150": "beta", "200": "stable"})
        self.assertIn("stable + beta", self.run_cli("explain", "aaaaaaaaaaa-"))


if __name__ == "__main__":
    unittest.main()
