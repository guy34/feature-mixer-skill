#!/bin/bash
# stage.sh PATCH_ID DRAFT_DIR: stage every draft file into the change plan, with a reason per file
S=/home/claude/work/feature-mixer/scripts; id=$1; dir=$2
cd "$dir" && find . -type f -not -path '*/__pycache__/*' | sort | while read f; do f=${f#./}
  case $f in
    blogmix/auth.py) feat=U01; why="accounts and login_required, adapted from Flaskr auth.py";;
    blogmix/blog.py) feat=U02,U03; why="posts: list, create, edit, delete, adapted from Flaskr blog.py";;
    blogmix/social.py) feat=U04,U05; why="follow, unfollow and the feed, rebuilt from Microblog (D05)";;
    blogmix/templates/blog/*) feat=U02,U03; why="post pages from Flaskr";;
    blogmix/templates/social/*) feat=U05; why="feed page";;
    blogmix/templates/auth/*) feat=U01; why="login and register pages from Flaskr";;
    blogmix/__init__.py) feat=U01,U02,U03; why="app factory; SECRET_KEY from the environment with no literal fallback (D07)";;
    blogmix/db.py|blogmix/schema.sql) feat=U01,U02,U03; why="SQLite access and schema; foreign keys on";;
    tests/test_social.py) feat=U04,U05; why="behaviour tests for U04-U05";;
    tests/*) feat=U01,U02,U03; why="behaviour tests for U01-U03";;
    *) feat=U01,U02,U03; why="package metadata, licence notice, shared template and stylesheet";;
  esac
  [ -n "$FEATURES" ] && feat=$FEATURES
  [ -n "$REASON" ] && why="$REASON"
  python3 $S/patches.py stage --mixer "$OLDPWD/mixer/" --id $id --path $f --from $f --reason "$why" --features $feat --risk "${RISK:-new file}" >/dev/null || echo "FAIL $f"
done
