import asyncio
import logging
import os
import signal
import sys
from logging.handlers import TimedRotatingFileHandler

from client import BazarrClient
from config import Config
from attempts import TranslationAttempts
from cooldown import CooldownCache
from notify import Discord
from scheduler import Orchestrator
from unique_queue import UniqueQueue
from workers import TranslationWorker, SearchWorker, MigrationWorker


def setup_logging(config: Config) -> None:
    os.makedirs(config.log_directory, exist_ok=True)
    logger = logging.getLogger("bazarr_lingarr")
    fmt = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

    file_handler = TimedRotatingFileHandler(
        os.path.join(config.log_directory, "bazarr_lingarr_autotranslate.log"),
        when="midnight", interval=1, backupCount=4,
    )
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.setLevel(logging.DEBUG if config.log_level.upper() == "DEBUG" else logging.INFO)
    quiet_http_loggers()


def quiet_http_loggers() -> None:
    # O httpx loga a URL INTEIRA em INFO ("HTTP Request: POST https://...").
    # A URL do webhook do Discord É o segredo: um teste com logging em INFO
    # imprimiu o token em 03/12/2026. Trava em WARNING, independente do nível
    # que alguém configure no root.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def giveup_message(label: str, n: int, dias: float) -> str:
    return (
        f"⚠️ **bazarr_autotranslate** desistiu de traduzir `{label}` depois de {n} tentativas. "
        f"Próxima tentativa em {dias:g} dias. Ver `docker logs lingarr` e o log do Bazarr "
        "(causas já vistas: docs/architecture.md § Cadeia a jusante)."
    )


async def wait_for_bazarr(client, sleep=asyncio.sleep, max_wait: float = 300) -> bool:
    """Espera o Bazarr subir em vez de sair. Antes, Bazarr fora no boot = exit 0
    e o Docker reiniciava em loop (7 restarts no reboot do Unraid, 03/12/2026)."""
    logger = logging.getLogger("bazarr_lingarr")
    delay = 5.0
    while True:
        status = await client.ping()
        if status == "ok":
            return True
        if status == "auth":
            logger.error("Bazarr rejected the API key (401/403) — check BAZARR_API_KEY. Exiting.")
            return False
        logger.warning(f"Bazarr not reachable yet; retrying in {delay:g}s")
        await sleep(delay)
        delay = min(delay * 2, max_wait)


async def run(config: Config) -> None:
    logger = logging.getLogger("bazarr_lingarr")
    cooldown = CooldownCache(config.action_cooldown_seconds)
    discord = Discord(config.discord_webhook_url)
    attempts = TranslationAttempts(
        config.action_cooldown_seconds, config.translation_max_attempts,
        config.translation_giveup_seconds,
        path=os.path.join(config.log_directory, "translation_attempts.json"),
        on_giveup=lambda label, n, dias: discord.send(giveup_message(label, n, dias)),
    )
    translation_queue = UniqueQueue(key_fn=lambda x: x.queue_key)
    search_queue = UniqueQueue(key_fn=lambda x: x.queue_key)
    migration_queue = UniqueQueue(key_fn=lambda x: x.queue_key)

    async with BazarrClient(config) as client:
        if not await wait_for_bazarr(client):
            # Chave/URL errada: esperar não resolve. Sai com erro (o restart
            # policy repete, e o crashloop_monitor do parque vê).
            sys.exit(1)

        for i in range(config.num_workers):
            TranslationWorker(i, config, translation_queue).start()
            SearchWorker(i, config, search_queue, translation_queue, cooldown, attempts).start()
            MigrationWorker(i, config, migration_queue).start()
        logger.info(f"Started {config.num_workers} worker(s) of each type. Entering scan loop.")

        await Orchestrator(config, client, search_queue, migration_queue, cooldown, attempts).run()


if __name__ == "__main__":
    config = Config.from_env()
    try:
        config.validate()
    except ValueError as e:
        print(e)
        sys.exit(1)

    setup_logging(config)

    logger = logging.getLogger("bazarr_lingarr")
    logger.info("=" * 55)
    logger.info("Bazarr Auto-Translate starting")
    logger.info(f"  Bazarr URL    : {config.bazarr_base_url}")
    logger.info(f"  Base langs    : {', '.join(config.base_languages) or '(none)'}")
    logger.info(f"  Target langs  : {', '.join(config.to_languages) or '(none)'}")
    logger.info(f"  Min score     : {config.min_score}")
    logger.info(f"  Workers       : {config.num_workers}")
    logger.info(f"  Scan interval : {config.interval_between_scans}s")
    logger.info(f"  Cooldown      : {config.action_cooldown_seconds}s")
    logger.info(f"  Translate try : max {config.translation_max_attempts}, backoff x2, give-up {config.translation_giveup_seconds}s")
    logger.info(f"  Discord alert : {'on' if config.discord_webhook_url else 'OFF (log only)'}")
    logger.info(f"  Series scan   : {config.series_scan}")
    logger.info(f"  Movies scan   : {config.movies_scan}")
    if config.source_profile_id:
        logger.info(f"  Migration     : profile {config.source_profile_id} → {config.target_profile_id}")
    logger.info("=" * 55)

    loop = asyncio.new_event_loop()
    loop.add_signal_handler(signal.SIGINT, lambda: sys.exit(0))
    loop.add_signal_handler(signal.SIGTERM, lambda: sys.exit(0))
    loop.run_until_complete(run(config))
