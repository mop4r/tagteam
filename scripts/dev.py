"""Pausa de desenvolvimento do TagTeam: enquanto ela vale, as rodadas automaticas nao gravam nada.

Os hooks das IAs e o sync do cerebro rodam os scripts desta pasta ao vivo, pelo rodar.py. Quem vai mudar o que uma
rodada grava ou apaga no armazenamento de outra IA pausa antes, testa (testes, `sincronizar.py --seco`, rodada a mao)
e libera no fim; o liberar so tira a pausa com a suite de testes verde.

    python -I dev.py pausar "motivo" [--horas N]    (padrao 8 h; vence sozinha, para nunca ficar parada esquecida)
    python -I dev.py status
    python -I dev.py liberar                       (roda os testes; vermelho = a pausa fica)
"""
import json
import os
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import config  # noqa: E402

ARQUIVO = "em-desenvolvimento.json"
HORAS_PADRAO = 8
HORAS_MAX = 48
MAX_MOTIVO = 200
PRAZO_TESTES_S = 1800


def caminho():
    return os.path.join(config.pasta_estado(), ARQUIVO)


def pausa_ativa(agora=None):
    """{motivo, desde, ate} da pausa que ainda vale, ou None (sem pausa, vencida ou arquivo que nao se entende)."""
    agora = time.time() if agora is None else agora
    try:
        with open(caminho(), encoding="utf-8") as f:
            p = json.loads(f.read(4096))
    except (OSError, ValueError):
        return None
    if not isinstance(p, dict) or not isinstance(p.get("ate"), (int, float)) or p["ate"] <= agora:
        return None
    return p


def pausar(motivo, horas=HORAS_PADRAO, agora=None):
    agora = time.time() if agora is None else agora
    motivo = " ".join(str(motivo).split())[:MAX_MOTIVO]
    if not motivo:
        raise ValueError("diga o motivo da pausa")
    if not 0 < horas <= HORAS_MAX:
        raise ValueError(f"horas entre 0 e {HORAS_MAX}")
    os.makedirs(config.pasta_estado(), exist_ok=True)
    p = {"motivo": motivo, "desde": agora, "ate": agora + horas * 3600}
    tmp = caminho() + ".novo"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False)
    os.replace(tmp, caminho())
    return p


def _rodar_testes():
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", AQUI, "-p", "test_*.py"], cwd=AQUI,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=PRAZO_TESTES_S, check=False)
    saida = (r.stdout + r.stderr).decode("utf-8", "replace").strip().splitlines()
    return r.returncode == 0, saida[-1] if saida else ""


def liberar(rodar_testes=_rodar_testes):
    """Tira a pausa se a suite passar. Devolve (liberou, resumo dos testes)."""
    ok, resumo = rodar_testes()
    if ok and os.path.exists(caminho()):              # sem pausa: nada a tirar
        os.remove(caminho())
    return ok, resumo


def _quando(ts):
    return time.strftime("%d/%m %H:%M", time.localtime(ts))


def main(argv):
    if argv[:1] == ["pausar"] and len(argv) >= 2:
        horas = HORAS_PADRAO
        if len(argv) == 4 and argv[2] == "--horas":
            try:
                horas = float(argv[3])
            except ValueError:
                print("--horas precisa de um numero", file=sys.stderr)
                return 2
        try:
            p = pausar(argv[1], horas)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        print(f"pausado ate {_quando(p['ate'])}: {p['motivo']}")
        return 0
    if argv == ["status"]:
        p = pausa_ativa()
        print(f"pausado ate {_quando(p['ate'])}: {p['motivo']}" if p else "sem pausa: as rodadas automaticas gravam")
        return 0
    if argv == ["liberar"]:
        ok, resumo = liberar()
        print(("liberado. " if ok else "testes falharam; a pausa continua. ") + resumo)
        return 0 if ok else 1
    print(__doc__.strip().split("\n\n")[-1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
