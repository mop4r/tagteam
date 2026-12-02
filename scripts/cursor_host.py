"""App do Cursor 3.32+ ("Grok Build"): as conversas moram no agent host, nao mais no state.vscdb.

Medido em 01/12/2026 com o app 3.32.24 (detalhe em references/cursor.md da skill):
- ~/.grok/agent-host-daemon/sessions/<id>/meta.json: {sessionId, origin, title, isArchived, workspacePaths,
  createdAtMs, updatedAtMs, latestRootBlobIdHex}.
- session.sqlite, tabela cursorDiskKV: os mesmos blocos do CLI (agentKv:blob:<sha256 hex>) e o indice do agent host
  (agentHost:turns:<n 12 digitos> -> id de 32 bytes do turno). A raiz e <uint32 LE n><n bytes de JSON>, com
  "turns": [inicio, fim] (linhas agentHost:turns) e "lastTurn" (o ultimo turno, fora da lista).
- Cada turno e o mesmo protobuf do CLI ({f1: turno}); quem le e o cursor.turnos_dos_brutos.
- Na abertura o app migra do state.vscdb as conversas que tem raiz (composerData.conversationState); as que nao
  tem ficam em globalStorage/agent-host-import-ledger.json ("left" + "reasons") e nunca sao tentadas de novo.
Leitura sempre so leitura; escrita (registro, apagar sessao) so com o app fechado, quem chama confere.
"""
import json
import os
import shutil
import sqlite3
import struct
from datetime import datetime, timezone

import cursor
import pb

MAX_META = 1024 * 1024
MAX_BLOB = cursor.MAX_BLOB
MAX_CABECALHO = 4 * 1024 * 1024
MAX_TURNOS = 20000
MAX_REGISTRO = 64 * 1024 * 1024


def pasta_daemon():
    return os.environ.get("TAGTEAM_CURSOR_HOST_DIR") or os.path.join(os.path.expanduser("~"), ".grok",
                                                                     "agent-host-daemon")


def pasta_sessoes():
    return os.path.join(pasta_daemon(), "sessions")


def registro():
    return os.path.join(os.path.dirname(cursor.banco_app()), "agent-host-import-ledger.json")


def existe():
    """O app novo (com agent host) ja rodou neste PC."""
    return os.path.isdir(pasta_sessoes())


def _pasta(sid):
    if not cursor.ID_RE.match(sid or ""):
        raise ValueError("id invalido")
    return os.path.join(pasta_sessoes(), sid)


def _ler_json(caminho, limite):
    with open(caminho, "rb") as f:
        dados = f.read(limite + 1)
    if len(dados) > limite:
        raise ValueError(f"{os.path.basename(caminho)} grande demais")
    return json.loads(dados.decode("utf-8"))


def meta(sid):
    """meta.json da sessao, ou None se ela nao existe (ou nao se entende)."""
    try:
        m = _ler_json(os.path.join(_pasta(sid), "meta.json"), MAX_META)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and isinstance(m.get("latestRootBlobIdHex"), str) else None


def sessoes():
    """[(id, meta)] das sessoes do agent host que nao estao arquivadas."""
    try:
        nomes = os.listdir(pasta_sessoes())
    except OSError:
        return []
    saida = []
    for sid in nomes:
        if not cursor.ID_RE.match(sid):
            continue
        m = meta(sid)
        if m is not None and not m.get("isArchived"):
            saida.append((sid, m))
    return saida


class _Blocos:
    """Le os blocos agentKv:blob:<hex> da sessao sob demanda (uma conversa longa tem milhares)."""

    def __init__(self, con):
        self.con = con

    def bruto(self, chave):
        linha = self.con.execute("select value from cursorDiskKV where key = ?", (chave,)).fetchone()
        v = linha[0] if linha else None
        if isinstance(v, str):
            v = v.encode("utf-8")
        return v if isinstance(v, (bytes, bytearray)) and len(v) <= MAX_BLOB else None

    def get(self, hexid, padrao=None):
        v = self.bruto("agentKv:blob:" + hexid)
        return bytes(v) if v is not None else padrao

    def __contains__(self, hexid):
        return self.get(hexid) is not None

    def __getitem__(self, hexid):
        v = self.get(hexid)
        if v is None:
            raise KeyError(hexid)
        return v


def _cabecalho(raiz):
    if len(raiz) < 4:
        raise ValueError("raiz curta")
    n = struct.unpack("<I", raiz[:4])[0]
    if n > MAX_CABECALHO or 4 + n > len(raiz):
        raise ValueError("cabecalho da raiz invalido")
    cab = json.loads(raiz[4:4 + n].decode("utf-8"))
    if not isinstance(cab, dict):
        raise ValueError("cabecalho da raiz invalido")
    return cab


def _ids_dos_turnos(cab, blocos):
    """Ids (hex) dos turnos em ordem: as linhas agentHost:turns do intervalo e o lastTurn."""
    faixa = cab.get("turns") if isinstance(cab.get("turns"), list) else [0, 0]
    inicio, fim = (faixa + [0, 0])[:2]
    if not (isinstance(inicio, int) and isinstance(fim, int)) or inicio < 0 or fim < inicio or fim - inicio > MAX_TURNOS:
        raise ValueError("lista de turnos invalida")
    ids = []
    for i in range(inicio, fim):
        v = blocos.bruto(f"agentHost:turns:{i:012d}")
        if v is not None and len(v) == 32:
            ids.append(bytes(v).hex())
    ultimo = cab.get("lastTurn")
    if isinstance(ultimo, str) and len(ultimo) == 64 and (not ids or ids[-1] != ultimo):
        ids.append(ultimo)
    return ids


def ler(sid):
    """(Conversa, assinatura, perguntas) da sessao. Assinatura muda quando a conversa anda (raiz nova)."""
    m = meta(sid)
    if m is None:
        raise ValueError("sessao sem meta.json")
    con = sqlite3.connect(f"file:{os.path.join(_pasta(sid), 'session.sqlite')}?mode=ro", uri=True, timeout=10)
    try:
        blocos = _Blocos(con)
        raiz = blocos.get(m["latestRootBlobIdHex"])
        if raiz is None:
            raise ValueError("raiz ausente")
        brutos = []
        for hexid in _ids_dos_turnos(_cabecalho(raiz), blocos):
            embrulho = blocos.get(hexid)
            if embrulho is not None:
                brutos += [t for c, ti, t in pb.ler(embrulho) if c == 1 and ti == 2]
        criada = cursor._quando(m.get("createdAtMs"), datetime.now(timezone.utc))
        turnos = cursor.turnos_dos_brutos(brutos, blocos, criada)
    finally:
        con.close()
    pastas = m.get("workspacePaths") if isinstance(m.get("workspacePaths"), list) else []
    conv = cursor.Conversa(sessao=sid, cwd=str(pastas[0]) if pastas and isinstance(pastas[0], str) else "")
    conv.turnos = turnos
    titulo = m.get("title") if isinstance(m.get("title"), str) else ""
    primeiro = next((t.texto for t in turnos if t.papel == "usuario"), "")
    conv.titulo = (titulo or (primeiro.splitlines()[0] if primeiro else "") or "Conversa do Cursor").strip()[:80]
    assin = f"{m['latestRootBlobIdHex']}:{m.get('updatedAtMs')}"
    return conv, assin, sum(1 for t in turnos if t.papel == "usuario")


def migrada(sid):
    return meta(sid) is not None


def ja_vista(sid):
    """O app ja tratou a conversa na migracao (importou, mesmo que depois apagada): ela nao volta sozinha."""
    try:
        d = _ler_json(registro(), MAX_REGISTRO)
    except (OSError, ValueError):
        return False
    alvos = d.get("targets") if isinstance(d, dict) else None
    return any(isinstance(t, dict) and isinstance(t.get("held"), dict) and sid in t["held"]
               for t in (alvos or {}).values())


def liberar(ids):
    """Tira os ids do "left"/"reasons" do registro de migracao, para o app tentar de novo na proxima abertura. So com o
    app fechado (ele regrava o arquivo). Devolve quantos sairam. Registro ausente ou que nao se entende: nada."""
    ids = {i for i in ids if cursor.ID_RE.match(i or "")}
    caminho = registro()
    try:
        d = _ler_json(caminho, MAX_REGISTRO)
    except (OSError, ValueError):
        return 0
    alvos = d.get("targets") if isinstance(d, dict) else None
    if not isinstance(alvos, dict):
        return 0
    tirados = set()
    for t in alvos.values():
        if not isinstance(t, dict):
            continue
        for campo in ("left", "reasons"):
            if isinstance(t.get(campo), dict):
                for i in ids & set(t[campo]):
                    t[campo].pop(i)
                    tirados.add(i)
    if tirados:
        tmp = caminho + ".tagteam"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, caminho)
    return len(tirados)


def apagar(sid):
    """Apaga a sessao do agent host (so copia do TagTeam, so com o app fechado: quem chama confere)."""
    shutil.rmtree(_pasta(sid), ignore_errors=True)
    return not os.path.exists(_pasta(sid))
