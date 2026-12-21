"""Copia antiga (ja substituida por versao nova) continuada na outra IA: os turnos novos entram uma vez so no fim da
conversa original do Claude, na pasta onde ela esta. Antes cada rodada reanexava tudo desde a importacao (21/12/2026)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import claude_jsonl
import codex
import para_claude
import sincronizar
import test_linhagem as tl
from claude_jsonl import Conversa, Turno

T0 = tl.T0


class _Base(tl.TestLinhagemMultiHop):
    """So o setUp e os ajudantes do teste de linhagem, sem rodar os testes dele de novo."""


for _n in [n for n in dir(tl.TestLinhagemMultiHop) if n.startswith("test_")]:
    setattr(_Base, _n, None)


class TestCopiaAntigaAntigravity(_Base):

    def textos(self):
        return [t.texto for t in claude_jsonl.ler_conversa(self.arq, self.sessao).turnos]

    def test_copia_antiga_continuada_entra_uma_vez_e_nao_mexe_no_registro_da_atual(self):
        estado = sincronizar.ler_estado()
        self.rodar(sincronizar.para_antigravity, estado)
        v0 = estado["importadas"]["antigravity-cli"][self.sessao]["cascade"]
        tl.acrescentar_no_antigravity(self.agy_cli, v0, self.molde_agy, [("agy 1", "r1")], minuto_base=5)
        self.rodar(sincronizar.para_claude_, estado, set())
        # a copia anda de novo e o Claude tambem: versao nova ao lado, a antiga fica
        tl.acrescentar_no_antigravity(self.agy_cli, v0, self.molde_agy, [("agy 2", "r2")], minuto_base=7)
        tl.escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude"), ("agy 1", "r1"), ("no claude", "rc")],
                           titulo="Unica", minuto_base=8)
        self.rodar(sincronizar.para_antigravity, estado)
        atual = estado["importadas"]["antigravity-cli"][self.sessao]
        self.assertNotEqual(atual["cascade"], v0)
        antes_atual = dict(atual)
        for _ in range(3):
            self.rodar(sincronizar.para_claude_, estado, set())
        self.assertEqual(self.textos(), ["oi claude", "ola do claude", "agy 1", "r1", "no claude", "rc", "agy 2", "r2"])
        rec = estado["importadas"]["antigravity-cli"][self.sessao]
        self.assertEqual({k: rec.get(k) for k in ("cascade", "assin_sync", "ultimo_idx_sync", "passos_sync")},
                         {k: antes_atual.get(k) for k in ("cascade", "assin_sync", "ultimo_idx_sync", "passos_sync")})
        # continuou de novo na copia antiga: so o turno novo entra
        tl.acrescentar_no_antigravity(self.agy_cli, v0, self.molde_agy, [("agy 3", "r3")], minuto_base=20)
        for _ in range(2):
            self.rodar(sincronizar.para_claude_, estado, set())
        self.assertEqual(self.textos()[-4:], ["agy 2", "r2", "agy 3", "r3"])
        self.assertEqual(len(self.textos()), 10)
        self.assertEqual(self.sessoes_claude(), [self.sessao])


class TestCopiaAntigaCodex(_Base):

    TID1 = "01a2a000-0000-7000-8000-000000000011"
    TID2 = "01a2a000-0000-7000-8000-000000000022"

    def thread(self, tid, nativos):
        turnos = [{"id": "external-import-turn-1", "startedAt": int(T0.timestamp()), "status": "completed",
                   "items": [{"type": "userMessage", "content": [{"type": "text", "text": "oi claude"}]}]}]
        for i, (u, a) in enumerate(nativos):
            turnos.append({"id": f"01a2b000-0000-7000-8000-0000000000{i:02d}", "startedAt": int(T0.timestamp()) + 60 * (i + 2),
                           "status": "completed",
                           "items": [{"type": "userMessage", "content": [{"type": "text", "text": u}]},
                                     {"type": "agentMessage", "text": a}]})
        return {"id": tid, "name": "Unica", "cwd": tl.CWD, "createdAt": int(T0.timestamp()), "turns": turnos}

    def voltar(self, estado, threads, carimbo):
        with mock.patch.object(codex, "listar", return_value={t: {"updatedAt": carimbo} for t in threads}), \
                mock.patch.object(codex, "ler", side_effect=lambda _s, t: threads[t]):
            return self.rodar(sincronizar.codex_para_claude, estado, set(), mock.Mock())

    def textos(self):
        return [t.texto for t in claude_jsonl.ler_conversa(self.arq, self.sessao).turnos]

    def test_versao_antiga_continuada_no_codex_entra_no_fim_da_original(self):
        estado = sincronizar.ler_estado()
        st = tl.linhagem.marca_arquivo(self.arq)
        estado["importadas_codex"][self.sessao] = {
            "id": self.TID1, "versao": 0, "fonte_tamanho": st[0], "fonte_mtime": st[1], "turnos_claude": 2,
            "titulo": "Unica"}
        th1 = self.thread(self.TID1, [("codex 1", "x1")])
        self.voltar(estado, {self.TID1: th1}, 100)
        self.assertEqual(self.textos()[-2:], ["codex 1", "x1"])
        # o Claude anda e a copia tambem: o Codex ganha versao nova (TID2) e a antiga fica
        tl.escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude"), ("codex 1", "x1"), ("no claude", "rc")],
                           titulo="Unica", minuto_base=5)
        th1 = self.thread(self.TID1, [("codex 1", "x1"), ("codex 2", "x2")])
        with mock.patch.object(codex, "listar", return_value={self.TID1: {"updatedAt": 200}}), \
                mock.patch.object(codex, "ler", return_value=th1), \
                mock.patch.object(codex, "esquecer_registro"), \
                mock.patch.object(codex, "importar", side_effect=lambda _s, sess, a_cada_lote=None: (
                    {codex.normalizar(sess[0][0]): self.TID2}, {})):
            self.rodar(sincronizar.para_codex, estado, mock.Mock())
        self.assertEqual(estado["importadas_codex"][self.sessao]["id"], self.TID2)
        th2 = self.thread(self.TID2, [])
        th2["turns"][0]["id"] = "external-import-turn-9"
        for carimbo in (300, 301):
            self.voltar(estado, {self.TID1: th1, self.TID2: th2}, carimbo)
        self.assertEqual(self.sessoes_claude(), [self.sessao])
        self.assertEqual(self.textos(), ["oi claude", "ola do claude", "codex 1", "x1", "no claude", "rc", "codex 2", "x2"])
        # mais um turno na antiga: so ele entra
        th1 = self.thread(self.TID1, [("codex 1", "x1"), ("codex 2", "x2"), ("codex 3", "x3")])
        for carimbo in (400, 401):
            self.voltar(estado, {self.TID1: th1, self.TID2: th2}, carimbo)
        self.assertEqual(self.textos()[-4:], ["codex 2", "x2", "codex 3", "x3"])
        self.assertEqual(len(self.textos()), 10)
        self.assertEqual(estado["importadas_codex"][self.sessao]["id"], self.TID2)


class TestGravarNaPastaOndeEsta(unittest.TestCase):
    def test_sessao_que_ja_existe_e_regravada_onde_esta_e_nao_no_cwd(self):
        raiz = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, raiz, True)
        a, b = os.path.join(raiz, "C--a"), os.path.join(raiz, "C--b")
        conv = Conversa("x", turnos=[Turno("usuario", "oi", T0)])
        para_claude.gravar_sessao(conv, "s1", a, a, "2.1.0", "codex")
        conv2 = Conversa("x", turnos=[Turno("usuario", "oi", T0), Turno("assistente", "ola", T0)])
        destino = para_claude.gravar_sessao(conv2, "s1", b, b, "2.1.0", "codex")
        self.assertEqual(destino, os.path.join(a, "s1.jsonl"))
        self.assertFalse(os.path.exists(os.path.join(b, "s1.jsonl")))
        self.assertEqual(len(claude_jsonl.ler_conversa(destino, "s1").turnos), 2)


class TestTravaContraRepetido(unittest.TestCase):
    """Rodada que cai entre gravar a conversa e gravar o cursor: a seguinte manda os mesmos turnos de novo."""

    def test_mesmo_turno_com_mesma_hora_nao_entra_duas_vezes_mas_texto_repetido_em_outra_hora_entra(self):
        import linhagem
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as raiz:
            pasta = os.path.join(raiz, "C--w")
            conv = Conversa("x", turnos=[Turno("usuario", "oi", T0), Turno("assistente", "ola", T0)])
            arq = para_claude.gravar_sessao(conv, "s1", pasta, pasta, "2.1.0", "codex")
            t1 = T0 + timedelta(minutes=5)
            novos = [Turno("usuario", "continue", t1), Turno("assistente", "feito", t1)]
            with mock.patch.object(para_claude, "projetos_claude", lambda: raiz):
                self.assertEqual(linhagem.tentar_avancar_claude("s1", None, None, novos, "codex", "2.1.0")[0], "avancou")
                tam = os.path.getsize(arq)
                self.assertEqual(linhagem.tentar_avancar_claude("s1", None, None, novos, "codex", "2.1.0")[0], "sem_novos")
                self.assertEqual(os.path.getsize(arq), tam)
                t2 = T0 + timedelta(minutes=9)
                de_novo = novos + [Turno("usuario", "continue", t2), Turno("assistente", "feito", t2)]
                self.assertEqual(linhagem.tentar_avancar_claude("s1", None, None, de_novo, "codex", "2.1.0")[0], "avancou")
            self.assertEqual([t.texto for t in claude_jsonl.ler_conversa(arq, "s1").turnos],
                             ["oi", "ola", "continue", "feito", "continue", "feito"])


class TestCodexSemCursor(TestCopiaAntigaCodex):
    test_versao_antiga_continuada_no_codex_entra_no_fim_da_original = None

    def test_sem_cursor_pergunta_nova_antes_de_um_continue_repetido_nao_se_perde(self):
        estado = sincronizar.ler_estado()
        tl.escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude"), ("continue", "ok antigo")], titulo="Unica")
        estado["importadas_codex"][self.sessao] = {"id": self.TID2, "versao": 1, "fonte_tamanho": 1, "fonte_mtime": 1.0,
                                                   "turnos_claude": 4, "titulo": "Unica", "anteriores": [self.TID1]}
        th1 = self.thread(self.TID1, [("pergunta nova", "r nova"), ("continue", "r continue")])
        self.voltar(estado, {self.TID1: th1}, 500)
        self.assertEqual(self.textos()[-4:], ["pergunta nova", "r nova", "continue", "r continue"])
        self.assertEqual(self.sessoes_claude(), [self.sessao])


class TestTravaCasosDeBorda(unittest.TestCase):
    def setUp(self):
        import linhagem
        self.linhagem = linhagem
        self.raiz = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.raiz, True)
        pasta = os.path.join(self.raiz, "C--w")
        self.arq = para_claude.gravar_sessao(Conversa("x", turnos=[Turno("usuario", "oi", T0), Turno("assistente", "ola", T0)]),
                                             "s1", pasta, pasta, "2.1.0", "codex")
        p = mock.patch.object(para_claude, "projetos_claude", lambda: self.raiz)
        p.start()
        self.addCleanup(p.stop)

    def avancar(self, novos):
        return self.linhagem.tentar_avancar_claude("s1", None, None, novos, "codex", "2.1.0")[0]

    def textos(self):
        return [t.texto for t in claude_jsonl.ler_conversa(self.arq, "s1").turnos]

    def test_so_a_pergunta_tinha_entrado_a_resposta_entra(self):
        from datetime import timedelta
        t1 = T0 + timedelta(minutes=3)
        self.assertEqual(self.avancar([Turno("usuario", "pergunta", t1)]), "avancou")
        self.assertEqual(self.avancar([Turno("usuario", "pergunta", t1), Turno("assistente", "resposta", t1)]), "avancou")
        self.assertEqual(self.textos(), ["oi", "ola", "pergunta", "resposta"])

    def test_texto_longo_cortado_nao_entra_duas_vezes(self):
        from datetime import timedelta
        t1 = T0 + timedelta(minutes=4, microseconds=123456)
        longo = "palavra " * 20000
        novos = [Turno("usuario", longo, t1), Turno("assistente", "ok " * 20000, t1)]
        self.assertEqual(self.avancar(novos), "avancou")
        self.assertEqual(self.avancar(novos), "sem_novos")
        self.assertEqual(len(self.textos()), 4)

    def test_mesmo_texto_no_mesmo_segundo_em_outro_milissegundo_entra(self):
        from datetime import timedelta
        a = T0 + timedelta(minutes=6, milliseconds=50)
        b = T0 + timedelta(minutes=6, milliseconds=910)
        self.assertEqual(self.avancar([Turno("usuario", "continue", a), Turno("assistente", "r1", a)]), "avancou")
        self.assertEqual(self.avancar([Turno("usuario", "continue", b), Turno("assistente", "r2", b)]), "avancou")
        self.assertEqual(self.textos()[-4:], ["continue", "r1", "continue", "r2"])

    def test_fonte_sem_hora_por_mensagem_nao_perde_o_segundo_continue(self):
        from datetime import timedelta
        criada = T0 + timedelta(minutes=8)          # a fonte so tem a hora de criacao da conversa
        self.assertEqual(self.avancar([Turno("usuario", "faz x", criada), Turno("assistente", "fiz x", criada),
                                       Turno("usuario", "continue", criada), Turno("assistente", "r1", criada)]), "avancou")
        self.assertEqual(self.avancar([Turno("usuario", "continue", criada), Turno("assistente", "r2", criada)]), "avancou")
        self.assertEqual(self.textos()[-2:], ["continue", "r2"])


if __name__ == "__main__":
    unittest.main()
