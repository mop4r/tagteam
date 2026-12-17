"""O --resume do Claude Code so le a data de "timestamp":"..." sem espaco depois dos dois pontos."""
import os
import tempfile
import unittest
from datetime import datetime, timezone

import claude_jsonl
import para_claude
from claude_jsonl import Conversa, Turno

T0 = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


class TestDataNoSeletor(unittest.TestCase):
    def test_gravacao_e_acrescimo_escrevem_o_json_compacto_como_o_claude(self):
        with tempfile.TemporaryDirectory() as pasta:
            conv = Conversa("x", turnos=[Turno("usuario", "oi", T0), Turno("assistente", "ola", T0)])
            arq = para_claude.gravar_sessao(conv, "s1", pasta, pasta, "2.1.0", "codex")
            self.assertIsNotNone(para_claude.acrescentar_turnos(
                arq, "s1", [Turno("usuario", "de novo", T1)], "2.1.0", "codex"))
            with open(arq, encoding="utf-8") as f:
                linhas = f.read().splitlines()
            datadas = [l for l in linhas if '"timestamp"' in l]
            self.assertEqual(len(datadas), 3)
            self.assertTrue(all('"timestamp":"' in l and '"entrypoint":"codex-import"' in l for l in datadas))
            self.assertEqual([t.texto for t in claude_jsonl.ler_conversa(arq, "s1").turnos], ["oi", "ola", "de novo"])

    def test_acrescimo_repete_o_titulo_no_fim_onde_o_seletor_procura(self):
        with tempfile.TemporaryDirectory() as pasta:
            conv = Conversa("x", titulo="Meu titulo", turnos=[Turno("usuario", "oi", T0)])
            arq = para_claude.gravar_sessao(conv, "s1", pasta, pasta, "2.1.0", "codex")
            with open(arq, "a", encoding="utf-8", newline="\n") as f:
                f.write('{"type":"custom-title","customTitle":"Renomeada","sessionId":"s1"}\n')
            for _ in range(2):
                self.assertIsNotNone(para_claude.acrescentar_turnos(
                    arq, "s1", [Turno("assistente", "x" * 100_000, T1)], "2.1.0", "antigravity"))
            with open(arq, "rb") as f:
                f.seek(-65536, os.SEEK_END)
                cauda = f.read()
            self.assertIn(b'"aiTitle":"[Codex] Meu titulo"', cauda)
            self.assertIn(b'"customTitle":"Renomeada"', cauda)


if __name__ == "__main__":
    unittest.main()
