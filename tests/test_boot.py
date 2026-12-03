import asyncio

from main import wait_for_bazarr


class BazarrQueSobe:
    def __init__(self, respostas):
        self.respostas = list(respostas)

    async def ping(self):
        return self.respostas.pop(0)


def roda(respostas):
    esperas = []

    async def dorme(s):
        esperas.append(s)

    ok = asyncio.run(wait_for_bazarr(BazarrQueSobe(respostas), sleep=dorme, max_wait=30))
    return ok, esperas


def test_espera_o_bazarr_subir_em_vez_de_sair():
    ok, esperas = roda(["down", "down", "down", "down", "ok"])
    assert ok is True
    assert esperas == [5, 10, 20, 30]          # backoff com teto


def test_chave_errada_sai_na_hora():
    ok, esperas = roda(["down", "auth"])
    assert ok is False
    assert esperas == [5]


def test_cooldown_poda_chaves_vencidas(monkeypatch):
    import cooldown as mod

    t = [0.0]
    monkeypatch.setattr(mod.time, "time", lambda: t[0])
    c = mod.CooldownCache(10)
    for i in range(1001):
        t[0] = 100 + i * 0.001
        c.check_and_set(f"k{i}")
    t[0] = 1000.0                             # tudo vencido
    c.check_and_set("nova")
    for i in range(1001):
        c.check_and_set(f"x{i}")
    assert len(c._cache) <= 1002
