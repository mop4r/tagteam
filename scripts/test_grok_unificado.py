"""CLI unificado (Grok Build, desde 07/12/2026): o update do cursor-agent troca bin/grok.exe por bin/agent-host.exe e
o cursor-agent.cmd passa a chamar esse mesmo programa, em que --resume sem id abre a ultima sessao (sem lista)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import instalar

LANCADOR_UNIFICADO = (
    '@echo off\r\nrem cursor-agent-host-switch\r\n'
    'goto #_undefined_# 2>NUL || title %COMSPEC% & "C:\\x\\.grok\\bin\\agent-host.exe" %*\r\n')
LANCADOR_ANTIGO = '@echo off\r\n"%~dp0versions\\2026.12.02\\cursor-agent.cmd" %*\r\n'


class TestGrokUnificado(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criar(self, nome, texto="x"):
        caminho = os.path.join(self.tmp, nome)
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(texto)
        return caminho

    def test_grok_exe_classico_tem_preferencia(self):
        self._criar(os.path.join("bin", "grok.exe"))
        self._criar(os.path.join("bin", "agent-host.exe"))
        self.assertEqual(instalar.achar_grok_exe(self.bin), os.path.join(self.bin, "grok.exe"))

    def test_so_agent_host_vale_como_grok_instalado(self):
        self._criar(os.path.join("bin", "grok.exe.cursor-switched"))
        self._criar(os.path.join("bin", "agent-host.exe"))
        self.assertEqual(instalar.achar_grok_exe(self.bin), os.path.join(self.bin, "agent-host.exe"))

    def test_sem_nenhum_devolve_o_grok_exe_para_o_instalador(self):
        self.assertEqual(instalar.achar_grok_exe(self.bin), os.path.join(self.bin, "grok.exe"))

    def test_cursor_agent_que_chama_o_agent_host_e_unificado(self):
        self.assertTrue(instalar.cursor_unificado(self._criar("u.cmd", LANCADOR_UNIFICADO)))
        self.assertFalse(instalar.cursor_unificado(self._criar("a.cmd", LANCADOR_ANTIGO)))
        self.assertFalse(instalar.cursor_unificado(os.path.join(self.tmp, "nao-existe.cmd")))

    def _comandos_cursor(self, lancador, com_seletor=True):
        cmd = self._criar("cursor-agent.cmd", lancador)
        menu = os.path.join(self.tmp, "menu")
        os.makedirs(menu, exist_ok=True)
        seletor = self._criar("grok-resume.exe") if com_seletor else os.path.join(self.tmp, "sem.exe")
        gravados = {}
        with mock.patch.object(instalar, "CURSOR_AGENT", cmd), mock.patch.object(instalar, "MENU", menu), \
                mock.patch.object(instalar, "GROK_RESUME", seletor), \
                mock.patch.dict(instalar.CFG, {"atalhos_sem_aprovacao": True}), \
                mock.patch.object(instalar, "gravar_atalhos",
                                  side_effect=lambda comandos, *a, **k: gravados.update(comandos)):
            instalar.criar_atalhos_cursor(False, [])
        return gravados, cmd, seletor

    def test_atalho_resume_do_cursor_unificado_abre_o_seletor(self):
        gravados, cmd, seletor = self._comandos_cursor(LANCADOR_UNIFICADO)
        self.assertEqual(gravados["Cursor CLI --resume.lnk"], f"& '{seletor}' --always-approve")
        self.assertEqual(gravados["Cursor CLI.lnk"], f"& '{cmd}' --always-approve")

    def test_cursor_unificado_sem_seletor_cai_no_resume_do_proprio(self):
        gravados, cmd, _ = self._comandos_cursor(LANCADOR_UNIFICADO, com_seletor=False)
        self.assertEqual(gravados["Cursor CLI --resume.lnk"], f"& '{cmd}' --resume --always-approve")

    def test_cursor_antigo_continua_com_as_flags_dele(self):
        gravados, cmd, _ = self._comandos_cursor(LANCADOR_ANTIGO)
        self.assertEqual(gravados["Cursor CLI --resume.lnk"], f"& '{cmd}' --resume --force --sandbox disabled --trust")


if __name__ == "__main__":
    unittest.main()
