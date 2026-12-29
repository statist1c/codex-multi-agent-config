import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage
import reports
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


class Responses(Fixture):
    def test_wire_result_preserves_legacy_and_errors(self):
        server=bridge.Server(self.ui.worker()[0],self.ui)
        for protocol,failed,expect_text in (("2025-11-25",False,False),("2025-03-26",False,True),
                                             ("2025-11-25",True,True)):
            server.legacy=protocol
            server.pending[17]=None
            data={"summary":"evidence","status":"failed" if failed else "success"}
            with patch.object(server,"call",return_value=bridge.tool_result(data,failed)),patch.object(server,"send") as send:
                server.dispatch(17,bridge.READ,{},False,None)
            result=send.call_args.args[1]
            self.assertEqual(result["structuredContent"],data)
            self.assertEqual(bool(result["content"]),expect_text)
            self.assertEqual(result["isError"],failed)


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

class Telemetry(Fixture):
    def event(self,kind,now=100,**data):
        return reports.record(self.state,dict(session="hidden-session",turn="hidden-turn",event=kind,**data),now)

    def test_numeric_only_and_correlation(self):
        self.event("UserPromptSubmit")
        self.event("PreModelRequest")
        self.event("PostModelRequest",usage=dict(input_tokens=60,output_tokens=10,cached_input_tokens=50))
        data=dict(delegation_id="test",metrics=dict(input_tokens=20,output_tokens=10,seconds=.5),
                  summary="secret-source",status="success")
        for _ in range(2):
            self.event("PostToolUse",tool_id="hidden-call",tool=reports.PREFIX+"local_read",
                       response=dict(structuredContent=data))
        self.event("PostToolUse",tool_id="2",tool=reports.PREFIX+"record_local_outcome",
                   response=dict(structuredContent=dict(recorded=True,outcome="accepted")))
        self.assertIn("systemMessage",self.event("Stop",1100))
        self.assertFalse(self.event("Stop",1100))
        s,=reports.recent(self.state)
        self.assertEqual((s["calls"],s["success"],s["accepted"],s["token_share"],s["time_share"]),(1,1,1,30,50))
        raw=(self.state/"turns.sqlite3").read_bytes()
        for private in [b"hidden-",b"secret-source"]:
            self.assertNotIn(private,raw)

    def test_corrections_and_escalation(self):
        self.event("UserPromptSubmit")
        self.event("PreModelRequest")
        self.event("PostModelRequest",usage=dict(input_tokens=86,output_tokens=9,cached_input_tokens=80))
        self.event("PostToolUse",tool_id="a",tool=reports.PREFIX+"local_read",
                   response=dict(structured_content=dict(delegation_id="id",status="failed",
                       metrics=dict(retries=1,input_tokens=20,output_tokens=7,seconds=.1))))
        self.event("PostToolUse",tool_id="b",tool=reports.PREFIX+"record_local_outcome",
                   response=dict(recorded=True,outcome="escalated"))
        self.event("Stop",1100)
        s,=reports.recent(self.state)
        self.assertEqual((s["requests"],s["uncached"],s["failed"],s["retries"],s["escalated"]),(1,6,1,1,1))

    def test_interrupt_and_missing_usage(self):
        self.event("UserPromptSubmit")
        self.event("PostModelRequest",usage=None)
        self.event("Interrupt")
        s,=reports.recent(self.state)
        self.assertTrue(s["interrupted"])
        self.assertEqual(s["calls"],0)
        self.assertIsNone(s["token_share"])

    def test_disable_and_zero_activity(self):
        self.save("settings",turn_reports=False)
        self.assertFalse(self.event("Stop"))
        self.assertEqual(reports.recent(self.state),[])
        self.save("settings",turn_reports=True,turn_notice=False)
        self.event("UserPromptSubmit")
        self.event("PreModelRequest")
        self.event("PostModelRequest",usage=dict(input_tokens=1,output_tokens=1,cached_input_tokens=1))
        self.assertFalse(self.event("Stop",800))
        row,=reports.recent(self.state)
        self.assertEqual(row["token_share"],0)


class Scopes(Fixture):
    def test_scoped_approval(self):
        import projects
        outer=self.root/"conversation"
        child=outer/"work"/"actual"
        (child/".git").mkdir(parents=True)
        other=self.root/"other"
        other.mkdir()
        a,b=[dict(path=str(x),identity=projects.identity(x)) for x in (child,other)]
        self.assertIn(str(child),projects.repositories(outer,self.state))
        with self.assertRaises(ValueError):
            self.save("authorize",items=[a,{**b,"identity":"changed"}])
        self.assertEqual(control.entries(control.load(self.state)[0]),[])
        with self.assertRaisesRegex(ValueError,"overlap"):
            self.save("authorize",items=[a,dict(path=str(outer),identity=projects.identity(outer))])
        self.save("authorize",items=[a,b])
        self.save("rename",path=str(child),name="Source")
        values,_=control.load(self.state)
        self.assertEqual(values["display_names"][str(child)],"Source")
        self.assertEqual(len(control.entries(values)),2)
        for row in control.entries(values):
            self.assertFalse(row["write"])
            self.assertEqual(values["profiles"][row["path"]],[])
        self.assertRaises(ValueError,self.save,"authorize",items=[dict(a,write=True)])
        self.assertRaises(ValueError,self.save,"rename",path=str(child),name="bad\nname")
        self.assertIn("Contains",projects.conflict(outer,values))

    def test_poll_reads_model_expiry_without_generation(self):
        from unittest.mock import Mock
        api=Mock()
        api.models.return_value=["gpt-oss:20b"]
        api.request.return_value={"models":[dict(name="gpt-oss:20b",expires_at="2030-01-01T00:00:00Z")]}
        sample=self.ui.model_state(api,dict(active=[dict(model="gpt-oss:20b",stage="Generating")]))
        self.assertEqual(sample["active_models"],sample["loaded"])
        self.assertIn("gpt-oss:20b",sample["expirations"])
        api.request.assert_called_once_with("ps")
        api.generate.assert_not_called()
        api.request.return_value={"models":[]}
        self.assertEqual(self.ui.model_state(api,dict(active=[]))["loaded"],[])
