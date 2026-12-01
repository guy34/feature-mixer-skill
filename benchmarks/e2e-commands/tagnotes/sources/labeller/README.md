# labeller

Labels for anything with a name (a file, a URL, a ticket number): `label add <item> <label>`,
`label rm <item> <label>`, `label find <label>`, `label counts`. Labels are lower case letters, digits
and dashes, at most 30 characters. Stored in `$XDG_DATA_HOME/labeller.db` unless `LABELLER_DB` names another file.
