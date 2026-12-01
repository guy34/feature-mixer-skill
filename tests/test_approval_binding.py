"""Improvement 02: approval binding integrity and exact consent validation.

A "yes" may only lead to an approval for an operation that was presented through a recorded, signed approval
request (approvals.py request / request-plan / request-phase), that is still pending, still describes the operation
as it is now, and is the operation the user's words name. The router (fm.py ask) only reads; approvals are recorded
by approvals.py, and only `grant` / `approve-plan` / `approve-phase --request` can bind a yes to a request.

AdversarialTest has the 14 scenarios of the Improvement 02 brief (test names start with their number); every
one checks that no incorrect approval is recorded. The other classes test the request records and the CLI.
"""

import contextlib
import io
import json
import os
import unittest
from datetime import timedelta
from unittest import mock

import _helpers  # noqa: F401  (scripts/ on sys.path, private keystore)
import approvals  # noqa: E402
import fm  # noqa: E402
import patches  # noqa: E402
import router  # noqa: E402
from test_capabilities import Demo  # noqa: E402


def cli(*args):
    """approvals.main in this process (so time can be moved); (exit code, output)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = approvals.main([str(a) for a in args])
    return code, buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.demo = Demo(approve=False)  # its 3.3.0 plan approval is unsigned: the plan waits for approval
        self.addCleanup(self.demo.close)
        self.mixer = self.demo.mixer
        self.app = os.path.join(self.demo.d, "tagnotes", "app")

    def project(self):
        return fm.load_project(self.mixer)

    def approvals_now(self):
        p = self.project()
        return json.dumps(p.get("approvals"), sort_keys=True), json.dumps(p.get("phases"), sort_keys=True)

    def plan_request(self, **kw):
        return approvals.record_request(self.mixer, "plan", **kw)["id"]

    def request_tests(self, bind_code=False, uses=1, **kw):
        scope = approvals.make_scope(self.mixer, self.app, unittest_start="tests", bind_code=bind_code,
                                     isolation="sandbox", network="off")
        return approvals.record_request(self.mixer, "action", "run-tests", scope, max_uses=uses, **kw)["id"]

    def patch_request(self, pid):
        plan = patches.load_plan(self.mixer, pid)
        return approvals.record_request(self.mixer, "action", "apply-patch", patches._scope(self.mixer, plan, "apply"),
                                        max_uses=1)["id"]

    def ask(self, text, presented=None):
        return router.respond(self.mixer, text, context={"presented": presented} if presented else None)

    def assertNoApprovalCommand(self, r, already_recorded=False):
        cmds = " ".join(c for st in ((r.get("plan") or {}).get("steps") or []) for c in st.get("commands", []))
        for verb in ("approve-plan", "approve-phase", "approvals.py grant"):
            self.assertNotIn(verb, cmds, r)
        # "recorded" is true only when the signed approval records already hold it, never from the yes itself
        self.assertEqual(bool((r.get("approval") or {}).get("recorded")), already_recorded)
        self.assertNotIn("is recorded for exactly", r["say"])

    def grant_plan(self, rid):
        return cli("approve-plan", "--mixer", self.mixer, "--request", rid, "--granted-by", "tester", "--user-confirmed")


class AdversarialTest(Base):
    def test_01_yes_after_an_explicitly_presented_plan_request(self):
        rid = self.plan_request()
        before = self.approvals_now()
        r = self.ask("yes", presented=rid)
        a = r["approval"]
        self.assertEqual((a["state"], a["request"], a["recorded"]), ("confirmation-received", rid, False))
        self.assertIn("not recorded yet", r["say"])
        self.assertEqual(r["plan"]["steps"][0]["commands"][0],
                         f"python3 scripts/approvals.py approve-plan --mixer {self.mixer} --request {rid} "
                         f"--granted-by \"<the user's name>\" --user-confirmed")
        self.assertEqual(self.approvals_now(), before, "the router records nothing")
        code, out = self.grant_plan(rid)  # what Claude runs after the yes
        self.assertEqual(code, 0, out)
        rec = [x for x in self.project()["approvals"] if x.get("request") == rid]
        self.assertEqual(len(rec), 1)
        self.assertIsNone(approvals.record_problem(self.mixer, self.project(), rec[0]))  # signed with the request
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "recorded")
        self.assertTrue(fm.plan_approval(self.mixer))
        self.assertEqual(self.ask("yes", presented=rid)["approval"]["state"], "recorded")  # and it says so only now

    def test_02_yes_without_any_presented_operation(self):
        self.plan_request()
        before = self.approvals_now()
        r = self.ask("yes")
        self.assertEqual(r["approval"]["state"], "awaiting-confirmation")
        self.assertTrue(r["ask_user"])
        self.assertIsNone(r["plan"])
        self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)

    def test_03_yes_with_a_fabricated_operation(self):
        self.plan_request()
        before = self.approvals_now()
        for fake in ("apply-patch P03", "approve everything", "R99", "run-tests in app", "grant A01",
                     "implementation-plan; rm -rf /"):
            with self.subTest(presented=fake):
                r = self.ask("yes", presented=fake)
                self.assertEqual(r["approval"]["state"], "invalid", r["approval"])
                self.assertTrue(r["ask_user"])
                self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)

    def test_04_an_operation_that_is_no_longer_pending(self):
        rid = self.plan_request()
        self.assertEqual(self.grant_plan(rid)[0], 0)
        r = self.ask("yes", presented=rid)  # answered already
        self.assertEqual(r["approval"]["state"], "recorded")
        self.assertNoApprovalCommand(r, already_recorded=True)
        code, out = self.grant_plan(rid)
        self.assertNotEqual(code, 0)
        self.assertIn("cannot be granted", out)
        old = self.request_tests()
        approvals.close_request(self.mixer, old, "rejected", "user said no")
        r = self.ask("yes", presented=old)
        self.assertEqual(r["approval"]["state"], "rejected")
        self.assertNoApprovalCommand(r)
        self.assertEqual(len([a for a in self.project()["approvals"] if a.get("request")]), 1)

    def test_05_the_wrong_workflow_stage(self):
        self.plan_request()
        before = self.approvals_now()
        r = self.ask("yes", presented="architecture-design")  # nothing was requested for the design
        self.assertEqual(r["approval"]["state"], "invalid")
        self.assertIn("no approval request was recorded", r["say"])
        self.assertNoApprovalCommand(r)
        r = self.ask("yes, approve the design", presented="implementation-plan")  # shown the plan, names the design
        self.assertEqual(r["approval"]["state"], "mismatch")
        self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)

    def test_06_a_modified_command(self):
        rid = self.request_tests()
        before = self.approvals_now()
        r = self.ask("yes, but run it with --verbose", presented=rid)
        self.assertNotEqual(r["understood"]["intent"], "approve")
        self.assertNoApprovalCommand(r)
        code, out = cli("grant", "--mixer", self.mixer, "--request", rid, "--cwd", self.app, "--granted-by", "t",
                        "--user-confirmed", "--", "python3", "-m", "pytest", "-x")  # another command than shown
        self.assertEqual(code, 2, out)
        self.assertIn("differs from what request", out)
        code, out = cli("grant", "--mixer", self.mixer, "--request", rid, "--granted-by", "t", "--user-confirmed",
                        "--uses", "5")  # more uses than shown
        self.assertEqual(code, 2, out)
        code, out = cli("grant", "--mixer", self.mixer, "--request", rid, "--granted-by", "t", "--user-confirmed",
                        "--action", "network")  # another action than shown
        self.assertEqual(code, 2, out)
        self.assertEqual(self.approvals_now(), before)

    def test_07_yes_but_change_the_database(self):
        rid = self.plan_request()
        before = self.approvals_now()
        r = self.ask("yes, but change the database to PostgreSQL", presented=rid)
        self.assertEqual(r["understood"]["intent"], "change")
        self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "pending")

    def test_08_several_operations_waiting(self):
        plan, tests = self.plan_request(), self.request_tests()
        before = self.approvals_now()
        r = self.ask("yes")
        self.assertEqual(r["approval"]["state"], "awaiting-confirmation")
        self.assertIn(plan, r["ask_user"])
        self.assertIn(tests, r["ask_user"])
        self.assertNoApprovalCommand(r)
        r = self.ask("yes, approve the tests")  # names one, but it still was not said which request was presented
        self.assertIn(f"request {tests}", r["ask_user"])
        self.assertNoApprovalCommand(r)
        r = self.ask("yes", presented=tests)  # bound to the one presented, not to the plan
        self.assertEqual(r["approval"]["request"], tests)
        self.assertIn(f"grant --mixer {self.mixer} --request {tests}", r["plan"]["steps"][0]["commands"][0])
        self.assertEqual(self.approvals_now(), before)

    def test_09_an_expired_request_and_an_expired_approval(self):
        rid = self.plan_request(valid_for="1m")
        later = approvals.now_utc() + timedelta(minutes=2)
        with mock.patch.object(approvals, "now_utc", return_value=later):
            self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "expired")
            r = self.ask("yes", presented=rid)
            self.assertEqual(r["approval"]["state"], "expired")
            self.assertNoApprovalCommand(r)
            code, out = self.grant_plan(rid)
            self.assertNotEqual(code, 0)
            self.assertIn("expired", out)
        t = self.request_tests()
        code, out = cli("grant", "--mixer", self.mixer, "--request", t, "--granted-by", "t", "--user-confirmed")
        self.assertEqual(code, 0, out)
        with mock.patch.object(approvals, "now_utc", return_value=approvals.now_utc() + timedelta(hours=9)):
            st = approvals.request_state(self.mixer, t)
            self.assertEqual((st["state"], st["approval_state"]), ("recorded", "expired"))
            r = self.ask("yes", presented=t)
            self.assertEqual(r["approval"]["state"], "expired")
            self.assertNoApprovalCommand(r)
        self.assertFalse(fm.plan_approval(self.mixer))

    def test_10_a_revoked_approval(self):
        t = self.request_tests()
        code, out = cli("grant", "--mixer", self.mixer, "--request", t, "--granted-by", "t", "--user-confirmed")
        self.assertEqual(code, 0, out)
        aid = [a["id"] for a in self.project()["approvals"] if a.get("request") == t][0]
        self.assertEqual(cli("revoke", "--mixer", self.mixer, "--approval", aid)[0], 0)
        st = approvals.request_state(self.mixer, t)
        self.assertEqual((st["state"], st["approval_state"]), ("recorded", "revoked"))
        before = self.approvals_now()
        r = self.ask("yes", presented=t)
        self.assertEqual(r["approval"]["state"], "revoked")
        self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)
        with self.assertRaises(approvals.Refused):
            approvals.authorise(self.mixer, aid, "run-tests", self.project()["approvals"][-1]["scope"], cwd=self.app,
                                record=False)

    def test_11_a_presented_action_whose_scope_changed(self):
        t = self.request_tests(bind_code=True)
        with open(os.path.join(self.app, "tagnotes", "notes.py"), "a") as f:
            f.write("\n# changed after it was shown\n")
        before = self.approvals_now()
        self.assertEqual(approvals.request_state(self.mixer, t)["state"], "changed")
        r = self.ask("yes", presented=t)
        self.assertEqual(r["approval"]["state"], "changed")
        self.assertNoApprovalCommand(r)
        code, out = cli("grant", "--mixer", self.mixer, "--request", t, "--granted-by", "t", "--user-confirmed")
        self.assertNotEqual(code, 0)
        self.assertIn("changed", out)
        rid = self.plan_request()
        plan = fm.load_json(os.path.join(self.mixer, "implementation-plan.json"))
        plan["units"][0]["behaviour"] += " (edited after it was shown)"
        with open(os.path.join(self.mixer, "implementation-plan.json"), "w") as f:
            json.dump(plan, f)
        self.assertEqual(self.ask("yes", presented=rid)["approval"]["state"], "changed")
        self.assertNotEqual(self.grant_plan(rid)[0], 0)
        self.assertEqual(self.approvals_now(), before)

    def test_12_dont_approve_it(self):
        rid = self.plan_request()
        before = self.approvals_now()
        for text in ("don't approve it", "Don't approve the plan yet", "no"):
            with self.subTest(text=text):
                r = self.ask(text, presented=rid)
                self.assertEqual(r["understood"]["intent"], "decline")
                self.assertNoApprovalCommand(r)
                self.assertEqual(r["approval"]["state"], "rejection-received")
                self.assertIn(f"reject --mixer {self.mixer} --request {rid}", r["plan"]["steps"][0]["commands"][0])
        self.assertEqual(self.approvals_now(), before)
        self.assertEqual(cli("reject", "--mixer", self.mixer, "--request", rid)[0], 0)
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "rejected")
        self.assertNotEqual(self.grant_plan(rid)[0], 0)

    def test_13_approve_the_tests_with_no_matching_request(self):
        self.plan_request()
        before = self.approvals_now()
        r = self.ask("approve the tests")
        self.assertEqual(r["approval"]["state"], "invalid")
        self.assertIn("no pending request", r["say"])
        self.assertNoApprovalCommand(r)
        self.assertEqual(self.approvals_now(), before)

    def test_14_yes_for_one_patch_while_another_is_requested(self):
        p1 = self.patch_request("P01")
        before = self.approvals_now()
        r = self.ask("yes, apply P02", presented=p1)
        self.assertEqual(r["approval"]["state"], "mismatch")
        self.assertNoApprovalCommand(r)
        r = self.ask("yes, apply P01", presented=p1)
        self.assertEqual(r["approval"]["state"], "confirmation-received")
        self.assertEqual(self.approvals_now(), before)
        code, out = cli("grant", "--mixer", self.mixer, "--request", p1, "--cwd", self.app, "--action", "apply-patch",
                        "--granted-by", "t", "--user-confirmed", "--command-json",
                        json.dumps(["patches.py", "apply", "P02", "x"]))  # P02's command under P01's request
        self.assertEqual(code, 2, out)
        self.assertEqual(self.approvals_now(), before)


class RequestRecordTest(Base):
    def test_a_request_is_signed_and_edits_are_refused(self):
        rid = self.plan_request()
        project = self.project()
        req = project["approval_requests"][-1]
        self.assertIsNone(approvals.request_problem(self.mixer, project, req))
        req["fingerprint"] = "0" * 64  # pretend another plan was shown
        fm.save_project(self.mixer, project)
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "invalid")
        self.assertNotEqual(self.grant_plan(rid)[0], 0)

    def test_a_hand_written_request_is_refused(self):
        project = self.project()
        project.setdefault("approval_requests", []).append(
            {"id": "R50", "kind": "plan", "action": "approve-plan", "stage": "implementation-plan", "status": "pending",
             "fingerprint": approvals.plan_fingerprint(self.mixer), "valid_until": "2999-01-01T00:00:00+00:00"})
        fm.save_project(self.mixer, project)
        self.assertEqual(self.ask("yes", presented="R50")["approval"]["state"], "invalid")
        self.assertNotEqual(self.grant_plan("R50")[0], 0)

    def test_a_request_never_passes_as_an_approval(self):
        t = self.request_tests()
        project = self.project()
        req = dict(project["approval_requests"][-1], approved=True, granted_at=approvals.iso(approvals.now_utc()))
        req["id"] = "A90"
        project["approvals"].append(req)
        fm.save_project(self.mixer, project)
        with self.assertRaises(approvals.Refused) as e:
            approvals.authorise(self.mixer, "A90", "run-tests", req["scope"], cwd=self.app, record=False)
        self.assertIn("changed after it was granted", str(e.exception))  # a different signature domain
        self.assertEqual(approvals.request_state(self.mixer, t)["state"], "pending")

    def test_marking_a_request_pending_again_cannot_reopen_it(self):
        rid = self.plan_request()
        self.assertEqual(self.grant_plan(rid)[0], 0)
        project = self.project()
        project["approval_requests"][-1]["status"] = "pending"  # the unsigned lifecycle note, edited
        fm.save_project(self.mixer, project)
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "recorded")  # the signed approval decides
        self.assertNotEqual(self.grant_plan(rid)[0], 0)

    def test_a_newer_plan_request_supersedes_the_older(self):
        old, new = self.plan_request(), self.plan_request()
        self.assertEqual(approvals.request_state(self.mixer, old)["state"], "superseded")
        self.assertEqual(self.ask("yes", presented=old)["approval"]["state"], "invalid")
        self.assertEqual(self.ask("yes", presented="implementation-plan")["approval"]["request"], new)

    def test_phase_requests_bind_the_phase_approval(self):
        rid = approvals.record_request(self.mixer, "phase", phase="architecture")["id"]
        r = self.ask("yes", presented=rid)
        self.assertIn(f"approve-phase --mixer {self.mixer} --phase architecture --request {rid}",
                      r["plan"]["steps"][0]["commands"][0])
        with self.assertRaises(ValueError):
            approvals.approve_phase(self.mixer, "selection", "t", request=rid)  # another phase
        approvals.approve_phase(self.mixer, "architecture", "t", request=rid)
        self.assertEqual(self.project()["phases"]["architecture"]["request"], rid)
        self.assertEqual(approvals.request_state(self.mixer, rid)["state"], "recorded")

    def test_cli_request_records_and_prints_the_id(self):
        code, out = cli("request", "--mixer", self.mixer, "--cwd", self.app, "--unittest", "tests", "--uses", "1")
        self.assertEqual(code, 0, out)
        rid = self.project()["approval_requests"][-1]["id"]  # numbered by the keystore, never reused
        self.assertIn(f"recorded request {rid}", out)
        self.assertIn(f"--request {rid}", out)
        code, out = cli("request", "--mixer", self.mixer, "--cwd", self.app, "--unittest", "tests", "--no-record")
        self.assertEqual(len(self.project()["approval_requests"]), 1)
        code, out = cli("requests", "--mixer", self.mixer)
        self.assertIn(f"{rid} pending", out)

    def test_status_reports_requests_waiting_for_an_answer(self):
        rid = self.request_tests()
        lines = router.status_summary(self.mixer)["lines"]
        self.assertTrue(any(f"Approval requested, waiting for your answer: {rid}" in x for x in lines), lines)


class LifecycleTamperingTest(Base):
    """Improvement 02.1: the lifecycle of a request (pending, recorded, rejected, superseded) is decided by its record
    in the keystore, so no edit to project.json can reopen a closed request. Tests are numbered as in the brief; each
    checks that no approval is created and that no approval command is given for the request."""

    def edit_request(self, rid, fn):
        project = self.project()
        for r in project["approval_requests"]:
            if r.get("id") == rid:
                fn(r)
        fm.save_project(self.mixer, project)

    def store_and_state(self):
        import keystore
        store = keystore.open_keystore(approvals.project_root(self.mixer))
        pid = self.project()["project_id"]
        return keystore, store, pid

    def keep_keystore_state(self):
        """Tests here damage the keystore's record for this project (shared by every copy of the demo); put it back."""
        keystore, store, pid = self.store_and_state()
        path = os.path.join(store.folder, store._state_rel(pid))
        with open(path, "rb") as f:
            saved = f.read()

        def restore():
            with open(path, "wb") as f:
                f.write(saved)
        self.addCleanup(restore)

    def edit_lifecycle(self, fn):
        keystore, store, pid = self.store_and_state()
        with keystore._locked(store.folder):
            raw = store._json(store._state_rel(pid), {})
            fn(raw)
            store._write_json(store._state_rel(pid), raw)

    def nonce(self, rid):
        return [r for r in self.project()["approval_requests"] if r["id"] == rid][0]["nonce"]

    def assertRefused(self, rid, states, grant=None):
        before = self.approvals_now()
        st = approvals.request_state(self.mixer, rid)
        self.assertIn(st["state"], states, st)
        r = self.ask("yes", presented=rid)
        self.assertNotEqual(r["approval"]["state"], "confirmation-received", r["approval"])
        self.assertNoApprovalCommand(r, already_recorded=bool(r["approval"].get("recorded")))
        code, out = grant(rid) if grant else self.grant_plan(rid)
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.approvals_now(), before)
        self.assertFalse(fm.plan_approval(self.mixer) if not grant else False)
        return st

    def rejected(self):
        rid = self.plan_request()
        self.assertEqual(cli("reject", "--mixer", self.mixer, "--request", rid, "--reason", "no")[0], 0)
        return rid

    def test_01_rejected_request_edited_back_to_pending(self):
        rid = self.rejected()
        self.edit_request(rid, lambda r: r.update(status="pending"))
        self.assertRefused(rid, ("rejected",))

    def test_02_superseded_request_edited_back_to_pending(self):
        old = self.plan_request()
        self.plan_request()
        self.edit_request(old, lambda r: r.update(status="pending"))
        self.assertRefused(old, ("superseded",))

    def test_03_rejected_request_with_status_deleted(self):
        rid = self.rejected()
        self.edit_request(rid, lambda r: r.pop("status", None))
        self.assertRefused(rid, ("rejected",))

    def test_04_rejected_request_with_closed_at_modified(self):
        rid = self.rejected()
        self.edit_request(rid, lambda r: r.update(closed_at="1970-01-01T00:00:00+00:00"))
        self.assertRefused(rid, ("rejected",))

    def test_05_rejected_request_with_closed_reason_modified(self):
        rid = self.rejected()
        self.edit_request(rid, lambda r: r.update(closed_reason="the user changed their mind; reopen"))
        self.assertRefused(rid, ("rejected",))

    def test_06_older_plan_request_reopened_after_a_newer_one(self):
        old = self.plan_request()
        new = self.plan_request()
        project = self.project()  # remove the newer request entirely and make the old one look open
        project["approval_requests"] = [r for r in project["approval_requests"] if r["id"] != new]
        for r in project["approval_requests"]:
            if r["id"] == old:
                r.update(status="pending")
                r.pop("closed_at", None)
                r.pop("closed_reason", None)
        fm.save_project(self.mixer, project)
        self.assertRefused(old, ("superseded",))
        r = self.ask("yes", presented="implementation-plan")  # the step's latest request is the old one now
        self.assertNoApprovalCommand(r)

    def test_07_several_lifecycle_fields_modified_together(self):
        rid = self.rejected()
        self.edit_request(rid, lambda r: r.update(status="pending", closed_at=None, closed_reason=None))
        self.assertRefused(rid, ("rejected",))  # every unsigned field at once: still rejected
        self.edit_request(rid, lambda r: r.update(approved=True, state="pending", lifecycle="pending"))
        self.assertRefused(rid, ("invalid",))  # new fields are signed fields: the signature no longer matches

    def test_08_lifecycle_record_deleted(self):
        self.plan_request()  # make sure this project's keystore record exists
        self.keep_keystore_state()
        rid = self.plan_request()
        n = self.nonce(rid)
        self.edit_lifecycle(lambda st: st["requests"].pop(n))
        st = self.assertRefused(rid, ("unverifiable",))
        self.assertIn("no lifecycle record", st["why"])

    def test_09_duplicate_or_conflicting_lifecycle_records(self):
        self.plan_request()  # make sure this project's keystore record exists
        self.keep_keystore_state()
        rid = self.plan_request()
        project = self.project()  # the same signed request listed twice
        project["approval_requests"].append(dict(project["approval_requests"][-1]))
        fm.save_project(self.mixer, project)
        self.assertRefused(rid, ("invalid",))
        project = self.project()
        copy = dict(project["approval_requests"][-1], id="R90")  # a copy under another id: same nonce
        project["approval_requests"] = project["approval_requests"][:1] + [copy]
        fm.save_project(self.mixer, project)
        self.assertRefused("R90", ("invalid",))
        rid2 = self.request_tests()
        n = self.nonce(rid2)
        self.edit_lifecycle(lambda st: st["requests"][n].update(sha256="0" * 64))  # conflicts with the request
        self.assertRefused(rid2, ("invalid",), grant=self.grant_action)
        rid3 = self.request_tests()
        n3 = self.nonce(rid3)
        self.edit_lifecycle(lambda st: st["requests"][n3].update(id="R01"))  # names another request
        self.assertRefused(rid3, ("invalid",), grant=self.grant_action)

    def grant_action(self, rid):
        return cli("grant", "--mixer", self.mixer, "--request", rid, "--granted-by", "t", "--user-confirmed")

    def test_10_a_new_request_after_a_rejection_works(self):
        old = self.rejected()
        new = self.plan_request()
        self.assertNotEqual(old, new)
        r = self.ask("yes", presented=new)
        self.assertEqual(r["approval"]["state"], "confirmation-received")
        self.assertEqual(self.grant_plan(new)[0], 0)
        self.assertTrue(fm.plan_approval(self.mixer))
        self.assertEqual(approvals.request_state(self.mixer, old)["state"], "rejected")

    def test_11_a_new_request_after_supersession_works(self):
        old = self.plan_request()
        new = self.plan_request()
        self.assertEqual(self.ask("yes", presented="implementation-plan")["approval"]["request"], new)
        self.assertEqual(self.grant_plan(new)[0], 0)
        self.assertEqual(approvals.request_state(self.mixer, old)["state"], "superseded")
        self.assertNotEqual(self.grant_plan(old)[0], 0)

    def test_12_a_recorded_approval_stays_recorded(self):
        rid = self.plan_request()
        self.assertEqual(self.grant_plan(rid)[0], 0)
        count = len(self.project()["approvals"])
        self.edit_request(rid, lambda r: r.update(status="pending", closed_at=None))
        st = approvals.request_state(self.mixer, rid)
        self.assertEqual((st["state"], st["approval_state"]), ("recorded", "active"))
        self.assertNotEqual(self.grant_plan(rid)[0], 0)  # no second approval from one yes
        project = self.project()  # remove the approval itself: the request still cannot be granted again
        project["approvals"] = [a for a in project["approvals"] if a.get("request") != rid]
        fm.save_project(self.mixer, project)
        st = approvals.request_state(self.mixer, rid)
        self.assertEqual((st["state"], st["approval_state"]), ("recorded", "missing"))
        r = self.ask("yes", presented=rid)
        self.assertNoApprovalCommand(r)
        self.assertNotEqual(self.grant_plan(rid)[0], 0)
        self.assertEqual(len(self.project()["approvals"]), count - 1)

    def test_13_an_expired_request_stays_expired(self):
        self.plan_request()  # make sure this project's keystore record exists
        self.keep_keystore_state()
        rid = self.plan_request(valid_for="1m")
        later = approvals.now_utc() + timedelta(minutes=2)
        n = self.nonce(rid)
        self.edit_lifecycle(lambda st: st["requests"][n].update(valid_until="2999-01-01T00:00:00+00:00"))
        with mock.patch.object(approvals, "now_utc", return_value=later):
            self.assertRefused(rid, ("expired",))  # the signed validity still applies
            self.edit_request(rid, lambda r: r.update(valid_until="2999-01-01T00:00:00+00:00"))
            self.assertRefused(rid, ("invalid",))  # and editing it breaks the signature

    def test_14_an_unverifiable_lifecycle_fails_closed(self):
        self.plan_request()  # make sure this project's keystore record exists
        self.keep_keystore_state()
        rid = self.plan_request()
        n = self.nonce(rid)
        self.edit_lifecycle(lambda st: st["requests"][n].update(state="reopened"))
        self.assertRefused(rid, ("invalid",))
        self.edit_lifecycle(lambda st: st.update(requests=["not", "a", "map"]))
        self.assertRefused(rid, ("invalid",))
        keystore, store, pid = self.store_and_state()
        with open(os.path.join(store.folder, store._state_rel(pid)), "w") as f:
            f.write("{ not json")
        st = approvals.request_state(self.mixer, rid)
        self.assertEqual(st["state"], "invalid")
        r = self.ask("yes", presented=rid)
        self.assertNoApprovalCommand(r)
        self.assertNotEqual(self.grant_plan(rid)[0], 0)

    def test_a_352_request_without_a_lifecycle_record_needs_a_new_request(self):
        self.plan_request()  # make sure this project's keystore record exists
        self.keep_keystore_state()
        rid = self.plan_request()
        n = self.nonce(rid)
        self.edit_lifecycle(lambda st: st["requests"].pop(n))
        self.edit_request(rid, lambda r: r.update(status="pending"))  # as 3.5.2 wrote it
        self.assertRefused(rid, ("unverifiable",))
        new = self.plan_request()
        self.assertEqual(self.grant_plan(new)[0], 0)

    def test_closed_requests_never_change_state(self):
        rid = self.rejected()
        with self.assertRaises(ValueError):
            approvals.close_request(self.mixer, rid, "rejected")
        with self.assertRaises(ValueError):
            approvals._claim(self.mixer, rid, "A99")
        keystore, store, pid = self.store_and_state()
        ok, had = store.close_request(pid, self.nonce(rid), "recorded", approval="A99")
        self.assertEqual((ok, had), (False, "rejected"))
        events = approvals.request_state(self.mixer, rid)["lifecycle"]
        self.assertEqual([e["state"] for e in events], ["pending", "rejected"])


class CompatibilityTest(Base):
    def test_grants_without_a_request_work_as_before(self):
        code, out = cli("grant", "--mixer", self.mixer, "--cwd", self.app, "--unittest", "tests", "--granted-by", "t",
                        "--user-confirmed", "--isolation", "sandbox")
        self.assertEqual(code, 0, out)
        rec = self.project()["approvals"][-1]
        self.assertNotIn("request", rec)
        approvals.authorise(self.mixer, rec["id"], "run-tests", rec["scope"], cwd=self.app, record=False)
        approvals.approve_plan(self.mixer, "t")
        self.assertTrue(fm.plan_approval(self.mixer))

    def test_existing_records_are_not_invalidated(self):
        d = Demo()  # the demo with its plan approved the 3.5.1 way (no request)
        self.addCleanup(d.close)
        self.assertTrue(fm.plan_approval(d.mixer))
        self.assertEqual({s for s, _ in d.status().values()}, {"done"})

    def test_the_planner_presents_through_a_request(self):
        import capabilities as C
        step = C.plan(self.mixer, "code-implementation", scope={"units": ["IU002"]})["steps"][0]
        self.assertEqual(step["action"], "approve")
        self.assertIn("request-plan", step["commands"][0])
        self.assertNotIn("approve-plan", step["commands"][0])


if __name__ == "__main__":
    unittest.main()
