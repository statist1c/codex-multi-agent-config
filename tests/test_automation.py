"""Isolated product automation contracts. Never touch the active profile."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import manage
import control
import panel
import profiles
import projects
from worker import Worker


class Cases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Automation тест ")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.state=self.root/"home"/manage.STATE
        self.state.mkdir(parents=True)
        self.project=self.root/"app"
        self.project.mkdir()
        self.path=str(self.project)
        self.ui=panel.Panel(self.state)

    def save(self, action, **data):
        control.save(self.state,control.load(self.state)[1],action,data)
        return control.load(self.state)[0]

    def test_inventory_no_grant_and_move(self):
        with patch("projects.metadata",return_value=[(self.path,1),(self.path,2)]):
            found,_=projects.inventory(self.state,None)
        self.assertEqual(len(found),1)
        self.assertEqual(self.ui.worker()[0].projects,{})
        self.save("add",path=self.path)
        self.project.rename(self.root/"moved")
        self.assertFalse(self.ui.worker()[0].projects)
        self.project.mkdir()
        self.assertFalse(self.ui.worker()[0].projects)
        self.assertRaises(ValueError,self.save,"toggle",paths=[self.path],enabled=True)
        self.save("remove",path=self.path)

    def test_fallback(self):
        projects.observe(self.state,self.path)
        with patch("projects.metadata",side_effect=ValueError()):
            found,source=projects.inventory(self.state,None)
        self.assertIn(self.project,found)
        self.assertIn("unavailable",source)

    def test_test_metadata(self):
        (self.project/"readme.md").touch()
        self.assertEqual(profiles.detect(self.project)["recommended"],[])
        (self.project/"test_sample.py").write_text("import unittest\nimport pytest")
        (self.project/"package.json").write_text('{"scripts":{"test":"vitest run"}}')
        (self.project/"build.gradle.kts").write_text("com.android.application")
        (self.project/("gradlew.bat" if profiles.WINDOWS else "gradlew")).touch()
        (self.project/"CMakeLists.txt").write_text("enable_testing()")
        (self.project/"Cargo.toml").touch()
        (self.project/"test.Tests.ps1").touch()
        (self.project/"App.Tests.csproj").touch()
        self.assertEqual(set(profiles.detect(self.project)["recommended"]),
            {"unittest","pytest","vitest","android-build","android-test","cmake","ctest","cargo","pester","dotnet"})
        self.assertEqual(set(profiles.detect(manage.ROOT)["recommended"]),{"unittest"})

    def test_changed_behavior_reapproval(self):
        file=self.project/"package.json"
        file.write_text('{"scripts":{"test":"node test.js"}}')
        report=profiles.detect(self.project)
        self.save("add",path=self.path,profiles=["npm"],fingerprint=report["fingerprint"])
        def effective():
            return self.ui.worker()[0].for_request(dict(cwd=self.path,operation="profile")).profiles[self.path]
        self.assertEqual(effective(),["npm"])
        file.write_text('{"scripts":{"test":"node changed.js"}}')
        self.assertEqual(effective(),[])
        changes=dict(path=self.path,enabled=True,write=False,profiles=["npm"],overrides={},profile_mode="disabled")
        self.save("project",**changes)
        self.assertEqual(effective(),[])
        changes["profile_mode"]="manual"
        self.save("project",**changes)
        self.assertEqual(effective(),["npm"])
        self.save("project",**changes,denied=["npm"])
        self.assertEqual(effective(),[])

    def test_ordinary_switch_and_model_bypass(self):
        self.save("add",path=self.path)
        w,revision=self.ui.worker()
        data=dict(paths=[self.path],enabled=False)
        self.assertIn(self.path,self.ui.permission(w,"toggle",data))
        self.assertRaises(ValueError,self.ui.perform,dict(action="toggle",revision=revision,changes=data,confirmed=True),embedded=True)
        self.save("toggle",**data)
        self.assertFalse(self.ui.status(self.path)["enabled"])
        self.save("toggle",paths=[self.path],enabled=True)
        self.assertTrue(self.ui.status(self.path)["enabled"])
        msg=self.ui.permission(w,"project",dict(path=self.path,write=True))
        self.assertIn(self.path,msg)
        self.assertNotIn("reasoning",msg)

class Live(unittest.TestCase):
    def test_activity_cross_connection_cancel_and_minimisation(self):
        import outcomes, threading
        with tempfile.TemporaryDirectory() as d:
            state=Path(d).resolve()
            work=outcomes.Activity(state,threading.Event(),dict(delegation_id="abc",task="private",model="model"))
            work.stage("Generating")
            self.assertNotIn("private",json.dumps(outcomes.timeline(state)))
            outcomes.cancel_task(state,"abc")
            work.stage("Verifying")
            self.assertTrue(work.is_set())
            work.close()
            self.assertFalse(outcomes.timeline(state)["active"])
            with self.assertRaises(ValueError):
                outcomes.cancel_task(state,"abc")

    def test_pause_does_not_disable_exact_work(self):
        import outcomes
        for changes in (dict(mode="cloud"),dict(performance="gaming"),dict(paused_inference=True)):
            with self.assertRaises(ValueError):
                control.admission(changes)
            with tempfile.TemporaryDirectory() as d:
                w=Worker(Path(d),dict(tools=True,**changes))
                self.assertEqual("deterministic",outcomes.guidance(w,complexity="exact")["recommendation"])
                self.assertEqual("primary",outcomes.guidance(w)["recommendation"])

class Placement(Cases):
    def test_device_policy(self):
        import service
        w=Worker(self.state,dict(cpu=False))
        with self.assertRaises(ValueError):
            service.permitted(w,dict(resident=True,gpu_offload=True,cpu_offload=True))
        service.permitted(w,dict(resident=True,gpu_offload=True,cpu_offload=False))
        w.values.update(cpu=True,gpu=False)
        with patch("service.ownership",return_value=None),self.assertRaises(ValueError):
            service.permitted(w)
        w.values.update(cpu=False)
        with self.assertRaises(ValueError):
            control.admission(w.values)

    @patch("panel.updates.schedule")
    @patch("panel.hardware",return_value={"ram_mib":1024})
    @patch("panel.service.online",return_value=None)
    def test_dashboard_delta_and_reopen(self, online, hardware, schedule):
        self.save("settings",discovery=False,tools=False,timeout=420)
        self.save("add",path=self.path)
        before=self.ui.snapshot()
        self.assertEqual(before["projects"][0]["effective_settings"]["tools"],False)
        self.assertEqual(before["settings"]["timeout"],420)
        req=dict(action="poll",revision=before["revision"])
        with patch.object(self.ui,"snapshot",side_effect=AssertionError("unexpected full refresh")):
            for tab,field in [("Overview","hardware"),("Hardware","tasks"),("Settings","installed"),
                              ("Statistics","stats"),("Maintenance","updates"),("Activity","timeline"),
                              ("Projects","project_ticks")]:
                delta=self.ui.perform(dict(req,tab=tab))
                self.assertIn(field,delta)
                self.assertNotIn("models",delta)
        self.assertEqual(schedule.call_count,8)
        self.assertEqual(hardware.call_count,3)
        remember=dict(action="remember-tab",tab="Settings")
        self.assertRaises(ValueError,self.ui.perform,remember,embedded=True)
        self.ui.perform(dict(remember,ui=self.ui.ui_key),embedded=True)
        self.assertRaises(ValueError,self.ui.perform,dict(remember,tab="../config.toml"))
        self.assertEqual(panel.Panel(self.state).snapshot()["landing"],"Settings")
        self.save("settings",timeout=421)
        current=self.ui.perform(dict(req,tab="Settings"))["snapshot"]
        self.assertEqual(current["settings"]["timeout"],421)
        with self.assertRaisesRegex(ValueError,"Stale settings"):
            self.ui.perform(dict(req,action="settings",changes={"timeout":300}))

    def test_advanced_settings(self):
        for k,bad in [("host","https://example.com"),("models_dir","relative"),("codex","other"),
                      ("windows_sandbox","none"),("refresh",0),("cpu",1)]:
            with self.assertRaises(ValueError):
                self.save("settings",**{k:bad})
        values=self.save("settings",host="http://127.0.0.1:12345",models_dir=self.path,cpu=False,
                         theme="dark",performance="gaming",timeout=30)
        self.assertEqual(Worker(self.state,values).api.port,12345)
        self.assertTrue(values["previous_preferences"]["cpu"])
        self.assertEqual(values["before_gaming"],"custom")
        for key in control.GLOBAL:
            self.assertIn(key,panel.html(),key)

    def test_stale_benchmark_refused(self):
        import service
        w=Worker(self.state,{})
        row=dict(id="id",suite="complete",config=dict(model=w.model,model_digest="old"),at=1,samples=[{}]*5)
        with patch("service.history",return_value=[row]),self.assertRaises(ValueError):
            service.recommendation(w,"id")

class LocalFirst(unittest.TestCase):
    def test_files(self):
        import checks,os
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            file=root/"read me тест.txt"
            file.write_text("test",encoding="utf-8")
            self.assertEqual(checks.bounded_files(root,[file.name,file.name]),{file.name:"test"})
            for value in ("../escape.txt",str(file),".env","auth.json","secret.pem",".ssh/id.txt"):
                self.assertRaises(ValueError,checks.bounded_files,root,[value])
            file.write_bytes(b"a"*32769)
            self.assertEqual(len(checks.bounded_files(root,[file.name])[file.name]),32769)
            file.write_bytes(b"abc")
            os.link(file,root/"other.txt")
            self.assertRaises(ValueError,checks.bounded_files,root,[file.name])

    def test_local_first_no_shell(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            state=root/"home"/"bridge"
            state.mkdir(parents=True)
            project=root/"scratch"
            project.mkdir()
            w=Worker(state,dict(workspace=str(project),allow_write=True,mode="local-first",tools=True))
            args=dict(cwd=str(project),task="private",source_files=[],category="docs",verify="exact",target="ok")
            with patch.object(w,"turn",side_effect=AssertionError),patch.object(w.api,"verify"),patch.object(
                w.api,"residency",return_value=dict(resident=True,loaded_context=32768)),patch.object(
                w.api,"generate",return_value=dict(response="ok",eval_count=1)) as generate,patch("worker.hardware",return_value={}):
                self.assertEqual(w.execute(args,threading.Event())["status"],"verified")
                self.assertEqual(generate.call_args.args[0]["options"]["num_ctx"],8192)
                for bad in (dict(sandbox="workspace-write"),dict(session="foo"),dict(verify="tests")):
                    self.assertEqual(w.execute(dict(args,**bad),threading.Event())["status"],"failed")
                generate.assert_called_once()
            self.assertNotIn(b"private",(state/"statistics.sqlite3").read_bytes())

    def test_scoped_bounded_modes_and_corrections(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            project=root/"scratch"
            state=root/"home"/"bridge"
            project.mkdir()
            state.mkdir(parents=True)
            args=dict(cwd=str(project),task="brief",source_files=[],category="tests")
            for mode in ("auto","smart","max","hybrid","local-first","cloud"):
                with self.subTest(mode=mode):
                    prefs=dict(workspace=str(project),mode="smart",tools=True,corrections=1,
                               project_settings={str(project):dict(mode=mode,reasoning="medium")})
                    w=Worker(state,prefs).for_request(args)
                    self.assertEqual(w.values["mode"],mode)
                    with patch.object(w,"turn",side_effect=AssertionError),patch.object(w.api,"verify"),patch.object(
                        w.api,"residency",return_value=dict(resident=True,loaded_context=32768)),patch.object(
                        w.api,"generate") as gen,patch("worker.hardware",return_value={}):
                        gen.side_effect=[dict(response="",done_reason="length",eval_count=1024),
                                         dict(response="ok",eval_count=3)]
                        result=w.execute(args,threading.Event())
                        if mode=="cloud":
                            gen.assert_not_called()
                            self.assertEqual(result["status"],"failed")
                            continue
                        self.assertEqual(result["status"],"success",result)
                        self.assertEqual(result["metrics"]["output_tokens"],1027)
                        self.assertEqual(result["metrics"]["retries"],1)
                        self.assertEqual(gen.call_count,2)
                        self.assertEqual(gen.call_args.args[0]["think"],"medium")
                        self.assertEqual(gen.call_args.args[0]["options"]["num_predict"],8192)
                        gen.side_effect=[dict(response="bad"),dict(response="ok")]
                        result=w.execute(dict(args,verify="exact",target="ok"),threading.Event())
                        self.assertEqual(result["status"],"verified")
                        gen.reset_mock()
                        w.tools=False
                        self.assertEqual(w.execute(args,threading.Event())["status"],"failed")
                        gen.assert_not_called()

    def test_log_ids_differ_from_lines(self):
        import checks,threading,time
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"file"
            p.write_text("id=9 ERROR ms=1\nid=15 ERROR ms=2")
            r=checks.summarize(p,"ERROR","ms",threading.Event(),time.monotonic()+1)
            self.assertEqual((r["first_id"],r["last_id"],r["total"]),("9","15",3))

    def test_legacy_rollback(self):
        for mode in ("auto","local-first","cloud"):
            prefs=dict(mode=mode,enabled=True,revision="x",profiles={"p":["unittest"]},
                       project_settings={"p":{"mode":"local-first"}})
            raw=control.compatible(prefs)
            self.assertFalse(raw["enabled"] or raw["profiles"])
            self.assertEqual(raw["mode"],"smart")
            self.assertEqual(raw["project_settings"]["p"]["mode"],"smart")
            self.assertEqual(control.unpack(raw.copy()),prefs)
            self.assertFalse(control.unpack(dict(raw,revision="y"))["enabled"])

    def test_policy_match(self):
        self.assertEqual(control.ROUTING,Path("AGENTS.smart.md").read_text(encoding="utf-8").strip())
