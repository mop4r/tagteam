import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contas  # noqa: E402


def _escrever(caminho, texto):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)


def _ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def _symlink_ok(pasta):
    try:
        alvo = os.path.join(pasta, "alvo-teste")
        open(alvo, "w").close()
        os.symlink(alvo, alvo + "-link")
        os.remove(alvo + "-link")
        os.remove(alvo)
        return True
    except OSError:
        return False


class ComHome(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="contas-")
        self.log = []

    def tearDown(self):
        # juncoes primeiro (rmtree nao entra nelas, mas tirar antes deixa claro que o alvo fica)
        for raiz, pastas, arquivos in os.walk(self.home, topdown=True):
            for p in list(pastas):
                c = os.path.join(raiz, p)
                if contas._eh_link(c):
                    os.rmdir(c) if os.path.isdir(c) else os.remove(c)
                    pastas.remove(p)
        shutil.rmtree(self.home, ignore_errors=True)


class TestPastas(ComHome):
    def test_principal_primeiro_e_so_nome_exato(self):
        for nome in (".codex", ".codex-3", ".codex-2", ".codex-config", ".codex-10", ".codex-x2"):
            os.makedirs(os.path.join(self.home, nome))
        nomes = [os.path.basename(p) for p in contas.pastas("codex", self.home)]
        self.assertEqual(nomes, [".codex", ".codex-2", ".codex-3", ".codex-10"])

    def test_claude_nao_pega_pastas_parecidas(self):
        for nome in (".claude", ".claude-config-export", ".claude-hivemind", ".claude-2"):
            os.makedirs(os.path.join(self.home, nome))
        nomes = [os.path.basename(p) for p in contas.pastas("claude", self.home)]
        self.assertEqual(nomes, [".claude", ".claude-2"])

    def test_proxima_preenche_o_buraco(self):
        for nome in (".codex", ".codex-3"):
            os.makedirs(os.path.join(self.home, nome))
        self.assertEqual(os.path.basename(contas.proxima_pasta("codex", self.home)), ".codex-2")


class TestConfigCodex(unittest.TestCase):
    def test_troca_so_o_sandbox_do_windows(self):
        texto = 'model = "x"\n[windows]\nsandbox = "elevated"\nfoo = 1\n\n[features]\nsandbox = "fica"\n'
        novo = contas.config_codex_da_conta(texto, "unelevated")
        self.assertIn('[windows]\nsandbox = "unelevated"\nfoo = 1', novo)
        self.assertIn('[features]\nsandbox = "fica"', novo)
        self.assertNotIn('"elevated"', novo)

    def test_sem_secao_windows_acrescenta(self):
        novo = contas.config_codex_da_conta('model = "x"\n', "unelevated")
        self.assertTrue(novo.endswith('[windows]\nsandbox = "unelevated"\n'))


class TestSugerida(unittest.TestCase):
    def _c(self, logada=True, p5=None, p7=None):
        cota = {}
        if p5 is not None:
            cota["5h"] = (p5, None)
        if p7 is not None:
            cota["7d"] = (p7, None)
        return {"logada": logada, "cota": cota or None}

    def test_menor_uso_na_semana_e_pula_cheia(self):
        lista = [self._c(p5=10, p7=91), self._c(p5=100, p7=5), self._c(p5=50, p7=12), self._c(logada=False)]
        self.assertEqual(contas.sugerida(lista), 2)

    def test_sem_cota_vence_cheia_mas_perde_de_quem_tem_folga(self):
        self.assertEqual(contas.sugerida([self._c(p5=100, p7=50), self._c()]), 1)
        self.assertEqual(contas.sugerida([self._c(), self._c(p5=0, p7=99)]), 1)


class TestCotaClaude(ComHome):
    def _cred(self, expira_ms):
        _escrever(os.path.join(self.home, ".claude", ".credentials.json"),
                  json.dumps({"claudeAiOauth": {"accessToken": "tok", "refreshToken": "r", "expiresAt": expira_ms}}))

    def test_le_cinco_horas_e_semana(self):
        self._cred((time.time() + 3600) * 1000)
        visto = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def abrir(pedido, timeout):
            visto["auth"] = pedido.get_header("Authorization")
            visto["timeout"] = timeout
            return Resp(json.dumps({"five_hour": {"utilization": 10.0, "resets_at": "2026-12-16T04:29:59+00:00"},
                                    "seven_day": {"utilization": 91.0, "resets_at": None}}).encode())
        r = contas.cota_claude(os.path.join(self.home, ".claude"), abrir=abrir)
        self.assertEqual(r["5h"][0], 10.0)
        self.assertIsNotNone(r["5h"][1])
        self.assertEqual(r["7d"], (91.0, None))
        self.assertEqual(visto["auth"], "Bearer tok")
        self.assertEqual(visto["timeout"], contas.PRAZO_COTA_S)

    def test_token_vencido_sem_renovacao_nao_chama_a_rede(self):
        self._cred((time.time() - 10) * 1000)
        chamadas = []

        def abrir(*a, **k):
            raise AssertionError("nao devia chamar")
        # o CLI tentou e nao renovou (sem rede, login revogado): continua vencido, sem cota
        self.assertIsNone(contas.cota_claude(os.path.join(self.home, ".claude"), abrir=abrir,
                                             renovar=lambda p: chamadas.append(p)))
        self.assertEqual(chamadas, [os.path.join(self.home, ".claude")])

    def test_token_vencido_e_renovado_pelo_cli_mostra_a_cota(self):
        # conta parada ha dias: o token venceu e so o Claude Code renova (girando o refresh token);
        # a cota tem de aparecer sem precisar abrir a conta antes
        self._cred((time.time() - 3600 * 60) * 1000)
        pasta = os.path.join(self.home, ".claude")

        def renovar(p):
            _escrever(os.path.join(p, ".credentials.json"),
                      json.dumps({"claudeAiOauth": {"accessToken": "novo", "expiresAt": (time.time() + 3600) * 1000}}))
        visto = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def abrir(pedido, timeout):
            visto["auth"] = pedido.get_header("Authorization")
            return Resp(json.dumps({"five_hour": {"utilization": 3.0}, "seven_day": {"utilization": 7.0}}).encode())
        r = contas.cota_claude(pasta, abrir=abrir, renovar=renovar)
        self.assertEqual((r["5h"][0], r["7d"][0]), (3.0, 7.0))
        self.assertEqual(visto["auth"], "Bearer novo")

    def test_renovacao_roda_o_cli_sem_modelo_sem_conversa_e_com_prazo(self):
        visto = {}

        def rodar(cmd, **k):
            visto["cmd"], visto["k"] = cmd, k
        pasta = os.path.join(self.home, ".claude-2")
        with mock.patch.object(contas, "_claude_exe", return_value="claude.exe"), \
                mock.patch.object(contas.subprocess, "run", side_effect=rodar):
            self.assertTrue(contas._renovar_login_claude(pasta, home=self.home))
        self.assertEqual(visto["cmd"][:3], ["claude.exe", "-p", "/usage"])
        self.assertIn("--no-session-persistence", visto["cmd"])
        self.assertEqual(visto["k"]["env"]["CLAUDE_CONFIG_DIR"], pasta)
        self.assertEqual(visto["k"]["timeout"], contas.PRAZO_RENOVAR_S)

    def test_renovacao_que_estoura_o_prazo_nao_quebra(self):
        with mock.patch.object(contas, "_claude_exe", return_value="claude.exe"), \
                mock.patch.object(contas.subprocess, "run",
                                  side_effect=contas.subprocess.TimeoutExpired("claude", 1)):
            self.assertFalse(contas._renovar_login_claude(os.path.join(self.home, ".claude"), home=self.home))

    def test_erro_de_rede_vira_none(self):
        self._cred((time.time() + 3600) * 1000)

        def abrir(*a, **k):
            raise OSError("fora do ar")
        self.assertIsNone(contas.cota_claude(os.path.join(self.home, ".claude"), abrir=abrir))


class TestPrepararClaude(ComHome):
    def setUp(self):
        super().setUp()
        b = os.path.join(self.home, ".claude")
        _escrever(os.path.join(b, "projects", "p", "s.jsonl"), "{}")
        _escrever(os.path.join(b, "skills", "x", "SKILL.md"), "x")
        _escrever(os.path.join(b, "settings.json"), '{"a": 1}')
        _escrever(os.path.join(b, ".credentials.json"), '{"claudeAiOauth": {"accessToken": "da-principal"}}')
        _escrever(os.path.join(b, "policy-limits.json"), "{}")
        _escrever(os.path.join(b, ".sync-base.json"), "{}")
        _escrever(os.path.join(self.home, ".claude.json"), json.dumps({
            "mcpServers": {"m": {"url": "u"}}, "projects": {"p": {}}, "oauthAccount": {"emailAddress": "a@b"},
            "userID": "id-principal", "theme": "dark"}))
        self.base, self.conta = b, os.path.join(self.home, ".claude-2")

    def test_conversas_ligadas_e_credencial_propria(self):
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        self.assertTrue(os.path.isfile(os.path.join(self.conta, "projects", "p", "s.jsonl")))
        self.assertTrue(contas._eh_link(os.path.join(self.conta, "projects")))
        self.assertTrue(contas._eh_link(os.path.join(self.conta, "skills")))
        for proprio in (".credentials.json", "policy-limits.json", ".sync-base.json"):
            self.assertFalse(os.path.lexists(os.path.join(self.conta, proprio)), proprio)
        # conversa nova pela conta aparece na principal
        _escrever(os.path.join(self.conta, "projects", "p", "nova.jsonl"), "{}")
        self.assertTrue(os.path.isfile(os.path.join(self.base, "projects", "p", "nova.jsonl")))

    def test_claude_json_sem_a_conta_da_principal_e_mcp_segue(self):
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        d = json.loads(_ler(os.path.join(self.conta, ".claude.json")))
        self.assertEqual(d["mcpServers"], {"m": {"url": "u"}})
        self.assertNotIn("oauthAccount", d)
        self.assertNotIn("userID", d)
        # a conta loga (o Claude grava oauthAccount) e a principal ganha um MCP novo
        d["oauthAccount"] = {"emailAddress": "c@d"}
        _escrever(os.path.join(self.conta, ".claude.json"), json.dumps(d))
        _escrever(os.path.join(self.home, ".claude.json"), json.dumps({"mcpServers": {"m": {}, "n": {}}}))
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        d = json.loads(_ler(os.path.join(self.conta, ".claude.json")))
        self.assertEqual(set(d["mcpServers"]), {"m", "n"})
        self.assertEqual(d["oauthAccount"], {"emailAddress": "c@d"})

    def test_claude_json_ilegivel_nao_e_sobrescrito(self):
        os.makedirs(self.conta)
        _escrever(os.path.join(self.conta, ".claude.json"), "{cortado")
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        self.assertEqual(_ler(os.path.join(self.conta, ".claude.json")), "{cortado")

    def test_principal_nunca_e_mexida(self):
        antes = sorted(os.listdir(self.base))
        contas.preparar_claude(self.base, home=self.home, log=self.log.append)
        self.assertEqual(sorted(os.listdir(self.base)), antes)

    def test_segunda_vez_nao_muda_nada(self):
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        self.log.clear()
        contas.preparar_claude(self.conta, home=self.home, log=self.log.append)
        self.assertEqual(self.log, [])


@unittest.skipUnless(_symlink_ok(tempfile.gettempdir()), "sem permissao para link simbolico")
class TestLinkDeArquivo(ComHome):
    def test_regravado_como_arquivo_volta_para_a_principal(self):
        alvo, link = os.path.join(self.home, "a", "settings.json"), os.path.join(self.home, "b", "settings.json")
        _escrever(alvo, "velho")
        os.makedirs(os.path.dirname(link))
        contas._ligar_arquivo(link, alvo, self.log.append, True)
        self.assertTrue(os.path.islink(link))
        os.remove(link)                     # gravacao atomica do CLI: o link vira arquivo comum
        _escrever(link, "novo")
        os.utime(alvo, (time.time() - 100, time.time() - 100))
        contas._ligar_arquivo(link, alvo, self.log.append, True)
        self.assertEqual(_ler(alvo), "novo")
        self.assertTrue(os.path.islink(link))

    def test_arquivo_proprio_da_conta_fica(self):
        alvo, link = os.path.join(self.home, "a", "x.md"), os.path.join(self.home, "b", "x.md")
        _escrever(alvo, "principal")
        _escrever(link, "da conta")
        contas._ligar_arquivo(link, alvo, self.log.append, True)
        self.assertEqual(_ler(link), "da conta")
        self.assertFalse(os.path.islink(link))


class TestPrepararCodex(ComHome):
    def setUp(self):
        super().setUp()
        self.base, self.conta = os.path.join(self.home, ".codex"), os.path.join(self.home, ".codex-2")
        _escrever(os.path.join(self.base, "sessions", "2026", "12", "a.jsonl"), "principal")
        _escrever(os.path.join(self.base, "skills", "s", "SKILL.md"), "s")
        _escrever(os.path.join(self.base, "config.toml"), '[windows]\nsandbox = "elevated"\n[mcp_servers.x]\nurl="u"\n')
        _escrever(os.path.join(self.base, "AGENTS.md"), "regras")
        _escrever(os.path.join(self.conta, "auth.json"), "{}")
        _escrever(os.path.join(self.conta, "config.toml"), '[windows]\nsandbox = "unelevated"\n')
        _escrever(os.path.join(self.conta, "sessions", "2026", "12", "b.jsonl"), "da conta")
        _escrever(os.path.join(self.conta, "skills", ".system", "x"), "x")
        velho = time.time() - 3600
        for raiz, _, arqs in os.walk(self.conta):
            for a in arqs:
                os.utime(os.path.join(raiz, a), (velho, velho))

    def test_conversas_juntas_e_config_com_sandbox_da_conta(self):
        contas.preparar_codex(self.conta, home=self.home, log=self.log.append)
        self.assertTrue(contas._eh_link(os.path.join(self.conta, "sessions")))
        self.assertEqual(_ler(os.path.join(self.base, "sessions", "2026", "12", "b.jsonl")), "da conta")
        self.assertTrue(os.path.isfile(os.path.join(self.conta, "sessions", "2026", "12", "a.jsonl")))
        cfg = _ler(os.path.join(self.conta, "config.toml"))
        self.assertIn('sandbox = "unelevated"', cfg)
        self.assertIn("[mcp_servers.x]", cfg)
        self.assertEqual(_ler(os.path.join(self.conta, "auth.json")), "{}")
        # a pasta de skills propria da conta fica guardada, nao apagada
        self.assertTrue(os.path.isfile(os.path.join(self.conta, ".tagteam-antes", "skills", ".system", "x")))
        self.assertTrue(contas._eh_link(os.path.join(self.conta, "skills")))
        self.assertEqual(_ler(os.path.join(self.conta, "AGENTS.md")), "regras")

    def test_sessao_mexida_agora_nao_e_movida(self):
        os.utime(os.path.join(self.conta, "sessions", "2026", "12", "b.jsonl"))
        contas.preparar_codex(self.conta, home=self.home, log=self.log.append)
        self.assertFalse(contas._eh_link(os.path.join(self.conta, "sessions")))
        self.assertFalse(os.path.exists(os.path.join(self.base, "sessions", "2026", "12", "b.jsonl")))

    def test_nome_repetido_nao_sobrescreve_a_principal(self):
        _escrever(os.path.join(self.conta, "sessions", "2026", "12", "a.jsonl"), "outra")
        velho = time.time() - 3600
        os.utime(os.path.join(self.conta, "sessions", "2026", "12", "a.jsonl"), (velho, velho))
        contas.preparar_codex(self.conta, home=self.home, log=self.log.append)
        self.assertEqual(_ler(os.path.join(self.base, "sessions", "2026", "12", "a.jsonl")), "principal")
        self.assertEqual(_ler(os.path.join(self.conta, "sessions", "2026", "12", "a.jsonl")), "outra")


class TestAmbienteEComando(unittest.TestCase):
    def test_principal_limpa_e_conta_aponta(self):
        home = os.path.join("C:\\", "h")
        sujo = {"CLAUDE_CONFIG_DIR": "x", "CODEX_HOME": "y", "CODEX_SQLITE_HOME": "z", "PATH": "p"}
        self.assertEqual(contas.ambiente("codex", os.path.join(home, ".codex"), home, sujo), {"PATH": "p"})
        e = contas.ambiente("codex", os.path.join(home, ".codex-2"), home, sujo)
        self.assertEqual((e["CODEX_HOME"], e["CODEX_SQLITE_HOME"]),
                         (os.path.join(home, ".codex-2"), os.path.join(home, ".codex")))
        e = contas.ambiente("claude", os.path.join(home, ".claude-2"), home, sujo)
        self.assertEqual(e["CLAUDE_CONFIG_DIR"], os.path.join(home, ".claude-2"))
        self.assertNotIn("CODEX_HOME", e)

    def test_flags(self):
        contas._claude_exe, antigo = (lambda: "claude.exe"), contas._claude_exe
        try:
            self.assertEqual(contas.comando("claude", True, True),
                             ["claude.exe", "--dangerously-skip-permissions", "--resume"])
            self.assertEqual(contas.comando("claude", False, False), ["claude.exe"])
        finally:
            contas._claude_exe = antigo


class TestLinha(unittest.TestCase):
    def test_hora_hoje_e_data_em_outro_dia(self):
        from datetime import datetime
        agora = datetime(2026, 12, 16, 10, 0).timestamp()
        c = {"nome": "a@b", "plano": "team", "logada": True,
             "cota": {"5h": (40.0, datetime(2026, 12, 16, 13, 5).timestamp()),
                      "7d": (91.0, datetime(2026, 12, 18, 7, 59).timestamp())}}
        linha = contas.linhas_conta(c, cores=False, agora=agora)
        self.assertIn(" 40% 13:05", linha)
        self.assertIn(" 91% 18/12 07:59", linha)

    def test_sem_login_e_sem_cota(self):
        self.assertIn(contas._t("entrar"), contas.linhas_conta({"nome": None, "plano": None, "logada": False}, False))
        self.assertIn(contas._t("sem_cota"),
                      contas.linhas_conta({"nome": "a", "plano": None, "logada": True, "cota": None}, False))


if __name__ == "__main__":
    unittest.main()
