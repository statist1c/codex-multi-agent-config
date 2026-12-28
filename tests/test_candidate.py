import tempfile
import unittest
from pathlib import Path

import manage
import checks
from ollama_bridge import read_request


class Approval(unittest.TestCase):
    def test_isolation(self):
        for args in (dict(operation="tests"), dict(operation="profile"), dict(operation="git"),
                     dict(task="x",sandbox="workspace-write"), dict(task="x",verify="tests"),
                     dict(task="x",session="s"),dict(operation="search",task="x")):
            self.assertRaises(ValueError,read_request,args)
        self.assertEqual(read_request(dict(task="x"))[1]["source_files"],[])
        self.assertEqual(read_request(dict(operation="logs"))[0],"inspect_workspace")

    def test_sections(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            (root/"a.py").write_bytes(b"line\n"*10000)
            key="a.py#L1-L2"
            self.assertEqual(checks.bounded_files(root,[key]),{key:"line\nline\n"})
            for value in ("a.py","a.py#L1-L9000","a.py#L9-L8","a.py#L1-L10001","../"+key):
                self.assertRaises(ValueError,checks.bounded_files,root,[value])
