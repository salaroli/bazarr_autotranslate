"""Limite de tentativas de tradução por (vídeo, idioma).

O PATCH de tradução do Bazarr é assíncrono: devolve na hora mesmo quando o
Lingarr falha depois. O daemon só percebe a falha porque o item continua em
`wanted` no scan seguinte. Sem limite, uma legenda que sempre falha é
reenfileirada a cada cooldown, para sempre, e cada vez o Lingarr paga o Gemini
pelas linhas que traduziu antes de quebrar (No Other Choice, 01-02/12/2026:
121 requisições, ~1168 linhas pagas em cada uma).

Regra: a tentativa n+1 só sai depois de `base * 2**(n-1)` segundos; depois de
`max_attempts` desiste por `giveup_seconds` e então recomeça do zero. O
contador some quando o item sai de `wanted` (= legenda apareceu).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

logger = logging.getLogger("bazarr_lingarr")


class TranslationAttempts:
    def __init__(self, base_seconds: int, max_attempts: int, giveup_seconds: int,
                 path: str | None = None, clock=time.time) -> None:
        self._base = base_seconds
        self._max = max(1, max_attempts)
        self._giveup = giveup_seconds
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[str, dict] = self._load()

    @staticmethod
    def key(is_serie: bool, video_id: int, lang: str) -> str:
        return f"{'s' if is_serie else 'm'}_{video_id}_{lang}"

    def try_acquire(self, key: str, label: str = "") -> bool:
        """True = pode enfileirar agora (e já conta a tentativa)."""
        now = self._clock()
        with self._lock:
            rec = self._data.get(key)
            if rec:
                n, last = rec["n"], rec["last"]
                wait = self._giveup if n >= self._max else self._base * 2 ** (n - 1)
                if now - last < wait:
                    return False
                if n >= self._max:
                    logger.info(f"Translation retry window reopened after give-up: {label or key}")
                    rec = None
            n = (rec["n"] if rec else 0) + 1
            self._data[key] = {"n": n, "last": now, "label": label}
            self._save()
        if n >= self._max:
            logger.warning(
                f"Translation attempt {n}/{self._max} for {label or key}: last one; if it fails "
                f"again it is skipped for {self._giveup // 3600}h (check Lingarr/Bazarr logs)"
            )
        elif n > 1:
            logger.info(f"Translation attempt {n}/{self._max} for {label or key} (previous ones failed)")
        return True

    def prune(self, prefix: str, still_wanted: set[str]) -> None:
        """Esquece as chaves com `prefix` que já não estão em `wanted` (= traduziu)."""
        with self._lock:
            gone = [k for k in self._data if k.startswith(prefix) and k not in still_wanted]
            for k in gone:
                rec = self._data.pop(k)
                if rec["n"] > 1:
                    logger.info(f"Translation done after {rec['n']} attempt(s): {rec.get('label') or k}")
            if gone:
                self._save()

    def _load(self) -> dict[str, dict]:
        if not self._path or not os.path.exists(self._path):
            return {}
        try:
            with open(self._path) as f:
                data = json.load(f)
            return {k: v for k, v in data.items() if isinstance(v, dict) and "n" in v and "last" in v}
        except Exception:
            # Arquivo ilegível não pode virar "zero tentativas" em silêncio.
            logger.exception(f"Could not read {self._path}; starting translation attempts from scratch")
            return {}

    def _save(self) -> None:
        if not self._path:
            return
        tmp = f"{self._path}.tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(self._data, f)
            os.replace(tmp, self._path)
        except Exception:
            logger.exception(f"Could not persist translation attempts to {self._path}")
