"""Aviso no Discord (webhook infra do parque, canal "DockMon Alerts").

Nunca derruba o daemon: sem webhook configurado vira só log, e erro de rede
ou HTTP vira log de erro. User-Agent custom é obrigatório: o Discord responde
403 sem ele (já mordeu o parque 3+ vezes).
"""
from __future__ import annotations

import logging

import httpx

logger = logging.getLogger("bazarr_lingarr")
USER_AGENT = "bazarr-autotranslate (parque; +https://forgejo.salaro.li/salaroli/bazarr_autotranslate)"


class Discord:
    def __init__(self, webhook_url: str | None, post=None) -> None:
        self._url = webhook_url or None
        self._post = post or self._http_post
        if not self._url:
            logger.warning("DISCORD_WEBHOOK_URL not set: give-up alerts will only be logged")

    def send(self, text: str) -> bool:
        if not self._url:
            return False
        try:
            status = self._post(self._url, {"content": text[:1900]})
            if 200 <= status < 300:
                return True
            logger.error(f"Discord webhook answered HTTP {status}")
        except Exception as e:
            logger.error(f"Discord webhook failed: {e}")
        return False

    @staticmethod
    def _http_post(url: str, payload: dict) -> int:
        r = httpx.post(url, json=payload, headers={"User-Agent": USER_AGENT}, timeout=15)
        return r.status_code
