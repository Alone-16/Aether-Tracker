"""
backend/plugin_loader.py
Discovers game plugins from games/*/game.json.
Imports fetch.py and parser.py via importlib so no shell exec is needed.
get_link.py is run as a subprocess by script_runner.py.

Plugin discovery rules:
- Only directories whose game.json has "enabled": true are loaded.
- The directory name is used as the canonical game id (must match game.json "id").
- No game-specific logic lives in this file.
"""
import importlib.util
import json
import logging
import sys
from pathlib import Path
from types import ModuleType
from typing import Optional

from backend.config import GAMES_DIR
from backend.redact import PluginError

logger = logging.getLogger(__name__)

# Registry populated by load_plugins()
_plugins: dict[str, "GamePlugin"] = {}


class GamePlugin:
    """Holds all metadata and module references for one game."""

    def __init__(
        self,
        game_id: str,
        meta: dict,
        game_dir: Path,
        fetch_module: ModuleType,
        parser_module: ModuleType,
    ):
        self.id = game_id
        self.meta = meta          # full game.json content
        self.game_dir = game_dir
        self.fetch_module = fetch_module
        self.parser_module = parser_module

    @property
    def name(self) -> str:
        return self.meta.get("name", self.id)

    @property
    def enabled(self) -> bool:
        return bool(self.meta.get("enabled", True))

    @property
    def get_link_path(self) -> Path:
        return self.game_dir / "get_link.py"

    def has_get_link(self) -> bool:
        return self.get_link_path.is_file()


def _load_module(name: str, path: Path) -> ModuleType:
    """Import a Python file as a module without polluting sys.modules globally."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise PluginError(f"Cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module   # needed for relative imports within the module
    spec.loader.exec_module(module)  # type: ignore[attr-defined]
    return module


def load_plugins() -> dict[str, GamePlugin]:
    """
    Walk GAMES_DIR, load every enabled game.json, import fetch/parser modules.
    Returns the registry (also updates the module-level _plugins dict).
    """
    global _plugins
    _plugins = {}

    if not GAMES_DIR.is_dir():
        logger.warning("games/ directory not found at %s", GAMES_DIR)
        return _plugins

    for game_dir in sorted(GAMES_DIR.iterdir()):
        if not game_dir.is_dir():
            continue
        meta_path = game_dir / "game.json"
        if not meta_path.is_file():
            logger.debug("Skipping %s: no game.json", game_dir.name)
            continue

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            logger.error("Invalid game.json in %s: %s", game_dir.name, exc)
            continue

        game_id: str = meta.get("id", game_dir.name)
        if game_id != game_dir.name:
            logger.error(
                "game.json id=%r does not match directory name %r — skipping",
                game_id, game_dir.name,
            )
            continue

        if not meta.get("enabled", True):
            logger.info("Plugin %s is disabled", game_id)
            continue

        # Load fetch.py and parser.py
        try:
            fetch_mod = _load_module(f"games.{game_id}.fetch", game_dir / "fetch.py")
            parser_mod = _load_module(f"games.{game_id}.parser", game_dir / "parser.py")
        except (PluginError, FileNotFoundError, Exception) as exc:
            logger.error("Failed to load plugin %s: %s", game_id, exc)
            continue

        plugin = GamePlugin(
            game_id=game_id,
            meta=meta,
            game_dir=game_dir,
            fetch_module=fetch_mod,
            parser_module=parser_mod,
        )
        _plugins[game_id] = plugin
        logger.info("Loaded plugin: %s (%s)", game_id, plugin.name)

    return _plugins


def get_plugin(game_id: str) -> Optional[GamePlugin]:
    if not _plugins:
        load_plugins()
    return _plugins.get(game_id)


def all_plugins() -> dict[str, GamePlugin]:
    if not _plugins:
        load_plugins()
    return dict(_plugins)


def validate_game_id(game_id: str) -> bool:
    """
    Security: only accept game_ids that are actually in the discovered plugin set.
    Never join user-supplied strings into filesystem paths.
    """
    if not _plugins:
        load_plugins()
    return game_id in _plugins
