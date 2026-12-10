"""
Interface comum para provedores de IA (Anthropic, OpenAI/Codex, local via Ollama/Open WebUI).
Ver docs/ARCHITECTURE.md -> "Interface comum de provider de IA".
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str


class AIProvider(ABC):
    @abstractmethod
    def complete(self, system_prompt: str, messages: list[Message], context: dict) -> str:
        """Envia a conversa + contexto estruturado do ambiente e retorna a resposta em texto."""
        ...
