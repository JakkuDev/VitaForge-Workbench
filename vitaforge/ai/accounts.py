"""The AIs the user can connect, which of them are connected, and which one answers."""
from __future__ import annotations

from . import keys
from .claude import Claude
from .deepseek import DeepSeek
from .openai import ChatGptPlan, OpenAI
from .service import Service

CHATGPT, OPENAI, CLAUDE, DEEPSEEK = SERVICES = (ChatGptPlan(), OpenAI(), Claude(), DeepSeek())


class Accounts:
    """Any of these can raise OSError, if the place the keys are kept cannot be used."""

    def __init__(self, new_store=keys.for_this_pc):
        self._stores = {service.id: new_store(f"VitaForge: {'ChatGPT sign-in' if service.signs_in else service.name + ' key'}")
                        for service in SERVICES}
        self._choice = new_store("VitaForge: AI in use")
        self.remembers = self._choice.remembers

    def store(self, service: Service):
        return self._stores[service.id]

    def is_connected(self, service: Service) -> bool:
        return service.is_connected(self.store(service).load())

    def in_use(self) -> Service | None:
        """The AI that answers: the one last chosen, or else any that is connected."""
        chosen = self._choice.load()
        return next((service for service in sorted(SERVICES, key=lambda service: service.id != chosen)
                     if self.is_connected(service)), None)

    def use(self, service: Service) -> None:
        self._choice.save(service.id)

    def connect(self, service: Service, credential: str) -> None:
        self.store(service).save(credential)
        self.use(service)
