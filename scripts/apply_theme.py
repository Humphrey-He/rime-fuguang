"""Install a skin while preserving unrelated Rime settings."""

import io
import json
import math
import msvcrt
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
import winreg
from datetime import datetime
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.scalarint import HexInt
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

BASE_DIR = Path(__file__).resolve().parent.parent
THEMES_DIR = BASE_DIR / "themes"
LUA_FILES = ("skin_switcher_processor.lua", "skin_switcher_translator.lua")

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.config_safety import validate_overlay_config, validate_asset_plan


@contextmanager
def theme_operation_lock(rime_user: Path, timeout: float = 15.0):
    """Serialize install/deploy/rollback across independently launched appliers."""
    rime_user.mkdir(parents=True, exist_ok=True)
    with (rime_user / ".weasel_skin_apply.lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if not stream.tell():
            stream.write(b"\0")
            stream.flush()
        deadline = time.monotonic() + timeout
        while True:
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Another skin operation is still running; retry when it finishes")
                time.sleep(0.1)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def make_yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.width = 4096
    return yaml


def hex_to_weasel_rgba(val: str) -> str:
    s = val.strip().lstrip("#")
    if s.lower().startswith("0x"):
        s = s[2:]
    if len(s) == 6:
        s += "FF"
    if len(s) != 8 or any(c not in "0123456789abcdefABCDEF" for c in s):
        raise ValueError(f"Invalid RGBA color: {val!r}")
    return f"0x{s.upper()}"


def find_rime_paths() -> tuple[Path, Path | None]:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    rime_user = appdata / "Rime"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Rime\Weasel") as key:
            value, _ = winreg.QueryValueEx(key, "RimeUserDir")
            if value:
                rime_user = Path(value)
    except OSError:
        pass

    deployer = None
    for subkey in (r"SOFTWARE\WOW6432Node\Rime\Weasel", r"SOFTWARE\Rime\Weasel"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey) as key:
                root, _ = winreg.QueryValueEx(key, "WeaselRoot")
                candidate = Path(root) / "WeaselDeployer.exe"
                if candidate.is_file():
                    deployer = candidate
                    break
        except OSError:
            pass
    return rime_user, deployer


def load_all_themes(themes_dir: Path = THEMES_DIR) -> dict[str, tuple[Path, dict]]:
    themes = {}
    for path in sorted(themes_dir.glob("*/theme.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Theme must be an object: {path}")
        theme_id = data.get("id")
        if not isinstance(theme_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", theme_id):
            raise ValueError(f"Invalid theme id in {path}")
        if theme_id in themes:
            raise ValueError(f"Duplicate theme id: {theme_id}")
        validate_theme(data)
        themes[theme_id] = (path.parent, data)
    return themes


def validate_theme(data: dict) -> None:
    if not isinstance(data, dict) or not isinstance(data.get("weasel"), dict):
        raise ValueError("Theme must contain a 'weasel' object")
    weasel = data["weasel"]
    if not isinstance(data.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", data["id"]):
        raise ValueError("Theme id must contain 1–64 ASCII letters, digits, underscores or hyphens")
    for key in ("name", "author"):
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > 512 or any(char in value for char in "\r\n\t\0"):
            raise ValueError(f"Theme {key} must be a single-line string")
    for key in ("horizontal", "inline_preedit"):
        if key in weasel and not isinstance(weasel[key], bool):
            raise ValueError(f"weasel.{key} must be a boolean")
    for key in ("font_face", "label_font_face", "comment_font_face", "label_format", "mark_text"):
        if key in weasel and not isinstance(weasel[key], str):
            raise ValueError(f"weasel.{key} must be a string")
    for key in ("font_point", "label_font_point", "comment_font_point"):
        if key in weasel and (isinstance(weasel[key], bool) or not isinstance(weasel[key], (int, float))
                              or not math.isfinite(weasel[key]) or not 1 <= weasel[key] <= 100):
            raise ValueError(f"weasel.{key} must be between 1 and 100")
    layout = weasel.get("layout", {})
    colors = weasel.get("colors_rgba", {})
    if not isinstance(layout, dict) or not isinstance(colors, dict):
        raise ValueError("Theme layout and colors_rgba must be objects")
    for key, value in layout.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-z_]+", key):
            raise ValueError(f"Invalid layout key: {key!r}")
        if not isinstance(value, (str, bool, int, float)) or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(f"Invalid layout value: {key}")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not -8192 <= value <= 8192:
            raise ValueError(f"Layout value exceeds supported range: {key}")
    for key, value in colors.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-z_]+", key) or not isinstance(value, str):
            raise ValueError(f"Invalid color key or value: {key!r}")
        hex_to_weasel_rgba(value)


def generate_multi_theme_yaml(active_theme: dict, all_themes: dict[str, tuple[Path, dict]]) -> str:
    validate_theme(active_theme)
    weasel = active_theme["weasel"]
    defaults = {
        "color_scheme": active_theme["id"], "horizontal": True, "inline_preedit": True,
        "font_face": "Microsoft YaHei UI", "label_font_face": "Segoe UI",
        "comment_font_face": "Microsoft YaHei UI", "font_point": 13,
        "label_font_point": 12, "comment_font_point": 11, "label_format": "%s", "mark_text": "",
    }
    patch = CommentedMap()
    for key, default in defaults.items():
        value = weasel.get(key, default) if key != "color_scheme" else active_theme["id"]
        patch[f"style/{key}"] = DoubleQuotedScalarString(value) if isinstance(value, str) else value
    for key, value in weasel.get("layout", {}).items():
        patch[f"style/layout/{key}"] = value
    for scheme_id, (_theme_dir, data) in all_themes.items():
        validate_theme(data)
        scheme = CommentedMap({"name": DoubleQuotedScalarString(data.get("name", scheme_id)),
                               "author": DoubleQuotedScalarString(data.get("author", "Custom")),
                               "color_format": "rgba"})
        for key, value in data["weasel"].get("colors_rgba", {}).items():
            scheme[key] = HexInt(int(hex_to_weasel_rgba(value), 16), width=8)
        patch[f"preset_color_schemes/{scheme_id}"] = scheme
    document = CommentedMap({"customization": CommentedMap({"distribution_code_name": "Weasel",
                              "distribution_version": "0.17.4", "generator": "WeaselSkinStudio"}),
                              "patch": patch})
    output = io.StringIO()
    make_yaml().dump(document, output)
    return output.getvalue()


def patch_leaves(mapping: dict, prefix: tuple[str, ...] = ()) -> dict:
    leaves = {}
    for key, value in mapping.items():
        if not isinstance(key, str):
            raise ValueError("Rime patch keys must be strings")
        path = (*prefix, *key.split("/"))
        if isinstance(value, dict):
            nested = patch_leaves(value, path)
            if not nested:
                nested = {path: (mapping, key, value)}
        else:
            nested = {path: (mapping, key, value)}
        for leaf, location in nested.items():
            if leaf in leaves:
                raise ValueError(f"Ambiguous duplicate Rime patch path: {'/'.join(leaf)}")
            leaves[leaf] = location
    return leaves


def insert_patch_leaf(mapping: dict, path: tuple[str, ...], value) -> None:
    for size in range(len(path) - 1, 0, -1):
        parent_key = '/'.join(path[:size])
        if parent_key in mapping:
            if not isinstance(mapping[parent_key], dict):
                raise ValueError(f"Cannot merge skin into non-mapping Rime patch: {parent_key}")
            insert_patch_leaf(mapping[parent_key], path[size:], value)
            return
    mapping['/'.join(path)] = value


def merge_custom_yaml(existing_text: str, active_theme: dict,
                      all_themes: dict[str, tuple[Path, dict]]) -> str:
    yaml = make_yaml()
    generated = yaml.load(generate_multi_theme_yaml(active_theme, all_themes))
    active_patch = generated["patch"]
    active_leaves = patch_leaves(active_patch)

    managed_keys = []
    seen_keys = set()
    for _theme_id, (_theme_dir, data) in all_themes.items():
        theme_doc = yaml.load(generate_multi_theme_yaml(data, all_themes))
        for key in patch_leaves(theme_doc["patch"]):
            if key not in seen_keys:
                seen_keys.add(key)
                managed_keys.append(key)

    document = yaml.load(existing_text) if existing_text.strip() else CommentedMap()
    if document is None:
        document = CommentedMap()
    if not isinstance(document, dict):
        raise ValueError("weasel.custom.yaml must contain a YAML mapping")

    patch = document.get("patch")
    if patch is None:
        patch = CommentedMap()
        document["patch"] = patch
    if not isinstance(patch, dict):
        raise ValueError("weasel.custom.yaml 'patch' must be a YAML mapping")

    existing_leaves = patch_leaves(patch)
    for key in managed_keys:
        for existing_key in existing_leaves:
            if (len(existing_key) < len(key) and key[:len(existing_key)] == existing_key
                    and not isinstance(existing_leaves[existing_key][2], dict)):
                raise ValueError(f"Cannot merge skin into non-mapping Rime patch: {'/'.join(existing_key)}")
        if key in active_leaves:
            value = active_leaves[key][2]
            if key in existing_leaves:
                parent, actual_key, _previous = existing_leaves[key]
                parent[actual_key] = value
            else:
                insert_patch_leaf(patch, key, value)
        elif key in existing_leaves:
            parent, actual_key, _previous = existing_leaves[key]
            del parent[actual_key]

    output = io.StringIO()
    yaml.dump(document, output)
    output.seek(0)
    return output.read()


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def backup_existing_files(paths: list[Path], rime_user: Path, project_dir: Path) -> Path:
    operation = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid.uuid4().hex[:8]
    backup_root = rime_user / "weasel_skin_backups" / operation
    manifest = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            relative = path.relative_to(rime_user)
        except ValueError:
            try:
                relative = Path("project") / path.relative_to(project_dir)
            except ValueError:
                relative = Path("external") / path.name
        backup_path = backup_root / relative
        atomic_write(backup_path, path.read_bytes())
        manifest.append({"source": str(path), "backup": str(backup_path)})
    if manifest:
        atomic_write(backup_root / "manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))
        return backup_root
    return backup_root


def restore_files(previous: dict[Path, bytes | None], expected: dict[Path, bytes] | None = None) -> None:
    for path, content in reversed(list(previous.items())):
        current = path.read_bytes() if path.is_file() else None
        if expected is not None and current != expected[path]:
            print(f"[WARN] Preserved a concurrent edit during rollback: {path}", file=sys.stderr)
            continue
        if content is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, content)


def verify_deployed_theme(rime_user: Path, active_theme: dict,
                          all_themes: dict[str, tuple[Path, dict]], timeout: float = 10.0) -> None:
    """Check compiled output as well as the deployer's return code."""
    expected = patch_leaves(make_yaml().load(generate_multi_theme_yaml(active_theme, all_themes))["patch"])
    compiled_path = rime_user / "build" / "weasel.yaml"
    custom_path = rime_user / "weasel.custom.yaml"
    deadline = time.monotonic() + timeout
    last_error = "compiled weasel.yaml is missing"
    while True:
        try:
            compiled = make_yaml().load(compiled_path.read_text(encoding="utf-8"))
            if not isinstance(compiled, dict):
                raise ValueError("compiled weasel.yaml is not a mapping")
            for parts, (_parent, _key, value) in expected.items():
                current = compiled
                for part in parts:
                    current = current[part]
                if current != value:
                    raise ValueError(f"compiled setting differs: {'/'.join(parts)}")
            compiled_timestamp = compiled.get("__build_info", {}).get("timestamps", {}).get("weasel.custom")
            if compiled_timestamp is None or compiled_timestamp < int(custom_path.stat().st_mtime):
                raise ValueError("compiled weasel.yaml is older than the custom configuration")
            return
        except (OSError, ValueError, KeyError, TypeError) as error:
            last_error = str(error)
        if time.monotonic() >= deadline:
            raise RuntimeError(f"WeaselDeployer exited 0 but compiled output was not verified: {last_error}")
        time.sleep(0.2)


def apply_theme(theme_id: str, rime_user: Path, deployer: Path | None,
                project_dir: Path = BASE_DIR,
                deploy_runner: Callable = subprocess.run,
                verify_deployment: bool | None = None) -> None:
    with theme_operation_lock(rime_user):
        _apply_theme_locked(theme_id, rime_user, deployer, project_dir, deploy_runner,
                            deploy_runner is subprocess.run if verify_deployment is None else verify_deployment)


def _apply_theme_locked(theme_id: str, rime_user: Path, deployer: Path | None,
                        project_dir: Path, deploy_runner: Callable, verify_deployment: bool) -> None:
    if deployer is None:
        raise RuntimeError("WeaselDeployer was not found; no skin files were changed. Check the Weasel installation")
    all_themes = load_all_themes(project_dir / "themes")
    if theme_id not in all_themes:
        raise ValueError(f"Unknown theme: {theme_id}")

    _active_dir, active_theme = all_themes[theme_id]
    yaml_path = rime_user / "weasel.custom.yaml"
    yaml_before = yaml_path.read_bytes() if yaml_path.is_file() else None
    existing_yaml = yaml_before.decode("utf-8-sig") if yaml_before is not None else ""
    merged_yaml = merge_custom_yaml(existing_yaml, active_theme, all_themes)

    lua_dir = rime_user / "lua"
    index_bytes = "\n".join(
        f"{sid}\t{data.get('name', sid).split('／')[0].split('/')[0].strip()}\t{int(sid == theme_id)}"
        for sid, (_tdir, data) in all_themes.items()
    ).encode("utf-8") + b"\n"
    changes: dict[Path, bytes] = {
        yaml_path: merged_yaml.encode("utf-8"),
        rime_user / "weasel_skin_themes.tsv": index_bytes,
        project_dir / "themes_index.tsv": index_bytes,
    }
    for filename in LUA_FILES:
        changes[lua_dir / filename] = (project_dir / "rime_lua" / filename).read_bytes()
    for sid, (theme_dir, _data) in all_themes.items():
        preview = theme_dir / "preview" / "mockup.png"
        if preview.is_file():
            changes[rime_user / "preview" / f"color_scheme_{sid}.png"] = preview.read_bytes()

    config_path = project_dir / "config.json"
    overlay_config = active_theme.get("overlay")
    if overlay_config is None:
        raise ValueError(f"Theme has no overlay configuration: {theme_id}")
    validate_overlay_config(overlay_config)
    if overlay_config.get("theme_id") != theme_id:
        raise ValueError("overlay.theme_id must match the selected theme id")
    if deploy_runner is subprocess.run:
        validate_asset_plan(overlay_config, project_dir)
    config_bytes = (json.dumps(overlay_config, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    all_targets = [*changes, config_path]
    backup_root = backup_existing_files([yaml_path], rime_user, project_dir)
    previous = {path: path.read_bytes() if path.is_file() else None for path in all_targets}
    if previous[yaml_path] != yaml_before:
        raise RuntimeError("weasel.custom.yaml changed during preparation; no skin changes were written")
    written: dict[Path, bytes] = {}
    deploy_attempted = False

    try:
        for path, content in changes.items():
            if (path.read_bytes() if path.is_file() else None) != previous[path]:
                raise RuntimeError(f"File changed during skin operation; preserving the edit: {path}")
            atomic_write(path, content)
            written[path] = content

        if deployer is not None:
            deploy_attempted = True
            result = deploy_runner(
                [str(deployer), "/deploy"], check=False, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            if result.returncode != 0:
                details = (result.stderr or result.stdout or "").strip()
                raise RuntimeError(f"WeaselDeployer failed (exit {result.returncode}): {details[:1000]}")
            if verify_deployment:
                verify_deployed_theme(rime_user, active_theme, all_themes)
            print("[OK] WeaselDeployer /deploy succeeded" + ("; compiled skin verified" if verify_deployment else ""))

        if (config_path.read_bytes() if config_path.is_file() else None) != previous[config_path]:
            raise RuntimeError("config.json changed during deployment; preserving the edit")
        atomic_write(config_path, config_bytes)
        written[config_path] = config_bytes
    except Exception:
        restore_files({path: previous[path] for path in written}, written)
        if deploy_attempted and deployer is not None:
            try:
                rollback = deploy_runner(
                    [str(deployer), "/deploy"], check=False, capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=120,
                )
                if rollback.returncode != 0:
                    print(f"[WARN] Rime rollback deploy failed (exit {rollback.returncode})")
            except Exception as rollback_error:
                print(f"[WARN] Could not redeploy the restored Rime config: {rollback_error}")
        raise

    print(f"[OK] Activated theme={theme_id}; preserved unrelated Rime settings")
    if backup_root.exists():
        print(f"[BACKUP] {backup_root}")


def main() -> int:
    try:
        all_themes = load_all_themes()
        if not all_themes:
            raise RuntimeError("No themes found under themes/*/theme.json")
        arg = sys.argv[1] if len(sys.argv) > 1 else next(iter(all_themes))
        if arg not in all_themes:
            path = Path(arg)
            if not path.is_absolute():
                path = BASE_DIR / path
            theme_id = json.loads(path.read_text(encoding="utf-8"))["id"]
        else:
            theme_id = arg
        rime_user, deployer = find_rime_paths()
        apply_theme(theme_id, rime_user, deployer)
        return 0
    except Exception as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
