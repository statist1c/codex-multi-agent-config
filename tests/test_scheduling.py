"""Admission checks against the real cross-process locks. No GPU or network."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import threading
import time
from unittest.mock import patch

from test_rc2 import Fixture
import checks
import control
import ollama_bridge as bridge
from runtime import SlotTimeout, worker_slot


class Scheduling(Fixture):
    def setUp(self):
        super().setUp()
        self.cwd=self.root/"project"
        self.cwd.mkdir()
        (self.cwd/"a.py").write_text("answer = 42")
        self.save("add",path=str(self.cwd))
        self.save("settings",tools=True,mode="max",auto_start=False)
        self.server=bridge.Server(self.ui.worker()[0],self.ui)
        self.pool=self.enterContext(ThreadPoolExecutor(5))

    def call(self,op="syntax",stop=None,**args):
        return self.server.call("inspect_workspace",dict(cwd=str(self.cwd),operation=op,**args),
                                stop or threading.Event())["structuredContent"]

    def queued(self,kind):
        end=time.monotonic()+3
        while not list(self.state.glob(f"wait-worker-*-{kind}.lock")):
            if time.monotonic()>end:
                self.fail("queue entry missing")
            time.sleep(.01)

    def test_inference_does_not_block_safe_reads(self):
        prepared=threading.Event()
        release=threading.Event()
        def turn(*args):
            prepared.set()
            self.assertTrue(release.wait(5))
            return "answer",dict(input_tokens=2,output_tokens=1)
        worker=self.ui.worker()[0]
        self.assertEqual(worker.limit,1)
        with patch.object(worker.api,"verify"),patch.object(worker.api,"residency",
                return_value=dict(resident=True,loaded_context=32768)),patch("worker.hardware",return_value={}), \
                patch.object(worker,"bounded",side_effect=turn) as generate:
            task=self.pool.submit(worker.execute,dict(task="Self-contained example",source_files=[],
                                  cwd=str(self.cwd)),threading.Event())
            try:
                self.assertTrue(prepared.wait(3))
                reads=[self.pool.submit(self.call,path="a.py") for _ in range(3)]
                self.assertTrue(all(f.result(2)["passed"] for f in reads))
                with self.assertRaises(ValueError),worker_slot(self.state,1,False):
                    self.fail("second worker")
                with self.assertRaises(ValueError),worker_slot(self.state,8,True):
                    self.fail("writer")
            finally:
                release.set()
            self.assertEqual(task.result(3)["status"],"success")
            generate.assert_called_once()

    def test_wait_timeout_is_not_memory_pressure(self):
        worker=self.ui.worker()[0]
        with worker_slot(self.state,1,False),patch.object(worker.api,"generate") as gen:
            result=worker.execute(dict(cwd=str(self.cwd),task="Self-contained",source_files=[],
                                  _deadline=time.monotonic()+.2),threading.Event())
            self.assertEqual(result["status"],"timeout")
            self.assertEqual(result["metrics"]["failure_kind"],"worker_contention")
            self.assertIs(result["metrics"]["inference_started"],False)
            gen.assert_not_called()
        self.assertEqual(checks.failure(ValueError("Low VRAM")),"resource_pressure")

    def test_wait_cancel_timeout_and_no_repeat(self):
        with patch("checks.inspect",wraps=checks.inspect) as check:
            with worker_slot(self.state,8,True):
                stop=threading.Event()
                task=self.pool.submit(self.call,"syntax",stop,path="a.py")
                self.queued("cpu")
                stop.set()
                with self.assertRaises(InterruptedError):
                    task.result(2)
                with self.assertRaises(SlotTimeout) as exc,worker_slot(
                        self.state,1,False,deadline=time.monotonic()+.1):
                    self.fail()
                self.assertEqual(checks.failure(exc.exception),"worker_contention")
                check.assert_not_called()
                task=self.pool.submit(self.call,path="a.py")
                self.queued("cpu")
            self.assertTrue(task.result(2)["passed"])
            check.assert_called_once()
        self.assertFalse(list(self.state.glob("wait-*.lock")))

    def test_writer_precedes_later_read_and_checks_wait(self):
        order=[]
        def job(write):
            with worker_slot(self.state,1,write,cpu=not write,deadline=time.monotonic()+4):
                order.append(write)
        with worker_slot(self.state,1,False,cpu=True):
            with self.assertRaises(ValueError),worker_slot(self.state,8,True):
                self.fail()
            # A coarse clock must not let a later read win via a smaller random suffix.
            with patch("runtime.time.monotonic_ns", return_value=42), patch(
                    "runtime.secrets.token_hex", side_effect=["f"*16, "0"*16]):
                writer=self.pool.submit(job,True)
                self.queued("write")
                reader=self.pool.submit(job,False)
                self.queued("cpu")
                self.assertEqual(order,[])
        writer.result(2)
        reader.result(2)
        self.assertEqual(order,[True,False])
        with patch("checks.sandbox_check",return_value=dict(passed=True)) as verify:
            with worker_slot(self.state,1,False):
                future=self.pool.submit(self.call,"git")
                self.queued("write")
                verify.assert_not_called()
            self.assertTrue(future.result(2)["passed"])
            verify.assert_called_once()

    def test_queued_worker_runs_once_or_can_be_cancelled(self):
        worker=self.ui.worker()[0]
        events=dict(task="Self-contained answer",cwd=str(self.cwd),source_files=[])
        with patch.object(worker.api,"verify"),patch.object(worker.api,"residency",
                return_value=dict(resident=True,loaded_context=32768)),patch("worker.hardware",return_value={}), \
                patch.object(worker,"bounded",return_value=("good",dict(input_tokens=2,output_tokens=1))) as gen:
            with worker_slot(self.state,1,False):
                stop=threading.Event()
                task=self.pool.submit(worker.execute,events,stop)
                self.queued("model")
                stop.set()
                # Measure queue withdrawal separately from activity/statistics commits.
                end=time.monotonic()+2
                while list(self.state.glob("wait-worker-*-model.lock")):
                    if time.monotonic()>end:
                        self.fail("cancelled worker stayed queued")
                    time.sleep(.01)
                gen.assert_not_called()
                result=task.result(6)
                self.assertEqual(result["status"],"cancelled")
                self.assertIs(result["metrics"]["inference_started"],False)
                task=self.pool.submit(worker.execute,events,threading.Event())
                self.queued("model")
                gen.assert_not_called()
            self.assertEqual(task.result(3)["status"],"success")
            gen.assert_called_once()

    def test_mcp_keeps_analysis_and_explains_read_only_scope(self):
        with patch("worker.Worker.execute",return_value=dict(status="success",metrics={},summary="evidence")) as run:
            result=self.server.call(bridge.READ,dict(task="diagnose",cwd=str(self.cwd)),threading.Event())
            self.assertIn("Read only",result["structuredContent"]["access"])
            self.assertEqual(result["structuredContent"]["summary"],"evidence")
            with self.assertRaisesRegex(control.Denied,"separate approval"):
                self.server.call(bridge.DELEGATE,dict(task="edit",sandbox="workspace-write",
                    cwd=str(self.cwd),expected_files=["a.py"]),threading.Event())
            run.assert_called_once()

    def test_cross_process_wait(self):
        code="""import sys,pathlib
sys.path.insert(0,sys.argv[1])
from runtime import worker_slot
with worker_slot(pathlib.Path(sys.argv[2]),1,False):
 print('ready',flush=True)
 sys.stdin.readline()
"""
        def second():
            with worker_slot(self.state,1,False,deadline=time.monotonic()+4):
                return True
        with subprocess.Popen([sys.executable,"-I","-B","-c",code,str(bridge.HERE),str(self.state)],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
            self.assertEqual(child.stdout.readline().strip(),b"ready")
            future=self.pool.submit(second)
            try:
                self.queued("model")
                self.assertFalse(future.done())
                self.assertTrue(self.call(path="a.py")["passed"])
            finally:
                child.stdin.close()
            self.assertTrue(future.result(2))

    def test_grant_checked_before_wait_and_revalidated_after(self):
        with worker_slot(self.state,8,True):
            with self.assertRaisesRegex(control.Denied,"read-only"):
                self.server.call(bridge.DELEGATE,dict(cwd=str(self.cwd),task="edit",
                    sandbox="workspace-write",expected_files=["a.py"]),threading.Event())
            self.assertFalse(control.entries(control.load(self.state)[0])[0]["write"])
            future=self.pool.submit(self.call,path="a.py")
            self.queued("cpu")
            self.save("remove",path=str(self.cwd))
        with self.assertRaisesRegex(ValueError,"changed"):
            future.result(2)
