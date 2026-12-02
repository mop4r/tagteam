"""Roda um servidor MCP de stdio sem abrir janela de console (Windows).

O worker do app do Cursor (3.32+) lanca os MCPs locais com console visivel: um servidor por wsl.exe abria uma janela
a cada abertura e recarga do app. O instalar.py troca o comando desses servidores por
`pythonw.exe -I mcp_oculto.py <exe> <args...>`: o pythonw nao tem console, e o filho nasce com CREATE_NO_WINDOW,
herdando a entrada e a saida (os pipes do MCP) deste processo.
"""
import os
import subprocess
import sys

SEM_JANELA = 0x08000000 if os.name == "nt" else 0      # CREATE_NO_WINDOW
MAX_ARGS = 64
MAX_ARG = 4096


def _handles():
    """As tres pontas padrao deste processo como descritores (o pythonw recebe os pipes, mas sys.stdin pode ser None)."""
    if os.name != "nt":
        return 0, 1, 2
    import msvcrt
    import _winapi
    fds = []
    for h in (_winapi.STD_INPUT_HANDLE, _winapi.STD_OUTPUT_HANDLE, _winapi.STD_ERROR_HANDLE):
        alca = _winapi.GetStdHandle(h)
        fds.append(msvcrt.open_osfhandle(alca, 0) if alca else subprocess.DEVNULL)
    return tuple(fds)


def comando(argv):
    """O comando a rodar, validado: executavel com caminho absoluto que existe, argumentos limitados."""
    if len(argv) < 1 or len(argv) > MAX_ARGS or any(len(a) > MAX_ARG for a in argv):
        raise ValueError("argumentos invalidos")
    exe = argv[0]
    if not os.path.isabs(exe) or not os.path.isfile(exe):
        raise ValueError("executavel invalido")
    return list(argv)


def main(argv=None):
    try:
        cmd = comando(sys.argv[1:] if argv is None else argv)
    except ValueError:
        return 2
    entrada, saida, erro = _handles()
    try:
        # sem prazo de proposito: o servidor MCP vive enquanto o cliente (o app) mantiver o pipe aberto
        return subprocess.run(cmd, stdin=entrada, stdout=saida, stderr=erro, creationflags=SEM_JANELA,
                              check=False).returncode
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
