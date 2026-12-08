"""Grok CLI 2.x ("unified", desde 08/12/2026): as conversas do CLI moram no agent host, nao mais em ~/.grok/sessions.

O update do cursor-agent troca ~/.grok/bin/grok.exe por agent-host.exe, e grok, cursor-agent e agent passam a abrir o
mesmo programa: as sessoes de qualquer um dos tres ficam aqui, sem nada que diga qual comando abriu.
Medido em 08/12/2026 com o 2.0.15 (detalhe em references/grok.md da skill):
- ~/.grok/agent-host/sessions/<id>/meta.json: {sessionId, origin, createdAtMs, updatedAtMs, title, isArchived,
  workspacePaths, latestRootBlobIdHex}. origin "host-native" (nasceu aqui) ou "migrated-from-renderer-cas" (copia
  antiga de ~/.grok/sessions ou ~/.cursor/chats aberta no CLI novo: fica com o MESMO id).
- session.sqlite, tabela cursorDiskKV: agentKv:blob:<sha256 hex>. A raiz e o protobuf do Cursor CLI antigo (campo 1 =
  mensagens JSON, campo 8 = turnos), quem le os turnos e o cursor.turnos_dos_brutos. Raiz vazia (sha256 de nada) =
  sessao aberta sem nenhuma mensagem. ItemTable agentHost:listingProjection traz o titulo quando o meta.json nao traz.
- session-leases/<id>.lock: "<pid>\\n<socket>" do processo que esta com a sessao aberta.
Leitura sempre so leitura; apagar so sessao que nao esta aberta (quem chama confere que e copia do TagTeam).
"""
import contextlib
import ctypes
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone

import cursor
import cursor_host
import grok
import pb

VAZIA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"   # sha256 de nada
MAX_ITEM = 1024 * 1024
MAX_LEASE = 4096
MAX_LANCADOR = 64 * 1024
_AINDA_RODANDO = 259


def pasta():
    return os.environ.get("TAGTEAM_GROK_HOST_DIR") or os.path.join(grok.base(), "agent-host")


def cursor_unificado(lancador=None):
    """O cursor-agent virou o mesmo programa do Grok: o lancador chama ~/.grok/bin/agent-host.exe e o agent host do
    Grok existe."""
    if not existe():
        return False
    lancador = lancador or os.path.join(os.environ.get("LOCALAPPDATA", ""), "cursor-agent", "cursor-agent.cmd")
    try:
        with open(lancador, "rb") as f:
            return b"agent-host.exe" in f.read(MAX_LANCADOR)
    except OSError:
        return False


def pasta_sessoes():
    return os.path.join(pasta(), "sessions")


def existe():
    """O Grok CLI 2.x ja rodou neste PC."""
    return os.path.isdir(pasta_sessoes())


def _pasta(sid):
    if not cursor.ID_RE.match(sid or ""):
        raise ValueError("id invalido")
    return os.path.join(pasta_sessoes(), sid)


def meta(sid):
    """meta.json da sessao, ou None se ela nao existe (ou nao se entende)."""
    try:
        m = cursor_host._ler_json(os.path.join(_pasta(sid), "meta.json"), cursor_host.MAX_META)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and isinstance(m.get("latestRootBlobIdHex"), str) else None


def tem(sid):
    return meta(sid) is not None


def sessoes():
    """[(id, meta)] das sessoes com conversa (nem arquivadas nem vazias)."""
    try:
        nomes = os.listdir(pasta_sessoes())
    except OSError:
        return []
    saida = []
    for sid in nomes:
        if not cursor.ID_RE.match(sid):
            continue
        m = meta(sid)
        if m is not None and not m.get("isArchived") and m["latestRootBlobIdHex"] != VAZIA:
            saida.append((sid, m))
    return saida


def marca(m):
    """Muda quando a conversa anda (raiz nova)."""
    return f"{m.get('latestRootBlobIdHex')}:{m.get('updatedAtMs')}"


def _titulo_da_listagem(con):
    linha = con.execute("select value from ItemTable where key = 'agentHost:listingProjection'").fetchone()
    v = linha[0] if linha else None
    if isinstance(v, (bytes, bytearray)):
        v = bytes(v).decode("utf-8", "replace")
    if not isinstance(v, str) or len(v) > MAX_ITEM:
        return ""
    try:
        d = json.loads(v)
    except ValueError:
        return ""
    return d.get("title") if isinstance(d, dict) and isinstance(d.get("title"), str) else ""


def ler(sid):
    """(Conversa, assinatura, perguntas) da sessao."""
    m = meta(sid)
    if m is None:
        raise ValueError("sessao sem meta.json")
    con = sqlite3.connect(f"file:{os.path.join(_pasta(sid), 'session.sqlite')}?mode=ro", uri=True, timeout=10)
    try:
        blocos = cursor_host._Blocos(con)
        raiz = b"" if m["latestRootBlobIdHex"] == VAZIA else blocos.get(m["latestRootBlobIdHex"])
        if raiz is None:
            raise ValueError("raiz ausente")
        brutos = []
        for campo, tipo, v in (pb.ler(raiz) if raiz else []):
            if campo == 8 and tipo == 2 and len(v) == 32:
                lista = blocos.get(v.hex())
                if lista is not None:
                    brutos += [t for c, ti, t in pb.ler(lista) if c == 1 and ti == 2]
        criada = cursor._quando(m.get("createdAtMs"), datetime.now(timezone.utc))
        turnos = cursor.turnos_dos_brutos(brutos, blocos, criada)
        titulo = m.get("title") if isinstance(m.get("title"), str) else ""
        titulo = titulo or _titulo_da_listagem(con)
    finally:
        con.close()
    pastas = m.get("workspacePaths") if isinstance(m.get("workspacePaths"), list) else []
    conv = cursor.Conversa(sessao=sid, cwd=str(pastas[0]) if pastas and isinstance(pastas[0], str) else "")
    conv.turnos = turnos
    primeiro = next((t.texto for t in turnos if t.papel == "usuario"), "")
    conv.titulo = (titulo or (primeiro.splitlines()[0] if primeiro else "") or "Conversa do Grok").strip()[:80]
    return conv, marca(m), sum(1 for t in turnos if t.papel == "usuario")


def depois_da_pergunta(turnos, k):
    """Os turnos que vem depois das k primeiras perguntas (e das respostas a elas). Contar perguntas, e nao turnos,
    porque cada leitor agrupa os passos da resposta de um jeito; a pergunta e uma so em todos."""
    vistas = 0
    for i, t in enumerate(turnos):
        if t.papel == "usuario":
            vistas += 1
            if vistas > k:
                return turnos[i:]
    return []


def _vivo(pid):
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        codigo = ctypes.c_ulong()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(codigo))) and codigo.value == _AINDA_RODANDO
    finally:
        k.CloseHandle(h)


def aberta(sid, vivo=None):
    """Algum processo do Grok esta com a sessao aberta agora (lease com pid vivo). Lease que nao se le: aberta."""
    vivo = vivo or _vivo
    _pasta(sid)                                   # valida o id antes de montar o caminho
    caminho = os.path.join(pasta(), "session-leases", sid + ".lock")
    try:
        with open(caminho, "rb") as f:
            dados = f.read(MAX_LEASE + 1)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    primeira = dados[:MAX_LEASE].decode("utf-8", "replace").strip().splitlines()[:1]
    if not primeira or not primeira[0].strip().isdigit():
        return True
    return vivo(int(primeira[0].strip()))


def apagar(sid):
    """Apaga a sessao (copia velha do TagTeam que migrou e ninguem continuou). Recusa sessao aberta."""
    if aberta(sid):
        return False
    shutil.rmtree(_pasta(sid), ignore_errors=True)
    for resto in (os.path.join(pasta(), "session-leases", sid + ".lock"),
                  os.path.join(pasta(), "last-heads", sid + ".json")):
        with contextlib.suppress(FileNotFoundError):     # sem lease ou sem cabeca: nada a tirar
            os.remove(resto)
    projetos = os.path.join(pasta(), "projects")
    for grupo in (os.listdir(projetos) if os.path.isdir(projetos) else []):
        shutil.rmtree(os.path.join(projetos, grupo, "agent-transcripts", sid), ignore_errors=True)
    return not os.path.exists(_pasta(sid))
