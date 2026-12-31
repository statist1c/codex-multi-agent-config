"""Production-shaped local_read regression cases. No model or network required."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import manage
import checks
import control
import ollama_bridge as bridge
import reports
from worker import Worker


class Inputs(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base=Path(temp.name).resolve()
        self.root=base/"project"
        self.root.mkdir()
        state=base/"home"/manage.STATE
        state.mkdir(parents=True)
        self.w=Worker(state,dict(workspace=str(self.root),tools=True,mode="max",context=32768,corrections=1))
        self.stop=threading.Event()
        self.deadline=time.monotonic()+30
        def mock(target,field,**options):
            ctx=patch.object(target,field,**options)
            self.addCleanup(ctx.stop)
            return ctx.start()
        self.gen=mock(self.w.api,"generate",return_value=dict(response="ok",done=True,eval_count=3))
        self.verify=mock(self.w.api,"verify")
        mock(self.w.api,"allocate",return_value=0)
        self.resident=mock(self.w.api,"residency",return_value=dict(resident=True,loaded_context=32768))
        self.shell=mock(self.w,"turn",side_effect=AssertionError("unexpected shell"))
        import worker
        self.hardware=mock(worker,"hardware",return_value={})

    def run_task(self,task="Extract the requested values",**kw):
        _,args=bridge.read_request(dict(task=task,cwd=str(self.root),**kw))
        return self.w.execute(args,self.stop)

    def test_javascript_batch_exceeds_old_combined_limit(self):
        names=["sample.js","main.js","app.json"]
        for name,size in zip(names,(5207,41444,1055)):
            end=b'{"version":123}' if name.endswith("json") else b'const endValue = 876;\n'
            block=b"// Ordinary project line with a UTF-8 comment.\n"
            data=(block*((size-len(end))//len(block))).ljust(size-len(end))+end
            (self.root/name).write_bytes(data)
        result=self.run_task(source_files=names)
        self.assertEqual(result["status"],"success",result)
        self.assertTrue(result["metrics"]["inference_started"])
        self.assertEqual(result["metrics"]["evidence_bytes"],47706)
        self.assertEqual(result["metrics"]["source_count"],3)
        self.assertLess(result["metrics"]["estimated_input_tokens"],32768)
        self.gen.assert_called_once()
        data=self.gen.call_args.args[0]
        self.assertFalse(data["truncate"])
        self.assertIn("endValue",data["prompt"])
        self.assertIn("version",data["prompt"])

    def test_formats_unicode_and_count(self):
        names=["build.gradle","build.gradle.kts","startup.kts","gradle.properties","settings.yaml","file.yml",
               "project.toml","example.ini","service.cfg","view.qml","Dockerfile","Makefile","README","app.json","board.ino","main.kt"]
        for name in names:
            (self.root/name).write_bytes("Пример 日本語 🐍".encode("utf-8-sig"))
        result=checks.bounded_files(self.root,names)
        self.assertEqual(len(result),16)
        self.assertEqual(result["view.qml"],"Пример 日本語 🐍")
        self.assertEqual(self.run_task(source_files=names)["status"],"success")
        self.assertRaises(ValueError,checks.bounded_files,self.root,names+["extra.py"])

    def test_streamed_range_and_oversize_recovery(self):
        path=self.root/"ui.qml"
        path.write_bytes(b"// panel configuration\n"*60000+b"property int markerTarget: 487\n")
        key="ui.qml#L60001-L60001"
        self.assertEqual(checks.bounded_files(self.root,[key])[key],"property int markerTarget: 487\n")
        result=self.run_task("What is markerTarget?",source_files=["ui.qml"])
        self.assertEqual(result["status"],"partial",result)
        self.assertTrue(result["metrics"]["incomplete_evidence"])
        self.assertIn("markerTarget: 487",self.gen.call_args.args[0]["prompt"])
        self.assertNotIn(b"markerTarget",(self.w.state/"statistics.sqlite3").read_bytes())
        self.assertRaises(ValueError,checks.bounded_files,self.root,["ui.qml#L60002-L60003"])

    def test_explicit_ranges_whole_or_fail(self):
        (self.root/"large.py").write_bytes(b"print('number')\n"*4000)
        self.w.context=4096
        result=self.run_task(source_files=["large.py#L1-L4000"])
        self.assertEqual(result["metrics"]["failure_kind"],"insufficient_context")
        self.gen.assert_not_called()
        result=self.run_task(source_files=["large.py"])
        self.assertEqual(result["status"],"partial",result)
        self.assertIn("#L",self.gen.call_args.args[0]["prompt"])

    def test_rejected_input_reasons_and_no_retry(self):
        for name,data,reason in [
            ("bad.xml",b"bad\0","unsupported_format"),("bad.ts",b"\xff","unsupported_format"),
            ("unknown.odd",b"x","unsupported_format"),("secrets.json",b"{}","sensitive_file"),
            ("local.properties",b"sdk.dir=hidden","sensitive_file"),("file.ini",b"api_key=hidden","sensitive_content"),
            ("key.properties",b"alias=x","sensitive_file"),("app.json",b'{"password": "do-not-read"}',"sensitive_content"),
            ("bad.py",b"","missing_evidence"),("large.log",b"a"*((1<<20)+1),"input_too_large")]:
            with self.subTest(name=name):
                (self.root/name).write_bytes(data)
                result=self.run_task(source_files=[name])
                self.assertEqual(result["metrics"]["failure_kind"],reason,result)
                self.assertFalse(result["metrics"]["inference_started"])
        for bad in ("not-found.py","../escape.py",str(self.root/"bad.py")):
            self.assertEqual(self.run_task(source_files=[bad])["metrics"]["failure_kind"],"invalid_path")
        (self.root/"folder.py").mkdir()
        self.assertEqual(self.run_task(source_files=["folder.py"])["metrics"]["failure_kind"],"invalid_file_type")
        os.link(self.root/"bad.py",self.root/"other.py")
        self.assertEqual(self.run_task(source_files=["bad.py"])["metrics"]["failure_kind"],"unsafe_link")
        self.gen.assert_not_called()
        self.shell.assert_not_called()

    def test_missing_omitted_empty_and_named(self):
        for args in ({},dict(source_files=[])):
            result=self.run_task("Audit this repository and identify callers",**args)
            self.assertEqual(result["metrics"]["failure_kind"],"missing_evidence")
        for task in ("Where is the login handler?", "Read Makefile and example.ini", "Trace this module"):
            self.assertEqual(self.run_task(task)["metrics"]["failure_kind"],"missing_evidence")
        self.gen.assert_not_called()
        self.assertEqual(self.run_task("Write a function adding two integers",source_files=[])["status"],"success")
        self.assertEqual(self.run_task("Translate Hello to French")["status"],"success")
        (self.root/"a.py").write_text("print(1)")
        self.assertEqual(self.run_task("Review a.py",source_files=["a.py"])["status"],"success")

    def test_nested_read_respects_root_and_approved_tests(self):
        folder=self.root/"nested"
        folder.mkdir()
        (folder/"a.py").write_text("print(1)")
        args=dict(cwd=str(folder),operation="profile",profile="unittest")
        scoped=self.w.for_request(args)
        self.assertEqual(scoped.request_root,self.root)
        self.assertRaises(control.Denied,scoped.inspect,args,self.stop)
        self.assertTrue(scoped.inspect(dict(cwd=str(folder),path="a.py",operation="syntax"),self.stop)["passed"])
        self.assertRaises(control.Denied,self.w.directory,dict(cwd=str(folder),sandbox="workspace-write"))
        self.assertRaises(control.Denied,self.w.directory,dict(cwd=str(self.root.parent)))
        self.assertRaises(ValueError,bridge.read_request,dict(operation="search",query="x",sandbox="workspace-write"))

    def test_search_pages_and_large_file(self):
        (self.root/"build").mkdir()
        (self.root/"build"/"artifact.js").write_text("MATCH")
        (self.root/"binary.py").write_bytes(b"MATCH\n\x00")
        (self.root/"big.js").write_bytes(b"// filler\n"*110000+(b"prefix"*50+b"Match needle\n")*35+b"tail\n")
        def page(offset=0):
            return checks.search(self.root,"match",self.stop,self.deadline,offset,True,1)
        result=page()
        first=result["hits"][0]
        self.assertEqual(first[:2],["big.js",110001])
        self.assertIn("Match",first[2])
        self.assertEqual(first[3][0][0],110000)
        self.assertEqual(first[3][1][0],110002)
        numbers=[]
        while True:
            numbers.extend(h[1] for h in result["hits"])
            self.assertLess(len(json.dumps(result)),10000)
            if "next_offset" not in result:
                break
            result=page(result["next_offset"])
        self.assertEqual(numbers,list(range(110001,110036)))
        self.assertEqual(result["skipped"],1)
        self.assertTrue(result["incomplete"])
        self.assertFalse(checks.search(self.root,"match",self.stop,self.deadline)["hits"])

    def test_cancel_deadline_and_settings_change(self):
        (self.root/"a.py").write_text("pass\n")
        self.assertRaises(TimeoutError,checks.search,self.root,"a",self.stop,0)
        self.assertRaises(TimeoutError,checks.bounded_files,self.root,["a.py"],self.stop,0)
        self.stop.set()
        self.assertEqual(self.run_task(source_files=["a.py"])["status"],"cancelled")
        self.gen.assert_not_called()
        self.stop.clear()
        self.gen.side_effect=TimeoutError()
        result=self.run_task(source_files=[])
        self.assertEqual(result["status"],"timeout")
        self.assertIsNone(result["metrics"]["inference_started"])
        self.gen.side_effect=None
        with patch.object(self.w,"current",side_effect=[None,None,ValueError("Settings changed")]):
            result=self.run_task(source_files=[])
            self.assertEqual(result["status"],"failed")

    def test_output_budget_retry_and_complete_draft(self):
        full="def example():\n"+"    pass\n"*1300
        self.gen.side_effect=[dict(response="def exam",done_reason="length",eval_count=100),
                              dict(response=full,done_reason="stop",eval_count=900,thinking="hidden")]
        result=self.run_task("Draft a complete Python function",source_files=[])
        self.assertEqual(result["status"],"success",result["metrics"])
        self.assertEqual(result["summary"],full.strip())
        self.assertEqual(result["metrics"]["output_tokens"],1000)
        self.assertNotIn("reasoning_tokens",result["metrics"])
        first,last=[c.args[0] for c in self.gen.call_args_list]
        self.assertNotIn("omit imports",first["prompt"])
        self.assertGreater(last["options"]["num_predict"],first["options"]["num_predict"])
        self.assertLessEqual(last["options"]["num_predict"],last["options"]["num_ctx"])
        self.assertNotIn(b"hidden",(self.w.state/"statistics.sqlite3").read_bytes())

    def test_empty_and_repeated_file(self):
        (self.root/"blank.py").write_text("  \n")
        (self.root/"real.py").write_text("alpha = 2\nbeta = 3\ngamma = 4\n")
        with patch.object(checks,"lines",wraps=checks.lines) as scan:
            result=self.run_task(source_files=["real.py#L1-L1","blank.py","real.py#L3-L3"])
        self.assertEqual(scan.call_count,2)
        self.assertEqual(result["status"],"partial")
        self.assertIn("gamma = 4",self.gen.call_args.args[0]["prompt"])
        self.assertTrue(self.run_task(source_files=["blank.py"])["metrics"]["input_rejected"])
        self.gen.assert_called_once()

    def test_unindexed_objective(self):
        (self.root/"parcel.py").write_text("def parcel_limit(): return 42\n")
        self.w.values.update(auto_model=True,indexes={str(self.root):True})
        with patch("retrieval.query",side_effect=AssertionError("unexpected index")):
            result=self.run_task("Trace parcel_limit in this repository. Propose a file scope.")
        self.assertEqual(result["status"],"success",result)
        self.assertIn("return 42",self.gen.call_args.args[0]["prompt"])
        self.assertEqual(self.resident.call_count,1)
        self.assertTrue(self.run_task("Trace parcel_limit",source_files=[])["metrics"]["input_rejected"])
        self.gen.assert_called_once()

    def test_discovery_coverage(self):
        for i in range(10):
            (self.root/f"module{i}.py").write_text(f"parcel_limit = {i}\n")
        result=self.run_task("Trace parcel_limit in this project")
        self.assertEqual(result["status"],"partial")
        self.assertTrue(result["metrics"]["incomplete_evidence"])
        self.assertEqual(result["metrics"]["source_count"],8)

    def test_correction_timeout_does_not_report_first_totals(self):
        self.gen.side_effect=[dict(response="half",done_reason="length",eval_count=20,prompt_eval_count=50),TimeoutError()]
        result=self.run_task("Draft a function",source_files=[])
        self.assertEqual(result["status"],"timeout")
        self.assertEqual(self.gen.call_count,2)
        for key in ("input_tokens","output_tokens"):
            self.assertIsNone(result["metrics"].get(key))

    def test_optional_housekeeping(self):
        self.w.values["mode"]="local-first"
        self.resident.side_effect=[dict(resident=True,loaded_context=32768),OSError("cleanup")]
        result=self.run_task("Give a short answer",source_files=[])
        self.assertEqual(result["status"],"success",result)
        self.assertTrue(result["metrics"]["residency_warning"])

    def test_housekeeping_never_swallows_cancellation_or_required_placement(self):
        self.w.values["mode"]="local-first"
        for error,status in ((InterruptedError(),"cancelled"),(TimeoutError(),"success")):
            self.resident.side_effect=[dict(resident=True,loaded_context=32768),error]
            self.assertEqual(self.run_task(source_files=[])["status"],status)
        self.w.values["cpu"]=False
        self.resident.side_effect=[dict(resident=True,loaded_context=32768,cpu_offload=False),TimeoutError()]
        self.assertNotEqual(self.run_task(source_files=[])["status"],"success")

    def test_model_capacity_and_pressure(self):
        def verify(model,reasoning,metrics,identity):
            metrics["server_context"]=8192
        self.verify.side_effect=verify
        result=self.run_task(source_files=[],category="coding")
        self.assertEqual(result["metrics"]["context"],8192)
        self.assertEqual(self.gen.call_args.args[0]["options"]["num_ctx"],8192)
        self.hardware.return_value={"ram_free_mib":1024}
        self.assertEqual(self.run_task(source_files=[])["metrics"]["failure_kind"],"resource_pressure")
        self.verify.side_effect=ValueError("Local model absent")
        self.assertEqual(self.run_task(source_files=[])["metrics"]["failure_kind"],"model_unavailable")
        self.gen.assert_called_once()

    def test_partial_generation_and_missing_counts(self):
        self.gen.side_effect=[dict(response="half",done_reason="length",eval_count=2048),
                              dict(response="",done_reason="length")]
        result=self.run_task("Give a short answer",source_files=[])
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["summary"],"half")
        self.assertNotIn("output_tokens",result["metrics"])
        self.assertEqual(result["metrics"]["failure_kind"],"incomplete_generation")
        self.assertEqual(self.gen.call_count,2)

    def test_search_new_schema_and_timeout_during_read(self):
        (self.root/"test.md").write_text("matched")
        args=dict(operation="search",query="MATCHED",ignore_case=True,surrounding=1,offset=0)
        self.assertEqual(bridge.read_request(args),("inspect_workspace",args))
        with patch.object(checks,"lines",side_effect=TimeoutError()):
            self.assertRaises(TimeoutError,checks.search,self.root,"a",self.stop,self.deadline)
        with patch.object(checks,"lines",side_effect=InterruptedError()):
            self.assertRaises(InterruptedError,checks.search,self.root,"a",self.stop,self.deadline)

    def test_unobserved_tokens_and_deterministic_reports(self):
        row={k:0 for k in reports.COUNTS}
        for n,data in enumerate([dict(hits=[]),dict(status="failed",metrics={"inference_started":False}),
                                 dict(status="success",metrics={"inference_started":True})]):
            reports.tool_event(row,dict(tool=reports.PREFIX+"local_read",tool_id=str(n),response=data))
        self.assertEqual([row[k] for k in ("exact","failed","success","inference_started","no_inference","missing_local")],[1]*6)

    def fixture(self,name,text):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text,encoding="utf-8")
        return name

    def test_runtime_header_ranges_and_schema(self):
        src=("function load(token){\n"
             "  fetch('/action',{headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'}});\n"
             "  const h={Authorization: \"Bearer \" + auth.accessToken};\n"
             "  return h;\n}\n")
        page=self.fixture("view.html",src)
        result=self.run_task("Inspect all three sections",source_files=[
            page+"#L1-L2",page+"#L3-L3",page+"#L4-L5"])
        self.assertEqual(result["status"],"success")
        self.assertEqual(result["metrics"]["source_count"],3)
        self.gen.assert_called_once()
        docs={"usage.md":"Example header\nAuthorization: 'Bearer ' + token\n",
              "schema.json":'{"properties":{"token":{"type":"string"},"password":{"type":"string"}}}',
              "config.json":'{"api_key":"${SERVICE_KEY}","token":"${TOKEN}"}',
              "mock.ts":"const headers = {'Authorization': 'Bearer ' + token};",
              "auth.py":'token = os.getenv("ACCESS_TOKEN")'}
        evidence=checks.bounded_files(self.root,[self.fixture(k,v) for k,v in docs.items()])
        self.assertEqual({k:v.replace("\r\n","\n") for k,v in evidence.items()},docs)

    def test_runtime_header_does_not_exempt_literals(self):
        for i,text in enumerate((
                "Authorization:'Bearer fixture-literal'",
                "Authorization:'Bearer '+token+'fixture-literal'",
                "Authorization:'Bearer '+token || 'fixture-literal'",
                "Authorization:'Bearer '+token, password:'fixture-literal'",
                "Authorization:'Bearer '+token}\nconst token='fixture-literal'",
                "Authorization:'Bearer '+token, next:'sk-"+"a"*20+"'",
                "Authorization:'Bearer '+token, next:'https://demo:fixture@example.invalid'")):
            name=self.fixture(f"case{i}.js","// safe range\n"+text)
            with self.assertRaises(checks.SourceIssue):
                checks.bounded_files(self.root,[name+"#L1-L1"])
        for text in ('{"token":"${TOKEN}more"}','{"api_key":"${KEY:-fallback}"}',
                     '{"token":{"type":"string","default":"literal"}}',
                     '{"token":"${TOKEN}","password":"literal"}',
                     '{"Authorization":"Bearer fixture-literal"}'):
            with self.assertRaises(checks.SourceIssue):
                checks.bounded_files(self.root,[self.fixture("config.json",text)])
        self.gen.assert_not_called()

    def test_explicit_workflow_and_implementation_sources(self):
        names=[self.fixture("apps/sys_monitor/main.js","export class Main {}\n"*360)+"#L205-L350",
               self.fixture("apps/sys_monitor/app.json",'{"name":"Sample"}'),
               self.fixture("package.json",'{"version":"1"}'),
               self.fixture(".github/workflows/tests.yml","permissions:\n  id-token: write\n"
                            "env:\n  API_TOKEN: "+chr(36)+"{{ secrets.CI_KEY }}\n"),
               self.fixture("README.md","Instructions\n"*72)+"#L1-L70"]
        result=self.run_task("Inspect the supplied files",source_files=names)
        self.assertEqual(result["status"],"success",result)
        self.assertEqual(result["metrics"]["source_count"],5)
        self.assertIn("id-token",self.gen.call_args.args[0]["prompt"])
        self.assertIn("workflow",self.gen.call_args.args[0]["prompt"])
        cases={"auth/Token.kt":"fun consume(token: String) = token.length",
               "src/auth.py":"def authenticate(token): return bool(token)",
               "signing.gradle.kts":'val storePassword = System.getenv("STORE_PASS")',
               "scripts/token.kts":"fun parse(token: String): Int = token.length",
               "generated/auth.js":"export const parse = token => token.length",
               "vendor/board/token_parser.h":"int read_token(void);",
               "build/generated/Signing.java":"public class Signing {}",
               "src/build/schema.ts":"export type Item = number",
               "board/target/init.c":"void init(void) {}",
               "gradle.properties":"org.gradle.jvmargs=-Xmx512m"}
        additional=[self.fixture(k,v) for k,v in cases.items()]
        self.assertEqual(checks.bounded_files(self.root,additional),cases)
        self.assertFalse(checks.search(self.root,"read_token",self.stop,self.deadline)["hits"])

    def test_skipped_sources_explicit_partial_no_content_leak(self):
        good=self.fixture("src/token.js","export const item = 54;")
        bad=self.fixture("auth.py",'def test(): pass\nTOKEN = "fixture-never-send"\n')
        result=self.run_task("Summarize available code",source_files=[good,bad+"#L1-L1",".ssh/config","dist/a.map"])
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["metrics"]["skipped_sources"],[
            [2,"sensitive_content"],[3,"restricted_location"],[4,"generated_artifact"]])
        self.assertEqual(result["metrics"]["source_count"],1)
        self.gen.assert_called_once()
        prompt=self.gen.call_args.args[0]["prompt"]
        self.assertIn("Incomplete evidence",prompt)
        self.assertIn("item = 54",prompt)
        import outcomes
        item=outcomes.timeline(self.w.state)["recent"][0]
        self.assertEqual(item["skipped_sources"],result["metrics"]["skipped_sources"])
        for text in ("fixture-never-send","def test","auth.py",".ssh"):
            self.assertNotIn(text,repr(item))
            self.assertNotIn(text,prompt)
            self.assertNotIn(text,repr(result))
            self.assertNotIn(text.encode(),(self.w.state/"statistics.sqlite3").read_bytes())

    def test_restricted_paths_and_material_are_not_grants(self):
        for kind,names in {
            "restricted_location":[".git/config",".codex/notes.py",".github/private/settings.yml",
                                   ".github/workflows/.hidden.yml",".github/workflows/foo.py",".ssh/id_rsa"],
            "sensitive_file":["auth.json","android/key.properties","token.json","credentials.py",".env.local",
                              "auth/secret.ts","keys/private_key.h","signing.jks","deploy.pem"],
            "generated_artifact":["vendor/bundle.min.js","build/output.json","dist/app.apk"]}.items():
            for name in names:
                result=self.run_task(source_files=[name])
                self.assertEqual(result["metrics"]["failure_kind"],kind,name)
                self.assertTrue(result["metrics"]["input_rejected"])
                self.assertNotIn("denied",result["metrics"])
        for name,value in (("app.kt",'val apiKey = "sample-value"'),
                           ("generated/auth.js",'const token = "fixture-not-a-variable"'),
                           (".github/workflows/ci.yml","token: "+chr(36)+"{{ secrets.ID }}-embedded-value"),
                           ("signing.gradle.kts",'val storePassword = "sample-pass"'),
                           ("settings.ini","secret=example"),("vendor/header.h","-----BEGIN "+"PRIVATE KEY-----")):
            result=self.run_task(source_files=[self.fixture(name,value)])
            self.assertEqual(result["metrics"]["failure_kind"],"sensitive_content",name)
        with patch.object(checks,"source",side_effect=PermissionError()):
            result=self.run_task(source_files=["a.py"])
            self.assertTrue(result["metrics"]["denied"])
            self.assertNotIn("input_rejected",result["metrics"])
        self.gen.assert_not_called()

    def test_actual_bridge_rejected_input_uses_no_inference(self):
        server=bridge.Server(self.w)
        result=server.call(bridge.READ,dict(task="Read the file",cwd=str(self.root),source_files=["auth.json"]),self.stop)
        self.assertTrue(result["isError"])
        data=result["structuredContent"]
        self.assertEqual(data["status"],"rejected")
        self.assertTrue(data["metrics"]["input_rejected"])
        self.assertEqual(data["metrics"]["failure_kind"],"sensitive_file")
        self.assertFalse(data["metrics"]["inference_started"])
        self.gen.assert_not_called()

    def test_empty_skips_and_unsafe_scope_do_not_run(self):
        self.fixture("allowed.py","pass")
        for bad in ("../escape.py","/absolute.py"):
            result=self.run_task(source_files=["allowed.py",bad])
            self.assertEqual(result["metrics"]["failure_kind"],"invalid_path")
        self.gen.assert_not_called()
