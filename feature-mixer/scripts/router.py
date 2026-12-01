#!/usr/bin/env python3
"""Feature Mixer request router (3.5): what the user asked for, in their own words, as a capability and scope.

Usage:
    python3 router.py [--mixer mixer/] [--json] -- "<what the user said>"

`fm.py ask -- "<message>"` is the command SKILL.md uses: it runs this router, then the capability planner, and
prints what will happen in plain words (or everything as JSON with --json).

How a message is read, in order:
  1. A 3.4 command (`/feature-mixer feature-extraction`, `extract`, `compat`...) goes through fm.route()
     unchanged and means exactly what it meant.
  2. Otherwise it is matched against weighted phrase patterns for each capability, for the whole workflow, for
     status and help, and for change requests ("change the database from PostgreSQL to SQLite", "use SQLite
     instead", "replace X with Y"). A question ("show", "what", "which", "list"...) about existing results is
     "show" mode: the recorded results are read, not recomputed.
  3. Entities are pulled out: links, folders, feature ids (A-F001), unit ids (IU001), unified features (U01),
     conflict ids, decision ids (D01), technologies, and a topic ("authentication", "dashboard") with its
     synonyms. The workspace then resolves the topic to features, units, conflicts and decisions.
  4. When the best two readings are close and lead to different capabilities, the result says so
     ("intent": "unclear" with the alternatives) so Claude asks once instead of guessing.

The router decides nothing about prerequisites or approvals: that is capabilities.plan(), which uses the same
gate as fm.py begin. Standard library only, Python 3.8+, no network.
"""

import argparse
import json
import os
import re
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import fm  # noqa: E402

# ---------------------------------------------------------------------------------------------
# vocabulary: topics (with the compatibility dimension they map to) and technologies
# ---------------------------------------------------------------------------------------------

TOPICS = {
    "authentication": ("authentication", ["authentication", "auth", "login", "log in", "logins", "sign in", "signin",
                                          "sign-in", "sign up", "signup", "register", "registration", "password",
                                          "passwords", "session", "sessions", "oauth", "jwt", "token", "tokens", "sso",
                                          "identity", "accounts", "account", "credential", "credentials"]),
    "authorization": ("authorization", ["authorization", "authorisation", "permission", "permissions", "role",
                                        "roles", "rbac", "access control", "ownership"]),
    "database": ("database", ["database", "databases", "db", "storage", "persistence", "schema", "schemas", "sql",
                              "orm", "migration", "migrations", "table", "tables", "postgres", "postgresql",
                              "sqlite", "mysql", "mongodb", "mongo", "prisma"]),
    "api": ("api", ["api", "apis", "endpoint", "endpoints", "route", "routes", "rest", "graphql", "openapi"]),
    "deployment": ("deployment", ["deployment", "deploy", "hosting", "docker", "container", "environment variable",
                                  "environment variables", "env", "config", "configuration"]),
    "framework": ("framework", ["framework", "frameworks", "stack", "library", "libraries"]),
    "runtime": ("runtime", ["runtime", "language", "languages", "python", "node", "node.js"]),
    "dependencies": ("dependency", ["dependency", "dependencies", "package", "packages", "npm", "pip"]),
    "performance": ("performance", ["performance", "speed", "latency", "caching", "cache"]),
    "security": ("security", ["security", "secret", "secrets", "vulnerability", "vulnerabilities"]),
    "ui": (None, ["ui", "frontend", "front end", "front-end", "screen", "screens", "page", "pages", "component",
                  "components", "layout"]),
}

TECH = {
    "PostgreSQL": ("database", ["postgresql", "postgres", "psql"]),
    "SQLite": ("database", ["sqlite", "sqlite3", "node:sqlite"]),
    "MySQL": ("database", ["mysql"]),
    "MariaDB": ("database", ["mariadb"]),
    "MongoDB": ("database", ["mongodb", "mongo"]),
    "Redis": ("database", ["redis"]),
    "DynamoDB": ("database", ["dynamodb"]),
    "SQL Server": ("database", ["mssql", "sql server"]),
    "Prisma": ("database", ["prisma"]),
    "Flask": ("framework", ["flask"]),
    "Django": ("framework", ["django"]),
    "FastAPI": ("framework", ["fastapi"]),
    "Express": ("framework", ["express", "express.js", "expressjs"]),
    "NestJS": ("framework", ["nestjs", "nest.js"]),
    "Next.js": ("framework", ["next.js", "nextjs"]),
    "React": ("framework", ["react"]),
    "Vue": ("framework", ["vue", "vue.js"]),
    "Angular": ("framework", ["angular"]),
    "Svelte": ("framework", ["svelte", "sveltekit"]),
    "Spring": ("framework", ["spring", "spring boot"]),
    "Rails": ("framework", ["rails", "ruby on rails"]),
    "Laravel": ("framework", ["laravel"]),
    "argparse": ("framework", ["argparse"]),
    "click": ("framework", ["click"]),
    "JWT": ("authentication", ["jwt", "json web token", "json web tokens", "bearer token", "bearer tokens"]),
    "OAuth": ("authentication", ["oauth", "oauth2", "openid", "oidc"]),
    "session cookies": ("authentication", ["session cookie", "session cookies", "cookie sessions", "express-session"]),
    "SAML": ("authentication", ["saml"]),
    "Auth0": ("authentication", ["auth0"]),
    "Firebase": ("authentication", ["firebase"]),
    "Python": ("runtime", ["python"]),
    "Node.js": ("runtime", ["node.js", "nodejs"]),
    "TypeScript": ("runtime", ["typescript"]),
    "Go": ("runtime", ["golang"]),
    "Java": ("runtime", ["java"]),
    "Kotlin": ("runtime", ["kotlin"]),
    "Rust": ("runtime", ["rust"]),
    "Docker": ("deployment", ["docker"]),
    "Kubernetes": ("deployment", ["kubernetes", "k8s"]),
}

STOP = set("""a an the this that these those their its his her our your my me us we you they them it i to of in on
for from with and or but by at as is are was were be been being do does did can could would should will shall may
might must please kindly just now then also all every each any some both two three four five one more most other
only very really let lets let's want wanted wish like need needs needed have has had get got make made give show
tell list what which who whom whose where when why how there here so if into onto up down out over about between
across against selected chosen current existing new whole entire complete full app apps application applications
system systems repository repositories repo repos project projects source sources codebase codebases feature features
thing things part parts stuff side version versions one ones s same everything anything else experience yet now
first right sure okay ok well also again currently current""".split())

ID_PATTERNS = {
    "features": re.compile(r"\b[A-Z]{1,2}-F\d{2,}\b"),
    "units": re.compile(r"\bIU\d{3}\b"),
    "unified": re.compile(r"\bU\d{2,}\b"),
    "decisions": re.compile(r"\bD\d{2,}\b"),
    "menu_rows": re.compile(r"\bM\d{2,}\b"),
    "conflicts": re.compile(r"\b[a-z_]+:[a-z-]+:[^\s,;)]+"),
    "changes": re.compile(r"\bCH\d{2,}\b"),
}
URL = re.compile(r"(?:https?://|git@)[^\s,;]+|\bgithub\.com/[\w.-]+/[\w.-]+", re.I)
PATH = re.compile(r"(?:^|\s)((?:~|\.{1,2})?/[\w./~-]+|[\w.-]+/[\w./-]+)")


def _has(text, word):
    """Whole-word (or whole-phrase) match, case-insensitive."""
    return re.search(r"(?<![\w-])" + re.escape(word.lower()) + r"(?![\w-])", text) is not None


def topic_terms(topic):
    """The synonyms of a known topic, or the words of an unknown one."""
    if not topic:
        return []
    t = topic.lower()
    if t in TOPICS:
        return list(TOPICS[t][1])
    for name, (_dim, words) in TOPICS.items():
        if t in words:
            return list(TOPICS[name][1])
    for name, (_dim, words) in TECH.items():
        if t == name.lower() or t in words:
            return [name.lower()] + words
    out = []
    for w in re.split(r"[\s,/]+", t):
        if not w or w in STOP:
            continue
        out.append(w)
        # "comments" also finds "Comment on an article", "deletion" finds "Delete own comment"
        if w.endswith("s") and len(w) > 3:
            out.append(w[:-1])
        elif len(w) > 2:
            out.append(w + "s")
        for suffix in ("ion", "ing", "ed"):
            if w.endswith(suffix) and len(w) > len(suffix) + 3:
                out.append(w[:-len(suffix)] + ("e" if suffix == "ion" else ""))
    return list(dict.fromkeys(out))


def dimension_of(topic):
    if not topic:
        return None
    t = topic.lower()
    if t in TOPICS:
        return TOPICS[t][0]
    for _name, (dim, words) in TOPICS.items():
        if t in words:
            return dim
    for name, (dim, words) in TECH.items():
        if t == name.lower() or t in words:
            return dim
    return None


def find_tech(text):
    low = text.lower()
    out = []
    for name, (dim, words) in TECH.items():
        if any(_has(low, w) for w in words):
            out.append({"name": name, "dimension": dim})
    return out


def _canon_tech(phrase):
    low = (phrase or "").lower().strip(" .!?\"'")
    for name, (dim, words) in TECH.items():
        if low == name.lower() or low in words or any(_has(low, w) for w in words):
            return name, dim
    return (phrase or "").strip(" .!?\"'") or None, None


# ---------------------------------------------------------------------------------------------
# change requests
# ---------------------------------------------------------------------------------------------

# (pattern, needs_known): a pattern that names only the new choice ("switch the database to SQLite") counts only
# when that choice is a known technology or the thing changed is a known area, so "move on to the next step" is
# not a change request.
_CHANGE = [
    (r"\b(?:change|switch|move|migrate|convert|swap|port)\s+(?:the\s+|our\s+)?(?P<what>[\w .\-/]+?)\s+"
     r"from\s+(?P<from>[\w .:\-/+]+?)\s+(?:to|into|over to)\s+(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", False),
    (r"\b(?:change|switch|move|migrate|convert|swap|port)\s+(?:over\s+)?from\s+(?P<from>[\w .:\-/+]+?)\s+"
     r"(?:to|into)\s+(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", False),
    (r"\breplace\s+(?:the\s+)?(?P<from>[\w .:\-/+]+?)\s+(?:with|by)\s+(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", False),
    (r"\buse\s+(?P<to>[\w .:\-/+]+?)\s+instead\s+of\s+(?:the\s+)?(?P<from>[\w .:\-/+]+?)\s*[.!?]*$", False),
    (r"\binstead\s+of\s+(?:the\s+)?(?P<from>[\w .:\-/+]+?),?\s+use\s+(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", False),
    (r"\b(?:change|switch|move|migrate)\s+(?:the\s+|our\s+)?(?P<what>[\w\- ]+?)\s+(?:to|over to)\s+"
     r"(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", True),
    (r"\b(?:go with|use|switch to|pick)\s+(?P<to>[\w .:\-/+]+?)\s+instead\b", True),
    # Improvement 01: the new choice alone, only at the start of a clause ("let's use PostgreSQL", "..., but switch to
    # PostgreSQL"), never inside a description ("compare how they use JWT")
    (r"(?:^|[,;.]\s*|\b(?:but|and|so|then|let's|lets|let us|we should|we'll|we will|i want to|i'd like to|please|"
     r"just|instead)\s+)(?:use|go with|pick|choose|prefer|adopt|move to|switch to|go back to|switch back to|change to|"
     r"swap to)\s+(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", True),
    (r"\b(?:switch(?:ing)?|mov(?:e|ing)|migrat(?:e|ing)|chang(?:e|ing)|go(?:ing)?)\s+(?:back\s+)?(?:over\s+)?to\s+"
     r"(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", True),
    (r"\b(?:i'd|i would|we'd|we would|i)\s+(?:rather|prefer(?: to)?)\s+(?:use|go with|have|pick)?\s*"
     r"(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", True),
    (r"\b(?:redo|rebuild|redesign|rework|re-?do|do)\s+(?:the\s+|it\s+|this\s+)?(?P<what>[\w -]*?)\s*(?:with|using|on)\s+"
     r"(?P<to>[\w .:\-/+]+?)\s*[.!?]*$", True),
]
CHANGE_PATTERNS = [(re.compile(p, re.I), k) for p, k in _CHANGE]


def parse_change(text):
    """{"what", "from", "to", "dimension"} for a change request, or None."""
    t = (text or "").strip()
    for pat, needs_known in CHANGE_PATTERNS:
        m = pat.search(t)
        if not m:
            continue
        g = m.groupdict()
        frm, fdim = _canon_tech(g.get("from")) if g.get("from") else (None, None)
        to, tdim = _canon_tech(g.get("to")) if g.get("to") else (None, None)
        what = (g.get("what") or "").strip() or None
        if what and what.lower() in ("it", "this", "that", "them", "everything"):
            what = None
        wdim = dimension_of(what or "")
        if needs_known and not (fdim or tdim or wdim):
            continue
        if not (frm or to):
            continue
        return {"what": what, "from": frm, "to": to, "dimension": fdim or tdim or wdim}
    return None


# ---------------------------------------------------------------------------------------------
# intents
# ---------------------------------------------------------------------------------------------

SHOW_START = re.compile(r"^\s*(?:can you |could you |please |pls )?(?:show|list|display|view|see|give me|tell me|"
                        r"can i see|could i see|may i see|let us see|show us|how is|how are|how's|can i get|could i get|"
                        r"can i have|get me|how (?:risky|safe|good|bad|big|hard|complex)|"
                        r""
                        r"what|what's|whats|which|where|any|are there|is there|how many|explain|summari[sz]e|"
                        r"describe|walk me through|remind me|let me see|let'?s see|let'?s look at|i want to see|i'd like to "
                        r"see|open|print)\b", re.I)

# (capability or pseudo-intent, weight, pattern). Pseudo intents: workflow, status, help.
_RUN = [
    ("workflow", 6, r"\b(?:build|make|create|produce|ship|finish)\s+(?:me\s+)?(?:the|a|an|one|our)?\s*(?:complete|whole|"
                    r"entire|full|finished|working|combined|unified|merged|single)\s+(?:app|application|product|"
                    r"thing|project|tool|system|website|site)\b"),
    ("workflow", 6, r"\b(?:do|run)\s+(?:everything|it all|all of it|the whole (?:thing|workflow|job|process|pipeline))\b"),
    ("workflow", 5, r"\bend[- ]to[- ]end\b|\bstart to finish\b|\bfrom scratch\b|\ball the way\b"),
    ("workflow", 5, r"\b(?:mix|merge|combine|blend|fuse)\s+(?:these|those|them|the|our|my|two|three|several|both|all)\b"),
    ("workflow", 5, r"\b(?:mix|merge|combine|blend|fuse)\b.*\b(?:into|to make|to build|to create)\b"),
    ("workflow", 3, r"\binto (?:one|a single|a combined|a unified)\b"),
    ("workflow", 4, r"\b(?:one|a single|a combined|a unified)\s+(?:app|application|product|tool)\s+(?:from|out of|that "
                    r"combines)\b"),
    ("workflow", 4, r"^\s*(?:(?:yes|yep|ok|okay|sure|great|good)[,!.]?\s+)?(?:continue|carry on|keep going|proceed|"
                    r"go ahead|go on|next|next step|resume|let's go|let's continue|move on|do it)\b"),
    ("workflow", 3, r"\b(?:take|use)\s+\w[\w ]*\s+from\s+\w[\w ]*\s+and\s+\w[\w ]*\s+from\b"),
    ("status", 6, r"\b(?:status|where are we|where were we|where do we stand|what'?s next|what is next|what now|"
                  r"how far (?:are we|along)|progress|what'?s left|what is left|what remains|what'?s pending|"
                  r"what is pending|what is waiting|what are you waiting for|recap)\b"),
    ("help", 6, r"^\s*(?:help|what can you do|how does this work|how do i use|commands|usage|options)\b"),
    ("source-reconnaissance", 5, r"\breverse[- ]engineer\w*\b|\breconnaissance\b|\brecon\b"),
    ("source-reconnaissance", 4, r"\b(?:analy[sz]e|study|scan|inspect|look at|read|explore|examine|investigate)\s+(?:the\s+|"
                                 r"these\s+|this\s+|those\s+|both\s+|my\s+|our\s+)?(?:\w+\s+)?(?:repos?|repositories|"
                                 r"apps?|applications?|sources?|codebases?|projects?|code|websites?|sites?)\b"),
    ("source-reconnaissance", 4, r"\badd\s+(?:this|a|the|these|another|one more|my)?\s*(?:new\s+)?(?:source|repo|"
                                 r"repository|app|project|folder|website|site)s?\b"),
    ("feature-extraction", 6, r"\bextract\w*\b"),
    ("feature-extraction", 4, r"\b(?:list|find|identify|enumerate|catalog(?:ue)?|inventory)\s+(?:all\s+|every\s+|the\s+)*"
                              r"(?:\w+\s+)?features?\b|\bfeature (?:inventory|list)\b"),
    ("feature-classification", 5, r"\b(?:classify|classification|categori[sz]e|group|cluster|deduplicate|dedupe)\w*\b"),
    ("feature-classification", 4, r"\b(?:duplicates?|duplicated|overlap\w*|complement\w*|contradict\w*)\b"),
    ("feature-selection", 5, r"\b(?:keep|include|exclude|drop|defer|postpone|leave out|skip|remove)\b[^.]*\b[A-Z]{1,2}-F\d{2,}\b"),
    ("feature-selection", 4, r"\b(?:select|choose|pick)\s+(?:the\s+|which\s+|our\s+)?(?:features?|ones?)\b|"
                             r"\bfeature selection\b|\bonly if\b"),
    ("feature-selection", 3, r"\bi (?:want|need|'d like|would like)\s+(?:to keep|to include|to drop|only)\b"),
    ("feature-selection", 4, r"\b(?:keep|include|exclude|drop|defer|postpone|leave out|skip|remove|dump|ditch|cut|scrap|"
                             r"lose)\s+(?:the\s+|their\s+|"
                             r"its\s+|all\s+)?[\w -]*?\b(?:features?|from [A-Z]\b|from (?:app|source) [A-Z]\b)"),
    ("feature-selection", 4, r"\b(?:i|we)\s+(?:only\s+)?(?:want|need|'d like|would like)\b.*\bfrom\s+(?:app\s+|source\s+)?"
                             r"[A-Z]\b|\bonly want\b"),
    ("feature-comparison", 6, r"\bcompar\w*\b|\bversus\b|\bvs\.?\b|\bside[- ]by[- ]side\b|\bcontrast\w*\b"),
    ("feature-comparison", 4, r"\bdiffer\w*\b|\bdifference\w*\b|\bhow (?:do|does) .+ (?:differ|compare)\b|\bsimilar\w*\b"),
    ("feature-comparison", 6, r"\bwhich (?:source|app|one|repo|application)s? (?:has|have|is|does|handles?|uses?)\b.*"
                              r"\b(?:better|best|stronger|weaker|simpler|safer|more|less)\b"),
    ("compatibility-analysis", 5, r"\bcompatib\w*\b|\b(?:work|fit|go)\s+together\b|\bcan (?:they|these|we|those) "
                                  r"(?:be )?(?:combined|merged|mixed)\b"),
    ("compatibility-analysis", 5, r"\b(?:make|get|have)\s+(?:it|this|them|that)\s+work\s+with\b|\bwork\s+with\b|"
                                  r"\bintegrate\s+with\b|\bfit\s+with\b"),
    ("conflict-resolution", 5, r"\b(?:resolve|settle|decide|fix)\s+(?:on\s+)?(?:the\s+|this\s+|that\s+|each\s+|all\s+)?"
                               r"(?:\w+\s+)?conflicts?\b|\bgo with (?:option|the)\b|\bfor (?:the\s+)?conflict\b"),
    ("conflict-resolution", 3, r"\bconflicts?\b"),
    ("architecture-design", 5, r"\barchitect\w*\b|\bdesign\s+(?:the|a|our)\s+(?:app|application|system|product|"
                               r"backend|data model|database|api)\b|\bdata model\b"),
    ("architecture-design", 2, r"\bdesign\b|\bmodules?\b|\btech stack\b"),
    ("architecture-design", 5, r"\bdesign\s+(?:it|this|that|everything|the whole thing)\b"),
    ("implementation-planning", 5, r"^\s*(?:just\s+)?plan\s+(?:it|this|that|them)\b"),
    ("implementation-planning", 6, r"\b(?:implementation|build|work)\s+plan\b|\bplan\s+(?:the|our)\s+(?:build|"
                                   r"implementation|work)\b|\bbreak\s+(?:it|this|the work)?\s*(?:down|into)\b|"
                                   r"\bwork units?\b|\bunits of work\b"),
    ("code-implementation", 6, r"\bimplement\w*\b"),
    ("code-implementation", 4, r"\b(?:build|code|develop|write|create)\s+(?:the|a|an|this|that|my|our)?\s*"
                               r"(?!(?:complete|whole|entire|full|finished|working|combined|unified|merged|single)\b)"
                               r"\w+"),
    ("code-implementation", 3, r"\bstart (?:building|coding)\b|\bwrite the code\b|\bIU\d{3}\b"),
    ("security-analysis", 6, r"\bsecurity\b|\bvulnerab\w*\b|\bsecure\b|\bpen ?test\w*\b"),
    ("security-analysis", 3, r"\baudit\w*\b|\bsecrets?\b"),
    ("build-verification", 6, r"\brun\s+(?:the\s+|all\s+)?tests?\b|\bverif\w*\b|\btraceab\w*\b"),
    ("build-verification", 4, r"\btest\s+(?:it|the app|everything|the build|that)\b|\bdoes it work\b|"
                              r"\bcheck the build\b"),
    ("build-verification", 2, r"\btests?\b"),
    ("build-verification", 5, r"\btests?\s+(?:running|going|run)\b|\bget\s+(?:the\s+)?tests?\b|\brun them\b"),
    ("final-reporting", 6, r"\bfinal report\b|\bwrap(?:ping)? up\b"),
    ("final-reporting", 3, r"\breport\b|\bsummar\w* (?:of )?(?:the project|what was built|everything|the results)\b"),
]
RUN = [(c, w, re.compile(p, re.I)) for c, w, p in _RUN]

# what a "show"-style question is about
_SHOW_OBJECTS = [
    ("conflict-resolution", r"\bconflicts?\b"),
    ("feature-comparison", r"\bcomparisons?\b"),
    ("feature-classification", r"\b(?:duplicates?|overlap\w*|groups?|grouping|classif\w*|categor\w*)\b"),
    ("feature-selection", r"\b(?:select|selection|choices|picks?|picked|chose|chosen|selected|included|excluded|"
                          r"deferred|kept|dropped|drop|exclude|include|keep|defer|keeping|dropping|including|"
                          r"excluding|deferring)\b"),
    ("implementation-planning", r"\b(?:build|implementation) plan\b|\bunits?\b|\bplan\b"),
    ("code-implementation", r"\b(?:built|implemented|change plans?|patches|implementation|the build|coming along|"
                            r"progressing|getting on)\b"),
    ("security-analysis", r"\b(?:security|vulnerab\w*|audit|findings|secrets?)\b"),
    ("build-verification", r"\b(?:tests?|test results|verification|verified|traceab\w*|passed|failed|failing)\b"),
    ("final-reporting", r"\b(?:final report|report|summary)\b"),
    ("architecture-design", r"\b(?:architecture|design|data model|modules?|decisions?|decided?|stack|choice|chosen)\b"),
    ("compatibility-analysis", r"\b(?:compatib\w*|verdict|risk\w*)\b"),
    ("feature-extraction", r"\bfeatures?\b|\binventory\b|\bcan do\b|\b(?:does|do) .+ (?:have|offer|do)\b"),
    ("source-reconnaissance", r"\b(?:sources?|repos?|repositories|scans?|source apps?)\b"),
]
SHOW_OBJECTS = [(c, re.compile(p, re.I)) for c, p in _SHOW_OBJECTS]


def entities(text):
    ids = {k: sorted(set(p.findall(text))) for k, p in ID_PATTERNS.items()}
    ids["conflicts"] = [c for c in ids["conflicts"] if not c.startswith(("http", "git"))]
    urls = URL.findall(text)
    paths = []
    for m in PATH.finditer(text):
        p = m.group(1)
        if any(p in u for u in urls) or ":" in p:
            continue
        if os.path.exists(os.path.expanduser(p)) or p.startswith(("/", "~", "./", "../")):
            paths.append(p)
    return {**{k: v for k, v in ids.items() if v}, **({"urls": urls} if urls else {}),
            **({"paths": paths} if paths else {}), **({"tech": find_tech(text)} if find_tech(text) else {})}


VERBS = set("""extract compare comparing comparison implement implementing build building code develop write create
analyse analyze analysis study scan inspect look read explore examine check verify test run audit design architect
plan classify group select choose pick keep include exclude drop defer resolve settle decide show list display view
see tell explain summarise summarize describe find identify enumerate change switch move migrate replace use swap
convert unresolved resolved open remaining pending outstanding conflicts conflict their application tests tests
secure security overlap overlaps overlapping duplicates together work works final report reverse engineer
engineering next step steps continue proceed mix merge combine blend team tool tools status progress help everything
plan planning architecture inventory menu units unit option options instead from into carry start started focus
going keep move press crack let's lets take bring grab want get borrow leave approve approved""".split())


def topic_of(text):
    """The topic of a request: a known topic when one of its words is used, else the content words left over."""
    low = URL.sub(" ", text)
    for pat in ID_PATTERNS.values():
        low = pat.sub(" ", low)
    low = low.lower()
    for name, (_dim, words) in TOPICS.items():
        if any(_has(low, w) for w in words):
            return name
    words = [w.strip(".+-") for w in re.findall(r"[a-z][a-z0-9.+-]*", low)]
    words = [w for w in words if w not in STOP and w not in VERBS and len(w) > 1 and "/" not in w
             and not re.match(r"^[a-z]{1,2}-f\d+$|^iu\d+$|^u\d+$|^d\d+$|^m\d+$", w)]
    return " ".join(words[:4]) or None


# ---------------------------------------------------------------------------------------------
# Improvement 01: the reading pipeline. Each stage is deterministic; the order decides which wins:
#   legacy command > correction / follow-up (with the previous message) > remark > decline > approval > status >
#   change without an alternative > negated clauses removed > change > statement > new project > question flag >
#   show > scored capability (with "work on X", scoped compatibility and merge, sources, thresholds and ties)
# ---------------------------------------------------------------------------------------------

YES = re.compile(r"^\s*(?:yes|yep|yeah|ya|ok|okay|sure|approved?|i approve|confirm(?:ed)?|looks good|lgtm|go ahead|"
                 r"do it|agreed|accept(?:ed)?|sounds good|fine|go for it)\b", re.I)
MODIFIER = re.compile(r"\b(?:but|except|however|though|although|instead|only if|unless|as long as)\b|"
                      r"[,;]\s*(?:drop|keep|remove|add|change|switch|use|exclude|include|defer)\b", re.I)
DECLINE = re.compile(r"^\s*(?:(?:hmm+|um+|uh+|well|ok|okay)[,.!]?\s+)*(?:no|nope|nah|not yet|not now|not right now|"
                     r"not so fast|wait|hold on|hang on|stop|cancel|never ?mind|forget it|let me think|"
                     r"i'?ll think about it|don'?t|do not|no thanks|no thank you|maybe later|later|some other time|"
                     r"let'?s wait|let'?s not)"
                     r"(?:[\s,.!]+(?:yet|for now|thanks|thank you|please|a (?:second|sec|moment|minute)))*[\s.!]*$", re.I)
NEG_PROCEED = re.compile(r"^\s*(?:please\s+)?(?:don'?t|do not|let'?s not|no need to|never)\s+(?:approve|proceed|continue|"
                         r"go ahead|do (?:it|that|this|anything)|record|accept)\b", re.I)
REMARK = re.compile(r"^\s*(?:thanks|thank you|thx|ty|cheers|nice|great|cool|awesome|perfect|excellent|good job|"
                    r"well done|love it|lovely|neat|wow|got it|understood|makes sense|fair enough|noted|good|"
                    r"brilliant)(?:[\s!.,]+(?:work|job|one|stuff|thanks|thank you|so much|a lot|very much))*[\s!.]*$", re.I)
PRAISE = re.compile(r"^\s*(?:i|we)\s+(?:really\s+)?(?:like|love|liked|loved|am happy with|'m happy with)\s+"
                    r"(?:the|this|that|it|how|our)\b(?!.*\b(?:but|except|however)\b)", re.I)
KEEP_AS_IS = re.compile(r"^\s*(?:let'?s\s+|we'?ll\s+|i'?ll\s+|please\s+)?(?:keep|stick with|stay with|leave)\s+"
                        r"(?:the\s+|our\s+)?(?:[\w.:+-]+\s+){0,2}?(?:[\w.:+-]+)\s*(?:as (?:it is|is))?[.!]*$", re.I)
STATUS = re.compile(r"\b(?:status|where are we|where were we|where do we stand|where things stand|what'?s next|"
                    r"what is next|what now|how far (?:are we|along)|progress|what'?s left|what is left|what remains|"
                    r"what'?s pending|what is pending|what is waiting|what are you waiting for|recap|accomplished|"
                    r"achieved|(?:been )?done so far|so far|anything (?:waiting|pending|left|open)|waiting (?:for|on) "
                    r"(?:me|us)|what do you need from me|overview of the project|where it stands|(?:need|needs) (?:to )?(?:be )?"
                    r"approv\w*|to approve\b|awaiting (?:my|your|our) (?:approval|decision)|left to do|blockers?|blocked|stuck)\b", re.I)
DISLIKE = re.compile(r"\b(?:i|we)\s*(?:'m|am|are|'re)?\s*(?:don'?t|do not)\s+(?:really\s+)?(?:like|love|trust|want)\b|"
                     r"\bnot\s+(?:really\s+)?(?:happy|keen|sure|convinced|comfortable|thrilled|a fan)\s+(?:with|about|of)\b|"
                     r"\b(?:i|we)\s+(?:dislike|hate)\b|\bchanged?\s+(?:my|our)\s+minds?\b|"
                     r"\b(?:something|anything)\s+(?:other than|else than|different (?:from|than|to)|else for)\b|"
                     r"\bother than\b|\b(?:feels?|seems?|looks?)\s+(?:wrong|off|bad|like a mistake|risky)\b|"
                     r"\bis (?:wrong|a mistake|a bad (?:idea|choice))\b|"
                     r"\b(?:swap|replace|change|switch|rethink|reconsider)\s+(?:out\s+)?(?:the\s+|our\s+|"
                     r"this\s+|that\s+)?\w+(?:\s+\w+)?\s*[?.!]*$", re.I)
NEGATOR = re.compile(r"^\s*(?:and\s+|please\s+|but\s+)?(?:don'?t|do not|never|no need to|without|not yet|avoid|"
                     r"let'?s not|lets not|(?:i|we)\s+(?:don'?t|do not)\s+want\s+(?:you\s+)?to|not)\b", re.I)
CLAUSES = re.compile(r"\s*(?:[,;]|\.\s+|\s-\s|\bbut\b|\band then\b|\bthen\b|\bjust\b|\binstead\b|\bfor now\b)\s*", re.I)
STATEMENT = re.compile(r"^\s*(?:i|we)\s+(?:wrote|made|did|added|built|created|tried|saw|noticed|think|thought|feel|"
                       r"felt|found|already|was|were)\b", re.I)
NEW_PROJECT = re.compile(r"\b(?:start|begin|create|set up|make|open)\s+(?:a\s+)?(?:new|fresh|separate|another|second|"
                         r"different)\s+(?:project|workspace|mix)\b|\bstart over with\b|\bnew project\b", re.I)
QUESTION = re.compile(r"^\s*(?:should|shall)\s+(?:we|i|you)\b|^\s*(?:would|could)\s+(?:we|it)\b|"
                      r"^\s*how (?:would|should|could|do|can) (?:we|i)\b|^\s*what if\b|"
                      r"^\s*is it (?:possible|worth|a good idea|safe|wise|ok|okay)\b|^\s*would it be\b|"
                      r"^\s*do (?:we|i) (?:really )?(?:need|have|want) to\b|^\s*why (?:do|did|should|would|is|are)\b|"
                      r"^\s*when (?:should|will|can) we\b|^\s*can we\b|^\s*what(?:'s| is| would be) the risk\b", re.I)
YESNO = re.compile(r"^\s*(?:did|does|do|is|are|has|have|was|were|can i see)\s+", re.I)
REVIEW = re.compile(r"^\s*(?:look at|look over|review|go over|go through|check|check out|tell me about|talk me through)"
                    r"\s+(?!whether\b|if\b|that\b|for\b|how\b)", re.I)
RESULTS = re.compile(r"\b(?:conflicts?|architecture|design|decisions?|(?:build |implementation )?plan|selection|choices|"
                     r"features?|feature list|inventory|menu|report|findings|results|comparisons?|units?|the build|"
                     r"test results|tests)\b", re.I)
POLITE = re.compile(r"^\s*(?:(?:ok|okay|so|now|right|alright|well|hey|hi|then|great|good)[,!.]?\s+)*"
                    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|please\s+|pls\s+|kindly\s+|"
                    r"i(?:'d| would) like (?:you )?to\s+)?", re.I)
CORRECTION = re.compile(r"^\s*(?:(?:no|nope|not quite|wrong|sorry|oops)[,!.]?\s*)?(?:i meant|i mean|i was talking about|"
                        r"rather|actually|instead|correction)[,:]?\s+", re.I)
NOT_X_BUT_Y = re.compile(r"^\s*(?:no[,!.]?\s*)?not\s+(?!(?:really\s+)?(?:sure|happy|keen|convinced|comfortable|"
                         r"thrilled|a fan|yet|now)\b)(?:the\s+)?(?P<x>[\w' -]+?),\s*(?:but\s+)?(?:the\s+)?(?P<y>.+)$", re.I)
FOLLOW = re.compile(r"^\s*(?:and|also|plus|what about|how about|same (?:for|with)|and what about|what of|"
                    r"and for|now for|then)\b[,:]?\s*", re.I)
WORK_ON = re.compile(r"\b(?:work|start|get started|focus|carry on|continue|keep going|get going|move on|press on|"
                     r"crack on)\s+(?:on|with|to)\s+(?:the\s+|our\s+|my\s+)?(?P<obj>[\w' -]+?)\s*(?:now|next|first|then|"
                     r"please)?\s*[.!?]*$", re.I)
WORK_OBJECTS = [
    ("workflow", r"^(?:next(?: one| step)?|it|this|that|everything|the rest)$"),
    ("conflict-resolution", r"\bconflicts?\b"), ("implementation-planning", r"\b(?:build |implementation )?plan\b"),
    ("architecture-design", r"\b(?:design|architecture|data model)\b"),
    ("build-verification", r"\b(?:tests?|testing|verification)\b"), ("security-analysis", r"\bsecurity\b"),
    ("final-reporting", r"\breport\b"), ("feature-selection", r"\b(?:selection|choices|picks)\b"),
    ("feature-comparison", r"\bcomparisons?\b"), ("source-reconnaissance", r"\b(?:sources|recon\w*)\b"),
    ("feature-extraction", r"^(?:the )?(?:features|feature list|inventory)$"),
    ("code-implementation", r"^(?:the )?(?:build|building|implementation|code|coding)$"),
]
SELECTED_REF = re.compile(r"\b(?:features?|ones|things|what)\s+(?:i|we|you)\s+(?:have\s+)?(?:picked|selected|chose|kept|"
                          r"included|wanted)\b|\b(?:the\s+)?(?:selected|chosen|kept|included|picked)\s+(?:features?|ones)\b",
                          re.I)
SEL_VERBS = re.compile(r"\b(?:keep|include|exclude|drop|defer|leave out|skip|remove|take|bring|grab|want|get|pick|"
                       r"choose|borrow|put|add|dump|ditch|cut|scrap)\b", re.I)
MERGE = re.compile(r"\b(?:mix|merge|combine|blend|fuse|unify)\b", re.I)
SKIP_STEP = re.compile(r"^\s*(?:please\s+|let'?s\s+)?(?:skip|hold off(?: on)?|pause|put off|forget about|leave)\s+"
                       r"(?:the\s+|on\s+the\s+)?(?:security(?: audit| check)?|audit|tests?|testing|verification|build|"
                       r"implementation|design|architecture|(?:build )?plan|report|reconnaissance|comparison|workflow|"
                       r"rest)\b", re.I)
START_STEP = re.compile(r"^\s*(?:let'?s\s+)?(?:start|begin|kick off|get going on)\s+(?:on\s+|with\s+)?(?:the\s+)?"
                        r"(?P<obj>design|architecture|build plan|plan|build|tests?|testing|security audit|audit|report|"
                        r"comparison|selection|extraction)\b", re.I)


def waiting_for_approval(mixer):
    if not mixer or not os.path.exists(os.path.join(mixer, "project.json")):
        return []
    return [n for n, st, _ in fm.statuses(mixer, fm.load_project(mixer)) if st == "waiting-approval"]


def _stage_of(name):
    """A step name, a capability id or a 3.4 short name -> the step name (for --presented)."""
    import capabilities as C
    if not name:
        return None
    n = name.strip().lower()
    if n in fm.BY_NAME:
        return n
    if n in C.REG:
        return C.REG[n].stage
    return fm.ALIASES.get(n) if fm.ALIASES.get(n) in fm.BY_NAME else None


# 3.7: independent execution words
CANCEL = re.compile(r"^\s*(?:please\s+|ok(?:ay)?[,]?\s+|actually[,]?\s+)*(?:cancel|stop|abort|halt|interrupt|terminate|"
                    r"call off)\b(?:\s+(?:working on|doing|running)\b)?(?:\s+(?P<obj>.+?))?\s*[.!]*$", re.I)
CANCEL_NOT = re.compile(r"\bCH\d+\b|\bapprov\w*\b|\brequests?\b|\bR\d{2,}\b|\bstop\s+(?:using|relying|supporting)\b|"
                        r"\bthe change\b", re.I)
PRONOUN_OBJ = re.compile(r"^(?:that|it|this|everything|all|the current (?:step|task|run|work)|what you'?re doing|"
                         r"the run|whatever is running|now)?$", re.I)
RUNNING = re.compile(r"\bwhat(?:'s| is| are)? (?:still )?(?:running|in progress|open|unfinished)\b|\bwhich (?:steps?|"
                     r"capabilit\w*|runs?|tasks?) (?:are|is) (?:running|open|in progress|unfinished)\b|"
                     r"\banything (?:running|in progress|unfinished)\b", re.I)
HISTORY = re.compile(r"\b(?:history|previous (?:runs?|executions?)|past runs?|earlier runs?|last runs?|"
                     r"how many times|runs? so far)\b|\bwhen (?:did|was) (?:you |we |it )?(?:last )?(?:run|do|did|done)\b",
                     re.I)
FROM_REPLY = re.compile(r"\b(?:improvements?|recommendations?|suggestions?|changes|fixes|ideas|proposals?|advice)\b.*"
                        r"\b(?:you|we)\s+(?:recommended|suggested|proposed|mentioned|discussed|talked about|came up with|"
                        r"gave|listed)\b|\bwhat you (?:recommended|suggested|proposed)\b|\byour (?:recommendations|"
                        r"suggestions|ideas|advice)\b", re.I)
ACT_ON = re.compile(r"\b(?:implement|build|apply|do|make|carry out|execute|code|add|use)\b", re.I)
ASPECT = re.compile(r"^\s*(?:(?:now|first|then|next|also|and|please)[,]?\s+)*(?:analy[sz]e|inspect|examine|investigate|"
                    r"study|look (?:at|into)|dig into|evaluate|assess|explore|explain|understand)\s+(?:how\s+)?"
                    r"(?P<obj>.+?)\s*[.!?]*$", re.I)
NOT_ASPECT = re.compile(r"\b(?:sources?|apps?|applications?|code|codebase|repos?|repositor\w*|projects?|features?|"
                        r"conflicts?|plans?|tests?|security|vulnerab\w*|reports?|selection|compatib\w*|menu|"
                        r"everything|idea|weakness\w*|competitor\w*|market|choices|decisions?|results?|"
                        r"comparisons?|it|this|them|both)\b", re.I)
ASPECT_SUFFIX = re.compile(r"\b(?:system|systems|architecture|architectures|layer|layers|setup|flow|flows|handling|"
                           r"module|modules|part|parts|side|implementation|stack|logic|approach|code)\b", re.I)
COMPARE_START = re.compile(r"^\s*(?:(?:now|first|then|next|also|and|please)[,]?\s+)*compare\b", re.I)
CHECK_COMPAT = re.compile(r"\b(?:check|run|do|analy[sz]e|verify|test|look at)\b.*\bcompatib\w*\b|"
                          r"^\s*(?:the\s+)?compatibility(?:\s+analysis)?\s*[.!?]*$", re.I)
BOTH_REF = re.compile(r"\b(?:both|the two|them|these|those|each)\b", re.I)


def _cancel_target(obj, mixer=None):
    """The capability a "cancel ..." names, or None for "cancel that" (then what is running decides)."""
    obj = re.sub(r"^\s*(?:the|my|our|this|that)\s+", "", (obj or "").strip(), flags=re.I)
    if PRONOUN_OBJ.match(obj):
        return None
    hit = _object_of(obj) or next((c for c, pat in WORK_OBJECTS if c != "workflow" and re.search(pat, obj.lower())),
                                  None)
    if hit:
        return hit
    r = _read(obj, mixer)
    return r["capability"] if r["intent"] == "capability" else "?"


def _object_of(text):
    return next((c for c, pat in SHOW_OBJECTS if pat.search(text)), None)


def _content_words(text):
    low = URL.sub(" ", text or "").lower()
    return [w for w in re.findall(r"[a-z][a-z0-9.+-]*", low) if w not in STOP and len(w) > 1]


def _project(mixer):
    if not mixer or not os.path.exists(os.path.join(mixer, "project.json")):
        return None
    try:
        return fm.load_project(mixer)
    except (fm.Refused, ValueError):
        return None


ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4}
NAME_NOISE = {"example", "demo", "app", "apps", "node", "sample", "test", "project", "the", "and", "for", "with"}


def source_refs(text, mixer):
    """[(app id, (start, end))] for the source apps a message names: "App A", "B's", "from B", "does B ...", a source's
    name ("Jotter"), a word unique to one source's name, or "the first app". Only registered ids count when there is a
    project; "I" is never an app."""
    project = _project(mixer)
    srcs = (project or {}).get("sources", [])
    ids = {s["id"] for s in srcs}
    ok = (lambda x: x in ids) if project else (lambda x: x != "I")
    found = []
    for pat, flags in ((r"\b(?:app|application|source|repo|repository|site|tool)\s+([A-Za-z]{1,2})\b(?!['\w])", re.I),
                       (r"(?<![\w-])([A-Z]{1,2})'s\b", 0),
                       (r"\b(?:from|in|of|than|to|with|and|or|vs\.?|versus|for|about|between|like|use|does|do|did|is|"
                        r"has|have|can|will|would)\s+([A-Z]{1,2})(?![\w'-])", 0),
                       (r"^\s*([A-Z]{1,2})\s*[?.!]*$", 0),
                       (r"^\s*([A-Z]{1,2})\s+(?:and|vs\.?|or|versus)\b", 0),
                       (r"(?<![\w'-])([A-Z])\s+(?:and|vs\.?|or|versus|with)\s+[A-Z](?![\w'-])", 0)):
        for m in re.finditer(pat, text, flags):
            x = m.group(1).upper() if flags else m.group(1)
            if ok(x):
                found.append((x, m.span(1)))
    low = text.lower()
    vocab = STOP | VERBS | NAME_NOISE | {w for _n, (_d, ws) in TOPICS.items() for w in ws} | \
        {w for _n, (_d, ws) in TECH.items() for w in ws}
    tokens = {}
    for s in srcs:
        for tok in set(re.findall(r"[a-z][a-z0-9]+", (s.get("name") or "").lower())) | {s.get("slug", "")}:
            if tok and len(tok) > 3 and tok not in vocab:
                tokens.setdefault(tok, set()).add(s["id"])
    for s in srcs:
        for cand in [(s.get("name") or "").lower()] + [t for t, owners in tokens.items() if owners == {s["id"]}]:
            if len(cand) < 4:
                continue
            for m in re.finditer(r"(?<![\w-])" + re.escape(cand) + r"(?:'s)?(?![\w-])", low):
                found.append((s["id"], m.span()))
    for m in re.finditer(r"\b(first|second|third|fourth|fifth)\s+(?:app|source|repo|one|application)\b", low):
        i = ORDINALS[m.group(1)]
        if i < len(srcs):
            found.append((srcs[i]["id"], m.span()))
    order = []
    for x, _sp in sorted(found, key=lambda f: f[1][0]):
        if x not in order:
            order.append(x)
    return order, [sp for _x, sp in found]


def current_choice(mixer, dimension):
    """What the project decided for a dimension, read from the design (stack, auth, decisions): a technology name,
    or None when nothing is recorded. Never a guess."""
    if not mixer or not dimension:
        return None
    path = os.path.join(mixer, "design", "architecture.json")
    if not os.path.exists(path):
        return None
    try:
        a = fm.load_json(path)
    except ValueError:
        return None
    texts = []
    stack = a.get("stack") or {}
    if isinstance(stack, dict):
        texts += [str(v) for k, v in stack.items() if k != "reasons" and (k.lower() == dimension or dimension in k.lower())]
    if dimension == "authentication":
        texts.append(json.dumps(a.get("auth") or {}))
    words = TOPICS.get(dimension, (None, [dimension]))[1] if dimension in TOPICS else [dimension]
    texts += [f"{d.get('decision', '')}" for d in a.get("decisions", []) if any(_has(str(d.get("decision", "")).lower(), w)
                                                                                for w in words)]
    for t in texts:
        for tech in find_tech(t):
            if tech["dimension"] == dimension:
                return tech["name"]
    return None


def _split_negations(t):
    """(kept text, negated clauses). A clause that starts with "don't", "without", "not yet"... is removed; the
    rest is read as the request ("compare the auth but don't build anything" -> "compare the auth")."""
    parts = [p for p in CLAUSES.split(t) if p and p.strip()]
    kept, negated = [], []
    for p in parts:
        (negated if NEGATOR.search(p) else kept).append(p.strip())
    return ", ".join(kept), negated


def _read(t, mixer, pending=None, presented=None):
    """One message, without conversation context -> a reading."""
    raw = t
    t = POLITE.sub("", t, count=1).strip() or raw.strip()
    low = t.lower()
    # remarks: thanks, praise, keeping things as they are
    if REMARK.search(t) or PRAISE.search(t) or (KEEP_AS_IS.search(t) and (find_tech(t) or re.search(r"\bas (?:it )?is\b", low))
                                                 and not ID_PATTERNS["features"].search(t)):
        return _r(raw, "remark", None, "run", _scope_from(t, mixer), 0.9)
    # decline: no / not yet / wait, and "don't approve / proceed / do it"
    if DECLINE.search(t) or NEG_PROCEED.search(t) or SKIP_STEP.search(t):
        return _r(raw, "decline", None, "run", {"negated": [t], "presented": presented}, 0.9)
    # approval: a yes with nothing changed after it; it counts only for what the previous reply presented
    yes = YES.search(t)
    if (yes or re.match(r"^\s*(?:i\s+)?approve\b", low)) and not NEGATOR.search(t):
        rest = t[yes.end():] if yes else ""
        if yes and MODIFIER.search(rest):
            t = re.sub(r"^[\s,.!;:-]*(?:but|except|however|though|although)?[\s,]*", "", rest)
            low = t.lower()
        else:
            pending = waiting_for_approval(mixer) if pending is None else pending
            named = _object_of(t)
            # only a hint that a yes may be an answer; whether anything can be approved is request_state's decision
            requests = (_project(mixer) or {}).get("approval_requests") or []
            if pending or presented or requests or re.search(r"\bapprove\b", low):
                return _r(raw, "approve", named, "run", dict(_scope_from(t, mixer), waiting=pending,
                                                              presented=presented), 0.8)
    if RUNNING.search(t):
        return _r(raw, "status", None, "run", {"running": True}, 0.9)
    cancel = CANCEL.match(t)
    if cancel and not CANCEL_NOT.search(t):
        if presented:  # an approval was just asked for: "cancel" is a no to it
            return _r(raw, "decline", None, "run", {"negated": [t], "presented": presented}, 0.9)
        return _r(raw, "cancel", _cancel_target(cancel.group("obj"), mixer), "run", {"object": cancel.group("obj") or ""},
                  0.85)
    if HISTORY.search(t):
        cap = _object_of(t) or next((c for c, pat in WORK_OBJECTS if c != "workflow" and re.search(pat, low)), None)
        if cap:
            return _r(raw, "capability", cap, "show", dict(_scope_from(t, mixer), history=True), 0.85)
    if STATUS.search(t) and not ID_PATTERNS["units"].search(t):
        return _r(raw, "status", None, "run", {}, 0.9)
    question = bool(QUESTION.search(t))
    # "implement the improvements you recommended": a reply is not part of the project; ask what to do with it
    if FROM_REPLY.search(t) and ACT_ON.search(t):
        return _r(raw, "unclear", None, "run", _scope_from(t, mixer), 0.2, alternatives=[], from_reply=True)
    # a change without the new choice: never invent it
    dis = DISLIKE.search(t)
    if dis and re.match(r"^\s*(?:please\s+)?(?:don'?t|do not|never|without|let'?s not|no need to)\b", t, re.I):
        dis = None  # "don't change the database" keeps it
    if dis and not parse_change(t) and not re.search(r"\bdon'?t\s+want\s+(?:you\s+)?to\b|\bdo not want\s+(?:you\s+)?to\b",
                                                      low):
        scope = _scope_from(t, mixer)
        dim = scope.get("dimension")
        techs = find_tech(t)
        decision_word = re.search(r"\b(?:design|architecture|approach|choice|stack|decision|setup|solution)\b", low)
        feats = (scope.get("matches") or {}).get("features")
        if dim or techs or decision_word or feats or re.search(r"\bmind\b", low):
            frm = techs[0]["name"] if techs else current_choice(mixer, dim or (techs[0]["dimension"] if techs else None))
            if not dim and techs:
                dim = techs[0]["dimension"]
            what = scope.get("topic")
            scope["change"] = {"what": what, "from": frm, "to": None, "dimension": dim, "unspecified": True}
            return _r(raw, "change", None, "run", scope, 0.8, question=question)
    # negative instructions: remove what they negate, read the rest
    kept, negated = _split_negations(t)
    if negated:
        if not _content_words(kept) and not ID_PATTERNS["features"].search(kept):
            return _r(raw, "decline", None, "run", {"negated": negated}, 0.85)
        t, low = kept, kept.lower()
    ch = parse_change(t)
    if ch and not (SHOW_START.search(t) and not question and not ch.get("to")):
        scope = dict(_scope_from(t, mixer), change=ch)
        if not ch.get("from") and ch.get("dimension"):
            ch["current"] = current_choice(mixer, ch["dimension"])
        return _r(raw, "change", None, "run", scope, 0.9, question=question, negated=negated)
    if STATEMENT.search(t) and not question:
        return _r(raw, "unclear", None, "run", _scope_from(t, mixer), 0.2, alternatives=[], statement=True)
    ents = entities(t)
    if NEW_PROJECT.search(t):
        scope = _scope_from(t, mixer)
        scope["sources"] = ents.get("urls", []) + ents.get("paths", [])
        return _r(raw, "new-project", None, "run", scope, 0.9)
    scope = _scope_from(t, mixer)
    aspect = _aspect(t, mixer, scope, question, negated)
    if aspect:
        return aspect
    # topic-scoped compatibility, as a yes/no question ("is A's auth compatible with B's?"): a comparison
    compat_words = re.search(r"\bcompatib\w*\b|\bwork\s+with\b|\bwork together\b|\bfit (?:with|together)\b|"
                             r"\bintegrate with\b", low)
    scoped = bool(scope.get("dimension") or (scope.get("source_apps") and scope.get("topic")))
    if compat_words and scoped:
        return _r(raw, "capability", "feature-comparison", "run", scope, 0.85, question=question, negated=negated)
    # show: questions and requests about results
    show = bool(SHOW_START.search(t)) and not re.match(r"^\s*(?:compare|implement|build)", low)
    review = bool(REVIEW.search(t) and RESULTS.search(t))
    yesno = bool(YESNO.search(t)) and not question
    if (show or review or yesno) and not question:
        obj = _object_of(t)
        if obj is None and (show or yesno) and find_tech(t):
            obj = "architecture-design"  # "is SQLite a good choice?": what the design says about it
        if obj:
            if obj == "conflict-resolution":
                scope["filter"] = _conflict_filter(low)
                if (scope.get("topic") or "") in ("compatibility", "compatibility conflicts", "conflicts", "conflict"):
                    scope["topic"] = None  # "the compatibility conflicts" are all of them, not a topic
            if obj == "feature-comparison" or (re.search(r"\bcompar\w*\b|\bdiffer\w*\b|\bversus\b|\bvs\b|"
                                                         r"\bwhich (?:source|app|one|repo)s? .*\b(?:better|best)\b", low)
                                               and obj != "conflict-resolution"):
                return _r(raw, "capability", "feature-comparison", "run", scope, 0.85, negated=negated)
            return _r(raw, "capability", obj, "show", scope, 0.85, negated=negated)
    # "why did you choose SQLite?": what the design recorded, not a change
    if re.match(r"^\s*why\b", low) and (find_tech(t) or re.search(r"\b(?:choose|chose|chosen|pick|picked|decide|decided|"
                                                                   r"use|design)\b", low)):
        return _r(raw, "capability", "architecture-design", "show", scope, 0.8, question=question)
    st = START_STEP.search(t)
    if st:
        obj = st.group("obj").lower()
        target = next((c for c, pat in WORK_OBJECTS if re.search(pat, obj)), None) or \
            {"audit": "security-analysis", "security audit": "security-analysis", "extraction": "feature-extraction"}.get(obj)
        if target and target != "workflow":
            return _r(raw, "capability", target, "run", scope, 0.85, question=question, negated=negated)
    # two named sources and an area: compare them ("check if A and B use the same database")
    if len(scope.get("source_apps") or []) >= 2 and (scope.get("dimension") or re.search(r"\bsame\b|\bboth\b", low)) \
            and not SEL_VERBS.search(t):
        return _r(raw, "capability", "feature-comparison", "run", scope, 0.85, question=question, negated=negated)
    # "work on / start on / carry on with X"
    w = WORK_ON.search(t)
    if w:
        obj = w.group("obj").strip().lower()
        target = next((c for c, pat in WORK_OBJECTS if re.search(pat, obj)), "code-implementation")
        if target == "workflow":
            return _r(raw, "workflow", None, "run", scope, 0.85)
        if target == "code-implementation" and not re.search(WORK_OBJECTS[-1][1], obj):
            scope = dict(_scope_from(obj, mixer), **{k: v for k, v in scope.items() if k == "source_apps"})
        elif target == "code-implementation":
            for k in ("topic", "terms", "dimension", "matches", "units_from_topic"):
                scope.pop(k, None)
        return _r(raw, "capability", target, "run", scope, 0.85, question=question, negated=negated)
    scores = {}
    for cap, weight, pat in RUN:
        if pat.search(t):
            scores[cap] = scores.get(cap, 0) + weight
    if ents.get("units"):
        scores["code-implementation"] = scores.get("code-implementation", 0) + 2
    if ents.get("features") and re.search(r"\b(keep|include|exclude|drop|defer|only if)\b", low):
        scores["feature-selection"] = scores.get("feature-selection", 0) + 3
    if ents.get("conflicts"):
        scores["conflict-resolution"] = scores.get("conflict-resolution", 0) + 3
    if (ents.get("urls") or ents.get("paths")) and not scores.get("workflow"):
        scores["source-reconnaissance"] = scores.get("source-reconnaissance", 0) + 3
    if scope.get("source_apps") and SEL_VERBS.search(t) and not scores.get("feature-comparison"):
        scores["feature-selection"] = scores.get("feature-selection", 0) + 5
    if SELECTED_REF.search(t) and scores.get("feature-selection", 0) <= 4 and \
            any(scores.get(c) for c in ("code-implementation", "feature-comparison", "build-verification")):
        scores.pop("feature-selection", None)
    if re.match(r"^\s*(?:(?:now|then|next|please)\s+)?(?:re-?)?design\b", low):
        scores.pop("workflow", None)  # "design the combined app": its design, not the whole job
        scores["architecture-design"] = scores.get("architecture-design", 0) + 4
    if not scores:
        return _r(raw, "unclear", None, "run", scope, 0.0, alternatives=_suggest(), question=question)
    if scores.get("workflow", 0) >= 5:
        scores.pop("code-implementation", None)
    # "merge the two auth systems" names one area, not the apps: compare that area, never the whole workflow
    if scores.get("workflow") and MERGE.search(t) and (scope.get("topic") or "") in TOPICS:
        scores.pop("workflow")
        scores["feature-comparison"] = scores.get("feature-comparison", 0) + 6
    # "combine the two notes features": features into one menu group, not the apps into one app
    elif scores.get("workflow") and MERGE.search(t) and re.search(r"\bfeatures?\b", low) and \
            not re.search(r"\b(?:apps?|applications?|repos?|repositories|projects?|sources?|them|these|those)\b", low):
        scores.pop("workflow")
        scores["feature-classification"] = scores.get("feature-classification", 0) + 6
    for strong in ("feature-extraction", "feature-comparison", "feature-classification", "feature-selection"):
        if scores.get(strong, 0) >= 4:
            scores.pop("source-reconnaissance", None)
    if scores.get("feature-comparison", 0) >= 6:
        scores.pop("compatibility-analysis", None)
        scores.pop("conflict-resolution", None)
    if scores.get("implementation-planning", 0) >= 5:
        scores.pop("code-implementation", None)
    if scores.get("security-analysis", 0) >= 6:
        scores.pop("build-verification", None)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], _precedence(kv[0])))
    top, top_score = ranked[0]
    second = ranked[1] if len(ranked) > 1 else (None, 0)
    confidence = round(min(1.0, top_score / 6.0) * (1.0 if not second[0] else max(0.3, 1 - second[1] / (top_score + 1e-9) / 2)), 2)
    alternatives = [{"capability": c, "score": sc} for c, sc in ranked[1:4]]
    # a lone weak word ("the design", "tests") is not a request to run a step
    if top_score < 3 and not question:
        return _r(raw, "unclear", None, "run", scope, confidence, alternatives=[{"capability": top, "score": top_score}]
                  + alternatives, question=question)
    # two unrelated capabilities asked for about equally: ask which (a dependent one already includes the other)
    if second[0] and top_score - second[1] <= 1 and _independent(top, second[0]):
        return _r(raw, "unclear", None, "run", scope, confidence,
                  alternatives=[{"capability": top, "score": top_score}] + alternatives, question=question)
    if top == "compatibility-analysis" and scoped:
        top = "feature-comparison"
    if top in ("workflow", "status", "help"):
        if top == "workflow" and (ents.get("urls") or ents.get("paths")):
            scope["sources"] = ents.get("urls", []) + ents.get("paths", [])
        return _r(raw, top, None, "run", scope, confidence, alternatives=alternatives, question=question)
    if top == "feature-comparison" and not scope.get("topic") and not scope.get("features"):
        scope["topic"] = None
    if top == "conflict-resolution" and not re.search(r"\b(?:resolve|settle|decide|fix|go with|choose|pick)\b", low):
        scope["filter"] = _conflict_filter(low)
        return _r(raw, "capability", top, "show", scope, confidence, alternatives=alternatives)
    return _r(raw, "capability", top, "run", scope, confidence, alternatives=alternatives, question=question,
              negated=negated)


def _aspect(t, mixer, scope, question, negated):
    """3.7: one area analysed or compared directly ("analyze the authentication system", "now inspect the
    backend", "compare the database architecture", "check compatibility between the selected features")."""
    raw, low = t, t.lower()
    srcs = len((_project(mixer) or {}).get("sources") or [])
    if CHECK_COMPAT.search(t) and not re.search(r"\bconflicts?\b", low) and not (
            scope.get("dimension") or (scope.get("source_apps") and scope.get("topic"))):
        done = _project(mixer) and dict((n, x) for n, x, _ in fm.statuses(mixer, _project(mixer))).get(
            "compatibility-analysis") == "done" and not re.search(r"\b(?:again|redo|re-?run)\b", low)
        return _r(raw, "capability", "compatibility-analysis", "show" if done else "run", scope, 0.85,
                  question=question, negated=negated)
    if COMPARE_START.search(t) and not ID_PATTERNS["conflicts"].search(t):
        sc = dict(scope)
        if ASPECT_SUFFIX.fullmatch((sc.get("topic") or "").strip()) or sc.get("topic") in ("architectures",):
            sc["topic"] = None
        return _r(raw, "capability", "feature-comparison", "run", sc, 0.85, question=question, negated=negated)
    m = ASPECT.match(t)
    if not m:
        return None
    obj = m.group("obj")
    core = ASPECT_SUFFIX.sub(" ", re.sub(r"\b(?:the|their|its|our|my|of|in|both|each)\b", " ", obj, flags=re.I)).strip()
    if not core or NOT_ASPECT.search(obj) or _conversation_kind(obj) or find_tech(obj) and not scope.get("dimension"):
        return None
    topic = topic_of(core)
    if not topic:
        return None
    sc = dict(scope, topic=topic, aspect=True)
    if srcs >= 2:
        return _r(raw, "capability", "feature-comparison", "run", sc, 0.85, question=question, negated=negated)
    return _r(raw, "capability", "feature-extraction", "show", sc, 0.8, question=question, negated=negated)


def _conflict_filter(low):
    if re.search(r"\bunresolved\b|\bopen\b|\bremaining\b|\bpending\b|\boutstanding\b|\bunsettled\b", low):
        return "unresolved"
    return "all" if re.search(r"\ball\b|\bevery\b|\bresolved\b|\beverything\b|\bsettled\b", low) else "unresolved"


def _independent(a, b):
    """Neither capability needs the other's output (hard dependencies, followed all the way back)."""
    import capabilities as C
    if a not in C.REG or b not in C.REG:
        return False

    def ancestors(c, acc):
        cap = C.REG[c]
        for p in cap.depends_on:
            if p != c and p not in acc:
                acc.add(p)
                ancestors(p, acc)
        return acc
    return a not in ancestors(b, set()) and b not in ancestors(a, set())


def _merge(base, cur, text, mixer):
    """A follow-up: the previous reading, with what this message changes (topic, sources, filter, object)."""
    out = json.loads(json.dumps(base))
    out["text"], out["via"], out["follows"] = text, "follow-up", base["text"]
    s, c = out["scope"], cur["scope"]
    obj = _object_of(text)
    if obj and base["mode"] == "show":
        out["capability"] = obj
    if c.get("topic"):
        for k in ("topic", "terms", "dimension"):
            s.pop(k, None)
        for k in ("topic", "terms", "dimension"):
            if c.get(k):
                s[k] = c[k]
    for k in ("source_apps", "features", "units", "unified", "decisions", "conflicts", "tech"):
        if c.get(k):
            s[k] = c[k]
    low = text.lower()
    if out.get("capability") == "conflict-resolution" and re.search(r"\ball\b|\bevery\b|\bunresolved\b|\bopen\b", low):
        s["filter"] = _conflict_filter(low)
    s.pop("matches", None)
    s.pop("units_from_topic", None)
    if mixer and os.path.exists(os.path.join(mixer, "project.json")):
        try:
            import analysis
            s["matches"] = analysis.resolve_scope(mixer, s)
        except (OSError, ValueError, KeyError, fm.Refused):
            pass
        if (s.get("matches") or {}).get("units") and not c.get("units"):
            s["units_from_topic"] = s["matches"]["units"]
            s.pop("units", None)
    return out


def understand(text, mixer=None, context=None):
    """The reading of one message. context (all optional): "previous" (the user's previous message, for follow-ups
    and corrections) and "presented" (the step whose approval the previous reply asked for)."""
    context = context or {}
    raw = (text or "").strip()
    legacy = fm.route(raw)
    if legacy["command"] not in ("task", "status", "help"):  # "build IU001 and run the tests": two tasks, not a command
        body = re.sub(r"^/?feature-mixer\s*[+:]?\s*", "", raw, flags=re.I)
        if len(split_tasks(body)) > 1:
            c = compound_reading(previous_messages(context) + [body], mixer,
                                 (context.get("presented") or "").strip() or None)
            if c and not c.get("single"):
                c["text"], c["legacy"] = raw, legacy
                return c
    if legacy["command"] != "task":
        cmd = legacy["command"]
        if cmd in ("status", "help"):
            return _result(raw, cmd, None, "run", {}, 1.0, [], "command", legacy)
        import capabilities as C
        cap = C.capability_for_stage(cmd)
        scope = _scope_from(legacy.get("args") or "", mixer)
        return _result(raw, "capability", cap, "run", scope, 1.0, [], "command", legacy)
    t = legacy["args"]
    presented = (context.get("presented") or "").strip() or None
    earlier = previous_messages(context)
    prev = earlier[-1] if earlier else None
    if IMPROVE.match(t):  # "improve this project": ask which improvement; never guess one and start it
        return _r(raw, "unclear", None, "run", {}, 0.0, alternatives=[], improve=improve_options(mixer) or None,
                  legacy=legacy)
    c = compound_reading(earlier + [t], mixer, presented)
    if c and not c.get("single"):
        c["text"], c["legacy"] = raw, legacy
        return c
    excluded = (c or {}).get("exclusions") or []
    r = _understand_one(raw, t, legacy, mixer, presented, prev)
    both = _both_of(r, t, earlier, mixer)
    if both:
        return both
    if excluded and r["intent"] in ("capability", "workflow", "change"):
        r["scope"]["excluded"] = excluded
    return r


def _both_of(r, t, earlier, mixer):
    """"Compare both architectures" after "analyze the frontend" and "inspect the backend": which two? Asked once,
    with the readings that differ, never guessed."""
    if r["intent"] != "capability" or r["capability"] != "feature-comparison" or not BOTH_REF.search(t) or \
            r["scope"].get("topic") or r["scope"].get("features") or not earlier:
        return None
    topics = []
    for e in reversed(earlier):  # the most recent two areas the user looked at
        er = _read(e, mixer)
        tp = er["scope"].get("topic") if er["intent"] == "capability" and er["capability"] in (
            "feature-comparison", "feature-extraction") else None
        if tp and tp not in topics:
            topics.append(tp)
    if len(topics) < 2:
        return None
    topics = topics[:2][::-1]
    opts = [f"the two apps' {topics[0]} and their {topics[1]} (one comparison each)",
            f"the {topics[0]} with the {topics[1]}", "the two apps as a whole"]
    return _r(r["text"], "unclear", None, "run", dict(r["scope"]), 0.3, alternatives=[], options=opts,
              both=topics)


def previous_messages(context):
    """The earlier user messages Claude passed (oldest first); one string is one message (3.5 behaviour)."""
    p = (context or {}).get("previous")
    if not p:
        return []
    return [x for x in ([p] if isinstance(p, str) else list(p)) if x and x.strip()]


def _base_reading(prev, mixer):
    """The reading a follow-up builds on; for a request with several tasks, its last capability task."""
    base = understand(prev, mixer)
    if base["intent"] == "compound":
        last = [t for t in base["tasks"] if t["kind"] == "capability" and t["status"] not in ("removed", "duplicate")]
        last = [t for t in last if t["scope"].get("topic")] or last  # "and the databases?" follows a topic
        if last:
            base = _read(last[-1]["text"], mixer)
    return base


def _understand_one(raw, t, legacy, mixer, presented, prev):
    """The 3.5 reading of one message (with the previous message for follow-ups and corrections)."""
    # corrections ("no, I meant the accounts", "not the dashboard, the reports") and follow-ups ("and B?")
    marker, core = None, t
    m = NOT_X_BUT_Y.match(t) or CORRECTION.match(t) or FOLLOW.match(t)
    if m:
        marker = "correction" if m.re is not FOLLOW else "follow-up"
        core = m.group("y") if m.re is NOT_X_BUT_Y else t[m.end():]
    r = _read(core if marker else t, mixer, presented=presented)
    elliptical = r["intent"] == "unclear" and not r.get("statement") and not r.get("from_reply") and \
        len(_content_words(core)) <= 4
    bare = marker == "follow-up" and not re.match(r"^\s*(?:let'?s\s+)?(?:" + "|".join(sorted(VERBS)) + r")\b", core, re.I) \
        and not SHOW_START.search(core) and r["intent"] == "capability"
    if marker or elliptical:
        if bare and prev:
            base = _base_reading(prev, mixer)
            if base["intent"] == "capability":
                out = _merge(base, r, core, mixer)
                out["capability"] = r["capability"]
                if base["mode"] != "show":
                    out["mode"] = r["mode"]
                out["legacy"] = legacy
                return out
        if r["intent"] != "unclear" and not elliptical:
            r["text"], r["legacy"] = raw, legacy
            if marker == "correction":
                r["correction"] = True
            return r
        if prev:
            base = _base_reading(prev, mixer)
            if base["intent"] in ("capability", "workflow", "change"):
                out = _merge(base, r, core, mixer)
                out["legacy"] = legacy
                if marker == "correction":
                    out["correction"] = True
                return out
        if marker:
            r = _r(raw, "unclear", None, "run", r["scope"], 0.0, alternatives=[], needs_previous=True)
    r["text"], r["legacy"] = raw, legacy
    return r


PRECEDENCE = ["workflow", "status", "help", "feature-comparison", "feature-extraction", "feature-classification",
              "feature-selection", "conflict-resolution", "compatibility-analysis", "implementation-planning",
              "code-implementation", "architecture-design", "security-analysis", "build-verification",
              "final-reporting", "source-reconnaissance"]


def _precedence(c):
    return PRECEDENCE.index(c) if c in PRECEDENCE else 99


def _suggest():
    return [{"capability": c, "score": 0} for c in ("feature-comparison", "feature-extraction", "workflow")]


def _scope_from(text, mixer=None):
    ents = entities(text)
    scope = {}
    for k in ("features", "units", "unified", "decisions", "menu_rows", "conflicts", "urls", "paths", "tech"):
        if ents.get(k):
            scope[k] = ents[k]
    apps, spans = source_refs(text, mixer)
    if apps:
        scope["source_apps"] = apps
    blank = text
    for a, b in sorted(spans, reverse=True):
        blank = blank[:a] + " " * (b - a) + blank[b:]
    blank = re.sub(r"\b(?:app|application|source|repo|repository)\b\s*(?:'s)?", " ", blank, flags=re.I)
    topic = topic_of(blank)
    if topic:
        scope["topic"] = topic
        scope["terms"] = topic_terms(topic)
        dim = dimension_of(topic)
        if dim:
            scope["dimension"] = dim
    project = _project(mixer)
    if project and SELECTED_REF.search(text):
        inc = [f for f, st in fm.evaluate_selection(mixer, project)["state"].items() if st.startswith("included")]
        if inc:
            scope["features"] = sorted(set(scope.get("features", [])) | set(inc))
            scope["selected_features"] = True
            if topic and not dimension_of(topic):
                scope.pop("topic", None)
                scope.pop("terms", None)
    if project:
        try:
            import analysis
            scope["matches"] = analysis.resolve_scope(mixer, scope)
        except (OSError, ValueError, KeyError, fm.Refused):
            pass
        if not scope.get("units") and (scope.get("matches") or {}).get("units"):
            scope["units_from_topic"] = scope["matches"]["units"]
    return scope


def _r(text, intent, cap, mode, scope, confidence, alternatives=None, **flags):
    out = _result(text, intent, cap, mode, scope, confidence, alternatives or [], "words", None)
    out.update({k: v for k, v in flags.items() if v})
    return out


def _result(text, intent, cap, mode, scope, confidence, alternatives, via, legacy):
    return {"text": text, "intent": intent, "capability": cap, "mode": mode, "scope": scope or {},
            "confidence": confidence, "alternatives": alternatives, "via": via, "legacy": legacy}


# ---------------------------------------------------------------------------------------------
# Improvement 02: a yes is bound to a recorded approval request (approvals.py request / request-plan /
# request-phase), never to free text. The router only reads; it never records, and never says anything was
# recorded unless the approval mechanism's own signed records show it.
# ---------------------------------------------------------------------------------------------

# what the user's words name, as (kind, action or phase, patch id)
NAMED_OPERATIONS = [
    (r"\b(?:the\s+)?(?:build |implementation )?plan\b", ("plan", None)),
    (r"\b(?:selection|choices|picks|selected features)\b", ("phase", "selection")),
    (r"\b(?:compatibility|conflict decisions|conflicts)\b", ("phase", "compatibility")),
    (r"\b(?:design|architecture)\b", ("phase", "architecture")),
    (r"\b(?:tests?|test run)\b", ("action", "run-tests")),
    (r"\b(?:checks?|build verification)\b", ("action", "run-checks")),
    (r"\b(?:install\w*|dependenc\w*|packages?)\b", ("action", "install-dependencies")),
    (r"\bmigrat\w*\b", ("action", "migration")),
    (r"\b(?:clone|network|fetch)\b", ("action", "network")),
    (r"\b(?:patch\w*|change plan)\b|\bP\d{2,}\b", ("action", "apply-patch")),
    (r"\bdeploy\w*\b", ("action", "deployment")),
]
APPROVAL_STATES = ("none", "requested", "awaiting-confirmation", "confirmation-received", "recorded", "rejected",
                   "rejection-received", "expired", "revoked", "changed", "mismatch", "invalid")


def named_operation(text):
    """(kind, action or phase, patch id) the message names, or None."""
    pid = re.search(r"\bP\d{2,}\b", text)
    for pat, (kind, what) in NAMED_OPERATIONS:
        if re.search(pat, text, re.I):
            return kind, what, pid.group(0) if pid else None
    return None


def _matches(req, named):
    if not named:
        return True
    kind, what, pid = named
    if req.get("kind") != kind:
        return False
    if kind == "phase" and what != req.get("phase"):
        return False
    if kind == "action" and what != req.get("action"):
        return False
    argv = (req.get("scope") or {}).get("argv") or []
    if pid and not (len(argv) >= 3 and argv[2] == pid):
        return False
    return True


def resolve_presented(mixer, presented, project=None):
    """(request state or None, why). `presented` is a request id (R03), or a step whose latest recorded request is
    meant. Anything else identifies nothing: free text is never proof that a request exists."""
    import approvals
    if not presented:
        return None, None
    project = project or _project(mixer) or {}
    p = str(presented).strip()
    if approvals.REQUEST_ID.match(p.upper()):
        return approvals.request_state(mixer, p.upper(), project), None
    stage = _stage_of(p)
    if stage:
        reqs = [r for r in project.get("approval_requests", []) if r.get("stage") == stage]
        if not reqs:
            return None, (f"no approval request was recorded for \"{_label(stage)}\", so nothing shows what was "
                          "presented")
        return approvals.request_state(mixer, reqs[-1]["id"], project), None
    return None, f"\"{p}\" does not identify a recorded approval request"


def _grant_command(mixer, req):
    who = '--granted-by "<the user\'s name>" --user-confirmed'
    if req.get("kind") == "plan":
        return [f"python3 scripts/approvals.py approve-plan --mixer {mixer} --request {req['id']} {who}",
                f"python3 scripts/fm.py --mixer {mixer} complete implementation-plan"]
    if req.get("kind") == "phase":
        cmds = [f"python3 scripts/approvals.py approve-phase --mixer {mixer} --phase {req['phase']} --request "
                f"{req['id']} {who}"]
        return cmds + ([f"python3 scripts/fm.py --mixer {mixer} complete {req['stage']}"] if req.get("stage") else [])
    return [f"python3 scripts/approvals.py grant --mixer {mixer} --request {req['id']} {who}"]


def _pending_list(mixer, project):
    import approvals
    try:
        pend = approvals.pending_requests(mixer, project)
    except ValueError:
        pend = []
    waiting = [n for n in waiting_for_approval(mixer)]
    asked = {x["request"].get("stage") for x in pend}
    return pend, [w for w in waiting if w not in asked]


def approval_reading(mixer, u, project=None, decline=False):
    """What a yes (or a no) means right now. {"state", "request", "operation", "recorded": False, "says", "ask",
    "plan"}. `recorded` is True only when an approval naming the request is already in the signed records."""
    project = project or _project(mixer) or {}
    s = u["scope"]
    presented = s.get("presented")
    named = named_operation(u["text"])
    st, why = resolve_presented(mixer, presented, project)
    pend, unrequested = _pending_list(mixer, project) if project else ([], [])
    listing = "; ".join(f"{x['id']}: {x['request']['operation']}" for x in pend)
    no_req = ", ".join(f"\"{_label(w)}\"" for w in unrequested)
    out = {"state": "none", "request": None, "operation": None, "recorded": False}

    def ask(state, says, question):
        out.update(state=state, says=says, ask=question + (f" Waiting for an answer: {listing}." if listing else "")
                   + (f" Waiting for approval but not yet presented through a request: {no_req}." if no_req else ""))
        return out
    if not presented:
        if not pend and not unrequested:
            if decline:
                return dict(out, says="Nothing was waiting for an answer; nothing changes.")
            if named:
                return ask("invalid", "There is no approval request for that.", "What should this yes apply to?")
            return dict(out, says="Nothing is waiting for your approval, so this yes approves nothing.")
        word = "no" if decline else "yes"
        if named:
            hits = [x for x in pend if _matches(x["request"], named)]
            if len(hits) == 1:
                return ask("awaiting-confirmation", "Nothing is recorded from this answer alone.",
                           f"Is this your {word} to request {hits[0]['id']} ({hits[0]['request']['operation']}), as it "
                           "was shown to you?")
            if not hits:
                return ask("invalid", "What you named is not waiting for your approval: there is no pending request "
                                      "for it.", f"Which request is this {word} for?")
        return ask("awaiting-confirmation", "Nothing is recorded from this answer alone.", f"Which request is this {word} for?")
    if st is None:
        return ask("invalid", f"This cannot be recorded: {why}.", "Which request is it for? Present the operation "
                                                                  "through an approval request first.")
    req = st.get("request") or {}
    out.update(request=st["id"], operation=req.get("operation"), stage=req.get("stage"))
    state = st["state"]
    if state in ("unknown", "invalid", "unverifiable"):
        return ask("invalid", f"This cannot be recorded: {st['why']}.",
                   "It has to be presented again as a new request. Which operation is this answer for?")
    if state == "recorded":
        ap = st.get("approval_state")
        out["recorded"] = ap == "active"
        if ap == "active":
            return ask("recorded", f"Request {st['id']} was already recorded ({st['why']}); there is nothing more to "
                                   "record.", "Is this answer for something else?")
        lbl = {"revoked": "revoked", "expired": "expired", "used-up": "expired", "missing": "invalid"}.get(ap, "changed")
        out["recorded"] = False
        return ask(lbl, f"Request {st['id']} was recorded, but that approval is no longer valid ({st['why']}).",
                   "It needs a new request, shown to you again. Shall I present it again?")
    if state in ("rejected", "superseded"):
        return ask("rejected" if state == "rejected" else "invalid", f"Request {st['id']} is {state}: {st['why']}.",
                   "Which request is this answer for?")
    if state == "expired":
        return ask("expired", f"Request {st['id']} expired before it was answered.", "Shall I present it again?")
    if state == "changed":
        return ask("changed", f"What request {st['id']} showed has changed since: {st['why']}.",
                   "It has to be shown to you again before it can be approved. Shall I present it again?")
    # pending
    if not _matches(req, named):
        return ask("mismatch", f"Request {st['id']} is for: {req.get('operation')}. Your words name something else.",
                   "Which one do you mean?")
    if decline:
        out.update(state="rejection-received", says=f"Your no to request {st['id']} ({req.get('operation')}) is "
                   "received. Nothing is approved; the request is marked rejected when that command runs.",
                   plan={"steps": [{"action": "reject", "who": "claude", "label": "Record the no",
                                    "capability": None, "approvals": [], "commands": [
                                        f"python3 scripts/approvals.py reject --mixer {mixer} --request {st['id']}"],
                                    "why": "the user said no to exactly this request"}]})
        return out
    out.update(state="confirmation-received",
               says=(f"Your yes to request {st['id']} ({req.get('operation')}) is received. It is not recorded yet: it "
                     "is recorded only when that command succeeds, and it refuses if the request is no longer pending "
                     "or what it showed has changed."),
               plan={"steps": [{"action": "approve", "who": "claude", "label": f"Record the approval ({st['id']})",
                                "capability": None, "approvals": [], "request": st["id"],
                                "commands": _grant_command(mixer, req),
                                "why": "the yes answers exactly this recorded request; report it recorded only after "
                                       "the command prints granted or approved"}]})
    return out


# ---------------------------------------------------------------------------------------------
# the answer: what was understood, what will happen, in plain words
# ---------------------------------------------------------------------------------------------

EXAMPLES = {
    "source-reconnaissance": "study https://github.com/acme/app and ~/code/other",
    "feature-extraction": "extract all features from these two repositories",
    "feature-classification": "which features overlap?",
    "feature-selection": "keep A-F001 and A-F003, drop B-F002",
    "feature-comparison": "compare their authentication systems",
    "compatibility-analysis": "can these work together?",
    "conflict-resolution": "show me the unresolved conflicts",
    "architecture-design": "design the combined app",
    "implementation-planning": "plan the build",
    "code-implementation": "implement the dashboard",
    "security-analysis": "is the app secure?",
    "build-verification": "run the tests",
    "final-reporting": "write the final report",
}

ACTION_WORDS = {
    "run": "runs", "redo": "is redone", "continue": "is finished", "reopen": "reopens for this part only",
    "approve": "waits for your yes", "show": "is shown from the recorded results", "analyse": "is computed from the "
    "current reports (nothing else changes)", "blocked": "cannot start", "build-units": "builds only the units "
    "needed", "nothing-yet": "has nothing to show yet",
}


def _plain(text):
    import analysis
    return analysis.plain(text)


def describe(u):
    s = u.get("scope") or {}
    about = s.get("topic") or ", ".join(s.get("features") or s.get("units") or [])
    if u["intent"] == "capability":
        import capabilities as C
        label = C.REG[u["capability"]].label
        if u["mode"] == "show":
            what = {"conflict-resolution": "show " + ("all the" if s.get("filter") == "all" else "the unresolved")
                    + " conflicts"}.get(
                u["capability"], f"show the results of \"{label.lower()}\"")
        else:
            what = label.lower()
        if u.get("question"):
            what = "a question about: " + what
        apps = s.get("source_apps")
        return what + (f" (about {about})" if about else "") + (f" (source {', '.join(apps)})" if apps else "")
    if u["intent"] == "workflow":
        return "the whole job, from the first step not done yet, stopping where you need to decide"
    if u["intent"] == "change" and (s.get("change") or {}).get("unspecified"):
        c = s["change"]
        return "a change to " + (c.get("what") or c.get("dimension") or "an earlier decision") + ", without the new choice yet"
    if u["intent"] == "change":
        c = s.get("change") or {}
        return "a change: " + " ".join(x for x in [c.get("what") or c.get("dimension") or "",
                                                     f"from {c['from']}" if c.get("from") else "",
                                                     f"to {c['to']}" if c.get("to") else ""] if x)
    return {"status": "where the project stands", "help": "what Feature Mixer can do",
            "approve": "your approval", "decline": "not now / no", "remark": "a remark",
            "new-project": "a new project"}.get(u["intent"], "unclear")


def _say_plan(p):
    lines = []
    pre = [x for x in p["steps"] if x.get("as_prerequisite")]
    if p.get("execution") == "needs-prerequisites":
        lines.append("First, what it needs: " + ", ".join(x["label"] for x in pre) + " (no approval needed; Claude says "
                     "so and does it, then this).")
    elif p.get("execution") == "prerequisites-need-you":
        lines.append("It needs something that only you can approve or decide first: " + "; ".join(
            f"{x['label']} ({x['prerequisite_why']})" for x in pre if not x["may_start"]) + ". Nothing is started "
            "on your behalf.")
    todo = [x for x in p["steps"] if x["action"] != "reuse"]
    reuse = [x["label"] for x in p.get("reusing", [])] + [x["label"] for x in p["steps"] if x["action"] == "reuse"]
    if reuse:
        lines.append("Already done and reused: " + ", ".join(dict.fromkeys(reuse)) + ".")
    for x in p["steps"]:
        if x["action"] == "reuse" and x.get("capability") == p.get("capability"):
            w = _plain(x["why"])
            lines.append(w[:1].upper() + w[1:] + ".")
    if p.get("kind") == "workflow" and len(todo) > 3:
        first, rest = todo[:2], todo[2:]
        lines.append("What happens:")
        for i, x in enumerate(first, 1):
            lines.append(f"  {i}. {x['label']} {ACTION_WORDS.get(x['action'], x['action'])} — {_plain(x['why'])}")
        lines.append("  then, in order: " + ", ".join(x["label"] for x in rest) + ".")
        if p.get("stops_at"):
            lines.append("It stops for your yes at: " + ", ".join(p["stops_at"]) + "; and before each clone, patch, "
                         "install, migration and test run.")
        return lines
    if todo:
        lines.append("What happens:")
        for i, x in enumerate(todo, 1):
            extra = f" — {_plain(x['why'])}" if x.get("why") else ""
            wait = f" (after: {x['blocked_by']})" if x.get("blocked_by") else ""
            lines.append(f"  {i}. {x['label']} {ACTION_WORDS.get(x['action'], x['action'])}{extra}{wait}")
    if p.get("invalidates"):
        import analysis
        lines.append("If its results change, these later steps go out of date and are redone: "
                     + ", ".join(f"\"{analysis.LABEL[n]}\"" for n in p["invalidates"]) + ".")
    ahead = p.get("approvals_ahead") or []
    lines.append(("Approvals ahead (asked when reached, never assumed): " + "; ".join(ahead) + ".") if ahead
                 else "Nothing here needs your approval.")
    return lines


def _new_sources(mixer, items):
    """The links and folders of a message that are not sources of the project yet."""
    project = _project(mixer)
    if not project:
        return list(items)
    root = os.path.dirname(os.path.abspath(mixer))
    have = {fm._source_key(s, root) for s in project.get("sources", [])}
    out = []
    for x in items:
        try:
            key = fm.classify_input(x, root)[1]
        except fm.Refused:
            key = None
        if key not in have:
            out.append(x)
    return out


def _label(stage):
    import analysis
    return analysis.LABEL.get(stage, stage)


def _ask_unclear(u):
    import capabilities as C
    s = u["scope"]
    if u.get("needs_previous"):
        return "What should that apply to? I don't have the earlier request in front of me."
    if u.get("statement"):
        return "What would you like me to do with that?"
    if u.get("both"):
        return "Compare which two? " + "; ".join(f"({i}) {o}" for i, o in enumerate(u["options"], 1)) + \
            ". Nothing runs until you say."
    if u.get("from_reply"):
        return ("What I recommended in a reply is not part of the project, so nothing can be built from it as it "
                "is. Which of those recommendations should be done? Each one becomes either a change of a recorded "
                "decision (shown with its impact and recorded only after your yes) or new features in the selection; "
                "the build plan is then updated and approved before any code is written.")
    if "improve" in u:
        if not u["improve"]:
            return ("What should be better? There is no project here yet: give the apps to start from, or say what "
                    "you want improved.")
        return "\"Improve\" could mean several things here. Which one: " + "; ".join(
            f"({i}) {o}" for i, o in enumerate(u["improve"], 1)) + "? Nothing starts until you say."
    alts = [a["capability"] for a in u["alternatives"] if a["capability"] in C.REG]
    if s.get("topic") and not alts:
        return (f"What should I do about {s['topic']}: show what is recorded, compare it across the sources, or "
                "build it?")
    opts = [C.REG[a].label for a in alts] or ["Compare the sources", "List every feature", "the whole job"]
    return "Do you mean: " + ", or ".join(opts) + "?"


def respond(mixer, text, run=False, context=None):
    """What `fm.py ask` prints: the reading, the plan and the words for the user. context: {"previous": the user's
    previous message, "presented": the step (or action) the previous reply asked approval for}."""
    import analysis
    import capabilities as C
    u = understand(text, mixer, context)
    exists = os.path.exists(os.path.join(mixer, "project.json"))
    project = _project(mixer) or {}
    out = {"workspace": mixer, "project": exists, "understood": u, "plan": None, "ask_user": None, "result": None}
    if u["intent"] == "compound":
        out["tasks"], out["plan"], out["ask_user"] = u["tasks"], u["plan"], u["ask"]
        ran = False
        if run and not u.get("question"):
            run_compound(mixer, u)
            ran = any(t["status"] == "executed" for t in u["tasks"])
            out["result"] = {"executed": [t["id"] for t in u["tasks"] if t["status"] == "executed"],
                             "failed": [t["id"] for t in u["tasks"] if t["status"] == "failed"]}
        lines = say_compound(u, ran=ran)
        for t in u["tasks"]:
            if t["status"] == "executed":
                r = t.pop("result")
                lines.append(f"{t['id']} result: " + _plain(r.get("says", "")))
                lines += ["  " + x for x in r.get("lines", [])[:20]]
        out["say"] = "\n".join(x for x in lines if x)
        return out
    lines = [f"Understood: {describe(u)}."]
    s = u["scope"]
    intent = u["intent"]
    if intent == "unclear":
        out["ask_user"] = _ask_unclear(u)
        lines = [out["ask_user"]]
    elif intent == "remark":
        lines = ["Noted; nothing changes."]
    elif intent == "decline":
        lines = ["Understood: nothing is approved, run or changed."]
        if (context or {}).get("presented"):
            out["approval"] = approval_reading(mixer, u, project, decline=True)
            a = out["approval"]
            if a.get("plan"):
                out["plan"] = a.pop("plan")
            lines.append(a["says"])
            if a.get("ask"):
                out["ask_user"] = a.pop("ask")
                lines.append(out["ask_user"])
    elif intent == "help":
        lines = ["Ask in plain words; for example:"] + [f"  - {C.REG[c].label}: \"{e}\"" for c, e in EXAMPLES.items()] + \
            ["  - The whole job: \"build the complete application\"",
             "  - A change: \"change the database from PostgreSQL to SQLite\"",
             "  - Where it stands: \"what's next?\""]
    elif intent == "approve":
        out["approval"] = approval_reading(mixer, u, project)
        a = out["approval"]
        if a.get("plan"):
            out["plan"] = a.pop("plan")
            if a.get("stage"):
                u["capability"] = C.BY_STAGE.get(a["stage"], u["capability"])
        lines.append(a["says"])
        if a.get("ask"):
            out["ask_user"] = a.pop("ask")
            lines.append(out["ask_user"])
    elif intent == "status":
        out["result"] = status_summary(mixer)
        lines += out["result"]["lines"]
        if exists:
            open_runs = [c for c in C.status(mixer)["capabilities"] if c["state"] == "running" or c["open_run"]]
            out["result"]["running"] = [c["id"] for c in open_runs]
            if s.get("running"):
                lines = [f"Understood: {describe(u)}."]
            lines.append("Running now: " + ("; ".join(f"{c['label']} ({c['id']}, {c['state']})" for c in open_runs)
                                            if open_runs else "nothing") + ".")
    elif intent == "cancel":
        lines = _respond_cancel(mixer, u, out, run, exists)
    elif intent == "new-project":
        if exists:
            out["ask_user"] = (f"This folder already has the project \"{project.get('name')}\". Where should the new "
                               "project go? (a new folder; this one stays as it is)")
            lines.append(out["ask_user"])
        else:
            u["intent"], intent = "workflow", "workflow"
    if intent == "change":
        ch = s.get("change") or {}
        if ch.get("unspecified") or not ch.get("to"):
            cur = ch.get("from") or ch.get("current")
            area = ch.get("dimension") or ch.get("what")
            if cur:
                lines.append(f"The project currently uses {cur}" + (f" for {area}" if area else "") + ".")
            out["ask_user"] = (f"What should replace {cur}?" if cur else
                               f"What would you like instead{(' for ' + area) if area else ''}?") + \
                " Nothing is changed until you say."
            lines.append(out["ask_user"])
        elif not exists:
            lines.append("There is no project yet; the change will be a requirement once it starts.")
        else:
            imp = analysis.change_impact(mixer, u["text"], ch)
            out["result"] = imp
            lines.append(imp["says"])
            if not imp["already_the_case"]:
                out["ask_user"] = (("Do you want to make this change? " if u.get("question") else "Record this change? ")
                                   + "Nothing is edited until you say yes.")
                out["plan"] = {"steps": [
                    {"action": "approve", "who": "user", "label": "Record the change",
                     "commands": [f"python3 scripts/fm.py --mixer {mixer} change --record \"{u['text']}\""],
                     "why": "only after your yes"},
                    {"action": "redo", "who": "claude", "label": analysis.LABEL[imp["target_step"]],
                     "commands": C.plan(mixer, C.BY_STAGE[imp["target_step"]], redo=True)["steps"][-1]["commands"],
                     "why": "with the change; then each later step again, with your approvals"}]}
                lines.append(out["ask_user"])
        if u.get("question") and out["plan"]:
            out["plan"]["execute"] = False
    elif intent in ("workflow", "capability"):
        if intent == "workflow":
            srcs = s.get("sources") or s.get("urls", []) + s.get("paths", [])
            new = _new_sources(mixer, srcs) if exists else srcs
            if exists and new:
                out["ask_user"] = (f"Add {', '.join(new)} to the project \"{project.get('name')}\" (what was done after "
                                   "studying the sources then goes out of date), or start a new project in another "
                                   "folder?")
                out["say"] = "\n".join(lines + [out["ask_user"]])
                return out
            p = C.workflow_plan(mixer, s)
            if not exists:
                p["steps"].insert(0, {"action": "run" if srcs else "blocked", "who": "claude" if srcs else "user",
                                      "label": "Add the sources",
                                      "commands": [f"python3 scripts/fm.py --mixer {mixer} source add {x}" for x in srcs],
                                      "why": ("creates the project with " + ", ".join(srcs)) if srcs else
                                      "which apps should be combined? (links, folders or documents)",
                                      "approvals": []})
                if not srcs:
                    out["ask_user"] = "Which apps should be combined? Give links, folders or documents."
        else:
            cap = u["capability"]
            scope = dict(s)
            if cap == "code-implementation" and not scope.get("units") and scope.get("units_from_topic"):
                scope["units"] = scope["units_from_topic"]
            if cap == "code-implementation" and scope.get("topic") and not scope.get("units") and exists and \
                    os.path.exists(os.path.join(mixer, "implementation-plan.json")):
                plan_units = (analysis._load(mixer, "implementation-plan.json") or {}).get("units", [])
                out["ask_user"] = (f"No unit of the build plan matches \"{scope['topic']}\". Units: "
                                   + "; ".join(f"{x['id']} {x.get('title')}" for x in plan_units) + ". Which one?")
            redo = bool(re.search(r"\b(redo|again|re-run|rerun|from scratch)\b", u["text"], re.I))
            new = _new_sources(mixer, (s.get("urls") or []) + (s.get("paths") or [])) \
                if cap == "source-reconnaissance" and exists else []
            p = C.plan(mixer, cap, u["mode"], scope, redo=redo or bool(new))
            if s.get("history") and exists:  # "the history of the security analysis": its recorded runs
                p = {"capability": cap, "label": C.REG[cap].label, "mode": "show", "kind": "history",
                     "steps": [{"capability": cap, "label": C.REG[cap].label, "action": "show", "who": "script",
                                "commands": [f"python3 scripts/fm.py --mixer {mixer} capability history {cap}"],
                                "approvals": [], "why": "reads the recorded runs; nothing runs again"}],
                     "reusing": [], "approvals_ahead": [], "execution": "uses-existing",
                     "execution_says": C.EXECUTION["uses-existing"], "history": True}
            own = [x for x in p["steps"] if x["capability"] == cap]
            if u["mode"] == "run" and own and own[-1]["action"] == "reuse" and not redo and exists and \
                    not p.get("history"):
                p["then_show"] = cap  # done and current: report what it found instead of redoing it
            if new:
                for st in p["steps"]:
                    if st["capability"] == cap:
                        st["commands"] = [f"python3 scripts/fm.py --mixer {mixer} source add {x}" for x in new] + \
                            st["commands"]
                        st["why"] = (f"adds {', '.join(new)} and studies the sources again; everything done after "
                                     "that goes out of date")
            if not exists and cap != "source-reconnaissance":
                out["ask_user"] = out["ask_user"] or "There is no project yet. Which apps should I start from?"
        if u.get("question"):
            p["execute"] = False
        out["plan"] = p
        if u.get("question"):
            lines.append("This is a question, so nothing runs: this is what it would take.")
        lines += _say_plan(p)
        if out["ask_user"]:
            lines.append(out["ask_user"])
        if p.get("then_show"):
            lines.append("It is not run again; with --run, what it found is shown.")
        if run:
            out["result"] = run_auto(mixer, u, p)
            if out["result"]:
                lines.append(out["result"].get("says", ""))
                lines += ["  " + x for x in out["result"].get("lines", [])[:40]]
    out["say"] = "\n".join(x for x in lines if x)
    return out


def _respond_cancel(mixer, u, out, run, exists):
    """"Cancel that", "stop the implementation": only a capability that is running is cancelled; nothing is ever
    started by these words."""
    import capabilities as C
    if not exists:
        return ["There is no project, so nothing is running; nothing was cancelled."]
    running = [c["id"] for c in C.status(mixer)["capabilities"] if c["state"] == "running" or c["open_run"]]
    cap = u["capability"]
    if cap == "?":
        out["ask_user"] = f"Which run should be cancelled? Running now: {', '.join(running) or 'nothing'}."
        return [out["ask_user"]]
    if cap is None:
        if not running:
            return ["Nothing is running, so nothing was cancelled (and nothing was started)."]
        if len(running) > 1:
            out["ask_user"] = "Several runs are open: " + ", ".join(running) + ". Which one should be cancelled?"
            return [out["ask_user"]]
        cap = running[0]
    # a part shares its step with the step's own capability: cancelling either stops that step's open run
    same_step = [c for c in running if C.REG[c].stage == C.REG[cap].stage]
    if cap not in running and not same_step:
        return [f"\"{C.REG[cap].label}\" is not running, so nothing was cancelled; it was not started either."]
    target = cap if cap in running else same_step[0]
    out["plan"] = {"capability": target, "kind": "cancel", "steps": [
        {"capability": target, "label": C.REG[target].label, "action": "cancel", "who": "claude", "approvals": [],
         "commands": [f"python3 scripts/fm.py --mixer {mixer} capability cancel {target}"],
         "why": "you asked to stop it; its step goes back to what it was before, when nothing it made changed"}]}
    lines = [f"Understood: cancel \"{C.REG[target].label}\"."]
    if run:
        out["result"] = C.cancel(mixer, target)
        lines.append(out["result"]["says"])
    else:
        lines.append("Nothing has been cancelled yet: run the command above (or ask with --run).")
    return lines


def run_auto(mixer, u, p):
    """Do the first steps that need no judgement and no approval: show, compare."""
    import analysis
    first = next((x for x in p["steps"] if x["action"] != "reuse"), None)
    if first is None and p.get("then_show"):
        same = next((x.get("file") for x in p["steps"] if x.get("file")), None)
        if same:  # the current comparison: shown as recorded, not computed again
            r = analysis._load(mixer, same) or {}
            r["lines"] = analysis.comparison_markdown(r).splitlines()[3:]
            r["says"] = f"From {same}, which is current (not computed again): " + r.get("says", "")
            return r
        return analysis.show(mixer, p["then_show"], u["scope"])
    if not first or first.get("who") != "script":
        return None
    s = u["scope"]
    if p.get("history"):
        import capabilities as C
        return C.history(mixer, first["capability"])
    if first["action"] == "analyse" and first["capability"] == "feature-comparison":
        r = analysis.compare(mixer, s.get("topic"), s.get("features"))
        r["lines"] = analysis.comparison_markdown(r).splitlines()[3:]
        return r
    if first["action"] == "show":
        return analysis.show(mixer, first["capability"], s)
    return None


def status_summary(mixer):
    import analysis
    if not os.path.exists(os.path.join(mixer, "project.json")):
        return {"lines": ["There is no project yet. Tell me which apps to combine."], "next": None}
    project = fm.load_project(mixer)
    sts = fm.statuses(mixer, project)
    words = {"done": "done", "pending": "not started", "in-progress": "in progress", "failed": "failed",
             "blocked": "waiting for an earlier step", "stale": "out of date", "waiting-approval":
             "waiting for your approval", fm.NOT_APPLICABLE: "not needed"}
    lines = [f"{project.get('name')}: {len(project.get('sources', []))} source(s)."]
    if project.get("brief"):
        lines.append(f"The job: {project['brief']}")
    for n, st, d in sts:
        lines.append(f"  - {analysis.LABEL[n]}: {words.get(st, st)}" + (f" ({analysis.plain(d)})" if d and st != "blocked" else ""))
    for c in fm.open_changes(project):
        lines.append(f"Open change {c['id']}: {c['request']}")
    try:
        import approvals
        for x in approvals.pending_requests(mixer, project):
            lines.append(f"Approval requested, waiting for your answer: {x['id']} {x['request']['operation']}")
    except ValueError:
        pass
    nxt = fm.next_command(sts)
    lines.append(f"Next: {analysis.LABEL[nxt]}." if nxt else "Every step is done.")
    return {"lines": lines, "next": nxt, "steps": [{"step": n, "status": st, "detail": d} for n, st, d in sts]}


def resume(mixer):
    """Enough to continue a project in a new conversation without repeating its instructions."""
    s = status_summary(mixer)
    if not s["next"] and not os.path.exists(os.path.join(mixer, "project.json")):
        return s
    project = fm.load_project(mixer)
    extra = [f"Mode: {project.get('mode', 'full')}; selection: {project.get('selection', 'manual')}; build folder: "
             f"{(project.get('target') or {}).get('path', 'app')}."]
    if project.get("audience"):
        extra.append(f"For: {project['audience']}")
    for src in project.get("sources", []):
        extra.append(f"Source {src['id']} {src['name']}: {src['inputs'][0]['location']} ({src.get('access')})")
    logp = os.path.join(mixer, "fm-log.jsonl")
    if os.path.exists(logp):
        with open(logp, encoding="utf-8") as f:
            tail = f.readlines()[-3:]
        for line in tail:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            extra.append(f"Last: {e.get('at')} {e.get('event')} {e.get('stage') or e.get('capability') or e.get('id') or ''}".rstrip())
    s["lines"] = s["lines"][:2] + extra + s["lines"][2:]
    return s


# ---------------------------------------------------------------------------------------------
# Improvement 03: compound requests. A message (with the messages before it, when Claude passes them as
# --previous) is split into tasks. Each task is read with _read() and, when a capability covers it, planned with
# capabilities.plan(): there is no second router or planner. What no capability covers (competitor research, a
# roadmap, a recommendation...) is kept as a "conversation" task that Claude answers in its reply; Feature Mixer
# runs nothing for it and never reports it as done. Nothing here approves, records or grants anything.
# ---------------------------------------------------------------------------------------------

_V = (r"analy[sz]e|identify|create|compare|research|find|list|extract|build|implement|design|plan|prepare|suggest|"
      r"recommend|write|run|test|check|show|review|estimate|select|keep|drop|exclude|resolve|settle|audit|verify|"
      r"generate|draft|summari[sz]e|explain|scan|fix|improve|propose|evaluate|assess|rank|group|classify|choose|"
      r"pick|outline|produce|give|tell|investigate|examine|merge|combine|switch|change|redo|rerun|calculate|describe|"
      r"map|look\s+at|work\s+out|figure\s+out|come\s+up\s+with|modify|edit|refactor|rewrite|update")
SPLIT = re.compile(r"\s*(?:;|,?\s*\b(?:and\s+)?then\b|,?\s*\bafter that\b|,?\s*\bfinally\b|"
                   r",?\s*\band\s+(?=(?:also\s+|then\s+)?(?:" + _V + r")\b)|,\s*(?=(?:also\s+)?(?:" + _V + r")\b)|"
                   r"(?<=[.!?])\s+(?=[A-Z]))\s*", re.I)
BUT = re.compile(r"\s*,?\s*\bbut\b\s*", re.I)
THEN = re.compile(r"^(?:;|,?\s*(?:and\s+)?then|,?\s*after that|,?\s*finally)", re.I)
BASED_ON = re.compile(r"\b(?:based on|using|from|with|given|out of|according to)\s+(?:those|that|these|them|it|this|"
                      r"the (?:results?|analysis|findings|weaknesses|comparison|research|gaps))\b", re.I)
WRITES_EXCLUDED = re.compile(r"\b(?:modify|modifying|change|changing|touch|touching|edit|editing|alter|altering|"
                             r"delete|deleting|overwrite|overwriting|write|writing)\b(?:\s+\w+){0,3}?\s+(?:files?|code|"
                             r"anything|repo\w*|codebase|project)\b|\bread[- ]only\b|\bany (?:changes|modifications|"
                             r"edits)\b|\bmake (?:any )?changes\b", re.I)
NEG_HEAD = re.compile(r"^\s*(?:and\s+|please\s+|but\s+)?(?:don'?t|do not|never|no need to|without|not yet|avoid|"
                      r"let'?s not|(?:i|we)\s+(?:don'?t|do not)\s+want\s+(?:you\s+)?to|not)\s+", re.I)
# tasks Feature Mixer has no capability for: (kind, words, objective, the kinds of earlier task they build on)
CONVERSATION = [
    ("idea", r"\b(?:startup|business|product|app)\s+idea\b|\bmy idea\b", "Analyse the idea", []),
    ("research", r"\bcompetitors?\b|\bcompetition\b|\bthe market\b|\bmarket research\b",
     "Research the competitors", ["idea"]),
    ("business", r"\bbusiness model\b|\bmonetiz\w*\b|\brevenue model\b|\bpricing strategy\b|\bgo-to-market\b|"
     r"\bmarket fit\b", "Analyse the business model", ["idea", "research"]),
    ("weaknesses", r"\bweakness\w*\b|\bshortcomings?\b|\bpain points?\b|\bflaws?\b",
     "Identify the weaknesses", ["analysis"]),
    ("missing", r"\bmissing features?\b|\bfeature gaps?\b|\bwhat (?:we are|we're|is|it is|they are|it's) missing\b", "Identify the missing features",
     ["analysis", "research", "comparison"]),
    ("improvements", r"\bimprovements?\b|\bsuggest\w*\b|\bwhat to improve\b", "Suggest improvements",
     ["weaknesses", "missing", "analysis"]),
    ("recommendation", r"\brecommend\w*\b|\bwhich (?:one )?is better\b|\bthe better one\b|\bpick the best\b",
     "Recommend one", ["comparison", "analysis"]),
    ("roadmap", r"\broadmap\b|\bmilestones?\b|\brelease plan\b|\bdevelopment plan\b", "Prepare a development roadmap",
     ["analysis", "research", "weaknesses", "missing", "improvements", "comparison"]),
    ("estimate", r"\bcosts?\b|\bbudget\b|\bestimat\w*\b|\beffort\b|\bhow long\b", "Estimate cost and effort",
     ["roadmap", "improvements", "plan"]),
]
KIND_OF_CAP = {"source-reconnaissance": "analysis", "feature-extraction": "analysis",
               "feature-comparison": "comparison", "security-analysis": "weaknesses",
               "implementation-planning": "plan"}
ADDITIVE = re.compile(r"^\s*(?:(?:ok|okay|great|good|and|then|oh)[,.!]?\s+)*(?:also|additionally|plus|and also|"
                      r"in addition|on top of that|add|include)\b|\b(?:as well|too)\s*[.!?]*$", re.I)
REMOVE = re.compile(r"^\s*(?:(?:actually|ok|okay|on second thought|hmm)[,.]?\s+)*(?:drop|skip|remove|"
                    r"forget(?: about)?|leave out|never ?mind|no need for|scrap|cancel|don'?t (?:bother with|need|do))\s+"
                    r"(?:the\s+|that\s+|my\s+|about\s+the\s+)?(?P<obj>.+?)\s*[.!?]*$", re.I)
MODIFY = re.compile(r"^\s*(?:(?:actually|ok|okay)[,.]?\s+)*(?:make|change|limit|restrict|focus|narrow)\s+"
                    r"(?:the\s+)?(?P<obj>[\w' -]+?)\s+(?:to|so (?:that )?it covers|about|on|only (?:to|for|on))\s+"
                    r"(?:only\s+)?(?:the\s+)?(?P<rest>.+?)\s*[.!?]*$", re.I)
IMPROVE = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:improve|enhance|optimi[sz]e|polish|upgrade|"
                     r"make (?:it|this|the (?:app|project|code)) better)(?:\s+(?:this|the|our|my|it))?"
                     r"(?:\s+(?:project|app|application|code|codebase|thing|one))?\s*[.!?]*$", re.I)
WRITING_ACTIONS = ("run", "redo", "continue", "reopen", "build-units")
TASK_STATES = ("done", "executed", "ready", "waiting", "needs-approval", "needs-input", "needs-clarification",
               "blocked", "failed",
               "excluded", "removed", "duplicate", "conflict", "earlier")
_GONE = ("removed", "duplicate")
_STOPPED = ("failed", "blocked", "excluded", "removed", "conflict", "needs-input", "needs-clarification")


def split_tasks(text):
    """[(part, separator before it)]: the parts of a message that may be separate tasks. Splits before an action
    verb ("compare the auth, show the conflicts and plan the build"), at "then", ";", sentences and "but"; never
    inside a list of objects ("compare the login and sign-up")."""
    out, pos, sep = [], 0, ""
    for m in list(SPLIT.finditer(text)) + [None]:
        chunk = text[pos:m.start()] if m else text[pos:]
        for i, part in enumerate(BUT.split(chunk)):
            part = part.strip(" ,.;:!")
            if part:
                out.append((part, sep if i == 0 else "but"))
        if m:
            sep, pos = (m.group(0).strip() or ","), m.end()
    return out


def _exclusion(clause, mixer, origin):
    """What a negated part rules out: any write ("do not modify any files"), or one capability ("don't build")."""
    core = NEG_HEAD.sub("", clause, count=1).strip()
    r = _read(core, mixer) if core else None
    cap = r["capability"] if r and r["intent"] == "capability" and r["mode"] == "run" else None
    return {"text": clause, "writes": bool(WRITES_EXCLUDED.search(clause)), "capability": cap, "origin": origin}


def _conversation_kind(clause):
    low = re.split(r"\b(?:based on|using|given|according to|from what)\b", clause.lower())[0]
    if re.search(r"\bsecurity\b|\bvulnerab\w*\b", low):
        return None  # security weaknesses are what the security capability finds
    for kind, pat, label, needs in CONVERSATION:
        if re.search(pat, low):
            return kind, label, list(needs)
    return None


def _task(clause, sep, mixer, presented, origin, sources):
    """One part -> a task, an exclusion, or a fragment (words that belong to the task before it)."""
    clause = ALSO.sub("", clause).strip() or clause
    if NEGATOR.search(clause) and not DISLIKE.search(clause):
        return {"exclusion": _exclusion(clause, mixer, origin)}
    base = {"text": clause, "sep": sep, "origin": origin, "hint": None, "depends_on": [], "approvals": [],
            "inputs": [], "subject": None}
    if IMPROVE.match(clause):
        return dict(base, kind="conversation", capability=None, mode=None, objective="Improve the project",
                    topic_kind="improve", needs=[], writes=False, outputs=[], scope={},
                    clarify="which improvement: " + "; ".join(improve_options(mixer) or ["say what should be better"]))
    conv = _conversation_kind(clause)
    objective = None
    if conv and conv[0] == "missing" and sources >= 2:
        conv = None  # with two or more sources, the missing features are what the comparison finds
        clause, objective = "compare the features", "Identify the missing features (compare the sources)"
    if conv:
        kind, label, needs = conv
        subj = subject_of(clause)
        if subj and not _subject_words(_KIND_RE[kind].sub(" ", subj)):
            subj = None  # "the pricing of my competitors": the competitors are the kind, not a subject
        t = dict(base, kind="conversation", capability=None, mode=None, topic_kind=kind, subject=subj,
                 objective=label + (f" for {subj}" if subj else ""), needs=needs, writes=False,
                 outputs=[f"the answer{' about ' + subj if subj else ''}, in the reply"],
                 scope=_scope_from(clause, mixer))
        if kind == "idea" and len(_content_words(clause)) < 6:
            t["missing_input"] = "a description of the idea (a few sentences or a document)"
        return t
    r = _read(clause, mixer, presented=presented)
    if r["intent"] in ("approve", "decline", "cancel"):
        return {"approval_words": r}  # a yes, a no or a cancel is never one task among others
    if r["intent"] in ("remark", "status", "help", "new-project", "workflow"):
        return {"aside": r}
    alts = [a["capability"] for a in r.get("alternatives") or []]
    if r["intent"] == "unclear" and len(alts) == 1 and re.match(r"^\s*(?:" + _V + r")\b", clause, re.I):
        r = dict(r, intent="capability", capability=alts[0], mode="run")  # "design the combined app"
    if r["intent"] == "unclear" and WRITE_VERB.search(clause):  # "modify the source code": never a read-only answer
        return dict(base, kind="conversation", capability=None, mode=None, objective=clause[:1].upper() + clause[1:],
                    topic_kind="modify", needs=[], writes=True, outputs=[], scope=r["scope"],
                    clarify="what should change: a decision (for example the database, then the steps after it are "
                            "redone), or units of the approved build plan to build or fix; each needs its own approval")
    if r["intent"] == "unclear":
        if re.match(r"^\s*(?:also\s+|please\s+)?(?:" + _V + r")\b", clause, re.I) and len(_content_words(clause)) > 1:
            return dict(base, kind="conversation", capability=None, mode=None, objective=clause[:1].upper() +
                        clause[1:], topic_kind="other", needs=[], writes=False, outputs=["the answer, in the reply"],
                        scope=r["scope"], subject=subject_of(clause))
        return {"fragment": clause}
    if r["intent"] == "change":
        d = describe(r)
        return dict(base, kind="change", capability=None, mode="run", objective=d[:1].upper() + d[1:],
                    topic_kind="change", needs=[], scope=r["scope"], writes=True,
                    outputs=["a recorded change request, after your yes"])
    import capabilities as C
    cap = C.REG[r["capability"]]
    writes = r["mode"] == "run" and cap.kind in ("step", "part")
    return dict(base, kind="capability", capability=cap.id, mode=r["mode"], question=bool(r.get("question")),
                objective=objective or _objective(r),
                topic_kind=KIND_OF_CAP.get(cap.id), needs=[], scope=r["scope"], writes=writes,
                outputs=(["shown in the reply"] if r["mode"] == "show" else
                         [C.ARTIFACTS[a].label for a in cap.produces]))


def _objective(r):
    d = describe(r)
    return d[:1].upper() + d[1:]


ALSO = re.compile(r"^\s*(?:and\s+)?(?:also|additionally|plus|in addition|on top of that)\b[,:]?\s*|"
                  r"\s*,?\s*\b(?:as well|too)\s*[.!?]*$", re.I)


# Deduplication (3.6.1). Two tasks are one only when they ask for the same work: the same kind, capability and mode,
# the same subject and the same details, and the same scope (sources, units, features, conflicts, technologies,
# topic). A shared category ("research", "estimate") is never enough. When they agree on all of that except a detail
# one of them adds ("estimate the cost" / "estimate the development cost"), both are kept and the user is asked.
SUBJECT = re.compile(r"\b(?:for|of|about|on|behind|regarding|in)\s+(?P<s>(?:(?:my|our|the|their|this|that|its|a|an)\s+)?"
                     r"[\w'.+-]+(?:\s+(?!(?:using|based|with|from|so|which|before|after|by|to|and|or|but)\b)"
                     r"[\w'.+-]+){0,4})", re.I)
GENERIC = set("app apps application applications project projects product products code codebase source sources "
              "system tool platform software site website repo repository it its this that them they one".split())
LIGHT = set("main top key biggest major primary leading closest direct important relevant likely".split())
REPEAT = re.compile(r"\b(?:again|once more|one more time|re-?run|re-?do|repeat|refresh|re-?check|re-?analy[sz]e|"
                    r"latest (?:data|results?|version)|fresh(?:ly)?|up to date|up-to-date|from scratch|outdated|stale)\b",
                    re.I)
REFRESH = re.compile(r"\b(?:refresh|latest|fresh(?:ly)?|up to date|up-to-date|outdated|stale|re-?run|re-?do|"
                     r"from scratch)\b", re.I)
SAME_REF = re.compile(r"\b(?:the same|that|it|this|those|these|them|everything|all of (?:it|them))\b", re.I)
EXTEND = re.compile(r"^\s*(?:(?:ok|okay|and|also|please|now)[,]?\s+)*(?:add|include|put|incorporate|work)\s+"
                    r"(?P<what>.+?)\s+(?:to|in|into)\s+(?:that|the|this|my|our)\s+(?P<obj>[\w' -]+?)\s*[.!?]*$", re.I)
_KIND_RE = {k: re.compile(pat, re.I) for k, pat, _, _ in CONVERSATION}
WRITE_VERB = re.compile(r"\b(?:modify|modifying|edit|editing|refactor\w*|rewrite|rewriting|update|updating|change|"
                        r"changing|fix|fixing|delete|deleting|remove|removing|implement\w*|build|building|deploy\w*|"
                        r"apply|applying|install\w*|migrat\w*|patch\w*|write to)\b", re.I)


def subject_of(clause):
    """The thing a conversation task is about, as the user named it ("my fitness application", "Product A"), or None
    for the project itself ("my application", "it")."""
    m = SUBJECT.search(re.split(r"\b(?:based on|using|given|according to)\b", clause, flags=re.I)[0])
    if not m:
        return None
    words = _subject_words(m.group("s"))
    return m.group("s").strip(" .,;") if words else None


def _subject_words(phrase):
    w = re.findall(r"[a-z0-9][a-z0-9.+-]*", re.sub(r"^\s*(?:my|our|the|their|this|that|its|a|an)\s+", "",
                                                   phrase or "", flags=re.I).lower())
    return {x for x in w if x not in GENERIC and x not in ("my", "our", "the", "their", "this", "that", "its")}


def _detail_words(t):
    """What a task asks for beyond its kind, as {stem: word}: its words (subject included) without verbs, the words
    that set its kind, generic nouns ("app", "project"), pronouns and ranking words ("main", "top")."""
    text = t["text"]
    if t["kind"] == "conversation" and t["topic_kind"] in _KIND_RE:
        text = _KIND_RE[t["topic_kind"]].sub(" ", text)
    text = re.sub(r"\b(?:" + _V + r")\w*", " ", text, flags=re.I)
    text = REPEAT.sub(" ", text)
    drop = {w[:6] for w in GENERIC | LIGHT}
    words = {w[:6]: w for w in _content_words(text) if w[:6] not in drop}
    words.update({w[:6]: w for w in _subject_words(t.get("subject") or "")})  # "Product A": the "a" counts
    return words


def _signature(t):
    """What must be equal for two capability tasks to be the same work: the scope that decides what runs, on
    what, and under which approvals."""
    s = t["scope"]
    return (t["capability"], t["mode"], bool(t.get("question")), t["writes"], (s.get("topic") or None),
            s.get("dimension"), tuple(sorted(s.get("source_apps") or [])), tuple(sorted(s.get("units") or [])),
            tuple(sorted(s.get("features") or [])), tuple(sorted(s.get("conflicts") or [])),
            tuple(sorted(s.get("decisions") or [])), tuple(sorted(map(str, s.get("tech") or []))),
            tuple(sorted(s.get("paths") or [])), tuple(sorted(s.get("urls") or [])))


def compare_tasks(a, b):
    """("same" | "similar" | "different", why). "same" merges the second into the first; "similar" keeps both and
    asks; anything else keeps both."""
    if a["kind"] != b["kind"]:
        return "different", "different kinds of work"
    if a["kind"] == "change":
        ca, cb = a["scope"].get("change") or {}, b["scope"].get("change") or {}
        if (ca.get("dimension"), ca.get("to")) == (cb.get("dimension"), cb.get("to")):
            return "same", "the same change"
        return "different", "different changes"
    if a["kind"] == "capability":
        if a["capability"] != b["capability"]:
            return "different", "different capabilities"
        if (a["mode"], bool(a.get("question")), a["writes"]) != (b["mode"], bool(b.get("question")), b["writes"]):
            return "different", "one reads, the other changes the project (separate approvals)"
        sa, sb = _signature(a), _signature(b)
        if sa == sb:
            wa, wb = set(a["scope"].get("terms") or []), set(b["scope"].get("terms") or [])
            if wa != wb:  # "their sessions" / "their authentication": the router reads both as one topic
                return "same", f"both read as the same scope (about {sa[4] or 'everything'}); it runs once"
            return "same", "the same capability on the same scope"
        if sa[4] != sb[4] and sa[5] and sa[5] == sb[5] and sa[6:] == sb[6:]:
            return "similar", f"both about {sa[5]}, in different words (\"{a['text']}\", \"{b['text']}\")"
        return "different", "the same capability on a different scope"
    # conversation tasks
    if a["topic_kind"] != b["topic_kind"]:
        return "different", "different objectives"
    sa, sb = _subject_words(a.get("subject") or ""), _subject_words(b.get("subject") or "")
    if sa and sb and {w[:6] for w in sa} != {w[:6] for w in sb}:
        return "different", f"different subjects ({a['subject']}; {b['subject']})"
    da, db = _detail_words(a), _detail_words(b)  # subject and details, as the user worded them
    if set(da) == set(db):
        return "same", "the same objective on the same subject"
    if da and db and not set(da) & set(db):
        return "different", "different details asked for (" + ", ".join(sorted(da.values())) + "; " + \
            ", ".join(sorted(db.values())) + ")"
    extra = sorted({**da, **db}[k] for k in set(da) ^ set(db))
    return "similar", "the same objective; only one of them says " + ", ".join(f"\"{w}\"" for w in extra)


def _same(a, b):
    """Two tasks that ask for the same work in different words."""
    return compare_tasks(a, b)[0] == "same"


def _names_task(obj, t, field="objective"):
    """Does a follow-up's object ("the roadmap", "competitor research") name this task, by its objective (or, with
    field="text", by the words it came from)?"""
    words = {w[:5] for w in re.findall(r"[a-z]{4,}", obj.lower())} - {"there", "those", "these", "which"}
    mine = {w[:5] for w in re.findall(r"[a-z]{4,}", t[field].lower())} - {"show", "ident", "resul", "sourc"}
    return bool(words & mine or (t.get("topic_kind") and t["topic_kind"][:5] in words))


def _named(obj, live):
    """The tasks a follow-up names: by objective first, by their words only when no objective matches."""
    return [t for t in live if _names_task(obj, t)] or [t for t in live if _names_task(obj, t, "text")]


def build_tasks(messages, mixer, presented=None):
    """(tasks, exclusions, asides) for a conversation, oldest message first. A follow-up adds tasks ("also ..."),
    removes one ("drop the roadmap"), narrows one ("make the comparison about payments only") or replaces one ("no, I
    meant ..."); any other message starts a new request."""
    project = _project(mixer) or {}
    sources = len(project.get("sources", []))
    tasks, excl, asides = [], [], []
    for mi, msg in enumerate(messages):
        live = [t for t in tasks if t["hint"] not in _GONE]
        rm = REMOVE.match(msg) if live else None
        hit = _which(rm.group("obj"), live) if rm else []
        if hit == "ambiguous":
            tasks.append(_which_one(rm.group("obj"), live, mi, len(tasks) + 1, "remove"))
            continue
        if hit:
            for t in hit:
                t.update(hint="removed", why=f"removed by your later message \"{msg}\"")
            continue
        ext = EXTEND.match(msg) if live else None
        target = _which(ext.group("obj"), live) if ext else []
        if target and target != "ambiguous":  # "add estimated costs to that roadmap": the roadmap task grows
            t = target[-1]
            what = ext.group("what").strip()
            t.setdefault("extras", []).append(what)
            t.update(modified_by=msg, origin=mi, text=t["text"] + f" (with {what})",
                     objective=t["objective"] + f", with {what}")
            continue
        if live and REPEAT.search(msg) and not ADDITIVE.search(msg):  # "run the same analysis again"
            words = REPEAT.sub(" ", msg)
            named = _which(words, live)
            every = re.search(r"\b(?:all|everything|both)\b", msg, re.I)
            if named == "ambiguous" or (not named and SAME_REF.search(msg) and len(live) > 1 and not every):
                tasks.append(_which_one(words, live, mi, len(tasks) + 1, "run again"))
                continue
            if named or SAME_REF.search(msg):
                for t in (named or live):
                    t.update(repeat=True, modified_by=msg, origin=mi,
                             refresh=bool(REFRESH.search(msg)), why_repeat=f"you asked for it again: \"{msg}\"")
                continue
        mod = MODIFY.match(msg) if live else None
        cor = (NOT_X_BUT_Y.match(msg) or CORRECTION.match(msg)) if live else None
        if mod or cor:
            obj = (mod.group("obj") if mod else (cor.groupdict().get("x") or "")) or ""
            rest = mod.group("rest") if mod else (cor.group("y") if cor.re is NOT_X_BUT_Y else msg[cor.end():])
            target = (_which(obj, live) if obj else []) or ([live[-1]] if cor else [])
            if target == "ambiguous":
                tasks.append(_which_one(obj, live, mi, len(tasks) + 1, "change"))
                continue
            if target and rest.strip():
                old = target[-1]
                if old.get("mode") == "show" and not re.match(r"^\s*(?:" + _V + r")\b", rest, re.I):
                    rest = "show " + rest  # "not the conflicts, the security findings": still something to show
                new = _task(rest, "", mixer, presented, mi, sources)
                if new.get("kind") and (new["kind"] != old["kind"] or new.get("capability") != old.get("capability")
                                        or new.get("mode") != old.get("mode")
                                        or new.get("topic_kind") != old.get("topic_kind")):
                    old.update(hint="removed", why=f"replaced by your correction \"{msg}\"")
                    new.update(replaces=old["id"], id=f"T{len(tasks) + 1}")
                    tasks.append(new)
                else:  # the same task, narrowed or redirected: its scope changes
                    for k, v in _scope_from(rest, mixer).items():
                        if k != "matches":
                            old["scope"][k] = v
                    old.update(modified_by=msg, origin=mi)
                    if old["kind"] == "capability":
                        old["objective"] = _objective({"intent": "capability", "capability": old["capability"],
                                                       "mode": old["mode"], "scope": old["scope"]})
                continue
        if live and not ADDITIVE.search(msg):
            tasks, excl = [], []  # a new request: the earlier one is not carried into it
        last = None
        for part, sep in split_tasks(msg):
            t = _task(part, sep, mixer, presented, mi, sources)
            if "exclusion" in t:
                excl.append(t["exclusion"])
                continue
            if "fragment" in t:
                if last is not None:
                    last["text"] += f", {part}"
                continue
            if "aside" in t or "approval_words" in t:
                asides.append(t)
                continue
            if last is not None and last["origin"] == mi and t["kind"] == "capability" and \
                    last.get("capability") == t["capability"] == "feature-selection":
                last["text"] += f" and {part}"  # one selection, several picks: one task
                last["scope"] = _scope_from(last["text"], mixer)
                continue
            t["id"] = f"T{len(tasks) + 1}"
            verdicts = [(o, compare_tasks(o, t)) for o in tasks if o["hint"] not in _GONE]
            dup = next(((o, why) for o, (v, why) in verdicts if v == "same"), None)
            if dup and dup[0]["origin"] < mi and REPEAT.search(part):  # asked again on purpose: run it again
                dup[0].update(repeat=True, modified_by=msg, origin=mi, refresh=bool(REFRESH.search(part)),
                              why_repeat=f"you asked for it again: \"{part}\"")
                continue
            if dup:
                t.update(hint="duplicate", duplicate_of=dup[0]["id"],
                         why=f"the same as {dup[0]['id']}: {dup[1]}" + (" (asked again)" if dup[0]["origin"] < mi
                                                                        else ""))
            else:
                like = next(((o, why) for o, (v, why) in verdicts if v == "similar"), None)
                if like:  # not sure: both are kept, and the user is asked
                    t.update(similar_to=like[0]["id"], similar_why=like[1])
            if last is not None and (THEN.match(sep) or BASED_ON.search(part)):
                t["after"] = last["id"]
            tasks.append(t)
            last = t
        if not project:  # no apps yet: "a feature comparison" next to an idea or competitors compares those
            conv = {t["topic_kind"] for t in tasks if t["origin"] == mi and t["kind"] == "conversation"}
            for t in tasks:
                if t["origin"] == mi and t.get("capability") == "feature-comparison" and conv & {"idea", "research"}:
                    t.update(kind="conversation", capability=None, mode=None, writes=False,
                             objective="Compare the features with the competitors", topic_kind="comparison",
                             needs=["idea", "research"], outputs=["the answer, in the reply"])
    return tasks, excl, asides


def _which(obj, live):
    """The tasks a follow-up names, or "ambiguous" when it names several tasks of one kind that differ in subject or
    scope ("drop the research" with two research tasks) and does not say "both" or "all"."""
    hits = _named(obj, live)
    if len(hits) < 2:
        return hits
    common = set.intersection(*[set(re.findall(r"[a-z0-9]+", t["objective"].lower())) for t in hits])
    key = _subject_words(obj) - common
    narrowed = [t for t in hits if key & (_subject_words(t.get("subject") or "") | _scope_words(t))]
    if narrowed:
        hits = narrowed
    if len(hits) > 1 and not re.search(r"\b(?:both|all|every|each|everything)\b", obj, re.I) and \
            any(compare_tasks(a, b)[0] != "same" for a in hits for b in hits if a is not b):
        return "ambiguous"
    return hits


def _scope_words(t):
    sc = t.get("scope") or {}
    return {w.lower() for w in re.findall(r"[\w.+-]+", " ".join([sc.get("topic") or ""] + list(sc.get("units") or [])))}


def _which_one(obj, live, origin, n, verb):
    """A task that asks which earlier task a follow-up means; nothing is removed, changed or run on a guess."""
    names = "; ".join(f"{t['id']} ({t['objective']})" for t in live)
    return {"id": f"T{n}", "text": obj, "sep": "", "origin": origin, "hint": None, "depends_on": [], "approvals": [],
            "inputs": [], "subject": None, "kind": "conversation", "capability": None, "mode": None,
            "objective": f"Find out which task to {verb}", "topic_kind": "which", "needs": [], "writes": False,
            "outputs": [], "scope": {}, "clarify": f"which one to {verb}: {names}, or all of them"}


def _keep_and_drop(t):
    """Feature ids a selection task both keeps and drops."""
    if t.get("capability") != "feature-selection":
        return []
    ids = r"\b[A-Z]{1,2}-F\d{2,}\b"
    keep = set(re.findall(ids, " ".join(re.findall(r"\b(?:keep|include|take|want|select|pick)\b[^.;]*?(?=\b(?:drop|"
                                                   r"exclude|remove|skip|leave)\b|$)", t["text"], re.I))))
    drop = set(re.findall(ids, " ".join(re.findall(r"\b(?:drop|exclude|remove|skip|leave out)\b[^.;]*?(?=\b(?:keep|"
                                                   r"include|take|select|pick)\b|$)", t["text"], re.I))))
    return sorted(keep & drop)


def _ancestors(cap_id):
    import capabilities as C
    acc, stack = set(), [cap_id]
    while stack:
        for p in C.REG[stack.pop()].depends_on:
            if p not in acc:
                acc.add(p)
                stack.append(p)
    return acc


def _link(tasks, with_removed=False):
    """depends_on: the registry's hard dependencies between capability tasks that produce something, what a
    conversation task builds on, a change before the writing tasks after it, and explicit references ("then",
    "based on those")."""
    live = [t for t in tasks if t["hint"] not in _GONE or (with_removed and t["hint"] == "removed")]
    for i, t in enumerate(tasks):
        deps = []
        earlier = [o for o in live if o is not t and tasks.index(o) < i]
        if t["kind"] == "capability":
            anc = _ancestors(t["capability"])
            deps += [o["id"] for o in live if o is not t and o["kind"] == "capability" and o["capability"] in anc
                     and o["writes"]]
            if t["writes"]:
                deps += [o["id"] for o in earlier if o["kind"] == "change"]
        if t["kind"] == "conversation":  # what it builds on, about the same subject (or the project as a whole)
            deps += [o["id"] for o in earlier if o.get("topic_kind") in t["needs"] and not _apart(t, o)]
        if t.get("after") and t["after"] != t["id"]:  # "then ...": after the task before it, unless that one is
            prev = next(o for o in tasks if o["id"] == t["after"])  # about another subject: then the nearest one
            if _apart(t, prev):  # about the same subject ("research X, research Y, then a roadmap for X": after X)
                prev = next((o for o in reversed(earlier) if not _apart(t, o)), None)
            if prev is not None:
                deps.append(prev["id"])
        if t.get("hint") == "duplicate":
            deps = []
        t["depends_on"] = sorted(set(deps), key=lambda x: int(x[1:]))


def _apart(a, b):
    """Both tasks name a subject, and not the same one ("my fitness app", "my finance app")."""
    sa, sb = _subject_words(a.get("subject") or ""), _subject_words(b.get("subject") or "")
    return bool(sa and sb and not sa & sb)


def _share_units(tasks, plans):
    """"Build IU001 and build IU002" when IU002 needs IU001: the second task's plan also lists IU001. It then
    depends on the first task, and builds only its own units: no unit is planned twice."""
    def units_step(t):
        return next((x for x in plans.get(t["id"], {}).get("steps", []) if x["action"] == "build-units"), None)
    builders = [t for t in tasks if t["hint"] not in _GONE and t.get("capability") == "code-implementation"
                and units_step(t)]
    for t in builders:
        st = units_step(t)
        for o in builders:
            if o is t or t["id"] in o["depends_on"]:
                continue
            theirs = set(units_step(o)["units"])
            mine = st["units"]
            if theirs and theirs < set(mine) and not set(t["scope"].get("units") or []) & theirs:
                rest = [u for u in mine if u not in theirs]
                new = dict(st, units=rest, why=f"builds only {', '.join(rest)} ({', '.join(sorted(theirs))}: "
                                               f"{o['id']} builds it first)",
                           commands=[c.replace(",".join(mine), ",".join(rest)) for c in st["commands"]])
                plans[t["id"]]["steps"] = [new if x is st else x for x in plans[t["id"]]["steps"]]
                t["depends_on"] = sorted(set(t["depends_on"]) | {o["id"]}, key=lambda x: int(x[1:]))
                st = new


def _levels(tasks):
    by, memo = {t["id"]: t for t in tasks}, {}

    def lvl(tid, seen):
        if tid not in memo:
            memo[tid] = 1 + max([lvl(d, seen | {tid}) for d in by[tid]["depends_on"] if d in by and d not in seen]
                                + [-1])
        return memo[tid]
    return {t["id"]: lvl(t["id"], set()) for t in tasks}


def improve_options(mixer):
    """Materially different readings of "improve this project", from what the workspace holds (never assumed)."""
    import analysis
    project = _project(mixer)
    if not project:
        return []
    opts = []
    try:
        for n, st, _ in fm.statuses(mixer, project):
            if st == "failed":
                opts.append(f"fix what failed in \"{analysis.LABEL[n]}\"")
        stale = [analysis.LABEL[n] for n, st, _ in fm.statuses(mixer, project) if st == "stale"]
        if stale:
            opts.append("bring the out-of-date steps up to date (" + ", ".join(stale[:3]) + ")")
        if os.path.exists(os.path.join(mixer, "compatibility-analysis.json")):
            n = analysis.conflicts_view(mixer, "unresolved")["counts"].get("unresolved", 0)
            if n:
                opts.append(f"settle the {n} unresolved conflict(s)")
        todo = [u for u, ps in fm.unit_progress(mixer)["units"].items() if not ps]
        if todo:
            opts.append(f"build the unit(s) not built yet ({', '.join(todo[:4])})")
        au = analysis._load(mixer, "build", "app-security-audit.json") or {}
        bad = [f for f in au.get("findings", []) if f.get("severity") in ("critical", "high")]
        if bad:
            opts.append(f"fix the {len(bad)} critical or high security finding(s) in the built app")
    except (OSError, ValueError, KeyError, TypeError, fm.Refused):
        pass
    return opts + ["add or change features (a new selection)", "change a technology choice (for example the database)"]


def _own_status(t, mixer, excl, exists):
    """(status, why, plan) for one task before its dependencies are considered: from capabilities.plan()."""
    import capabilities as C
    if t["hint"] in _GONE:
        return t["hint"], t["why"], None
    if t["kind"] == "capability":
        for e in excl:
            if e["capability"] == t["capability"]:
                return (("excluded", f"you said \"{e['text']}\"", None) if e["origin"] > t["origin"] else
                        ("conflict", f"asked for, and you also said \"{e['text']}\"", None))
    if t.get("clarify"):
        return "needs-clarification", f"needs an answer: {t['clarify']}", None
    if t.get("missing_input"):
        return "needs-input", f"needs {t['missing_input']}", None
    if t.get("repeat") and t["kind"] == "conversation":
        return "ready", "answered afresh, with the latest information; the earlier answer is not reused", None
    if t.get("affected") and t["kind"] == "conversation":
        return "ready", "updated: what it was built on changed in your last message, so it is answered again", None
    if t["kind"] == "conversation":
        if t["origin_earlier"]:
            return "earlier", "asked in an earlier message; not repeated here", None
        return "ready", "Claude answers it in the reply from what is known" + (
            " (needs web research)" if t["topic_kind"] == "research" else "") + "; nothing runs or is written", None
    nowrite = [e for e in excl if e["writes"]]
    if t["kind"] == "change":
        if nowrite:
            return "conflict", f"a change edits the project, and you said \"{nowrite[0]['text']}\"", None
        return "needs-approval", "a change is recorded only after your yes to it", None
    if not exists and t["capability"] != "source-reconnaissance":
        return "needs-input", "needs the apps to work on (there is no project yet)", None
    scope = dict(t["scope"])
    if t["capability"] == "code-implementation" and not scope.get("units") and scope.get("units_from_topic"):
        scope["units"] = scope["units_from_topic"]
    cap = C.REG[t["capability"]]
    if t.get("repeat") and t.get("refresh") and t["mode"] == "show" and cap.kind in ("step", "part"):
        # refreshing recorded results is redoing the step that records them, with that step's approvals
        cap = C.REG[C.BY_STAGE[cap.stage]]
        t.update(mode="run", writes=True, refresh_via=cap.id, objective=f"Refresh: {cap.label[:1].lower()}"
                 f"{cap.label[1:]} (redone with the latest inputs)")
    redo = t["mode"] == "run" and cap.kind in ("step", "part", "analysis") and (
        bool(t.get("repeat")) or bool(re.search(r"\b(?:redo|again|re-?run|from scratch)\b", t["text"], re.I)))
    p = C.plan(mixer, cap.id, t["mode"] or "run", scope, redo=redo)
    own = [s for s in p["steps"] if s["capability"] == cap.id]
    main = own[-1] if own else None
    todo = [s for s in p["steps"] if s["action"] != "reuse"]
    if main is None:
        return "blocked", "nothing to do for it", p
    if t["origin_earlier"] and (main["action"] in ("show", "analyse") or
                                (main["action"] == "reuse" and cap.kind == "analysis")):
        return "earlier", "asked in an earlier message; not run again (say \"redo\" to repeat it)", p
    if main["action"] == "reuse":
        return "done", "already done and current; reused, not redone", p
    if main["action"] == "nothing-yet":
        return "blocked", _plain(main["why"]), p
    failed = next((s for s in todo if s is not main and s.get("status") == "failed"), None)
    if failed:
        return "blocked", f"needs \"{failed['label']}\", which failed", p
    if main.get("status") == "failed":
        return "failed", f"\"{main['label']}\" failed; it has to be fixed first", p
    if t["capability"] == "feature-comparison" and len((_project(mixer) or {}).get("sources", [])) < 2:
        return "needs-input", "needs a second app to compare with", p
    banned = next((s for s in todo for e in excl if e["capability"] and s["capability"] == e["capability"]), None)
    if banned:
        e = next(e for e in excl if e["capability"] == banned["capability"])
        return "blocked", f"needs \"{banned['label']}\", which you excluded (\"{e['text']}\")", p
    writing = [s for s in todo if s["action"] not in ("show", "analyse", "approve", "blocked", "nothing-yet")]
    if nowrite and writing:
        return "conflict", (f"needs \"{writing[0]['label']}\", which writes files, and you said "
                            f"\"{nowrite[0]['text']}\""), p
    if main["action"] in ("show", "analyse") and not writing and not p.get("waiting_for_user"):
        return "ready", "read-only: can run now", p
    if p.get("waiting_for_user"):
        return "needs-approval", f"waits for your approval first ({_plain(todo[0]['label'])})", p
    if main["action"] == "blocked":
        return "blocked", _plain(main["why"]), p
    return "ready", "Claude can start it; it stops for the approvals listed", p


def compound_reading(messages, mixer, presented=None):
    """The reading of a request with several tasks, or None when it has one task (then the single reading stands;
    its exclusions are returned as {"single": True, "exclusions": [...]})."""
    cur = messages[-1]
    follow = len(messages) > 1 and bool(ADDITIVE.search(cur) or REMOVE.match(cur) or MODIFY.match(cur) or
                                        NOT_X_BUT_Y.match(cur) or CORRECTION.match(cur) or EXTEND.match(cur) or
                                        REPEAT.search(cur))
    use = messages if follow else [cur]
    tasks, excl, asides = build_tasks(use, mixer, presented)
    if any("approval_words" in a for a in asides):
        return None  # a yes or no in the same message: the approval reading decides, never a plan
    current = len(use) - 1
    mine = [t for t in tasks if t["origin"] == current or t.get("modified_by") == cur or
            (t["hint"] == "removed" and cur in t.get("why", ""))]
    if follow and not mine:
        return None  # the follow-up named nothing in the earlier tasks: the 3.5 follow-up reading applies
    count = len([t for t in tasks if t["hint"] != "removed"])
    if count == 1 and _keep_and_drop(tasks[0]):
        count = 2  # one selection that both keeps and drops a feature: it is a conflict, not a plain selection
    exists = bool(_project(mixer))
    grown = any(t.get("repeat") or t.get("extras") or t.get("topic_kind") == "which" for t in tasks)
    if count < 2 and not (follow and (len(tasks) >= 2 or grown)):
        if not excl:
            return None
        only = next((t for t in tasks if t["hint"] != "removed"), None)
        if not (only and only["kind"] == "change") and not (only and only["kind"] == "capability" and _own_status(
                dict(only, origin_earlier=False), mixer, excl, exists)[0] in ("conflict", "blocked", "excluded") and
                _own_status(dict(only, origin_earlier=False), mixer, [], exists)[0] not in ("conflict", "blocked",
                                                                                          "excluded")):
            return {"single": True, "exclusions": excl}  # the exclusion does not touch the task: the 3.5 reading

    _link(tasks, with_removed=True)
    changed = {t["id"] for t in tasks if t["hint"] == "removed" or t.get("modified_by")}
    for t in tasks:
        t["affected"] = t["origin"] < current and bool(set(t["depends_on"]) & changed)
        t["origin_earlier"] = t["origin"] < current and not t.get("modified_by") and not t["affected"]
    _link(tasks)
    plans = {}
    for t in tasks:
        st, why, p = _own_status(t, mixer, excl, exists)
        if t.get("repeat") and st not in _GONE:
            why = f"{t['why_repeat']}; {why}"
        if t.get("similar_to") and st not in _GONE:
            why += f"; kept apart from {t['similar_to']}, which looks alike ({t['similar_why']})"
        clash = _keep_and_drop(t) if t["hint"] not in _GONE else []
        if clash:
            st, why = "conflict", f"asks to keep and to drop {', '.join(clash)}"
        t["status"], t["why"], t["own"] = st, why, st
        if p:
            plans[t["id"]] = p
            pc = t.get("refresh_via") or t["capability"]
            t["will_write"] = any(x["capability"] == pc and x["action"] in WRITING_ACTIONS
                                  for x in p["steps"])
            t["inputs"] = [x["label"] for x in p.get("reusing", [])] + \
                [s["label"] for s in p["steps"] if s["capability"] != pc and s["action"] != "reuse"]
        elif t["kind"] == "change":
            t["approvals"], t["will_write"] = ["your yes to record the change"], True
    _share_units(tasks, plans)
    dims = {}
    for t in tasks:
        if t["kind"] == "change" and t["status"] not in _GONE:
            ch = t["scope"].get("change") or {}
            dims.setdefault(ch.get("dimension"), []).append(t)
    for group in dims.values():
        if len({(x["scope"].get("change") or {}).get("to") for x in group}) > 1:
            for x in group:
                x["status"], x["why"] = "conflict", "two different choices for the same area"
    levels = _levels(tasks)
    by = {t["id"]: t for t in tasks}
    for t in sorted(tasks, key=lambda x: (levels[x["id"]], int(x["id"][1:]))):
        t["inputs"] += [f"the result of {d}" for d in t["depends_on"]]
        if t["status"] in _GONE + ("excluded", "conflict", "earlier", "failed"):
            continue
        bad = [d for d in t["depends_on"] if by[d]["status"] in _STOPPED]
        wait = [d for d in t["depends_on"] if by[d]["status"] in ("ready", "waiting", "needs-approval")]
        rewrites = [d for d in wait if by[d].get("will_write")]
        if t["status"] == "done" and rewrites:
            t["status"], t["why"] = "waiting", (f"done now, but {', '.join(rewrites)} changes what it is built on, "
                                                "so it is redone after that (with its approvals)")
            continue
        if t["status"] == "done":
            continue
        if bad:
            t["status"], t["why"] = "blocked", f"needs {bad[0]}, which is {by[bad[0]]['status']}"
        elif wait and t["status"] in ("ready", "needs-approval"):
            t["status"], t["why"] = "waiting", f"after {', '.join(wait)}"
    # a step that a task this one depends on does already is that task's, not done twice (nor approved twice)
    def key(x):
        return (x["capability"], x.get("step"), x["action"], tuple(x.get("units") or ()), tuple(x.get("commands") or ()))

    def covered(tid, seen=()):
        out = set()
        for d in by[tid]["depends_on"]:
            if d not in seen:
                out |= {key(x) for x in plans.get(d, {}).get("steps", [])} | covered(d, seen + (tid,))
        return out
    for t in tasks:
        cov = covered(t["id"])
        t["own_steps"] = [x for x in plans.get(t["id"], {}).get("steps", []) if key(x) not in cov]
        if t["kind"] == "capability":
            t["approvals"] = list(dict.fromkeys(a for x in t["own_steps"] if x["action"] in WRITING_ACTIONS +
                                                ("approve",) for a in x.get("approvals", [])))
    # one merged plan: each prerequisite step once (no research is done twice), tasks in dependency order
    steps, seen = [], {}
    for t in sorted(tasks, key=lambda x: (levels[x["id"]], int(x["id"][1:]))):
        if t["status"] in _GONE + ("excluded", "conflict", "earlier", "needs-input", "needs-clarification", "blocked"):
            continue
        if t["kind"] == "conversation":
            steps.append({"action": "answer", "who": "claude", "label": t["objective"], "capability": None,
                          "for_tasks": [t["id"]], "uses": t["depends_on"], "commands": [], "approvals": [],
                          "why": "answered in the reply; nothing is written"})
            continue
        if t["kind"] == "change":
            steps.append({"action": "approve", "who": "user", "label": "Record the change", "capability": None,
                          "for_tasks": [t["id"]], "approvals": [],
                          "commands": [f"python3 scripts/fm.py --mixer {mixer} change \"{t['text']}\""
                                       "   (shows the impact; --record only after your yes)"],
                          "why": "only after your yes"})
            continue
        for s in t.get("own_steps", []):
            key = (s["capability"], s.get("step"), s["action"], tuple(s.get("units") or ()),
                   tuple(s.get("commands") or ()))
            if key in seen:
                if t["id"] not in seen[key]["for_tasks"]:
                    seen[key]["for_tasks"].append(t["id"])
                continue
            seen[key] = dict(s, for_tasks=[t["id"]])
            steps.append(seen[key])
    groups = {}
    for t in tasks:
        if t["status"] in ("ready", "waiting", "needs-approval", "done"):
            groups.setdefault(levels[t["id"]], []).append(t["id"])
    ask = None
    conflicts = [t for t in tasks if t["status"] == "conflict"]
    need = [t for t in tasks if t["status"] in ("needs-input", "needs-clarification")]
    if conflicts:
        ask = "Before I go on, these contradict each other: " + "; ".join(
            f"{t['id']} ({t['objective']}): {t['why']}" for t in conflicts) + ". Which do you want?"
    elif need:
        ask = "To do " + ", ".join(t["id"] for t in need) + " I need: " + \
            "; ".join(dict.fromkeys(re.sub(r"^needs (?:an answer: )?", "", t["why"]) for t in need)) + \
            ". Nothing else waits for it."
        if any(t["status"] in ("ready", "done") for t in tasks):
            ask = ask.replace("Nothing else waits for it.", "The other tasks do not wait for it.")
        else:
            ask = ask.replace(" Nothing else waits for it.", "")
    names = [t["objective"] for t in tasks if t["status"] not in _GONE]
    for t in tasks:  # two tasks kept apart never show the same label: the user's words tell them apart
        if t["status"] not in _GONE and names.count(t["objective"]) > 1:
            t["objective"] += f" (\"{t['text']}\")"
    alike = [t for t in tasks if t.get("similar_to") and t["status"] not in _GONE]
    if alike and not ask:
        ask = "; ".join(f"{t['similar_to']} and {t['id']} look alike ({t['similar_why']})" for t in alike) + \
            ". I kept them as separate tasks: say if they are the same and I will do it once."
    orphans = [t for t in tasks if t["status"] == "blocked" and any(by[d]["status"] == "removed"
                                                                    for d in t["depends_on"])]
    if orphans and not ask:
        ask = "; ".join(f"{t['id']} ({t['objective']}) was based on " + ", ".join(
            d for d in t["depends_on"] if by[d]["status"] == "removed") + ", which you removed" for t in orphans) + \
            ": drop it too, or do it without that?"
    question = any(t.get("question") for t in tasks)
    return {"intent": "compound", "capability": None, "mode": "run", "tasks": tasks, "exclusions": excl,
            "order": [groups[k] for k in sorted(groups)], "ask": ask, "question": question,
            "plan": {"kind": "compound", "steps": steps, "execute": not question}, "scope": {}, "confidence": 0.8,
            "alternatives": [], "via": "words", "follow_up": follow}


STATUS_WORDS = {"done": "already done (reused)", "executed": "done now (read-only)", "ready": "ready",
                "waiting": "waits", "needs-approval": "needs your approval", "needs-input": "needs information",
                "needs-clarification": "needs your answer",
                "blocked": "blocked", "failed": "failed", "excluded": "excluded", "removed": "removed",
                "duplicate": "duplicate, done once", "conflict": "conflicts", "earlier": "earlier request"}


def say_compound(c, ran=False):
    live = [t for t in c["tasks"] if t["status"] not in _GONE]
    lines = [f"Understood: {len(live)} task(s)" + (f" ({len(c['tasks']) - len(live)} more removed or repeated)"
                                                   if len(live) < len(c["tasks"]) else "") + "."]
    for t in c["tasks"]:
        tag = " [answered in the reply]" if t["kind"] == "conversation" else ""
        lines.append(f"  {t['id']}. {t['objective']}{tag}: {STATUS_WORDS[t['status']]} ({_plain(t['why'])})")
    par = [g for g in c["order"] if len(g) > 1]
    if par:
        lines.append("Independent, so they can go together: " + "; ".join(", ".join(g) for g in par) + ".")
    seq = [g for g in c["order"] if g]
    if len(seq) > 1:
        lines.append("Order: " + " -> ".join("/".join(g) for g in seq) + ".")
    ap = [(t["id"], t["approvals"]) for t in live if t["status"] not in ("excluded", "conflict", "done", "earlier")
          and t.get("approvals")]
    lines.append(("Approvals, each for its own task only (a yes to one is not a yes to another): " +
                  "; ".join(f"{i}: {', '.join(a)}" for i, a in ap) + ".") if ap else "None of these needs an approval.")
    if c["exclusions"]:
        lines.append("Kept to throughout: " + "; ".join(f"\"{e['text']}\"" for e in c["exclusions"]) + ".")
    if c.get("question"):
        lines.append("This is a question, so nothing runs: this is what it would take.")
    elif not ran:
        lines.append("Nothing has run yet: this is the plan.")
    if c.get("ask"):
        lines.append(c["ask"])
    return lines


def run_compound(mixer, c):
    """Do the read-only tasks that are ready now (show, compare), each on its own: one that fails is marked failed,
    the tasks that need it are blocked, and the others carry on. Nothing that writes the project runs here; a
    comparison writes no report when the request said not to write."""
    import analysis
    nowrite = any(e["writes"] for e in c["exclusions"])
    by = {t["id"]: t for t in c["tasks"]}
    for group in c["order"]:
        for tid in group:
            t = by[tid]
            if t["status"] != "ready" or t["kind"] != "capability" or \
                    (t["mode"] == "run" and t["capability"] != "feature-comparison"):
                continue
            try:
                s = t["scope"]
                if t["capability"] == "feature-comparison":
                    r = analysis.compare(mixer, s.get("topic"), s.get("features"), write=not nowrite)
                    r["lines"] = analysis.comparison_markdown(r).splitlines()[3:]
                else:
                    r = analysis.show(mixer, t["capability"], s)
                t["status"], t["result"] = "executed", r
                t["why"] = "run now, read-only; the result is below" + (
                    "; nothing was written" if t["capability"] == "feature-comparison" and nowrite else "")
            except Exception as e:  # noqa: BLE001  (one task's failure must not lose the others)
                t["status"], t["why"] = "failed", f"it failed when run: {type(e).__name__}: {e}"
        for t in c["tasks"]:
            if t["status"] in ("ready", "waiting", "needs-approval"):
                bad = [d for d in t["depends_on"] if by[d]["status"] in _STOPPED]
                if bad:
                    t["status"], t["why"] = "blocked", f"needs {bad[0]}, which is {by[bad[0]]['status']}"
                elif t["status"] == "waiting" and all(by[d]["status"] in ("done", "executed")
                                                      for d in t["depends_on"]):
                    t["status"] = t["own"]
                    t["why"] += "; what it needs is done now"
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description="Feature Mixer request router.")
    ap.add_argument("--mixer")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("text", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    text = " ".join(t for t in args.text if t != "--")
    mixer = fm.find_mixer(args.mixer, read_only=True)
    print(json.dumps(understand(text, mixer), indent=1 if args.json else None))
    return 0  # fm.py ask prints the full answer (plan and words); this prints the reading only


if __name__ == "__main__":
    sys.exit(main())
