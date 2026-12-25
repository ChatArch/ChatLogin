"""Config-driven, hot-reloadable, CSP-safe login theme tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from chatlogin import (
    CallbackBackend,
    LoginTheme,
    LoginThemeLoader,
    ManagedUsers,
    MemorySessionStore,
    Principal,
    SessionManager,
    list_themes,
    scaffold_theme,
    theme_paths,
)
from chatlogin.cli import main as cli_main
from chatlogin.fastapi import FastAPIAuth
from chatlogin.managed_web import create_managed_auth
from chatlogin.ui import LoginUI

ORIGIN = "https://accounts.example.test"


def _write_scenic_theme(directory: Path, *, title: str = "日常登录", subtitle: str = "", extra_css: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "bg-light.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBPlight")
    (directory / "bg-dark.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBPdark")
    (directory / "emblem.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBPlogo")
    (directory / "secret.txt").write_text("do-not-expose", encoding="utf-8")
    payload: dict = {
        "schema_version": 1,
        "name": "daily",
        "style": "minimal",
        "appearance": "system",
        "copy": {
            "title": title,
            "subtitle": subtitle,
            "username_label": "账号",
            "password_label": "密码",
            "submit_label": "登录",
        },
        "logo": {
            "file": "emblem.webp",
            "height": "3.25rem",
            "radius": "50%",
        },
        "background": {
            "light": "bg-light.webp",
            "dark": "bg-dark.webp",
            "color_light": "#dceefa",
            "color_dark": "#0a1324",
            "overlay_light": "linear-gradient(105deg, rgba(12,34,62,0.06) 0%, rgba(246,251,255,0.44) 100%)",
            "overlay_dark": "linear-gradient(105deg, rgba(6,13,25,0.10) 0%, rgba(7,15,28,0.58) 100%)",
            "position": "left center",
            "mobile_position": "32% center",
            "size": "cover",
        },
        "card": {
            "align": "right",
            "width": "25.5rem",
            "margin_inline": "clamp(0rem, 4.5vw, 5.25rem)",
            "padding": "2.1rem 2rem",
            "radius": "1.4rem",
            "blur": "20px",
            "accent_bar": "linear-gradient(90deg, #00aeec 0%, #5ce1ff 55%, #f5b942 100%)",
            "hide_initial": True,
        },
        "tokens": {
            "light": {
                "accent": "#008fd6",
                "accent_bright": "#00c4ff",
                "ring": "#38c9ff",
                "card": "rgba(255, 255, 255, 0.80)",
                "text": "#0f1b2d",
                "muted": "#4b5c74",
                "input": "rgba(255, 255, 255, 0.90)",
                "input_focus": "#ffffff",
                "border": "rgba(0, 143, 214, 0.26)",
                "shadow": "0 24px 64px rgba(10, 38, 71, 0.22)",
                "button_bg": "linear-gradient(135deg, #0094dc 0%, #00b8f4 100%)",
                "button_text": "#ffffff",
            },
            "dark": {
                "accent": "#18b8f5",
                "accent_bright": "#66e0ff",
                "ring": "#66e0ff",
                "card": "rgba(11, 20, 36, 0.74)",
                "text": "#eef6ff",
                "muted": "#9eb4ce",
                "input": "rgba(9, 17, 31, 0.80)",
                "input_focus": "rgba(12, 24, 43, 0.94)",
                "border": "rgba(88, 203, 255, 0.30)",
                "shadow": "0 28px 72px rgba(2, 8, 20, 0.62)",
                "button_bg": "linear-gradient(135deg, #00a5e8 0%, #2fd0ff 100%)",
                "button_text": "#031524",
            },
        },
    }
    if extra_css is not None:
        (directory / "custom.css").write_text(extra_css, encoding="utf-8")
        payload["custom_css"] = "custom.css"
    config = directory / "theme.json"
    config.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


def test_theme_paths_are_read_only_and_validated(tmp_path):
    paths = theme_paths("daily-theme", home=tmp_path)
    assert paths.directory == tmp_path / "chatlogin" / "themes" / "daily-theme"
    assert paths.json_file == paths.directory / "theme.json"
    assert paths.toml_file == paths.directory / "theme.toml"
    assert not paths.directory.exists()

    for bad in ("", "../escape", ".hidden", "-dash", "a/b", "bad space", "x" * 65):
        with pytest.raises(ValueError):
            theme_paths(bad, home=tmp_path)


def test_scaffold_json_and_toml_round_trip(tmp_path):
    json_cfg = scaffold_theme(tmp_path / "chatlogin" / "themes" / "scenic-one", name="scenic-one", preset="scenic", fmt="json")
    toml_cfg = scaffold_theme(tmp_path / "chatlogin" / "themes" / "minimal-two", name="minimal-two", preset="minimal", fmt="toml")
    classic_cfg = scaffold_theme(tmp_path / "chatlogin" / "themes" / "classic-three", name="classic-three", preset="classic", fmt="json")

    t1 = LoginTheme.from_file(json_cfg)
    t2 = LoginTheme.from_file(toml_cfg)
    t3 = LoginTheme.from_file(classic_cfg)
    assert t1.style == "minimal" and t1.card.align == "right" and t1.card.blur == "20px"
    assert t2.style == "minimal" and t2.card.align == "center"
    assert t3.style == "classic" and t3.copy.eyebrow == ""

    discovered = list_themes(home=tmp_path)
    assert [item["name"] for item in discovered] == ["classic-three", "minimal-two", "scenic-one"]
    assert all(item["valid"] for item in discovered)


def test_theme_validation_rejects_css_injection_unknown_keys_and_unsafe_assets(tmp_path):
    # Unknown keys rejected
    with pytest.raises(ValueError, match="Unknown keys"):
        LoginTheme.from_dict({"backgroud": {}}, validate_files=False)

    # CSS injection rejected
    for bad_css in (
        "red; background: url(https://evil.test)",
        "red } body { display: none",
        "url(https://evil.test/x.png)",
        "@import 'evil.css'",
        "expression(alert(1))",
        "red\nblue",
        "</style><script>alert(1)</script>",
    ):
        with pytest.raises(ValueError):
            LoginTheme.from_dict({"tokens": {"light": {"accent": bad_css}}}, validate_files=False)

    # Path traversal, reserved filenames, and bad extensions rejected
    for bad_asset in ("../etc/passwd", "sub/bg.webp", "theme.json", "theme.css", "run.py", ".env"):
        with pytest.raises(ValueError):
            LoginTheme.from_dict({"background": {"light": bad_asset}}, validate_files=False)

    # Ambiguous directory with both theme.json and theme.toml rejected
    amb = tmp_path / "amb"
    amb.mkdir()
    (amb / "theme.json").write_text('{"name": "a"}', encoding="utf-8")
    (amb / "theme.toml").write_text('name = "a"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Ambiguous"):
        LoginTheme.from_directory(amb)

    # Symlink asset escape rejected
    sym_dir = tmp_path / "sym"
    sym_dir.mkdir()
    outside = tmp_path / "outside.webp"
    outside.write_bytes(b"secret")
    (sym_dir / "bg-light.webp").symlink_to(outside)
    (sym_dir / "theme.json").write_text(json.dumps({"background": {"light": "bg-light.webp"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="symlink"):
        LoginTheme.from_directory(sym_dir)


def test_fastapi_serves_config_theme_assets_csp_safe_and_hot_reloads(tmp_path):
    theme_dir = tmp_path / "themes" / "daily"
    config_file = _write_scenic_theme(
        theme_dir,
        title="日常登录",
        subtitle="",
        extra_css="/* extra */\n.chatlogin.page h1 { letter-spacing: -0.03em; }\n",
    )
    backend = CallbackBackend(lambda u, p: Principal("u1", "User") if (u, p) == ("u", "p") else None)
    auth = FastAPIAuth(
        backend,
        SessionManager(MemorySessionStore(), instance="theme-test"),
        origin=ORIGIN,
        prefix="/daily/auth",
        ui=LoginUI(title="Fallback Title", subtitle="Fallback Subtitle"),
        theme=theme_dir,
    )
    app = FastAPI()
    app.include_router(auth.router)

    with TestClient(app, base_url=ORIGIN) as client:
        page = client.get("/daily/auth/")
        assert page.status_code == 200
        assert "default-src 'self'; script-src 'self'; style-src 'self'" in page.headers["content-security-policy"]
        html = page.text
        assert "日常登录" in html
        assert "Fallback Subtitle" not in html
        # Empty subtitle omits <p class="lead">
        assert '<p class="lead">' not in html
        # Zero inline style or external URLs
        assert not re.search(r"\sstyle=|<style|\son[a-z]+=|https?://", html)

        css_match = re.search(r'href="(/daily/auth/theme/theme\.css\?v=[0-9a-f]+)"', html)
        logo_match = re.search(r'src="(/daily/auth/theme/emblem\.webp\?v=[0-9a-f]+)"', html)
        assert css_match and logo_match
        css_url_v1 = css_match.group(1)

        css_resp = client.get(css_url_v1)
        assert css_resp.status_code == 200
        assert css_resp.headers["content-type"].startswith("text/css")
        assert css_resp.headers["x-content-type-options"] == "nosniff"
        assert "max-age=3600" in css_resp.headers["cache-control"]
        assert "backdrop-filter: blur(20px)" in css_resp.text
        assert 'url("./bg-light.webp?v=' in css_resp.text
        assert 'url("./bg-dark.webp?v=' in css_resp.text
        assert "@media (prefers-color-scheme: dark)" in css_resp.text
        assert "letter-spacing: -0.03em;" in css_resp.text

        # Declared assets work; config and undeclared files strictly 404
        assert client.get(logo_match.group(1)).content == b"RIFF\x00\x00\x00\x00WEBPlogo"
        assert client.get("/daily/auth/theme/bg-light.webp").headers["content-type"] == "image/webp"
        assert client.get("/daily/auth/theme/theme.json").status_code == 404
        assert client.get("/daily/auth/theme/secret.txt").status_code == 404
        assert client.get("/daily/auth/theme/missing.webp").status_code == 404

        # Live hot-reload: modify config on disk WITHOUT recreating app or auth
        updated = json.loads(config_file.read_text(encoding="utf-8"))
        updated["copy"]["title"] = "更新后的标题"
        updated["tokens"]["light"]["accent"] = "#1d6b4c"
        config_file.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
        st = config_file.stat()
        os.utime(config_file, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))

        page2 = client.get("/daily/auth/")
        assert page2.status_code == 200
        assert "更新后的标题" in page2.text
        css_match2 = re.search(r'href="(/daily/auth/theme/theme\.css\?v=[0-9a-f]+)"', page2.text)
        assert css_match2
        assert css_match2.group(1) != css_url_v1
        css_resp2 = client.get(css_match2.group(1))
        assert "--cl-accent: #1d6b4c;" in css_resp2.text

        # Broken live edit keeps last known good theme instead of crashing login
        config_file.write_text("{broken json", encoding="utf-8")
        st2 = config_file.stat()
        os.utime(config_file, ns=(st2.st_atime_ns, st2.st_mtime_ns + 10_000_000_000))
        page3 = client.get("/daily/auth/")
        assert page3.status_code == 200
        assert "更新后的标题" in page3.text


def test_reload_error_raise_mode_and_managed_auth_integration(tmp_path):
    theme_dir = tmp_path / "chatlogin" / "themes" / "academic"
    cfg = _write_scenic_theme(theme_dir, title="学术登录", subtitle="")

    loader = LoginThemeLoader(theme_dir, on_reload_error="raise")
    assert loader.current().theme.copy.title == "学术登录"
    cfg.write_text("{broken", encoding="utf-8")
    st = cfg.stat()
    os.utime(cfg, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    with pytest.raises(ValueError):
        loader.current()

    # Restore valid config and verify create_managed_auth(theme="academic", home=...) works
    _write_scenic_theme(theme_dir, title="学术登录", subtitle="")
    users = ManagedUsers.in_memory("themed-managed")
    users.bootstrap_owner("owner", "owner-password-1234")
    auth = create_managed_auth(
        "themed-managed",
        origin=ORIGIN,
        users=users,
        prefix="/academic/auth",
        theme=theme_dir,
    )
    app = FastAPI()
    app.include_router(auth.router)
    with TestClient(app, base_url=ORIGIN) as client:
        resp = client.get("/academic/auth/")
        assert resp.status_code == 200
        assert "学术登录" in resp.text
        assert "/academic/auth/theme/theme.css?v=" in resp.text
        assert client.get("/academic/auth/theme/theme.css").status_code == 200


def test_classic_empty_eyebrow_and_standalone_from_theme(tmp_path):
    theme_dir = tmp_path / "classic"
    scaffold_theme(theme_dir, name="clean-classic", preset="classic", fmt="json")
    ui = LoginUI.from_theme(theme_dir)
    html = ui.render({"assets_path": "/auth/assets", "login_url": "/auth/login", "session_url": "/auth/session", "next": "/"})
    assert "chatlogin__eyebrow" not in html
    assert "chatlogin__subtitle" not in html
    assert "<h1>登录</h1>" in html


def test_theme_cli_commands_and_no_optional_web_imports(tmp_path):
    runner = CliRunner()
    path_res = runner.invoke(cli_main, ["theme", "path", "demo", "--home", str(tmp_path), "--json"])
    assert path_res.exit_code == 0, path_res.output
    assert json.loads(path_res.output)["directory"].endswith("chatlogin/themes/demo")

    init_res = runner.invoke(
        cli_main,
        ["theme", "init", "demo", "--home", str(tmp_path), "--preset", "scenic", "--format", "json", "--json"],
    )
    assert init_res.exit_code == 0, init_res.output
    init_data = json.loads(init_res.output)
    assert Path(init_data["config"]).is_file()

    val_res = runner.invoke(cli_main, ["theme", "validate", "demo", "--home", str(tmp_path), "--json"])
    assert val_res.exit_code == 0, val_res.output
    assert json.loads(val_res.output)["valid"] is True

    list_res = runner.invoke(cli_main, ["theme", "list", "--home", str(tmp_path), "--json"])
    assert list_res.exit_code == 0, list_res.output
    assert [t["name"] for t in json.loads(list_res.output)["themes"]] == ["demo"]

    # Ensure CLI theme command does not pull in optional web/template dependencies
    script = (
        "import sys; from click.testing import CliRunner; from chatlogin.cli import main; "
        "r = CliRunner().invoke(main, ['theme', '--help']); assert r.exit_code == 0; "
        "assert 'fastapi' not in sys.modules; assert 'jinja2' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", script], cwd=tmp_path, check=True)
