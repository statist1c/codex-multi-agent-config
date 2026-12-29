import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import manage
import control
import native
import panel
import ollama_bridge as bridge


class Fixture(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.state=self.root/"home"/manage.STATE
        self.state.mkdir(parents=True)
        self.ui=panel.Panel(self.state)

    def save(self,action,**changes):
        control.save(self.state,control.load(self.state)[1],action,changes)


class Extension(Fixture):
    def test_native_layout_and_scope(self):
        result=native.read({"theme":"dark"})
        self.assertEqual(result["values"]["theme"],"dark")
        names=[i["property"] for group in result["layout"] for i in group["items"] if i["kind"]=="property"]
        self.assertCountEqual(names,result["schema"]["properties"])
        self.assertEqual(set(names),result["values"].keys())
        self.assertFalse({"gpu","host","write","profiles","enabled"} & set(names))
        with patch.object(self.ui,"confirm_preferences",side_effect=ValueError("declined")):
            with self.assertRaises(ValueError):
                native.settings(self.ui,native.UPDATE,dict(set={"theme":"dark"}))
        self.assertFalse((self.state/"settings.json").exists())
        with patch.object(self.ui,"confirm_preferences") as confirm:
            updated=native.settings(self.ui,native.UPDATE,dict(set={"theme":"dark"}))
            self.assertEqual(updated["values"]["theme"],control.load(self.state)[0]["theme"])
            for bad in [{"write":True},{"theme":"x"},{"refresh":0},{"turn_reports":1}]:
                self.assertRaises(ValueError,native.settings,self.ui,native.UPDATE,dict(set=bad))
            self.assertEqual(confirm.call_count,1)

    def test_extensions(self):
        server=bridge.Server(self.ui.worker()[0],self.ui)
        for method in ("initialize","server/discover"):
            with patch.object(server,"send") as send:
                server.handle(dict(jsonrpc="2.0",id=1,method=method,params={}))
                self.assertEqual(send.call_args.args[1]["capabilities"]["extensions"],native.CAP)
        self.assertEqual([x["type"] for x in server.tools[native.OPEN]["_meta"]["openai/ui"]["entrypoints"]],["global","thread"])
        self.assertEqual(server.tools[native.UPDATE]["_meta"]["ui"]["visibility"],["app"])
        spec=server.tools[native.UPDATE]["inputSchema"]["properties"]["set"]
        self.assertFalse(bridge.valid(spec,{"host":"http://127.0.0.1:1234"}))
        self.assertTrue(bridge.valid(spec,{"turn_notice":False,"theme":"system"}))
        self.save("settings",native_ui=False)
        self.assertNotIn(native.READ,bridge.Server(self.ui.worker()[0],self.ui).tools)
