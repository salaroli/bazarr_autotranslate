import json

from attempts import TranslationAttempts

H = 3600


class Relogio:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def novo(relogio, path=None, maximo=3, desiste=7 * 24 * H):
    return TranslationAttempts(H, maximo, desiste, path=path, clock=relogio)


def test_backoff_dobra_e_desiste_no_maximo():
    r = Relogio()
    a = novo(r)
    k = "m_1_pb"
    assert a.try_acquire(k)          # 1ª: na hora
    r.t += H - 1
    assert not a.try_acquire(k)      # antes de 1h
    r.t += 1
    assert a.try_acquire(k)          # 2ª: depois de 1h
    r.t += 2 * H - 1
    assert not a.try_acquire(k)      # antes de 2h
    r.t += 1
    assert a.try_acquire(k)          # 3ª: depois de 2h
    r.t += 6 * 24 * H
    assert not a.try_acquire(k)      # desistiu: nada por 7 dias
    r.t += 24 * H
    assert a.try_acquire(k)          # passou a desistência: recomeça


def test_poda_esquece_quem_saiu_do_wanted():
    r = Relogio()
    a = novo(r)
    a.try_acquire("m_1_pb")
    a.try_acquire("m_2_pb")
    a.try_acquire("s_1_pb")
    a.prune("m_", {"m_2_pb"})
    assert a.try_acquire("m_1_pb")       # esquecido = como novo
    assert not a.try_acquire("m_2_pb")   # ainda em backoff
    assert not a.try_acquire("s_1_pb")   # outro prefixo, intocado


def test_estado_sobrevive_a_restart(tmp_path):
    r = Relogio()
    p = tmp_path / "translation_attempts.json"
    novo(r, path=str(p)).try_acquire("m_1_pb")
    assert json.loads(p.read_text())["m_1_pb"]["n"] == 1
    assert not novo(r, path=str(p)).try_acquire("m_1_pb")


def test_arquivo_ilegivel_comeca_do_zero_sem_explodir(tmp_path, caplog):
    p = tmp_path / "translation_attempts.json"
    p.write_text("{isto não é json")
    a = novo(Relogio(), path=str(p))
    assert a.try_acquire("m_1_pb")
    assert "Could not read" in caplog.text


def test_ultima_tentativa_avisa_em_warning(caplog):
    r = Relogio()
    a = novo(r, maximo=2)
    a.try_acquire("m_1_pb", label="Filme")
    r.t += H
    a.try_acquire("m_1_pb", label="Filme")
    assert any(rec.levelname == "WARNING" and "Filme" in rec.message for rec in caplog.records)
