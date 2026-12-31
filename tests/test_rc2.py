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

    def test_missing_error_hooks_and_duplicate_delivery(self):
        self.event("UserPromptSubmit")
        s=bridge.Server(self.ui.worker()[0],self.ui)
        meta={"threadId":"hidden-session","x-codex-turn-metadata":{"turn_id":"hidden-turn"}}
        def dispatch(i,response):
            s.pending[i]=None
            with patch.object(s,"call",side_effect=[response]),patch.object(s,"send") as send:
                s.dispatch(i,bridge.READ,{},False,None,dict(meta,callId=str(i)))
            result=send.call_args.args[1]
            self.assertTrue(result["isError"])
            return result
        failure=dict(status="failed",delegation_id="hidden-delegation",metrics={"seconds":1.0},
                     summary="Source range outside file")
        dispatch(1,bridge.tool_result(failure,True))
        exhausted=dict(failure,delegation_id="hidden-second",summary="Local output limit reached",
                       metrics=dict(seconds=2,input_tokens=891,output_tokens=1024))
        result=dispatch(2,bridge.tool_result(exhausted,True))
        for uid in ("2","another-id"):
            self.event("PostToolUse",tool_id=uid,tool=reports.PREFIX+"local_read",response=result)
        dispatch(3,TimeoutError())
        dispatch(4,InterruptedError())
        dispatch(5,control.Denied("outside scope"))
        self.event("PostToolUse",tool_id="6",tool=reports.PREFIX+"record_local_outcome",
                   response=dict(recorded=True,outcome="rejected"))
        self.event("Stop",5100)
        row,=reports.recent(self.state)
        self.assertEqual((row["calls"],row["failed"],row["timeout"],row["cancelled"],
                          row["denied"],row["rejected"],row["success"]),(5,2,1,1,1,1,0))
        self.assertEqual((row["local_in"],row["local_out"]),(891,1024))
        self.assertIsNone(row["time_share"])
        self.assertIsNone(row["token_share"])
        raw=(self.state/"turns.sqlite3").read_bytes()
        for secret in (b"hidden-",b"outside scope",b"output limit"):
            self.assertNotIn(secret,raw)

    def test_unmatched_and_unobservable_results(self):
        def error(**kwargs):
            meta=dict(threadId="hidden-session",turnId="hidden-turn",callId="xyz")
            reports.capture_error(self.state,dict(meta,**kwargs),"local_read",bridge.tool_result(
                dict(status="timeout"),True))
        error()
        self.assertFalse((self.state/"turns.sqlite3").exists())
        self.event("UserPromptSubmit")
        for args in (dict(turnId="other"),dict(threadId="other"),dict(callId=None),dict(turnId=None)):
            error(**args)
        for i,bad in enumerate([None,"broken",{},{"content":[]}]):
            self.event("PostToolUse",tool=reports.PREFIX+"local_read",tool_id=str(i),response=bad)
        self.event("Stop")
        error()
        row,=reports.recent(self.state)
        self.assertEqual((row["calls"],row["timeout"],row["exact"],row["unclassified"]),(0,0,0,4))
        self.assertIsNone(row["token_share"])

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


    def test_uncached_shares_and_observed_counts(self):
        self.event("UserPromptSubmit")
        for _ in range(2):
            self.event("PreModelRequest")
            self.event("PostModelRequest",usage=dict(input_tokens=50,cached_input_tokens=40,output_tokens=5))
        for uid in ("a","a","b"):
            self.event("PostToolUse",tool_id=uid,tool=reports.PREFIX+"local_read",
                       response=dict(status="success",delegation_id="one",
                            metrics=dict(inference_started=True,input_tokens=20,output_tokens=10,cached_input_tokens=10)))
        for uid,passed in (("x",True),("y",False)):
            self.event("PostToolUse",tool_id=uid,tool=reports.PREFIX+"inspect_workspace",response=dict(passed=passed))
        for label in ("escalated","corrected"):
            for _ in range(2):
                self.event("PostToolUse",tool_id=label,tool=reports.PREFIX+"record_local_outcome",
                           response=dict(recorded=True,outcome=label))
        self.assertEqual(self.event("Stop",1000)["systemMessage"],
                         "Accelerator: 1 local task completed · 1 failed · 40% uncached local share · savings unknown.")
        row,=reports.recent(self.state)
        self.assertEqual((row["primary_requests"],row["completed_inference"],row["deterministic"]),(2,1,2))
        self.assertEqual((row["corrected"],row["escalated"],row["exact_failed"]),(1,1,1))
        self.assertEqual((row["total_local_in"],row["total_local_out"],row["local_cached"]),(20,10,10))
        self.assertEqual((row["token_share"],row["cloud_adjusted_share"],row["uncached_share"]),(21.4,50,40))

    def test_missing_and_invalid_cache_never_imply_uncached(self):
        for i,usage in enumerate((dict(input_tokens=20,output_tokens=2),
                                  dict(input_tokens=10,cached_input_tokens=15,output_tokens=1),
                                  dict(input_tokens=20,cached_input_tokens=0))):
            def log(event,**kwargs):
                reports.record(self.state,dict(event=event,session="s",turn=str(i),**kwargs),now=100+i)
            log("UserPromptSubmit")
            for item in (usage,dict(input_tokens=20,cached_input_tokens=0,output_tokens=1)):
                log("PreModelRequest")
                log("PostModelRequest",usage=item)
            log("Stop")
            row=reports.recent(self.state)[0]
            self.assertIsNone(row["uncached_share"])
            if i<2:
                self.assertIsNone(row["uncached"])
                self.assertIsNone(row["cached"])
            else:
                self.assertEqual(row["uncached"],40)
                self.assertIsNone(row["out_tokens"])
                self.assertIsNone(row["token_share"])

    def test_request_identifiers(self):
        self.event("UserPromptSubmit")
        for uid in ("r1","r2","r1"):
            self.event("PreModelRequest",request_id=uid)
            self.event("PostModelRequest",usage=dict(request_id=uid,input_tokens=20,cached_input_tokens=10,output_tokens=2))
        self.event("Stop")
        row,=reports.recent(self.state)
        self.assertEqual((row["primary_requests"],row["uncached"],row["out_tokens"]),(2,20,4))

    def test_conflicting_model_request_observations(self):
        self.event("UserPromptSubmit")
        self.event("PreModelRequest",request_id="id")
        for size in (10,12):
            self.event("PostModelRequest",request_id="id",usage=dict(input_tokens=size,cached_input_tokens=5,output_tokens=1))
        self.event("Stop")
        row,=reports.recent(self.state)
        self.assertIsNone(row["primary_requests"])
        self.assertIsNone(row["token_share"])

    def test_duplicated_unpaired_events_are_not_model_counts(self):
        self.event("UserPromptSubmit")
        for _ in range(2):
            self.event("PreModelRequest")
        for _ in range(2):
            self.event("PostModelRequest",usage=dict(input_tokens=20,cached_input_tokens=10,output_tokens=2))
        self.event("Stop")
        row,=reports.recent(self.state)
        self.assertIsNone(row["primary_requests"])
        self.assertIsNone(row["token_share"])
        self.assertIsNone(row["uncached"])

    def test_notice_keeps_share_distinct_from_savings(self):
        self.event("UserPromptSubmit")
        for i in range(38):
            self.event("PreModelRequest")
            self.event("PostModelRequest",usage=dict(input_tokens=995,cached_input_tokens=900,output_tokens=5))
        for i in range(4):
            self.event("PostToolUse",tool_id=str(i),tool=reports.PREFIX+"local_read",
                       response=dict(status="success",delegation_id=str(i),
                                     metrics=dict(inference_started=True,input_tokens=20,output_tokens=9)))
        msg=self.event("Stop",1000)["systemMessage"]
        self.assertEqual(msg,"Accelerator: 4 local tasks completed · 0.3% local token share · savings unknown.")
        row,=reports.recent(self.state)
        self.assertEqual((row["in_tokens"],row["cached"],row["uncached"],row["out_tokens"]),(37810,34200,3610,190))
        self.assertEqual((row["requests"],row["completed_inference"]),(38,4))
        self.assertEqual(row["token_share"],.3)
        self.assertEqual(row["cloud_adjusted_share"],3)
        self.assertIsNone(row["uncached_share"])

    def test_distinct_rejections_partial_calls_and_measurements(self):
        self.event("UserPromptSubmit")
        def log(uid,status,**metrics):
            self.event("PostToolUse",tool_id=uid,tool=reports.PREFIX+"local_read",
                       response=dict(status=status,delegation_id=uid,metrics=metrics))
        log("restricted","rejected",inference_started=False,input_rejected=True)
        log("access","rejected",inference_started=False)
        log("length","partial",inference_started=True)
        log("execution","failed",inference_started=True)
        log("interrupted","cancelled")
        log("limit","timeout")
        log("cache","success",cache_hit=True,inference_started=False)
        log("unknown","success")
        self.event("PostToolUse",tool_id="check",tool=reports.PREFIX+"inspect_workspace",response=dict(passed=False))
        self.event("PostToolUse",tool_id="more",tool=reports.PREFIX+"local_read",response=dict(hits=[],truncated=True))
        msg=self.event("Stop",1000)["systemMessage"]
        self.assertEqual(msg,"Accelerator: 2 rejected · 2 failed · 1 timed out · 1 cancelled · 2 partial.")
        row,=reports.recent(self.state)
        self.assertEqual([row[k] for k in ("input_rejected","denied","partial","failed_inference","cancelled",
                                           "timeout","exact_failed","exact_incomplete","exact")],[1]*9)
        self.assertEqual((row["completed_inference"],row["inference_started"]),(0,2))
        self.assertIsNone(row["token_share"])

    def test_cross_turn_and_conflicting_ids(self):
        self.event("UserPromptSubmit")
        reports.record(self.state,dict(session="hidden-session",turn="different",event="UserPromptSubmit"),100)
        meta=dict(threadId="hidden-session",turnId="different",callId="first")
        meta["x-codex-turn-metadata"]={"turn_id":"hidden-turn"}
        data=bridge.tool_result(dict(status="rejected",delegation_id="test-id",
            metrics=dict(input_rejected=True,inference_started=False)),True)
        reports.capture_error(self.state,meta,"local_read",data)
        del meta["x-codex-turn-metadata"]
        reports.capture_error(self.state,meta,"local_read",data)
        reports.record(self.state,dict(session="hidden-session",turn="different",event="PostToolUse",
            tool=reports.PREFIX+"local_read",tool_id="duplicate",response=data),400)
        first=self.event("Stop",1000)
        second=reports.record(self.state,dict(session="hidden-session",turn="different",event="Stop"),2000)
        self.assertEqual(first["systemMessage"],"Accelerator: No local acceleration used.")
        self.assertEqual(second["systemMessage"],"Accelerator: Input rejected. No local inference.")
        rows=reports.recent(self.state)
        self.assertEqual([(x["calls"],x["input_rejected"],x["denied"]) for x in rows],[(1,1,0),(0,0,0)])

    def test_notice_deterministic_only_and_unavailable(self):
        self.event("UserPromptSubmit")
        self.event("PostToolUse",tool_id="check",tool=reports.PREFIX+"local_read",response=dict(hits=[]))
        self.assertEqual(self.event("Stop",1000)["systemMessage"],"Accelerator: local checks only.")
        terminal=reports.record(self.state,dict(session="hidden-session",turn="missing",event="Stop"),2000)
        self.assertEqual(terminal["systemMessage"],"Accelerator: incomplete observations.")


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
