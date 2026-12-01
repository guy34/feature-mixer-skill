# TagNotes

Short notes with labels, in one local SQLite file. Built by Feature Mixer from Jotter (notes) and
Labeller (labels). Standard library only.

```
python -m tagnotes add "Buy milk" --label errands
python -m tagnotes label 1 home
python -m tagnotes list                 # newest first, with labels
python -m tagnotes list --label errands
python -m tagnotes unlabel 1 home
python -m tagnotes delete 1             # its labels go too
```

The database is `--db`, else `$TAGNOTES_DB`, else `$XDG_DATA_HOME/tagnotes.db` (`~/.local/share/tagnotes.db`).
Labels are lower case letters, digits and dashes, at most 30 characters; spaces become dashes.

Run the tests: `python -m unittest discover -s tests -t .`
