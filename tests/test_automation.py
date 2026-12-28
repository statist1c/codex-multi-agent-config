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
        self.assertFalse(self.ui.permission(w,"toggle",data))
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
