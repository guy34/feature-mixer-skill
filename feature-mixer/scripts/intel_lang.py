"""Per-language extractors for code_intel.py (Feature Mixer 3.0).

Each extractor reads one file's text and returns plain facts with line
numbers. Nothing here imports, executes or evaluates the code it reads.

How each language is read, and how much that can be trusted:

  python      parsed with the standard ast module (a real parser): symbols,
              decorators, routes (Flask, FastAPI, Django urls), models
              (SQLAlchemy, Django, Pydantic, dataclasses), env vars, URLs,
              tasks and auth markers. Files that do not parse are reported.
  javascript, typescript, go, java, kotlin
              read by a tokenizer (comments and strings recognised, braces
              matched) plus patterns over the tokens. This is lexical
              analysis, not a parser: it cannot resolve types, computed
              names or code generated at run time. Results carry
              method "lexical" so nobody mistakes them for parsed facts.
  sql         CREATE TABLE / ALTER TABLE ADD COLUMN / CREATE TYPE AS ENUM,
              read by a small DDL parser over SQL tokens.
  prisma      model and enum blocks.
  openapi     JSON (json module) or YAML (yaml_load below: a block-YAML
              subset; anchors, tags and complex keys are not supported and
              are reported as a parse failure).

Standard library only, Python 3.8+, no network.
"""

import intel_common
import intel_data
import intel_go
import intel_java
import intel_js
import intel_python
import intel_tokens

# Re-export every name (public and private) so existing callers keep using intel_lang.X.
for _m in (intel_common, intel_python, intel_tokens, intel_js, intel_go, intel_java, intel_data):
    for _k, _v in vars(_m).items():
        if not _k.startswith("__"):
            globals()[_k] = _v
del _m, _k, _v
