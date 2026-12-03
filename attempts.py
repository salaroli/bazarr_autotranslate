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
                 path: str | None = None, clock=time.time, on_giveup=None) -> None:
        self._base = base_seconds
        self._max = max(1, max_attempts)
        self._giveup = giveup_seconds
        self._path = path
        self._clock = clock
        self._on_giveup = on_giveup
        self._lock = threading.Lock()
        self._data: dict[str, dict] = self._load()

    @staticmethod
    def key(is_serie: bool, video_id: int, lang: str) -> str:
        return f"{'s' if is_serie else 'm'}_{video_id}_{lang}"

    def try_acquire(self, key: str, label: str = "") -> bool:
        """True = pode enfileirar agora (e já conta a tentativa)."""
        now = self._clock()
        gave_up = None
        with self._lock:
            rec = self._data.get(key)
            if rec:
                n, last = rec["n"], rec["last"]
                # Desistência confirmada: a última tentativa já teve o tempo que
                # uma próxima teria e o item continua em wanted. Avisa UMA vez
                # por ciclo (o registro novo da reabertura não tem o flag).
                if (n >= self._max and not rec.get("notified")
                        and now - last >= self._base * 2 ** (n - 1)):
                    rec["notified"] = True
                    self._save()
                    gave_up = (rec.get("label") or label or key, n)
                wait = self._giveup if n >= self._max else self._base * 2 ** (n - 1)
                if now - last < wait:
                    acquired = False
                else:
                    if n >= self._max:
                        logger.info(f"Translation retry window reopened after give-up: {label or key}")
                        rec = None
                    acquired = True
            else:
                acquired = True
            if acquired:
                n = (rec["n"] if rec else 0) + 1
                self._data[key] = {"n": n, "last": now, "label": label}
                self._save()
        if gave_up:
            self._report_giveup(*gave_up)
        if not acquired:
            return False
        if n >= self._max:
            logger.warning(
                f"Translation attempt {n}/{self._max} for {label or key}: last one; if it fails "
                f"again it is skipped for {self._giveup // 3600}h (check Lingarr/Bazarr logs)"
            )
        elif n > 1:
            logger.info(f"Translation attempt {n}/{self._max} for {label or key} (previous ones failed)")
        return True

    def _report_giveup(self, label: str, n: int) -> None:
        dias = self._giveup / 86400
        logger.warning(f"Gave up translating {label} after {n} attempts; next try in {dias:g} days")
        if self._on_giveup:
            try:
                self._on_giveup(label, n, dias)
            except Exception:
                logger.exception("on_giveup callback failed")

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
