import click

from . import db as dbmod
from .notes import add_note, delete_note, list_notes


@click.group()
@click.option("--db", "db_path", envvar="JOTTER_DB", help="SQLite file (default $XDG_DATA_HOME/jotter.db)")
@click.pass_context
def main(ctx, db_path):
    ctx.obj = dbmod.connect(db_path)


@main.command()
@click.argument("title")
@click.option("--body", default="")
@click.pass_obj
def add(db, title, body):
    """Add a note."""
    click.echo(add_note(db, title, body))


@main.command(name="list")
@click.pass_obj
def list_cmd(db):
    """List notes, newest first."""
    for n in list_notes(db):
        click.echo(f"{n['id']}\t{n['created']}\t{n['title']}")


@main.command()
@click.argument("note_id", type=int)
@click.pass_obj
def delete(db, note_id):
    """Delete a note."""
    try:
        delete_note(db, note_id)
    except KeyError as e:
        raise click.ClickException(str(e))
