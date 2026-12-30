"""Updater state, permissions and embedded dashboard continuations."""
import json
import threading
import time
from unittest.mock import patch

from test_rc2 import Fixture
import ollama_bridge as bridge
import panel
import updates
from storage import encode, replace


class Maintenance(Fixture):
    def setUp(self):
        super().setUp()
        self.server=bridge.Server(self.ui.worker()[0],self.ui)
        self.offer=dict(latest="9.0.0",size=3,sha=updates.digest(b"abc"),available=True,url="fixture")

    def request(self,action,**kw):
        return dict(action=action,revision="new",ui=self.ui.ui_key,**kw)

    def invoke(self,request,forms=False,**continuation):
        params=dict(continuation)
        if forms:
            params["_meta"]={"io.modelcontextprotocol/clientCapabilities":{"elicitation":{"form":{}}}}
        args=dict(request=json.dumps(request))
        name="accelerator_panel_action"
        authorize=self.server.host_review(name,args,forms,params)
        return self.server.call(name,args,threading.Event(),authorize)["_meta"]["dashboard"]

    def settled(self):
        end=time.monotonic()+3
        while time.monotonic()<end:
            time.sleep(.02)
            data=updates.status(self.state)
            if not data["busy"]:
                return data
        self.fail("Update thread did not finish")

    def test_check_without_forms_is_partial_cancel_and_duplicate(self):
        resume=threading.Event()
        with patch.object(self.ui,"snapshot",side_effect=AssertionError), patch.object(
                self.ui,"confirm_preferences",side_effect=AssertionError), patch.object(
                updates,"fetch",side_effect=lambda *a:resume.wait(2) and b"[]") as fetch:
            try:
                req=self.request("update-check",options=updates.DEFAULT,operation="first")
                result=self.invoke(req)
                self.assertTrue(result["partial"])
                self.assertNotIn("projects",result)
                self.assertEqual(result["updates"]["result"]["phase"],"Checking")
                self.assertRaisesRegex(ValueError,"progress",self.invoke,req)
                view=self.invoke(self.request("poll",tab="Maintenance",waiting="first"))
                self.assertTrue(view["updates"]["cancellable"])
                self.assertFalse(view["pending_action"])
                self.assertRaisesRegex(ValueError,"browser",self.invoke,self.request("update-cancel"))
                self.ui.perform(self.request("update-cancel"),authorize=lambda *a:None)
            finally:
                resume.set()
            self.assertEqual(self.settled()["result"]["phase"],"Cancelled")
            self.assertEqual(fetch.call_count,1)

    def test_options_host_decline_accept_replay_and_disabled_checks(self):
        changes=dict(updates.DEFAULT,check=False)
        request=self.request("update-options",changes=changes,options=updates.DEFAULT,operation="save")
        def propose():
            with self.assertRaises(panel.ReviewRequired) as review:
                self.invoke(request,True)
            return review.exception.args[0]["requestState"]
        with self.assertRaisesRegex(ValueError,"declined"):
            self.invoke(request,True,requestState=propose(),inputResponses=dict(review=dict(action="decline")))
        self.assertEqual(updates.state_info(self.state)[0],updates.DEFAULT)
        ticket=propose()
        accept=dict(requestState=ticket,inputResponses=dict(review=dict(action="accept",content=dict(confirm=True))))
        self.assertEqual(self.invoke(request,True,**accept)["updates"]["options"],changes)
        self.assertRaises(ValueError,self.invoke,request,True,**accept)
        with patch.object(updates,"schedule") as start:
            self.assertRaisesRegex(ValueError,"browser",self.invoke,self.request("update-check"))
            self.assertRaisesRegex(ValueError,"preferences",self.invoke,self.request("update-check",options=updates.DEFAULT))
            self.assertRaisesRegex(ValueError,"expired",self.invoke,self.request("update-check",expires=1))
            self.assertRaisesRegex(ValueError,"browser",self.invoke,self.request("update-download"))
            start.assert_not_called()

    def test_pending_duplicate_and_stopped_request(self):
        req=self.request("update-repair",operation="once")
        self.ui.active.add("once")
        self.assertRaisesRegex(ValueError,"already",self.invoke,req)
        self.ui.active.clear()
        stop=threading.Event()
        with patch.object(updates,"command") as command:
            with self.assertRaises(InterruptedError):
                self.ui.perform(req,embedded=True,authorize=lambda *a:stop.set(),stop=stop)
            self.assertFalse(self.ui.active)
            command.assert_not_called()

    def test_status_installed_stale_failure_interrupted(self):
        for status,phase in (("Ready for review","Up to date"),("GitHub rate limited","Failed"),
                             ("Verifying","Interrupted"),("Cancelled","Cancelled")):
            old=dict(self.offer,latest=updates.VERSION,status=status,received=3,verification="old",notes="old")
            replace(self.state/updates.CHANNEL,encode(old))
            result=updates.status(self.state)["result"]
            self.assertEqual(result["phase"],phase)
            self.assertFalse(result["available"])
            self.assertFalse({"size","received","verification","notes"} & result.keys())
            if phase=="Failed":
                self.assertEqual(result["status"],status)
                self.assertNotIn("latest",result)

    def test_changed_offer_stops_download_and_auto_staging_never_launches(self):
        replace(self.state/updates.CHANNEL,encode(dict(self.offer,status="Available")))
        with patch.object(updates,"fetch",return_value=b"[]") as fetch, patch.object(
                updates,"choose",return_value=dict(self.offer,latest="9.1.0")):
            updates.command(self.state,"update-download",{})
            data=self.settled()
            self.assertIn("changed",data["result"]["status"])
            self.assertFalse(data["can_download"])
            self.assertEqual(fetch.call_count,1)
        options=dict(updates.DEFAULT,download=True)
        updates.command(self.state,"update-options",options)
        with patch.object(updates,"fetch",side_effect=[b"[]",b"abc"]), patch.object(
                updates,"choose",return_value=self.offer), patch.object(updates,"verify",return_value="Unsigned"), patch.object(
                updates.subprocess,"Popen") as launch:
            self.invoke(self.request("update-check",options=options))
            self.assertIn("Ready",self.settled()["result"]["phase"])
            launch.assert_not_called()

    @patch.object(updates,"WINDOWS",True)
    def test_install_changed_release_invalidates_ready(self):
        replace(self.state/updates.CHANNEL,encode(dict(self.offer,status="Ready for review")))
        with patch.object(updates,"product",return_value={"files":{}}), patch.object(
                updates,"fetch",return_value=b"[]"),patch.object(updates.subprocess,"Popen") as launch:
            self.assertRaisesRegex(ValueError,"changed",updates.command,self.state,"update-install",{})
            self.assertEqual(updates.status(self.state)["result"]["phase"],"Failed")
            launch.assert_not_called()

    def test_windows_reader_can_briefly_delay_progress_write(self):
        conflict=PermissionError("busy")
        conflict.winerror=5
        attempts=[]
        def save(path,data):
            attempts.append(path)
            if len(attempts)==1:
                raise conflict
            replace(path,data)
        with patch.object(updates,"fetch",return_value=b"[]"),patch.object(updates,"replace",save):
            updates.check(self.state)
        self.assertEqual(updates.status(self.state)["result"]["phase"],"Up to date")
        self.assertEqual(len(attempts),3)
