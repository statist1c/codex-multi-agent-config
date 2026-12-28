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


class Inventory(unittest.TestCase):
    def test_multiple_pages_and_loop(self):
        import projects
        def call(seq,name,args):
            self.assertTrue(args["useStateDbOnly"])
            self.assertEqual(args["cursor"],None if seq==2 else str(seq-1))
            return {"data":[dict(cwd="path"+str(seq),updatedAt=seq)],"nextCursor":str(seq) if seq<9 else None}
        result,partial=projects.pages(call,"thread/list",100)
        self.assertFalse(partial)
        self.assertEqual(len(result),8)
        self.assertTrue(projects.pages(call,"thread/list",5)[1])
        loop=lambda *a:dict(data=[],nextCursor="loop")
        self.assertTrue(projects.pages(loop,"project/list",100)[1])

    def test_merge_and_fallback(self):
        import projects
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            project=base/"Unicode тест"
            project.mkdir()
            state=base/"home"/"bridge"
            state.mkdir(parents=True)
            with patch("projects.metadata",side_effect=[[],[(str(project),1),(str(project),2)]]):
                found,_=projects.inventory(state,None)
            self.assertEqual(len(found),1)
            self.assertEqual(found[project]["recent"],2)
            with patch("projects.metadata",side_effect=ValueError()):
                found,status=projects.inventory(state,None)
            self.assertIn("Partial",status)
            self.assertEqual(found[project]["source"],"Cached")
            self.assertFalse((state/"settings.json").exists())

    def test_detect_typescript_node_npm(self):
        import profiles
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            (root/"package.json").write_text('{"scripts":{"test":"node --test"}}')
            (root/"tsconfig.json").write_text("{}")
            result=profiles.detect(root)
            self.assertTrue({"Node.js","TypeScript"}<=set(result["technologies"]))
            self.assertEqual(result["recommended"],["npm"])
            self.assertEqual(result["reasons"]["npm"],"package.json test script")
            self.assertGreaterEqual(result["sampled"],2)
