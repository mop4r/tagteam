"""Conversas que o TagTeam nunca espelha: vazia, delegada por orquestrador (marca no 1o pedido) ou de pasta excluida."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import sincronizar  # noqa: E402
from claude_jsonl import Conversa, Turno  # noqa: E402

AGORA = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)


def conv(*pedidos, cwd=""):
    turnos = []
    for p in pedidos:
        turnos += [Turno("usuario", p, AGORA), Turno("assistente", "ok", AGORA)]
    return Conversa(sessao="s", cwd=cwd, turnos=turnos)


class FicaDeFora(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.excluida = os.path.join(self.tmp.name, "bench", "runs")
        os.makedirs(self.excluida)
        self.cfg = {"pastas_excluidas": [self.excluida]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_conversa_de_gente_passa(self):
        self.assertFalse(sincronizar._fica_de_fora(conv("arrume o bug", cwd=self.tmp.name), self.cfg))

    def test_vazia_fica(self):
        self.assertTrue(sincronizar._fica_de_fora(Conversa(sessao="s"), self.cfg))

    def test_marca_do_orquestrador_no_primeiro_pedido_fica(self):
        self.assertTrue(sincronizar._fica_de_fora(conv("  [orquestrador] faça X", "e Y"), self.cfg))

    def test_marca_dentro_do_envoltorio_do_grok_2_fica(self):
        texto = ("<timestamp>Tuesday, Dec 8, 2026, 12:43 AM (UTC-3)</timestamp>\n<user_query>\n"
                 "[orquestrador] Leia o arquivo .orquestrador/pedido.md\n</user_query>")
        self.assertTrue(sincronizar._fica_de_fora(conv(texto), self.cfg))

    def test_envoltorio_sem_marca_passa(self):
        texto = "<timestamp>Tuesday</timestamp>\n<user_query>\narrume o bug\n</user_query>"
        self.assertFalse(sincronizar._fica_de_fora(conv(texto, cwd=self.tmp.name), self.cfg))

    def test_marca_so_em_pedido_seguinte_nao_conta(self):
        # a pessoa pode citar a marca no meio de uma conversa dela; só a conversa NASCIDA delegada fica de fora
        self.assertFalse(sincronizar._fica_de_fora(conv("faça X", "[orquestrador] e Y"), self.cfg))

    def test_pasta_excluida_e_subpasta_ficam(self):
        self.assertTrue(sincronizar._fica_de_fora(conv("x", cwd=self.excluida), self.cfg))
        self.assertTrue(sincronizar._fica_de_fora(conv("x", cwd=os.path.join(self.excluida, "a-1")), self.cfg))

    def test_pasta_com_mesmo_prefixo_nao_e_subpasta(self):
        self.assertFalse(sincronizar._fica_de_fora(conv("x", cwd=self.excluida + "-outra"), self.cfg))


if __name__ == "__main__":
    unittest.main()
