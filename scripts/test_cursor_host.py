"""App do Cursor 3.32+ (agent host): leitura das sessoes, registro de migracao e a raiz que o TagTeam grava no
state.vscdb para o app migrar. Tudo numa pasta temporaria (TAGTEAM_CURSOR_HOST_DIR, TAGTEAM_CURSOR_APP_DB)."""
import base64
import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import cursor  # noqa: E402
import cursor_app  # noqa: E402
import cursor_host  # noqa: E402
import pb  # noqa: E402
from test_cursor import CWD, MOLDE, conversa  # noqa: E402

SID = "1d68db94-c880-5e05-81b2-88e64f25abe1"


def sessao_host(sid, conv, titulo="Titulo", origem="migrated-from-renderer-cas", arquivada=False):
    """Sessao como o agent host grava: os blocos do agente, os turnos em agentHost:turns e o ultimo no lastTurn."""
    blobs, raiz, criada, atualizada, _n = cursor.montar_blobs(conv, CWD, MOLDE, b"file:///c:/w")
    embrulhos = [v.hex() for c, t, v in pb.ler(blobs[raiz]) if c == 8 and t == 2]
    cab = {"version": 1, "promptPrefix": [], "body": [0, 0], "turns": [0, max(len(embrulhos) - 1, 0)],
           "archives": [0, 0], "summarySlot": [], "lastTurn": embrulhos[-1] if embrulhos else ""}
    js = json.dumps(cab).encode()
    nova_raiz = struct.pack("<I", len(js)) + js + pb.gravar([[22, 2, b"ide"]])
    import hashlib
    raiz_id = hashlib.sha256(nova_raiz).hexdigest()
    pasta = os.path.join(cursor_host.pasta_sessoes(), sid)
    os.makedirs(pasta, exist_ok=True)
    db = sqlite3.connect(os.path.join(pasta, "session.sqlite"))
    db.execute("create table if not exists cursorDiskKV (key text unique on conflict replace, value blob)")
    db.execute("create table if not exists ItemTable (key text unique on conflict replace, value blob)")
    db.executemany("insert into cursorDiskKV values (?, ?)",
                   [("agentKv:blob:" + h, sqlite3.Binary(b)) for h, b in {**blobs, raiz_id: nova_raiz}.items()])
    db.executemany("insert into cursorDiskKV values (?, ?)",
                   [(f"agentHost:turns:{i:012d}", sqlite3.Binary(bytes.fromhex(h))) for i, h in enumerate(embrulhos[:-1])])
    db.commit()
    db.close()
    with open(os.path.join(pasta, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"schemaVersion": 1, "sessionId": sid, "origin": origem, "createdAtMs": criada,
                   "updatedAtMs": atualizada, "title": titulo, "isArchived": arquivada,
                   "workspacePaths": ["c:\\w"], "latestRootBlobIdHex": raiz_id}, f)
    return pasta


class Base(unittest.TestCase):
    def setUp(self):
        self.raiz = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.raiz, True)
        self.db = os.path.join(self.raiz, "app", "state.vscdb")
        os.makedirs(os.path.dirname(self.db))
        p = mock.patch.dict(os.environ, {"TAGTEAM_CURSOR_HOST_DIR": os.path.join(self.raiz, "host"),
                                         "TAGTEAM_CURSOR_APP_DB": self.db})
        p.start()
        self.addCleanup(p.stop)

    def registro(self, left=(), held=()):
        d = {"targets": {"molten-local\x00pipe": {"held": {i: 1 for i in held}, "left": {i: 0 for i in left},
                                                  "reasons": {i: "listing:no-head" for i in left}, "pinBaseMs": 1}},
             "pinBases": {"pipe": 1}}
        with open(cursor_host.registro(), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def ler_registro(self):
        with open(cursor_host.registro(), encoding="utf-8") as f:
            return json.load(f)


class TestLeitura(Base):
    def test_le_os_turnos_em_ordem_com_o_ultimo_fora_da_lista(self):
        self.assertFalse(cursor_host.existe())
        sessao_host(SID, conversa(["um", "dois", "tres"]), titulo="Minha")
        self.assertTrue(cursor_host.existe())
        conv, assin, perguntas = cursor_host.ler(SID)
        self.assertEqual([(t.papel, t.texto) for t in conv.turnos],
                         [("usuario", "um"), ("assistente", "r:um"), ("usuario", "dois"), ("assistente", "r:dois"),
                          ("usuario", "tres"), ("assistente", "r:tres")])
        self.assertEqual((conv.titulo, conv.cwd, perguntas), ("Minha", "c:\\w", 3))
        sessao_host(SID, conversa(["um", "dois", "tres", "quatro"]), titulo="Minha")
        _c, assin2, perguntas2 = cursor_host.ler(SID)
        self.assertNotEqual(assin, assin2)                    # andou: a assinatura muda
        self.assertEqual(perguntas2, 4)

    def test_uma_pergunta_so_vem_pelo_last_turn(self):
        sessao_host(SID, conversa(["sozinha"]))
        self.assertEqual(cursor_host.ler(SID)[2], 1)

    def test_lista_arquivada_e_id_invalido(self):
        sessao_host(SID, conversa(["a"]))
        outra = "2f68c782-98fc-4fd7-8eee-7139b28359ef"
        sessao_host(outra, conversa(["b"]), arquivada=True)
        os.makedirs(os.path.join(cursor_host.pasta_sessoes(), "nao-e-id"))
        self.assertEqual([s for s, _m in cursor_host.sessoes()], [SID])
        with self.assertRaises(ValueError):
            cursor_host.apagar("../fora")
        with self.assertRaises(ValueError):
            cursor_host.ler("00000000-0000-0000-0000-000000000000")

    def test_cabecalho_da_raiz_invalido_recusa(self):
        with self.assertRaises(ValueError):
            cursor_host._cabecalho(b"\xff\xff\xff\x7f{}")
        with self.assertRaises(ValueError):
            cursor_host._ids_dos_turnos({"turns": [5, 1]}, None)


class TestRegistro(Base):
    def test_liberar_tira_so_os_pedidos_e_ja_vista_le_o_held(self):
        a, b = SID, "2f68c782-98fc-4fd7-8eee-7139b28359ef"
        self.registro(left=[a, b], held=["3f1a8c52-7d0e-4b8e-9c41-5b2f6a7d9e10"])
        self.assertEqual(cursor_host.liberar([a, "../x"]), 1)
        t = next(iter(self.ler_registro()["targets"].values()))
        self.assertEqual((list(t["left"]), list(t["reasons"])), ([b], [b]))
        self.assertEqual(t["pinBaseMs"], 1)                    # o resto do registro fica
        self.assertTrue(cursor_host.ja_vista("3f1a8c52-7d0e-4b8e-9c41-5b2f6a7d9e10"))
        self.assertFalse(cursor_host.ja_vista(a))
        self.assertEqual(cursor_host.liberar([a]), 0)          # ja saiu: nao regrava

    def test_sem_registro_ou_invalido_nao_faz_nada(self):
        self.assertEqual(cursor_host.liberar([SID]), 0)
        with open(cursor_host.registro(), "w") as f:
            f.write("[1, 2]")
        self.assertEqual(cursor_host.liberar([SID]), 0)
        self.assertFalse(cursor_host.ja_vista(SID))


class TestRaizNoBancoAntigo(Base):
    def test_conversation_state_aponta_para_blocos_gravados(self):
        from test_cursor_app import IDENT, WID, banco
        os.remove(self.db) if os.path.exists(self.db) else None
        banco(self.db)
        c = sqlite3.connect(self.db)
        self.addCleanup(c.close)
        cid = cursor_app.id_para_sessao("s1")
        conv = conversa(["oi", "tudo bem?"])
        cursor_app.gravar(c, conv, cid, WID, IDENT, cursor_app.achar_molde(c), 1, molde_cli=MOLDE, cwd=CWD)
        self.assertTrue(cursor_app.tem_raiz(c, cid))
        estado = json.loads(c.execute("select value from cursorDiskKV where key = ?",
                                      (f"composerData:{cid}",)).fetchone()[0])["conversationState"]
        self.assertTrue(estado.startswith("~"))
        raiz = base64.b64decode(estado[1:])
        blocos = {k[len("agentKv:blob:"):]: bytes(v) for k, v in c.execute(
            "select key, value from cursorDiskKV where key like 'agentKv:blob:%'")}
        refs = [v.hex() for campo, t, v in pb.ler(raiz) if campo in (1, 8) and t == 2]
        self.assertTrue(refs and all(r in blocos for r in refs))          # nada que o app nao ache (refused:closure)
        self.assertEqual(pb.obter(raiz, [9]), b"file:///" + CWD.replace("\\", "/").encode())
        turnos = [v.hex() for campo, t, v in pb.ler(raiz) if campo == 8 and t == 2]
        brutos = [t for r in turnos for c2, ti, t in pb.ler(blocos[r]) if c2 == 1 and ti == 2]
        self.assertEqual([x.texto for x in cursor.turnos_dos_brutos(brutos, blocos, None)],
                         ["oi", "r:oi", "tudo bem?", "r:tudo bem?"])
        cursor_app.gravar(c, conversa(["so uma"]), cid, WID, IDENT, cursor_app.achar_molde(c), 2)
        self.assertFalse(cursor_app.tem_raiz(c, cid))                     # sem molde do CLI: como antes


if __name__ == "__main__":
    unittest.main()
