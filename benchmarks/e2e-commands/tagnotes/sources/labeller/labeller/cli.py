import click

from .labels import add_label, counts, items_with, remove_label
from .store import connect


@click.group()
@click.pass_context
def main(ctx):
    ctx.obj = connect()


@main.command()
@click.argument("item")
@click.argument("name")
@click.pass_obj
def add(db, item, name):
    add_label(db, item, name)


@main.command()
@click.argument("item")
@click.argument("name")
@click.pass_obj
def rm(db, item, name):
    remove_label(db, item, name)


@main.command()
@click.argument("name")
@click.pass_obj
def find(db, name):
    for item in items_with(db, name):
        click.echo(item)


@main.command(name="counts")
@click.pass_obj
def counts_cmd(db):
    for name, n in counts(db):
        click.echo(f"{n}\t{name}")
