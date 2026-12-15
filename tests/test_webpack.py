import os
import tempfile
import unittest

from mappings import webpack

JS = (
    'self.webpackChunksteamui.push([[1],{'
    '9:(we=>{we.exports={Ctn:"_3NIqIo6tGlpqtfGjHpyLie","Item-x":"_2abcdefghijklmnopqrstu"}}),'
    '12:function(e){e.exports={Title:\'_1TitleTitleTitleTitle1\'}},'
    '13:e=>{e.exports=JSON.parse(`{"language":"english","Say":"it\'s \\\\"quoted\\\\""}`)},'
    '14:e=>{e.exports={version:"1.2.3"}},'
    '15:e=>{e.exports={Fn:function(){return 1}}},'
    '16:e=>{e.exports={A:`x${y}`}},'
    '}]);'
)


class WebpackTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        with open(os.path.join(self.dir.name, "sp.js"), "w") as fp:
            fp.write(JS)
        self.found = webpack.class_modules(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def test_arrow_and_function_modules(self):
        self.assertEqual(self.found["9"], {"Ctn": "_3NIqIo6tGlpqtfGjHpyLie", "Item-x": "_2abcdefghijklmnopqrstu"})
        self.assertEqual(self.found["12"], {"Title": "_1TitleTitleTitleTitle1"})

    def test_json_parse_tables(self):
        self.assertEqual(self.found["13"], {"language": "english", "Say": 'it\'s "quoted"'})

    def test_same_filters_as_decky(self):
        self.assertNotIn("14", self.found)   # {version} only
        self.assertNotIn("15", self.found)   # not all strings
        self.assertNotIn("16", self.found)   # template with substitutions

    def test_string_escapes(self):
        self.assertEqual(webpack.read_string(r'"a\nb\x41B\u{43}\\"', 0)[0], "a\nbABC\\")


if __name__ == "__main__":
    unittest.main()
