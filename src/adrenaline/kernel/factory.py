"""KernelBuilder and Kernel: capabilities built by their own factories.

The kernel builds and holds every node; it is not the engine. The engine is
the five branches (Understand, Decide, Plan, Make, Evaluate), and the kernel,
the middleware chain and the platform are what it runs on.

Each implemented capability may define `build(kernel) -> object` in its
`capability.py`. The kernel calls it the first time someone asks for that
capability, after building what it asks for in turn, and closes what was
opened in reverse order. No other module wires capabilities together.
"""

import importlib
from collections.abc import Awaitable, Callable
from typing import Self

from adrenaline.core import trace
from adrenaline.core.logging import Redactor, configure_logging
from adrenaline.core.settings import Settings
from adrenaline.kernel.chain import Chain, Link, Middleware
from adrenaline.kernel.contract import Kind, MiddlewareManifest
from adrenaline.kernel.layer import Engine
from adrenaline.kernel.registry import BEHAVIOUR, Registry, RegistryError
from adrenaline.kernel.runner import Runner


class CapabilityUnavailableError(Exception):
    """A capability could not be built here, for example without provider credentials."""


class Kernel:
    def __init__(self, settings: Settings, registry: Registry) -> None:
        self.settings = settings
        self.registry = registry
        self._built: dict[str, object] = {}
        self._building: list[str] = []
        self._closers: list[Callable[[], Awaitable[object]]] = []
        self._chain: Chain | None = None
        self._engine: Engine | None = None

    def get[T](self, node_id: str, kind: type[T]) -> T:
        value = self.optional(node_id, kind)
        if value is None:
            raise CapabilityUnavailableError(f"{node_id} is not available in this kernel")
        return value

    def optional[T](self, node_id: str, kind: type[T]) -> T | None:
        """The built capability, or None when its factory found it cannot run here."""
        if node_id not in self._built:
            self._built[node_id] = self._build(node_id)
        value = self._built[node_id]
        if value is not None and not isinstance(value, kind):
            raise TypeError(f"{node_id} built a {type(value).__name__}, not a {kind.__name__}")
        return value

    @property
    def chain(self) -> Chain:
        """The middleware chain: every implemented middleware node, in order."""
        if self._chain is None:
            steps: list[Link] = []
            for node in self.registry.middleware():
                if node.implemented and isinstance(node.manifest, MiddlewareManifest):
                    steps.append(Link(node.id, node.manifest, self.get(node.id, Middleware)))
            self._chain = Chain(steps)
        return self._chain

    @property
    def engine(self) -> Engine:
        """The five branches, each with the layer it has so far, built on this kernel."""
        if self._engine is None:
            self._engine = Engine.of(self, self.registry)
        return self._engine

    @property
    def runner(self) -> Runner:
        """Runs any step through the middleware chain."""
        return Runner(self.chain, self.registry)

    def built(self) -> list[str]:
        return list(self._built)

    def on_close(self, close: Callable[[], Awaitable[object]]) -> None:
        self._closers.append(close)

    async def aclose(self) -> None:
        while self._closers:
            await self._closers.pop()()

    def _build(self, node_id: str) -> object:
        node = self.registry.get(node_id)
        if node.kind is Kind.LAYER or node.kind is Kind.GROUP or not node.implemented:
            raise RegistryError(f"{node_id} is not an implemented capability")
        if node_id in self._building:
            raise RegistryError("factory cycle: " + " -> ".join([*self._building, node_id]))
        factory = getattr(importlib.import_module(f"{node.module}.{BEHAVIOUR}"), "build", None)
        if not callable(factory):
            raise RegistryError(f"{node_id}/capability.py has no build(kernel) factory")
        self._building.append(node_id)
        try:
            return factory(self)
        finally:
            self._building.pop()


class KernelBuilder:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._logging = True
        self._registry: Registry | None = None
        self._preload: tuple[str, ...] = ()

    def with_logging(self, enabled: bool = True) -> Self:
        self._logging = enabled
        return self

    def with_registry(self, registry: Registry) -> Self:
        self._registry = registry
        return self

    def preload(self, *node_ids: str) -> Self:
        """Build these at once, so a misconfiguration fails at startup."""
        self._preload = node_ids
        return self

    def build(self) -> Kernel:
        settings = self._settings
        if self._logging:
            configure_logging(settings.log_level, settings.secret_values())
        trace.configure(Redactor(settings.secret_values()))
        kernel = Kernel(settings, self._registry or Registry.discover())
        for node_id in self._preload:
            kernel.optional(node_id, object)
        return kernel
