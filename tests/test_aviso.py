from attempts import TranslationAttempts
from main import giveup_message
from notify import Discord

H = 3600


class Relogio:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def esgota(r, a, k="m_1_pb", label="Filme.en.srt -> pb"):
    a.try_acquire(k, label)
    r.t += H
    a.try_acquire(k, label)
    r.t += 2 * H
    a.try_acquire(k, label)          # 3ª e última


def test_avisa_uma_vez_quando_a_desistencia_se_confirma():
    r, avisos = Relogio(), []
    a = TranslationAttempts(H, 3, 7 * 24 * H, clock=r, on_giveup=lambda *x: avisos.append(x))
    esgota(r, a)
    r.t += 4 * H - 1
    a.try_acquire("m_1_pb")
    assert avisos == []              # a última ainda está no prazo dela
    r.t += 1
    a.try_acquire("m_1_pb")
    assert avisos == [("Filme.en.srt -> pb", 3, 7.0)]
    for _ in range(50):              # scans seguintes: nada de repetir
        r.t += 300
        a.try_acquire("m_1_pb")
    assert len(avisos) == 1


def test_novo_ciclo_avisa_de_novo(tmp_path):
    r, avisos = Relogio(), []
    p = str(tmp_path / "a.json")
    a = TranslationAttempts(H, 3, 7 * 24 * H, path=p, clock=r, on_giveup=lambda *x: avisos.append(x))
    esgota(r, a)
    r.t += 4 * H
    a.try_acquire("m_1_pb")
    # restart no meio: o flag persiste, não reavisa
    a = TranslationAttempts(H, 3, 7 * 24 * H, path=p, clock=r, on_giveup=lambda *x: avisos.append(x))
    r.t += 300
    a.try_acquire("m_1_pb")
    assert len(avisos) == 1
    r.t += 7 * 24 * H                # reabre, falha de novo as 3
    esgota(r, a)
    r.t += 4 * H
    a.try_acquire("m_1_pb")
    assert len(avisos) == 2


def test_traduzida_na_ultima_tentativa_nao_avisa():
    r, avisos = Relogio(), []
    a = TranslationAttempts(H, 3, 7 * 24 * H, clock=r, on_giveup=lambda *x: avisos.append(x))
    esgota(r, a)
    a.prune("m_", set())             # saiu do wanted: traduziu
    r.t += 5 * H
    a.try_acquire("m_1_pb")
    assert avisos == []


def test_callback_que_explode_nao_derruba():
    r = Relogio()

    def explode(*_):
        raise RuntimeError("discord fora")

    a = TranslationAttempts(H, 3, 7 * 24 * H, clock=r, on_giveup=explode)
    esgota(r, a)
    r.t += 4 * H
    assert a.try_acquire("m_1_pb") is False


def test_discord_sem_webhook_so_loga():
    chamadas = []
    assert Discord(None, post=lambda *a: chamadas.append(a) or 204).send("x") is False
    assert chamadas == []


def test_discord_manda_user_agent_e_trata_erro():
    assert Discord("http://hook", post=lambda u, p: 204).send("oi") is True
    assert Discord("http://hook", post=lambda u, p: 403).send("oi") is False

    def cai(*_):
        raise OSError("rede")

    assert Discord("http://hook", post=cai).send("oi") is False


def test_mensagem_diz_o_que_e_onde_olhar():
    m = giveup_message("Filme.en.srt -> pb", 3, 7.0)
    assert "Filme.en.srt -> pb" in m and "3 tentativas" in m and "7 dias" in m


def test_httpx_nao_loga_a_url_do_webhook(caplog):
    import logging

    from main import quiet_http_loggers

    quiet_http_loggers()
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("httpx").info('HTTP Request: POST https://discord.com/api/webhooks/1/SEGREDO "204"')
    assert "SEGREDO" not in caplog.text
