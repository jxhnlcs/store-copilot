"""Proteções para a demo pública: quem paga a API é você.

Sem isso, qualquer pessoa (ou um robô) pode mandar mil perguntas e a
conta chega no fim do mês. Três travas simples:
  1. tamanho máximo da pergunta
  2. limite de perguntas por IP numa janela de tempo
  3. orçamento diário total; passou, a demo pausa até o dia seguinte

Tudo fica em memória: funciona com uma instância só. Com várias
instâncias, isso iria para um Redis ou banco compartilhado.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date


class Blocked(Exception):
    """Pedido recusado por uma das travas. A mensagem vai para o usuário."""


@dataclass
class CostGuard:
    max_chars: int = 500
    requests_per_window: int = 10
    window_s: int = 600
    daily_budget_usd: float = 1.00
    _hits: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    _day: date = field(default_factory=date.today)
    _spent: float = 0.0

    def check(self, ip: str, message: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if not message.strip():
            raise Blocked("Escreva uma pergunta.")
        if len(message) > self.max_chars:
            raise Blocked(f"Pergunta muito longa (máximo {self.max_chars} caracteres).")

        self._roll_day()
        if self._spent >= self.daily_budget_usd:
            raise Blocked("A demo atingiu o limite de uso de hoje. Volte amanhã!")

        hits = self._hits[ip]
        while hits and now - hits[0] > self.window_s:
            hits.popleft()  # esquece pedidos fora da janela
        if len(hits) >= self.requests_per_window:
            wait_min = int((self.window_s - (now - hits[0])) // 60) + 1
            raise Blocked(f"Muitas perguntas seguidas. Tente de novo em {wait_min} min.")
        hits.append(now)

    def record(self, cost_usd: float) -> None:
        self._roll_day()
        self._spent += cost_usd

    @property
    def spent_today(self) -> float:
        self._roll_day()
        return self._spent

    def _roll_day(self) -> None:
        if date.today() != self._day:
            self._day, self._spent = date.today(), 0.0
