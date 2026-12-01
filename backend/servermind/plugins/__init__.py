"""Plugin API and entry-point discovery (DEV-06)."""

from __future__ import annotations

import importlib
import logging
import sys
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from servermind.core.errors import ValidationError
from servermind.mcp.custom import (
    list_custom_tools,
    register_custom_tool,
    reset_custom_tools,
)
from servermind.workflows.nodes import (
    NodeHandler,
    list_workflow_nodes,
    register_workflow_node,
    reset_workflow_nodes,
)

logger = logging.getLogger(__name__)

PLUGIN_ENTRY_POINT = "servermind.plugins"


@dataclass(slots=True)
class PluginContext:
    """Everything a plugin may touch during load."""

    state: Any
    settings: Any
    audit: Any | None = None
    plugin_name: str = "plugin"

    def register_workflow_node(
        self,
        node_type: str,
        handler: NodeHandler,
        **options: Any,
    ) -> Any:
        return register_workflow_node(
            node_type,
            handler,
            plugin=self.plugin_name,
            **options,
        )

    def register_mcp_tool(self, name: str, handler: Any, **options: Any) -> Any:
        return register_custom_tool(
            name,
            handler,
            plugin=self.plugin_name,
            **options,
        )

    def log(self, message: str, level: str = "info") -> None:
        getattr(logger, level, logger.info)(message)


class ServerMindPlugin:
    """Base class for local plugins.

    A plugin module exposes either a ``PLUGIN`` object, a ``plugin`` object, or
    a ``create_plugin()`` function. The object should inherit this class or
    implement the same methods.
    """

    name = "unnamed"
    version = "1.0.0"
    description = ""

    def on_load(self, context: PluginContext) -> None:
        """Register nodes, tools, or integrations."""

    def on_unload(self) -> None:
        """Release external resources. Registrations are reset by the host."""


@dataclass(slots=True)
class LoadedPlugin:
    name: str
    version: str
    description: str
    source: str
    workflow_nodes: list[str] = field(default_factory=list)
    mcp_tools: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "source": self.source,
            "workflow_nodes": self.workflow_nodes,
            "mcp_tools": self.mcp_tools,
        }


class PluginRegistry:
    def __init__(self, state: Any) -> None:
        self.state = state
        self.settings = state.settings
        self.audit = getattr(state, "audit", None)
        self.loaded: list[LoadedPlugin] = []
        self.errors: list[dict[str, Any]] = []
        self._instances: list[tuple[Any, PluginContext]] = []

    def load(self) -> dict[str, Any]:
        self.unload()
        reset_custom_tools()
        reset_workflow_nodes()
        if not self.settings.get("plugins_enabled", True):
            return self.status()
        sources: list[tuple[str, str]] = []
        for module in self.settings.get("plugin_modules", []) or []:
            name = str(module).strip()
            if name:
                sources.append((name, "module"))
        plugin_dir = Path(self.state.paths.root) / "plugins"
        if plugin_dir.is_dir():
            entry = str(plugin_dir)
            if entry not in sys.path:
                sys.path.insert(0, entry)
            for path in sorted(plugin_dir.glob("*.py")):
                if path.stem.startswith("_"):
                    continue
                if all(path.stem != name for name, _ in sources):
                    sources.append((path.stem, "module"))
        if self.settings.get("plugin_allow_entry_points", False):
            try:
                discovered = entry_points(group=PLUGIN_ENTRY_POINT)
            except TypeError:
                discovered = entry_points().get(PLUGIN_ENTRY_POINT, [])  # type: ignore[union-attr]
            for entry in discovered:
                sources.append((f"{entry.module}:{entry.name}", "entry_point"))
        for source, kind in sources:
            try:
                plugin = self._resolve(source, kind)
                self._register(plugin, source)
            except Exception as exc:
                logger.exception("Plugin %s failed to load", source)
                self.errors.append({"source": source, "error": str(exc)})
        if self.audit:
            self.audit.emit(
                category="SYSTEM",
                level="INFO" if not self.errors else "WARNING",
                action="plugins.loaded",
                message=(
                    f"Loaded {len(self.loaded)} plugin(s)"
                    if not self.errors
                    else f"Loaded {len(self.loaded)} plugin(s) with {len(self.errors)} error(s)"
                ),
                actor_type="SYSTEM",
                payload={
                    "plugins": [item.name for item in self.loaded],
                    "errors": self.errors,
                },
            )
        return self.status()

    def _resolve(self, source: str, kind: str) -> Any:
        if kind == "entry_point":
            module_name, _, attribute = source.partition(":")
            module_name = module_name or source
            module = importlib.import_module(module_name)
            candidate = getattr(module, attribute or "plugin", None)
        else:
            module = importlib.import_module(source)
            candidate = (
                getattr(module, "PLUGIN", None)
                or getattr(module, "plugin", None)
                or getattr(module, "create_plugin", None)
            )
            if callable(candidate) and not isinstance(candidate, ServerMindPlugin):
                candidate = candidate()
        if candidate is None:
            raise ValidationError(f"Plugin module '{source}' exposes no PLUGIN/plugin/create_plugin")
        if callable(candidate) and not isinstance(candidate, ServerMindPlugin):
            candidate = candidate()
        return candidate

    def _register(self, plugin: Any, source: str) -> None:
        name = str(getattr(plugin, "name", "unnamed"))
        if any(item.name == name for item in self.loaded):
            raise ValidationError(f"Plugin name '{name}' is already loaded")
        context = PluginContext(
            state=self.state,
            settings=self.settings,
            audit=self.audit,
            plugin_name=name,
        )
        before_nodes = {item["type"] for item in list_workflow_nodes()}
        before_tools = {item["name"] for item in list_custom_tools()}
        hook = getattr(plugin, "on_load", None)
        if callable(hook):
            hook(context)
        nodes = [
            item["type"]
            for item in list_workflow_nodes()
            if item["type"] not in before_nodes and item.get("plugin") == name
        ]
        tools = [
            item["name"]
            for item in list_custom_tools()
            if item["name"] not in before_tools and item.get("plugin") == name
        ]
        self.loaded.append(
            LoadedPlugin(
                name=name,
                version=str(getattr(plugin, "version", "1.0.0")),
                description=str(getattr(plugin, "description", "")),
                source=source,
                workflow_nodes=nodes,
                mcp_tools=tools,
            )
        )
        self._instances.append((plugin, context))

    def unload(self) -> None:
        for plugin, _context in self._instances:
            hook = getattr(plugin, "on_unload", None)
            if callable(hook):
                try:
                    hook()
                except Exception:
                    logger.debug("Plugin unload failed", exc_info=True)
        self._instances.clear()
        self.loaded.clear()
        self.errors.clear()

    def reload(self) -> dict[str, Any]:
        return self.load()

    def status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.settings.get("plugins_enabled", True)),
            "entry_points": bool(self.settings.get("plugin_allow_entry_points", False)),
            "modules": list(self.settings.get("plugin_modules", []) or []),
            "plugins": [item.public() for item in self.loaded],
            "errors": self.errors,
            "workflow_nodes": list_workflow_nodes(),
            "mcp_tools": list_custom_tools(),
            "entry_point_group": PLUGIN_ENTRY_POINT,
        }
