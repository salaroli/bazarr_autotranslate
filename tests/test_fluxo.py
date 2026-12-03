"""Fluxo real (Orchestrator._scan → SearchWorker._handle_language → fila)
contra um Bazarr falso, com relógio simulado. Foi a simulação que validou o
#17, agora no CI."""
import asyncio

import pytest

import cooldown as cooldown_mod
from attempts import TranslationAttempts
from config import Config
from cooldown import CooldownCache
from models import Movie
from scheduler import Orchestrator
from unique_queue import UniqueQueue
from workers import SearchWorker

SCAN = 300
H = 3600


def filme(mid):
    return Movie.from_dict({
        "radarrId": mid, "title": f"m{mid}", "path": f"/movies/m{mid}.mkv",
        "missing_subtitles": [{"code2": "pb", "name": "Portuguese (Brazil)", "forced": False, "hi": False}],
        "subtitles": [{"code2": "en", "name": "English", "path": f"/movies/m{mid}.en.srt",
                       "forced": False, "hi": False}],
    })


class BazarrFalso:
    def __init__(self, faltando):
        self.faltando = set(faltando)
        self.ilegivel = False

    async def get_wanted(self, media_type):
        if media_type != "movies":
            return []
        if self.ilegivel:
            return None
        return [filme(i) for i in sorted(self.faltando)]

    async def get_metadata(self, media_type, ids):
        return [filme(i) for i in ids]

    async def get_raw_metadata(self, *_):
        return []


class Mundo:
    def __init__(self, tmp_path, monkeypatch, faltando):
        self.t = 0.0
        monkeypatch.setattr(cooldown_mod.time, "time", lambda: self.t)
        self.cfg = Config(bazarr_base_url="x", bazarr_api_key="k",
                          base_languages=["en"], to_languages=["pb"], series_scan=False)
        self.path = str(tmp_path / "translation_attempts.json")
        self.bazarr = BazarrFalso(faltando)
        self.sq = UniqueQueue(lambda x: x.queue_key)
        self.tq = UniqueQueue(lambda x: x.queue_key)
        self.enfileirados: dict[int, list[float]] = {}
        self.reinicia()

    def reinicia(self):
        cfg = self.cfg
        self.att = TranslationAttempts(cfg.action_cooldown_seconds, cfg.translation_max_attempts,
                                       cfg.translation_giveup_seconds, path=self.path, clock=lambda: self.t)
        self.orch = Orchestrator(cfg, self.bazarr, self.sq, UniqueQueue(lambda x: x.queue_key),
                                 CooldownCache(cfg.action_cooldown_seconds), self.att)
        self.worker = SearchWorker(0, cfg, self.sq, self.tq, None,
                                   CooldownCache(cfg.action_cooldown_seconds), self.att)

    def scan(self):
        asyncio.run(self.orch._scan("movies"))
        while self.sq.q:
            t = self.sq.get()
            self.worker._handle_language(None, t, [], "pb")   # sem provider: vai pra tradução
            self.sq.done(t)
        while self.tq.q:
            s = self.tq.get()
            self.enfileirados.setdefault(s.video_id, []).append(self.t / H)
            self.tq.done(s)

    def roda(self, horas, a_cada_passo=None):
        inicio = self.t
        while self.t < inicio + horas * H:
            if a_cada_passo:
                a_cada_passo(self)
            self.scan()
            self.t += SCAN


@pytest.fixture
def mundo(tmp_path, monkeypatch):
    return lambda faltando: Mundo(tmp_path, monkeypatch, faltando)


def test_legenda_que_sempre_falha_para_de_gastar(mundo):
    m = mundo({1})
    m.t = 10 * H                       # longe do zero do cooldown antigo
    m.roda(9 * 24)
    horas = m.enfileirados[1]
    # 3 tentativas com espera de 1h e 2h; depois 7 dias de silêncio; repete.
    assert len(horas) == 6, horas      # código anterior ao #17: ~216
    assert horas[1] - horas[0] >= 1
    assert horas[2] - horas[1] >= 2
    assert horas[3] - horas[2] >= 7 * 24


def test_restart_nao_zera_o_contador(mundo):
    m = mundo({1})
    m.t = 10 * H
    m.roda(6)                          # gasta as 3 tentativas
    assert len(m.enfileirados[1]) == 3
    m.reinicia()                       # daemon reinicia: recarrega do JSON
    m.roda(48)
    assert len(m.enfileirados[1]) == 3


def test_wanted_ilegivel_nao_conta_como_traduzido(mundo):
    m = mundo({1})
    m.t = 10 * H
    m.roda(6)
    m.bazarr.ilegivel = True           # Bazarr fora: get_wanted devolve None
    m.roda(1)
    m.bazarr.ilegivel = False
    m.roda(24)
    assert len(m.enfileirados[1]) == 3


def test_legenda_traduzida_sai_do_controle(mundo):
    m = mundo({1, 2})
    m.t = 10 * H
    m.roda(0.5)                        # 1ª tentativa sai na hora
    m.bazarr.faltando.discard(2)       # filme 2 traduziu antes da 2ª
    m.roda(24)
    assert len(m.enfileirados[2]) == 1
    assert not any(k.startswith("m_2_") for k in m.att._data)
