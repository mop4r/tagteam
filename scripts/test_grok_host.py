"""Grok CLI 2.x (agent host em ~/.grok/agent-host): leitura das sessoes e o caminho Grok <-> Claude com elas.
Tudo em pasta temporaria (grok.base trocado; TAGTEAM_GROK_HOST_DIR nos testes so de leitura)."""
import collections
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import claude_jsonl  # noqa: E402
import cursor  # noqa: E402
import grok  # noqa: E402
import grok_host  # noqa: E402
import para_claude  # noqa: E402
import sincronizar  # noqa: E402
from test_cursor import MOLDE, conversa, nativa  # noqa: E402
from test_linhagem import CWD, args, escrever_claude  # noqa: E402

SID = "3a0e3c1e-1f7b-4c55-9d43-6c1d2b7e9a10"


def sessao_host(sid, conv, titulo=None, origem="host-native", arquivada=False, vazia=False, listagem=None):
    """Sessao como o Grok 2.x grava: os blocos do agente no cursorDiskKV e a raiz do formato do CLI (campo 8)."""
    blobs, raiz, criada, atualizada, _n = cursor.montar_blobs(conv, conv.cwd, MOLDE, b"file:///c:/w")
    pasta = os.path.join(grok_host.pasta_sessoes(), sid)
    os.makedirs(pasta, exist_ok=True)
    db = sqlite3.connect(os.path.join(pasta, "session.sqlite"))
    db.execute("create table if not exists cursorDiskKV (key text unique on conflict replace, value blob)")
    db.execute("create table if not exists ItemTable (key text unique on conflict replace, value blob)")
    db.executemany("insert into cursorDiskKV values (?, ?)",
                   [("agentKv:blob:" + h, sqlite3.Binary(b)) for h, b in blobs.items()])
    if listagem:
        db.execute("insert into ItemTable values ('agentHost:listingProjection', ?)", (json.dumps({"title": listagem}),))
    db.commit()
    db.close()
    meta = {"schemaVersion": 1, "sessionId": sid, "origin": origem, "createdAtMs": criada, "updatedAtMs": atualizada,
            "isArchived": arquivada, "workspacePaths": [conv.cwd],
            "latestRootBlobIdHex": grok_host.VAZIA if vazia else raiz}
    if titulo:
        meta["title"] = titulo
    with open(os.path.join(pasta, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return pasta


def lease(sid, pid=4242):
    os.makedirs(os.path.join(grok_host.pasta(), "session-leases"), exist_ok=True)
    with open(os.path.join(grok_host.pasta(), "session-leases", sid + ".lock"), "w", encoding="utf-8") as f:
        f.write(f"{pid}\nC:\\x\\daemon-{pid}.sock\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.raiz = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.raiz, True)
        p = mock.patch.object(grok, "base", lambda: os.path.join(self.raiz, ".grok"))
        p.start()
        self.addCleanup(p.stop)
        os.makedirs(os.path.join(self.raiz, ".grok", "sessions"))


class TestLeitor(Base):
    def test_le_turnos_titulo_e_pasta(self):
        self.assertFalse(grok_host.existe())
        sessao_host(SID, conversa(["um", "dois"]), titulo="Minha")
        self.assertTrue(grok_host.existe())
        conv, assin, perguntas = grok_host.ler(SID)
        self.assertEqual([(t.papel, t.texto) for t in conv.turnos],
                         [("usuario", "um"), ("assistente", "r:um"), ("usuario", "dois"), ("assistente", "r:dois")])
        self.assertEqual((conv.titulo, conv.cwd, perguntas), ("Minha", CWD, 2))
        self.assertEqual(assin, grok_host.marca(grok_host.meta(SID)))

    def test_titulo_vem_da_listagem_quando_o_meta_nao_tem(self):
        sessao_host(SID, conversa(["um"]), listagem="Da listagem")
        self.assertEqual(grok_host.ler(SID)[0].titulo, "Da listagem")
        sessao_host(SID, conversa(["primeira linha\nsegunda"]))
        with sqlite3.connect(os.path.join(grok_host.pasta_sessoes(), SID, "session.sqlite")) as db:
            db.execute("delete from ItemTable")
        self.assertEqual(grok_host.ler(SID)[0].titulo, "primeira linha")

    def test_vazia_arquivada_e_id_invalido_ficam_fora(self):
        outra, terceira = "4b1f4d2f-2a8c-4d66-8e54-7d2e3c8f0b21", "5c2a5e3a-3b9d-4e77-9f65-8e3f4d9a1c32"
        sessao_host(SID, conversa(["um"]))
        sessao_host(outra, conversa(["x"]), vazia=True)
        sessao_host(terceira, conversa(["y"]), arquivada=True)
        os.makedirs(os.path.join(grok_host.pasta_sessoes(), "nao-e-id"))
        self.assertEqual([s for s, _m in grok_host.sessoes()], [SID])
        self.assertTrue(grok_host.tem(outra))                  # existe (o Claude -> Grok precisa saber)
        self.assertEqual(grok_host.ler(outra)[0].turnos, [])
        with self.assertRaises(ValueError):
            grok_host.meta("../fora") or grok_host.ler("../fora")

    def test_depois_da_pergunta_conta_perguntas_e_nao_turnos(self):
        turnos = conversa(["a", "b", "c"]).turnos
        self.assertEqual([t.texto for t in grok_host.depois_da_pergunta(turnos, 1)], ["b", "r:b", "c", "r:c"])
        self.assertEqual(grok_host.depois_da_pergunta(turnos, 3), [])
        self.assertEqual(len(grok_host.depois_da_pergunta(turnos, 0)), 6)

    def test_aberta_pelo_lease(self):
        sessao_host(SID, conversa(["um"]))
        self.assertFalse(grok_host.aberta(SID, vivo=lambda _p: True))     # sem lease
        lease(SID)
        self.assertTrue(grok_host.aberta(SID, vivo=lambda p: p == 4242))
        self.assertFalse(grok_host.aberta(SID, vivo=lambda _p: False))    # processo ja saiu
        with open(os.path.join(grok_host.pasta(), "session-leases", SID + ".lock"), "w", encoding="utf-8") as f:
            f.write("lixo")
        self.assertTrue(grok_host.aberta(SID, vivo=lambda _p: False))     # nao se le: na duvida, aberta

    def test_apagar_recusa_aberta_e_leva_lease_e_transcript(self):
        sessao_host(SID, conversa(["um"]))
        transcript = os.path.join(grok_host.pasta(), "projects", "C-w", "agent-transcripts", SID)
        os.makedirs(transcript)
        lease(SID)
        with mock.patch.object(grok_host, "_vivo", lambda _p: True):
            self.assertFalse(grok_host.apagar(SID))
        self.assertTrue(grok_host.tem(SID))
        with mock.patch.object(grok_host, "_vivo", lambda _p: False):
            self.assertTrue(grok_host.apagar(SID))
        self.assertFalse(grok_host.tem(SID))
        self.assertFalse(os.path.exists(transcript))
        self.assertFalse(os.path.exists(os.path.join(grok_host.pasta(), "session-leases", SID + ".lock")))

    def test_cursor_unificado_pelo_lancador_e_pelo_agent_host(self):
        lancador = os.path.join(self.raiz, "cursor-agent.cmd")
        with open(lancador, "w", encoding="utf-8") as f:
            f.write('@echo off\r\n"C:\\x\\.grok\\bin\\agent-host.exe" %*\r\n')
        self.assertFalse(grok_host.cursor_unificado(lancador))           # sem agent host do Grok
        sessao_host(SID, conversa(["um"]))
        self.assertTrue(grok_host.cursor_unificado(lancador))
        with open(lancador, "w", encoding="utf-8") as f:
            f.write('@echo off\r\n"%~dp0versions\\x\\cursor-agent.cmd" %*\r\n')
        self.assertFalse(grok_host.cursor_unificado(lancador))
        self.assertFalse(grok_host.cursor_unificado(os.path.join(self.raiz, "nao-existe.cmd")))


class BaseFluxo(Base):
    """Grok 2.x <-> Claude pela rodada de verdade (sincronizar), com o Claude e o Grok numa pasta temporaria."""

    def setUp(self):
        super().setUp()
        self.projetos = os.path.join(self.raiz, "projects")
        for p in (mock.patch.object(sincronizar, "PROJETOS", self.projetos),
                  mock.patch.object(sincronizar, "PASTA_ESTADO", self.raiz),
                  mock.patch.object(sincronizar, "ESTADO", os.path.join(self.raiz, "estado.json")),
                  mock.patch.object(sincronizar, "cwd_local", lambda c: c),
                  mock.patch.object(sincronizar.config, "carregar", lambda: {}),
                  mock.patch.object(para_claude, "projetos_claude", lambda: self.projetos),
                  mock.patch.object(para_claude, "versao_claude", lambda: "2.1.0"),
                  mock.patch.object(grok_host, "_vivo", lambda _p: False)):
            p.start()
            self.addCleanup(p.stop)
        self.sessao = "22222222-2222-4222-8222-222222222222"
        self.arq = os.path.join(self.projetos, "C--w", self.sessao + ".jsonl")
        escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude")], titulo="Unica")
        self.estado = sincronizar.ler_estado()

    def rodar(self, fn, *extra, **kw):
        cont = collections.Counter()
        with mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            fn(args(**kw), self.estado, cont, *extra)
        return cont

    def perguntas_claude(self, sessao=None):
        sessao = sessao or self.sessao
        return [t.texto for t in claude_jsonl.ler_conversa(para_claude.achar_sessao(sessao), sessao).turnos
                if t.papel == "usuario"]

    def sessoes_claude(self):
        return sorted(os.path.basename(p)[:-6] for p in sincronizar._sessoes_do_claude())

    def copia_migrada(self, perguntas):
        """O Claude grava a copia no Grok 1.x (~/.grok/sessions) e o CLI novo a migra com o mesmo id."""
        self.assertEqual(self.rodar(sincronizar.para_grok)["c>g criadas"], 1)
        gid = self.estado["importadas_grok"][self.sessao]["id"]
        sessao_host(gid, conversa(perguntas, cwd=CWD), titulo="Unica", origem="migrated-from-renderer-cas")
        return gid



class TestFluxo(BaseFluxo):
    def test_nativa_vira_grok_no_claude_e_depois_so_acrescenta(self):
        sessao_host(SID, conversa(["no grok novo"], cwd=CWD), titulo="Do Grok")
        novas = set()
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, novas)["g>c criadas"], 1)
        self.assertEqual(len(novas), 1)
        nova = novas.pop()
        self.assertEqual(self.perguntas_claude(nova), ["no grok novo"])
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c iguais"], 1)   # nada andou
        sessao_host(SID, conversa(["no grok novo", "segunda"], cwd=CWD), titulo="Do Grok")
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c atualizadas"], 1)
        self.assertEqual(self.perguntas_claude(nova), ["no grok novo", "segunda"])
        self.assertEqual(self.sessoes_claude(), sorted([self.sessao, nova]))   # uma conversa so

    def test_hook_com_o_id_traz_so_aquela(self):
        sessao_host(SID, conversa(["esta"], cwd=CWD))
        sessao_host("6d3b6f4b-4cae-4f88-a076-9f4a5eab2d43", conversa(["outra"], cwd=CWD))
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set(), grok=SID)["g>c criadas"], 1)

    def test_vazia_e_de_pasta_excluida_nao_vao(self):
        sessao_host(SID, conversa(["oi"], cwd=CWD), vazia=True)
        excluida = os.path.join(self.raiz, "bench")
        sessao_host("6d3b6f4b-4cae-4f88-a076-9f4a5eab2d43", conversa(["tarefa"], cwd=excluida))
        with mock.patch.object(sincronizar.config, "carregar", lambda: {"pastas_excluidas": [excluida]}):
            c = self.rodar(sincronizar.grok_para_claude, set())
        self.assertEqual((c["g>c criadas"], c["g>c vazias"]), (0, 1))
        self.assertEqual(self.sessoes_claude(), [self.sessao])

    def test_copia_migrada_sem_pergunta_nova_e_espelho(self):
        self.copia_migrada(["oi claude"])
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c espelhos"], 1)
        self.assertEqual(self.sessoes_claude(), [self.sessao])

    def test_copia_migrada_continuada_entra_no_fim_da_mesma_conversa(self):
        self.copia_migrada(["oi claude", "continuei no grok"])
        novas = set()
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, novas)["g>c atualizadas"], 1)
        self.assertEqual(novas, {self.sessao})
        self.assertEqual(self.perguntas_claude(), ["oi claude", "continuei no grok"])
        self.assertEqual(self.sessoes_claude(), [self.sessao])
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c iguais"], 1)   # nao repete

    def test_retrato_velho_nao_duplica_e_sai_quando_o_claude_regrava(self):
        gid = self.copia_migrada(["oi claude"])
        escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude"), ("depois no claude", "ok")],
                        titulo="Unica", minuto_base=5)
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c espelhos"], 1)
        self.assertEqual(self.rodar(sincronizar.para_grok)["c>g atualizadas"], 1)
        self.assertFalse(grok_host.tem(gid))                              # o CLI novo abre a versao nova
        novo = self.estado["importadas_grok"][self.sessao]["id"]
        self.assertNotEqual(novo, gid)
        self.assertEqual(len(grok.sessoes()), 1)

    def test_claude_nao_regrava_por_cima_de_continuada_nem_de_aberta(self):
        gid = self.copia_migrada(["oi claude", "continuei no grok"])
        escrever_claude(self.arq, self.sessao, [("oi claude", "ola do claude"), ("depois no claude", "ok")],
                        titulo="Unica", minuto_base=5)
        self.assertEqual(self.rodar(sincronizar.para_grok)["c>g continuadas_no_grok"], 1)
        self.assertTrue(grok_host.tem(gid))
        sessao_host(gid, conversa(["oi claude"], cwd=CWD), titulo="Unica", origem="migrated-from-renderer-cas")
        lease(gid)
        with mock.patch.object(grok_host, "_vivo", lambda _p: True):
            self.assertEqual(self.rodar(sincronizar.para_grok)["c>g grok_aberto"], 1)
        self.assertTrue(grok_host.tem(gid))

    def test_nativa_do_grok_1_que_migrou_so_traz_o_que_e_novo(self):
        gid = "7e4c7a5c-5dbf-4a99-b187-a05b6fbc3e54"
        sessao = para_claude.id_sessao(gid, 0, "grok")
        arq = os.path.join(self.projetos, "C--w", sessao + ".jsonl")
        escrever_claude(arq, sessao, [("do grok 1", "r1"), ("mais uma", "r2")], titulo="[Grok] velha")
        self.estado["exportadas_grok"][gid] = {"sessao": sessao, "versao": 0, "assinatura": "10:1", "turnos": 9,
                                               "marca_claude": [0, 0]}
        sessao_host(gid, conversa(["do grok 1", "mais uma", "no 2.x"], cwd=CWD), origem="migrated-from-renderer-cas")
        self.assertEqual(self.rodar(sincronizar.grok_para_claude, set())["g>c atualizadas"], 1)
        self.assertEqual(self.perguntas_claude(sessao), ["do grok 1", "mais uma", "no 2.x"])
        self.assertTrue(self.estado["exportadas_grok"][gid]["host"])

    def test_laco_antigo_pula_a_que_migrou(self):
        gid = self.copia_migrada(["oi claude", "continuei no grok"])
        with mock.patch.object(sincronizar, "_grok_host_para_claude", lambda _ctx: None):
            c = self.rodar(sincronizar.grok_para_claude, set())
        self.assertEqual(sum(c.values()), 0)                              # a copia antiga nem foi olhada
        self.assertTrue(grok_host.tem(gid))

    def test_cursor_unificado_nao_grava_no_cursor_cli(self):
        with mock.patch.dict(os.environ, {"TAGTEAM_CURSOR_HOME": os.path.join(self.raiz, "cursor")}), \
                mock.patch.object(grok_host, "cursor_unificado", lambda *_a: True):
            os.makedirs(cursor.pasta_chats())
            c = self.rodar(sincronizar._para_cursor_cli)
            self.assertEqual(c["c>u cli unificado com o grok"], 1)
            self.assertEqual(os.listdir(cursor.pasta_chats()), [])


class TestLimpaCursorUnificado(BaseFluxo):
    """Com o cursor-agent unificado ao Grok, as copias antigas do ~/.cursor/chats duplicam a lista do CLI e nao abrem:
    a rodada completa tira as que ja estao no Claude e no Grok, e so elas."""

    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"TAGTEAM_CURSOR_HOME": os.path.join(self.raiz, "cursor")})
        p.start()
        self.addCleanup(p.stop)
        self.unificado = True
        p = mock.patch.object(grok_host, "cursor_unificado", lambda *_a: self.unificado)
        p.start()
        self.addCleanup(p.stop)
        self.assertEqual(self.rodar(sincronizar.para_grok)["c>g criadas"], 1)    # a copia do Grok ja existe

    def copia_cursor(self, sessao, perguntas=("oi claude",), turnos_da_marca=None):
        aid = cursor.id_para_sessao(sessao)
        pasta = cursor.gravar_conversa(conversa(list(perguntas), cwd=CWD), CWD, MOLDE, aid, "Unica",
                                       {"fonte": "claude:" + sessao})
        if turnos_da_marca is not None:                   # continuada no Cursor depois da copia
            db = sqlite3.connect(os.path.join(pasta, "store.db"))
            db.execute("update meta set value = ? where key = ?",
                       (json.dumps({"fonte": "claude:" + sessao, "turnos": turnos_da_marca}), cursor.MARCA))
            db.commit()
            db.close()
        self.estado["importadas_cursor"][sessao] = {"id": aid, "versao": 0, "pasta": pasta}
        return pasta

    def test_apaga_a_copia_que_ja_esta_no_claude_e_no_grok(self):
        pasta = self.copia_cursor(self.sessao)
        c = self.rodar(sincronizar._para_cursor_cli)
        self.assertEqual(c["c>u copias antigas apagadas"], 1)
        self.assertFalse(os.path.exists(pasta))
        self.assertEqual(os.listdir(cursor.pasta_chats()), [])                # a pasta do grupo vazia sai junto
        self.assertNotIn(self.sessao, self.estado["importadas_cursor"])
        self.assertEqual(self.rodar(sincronizar._para_cursor_cli)["c>u copias antigas apagadas"], 0)

    def test_nativa_do_cursor_fica(self):
        pasta = nativa(["minha"], SID)
        self.rodar(sincronizar._para_cursor_cli)
        self.assertTrue(os.path.isdir(pasta))

    def test_sem_copia_no_grok_fica(self):
        shutil.rmtree(self.estado["importadas_grok"][self.sessao]["pasta"])
        pasta = self.copia_cursor(self.sessao)
        self.assertEqual(self.rodar(sincronizar._para_cursor_cli)["c>u copias antigas sem copia no grok"], 1)
        self.assertTrue(os.path.isdir(pasta))

    def test_sem_a_conversa_no_claude_fica(self):
        pasta = self.copia_cursor("33333333-3333-4333-8333-333333333333")
        self.rodar(sincronizar._para_cursor_cli)
        self.assertTrue(os.path.isdir(pasta))

    def test_continuada_no_cursor_e_nao_levada_ao_claude_fica(self):
        pasta = self.copia_cursor(self.sessao, ("oi claude", "continuei no cursor"), turnos_da_marca=1)
        self.assertEqual(self.rodar(sincronizar._para_cursor_cli)["c>u copias antigas continuadas"], 1)
        self.assertTrue(os.path.isdir(pasta))

    def test_continuada_ja_levada_ao_claude_sai(self):
        pasta = self.copia_cursor(self.sessao, ("oi claude", "continuei no cursor"), turnos_da_marca=1)
        self.estado["importadas_cursor"][self.sessao]["assin_sync"] = cursor.assinatura(pasta)
        self.assertEqual(self.rodar(sincronizar._para_cursor_cli)["c>u copias antigas apagadas"], 1)
        self.assertFalse(os.path.exists(pasta))

    def test_seco_so_conta(self):
        pasta = self.copia_cursor(self.sessao)
        self.assertEqual(self.rodar(sincronizar._para_cursor_cli, seco=True)["c>u copias antigas apagadas"], 1)
        self.assertTrue(os.path.isdir(pasta))
        self.assertIn(self.sessao, self.estado["importadas_cursor"])

    def test_rodada_de_uma_conversa_so_nao_limpa(self):
        pasta = self.copia_cursor(self.sessao)
        self.rodar(sincronizar._para_cursor_cli, sessao=self.sessao)
        self.assertTrue(os.path.isdir(pasta))

    def test_sem_cli_unificado_nada_sai(self):
        self.unificado = False
        pasta = self.copia_cursor(self.sessao)
        self.rodar(sincronizar._para_cursor_cli)
        self.assertTrue(os.path.isdir(pasta))


if __name__ == "__main__":
    unittest.main()
