"""Approval decisions must come from the right transport, once, for the reviewed scope."""
import http.client
import json
import threading
from contextlib import closing
from unittest.mock import patch
from urllib.parse import urlsplit, urlencode

from test_rc2 import Fixture
import control
import native
import ollama_bridge as bridge
import panel
import updates


class Host(Fixture):
    def setUp(self):
        super().setUp()
        self.server=bridge.Server(self.ui.worker()[0],self.ui)
        self.params={"_meta":{"io.modelcontextprotocol/clientCapabilities":{"elicitation":{"form":{}}}}}

    def call(self,args,*,name=native.UPDATE,**extra):
        params={**self.params,**extra}
        authorize=self.server.host_review(name,args,True,params)
        return self.server.call(name,args,threading.Event(),authorize)

    def propose(self,args,name=native.UPDATE):
        with self.assertRaises(panel.ReviewRequired) as pending:
            self.call(args,name=name)
        payload=pending.exception.args[0]
        self.assertEqual(payload["resultType"],"input_required")
        self.assertIn("→",payload["inputRequests"]["review"]["params"]["message"])
        return dict(requestState=payload["requestState"],
                    inputResponses=dict(review=dict(action="accept",content=dict(confirm=True))))

    def test_native_decline_tampering_expiration_and_replay(self):
        args=dict(set={"theme":"dark"})
        for value in (False,1,"true",None):
            decision=self.propose(args)
            decision["inputResponses"]["review"]["content"]["confirm"]=value
            self.assertRaises(ValueError,self.call,args,**decision)
        decision=self.propose(args)
        decision["inputResponses"]["review"]["action"]="decline"
        self.assertRaises(ValueError,self.call,args,**decision)
        decision=self.propose(args)
        self.assertRaises(ValueError,self.call,dict(set={"theme":"light"}),**decision)
        self.assertRaises(ValueError,self.call,args,**decision)
        decision=self.propose(args)
        with patch.object(bridge.time,"monotonic",return_value=float("inf")):
            self.assertRaises(ValueError,self.call,args,**decision)
        self.assertFalse((self.state/"settings.json").exists())
        decision=self.propose(args)
        self.call(args,**decision)
        self.assertEqual(control.load(self.state)[0]["theme"],"dark")
        self.assertRaises(ValueError,self.call,args,**decision)

    def test_panel_ui_key_is_insufficient_and_stale_review_fails(self):
        name="accelerator_panel_action"
        req=dict(ui=self.ui.ui_key,revision="new",action="settings",changes={"theme":"dark"},
                 confirmed=True,inputResponses=dict(review=dict(action="accept",content=dict(confirm=True))))
        args=dict(request=json.dumps(req))
        decision=self.propose(args,name)
        with patch.object(self.ui,"confirm_preferences",side_effect=ValueError("declined")) as fallback:
            self.assertRaises(ValueError,self.server.call,name,args,None)
            fallback.assert_called_once()
        self.save("settings",theme="light")
        with self.assertRaisesRegex(ValueError,"Stale"):
            self.call(args,name=name,**decision)
        self.assertEqual(control.load(self.state)[0]["theme"],"light")

    def test_withdrawn_review_ignores_late_host_accept_and_persists_fresh_decision(self):
        path=self.root/"project"
        path.mkdir()
        self.save("add",path=str(path))
        key="accelerator_panel_action"
        req=dict(ui=self.ui.ui_key,revision=control.load(self.state)[1],action="project",
                 operation="first",receipt=True,changes=dict(path=str(path),write=True,
                     enabled=True,profiles=["unittest"],overrides={},profile_mode="manual"))
        args=dict(request=json.dumps(req))
        decision=self.propose(args,key)
        withdraw=dict(request=json.dumps(dict(action="dismiss-review",operation="first",ui=self.ui.ui_key)))
        self.call(withdraw,name=key)
        self.assertRaisesRegex(ValueError,"closed",self.call,args,name=key,**decision)
        self.assertFalse(control.load(self.state)[0]["allow_write"])
        req["operation"]="second"
        args=dict(request=json.dumps(req))
        with patch.object(self.ui,"snapshot",side_effect=AssertionError):
            receipt=self.call(args,name=key,**self.propose(args,key))["_meta"]["dashboard"]
        values,revision=control.load(self.state)
        self.assertEqual(receipt["saved_revision"],revision)
        self.assertTrue(values["allow_write"])
        self.assertEqual(values["profiles"][str(path)],["unittest"])
        self.assertRaisesRegex(ValueError,"closed",self.call,args,name=key)
        with patch.object(self.ui,"snapshot",return_value=dict(revision=revision)):
            poll=self.ui.perform(dict(action="poll",waiting="second",revision=req["revision"],tab="Projects"))
        self.assertEqual(poll["saved_revision"],revision)

    def test_poll_can_withdraw_when_host_drops_cancel(self):
        name="accelerator_panel_action"
        req=dict(ui=self.ui.ui_key,revision="new",operation="ignored",action="settings",changes={"theme":"dark"})
        args=dict(request=json.dumps(req))
        decision=self.propose(args,name)
        poll=dict(action="poll",waiting="ignored",withdraw=True,tab="Settings",ui=self.ui.ui_key)
        with patch.object(self.ui,"snapshot",return_value={}):
            self.ui.perform(poll,embedded=True)
        self.assertRaisesRegex(ValueError,"closed",self.call,args,name=name,**decision)
        self.assertEqual(control.load(self.state)[1],"new")

    def test_no_save_receipt_when_write_did_not_persist(self):
        req=dict(action="settings",changes={"theme":"dark"},receipt=True,revision="new")
        with patch.object(control,"transaction"):
            self.assertRaisesRegex(ValueError,"verify",self.ui.perform,req,authorize=lambda *a:None)
        self.assertEqual(control.load(self.state)[1],"new")

    def test_project_grant_requires_host_and_exact_scope(self):
        path=self.root/"project"
        path.mkdir()
        name="accelerator_panel_action"
        req=dict(ui=self.ui.ui_key,revision="new",action="add",changes=dict(path=str(path)))
        args=dict(request=json.dumps(req))
        decision=self.propose(args,name)
        self.assertFalse(control.entries(control.load(self.state)[0]))
        with patch.object(self.ui,"snapshot",return_value={}):
            self.call(args,name=name,**decision)
        self.assertEqual(control.entries(control.load(self.state)[0]),[dict(path=str(path),write=False)])


class Browser(Fixture):
    def test_running_installer_cannot_launch_twice(self):
        from unittest.mock import Mock,patch
        proc=Mock()
        proc.poll.return_value=None
        with patch.object(updates,"WINDOWS",True),patch.dict(updates._launches,{self.state:proc}), \
                patch.object(updates.subprocess,"Popen") as start:
            with self.assertRaisesRegex(ValueError,"already open"):
                updates.command(self.state,"update-install",{})
            start.assert_not_called()

    def test_origin_activation_ticket_cancel_replay(self):
        urls=[]
        panel.browser(self.ui,launch=lambda url:urls.append(url) or True)
        self.addCleanup(self.ui.browser_thread.join,3)
        self.addCleanup(self.ui.browser_stop.set)
        parts=urlsplit(urls[0])
        def post(path,body,**extra):
            headers={"Authorization":"Bearer "+parts.fragment,"Origin":"http://"+parts.netloc,**extra}
            with closing(http.client.HTTPConnection(parts.netloc,timeout=4)) as conn:
                conn.request("POST",path,body,headers)
                r=conn.getresponse()
                return json.loads(r.read()) if r.status==200 else r.status
        action=json.dumps(dict(action="settings",revision="new",changes={"theme":"dark"},confirmed=True))
        self.assertEqual(post("/action",action,Origin="https://invalid.example"),403)
        self.assertEqual(post("/action",action,Authorization=""),403)
        def propose():
            return post("/action",action)["confirmation"]["ticket"]
        ticket=propose()
        fields={"Content-Type":"application/x-www-form-urlencoded","Sec-Fetch-Site":"same-origin",
                "Sec-Fetch-Mode":"navigate","Sec-Fetch-Dest":"iframe"}
        def submit():
            return post("/confirm",urlencode(dict(ticket=ticket,token=parts.fragment)),**fields)
        self.assertIn("failure",submit())
        fields["Sec-Fetch-User"]="?1"
        post("/dismiss",json.dumps(dict(ticket=ticket)))
        self.assertIn("failure",submit())
        ticket=propose()
        self.assertFalse((self.state/"settings.json").exists())
        with patch.object(self.ui,"snapshot",return_value={}):
            self.assertIn("result",submit())
        self.assertIn("failure",submit())
        self.assertEqual(control.load(self.state)[0]["theme"],"dark")

    def test_no_script_popups(self):
        self.assertNotRegex(panel.html(),r"\b(?:alert|confirm|prompt)\s*\(")
        self.assertNotIn("MessageBox",panel.shortcuts.TRAY)


class Maintenance(Fixture):
    def test_install_checks_verified_bytes_after_single_approval(self):
        exe=self.state/"updates/setup.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"fixture")
        info=dict(available=True,status="Ready for review",latest="2.5.1",size=7,url="fixture",
                  sha=updates.digest(exe.read_bytes()))
        with patch.multiple(updates,WINDOWS=True), patch.object(updates,"product",return_value={"files":{}}), \
                patch.object(updates,"state_info",return_value=(updates.DEFAULT,info)), \
                patch.object(updates,"fetch",return_value="[]"), patch.object(updates,"choose",return_value=info), \
                patch.object(updates,"verify",return_value="Unsigned"), patch.object(updates.subprocess,"Popen") as start:
            def invoke(confirm):
                updates.command(self.state,"update-install",{},confirm=confirm)
            def decline(prompt):
                raise ValueError("Declined")
            self.assertRaises(ValueError,invoke,decline)
            self.assertRaises(ValueError,invoke,lambda question:False)
            with self.assertRaisesRegex(ValueError,"Staged package changed"):
                invoke(lambda question:bool(exe.write_bytes(b"changed")))
            start.assert_not_called()
            exe.write_bytes(b"fixture")
            prompts=[]
            invoke(lambda prompt:prompts.append(prompt) is None)
            self.assertEqual(len(prompts),1)
            self.assertIn(info["sha"],prompts[0])
            self.assertIn("Unsigned",prompts[0])
            start.assert_called_once()

    def test_owned_repair_and_previous_only(self):
        exe=self.root/"Maintenance.exe"
        exe.write_bytes(b"fixture")
        owner=dict(market=str(self.root),previous="2.5.0",files={exe.name:updates.digest(exe.read_bytes())})
        with patch.object(updates,"WINDOWS",True),patch.object(updates,"product",return_value=owner), \
                patch.object(updates.subprocess,"Popen") as start:
            for op,flag in [("repair","/repair"),("rollback","/previous")]:
                updates.command(self.state,"update-"+op,{})
                self.assertEqual(start.call_args.args[0][-1],flag)
            exe.write_bytes(b"changed")
            self.assertRaises(ValueError,updates.command,self.state,"update-repair",{})
            self.assertEqual(start.call_count,2)
