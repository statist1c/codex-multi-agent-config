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


class Context(unittest.TestCase):
    def setUp(self):
        import threading
        import time
        import control
        from worker import Worker
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base=Path(temp.name).resolve()
        self.root=base/"project"
        self.root.mkdir()
        state=base/"home"/"bridge"
        state.mkdir(parents=True)
        self.file=self.root/"feature.py"
        self.file.write_text("def calculate_sum(x): return x+1")
        self.v=dict(control.DEFAULTS,workspace=str(self.root),indexes={str(self.root):True})
        self.worker=Worker(state,self.v)
        self.stop=threading.Event()
        self.deadline=time.monotonic()+10

    def query(self):
        import retrieval
        return retrieval.query(self.worker,self.root,"calculate_sum",self.stop,self.deadline)

    def test_isolation(self):
        import retrieval
        (self.root/"secret.py").write_text("calculate_sum")
        (self.root/"other.py").write_text("password='calculate_sum'")
        (self.root/"build").mkdir()
        (self.root/"build"/"artifact.py").write_text("calculate_sum")
        self.assertEqual(self.query()["chunks"],1)
        path=retrieval.location(self.worker.state,self.root)
        self.assertNotIn(b"calculate_sum",path.read_bytes())
        self.assertNotEqual(path,retrieval.location(self.worker.state,self.root.parent))
        for key,value in (("enabled",False),("indexes",{}),("index_paused",True),("performance","gaming")):
            before=self.v.get(key)
            self.v[key]=value
            self.assertRaises(ValueError,self.query)
            self.v[key]=before
        self.stop.set()
        self.assertRaises(InterruptedError,self.query)

    def test_incremental(self):
        from unittest.mock import patch
        self.v["aux_device"]="CPU"
        def encode(w,texts,*args):
            return [[1.0]+[0.0]*383 for _ in texts],dict(device="CPU")
        with patch("retrieval.encode",encode):
            self.assertEqual(self.query()["embedded"],1)
            self.assertEqual(self.query()["embedded"],0)
            self.file.write_text("calculate_sum=7")
            self.assertEqual(self.query()["embedded"],1)
            (self.root/"copy.py").write_text("calculate_sum=7")
            self.assertEqual(self.query()["unique"],1)
            self.v["aux_digest"]="changed"
            self.assertEqual(self.query()["embedded"],1)
            self.file.unlink()
            self.assertEqual(self.query()["hits"][0]["source"],"copy.py#L1-L1")
            (self.root/"copy.py").unlink()
            self.assertEqual(self.query()["chunks"],0)

    def test_fail_closed_device(self):
        self.v.update(aux_device="NPU",intel_npu=False)
        r=self.query()
        self.assertEqual(r["device"],"lexical")
        self.assertIn("warning",r)
        self.assertEqual(len(r["hits"]),1)

    def test_tamper(self):
        from unittest.mock import patch
        with patch.object(self.worker,"current",side_effect=[None,ValueError("revoked")]):
            self.assertRaises(ValueError,self.query)
        self.assertFalse(list(self.worker.state.glob("index-*.json")))
