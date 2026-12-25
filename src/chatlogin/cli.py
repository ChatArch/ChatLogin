"""CLI entrypoint for chatlogin."""

from __future__ import annotations

import click
import json
import ipaddress
import os
import re
from chatstyle import CommandField, CommandSchema, add_interactive_option, add_tree_option, resolve_command_inputs

from chatlogin import __version__
from chatlogin.paths import state_paths, theme_paths, themes_root
from chatlogin.themes import coerce_theme_loader, list_themes, scaffold_theme


@click.group(name="chatlogin", invoke_without_command=True, no_args_is_help=True)
@click.version_option(__version__, prog_name="chatlogin")
@add_tree_option(renderer_options={"root_name": "chatlogin"})
def main() -> None:
    """chatlogin command line interface."""
    pass


@main.command("paths")
@click.argument("instance")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option("--json", "as_json", is_flag=True, help="Print paths as JSON.")
def paths_command(instance: str, home: str | None, as_json: bool) -> None:
    """Show instance runtime paths without creating files or directories."""
    try:
        paths = state_paths(instance, home=home)
    except (ValueError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    values = {"directory": str(paths.directory), "database": str(paths.database)}
    if as_json:
        click.echo(json.dumps(values))
    else:
        for name, value in values.items():
            click.echo(f"{name}: {value}")


@main.group("users")
def users_group() -> None:
    """Explicit managed-user lifecycle operations."""


_BOOTSTRAP_SCHEMA = CommandSchema(
    "users bootstrap",
    fields=(
        CommandField("username", "Owner username", required=True, prompt_if_missing=True),
        CommandField("instance", "Managed account instance name", required=True, prompt_if_missing=True),
        CommandField(
            "password_env",
            "Environment variable holding the bootstrap password",
            required=True,
            prompt_if_missing=True,
        ),
        CommandField("display_name", "Owner display name", default=""),
        CommandField("home", "Explicit ChatArch home", default=None),
    ),
)


def _managed_record_payload(record) -> dict[str, object]:
    """Render the documented safe record view without inspecting store internals."""
    role = getattr(record, "role")
    return {
        "user_id": getattr(record, "user_id"),
        "username": getattr(record, "username"),
        "display_name": getattr(record, "display_name"),
        "role": getattr(role, "value", role),
        "enabled": getattr(record, "enabled"),
        "deleted": getattr(record, "deleted"),
        "created_at": str(getattr(record, "created_at")),
        "updated_at": str(getattr(record, "updated_at")),
    }


@users_group.command("bootstrap")
@add_interactive_option
@click.argument("username", required=False)
@click.option("--instance", metavar="NAME", help="Managed account instance name.")
@click.option("--password-env", metavar="KEY", help="Environment variable holding the bootstrap password.")
@click.option("--display-name", default="", show_default=False, help="Optional owner display name.")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option("--json", "as_json", is_flag=True, help="Print the safe owner record as JSON.")
def users_bootstrap_command(
    username: str | None,
    instance: str | None,
    password_env: str | None,
    display_name: str,
    home: str | None,
    as_json: bool,
    interactive: bool | None,
) -> None:
    """Create the first owner in an explicitly empty managed-user instance."""
    values = resolve_command_inputs(
        schema=_BOOTSTRAP_SCHEMA,
        provided={
            "username": username,
            "instance": instance,
            "password_env": password_env,
            "display_name": display_name,
            "home": home,
        },
        interactive=interactive,
        usage="chatlogin users bootstrap USERNAME --instance NAME --password-env KEY",
    )
    username = values["username"]
    instance = values["instance"]
    password_env = values["password_env"]
    display_name = values["display_name"]
    home = values["home"]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", password_env):
        raise click.ClickException("--password-env must name a valid environment variable")
    try:
        # This read-only path validation runs before the store can initialize.
        state_paths(instance, home=home)
    except (ValueError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    password = os.environ.get(password_env)
    if not password:
        raise click.ClickException(f"Environment variable {password_env!r} is missing or empty")
    try:
        from chatlogin.managed import ManagedUsers
        users = ManagedUsers.for_instance(instance, home=home)
        record = users.bootstrap_owner(username, password, display_name=display_name)
    except Exception as exc:
        # Do not echo exception content: it can originate in an operator-provided
        # credential or in a filesystem path. The Core enforces the actual policy.
        raise click.ClickException(
            "Managed owner bootstrap was not completed. Verify an empty instance and a safe state path."
        ) from exc
    payload = _managed_record_payload(record)
    if as_json:
        click.echo(json.dumps(payload, ensure_ascii=False))
    else:
        click.echo(f"Bootstrapped managed owner: {payload['username']} ({payload['role']})")


def _loopback_origin(host: str, port: int) -> str:
    if host == "localhost":
        authority = host
    else:
        try:
            address = ipaddress.ip_address(host)
        except ValueError as exc:
            raise click.ClickException("--origin is required unless --host is an explicit loopback address") from exc
        if not address.is_loopback:
            raise click.ClickException("--origin is required unless --host is an explicit loopback address")
        authority = f"[{host}]" if address.version == 6 else host
    return f"http://{authority}:{port}"


@main.group("theme")
def theme_group() -> None:
    """Manage external config-driven login themes."""


@theme_group.command("path")
@click.argument("name")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option("--json", "as_json", is_flag=True, help="Print theme paths as JSON.")
def theme_path_command(name: str, home: str | None, as_json: bool) -> None:
    """Show a named theme's config paths without creating files or directories."""
    try:
        paths = theme_paths(name, home=home)
    except (ValueError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    values = {
        "directory": str(paths.directory),
        "json_file": str(paths.json_file),
        "toml_file": str(paths.toml_file),
    }
    if as_json:
        click.echo(json.dumps(values, ensure_ascii=False))
    else:
        for key, value in values.items():
            click.echo(f"{key}: {value}")


@theme_group.command("list")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option("--json", "as_json", is_flag=True, help="Print discovered themes as JSON.")
def theme_list_command(home: str | None, as_json: bool) -> None:
    """List configured themes under the ChatLogin themes directory."""
    try:
        root = themes_root(home=home)
        items = list_themes(home=home)
    except (ValueError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps({"root": str(root), "themes": items}, ensure_ascii=False))
        return
    if not items:
        click.echo(f"No themes configured in {root}")
        return
    for item in items:
        status = item.get("style", "ok") if item.get("valid") else f"invalid: {item.get('error', '')}"
        click.echo(f"{item['name']}: {item['config']} ({status})")


@theme_group.command("init")
@click.argument("name")
@click.option("--dir", "target_dir", type=click.Path(path_type=str), help="Explicit directory for the theme config.")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option(
    "--preset",
    type=click.Choice(["scenic", "minimal", "classic"]),
    default="scenic",
    show_default=True,
    help="Starter theme preset.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "toml"]),
    default="json",
    show_default=True,
    help="Config file format.",
)
@click.option("--force", is_flag=True, help="Overwrite an existing theme config file.")
@click.option("--json", "as_json", is_flag=True, help="Print created config metadata as JSON.")
def theme_init_command(
    name: str,
    target_dir: str | None,
    home: str | None,
    preset: str,
    fmt: str,
    force: bool,
    as_json: bool,
) -> None:
    """Scaffold a starter config-driven theme file."""
    try:
        directory = target_dir if target_dir is not None else theme_paths(name, home=home).directory
        config_path = scaffold_theme(directory, name=name, preset=preset, fmt=fmt, force=force)
    except (ValueError, TypeError, FileExistsError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    payload = {"name": name, "preset": preset, "config": str(config_path), "directory": str(config_path.parent)}
    if as_json:
        click.echo(json.dumps(payload, ensure_ascii=False))
    else:
        click.echo(f"Initialized theme '{name}' ({preset}): {config_path}")


@theme_group.command("validate")
@click.argument("target")
@click.option("--home", type=click.Path(path_type=str), help="Explicit ChatArch home (overrides ChatEnv default).")
@click.option("--json", "as_json", is_flag=True, help="Print validated theme summary as JSON.")
def theme_validate_command(target: str, home: str | None, as_json: bool) -> None:
    """Validate a theme name, directory, or config file and its local assets."""
    try:
        loader = coerce_theme_loader(target, home=home, reload=False)
        assert loader is not None
        loaded = loader.current()
    except (ValueError, TypeError, FileNotFoundError, RuntimeError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    summary = {
        "valid": True,
        "name": loaded.theme.name,
        "style": loaded.theme.style or "classic",
        "version": loaded.version,
        "config": str(loaded.theme.source_file) if loaded.theme.source_file else "",
        "assets": sorted(loaded.theme.declared_assets),
    }
    if as_json:
        click.echo(json.dumps(summary, ensure_ascii=False))
    else:
        click.echo(
            f"Valid theme '{summary['name']}' (style={summary['style']}, version={summary['version']}, "
            f"assets={len(summary['assets'])})"
        )


@main.command("serve")
@click.option("--host", default="127.0.0.1", show_default=True, help="Bind address; loopback by default.")
@click.option("--port", default=8765, show_default=True, type=click.IntRange(1, 65535), help="TCP port.")
@click.option("--origin", help="Fixed trusted public origin for browser Host/Origin checks.")
@click.option("--managed-demo", is_flag=True, help="Serve the disposable managed-users demonstration.")
def serve_command(host: str, port: int, origin: str | None, managed_demo: bool) -> None:
    """Serve the isolated synthetic product demonstration."""
    trusted_origin = origin or _loopback_origin(host, port)
    try:
        import uvicorn
        if managed_demo:
            from chatlogin.managed_demo import create_managed_demo_app
            factory = create_managed_demo_app
        else:
            from chatlogin.demo import create_demo_app
            factory = create_demo_app
    except ModuleNotFoundError as exc:
        raise click.ClickException(
            'Demo dependencies are missing. Install them with: pip install "ChatLogin[demo]"'
        ) from exc
    try:
        app = factory(origin=trusted_origin)
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(f"Invalid --origin: {exc}") from exc
    label = "ChatLogin managed demo" if managed_demo else "ChatLogin demo"
    click.echo(f"{label}: {trusted_origin}")
    # Never infer the public origin from proxy-supplied headers.
    uvicorn.run(app, host=host, port=port, proxy_headers=False, forwarded_allow_ips="", access_log=False)


if __name__ == "__main__":
    main()
