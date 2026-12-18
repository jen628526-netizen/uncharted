"""Adapter registry and selection policy."""

from __future__ import annotations

from dataclasses import dataclass, field

from .base import ModelAdapter, ModelDescriptor


@dataclass
class RoleBinding:
    role: str
    adapter: ModelAdapter


@dataclass
class AdapterRegistry:
    _bindings: dict[str, RoleBinding] = field(default_factory=dict)
    _adapters: dict[str, ModelAdapter] = field(default_factory=dict)

    def register_adapter(self, name: str, adapter: ModelAdapter) -> None:
        self._adapters[name] = adapter

    def bind_role(self, role: str, adapter_name: str) -> None:
        if adapter_name not in self._adapters:
            raise KeyError(f"Adapter {adapter_name!r} not registered")
        self._bindings[role] = RoleBinding(role=role, adapter=self._adapters[adapter_name])

    def for_role(self, role: str) -> ModelAdapter:
        if role not in self._bindings:
            raise KeyError(f"Role {role!r} has no adapter binding")
        return self._bindings[role].adapter

    def descriptor_for_role(self, role: str) -> ModelDescriptor:
        return self.for_role(role).descriptor

    def has_role(self, role: str) -> bool:
        return role in self._bindings

    def assert_skeptic_independence(self, hypothesis_role: str = "hypothesis",
                                     skeptic_role: str = "skeptic") -> bool:
        if not (self.has_role(hypothesis_role) and self.has_role(skeptic_role)):
            return False
        h = self.descriptor_for_role(hypothesis_role).provider
        s = self.descriptor_for_role(skeptic_role).provider
        return h != s
