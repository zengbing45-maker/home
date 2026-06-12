#!/usr/bin/env python3
"""
Fix Cursor when GPT models are unavailable (network/region block).

What this script can fix automatically:
  - Switch Cursor defaults away from GPT to Composer / Claude
  - Enable HTTP/1.1 compatibility for proxy/network issues
  - Diagnose GPT vs Cursor connectivity

What this script cannot fix:
  - China's GFW block on chatgpt.com / OpenAI API (needs stable overseas network)
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

FALLBACK_MODELS = [
    "composer-2.5",
    "claude-4.6-sonnet-high-thinking",
    "claude-4-sonnet",
]

GPT_MODEL_MARKERS = [
    "gpt-",
    "o1",
    "o3",
    "o4",
    "codex",
    "chatgpt",
]

REACTIVE_KEY = (
    "src.vs.platform.reactivestorage.browser.reactiveStorageServiceImpl."
    "persistentStorage.applicationUser"
)


def cursor_root() -> Path:
    home = Path.home()
    system = platform.system()
    if system == "Darwin":
        return home / "Library/Application Support/Cursor"
    if system == "Windows":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise RuntimeError("APPDATA is not set")
        return Path(appdata) / "Cursor"
    return home / ".config/Cursor"


def check_url(url: str, timeout: float = 10.0) -> tuple[bool, str]:
    request = urllib.request.Request(url, method="GET")
    request.add_header("User-Agent", "cursor-model-fix/1.0")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        # 403/421 still means DNS/TCP reached the server (blocked at app layer).
        return False, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - user-facing diagnostic script
        return False, str(exc)


def merge_settings(settings_path: Path, updates: dict[str, Any]) -> None:
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    current: dict[str, Any] = {}
    if settings_path.exists():
        try:
            current = json.loads(settings_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print(f"Warning: invalid JSON in {settings_path}, replacing affected keys only")

    current.update(updates)
    settings_path.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def replace_gpt_models_in_json(node: Any) -> tuple[Any, int]:
    replacements = 0

    if isinstance(node, dict):
        updated: dict[str, Any] = {}
        for key, value in node.items():
            new_value, count = replace_gpt_models_in_json(value)
            replacements += count

            if isinstance(new_value, str):
                lowered = new_value.lower()
                if any(marker in lowered for marker in GPT_MODEL_MARKERS):
                    new_value = FALLBACK_MODELS[0]
                    replacements += 1

            updated[key] = new_value
        return updated, replacements

    if isinstance(node, list):
        updated_list = []
        for item in node:
            new_item, count = replace_gpt_models_in_json(item)
            replacements += count
            updated_list.append(new_item)
        return updated_list, replacements

    if isinstance(node, str):
        lowered = node.lower()
        if any(marker in lowered for marker in GPT_MODEL_MARKERS):
            return FALLBACK_MODELS[0], 1

    return node, 0


def patch_state_db(db_path: Path) -> int:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = db_path.with_name(db_path.name + f".bak.{stamp}")
    shutil.copy2(db_path, backup)
    print(f"Backed up: {backup}")

    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT key, value FROM ItemTable WHERE key = ?",
            (REACTIVE_KEY,),
        )
        row = cursor.fetchone()
        total = 0
        if row:
            key, value = row
            try:
                payload = json.loads(value)
            except json.JSONDecodeError:
                print(f"Skip invalid JSON in {db_path}")
                return 0

            updated, count = replace_gpt_models_in_json(payload)
            total += count
            if count:
                cursor.execute(
                    "UPDATE ItemTable SET value = ? WHERE key = ?",
                    (json.dumps(updated, ensure_ascii=False, separators=(",", ":")), key),
                )

        cursor.execute(
            "SELECT key, value FROM ItemTable WHERE value LIKE '%gpt-%' OR value LIKE '%chatgpt%'"
        )
        for key, value in cursor.fetchall():
            if key == REACTIVE_KEY:
                continue
            if not isinstance(value, str):
                continue
            try:
                payload = json.loads(value)
            except json.JSONDecodeError:
                continue
            updated, count = replace_gpt_models_in_json(payload)
            if count:
                cursor.execute(
                    "UPDATE ItemTable SET value = ? WHERE key = ?",
                    (json.dumps(updated, ensure_ascii=False, separators=(",", ":")), key),
                )
                total += count

        conn.commit()
        return total
    finally:
        conn.close()


def cursor_running() -> bool:
    system = platform.system()
    try:
        if system == "Windows":
            result = subprocess.run(
                ["tasklist"],
                capture_output=True,
                text=True,
                check=False,
            )
            return "Cursor.exe" in result.stdout
        result = subprocess.run(
            ["pgrep", "-f", "Cursor"],
            capture_output=True,
            text=True,
            check=False,
        )
        return bool(result.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def main() -> int:
    print("Cursor model fixer")
    print("=" * 48)

    if cursor_running():
        print("Warning: Cursor appears to be running.")
        print("Please fully quit Cursor before running this script, then restart it after.")

    root = cursor_root()
    settings_path = root / "User/settings.json"
    print(f"Cursor config: {root}")

    tests = {
        "chatgpt.com": "https://chatgpt.com/",
        "api.openai.com": "https://api.openai.com/",
        "cursor.com": "https://cursor.com/",
    }
    print("\nConnectivity check:")
    gpt_blocked = False
    for name, url in tests.items():
        ok, detail = check_url(url)
        status = "OK" if ok else "FAIL"
        print(f"  [{status}] {name}: {detail}")
        if not ok and ("openai" in name or name == "chatgpt.com"):
            gpt_blocked = True

    fallback = FALLBACK_MODELS[0]
    settings_updates = {
        "cursor.chat.defaultModel": fallback,
        "cursor.ai.model": fallback,
        "cursor.general.disableHttp2": True,
    }
    merge_settings(settings_path, settings_updates)
    print(f"\nUpdated {settings_path}")
    print(f"  default model -> {fallback}")
    print("  HTTP/1.1 compatibility -> enabled")

    patched_rows = 0
    if not root.exists():
        print(f"\nCursor config folder not found at {root}")
        print("Install Cursor locally, then run this script on your own machine.")
        return 1

    for db_path in root.rglob("state.vscdb"):
        try:
            patched_rows += patch_state_db(db_path)
        except Exception as exc:  # noqa: BLE001
            print(f"Failed to patch {db_path}: {exc}")

    print(f"\nPatched GPT model references in state DB: {patched_rows}")

    print("\nResult:")
    if gpt_blocked:
        print("  GPT/OpenAI is blocked on this network.")
        print("  Cursor has been switched to Composer/Claude fallback models.")
        print("  GPT will only work after your network can access chatgpt.com.")
    else:
        print("  GPT endpoints look reachable from this machine.")
        print("  If Cursor still fails, sign out/in and run Network Diagnostics in Cursor.")

    print("\nNext steps:")
    print("  1. Fully quit and restart Cursor")
    print("  2. In Agent/Chat, turn OFF the green Auto toggle if present")
    print(f"  3. Manually select: {', '.join(FALLBACK_MODELS)}")
    print("  4. Settings -> Network -> Run Diagnostics")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
