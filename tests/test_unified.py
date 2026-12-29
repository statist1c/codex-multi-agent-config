"""Isolated product contracts. No real user config or network calls."""
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import integrate
import unified
import control
import devices
import manage
import outcomes
import panel
import local
import updates
import sync
from storage import encode, digest, read, replace
from worker import usage, Worker


class Home(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="cla тест ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root/"home"
        self.state = self.home/manage.STATE
        self.state.mkdir(parents=True)
        self.base = self.root/"app"
        self.base.mkdir()
        self.settings = self.state/"settings.json"
        self.config = self.home/"config.toml"
        self.config.write_bytes(b'model="retained"\n[mcp_servers.extra]\ncommand="keep"\n')

    def fake_activation(self, home, source):
        if control.LOCAL_PLUGIN in manage.config(read(self.config)).get("plugins",{}):
            return
        self.config.write_bytes(self.config.read_bytes()+f'\n[plugins."{control.LOCAL_PLUGIN}"]\nenabled=true\n'.encode())

    def deploy(self, action="install"):
        with patch.object(integrate, "activate", self.fake_activation):
            integrate.apply(self.home, self.base, action)


class Product(Home):
    def test_manifest(self):
        sync.sync()
        files = json.loads((sync.PLUGIN/"bridge-files.json").read_bytes())
        self.assertEqual(set(files), set(manage.MODULES))
        self.assertFalse((sync.PLUGIN/"runtime").exists())

    def test_missing_damaged_duplicate_and_valid(self):
        cache = self.home/"plugins/cache"/integrate.MARKET/sync.PLUGIN.name/integrate.VERSION
        shutil.copytree(sync.PLUGIN, cache)
        adapter = cache/"bootstrap.py"
        def locked():
            p = subprocess.run([sys.executable,"-I","-B","-S",str(adapter)],
                    input=b'{"id":1,"method":"tools/list"}\n',capture_output=True,check=True,timeout=10)
            self.assertEqual([x["name"] for x in json.loads(p.stdout)["result"]["tools"]],["get_accelerator_status"])
        locked()
        self.deploy()
        integrate.smoke(self.home, adapter)
        config = self.config.read_bytes()
        self.config.write_bytes(config+b'\n[mcp_servers.ollama_bridge]\ncommand="extra"\n')
        locked()
        self.config.write_bytes(config)
        (self.state/"worker.py").write_bytes(b"raise AssertionError()")
        locked()
        self.deploy("repair")
        integrate.smoke(self.home,adapter)
        owner = json.loads(read(self.home/manage.OWNER))
        owner["versions"]["protocol"] = 99
        replace(self.home/manage.OWNER,encode(owner))
        locked()

    def test_protect_configuration_on_failed_activation(self):
        initial = read(self.config)
        with patch.object(integrate,"activate",side_effect=ValueError("test")), self.assertRaises(ValueError):
            integrate.apply(self.home,self.base,"install")
        self.assertEqual(read(self.config),initial)
        self.assertIsNone(read(self.settings))
        self.assertIsNone(read(self.home/manage.OWNER))

    def test_unmanaged_and_conflicting(self):
        self.fake_activation(None,None)
        self.assertRaises(ValueError,self.deploy)
        for name in ("../personal", "personal", "plugins/codex-local-accelerator/../../outside"):
            self.assertRaises(ValueError,unified.target,self.base,name)

    def test_direct_snapshot_blocks_later_edits(self):
        block = manage.block("config.toml",'[mcp_servers.ollama_bridge]\ncommand="legacy"')
        initial = read(self.config)
        replace(self.config,initial+block)
        replace(self.settings,encode(control.DEFAULTS))
        instructions = manage.block("AGENTS.md","old directions")
        replace(self.home/"AGENTS.md",b"keep"+instructions)
        replace(self.home/manage.OWNER,encode(dict(blocks={"config.toml":block.decode(),"AGENTS.md":instructions.decode()},absent=[],
                                                  owned={control.SETTINGS:digest(read(self.settings))})))
        before = {name:read(self.home/name) for name in integrate.FILES}
        self.deploy()
        self.assertIn(b"Smart hybrid 2.5",read(self.home/"AGENTS.md"))
        active = read(self.config)
        replace(self.config,active+b"# later\n")
        self.assertRaises(ValueError,self.deploy,"rollback")
        replace(self.config,active)
        with patch.object(integrate,"uninstall_plugin",lambda home:replace(self.config,initial)):
            self.deploy("rollback")
        self.assertEqual(before,{name:read(self.home/name) for name in integrate.FILES})

    def test_keep_statistics_and_unrelated_files(self):
        config = read(self.config)
        self.deploy()
        db = self.state/"statistics.sqlite3"
        db.touch()
        foreign = self.state/"user.txt"
        foreign.touch()
        with patch.object(integrate,"uninstall_plugin",lambda home:replace(self.config,config)):
            self.deploy("uninstall")
        self.assertTrue(db.exists() and self.settings.exists())
        self.assertFalse((self.state/"worker.py").exists())
        unified.cleanup_data(self.home)
        self.assertFalse(db.exists() or self.settings.exists())
        self.assertTrue(foreign.exists())


class History(Home):
    def event(self, i, report=True):
        task = f"{i:032x}"
        db = sqlite3.connect(self.state/"statistics.sqlite3")
        try:
            outcomes.migrate(db)
            data = dict(delegation_id=task,report_produced=report,project="a",category="docs",model_digest="d",
                        context=8192,reasoning="low")
            with db:
                db.execute("INSERT INTO events VALUES(?,?,?)",(int(time.time()),"success" if report else "failed",json.dumps(data)))
        finally:
            db.close()
        return task

    def test_session_and_project_filter(self):
        self.event(5)
        local.statistics(self.state,"verified",dict(project="b",report_produced=True))
        self.assertEqual(panel.usage(self.state,"session")["delegations"],1)
        self.assertEqual(panel.usage(self.state,"session","a")["delegations"],0)
        self.assertEqual(panel.usage(self.state,"all")["delegations"],2)

    def test_outcomes_and_unknown(self):
        task = self.event(1)
        self.assertRaises(ValueError,outcomes.feedback,self.state,"b",task,"accepted")
        self.assertRaises(ValueError,outcomes.feedback,self.state,"a",self.event(2,False),"accepted")
        for kind in ("corrected","escalated"):
            self.assertTrue(outcomes.feedback(self.state,"a",task,kind)["recorded"])
            self.assertFalse(outcomes.feedback(self.state,"a",task,kind)["recorded"])
        db = sqlite3.connect(self.state/"statistics.sqlite3")
        self.addCleanup(db.close)
        summary = outcomes.summarize(db)
        self.assertEqual(summary["review"],{"corrected":1,"unknown":1})
        self.assertEqual(summary["correlated"],1)

    @patch("local.hardware",return_value={})
    def test_reset_and_routing(self, hw):
        w = SimpleNamespace(state=self.state,tools=True,values={},project="a",model="model",api=Mock())
        w.api.models.side_effect = lambda identities: identities.update(model="d")
        def route(risk="routine",context=8192):
            return outcomes.recommend(w,"docs",risk,context,"low")["recommendation"]
        for i in range(5):
            self.event(i,False)
        self.assertEqual(route(),"local")
        self.event(5,False)
        self.assertEqual(route(),"local")
        for i in range(6,12):
            self.event(i)
        self.assertEqual(route(),"local")
        for i in range(12,18):
            outcomes.feedback(self.state,"a",self.event(i),"rejected","incorrect")
        self.assertEqual(route(),"primary")
        self.assertEqual(route(context=16384),"local")
        self.assertEqual(route("critical"),"primary")
        self.assertEqual(route("exact"),"deterministic")
        from contextlib import closing
        with closing(sqlite3.connect(self.state/"statistics.sqlite3")) as db,db:
            db.execute("UPDATE events SET at=at-8*86400")
        self.assertEqual(route(),"local")
        for i in range(18,24):
            outcomes.feedback(self.state,"a",self.event(i),"corrected","implementation")
        self.assertEqual(route(),"primary")
        outcomes.reset(self.state)
        self.assertEqual(route(),"local")
        hw.return_value={"ram_free_mib":1024}
        self.assertEqual(route(),"primary")

    def test_no_report_does_not_discard_usage(self):
        worker = Worker(self.state,{"workspace":str(self.base)})
        for failure, status in ((ValueError("empty"),"failed"),(TimeoutError(),"timeout"),(InterruptedError(),"cancelled")):
            def failed(*args):
                worker.last_turn = dict(exit_code=1,output_tokens=11,empty_report=True)
                raise failure
            with patch.object(worker,"_run",failed):
                result = worker.execute({},threading.Event())
            self.assertEqual(result["status"],status)
            self.assertEqual(result["metrics"]["output_tokens"],11)
            self.assertFalse(result["metrics"]["report_produced"])

    def test_bad_command_and_compaction(self):
        events = io.BytesIO(b'{"type":"item.completed","item":{"type":"command_execution","exit_code":1}}\n'
                            b'{"type":"context_compacted"}\n{"type":"turn.completed","usage":{"cached_input_tokens":13}}\n')
        data = usage(events)
        self.assertEqual(data["cached_input_tokens"],13)
        self.assertEqual(data["failed_commands"],1)
        self.assertIn("context_warning",data)


class Maintenance(Home):
    def release(self):
        name = "CodexLocalAccelerator-Setup-9.0.0-x64.exe"
        asset = dict(name=name,size=3,digest="sha256:"+digest(b"abc"),
                     browser_download_url=f"https://github.com/{updates.REPO}/releases/download/v9.0.0/{name}")
        return dict(tag_name="v9.0.0",assets=[asset])

    @patch.object(updates,"WINDOWS",True)
    def test_filter(self):
        release = self.release()
        self.assertTrue(updates.choose([release])["available"])
        release["prerelease"] = True
        self.assertFalse(updates.choose([release])["available"])
        release["assets"][0]["browser_download_url"] = "https://example.org"
        self.assertFalse(updates.choose([release],True)["available"])
        self.assertRaises(ValueError,updates.fetch,"http://example.org",10)

    @patch.object(updates,"WINDOWS",True)
    def test_preview_selection(self):
        def release(v):
            item = json.loads(json.dumps(self.release()).replace("9.0.0",v))
            return dict(item,prerelease="-" in v)
        rc = release("2.5.0-rc.1")
        with patch.object(updates,"VERSION","2.4.0"):
            self.assertFalse(updates.choose([rc])["available"])
            self.assertTrue(updates.choose([rc],True)["available"])
            self.assertEqual(updates.choose([rc,release("2.5.0")],True)["latest"],"2.5.0")
        with patch.object(updates,"VERSION","2.5.0-rc.1"):
            self.assertFalse(updates.choose([rc],True)["available"])
            self.assertTrue(updates.choose([release("2.5.0")])["available"])
        for previous in ("2.5.0-rc.2","2.5.0-rc.3","2.5.0"):
            with patch.object(updates,"VERSION",previous):
                for previews in (False,True):
                    pick=updates.choose([release("2.5.0-rc.2"),release("2.5.0")],previews)
                    self.assertEqual(pick["latest"],"2.5.0")
                    self.assertEqual(pick["available"],previous!="2.5.0")

    @patch.object(updates,"WINDOWS",True)
    def test_review_state_and_schedule(self):
        self.assertFalse(updates.status(self.state)["can_download"])
        replace(self.state/"installed.json",encode(dict(product=dict(version="2.4.0"))))
        def get(url,limit,progress=None):
            if progress:
                progress(3)
                self.assertTrue(updates.status(self.state)["busy"])
                return b"abc"
            return encode([self.release()])
        with patch.object(updates,"fetch",side_effect=get) as fetch, patch.object(updates,"verify",return_value="Unsigned"):
            updates.check(self.state)
            self.assertTrue(updates.status(self.state)["can_download"])
            updates.check(self.state,True)
            status=updates.status(self.state)
            self.assertTrue(status["can_install"])
            self.assertFalse(status["can_download"])
            updates.check(self.state)
            self.assertTrue(updates.status(self.state)["can_install"])
            calls=fetch.call_count
            now=updates.status(self.state)["result"]["checked"]
            with patch("updates.time.time",return_value=now+86399):
                updates.check(self.state,automatic=True)
                self.assertEqual(fetch.call_count,calls)
            with patch("updates.time.time",return_value=now+86400):
                updates.check(self.state,automatic=True)
                self.assertEqual(fetch.call_count,calls+1)
            (self.state/"updates/setup.exe").unlink()
            self.assertFalse(updates.status(self.state)["can_install"])
            self.assertTrue(updates.status(self.state)["can_download"])
        self.assertFalse(updates.due(dict(check=False,interval=1),{}))
        with self.assertRaisesRegex(ValueError,"preferences changed"):
            updates.command(self.state,"update-options",updates.DEFAULT,expected_options={})

    @patch.object(updates,"WINDOWS",True)
    def test_invalid_asset_never_staged(self):
        with patch.object(updates,"fetch",side_effect=[encode([self.release()]),b"bad"]):
            updates.check(self.state,True)
        self.assertIn("SHA-256",updates.status(self.state)["result"]["status"])
        self.assertFalse((self.state/"updates/setup.exe").exists())

    @patch.object(updates,"WINDOWS",True)
    def test_cancel_staging(self):
        def fetch(url,limit,progress=None):
            if not progress:
                return encode([self.release()])
            updates.command(self.state,"update-cancel",{})
            progress(1)
        with patch.object(updates,"fetch",fetch):
            updates.check(self.state,True)
        self.assertEqual(updates.status(self.state)["result"]["status"],"Cancelled")
        self.assertFalse((self.state/"updates/setup.exe").exists())

    @patch.object(updates,"WINDOWS",True)
    def test_release_compatibility_and_offline(self):
        release = self.release()
        release["body"] = "Minimum accelerator version 8.0.0"
        self.assertFalse(updates.choose([release])["available"])
        for error, expected in [(OSError(),"Network"), (ValueError("GitHub rate limited"),"rate limited")]:
            with patch.object(updates,"fetch",side_effect=error):
                updates.check(self.state,True)
            self.assertIn(expected,updates.status(self.state)["result"]["status"])
        with patch.object(updates,"fetch",return_value=b"[]"):
            updates.check(self.state)
        self.assertFalse(updates.status(self.state)["result"]["available"])

    @patch.object(updates,"WINDOWS",True)
    @patch.dict("os.environ",{"SystemRoot":"test"})
    def test_bad_signature_and_unsigned(self):
        path = self.state/"sample"
        path.write_bytes(b"abc")
        data = updates.choose([self.release()])
        with patch("subprocess.check_output",return_value="HashMismatch|"):
            self.assertRaises(ValueError,updates.verify,path,data)
        with patch("subprocess.check_output",return_value="NotSigned|"):
            self.assertIn("approval required",updates.verify(path,data))

    @patch.object(updates,"WINDOWS",True)
    @patch.dict("os.environ",{"SystemRoot":"test","PSMODULEPATH":"incompatible","PSModulePath":"unexpected"})
    def test_system_verifier_isolation_and_failure(self):
        path = self.state/"sample.exe"
        path.write_bytes(b"abc")
        data = updates.choose([self.release()])
        with patch("subprocess.check_output",side_effect=subprocess.CalledProcessError(1,"powershell")) as check:
            with self.assertRaisesRegex(ValueError,"Installation blocked"):
                updates.verify(path,data)
        env = check.call_args.kwargs["env"]
        self.assertNotIn("PSMODULEPATH",{k.upper() for k in env})
        self.assertIn("$PSHOME",check.call_args.args[0][-1])
        self.assertEqual(env["CLA_FILE"],str(path))

    @patch.object(updates,"WINDOWS",True)
    def test_maintenance_blocked_by_worker(self):
        with updates.worker_slot(self.state,1,False), patch("subprocess.Popen") as proc:
            with self.assertRaisesRegex(ValueError,"busy"):
                updates.command(self.state,"update-repair",{})
            proc.assert_not_called()

    def test_no_invented_counter(self):
        samples = {"engine":[dict(Name="pid_1_luid_1_engtype_3D",UtilizationPercentage=23)]}
        gpu, other = devices.attach({"luid_1":"GPU","luid_2":"Other"},samples)
        self.assertEqual(gpu["3d_percent"],23)
        self.assertEqual(other,{"device":"Other"})
