"""Pausa de desenvolvimento (dev.py) e o rodar.py respeitando a pausa."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import config
import dev
import rodar


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)
        p = mock.patch.dict(os.environ, {"TAGTEAM_STATE_DIR": self.pasta})
        p.start()
        self.addCleanup(p.stop)
        self.assertEqual(config.pasta_estado(), self.pasta)


class TestPausa(Base):
    def test_pausa_vale_ate_vencer(self):
        self.assertIsNone(dev.pausa_ativa(1000.0))
        dev.pausar("  mexendo   no cursor  ", horas=2, agora=1000.0)
        p = dev.pausa_ativa(1000.0 + 3600)
        self.assertEqual(p["motivo"], "mexendo no cursor")
        self.assertIsNone(dev.pausa_ativa(1000.0 + 2 * 3600))          # venceu: volta a gravar sozinha

    def test_motivo_e_horas_validados(self):
        for motivo, horas in (("", 1), ("x", 0), ("x", dev.HORAS_MAX + 1)):
            with self.assertRaises(ValueError):
                dev.pausar(motivo, horas)
        self.assertEqual(len(dev.pausar("m" * 999)["motivo"]), dev.MAX_MOTIVO)

    def test_arquivo_estragado_nao_pausa(self):
        with open(dev.caminho(), "w") as f:
            f.write("{nao e json")
        self.assertIsNone(dev.pausa_ativa())

    def test_liberar_so_com_testes_verdes(self):
        dev.pausar("x")
        self.assertEqual(dev.liberar(lambda: (False, "FAILED (failures=1)")), (False, "FAILED (failures=1)"))
        self.assertIsNotNone(dev.pausa_ativa())
        self.assertTrue(dev.liberar(lambda: (True, "OK"))[0])
        self.assertIsNone(dev.pausa_ativa())
        self.assertTrue(dev.liberar(lambda: (True, "OK"))[0])          # sem pausa: nada a tirar, sem erro


class TestRodarRespeitaPausa(Base):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.pasta, "sincronizar.log")
        p = mock.patch.object(rodar, "LOG", self.log)
        p.start()
        self.addCleanup(p.stop)

    def test_pausado_nao_roda_e_anota_no_log(self):
        dev.pausar("mexendo no cursor")
        with mock.patch("subprocess.run") as run:
            self.assertEqual(rodar.main(["sincronizar.py", "--direcao", "cursor"]), 0)
        run.assert_not_called()
        with open(self.log, encoding="utf-8") as f:
            self.assertIn("pausado (dev.py)", f.read())

    def test_sem_pausa_roda(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(stdout=b"ok", stderr=b"", returncode=0)) as run:
            self.assertEqual(rodar.main(["sincronizar.py"]), 0)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
