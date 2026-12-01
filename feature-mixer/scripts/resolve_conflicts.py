#!/usr/bin/env python3
"""Conflict resolution options: alternatives, trade-offs, the safest option and how to verify it.

Usage:
    python3 resolve_conflicts.py MIXER_DIR [--write] [--json]
    python3 resolve_conflicts.py --matrix mixer/compat/compatibility-matrix.json [--json]

For every open conflict (from compatibility-matrix.json, or compatibility-report.json when there is no
matrix) it lists the integration strategies that apply to that kind of conflict, compares them on risk,
effort, reversibility and data-loss risk, names the safest feasible one, and lists what must be verified
if it is chosen. It never decides: the user does (compat/resolutions.json, approvals.py).

A conflict is "not integrable" when the only feasible strategies are to choose one side, drop or defer
a feature (for example two hard requirements that contradict each other). Feature Mixer then stops and
asks instead of forcing the integration.

Ranking (deterministic): feasible first, then data-loss risk, risk, reversibility, effort. Drop, defer
and choose-one are listed but never named safest while another feasible strategy exists.

Writes mixer/compat/resolution-options.json and .md with --write.
Exit codes: 0 every open conflict has an integrable option, 1 some conflict is not integrable, 2 bad input.
Standard library only, Python 3.8+, no network.
"""

import argparse
import json
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from mixerlib import load_json  # noqa: E402

RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}
REVERSIBILITY = {"easy": 0, "moderate": 1, "hard": 2}
EFFORT = {"S": 0, "M": 1, "L": 2, "XL": 3}
GIVE_UP = ("drop", "defer", "choose-one")

STRATEGIES = {
    "namespace": {"title": "Rename or namespace one side (path, table, env var, port)", "risk": "low",
                  "effort": "S", "reversibility": "easy", "data_loss": "none",
                  "verify": ["re-run check_compatibility.py / compat_matrix.py: the collision is gone",
                             "tests of both features pass on the new names", "update every client of the old name"]},
    "adapter": {"title": "Keep both behind an adapter (anti-corruption layer) that converts at the edge",
                "risk": "low", "effort": "M", "reversibility": "easy", "data_loss": "none",
                "verify": ["contract tests for both old and new shapes through the adapter",
                           "round-trip test: convert and convert back gives the same value"]},
    "unify": {"title": "Adopt one implementation and move the other feature onto it", "risk": "medium",
              "effort": "M", "reversibility": "moderate", "data_loss": "low",
              "verify": ["the moved feature's original acceptance tests pass on the adopted implementation",
                         "regression suite of the adopted side still passes"]},
    "migrate-data": {"title": "Migrate data to one schema with a reversible, tested migration", "risk": "medium",
                     "effort": "M", "reversibility": "moderate", "data_loss": "low",
                     "verify": ["dry run on a copy; row counts and checksums match before and after",
                                "rollback script restores the copy exactly",
                                "values that cannot be converted are listed, never dropped silently"]},
    "version-api": {"title": "Version the API: old contract kept (v1), unified contract added (v2)",
                    "risk": "low", "effort": "M", "reversibility": "easy", "data_loss": "none",
                    "verify": ["contract tests for v1 and v2", "deprecation path documented"]},
    "configurable": {"title": "Make the differing behaviour a setting with a documented default", "risk": "low",
                     "effort": "S", "reversibility": "easy", "data_loss": "none",
                     "verify": ["tests for each setting value", "the default matches the user's decision"]},
    "separate-service": {"title": "Run one side as its own service and integrate over HTTP or events",
                         "risk": "medium", "effort": "L", "reversibility": "moderate", "data_loss": "none",
                         "verify": ["integration test across the service boundary",
                                    "timeout, retry and failure-mode tests", "auth between services tested"]},
    "rebuild": {"title": "Rebuild the feature on the target stack from its observed behaviour", "risk": "medium",
                "effort": "L", "reversibility": "easy", "data_loss": "none",
                "verify": ["acceptance tests derived from the source behaviour pass",
                           "behaviour compared against the source's evidence"]},
    "upgrade": {"title": "Upgrade the older side to a version every constraint accepts", "risk": "medium",
                "effort": "M", "reversibility": "moderate", "data_loss": "none",
                "verify": ["the upgraded side's own test suite passes on the new version",
                           "dep_graph.py shows the conflict gone"]},
    "pin": {"title": "Pin one version that satisfies every constraint", "risk": "low", "effort": "S",
            "reversibility": "easy", "data_loss": "none",
            "verify": ["dep_graph.py / check_dependencies.py report no version conflict",
                       "both features' tests pass on the pinned version"]},
    "declare": {"title": "Declare the dependency explicitly with the range the code needs", "risk": "low",
                "effort": "S", "reversibility": "easy", "data_loss": "none",
                "verify": ["dep_graph.py shows no missing or transitive-only import",
                           "a clean install (with approval) starts the app"]},
    "refactor": {"title": "Refactor: extract the shared part into its own module", "risk": "low", "effort": "M",
                 "reversibility": "easy", "data_loss": "none",
                 "verify": ["dep_graph.py shows no import cycle", "unit tests of both sides pass"]},
    "harden": {"title": "Fix the weakness in the merged code before integrating", "risk": "low", "effort": "M",
               "reversibility": "easy", "data_loss": "none",
               "verify": ["security_audit.py no longer reports the finding",
                          "a regression test that exercises the attack input is refused"]},
    "unify-auth": {"title": "One identity system; link accounts only through verified email", "risk": "medium",
                   "effort": "L", "reversibility": "hard", "data_loss": "low",
                   "verify": ["sign-in tests for every kept method", "account-linking refuses unverified email",
                              "sessions or tokens issued by the old systems are rejected or migrated"]},
    "map-roles": {"title": "Map every source role to the unified role set by permissions", "risk": "medium",
                  "effort": "M", "reversibility": "moderate", "data_loss": "none",
                  "verify": ["authorization tests per role and per protected route",
                             "no role gains a permission it did not have (privilege-escalation check)"]},
    "add-tenant-key": {"title": "Add the tenant key and filter every query by it", "risk": "medium",
                       "effort": "M", "reversibility": "moderate", "data_loss": "low",
                       "verify": ["cross-tenant access tests are refused", "every query path is covered"]},
    "make-idempotent": {"title": "Store processed event ids; make state changes conditional", "risk": "low",
                        "effort": "M", "reversibility": "easy", "data_loss": "none",
                        "verify": ["duplicate delivery test", "retry after partial failure test"]},
    "async-bridge": {"title": "Run blocking code in a worker thread or switch to the async driver",
                     "risk": "medium", "effort": "M", "reversibility": "easy", "data_loss": "none",
                     "verify": ["load test or timing test shows the event loop is not blocked",
                                "functional tests pass with the new driver"]},
    "choose-one": {"title": "Choose one requirement with the user; the other side changes or is dropped",
                   "risk": "medium", "effort": "S", "reversibility": "moderate", "data_loss": "none",
                   "verify": ["the decision is recorded in compat/resolutions.json with approval",
                              "tests encode the chosen requirement"]},
    "drop": {"title": "Drop one of the features", "risk": "low", "effort": "S", "reversibility": "easy",
             "data_loss": "none", "verify": ["menu and merge plan updated; traceability shows the feature dropped"]},
    "defer": {"title": "Defer the feature to a later release", "risk": "low", "effort": "S",
              "reversibility": "easy", "data_loss": "none",
              "verify": ["menu pick set to later; nothing in the build depends on it"]},
}

# kind: dimension, why it matters, required modifications, verification, strategies (in preference order)
D = {}  # type: dict


def _k(kinds, dimension, why, modify, verify, strategies):
    for kind in kinds.split():
        D[kind] = {"dimension": dimension, "why": why, "modifications": modify, "verification": verify,
                   "strategies": strategies}


_k("duplicate-endpoint route", "api",
   "Two handlers for one method and path: only one can be routed, so one feature silently stops working.",
   ["choose the owning handler or move one path", "update clients of the moved path"],
   "route table of the merged app has one handler per method+path; API tests for both features",
   ["namespace", "unify", "version-api", "drop"])
_k("contract method api-version pagination error-format rate-limit endpoint-origin", "api",
   "Clients of one source send or expect a different shape; they break or misread data after the merge.",
   ["define one request/response contract in the API spec", "convert at the edge for existing clients"],
   "contract tests for every kept client shape", ["adapter", "version-api", "unify", "drop"])
_k("endpoint-auth", "authorization",
   "The same endpoint is protected in one source and open in the other; merging the open one exposes data.",
   ["put the endpoint behind the stricter check", "add an authorization test for anonymous access"],
   "anonymous and wrong-role requests are refused (401/403) in tests", ["harden", "unify", "drop"])
_k("endpoint-auth-unclear", "authorization",
   "One source checks something inside the handler (often 'already signed in? go home'), the other has no check; "
   "whether either requires a login is not shown by the code facts.",
   ["read both handlers and say which, if either, requires a login"],
   "an anonymous request to the merged endpoint behaves as decided (gen_tests.py auth-boundary test)",
   ["harden", "unify", "drop"])
_k("duplicate-entity relationship cardinality", "database",
   "Two tables or models for the same thing split the data: features read and write different copies.",
   ["decide whether they mean the same thing", "merge into one table or rename one"],
   "migration dry run with row counts; queries of both features return the merged rows",
   ["migrate-data", "adapter", "namespace", "drop"])
_k("primary-key", "database",
   "Different key types (integer vs uuid) break foreign keys and identifiers clients hold.",
   ["pick one key type", "re-key the other source's rows and keep a legacy_id column"],
   "every foreign key resolves after migration; old ids still resolve through legacy_id",
   ["migrate-data", "adapter", "drop"])
_k("field-type nullability unique-constraint default-value foreign-key unknown-type enum units delete-policy "
   "deletion-semantics", "database",
   "Values valid in one source are invalid or mean something else in the other; data is lost or rejected.",
   ["choose the target type / constraint / mapping", "write a reversible migration with conversion rules"],
   "migration dry run on a copy: counts match, unconvertible values listed, rollback restores the copy",
   ["migrate-data", "adapter", "configurable", "drop"])
_k("entity-meaning field-meaning possible-alias alias-unexplained state dto-shape", "data_structures",
   "Same names with different meanings (or different names for one thing) merge the wrong data.",
   ["record the decision in compat/aliases.json with the reason", "rename to keep distinct meanings apart"],
   "tests that use both meanings side by side", ["namespace", "adapter", "unify", "choose-one"])
_k("auth-provider auth-methods session auth-mechanism identity-linking", "authentication",
   "Two sign-in systems mean two user identities and two session types; linking them carelessly allows "
   "account takeover.", ["one identity system", "account-linking only through verified email",
                         "one session mechanism"],
   "sign-in, sign-out, session expiry and account-linking tests", ["unify-auth", "adapter", "drop"])
_k("authorization-model roles role-map role-meaning privilege-escalation tenancy-model tenant-isolation "
   "shared-resource exposure-default", "authorization",
   "Permission models differ; a mapped role can gain powers or data can cross tenant boundaries.",
   ["one role and permission model", "map every source role by permissions", "tenant key on owned data"],
   "authorization tests per role and route; cross-tenant access refused", ["map-roles", "add-tenant-key",
                                                                          "harden", "drop"])
_k("framework duplicate-library", "framework",
   "Two frameworks for one layer double the code paths, middleware and upgrade work; code is not portable "
   "between them as-is.", ["choose one framework per layer", "port the other feature's handlers"],
   "the ported feature's acceptance tests pass on the chosen framework", ["rebuild", "unify", "separate-service",
                                                                         "drop"])
_k("runtime runtime-mix cross-language", "runtime",
   "Code in different languages or incompatible runtime versions cannot share a process.",
   ["rebuild one side in the target language, or run it as a separate service", "pick one runtime version"],
   "the rebuilt or separated feature's tests pass on the target runtime", ["rebuild", "separate-service",
                                                                          "upgrade", "drop"])
_k("version version-uncertain locked-version", "dependency",
   "No single version satisfies every constraint; one feature runs on a version it was not built for.",
   ["choose a version every kept feature accepts, or upgrade the older side"],
   "both features' tests pass on the chosen version; dep_graph.py shows no conflict",
   ["pin", "upgrade", "separate-service", "drop"])
_k("missing-dependency transitive-only unlocked", "dependency",
   "The code imports something the project does not declare: a clean install fails or breaks on upgrade.",
   ["declare the package with a version range"], "clean install (approved) and start-up; dep_graph.py clean",
   ["declare"])
_k("circular-import circular-module", "dependency",
   "Modules that import each other cannot be moved separately and can fail at import time.",
   ["extract the shared part", "invert one dependency"], "dep_graph.py reports no cycle; unit tests pass",
   ["refactor"])
_k("module-coupling circular-package", "architecture",
   "Folders depend on each other both ways; they have to move together.", ["keep them in one slice"],
   "information only", ["refactor"])
_k("vulnerability insecure-code", "security",
   "Merging this code imports a known weakness into the unified app.",
   ["fix or replace the vulnerable code or package before merging"],
   "security_audit.py / audit tool no longer reports it; a regression test covers the attack input",
   ["harden", "upgrade", "rebuild", "drop"])
_k("architecture-style async-model api-style data-access component", "architecture",
   "Different structural choices (sync vs async, REST vs GraphQL, ORM vs raw SQL) need adaptation code "
   "or a rewrite of one side's handlers.", ["adopt the target architecture's convention for the moved code"],
   "the moved feature's tests pass under the target convention", ["adapter", "rebuild", "separate-service"])
_k("duplicate-functionality", "architecture",
   "The same logic exists in several sources; keeping both means two places to fix every bug.",
   ["keep one implementation and call it from both features"], "tests of both callers pass against the kept one",
   ["unify", "adapter"])
_k("blocking-io connection-pools", "performance",
   "Blocking calls inside async handlers stall every request; several pools multiply database connections.",
   ["use the async driver or a worker thread", "share one pool"],
   "timing or load test; connection count under load", ["async-bridge", "unify"])
_k("env-collision port-collision deployment-platform", "deployment",
   "Two sources use the same setting name or port for different things; one overrides the other at deploy time.",
   ["rename or namespace the setting / port", "document every setting in .env.example"],
   "start-up with both features configured; config validation in verify_build.py", ["namespace", "configurable"])
_k("business-rule workflow", "architecture",
   "The sources enforce different values for the same rule; one feature's behaviour changes after the merge.",
   ["choose one value with the user, or make it a setting"], "tests encode the chosen value",
   ["configurable", "choose-one"])
_k("invariant-conflict", "architecture",
   "Two hard requirements contradict each other: no single system can satisfy both.",
   ["choose one requirement with the user, or drop / defer one feature"],
   "the decision is recorded and tests encode the kept requirement", ["choose-one", "drop", "defer"])
_k("idempotency payment-flow", "architecture",
   "Retries and duplicate events can charge, notify or change state twice.",
   ["make every handler idempotent", "one module owns money movement"],
   "duplicate delivery and retry-after-partial-failure tests", ["make-idempotent", "unify"])
_k("storage-provider integration", "deployment",
   "Two connections to external services (or two providers) double credentials, failure modes and cost.",
   ["one integration module per service"], "integration tests against a fake of the service",
   ["unify", "adapter"])

CATEGORY_DIMENSION = {"database": "database", "api": "api", "application": "architecture",
                      "dependency": "dependency", "security": "security", "deployment": "deployment",
                      "performance": "performance"}


def info_for(conflict):
    kind = conflict.get("kind", "manual")
    if kind in D:
        return D[kind]
    dim = CATEGORY_DIMENSION.get(conflict.get("category"), "architecture")
    return {"dimension": dim, "why": conflict.get("detail") or "Recorded by reasoning (manual conflict).",
            "modifications": list(conflict.get("solutions") or []) or ["see the conflict detail"],
            "verification": "tests that exercise both features after the chosen resolution",
            "strategies": ["adapter", "unify", "choose-one", "drop"]}


def options(conflict, context=None):
    """Ranked strategies for one conflict. context: {"architecture_style": ..., "migration_risk": ...}."""
    context = context or {}
    info = info_for(conflict)
    names = list(info["strategies"])
    if conflict.get("integrable") is False:
        names = [n for n in names if n in GIVE_UP] or ["choose-one", "drop"]
    for g in ("drop",):
        if g not in names:
            names.append(g)
    out = []
    for n in names:
        s = dict(STRATEGIES[n], id=n)
        s["feasible"] = True
        s["notes"] = []
        if n == "separate-service" and context.get("architecture_style") in ("monolith", "modular-monolith"):
            s["risk"] = "high"
            s["notes"].append(f"the approved architecture is {context['architecture_style']}; a separate service "
                              "changes it and needs the user's approval again")
        if n == "migrate-data":
            mr = context.get("migration_risk", {}).get(conflict.get("subject", "").split(".")[0].lower())
            if mr:
                s["data_loss"] = "high" if mr == "high" else s["data_loss"]
                s["notes"].append(f"compatibility report rates the migration's data-loss risk {mr}")
            if conflict.get("kind") == "primary-key":
                s["reversibility"] = "hard"
        if n in ("adapter",) and conflict.get("kind") in ("invariant-conflict",):
            s["feasible"] = False
            s["notes"].append("an adapter cannot satisfy two contradictory requirements at once")
        if n == "rebuild" and conflict.get("cross_language") is False:
            s["notes"].append("same language: porting may be enough")
        out.append(s)

    def key(s):
        return (0 if s["feasible"] else 1, 1 if s["id"] in GIVE_UP else 0, RANK[s["data_loss"]], RANK[s["risk"]],
                REVERSIBILITY[s["reversibility"]], EFFORT[s["effort"]])

    ranked = sorted(out, key=key)
    integrable = any(s["feasible"] and s["id"] not in GIVE_UP for s in ranked)
    safest = next((s["id"] for s in ranked if s["feasible"] and s["id"] not in GIVE_UP), None)
    return {"conflict": conflict.get("id"), "kind": conflict.get("kind"), "severity": conflict.get("severity"),
            "dimension": info["dimension"], "why": info["why"], "required_modifications": info["modifications"],
            "verification": info["verification"], "integrable": integrable,
            "safest": safest or (ranked[0]["id"] if ranked else None),
            "safest_is_give_up": safest is None, "strategies": ranked}


def build(conflicts, context=None):
    out = []
    for c in conflicts:
        if c.get("status") == "resolved":
            continue
        out.append(options(c, context))
    return {"tool": "resolve_conflicts.py", "open": len(out),
            "not_integrable": [o["conflict"] for o in out if not o["integrable"]], "options": out}


def to_markdown(res):
    lines = ["# Resolution options", "", f"{res['open']} open conflict(s); "
             f"{len(res['not_integrable'])} cannot be integrated without choosing, dropping or deferring a feature.",
             "", "Strategies are ranked by data-loss risk, risk, reversibility and effort. The user decides.", ""]
    for o in res["options"]:
        lines += [f"## {o['conflict']} ({o['severity']}, {o['dimension']})", "",
                  f"- **Why it matters:** {o['why']}",
                  "- **Required modifications:** " + "; ".join(o["required_modifications"]),
                  f"- **Verification:** {o['verification']}",
                  f"- **Integrable:** {'yes' if o['integrable'] else 'NO - only choosing, dropping or deferring works'}",
                  f"- **Safest option:** {o['safest']}", "",
                  "| option | risk | effort | reversibility | data loss | feasible | verify |", "|---|---|---|---|---|---|---|"]
        for s in o["strategies"]:
            lines.append(f"| {s['title']} | {s['risk']} | {s['effort']} | {s['reversibility']} | {s['data_loss']} | "
                         f"{'yes' if s['feasible'] else 'no'} | {'; '.join(s['verify'])}"
                         + (f" ({'; '.join(s['notes'])})" if s["notes"] else "") + " |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="Resolution options for open conflicts.")
    p.add_argument("mixer", nargs="?")
    p.add_argument("--matrix")
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    path = args.matrix
    if not path and args.mixer:
        for cand in ("compatibility-matrix.json", "compatibility-report.json"):
            full = os.path.join(args.mixer, "compat", cand)
            if os.path.exists(full):
                path = full
                break
    if not path or not os.path.exists(path):
        print("error: no compatibility-matrix.json or compatibility-report.json (run compat_matrix.py first)")
        return 2
    data = load_json(path)
    ctx = data.get("context") or {}
    res = build(data.get("conflicts", []), ctx)
    if args.write and args.mixer:
        out = os.path.join(args.mixer, "compat", "resolution-options")
        with open(out + ".json", "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
            f.write("\n")
        with open(out + ".md", "w", encoding="utf-8") as f:
            f.write(to_markdown(res))
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        print(f"{res['open']} open conflict(s); not integrable: {', '.join(res['not_integrable']) or 'none'}")
    return 1 if res["not_integrable"] else 0


if __name__ == "__main__":
    sys.exit(main())
