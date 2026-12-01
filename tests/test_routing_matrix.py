"""Improvement 01: natural-language routing accuracy (router.py).

A scenario matrix run against real workspaces (the finished demo, the Express example with two auth systems, a
workspace with a dashboard unit). Each row is one message, the context it arrives in (workspace, previous message,
what the previous reply asked approval for) and what the reading must be, or must not be.

Groups:
  questions      questions and requests for information show or describe; they never execute
  analysis       analysis requests run read-only analyses, scoped to their subject
  work           "work on X", "build X": the one capability, scoped, prerequisites from the planner
  selection      references to source apps and to earlier choices
  change         change requests, including ones without an alternative (never invented)
  not-change     sentences that mention a technology or a decision without changing it
  approval       a yes counts only for the operation the previous reply presented
  decline        no / not yet / wait never approve or run anything
  continue       continuing the workflow, and continuing with one capability
  new-project    a new project is never mixed into the existing one
  follow-up      short follow-ups and corrections, read with the previous message
  negative       negative instructions remove what they negate
  ambiguous      ambiguous requests ask one question instead of guessing
  remark         remarks and thanks do nothing

DefectRegressionTest has one test per defect found by running this matrix against 3.5.0 (each names the defect
number of docs/ROUTING-IMPROVEMENT-01.md).
"""

import os
import shutil
import tempfile
import unittest

import _helpers  # noqa: F401  (puts scripts/ on sys.path)
import router  # noqa: E402
from test_capabilities import Demo, articlemix, dashboard_ws, tree_hash  # noqa: E402

# (group, message, context, expectation). context: ws (demo | demo-unapproved | express | dash | none), previous,
# presented. expectation keys: intent, capability, mode, question, sources (subset), dimension, topic, features
# (subset of the matched or named features), units (the build step's units), change_from, change_to, ask (a question
# for the user is expected or not), not_intent, not_capability, filter.
MATRIX = [
    # ---- questions and requests for information: shown, never executed
    ("questions", "What have we accomplished so far?", {"ws": "demo"}, {"intent": "status"}),
    ("questions", "What's been done so far?", {"ws": "demo"}, {"intent": "status"}),
    ("questions", "How far along are we?", {"ws": "demo"}, {"intent": "status"}),
    ("questions", "Is anything waiting for me?", {"ws": "demo"}, {"intent": "status"}),
    ("questions", "Give me a summary of where things stand", {"ws": "demo"}, {"intent": "status"}),
    ("questions", "What did we decide about the database?", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "mode": "show", "dimension": "database"}),
    ("questions", "Is the design approved?", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "mode": "show"}),
    ("questions", "Did the tests pass?", {"ws": "demo"},
     {"intent": "capability", "capability": "build-verification", "mode": "show"}),
    ("questions", "Which features did we drop?", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-selection", "mode": "show"}),
    ("questions", "Have we built the labels yet?", {"ws": "demo"},
     {"intent": "capability", "capability": "code-implementation", "mode": "show"}),
    ("questions", "Where is the final report?", {"ws": "demo"},
     {"intent": "capability", "capability": "final-reporting", "mode": "show"}),
    ("questions", "Tell me about the build", {"ws": "demo"},
     {"intent": "capability", "capability": "code-implementation", "mode": "show"}),
    ("questions", "Can you summarize the auth conflict?", {"ws": "express"},
     {"intent": "capability", "capability": "conflict-resolution", "mode": "show"}),
    ("questions", "Is SQLite a good choice?", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "mode": "show", "not_intent": "change"}),
    ("questions", "Should we implement the dashboard next?", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "question": True}),
    ("questions", "How would we build the dashboard?", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "question": True}),
    ("questions", "Do we need to redo the design?", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "question": True}),
    # ---- analysis: read-only, scoped
    ("analysis", "Can we make it work with App B's authentication?", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison", "dimension": "authentication", "sources": ["B"]}),
    ("analysis", "How does B handle sign-in compared to A?", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison", "dimension": "authentication",
      "sources": ["A", "B"]}),
    ("analysis", "Is A's auth compatible with B's?", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison", "dimension": "authentication"}),
    ("analysis", "Check whether the two apps can work together", {"ws": "demo"},
     {"intent": "capability", "capability": "compatibility-analysis", "mode": "run"}),
    ("analysis", "Look at the conflicts", {"ws": "demo"},
     {"intent": "capability", "capability": "conflict-resolution", "mode": "show"}),
    ("analysis", "Check the conflicts", {"ws": "demo"},
     {"intent": "capability", "capability": "conflict-resolution", "mode": "show"}),
    ("analysis", "Review the architecture", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "mode": "show"}),
    ("analysis", "Go over the build plan with me", {"ws": "demo"},
     {"intent": "capability", "capability": "implementation-planning", "mode": "show"}),
    ("analysis", "merge the two auth systems", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison", "not_intent": "workflow"}),
    ("analysis", "Compare how they use JWT", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison", "not_intent": "change"}),
    # ---- work on one thing
    ("work", "Let's work on the dashboard now.", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "units": ["IU001", "IU002"]}),
    ("work", "Start on the dashboard", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "units": ["IU001", "IU002"]}),
    ("work", "Build the dashboard", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "units": ["IU001", "IU002"]}),
    ("work", "Let's work on the design now", {"ws": "demo"},
     {"intent": "capability", "capability": "architecture-design", "mode": "run"}),
    ("work", "carry on with the build", {"ws": "dash"},
     {"intent": "capability", "capability": "code-implementation", "not_intent": "workflow"}),
    ("work", "Implement the features I selected", {"ws": "demo"},
     {"intent": "capability", "capability": "code-implementation", "features": ["A-F001", "B-F001"]}),
    # ---- selection, sources and earlier choices
    ("selection", "I want the login experience from App A.", {"ws": "express"},
     {"intent": "capability", "capability": "feature-selection", "sources": ["A"], "dimension": "authentication",
      "features": ["A-F01"]}),
    ("selection", "Take the comments from B", {"ws": "express"},
     {"intent": "capability", "capability": "feature-selection", "sources": ["B"], "features": ["B-F06", "B-F07"]}),
    ("selection", "Keep everything from Jotter", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-selection", "sources": ["A"]}),
    ("selection", "Leave out B's comment deletion", {"ws": "express"},
     {"intent": "capability", "capability": "feature-selection", "sources": ["B"]}),
    ("selection", "Which features does Labeller have?", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-extraction", "mode": "show", "sources": ["B"]}),
    ("selection", "Show me what app A can do", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-extraction", "mode": "show", "sources": ["A"]}),
    # ---- change requests
    ("change", "I don't like our current database choice.", {"ws": "demo"},
     {"intent": "change", "change_from": "SQLite", "change_to": None, "ask": True}),
    ("change", "Can we use something other than SQLite?", {"ws": "demo"},
     {"intent": "change", "change_from": "SQLite", "change_to": None, "ask": True}),
    ("change", "I'm not happy with the auth approach", {"ws": "express"},
     {"intent": "change", "change_to": None, "ask": True}),
    ("change", "Would it be possible to swap the database?", {"ws": "demo"},
     {"intent": "change", "change_to": None, "ask": True}),
    ("change", "Let's use PostgreSQL", {"ws": "demo"}, {"intent": "change", "change_to": "PostgreSQL"}),
    ("change", "Switch back to SQLite", {"ws": "express"}, {"intent": "change", "change_to": "SQLite"}),
    ("change", "OK, continue, but switch to PostgreSQL", {"ws": "demo"},
     {"intent": "change", "change_to": "PostgreSQL", "not_intent": "workflow"}),
    ("change", "Actually, use Postgres for the database", {"ws": "demo"},
     {"intent": "change", "change_to": "PostgreSQL"}),
    ("change", "What's the risk of switching to Postgres?", {"ws": "demo"},
     {"intent": "change", "change_to": "PostgreSQL"}),
    ("change", "I changed my mind about the labels", {"ws": "demo"}, {"intent": "change", "ask": True}),
    ("change", "Looks good, but drop B-F003", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-selection", "not_intent": "approve"}),
    # ---- not a change
    ("not-change", "Keep SQLite", {"ws": "demo"}, {"not_intent": "change"}),
    ("not-change", "Don't change the database", {"ws": "demo"}, {"not_intent": "change"}),
    ("not-change", "Use the existing tests", {"ws": "demo"}, {"not_intent": "change"}),
    ("not-change", "They use JWT for sessions, right?", {"ws": "express"}, {"not_intent": "change"}),
    # ---- approvals: only what the previous reply presented
    ("approval", "yes", {"ws": "demo-unapproved", "presented": "implementation-plan"},
     {"intent": "approve", "capability": "implementation-planning", "ask": False}),
    ("approval", "approved, go ahead", {"ws": "demo-unapproved", "presented": "implementation-plan"},
     {"intent": "approve", "capability": "implementation-planning", "ask": False}),
    ("approval", "yes", {"ws": "demo-unapproved"}, {"intent": "approve", "ask": True}),
    ("approval", "yes", {"ws": "demo-unapproved", "presented": "architecture-design"},
     {"intent": "approve", "ask": True}),
    ("approval", "approve the selection", {"ws": "demo-unapproved"}, {"intent": "approve", "ask": True}),
    # ---- decline
    ("decline", "No", {"ws": "demo-unapproved", "presented": "implementation-plan"}, {"intent": "decline"}),
    ("decline", "not yet", {"ws": "demo-unapproved", "presented": "implementation-plan"}, {"intent": "decline"}),
    ("decline", "Don't approve the plan yet", {"ws": "demo-unapproved"}, {"intent": "decline", "not_intent": "approve"}),
    ("decline", "hold on", {"ws": "demo"}, {"intent": "decline"}),
    ("decline", "stop", {"ws": "demo"}, {"intent": "decline"}),
    # ---- continue
    ("continue", "continue", {"ws": "dash"}, {"intent": "workflow"}),
    ("continue", "next", {"ws": "dash"}, {"intent": "workflow"}),
    ("continue", "keep going", {"ws": "dash"}, {"intent": "workflow"}),
    ("continue", "ok, carry on", {"ws": "dash"}, {"intent": "workflow"}),
    ("continue", "what's next?", {"ws": "dash"}, {"intent": "status"}),
    # ---- new projects
    ("new-project", "Start a new project combining ./x and ./y", {"ws": "demo"}, {"intent": "new-project", "ask": True}),
    ("new-project", "mix ./other-a and ./other-b into one app", {"ws": "demo"}, {"intent": "workflow", "ask": True}),
    ("new-project", "mix these two apps into one notes tool", {"ws": "none"}, {"intent": "workflow"}),
    ("new-project", "add https://github.com/acme/extra as another source", {"ws": "demo"},
     {"intent": "capability", "capability": "source-reconnaissance", "action": "redo"}),
    # ---- follow-ups and corrections, with the previous message
    ("follow-up", "and the databases?", {"ws": "express", "previous": "Compare their authentication systems"},
     {"intent": "capability", "capability": "feature-comparison", "dimension": "database"}),
    ("follow-up", "what about B?", {"ws": "express", "previous": "Compare their authentication systems"},
     {"intent": "capability", "capability": "feature-comparison", "sources": ["B"]}),
    ("follow-up", "all of them", {"ws": "demo", "previous": "Show me the unresolved conflicts"},
     {"intent": "capability", "capability": "conflict-resolution", "mode": "show", "filter": "all"}),
    ("follow-up", "no, I meant the accounts", {"ws": "dash", "previous": "implement the dashboard"},
     {"intent": "capability", "capability": "code-implementation", "units": ["IU001"]}),
    ("follow-up", "actually, the database", {"ws": "express", "previous": "compare the auth"},
     {"intent": "capability", "capability": "feature-comparison", "dimension": "database"}),
    ("follow-up", "and the plan?", {"ws": "demo", "previous": "show me the architecture"},
     {"intent": "capability", "capability": "implementation-planning", "mode": "show"}),
    ("follow-up", "same for comments", {"ws": "express", "previous": "compare the auth"},
     {"intent": "capability", "capability": "feature-comparison", "topic": "comments"}),
    ("follow-up", "and B?", {"ws": "express"}, {"intent": "unclear", "ask": True}),
    ("follow-up", "no, I meant the comments", {"ws": "express"}, {"intent": "unclear", "ask": True}),
    # ---- negative instructions
    ("negative", "Compare the auth but don't build anything", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison"}),
    ("negative", "Don't implement anything yet, just plan it", {"ws": "demo"},
     {"intent": "capability", "capability": "implementation-planning"}),
    ("negative", "Plan the build, but don't start coding", {"ws": "demo"},
     {"intent": "capability", "capability": "implementation-planning"}),
    ("negative", "Without running tests, show me the security findings", {"ws": "demo"},
     {"intent": "capability", "capability": "security-analysis", "mode": "show"}),
    ("negative", "Don't run the whole thing, just extract the features", {"ws": "demo"},
     {"intent": "capability", "capability": "feature-extraction"}),
    ("negative", "Don't build the dashboard", {"ws": "dash"}, {"not_capability": "code-implementation"}),
    # ---- ambiguous
    ("ambiguous", "fix it", {"ws": "demo"}, {"intent": "unclear", "ask": True}),
    ("ambiguous", "make it better", {"ws": "demo"}, {"intent": "unclear", "ask": True}),
    ("ambiguous", "the dashboard", {"ws": "dash"}, {"intent": "unclear", "ask": True}),
    ("ambiguous", "do the thing with the stuff", {"ws": "demo"}, {"intent": "unclear", "ask": True}),
    ("ambiguous", "I wrote some tests myself", {"ws": "demo"}, {"not_intent": "capability"}),
    # ---- remarks
    ("remark", "I like the design", {"ws": "demo"}, {"intent": "remark"}),
    ("remark", "thanks", {"ws": "demo"}, {"intent": "remark"}),
    ("remark", "nice", {"ws": "demo"}, {"intent": "remark"}),
    # ---- held-out phrasings: written after the matrix passed, measured once, then fixed where the cause was general
    ('held-out-a', 'Which source has better authentication?', {'ws': 'express'}, {'capability': 'feature-comparison'}),
    ('held-out-a', "Put B's comments in the app", {'ws': 'express'}, {'capability': 'feature-selection', 'sources': ['B']}),
    ('held-out-a', 'Do we have any open conflicts?', {'ws': 'demo'}, {'capability': 'conflict-resolution', 'mode': 'show'}),
    ('held-out-a', "What's left to do?", {'ws': 'demo'}, {'intent': 'status'}),
    ('held-out-a', 'Can you show me the data model?', {'ws': 'demo'}, {'capability': 'architecture-design', 'mode': 'show'}),
    ('held-out-a', 'Go ahead with the build plan', {'ws': 'dash'}, {'capability': 'implementation-planning', 'not_intent': 'workflow'}),
    ('held-out-a', "Let's get the tests running", {'ws': 'demo'}, {'capability': 'build-verification'}),
    ('held-out-a', "I'd rather use MySQL", {'ws': 'demo'}, {'intent': 'change', 'change_to': 'MySQL'}),
    ('held-out-a', 'Not sure about SQLite, what else is there?', {'ws': 'demo'}, {'intent': 'change', 'change_to': None}),
    ('held-out-a', 'Hmm, maybe later', {'ws': 'demo'}, {'intent': 'decline'}),
    ('held-out-a', "Show me B's features", {'ws': 'express'}, {'capability': 'feature-extraction', 'mode': 'show', 'sources': ['B']}),
    ('held-out-a', 'How is the dashboard coming along?', {'ws': 'dash'}, {'capability': 'code-implementation', 'mode': 'show'}),
    ('held-out-a', 'Did the security audit find anything?', {'ws': 'demo'}, {'capability': 'security-analysis', 'mode': 'show'}),
    ('held-out-a', 'Which features are we keeping?', {'ws': 'demo'}, {'capability': 'feature-selection', 'mode': 'show'}),
    ('held-out-a', 'Dump the labels feature', {'ws': 'demo'}, {'capability': 'feature-selection'}),
    ('held-out-a', 'Explain the decision about the database', {'ws': 'demo'}, {'capability': 'architecture-design', 'mode': 'show'}),
    ('held-out-a', 'Start building', {'ws': 'dash'}, {'capability': 'code-implementation'}),
    ('held-out-a', 'Is there anything I need to approve?', {'ws': 'demo-unapproved'}, {'intent': 'status'}),
    ('held-out-a', "Please don't touch the database", {'ws': 'demo'}, {'not_intent': 'change', 'not_capability': 'architecture-design'}),
    ('held-out-a', "What's different between the two auth setups?", {'ws': 'express'}, {'capability': 'feature-comparison'}),
    ('held-out-a', 'and the security?', {'ws': 'demo', 'previous': 'show me the architecture'}, {'capability': 'security-analysis', 'mode': 'show'}),
    ('held-out-a', 'sure', {'ws': 'demo-unapproved', 'presented': 'implementation-plan'}, {'intent': 'approve', 'ask': False}),
    ('held-out-a', 'ok but only A-F001', {'ws': 'demo-unapproved', 'presented': 'implementation-plan'}, {'not_intent': 'approve'}),
    ('held-out-a', 'Compare A and B', {'ws': 'express'}, {'capability': 'feature-comparison', 'sources': ['A', 'B']}),
    ('held-out-a', 'Redo the architecture with PostgreSQL', {'ws': 'demo'}, {'intent': 'change', 'change_to': 'PostgreSQL'}),
    ('held-out-a', 'Why is the build plan waiting?', {'ws': 'demo-unapproved'}, {'not_intent': 'approve'}),
    ('held-out-a', 'Should we drop B-F003?', {'ws': 'demo'}, {'capability': 'feature-selection', 'question': True}),
    ('held-out-a', 'Let me see the conflicts for authentication', {'ws': 'express'}, {'capability': 'conflict-resolution', 'mode': 'show', 'dimension': 'authentication'}),
    ('held-out-a', 'Write the code for the accounts', {'ws': 'dash'}, {'capability': 'code-implementation', 'units': ['IU001']}),
    ('held-out-a', 'I want to start fresh with two new apps', {'ws': 'demo'}, {'not_intent': 'capability'}),
    ('held-out-b', 'What does app B do for logins?', {'ws': 'express'}, {'capability': 'feature-extraction', 'mode': 'show', 'sources': ['B']}),
    ('held-out-b', "Let's bring over the article editing from RealWorld", {'ws': 'express'}, {'capability': 'feature-selection', 'sources': ['B']}),
    ('held-out-b', 'Any blockers?', {'ws': 'demo-unapproved'}, {'intent': 'status'}),
    ('held-out-b', 'Can I get a list of every feature?', {'ws': 'demo'}, {'capability': 'feature-extraction', 'mode': 'show'}),
    ('held-out-b', 'Hold off on the build for now', {'ws': 'dash'}, {'intent': 'decline'}),
    ('held-out-b', 'We should go with Postgres', {'ws': 'demo'}, {'intent': 'change', 'change_to': 'PostgreSQL'}),
    ('held-out-b', 'The database choice feels wrong', {'ws': 'demo'}, {'intent': 'change', 'change_to': None}),
    ('held-out-b', 'Okay, approve it', {'ws': 'demo-unapproved', 'presented': 'implementation-plan'}, {'intent': 'approve', 'ask': False}),
    ('held-out-b', 'approve it', {'ws': 'demo-unapproved'}, {'intent': 'approve', 'ask': True}),
    ('held-out-b', 'Which tests cover the labels?', {'ws': 'demo'}, {'capability': 'build-verification', 'mode': 'show'}),
    ('held-out-b', 'How risky is the merge?', {'ws': 'demo'}, {'capability': 'compatibility-analysis', 'mode': 'show'}),
    ('held-out-b', 'Rerun the verification', {'ws': 'demo'}, {'capability': 'build-verification', 'mode': 'run'}),
    ('held-out-b', 'Start the design', {'ws': 'demo'}, {'capability': 'architecture-design'}),
    ('held-out-b', "Tell me what's in the build plan", {'ws': 'demo'}, {'capability': 'implementation-planning', 'mode': 'show'}),
    ('held-out-b', 'Skip the security audit', {'ws': 'demo'}, {'not_capability': 'security-analysis'}),
    ('held-out-b', 'what about the comments?', {'ws': 'express', 'previous': 'I want the login experience from App A.'}, {'capability': 'feature-selection'}),
    ('held-out-b', 'no, from B', {'ws': 'express', 'previous': 'I want the login experience from App A.'}, {'capability': 'feature-selection', 'sources': ['B']}),
    ('held-out-b', 'Is the build finished?', {'ws': 'demo'}, {'capability': 'code-implementation', 'mode': 'show'}),
    ('held-out-b', 'Combine the two notes features', {'ws': 'demo'}, {'not_intent': 'workflow'}),
    ('held-out-b', 'Make the labels case-insensitive', {'ws': 'demo'}, {'not_intent': 'workflow'}),
    ('held-out-b', 'Why did you choose SQLite?', {'ws': 'demo'}, {'capability': 'architecture-design', 'not_intent': 'change'}),
    ('held-out-b', "Let's not use JWT", {'ws': 'express'}, {'not_intent': 'approve'}),
    ('held-out-b', 'great, next step', {'ws': 'dash'}, {'intent': 'workflow'}),
    ('held-out-b', 'Can you check if A and B use the same database?', {'ws': 'express'}, {'capability': 'feature-comparison'}),
    ('held-out-b', 'Show me only the high severity conflicts', {'ws': 'demo'}, {'capability': 'conflict-resolution', 'mode': 'show'}),
    ('held-out-b', 'Throw away the plan and start the build plan again', {'ws': 'demo'}, {'capability': 'implementation-planning'}),
    ('held-out-b', "Use B's authentication instead of A's", {'ws': 'express'}, {'not_intent': 'workflow'}),
    ('held-out-b', 'Is everything verified?', {'ws': 'demo'}, {'capability': 'build-verification', 'mode': 'show'}),
    ('held-out-b', "I'm done for today", {'ws': 'demo'}, {'not_intent': 'capability'}),
    ('held-out-b', 'please continue with the plan', {'ws': 'demo'}, {'capability': 'implementation-planning'}),
    ('held-out-c', "Let's see the security report", {'ws': 'demo'}, {'capability': 'security-analysis', 'mode': 'show'}),
    # ---- 3.4 commands keep working
    ("commands", "design", {"ws": "demo"}, {"intent": "capability", "capability": "architecture-design"}),
    ("commands", "test", {"ws": "demo"}, {"intent": "capability", "capability": "build-verification"}),
    ("commands", "/feature-mixer build", {"ws": "demo"}, {"intent": "capability", "capability": "code-implementation"}),
    ("commands", "/feature-mixer compare their auth", {"ws": "express"},
     {"intent": "capability", "capability": "feature-comparison"}),
]


class Workspaces(object):
    """One copy of each workspace for the whole matrix (respond() never writes; checked below)."""

    def __init__(self):
        self.demo = Demo()
        self.demo_unapproved = Demo(approve=False)
        # Improvement 02: the plan is presented through a recorded request, so a yes can be bound to it
        import approvals
        self.plan_request = approvals.record_request(self.demo_unapproved.mixer, "plan")["id"]
        self.express_dir, self.express = articlemix()
        self.dash = dashboard_ws()
        self.none = os.path.join(tempfile.mkdtemp(), "mixer")

    def mixer(self, name):
        return {"demo": self.demo.mixer, "demo-unapproved": self.demo_unapproved.mixer, "express": self.express,
                "dash": self.dash.mixer, "none": self.none}[name]

    def close(self):
        self.demo.close()
        self.demo_unapproved.close()
        shutil.rmtree(self.express_dir, True)
        self.dash.close()
        shutil.rmtree(os.path.dirname(self.none), True)


def reading(ws, text, ctx):
    mixer = ws.mixer(ctx.get("ws", "demo"))
    context = {k: ctx[k] for k in ("previous", "presented") if ctx.get(k)}
    return router.respond(mixer, text, context=context)


def problems(r, want):
    u = r["understood"]
    s = u["scope"]
    out = []

    def check(key, got):
        if key in want and want[key] != got:
            out.append(f"{key}: got {got!r}, want {want[key]!r}")
    check("intent", u["intent"])
    check("capability", u["capability"])
    check("mode", u["mode"])
    check("question", bool(u.get("question")))
    check("dimension", s.get("dimension"))
    check("topic", s.get("topic"))
    check("filter", s.get("filter"))
    if "sources" in want and not set(want["sources"]) <= set(s.get("source_apps") or []):
        out.append(f"sources: got {s.get('source_apps')}, want at least {want['sources']}")
    if "features" in want:
        have = set(s.get("features") or []) | set((s.get("matches") or {}).get("features") or [])
        if not set(want["features"]) <= have:
            out.append(f"features: got {sorted(have)}, want at least {want['features']}")
    ch = s.get("change") or {}
    if "change_from" in want and ch.get("from") != want["change_from"]:
        out.append(f"change_from: got {ch.get('from')!r}, want {want['change_from']!r}")
    if "change_to" in want and ch.get("to") != want["change_to"]:
        out.append(f"change_to: got {ch.get('to')!r}, want {want['change_to']!r}")
    if "ask" in want and bool(r.get("ask_user")) != want["ask"]:
        out.append(f"ask: got {r.get('ask_user')!r}, want {'a question' if want['ask'] else 'none'}")
    if "not_intent" in want and u["intent"] == want["not_intent"]:
        out.append(f"must not be {want['not_intent']}")
    if "not_capability" in want and u["capability"] == want["not_capability"]:
        out.append(f"must not be {want['not_capability']}")
    steps = ((r.get("plan") or {}).get("steps") or [])
    if "units" in want:
        got = next((x.get("units") for x in steps if x.get("units") is not None), None)
        if got != want["units"]:
            out.append(f"units: got {got}, want {want['units']}")
    if "action" in want:
        mine = [x["action"] for x in steps if x.get("capability") == u["capability"]]
        if want["action"] not in mine:
            out.append(f"action: got {mine}, want {want['action']}")
    if u.get("question") or want.get("question"):
        # a question gets no plan to do (only a question back), or a plan marked not to be executed
        if r.get("plan") is not None and r["plan"].get("execute") is not False:
            out.append("a question must come back with plan.execute false")
    return out


class RoutingMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = Workspaces()
        cls.before = {n: tree_hash(cls.ws.mixer(n)) for n in ("demo", "demo-unapproved", "express", "dash")}

    @classmethod
    def tearDownClass(cls):
        cls.ws.close()

    def test_matrix(self):
        for group, text, ctx, want in MATRIX:
            with self.subTest(group=group, text=text, ctx=ctx):
                r = reading(self.ws, text, ctx)
                self.assertEqual(problems(r, want), [], r["understood"])

    def test_reading_never_writes_a_workspace(self):
        for _group, text, ctx, _want in MATRIX:
            reading(self.ws, text, ctx)
        for n, h in self.before.items():
            self.assertEqual(tree_hash(self.ws.mixer(n)), h, n)
        self.assertFalse(os.path.exists(self.ws.none))

    def test_every_group_has_scenarios(self):
        groups = {g for g, *_ in MATRIX}
        for g in ("questions", "analysis", "work", "selection", "change", "not-change", "approval", "decline",
                  "continue", "new-project", "follow-up", "negative", "ambiguous", "remark", "commands"):
            self.assertIn(g, groups)
        self.assertGreaterEqual(len(MATRIX), 150)


class DefectRegressionTest(unittest.TestCase):
    """One test per routing defect found in 3.5.0 (docs/ROUTING-IMPROVEMENT-01.md lists them)."""

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspaces()

    @classmethod
    def tearDownClass(cls):
        cls.ws.close()

    def r(self, text, ws="demo", **ctx):
        return reading(self.ws, text, dict(ctx, ws=ws))

    def test_R01_two_capabilities_in_one_message_are_two_tasks(self):
        # 3.5.1 asked "which one?" here; since Improvement 03 (3.6.0) both are kept as separate tasks
        u = router.understand("compare and group the features")
        self.assertEqual(u["intent"], "compound")
        caps = [t["capability"] for t in u["tasks"]]
        self.assertEqual(caps, ["feature-comparison", "feature-classification"])
        self.assertEqual(u["tasks"][0]["depends_on"], [])  # independent: neither needs the other
        self.assertEqual(u["tasks"][1]["depends_on"], [])
        r = router.respond(os.path.join(tempfile.gettempdir(), "no-such-mixer"), "compare and group the features")
        self.assertIn("there is no project yet", r["ask_user"])
        # when one needs the other, both stay and the plan comes first; the 3.5.1 reading kept only the tests
        u = router.understand("run the tests and plan the build")
        by = {t["capability"]: t for t in u["tasks"]}
        self.assertEqual(by["build-verification"]["depends_on"], [by["implementation-planning"]["id"]])

    def test_R02_a_lone_weak_word_does_not_run_a_step(self):
        for text in ("I like the design", "the tests", "nice modules"):
            self.assertNotEqual((router.understand(text)["intent"], router.understand(text)["mode"]),
                                ("capability", "run"), text)

    def test_R03_negated_approval_is_a_decline(self):
        r = self.r("Don't approve the plan yet", ws="demo-unapproved")
        self.assertEqual(r["understood"]["intent"], "decline")
        self.assertIsNone(r["plan"])

    def test_R04_a_yes_needs_the_presented_operation(self):
        r = self.r("yes", ws="demo-unapproved")
        self.assertEqual(r["understood"]["intent"], "approve")
        self.assertTrue(r["ask_user"])
        self.assertFalse((r.get("plan") or {}).get("steps"))
        r = self.r("yes", ws="demo-unapproved", presented="implementation-plan")
        self.assertIn("approve-plan", r["plan"]["steps"][0]["commands"][0])
        r = self.r("yes", ws="demo-unapproved", presented="architecture-design")
        self.assertTrue(r["ask_user"])
        self.assertFalse((r.get("plan") or {}).get("steps"))

    def test_R05_a_yes_with_a_modification_is_not_an_approval(self):
        r = self.r("looks good, but drop B-F003", ws="demo-unapproved", presented="implementation-plan")
        self.assertNotEqual(r["understood"]["intent"], "approve")

    def test_R06_a_question_never_executes(self):
        r = self.r("Should we implement the dashboard next?", ws="dash")
        self.assertTrue(r["understood"]["question"])
        self.assertIs(r["plan"]["execute"], False)
        self.assertIn("nothing runs", r["say"])

    def test_R07_continue_with_a_change_is_a_change(self):
        u = self.r("OK, continue, but switch to PostgreSQL")["understood"]
        self.assertEqual(u["intent"], "change")

    def test_R08_a_change_without_an_alternative_asks_and_invents_nothing(self):
        r = self.r("I don't like our current database choice.")
        ch = r["understood"]["scope"]["change"]
        self.assertEqual((ch["from"], ch["to"]), ("SQLite", None))
        self.assertIn("SQLite", r["ask_user"])
        self.assertIsNone(r["plan"])

    def test_R09_mentioning_a_technology_is_not_a_change(self):
        for text in ("Compare how they use JWT", "They use JWT for sessions, right?", "Keep SQLite"):
            self.assertNotEqual(self.r(text, ws="express")["understood"]["intent"], "change", text)

    def test_R10_a_scoped_merge_is_not_the_whole_workflow(self):
        self.assertNotEqual(self.r("merge the two auth systems", ws="express")["understood"]["intent"], "workflow")

    def test_R11_looking_at_results_does_not_reopen_a_step(self):
        for text in ("Check the conflicts", "Look at the conflicts", "Review the architecture"):
            self.assertEqual(self.r(text)["understood"]["mode"], "show", text)

    def test_R12_source_apps_are_named_by_letter_and_name(self):
        s = self.r("I want the login experience from App A.", ws="express")["understood"]["scope"]
        self.assertEqual(s["source_apps"], ["A"])
        self.assertIn("A-F01", s["matches"]["features"])  # Sign in
        self.assertFalse([f for f in s["matches"]["features"] if not f.startswith("A-")])  # nothing from B
        self.assertEqual(self.r("Keep everything from Jotter")["understood"]["scope"]["source_apps"], ["A"])

    def test_R13_status_questions_in_other_words(self):
        for text in ("What have we accomplished so far?", "What's been done so far?", "Is anything waiting for me?"):
            self.assertEqual(self.r(text)["understood"]["intent"], "status", text)

    def test_R14_new_sources_in_an_existing_project_are_not_silently_ignored(self):
        r = self.r("mix ./other-a and ./other-b into one app")
        self.assertTrue(r["ask_user"])
        self.assertIn("new project", r["ask_user"])
        r = self.r("add https://github.com/acme/extra as another source")
        step = [s for s in r["plan"]["steps"] if s["capability"] == "source-reconnaissance"][0]
        self.assertEqual(step["action"], "redo")
        self.assertIn("source add https://github.com/acme/extra", " ".join(step["commands"]))

    def test_R15_follow_ups_use_the_previous_message(self):
        u = self.r("and the databases?", ws="express", previous="Compare their authentication systems")["understood"]
        self.assertEqual((u["capability"], u["scope"]["dimension"]), ("feature-comparison", "database"))
        self.assertTrue(self.r("and B?", ws="express")["ask_user"])

    def test_R16_negative_instructions_remove_what_they_negate(self):
        self.assertEqual(self.r("Don't implement anything yet, just plan it")["understood"]["capability"],
                         "implementation-planning")
        self.assertNotEqual(self.r("Don't build the dashboard", ws="dash")["understood"]["capability"],
                            "code-implementation")

    def test_R17_topic_scoped_compatibility_is_a_comparison(self):
        u = self.r("Is A's auth compatible with B's?", ws="express")["understood"]
        self.assertEqual((u["capability"], u["scope"]["dimension"]), ("feature-comparison", "authentication"))

    def test_R18_work_on_a_feature_is_scoped(self):
        r = self.r("Let's work on the dashboard now.", ws="dash")
        self.assertEqual(r["understood"]["capability"], "code-implementation")
        self.assertEqual(r["plan"]["steps"][-1]["units"], ["IU001", "IU002"])

    def test_R19_previously_selected_features(self):
        s = self.r("Implement the features I selected")["understood"]["scope"]
        self.assertTrue(set(s["features"]) >= {"A-F001", "B-F001"}, s)

    def test_R21_ask_cli_takes_the_conversation_context(self):
        from test_capabilities import run_fm
        import json
        mixer = self.ws.mixer("demo-unapproved")
        out = json.loads(run_fm("--mixer", mixer, "ask", "--json", "--presented", "implementation-plan", "--", "yes").stdout)
        self.assertEqual((out["understood"]["intent"], out["ask_user"]), ("approve", None))
        out = json.loads(run_fm("--mixer", self.ws.mixer("express"), "ask", "--json", "--previous",
                                "Compare their authentication systems", "--", "and the databases?").stdout)
        self.assertEqual(out["understood"]["scope"]["dimension"], "database")

    def test_R20_plural_and_singular_topics_match(self):
        s = self.r("Take the comments from B", ws="express")["understood"]["scope"]
        self.assertTrue({"B-F06", "B-F07", "B-F08"} <= set(s["matches"]["features"]), s["matches"])


if __name__ == "__main__":
    unittest.main()
