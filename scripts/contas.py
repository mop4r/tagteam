"""Seletor de contas do Claude Code e do Codex (atalhos "Claude Code" e "Codex" do Menu Iniciar).

  python -I contas.py claude [--resume]      escolhe a conta e abre o Claude Code nela
  python -I contas.py codex [--resume]       idem para o Codex
  python -I contas.py claude --listar        so a tabela (conta, plano, cota), sem abrir nada
  python -I contas.py codex --preparar       so liga as pastas das contas a principal

Cada conta tem a propria pasta, com a propria credencial; o resto da pasta aponta para a principal (juncao para
pasta, link para arquivo), entao todas as contas enxergam as mesmas conversas (novo chat e --resume), config, skills,
plugins e hooks.
- Claude: ~/.claude (principal) e ~/.claude-<n> (CLAUDE_CONFIG_DIR). Proprio de cada conta: .credentials.json,
  .claude.json (nasce da principal sem a conta; o MCP segue o da principal a cada abertura) e os caches da conta.
- Codex: ~/.codex (principal) e ~/.codex-<n> (CODEX_HOME), com CODEX_SQLITE_HOME na principal (mesmo indice de
  conversas). Proprio: auth.json, installation_id e config.toml (copia da principal com o [windows] sandbox da conta).
A cota vem da propria conta: Claude pelo endpoint de uso do login (o mesmo do /usage), Codex pelo app-server.
Nada aqui imprime token.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import config as cfgmod  # noqa: E402
import tela  # noqa: E402

HOME = os.path.expanduser("~")
NOME_PASTA = {"claude": re.compile(r"^\.claude-(\d{1,2})$"), "codex": re.compile(r"^\.codex-(\d{1,2})$")}
PRINCIPAL = {"claude": ".claude", "codex": ".codex"}
TITULO = {"claude": "Claude Code", "codex": "Codex"}
MAX_ARQUIVO = 4 * 1024 * 1024
PRAZO_COTA_S = 20
PRAZO_RENOVAR_S = 60
URL_USO_CLAUDE = "https://api.anthropic.com/api/oauth/usage"
IDIOMA = tela.idioma_do_sistema()
TEXTOS = {
    "pt": {"nao_instalado": "{ia} nao instalado.", "nova_em": "\nConta nova em {pasta}.",
           "dica": "Dica: se o navegador ja esta logado na outra conta, abra o link numa janela anonima.\n",
           "login_falhou": "Login nao concluido. A pasta fica; abra o atalho de novo e escolha a conta para tentar "
                           "outra vez.", "logado": "Logado como {nome}.", "sem_login": "(sem login)",
           "sem_email": "(conta sem e-mail)", "entrar": "entrar ao abrir", "sem_cota": "cota indisponivel",
           "semana": "semana", "titulo": " {titulo}: escolha a conta", "nova": "nova conta",
           "rodape": " Enter abre · 1-9 escolhe · N nova conta · Esc sai", "lendo": "{ia}: lendo a cota das contas...",
           "abrindo": "{ia} com {nome}", "aviso_ligar": "aviso: nao deu para ligar tudo a principal: {erro}"},
    "en": {"nao_instalado": "{ia} is not installed.", "nova_em": "\nNew account in {pasta}.",
           "dica": "Tip: if the browser is already signed in to another account, open the link in a private window.\n",
           "login_falhou": "Sign-in not finished. The folder stays; open the shortcut again and pick the account to "
                           "retry.", "logado": "Signed in as {nome}.", "sem_login": "(not signed in)",
           "sem_email": "(account without e-mail)", "entrar": "sign in on open", "sem_cota": "usage unavailable",
           "semana": "week", "titulo": " {titulo}: choose the account", "nova": "new account",
           "rodape": " Enter opens · 1-9 picks · N new account · Esc quits", "lendo": "{ia}: reading account usage...",
           "abrindo": "{ia} as {nome}", "aviso_ligar": "warning: could not link everything to the main folder: {erro}"},
}


def _t(chave, **campos):
    return TEXTOS.get(IDIOMA, TEXTOS["en"])[chave].format(**campos)

# Claude: o que e da conta e nao aponta para a principal (prefixos de nome)
PROPRIOS_CLAUDE = (".credentials.json", ".claude.json", "policy-limits", "remote-settings", "statsig", "telemetry",
                   "daemon", "backups", ".sync-", "mcp-needs-auth-cache.json", ".last-update-result.json")
# .claude.json da principal que vale para todas (o resto e da conta: login, caches, contadores)
CHAVES_CLAUDE_JSON = ("mcpServers", "projects", "theme", "autoUpdates", "autoUpdatesProtectedForNative",
                      "installMethod", "editorMode", "claudeInChromeDefaultEnabled",
                      "hasCompletedClaudeInChromeOnboarding", "chromeExtension")
MCP_SEGUE_PRINCIPAL = ("mcpServers",)
# Codex: pastas e arquivos que todas as contas dividem
PASTAS_CODEX = ("sessions", "archived_sessions", "skills", "memories", "prompts", "rules", ".hook-trust")
PASTAS_CODEX_MOVER = ("sessions", "archived_sessions")   # conversas da conta entram na principal antes da juncao
ARQUIVOS_CODEX = ("AGENTS.md", "hooks.json", "session_index.jsonl")
ARQUIVOS_CODEX_COPIA = ("AGENTS.md", "hooks.json")    # sem link simbolico, copia (o indice nao: divergiria)
PARADO_S = 10 * 60          # sessao da conta mexida ha menos disso: pode ter Codex rodando nela; nao mexe


# ---------------------------------------------------------------- pastas e contas
def principal(ia, home=HOME):
    return os.path.join(home, PRINCIPAL[ia])


def pastas(ia, home=HOME):
    """A principal primeiro, depois ~/.<ia>-<n> em ordem de n (so pasta de verdade, nome exato)."""
    outras = []
    try:
        nomes = os.listdir(home)
    except OSError:
        nomes = []
    for nome in nomes:
        m = NOME_PASTA[ia].match(nome)
        caminho = os.path.join(home, nome)
        if m and os.path.isdir(caminho) and not os.path.islink(caminho):
            outras.append((int(m.group(1)), caminho))
    return [principal(ia, home)] + [c for _, c in sorted(outras)]


def proxima_pasta(ia, home=HOME):
    usados = {int(NOME_PASTA[ia].match(os.path.basename(p)).group(1)) for p in pastas(ia, home)[1:]}
    n = 2
    while n in usados:
        n += 1
    return os.path.join(home, f"{PRINCIPAL[ia]}-{n}")


def _ler_json(caminho, padrao=None):
    try:
        if os.path.getsize(caminho) > MAX_ARQUIVO:
            return padrao
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def _gravar_json(caminho, dados):
    tmp = caminho + ".tagteam-novo"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)


def _claude_json(ia_pasta, home=HOME):
    """Caminho do .claude.json da conta: a principal guarda em ~/.claude.json; com CLAUDE_CONFIG_DIR, dentro da pasta."""
    return os.path.join(home, ".claude.json") if ia_pasta == principal("claude", home) else \
        os.path.join(ia_pasta, ".claude.json")


def _payload_jwt(token):
    try:
        parte = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(parte + "=" * (-len(parte) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}


def conta(ia, pasta, home=HOME):
    """{"pasta", "principal", "nome", "plano", "logada"} sem tocar na rede."""
    c = {"ia": ia, "pasta": pasta, "principal": pasta == principal(ia, home), "nome": None, "plano": None,
         "logada": False}
    if ia == "claude":
        cred = (_ler_json(os.path.join(pasta, ".credentials.json"), {}) or {}).get("claudeAiOauth") or {}
        c["logada"] = bool(cred.get("accessToken"))
        c["plano"] = cred.get("subscriptionType")
        conta_oauth = (_ler_json(_claude_json(pasta, home), {}) or {}).get("oauthAccount") or {}
        c["nome"] = conta_oauth.get("emailAddress")
    else:
        auth = _ler_json(os.path.join(pasta, "auth.json"), {}) or {}
        tokens = auth.get("tokens") or {}
        c["logada"] = bool(tokens.get("access_token") or auth.get("OPENAI_API_KEY"))
        dados = _payload_jwt(tokens.get("id_token"))
        c["nome"] = dados.get("email")
        c["plano"] = (dados.get("https://api.openai.com/auth") or {}).get("chatgpt_plan_type")
    return c


def contas(ia, home=HOME):
    return [conta(ia, p, home) for p in pastas(ia, home)]


# ---------------------------------------------------------------- cota
def _epoch(texto):
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).timestamp() if texto else None
    except (AttributeError, ValueError):
        return None


def _ler_token_claude(pasta):
    cred = (_ler_json(os.path.join(pasta, ".credentials.json"), {}) or {}).get("claudeAiOauth") or {}
    return cred.get("accessToken"), (cred.get("expiresAt") or 0) / 1000, bool(cred.get("refreshToken"))


def _renovar_login_claude(pasta, home=HOME):
    """Faz o proprio Claude Code renovar o login vencido da conta: "/usage" em modo -p nao chama modelo, nao grava
    conversa e roda sem os ganchos do usuario. A renovacao gira o refresh token, entao quem grava e o CLI (dono da
    trava e do formato), nunca este script."""
    exe = _claude_exe()
    if not exe:
        return False
    try:
        subprocess.run([exe, "-p", "/usage", "--no-session-persistence", "--setting-sources", "project"],
                       env=ambiente("claude", pasta, home), cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PRAZO_RENOVAR_S,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except (OSError, subprocess.SubprocessError):
        return False  # cota e informativa: sem renovar, a conta aparece como "cota indisponivel"


def cota_claude(pasta, agora=None, abrir=urllib.request.urlopen, renovar=_renovar_login_claude):
    """{"5h": (pct, renova), "7d": (pct, renova)} pelo endpoint de uso do login da conta; None se nao der (sem login,
    sem rede). Token vencido (conta parada ha dias) e renovado antes pelo proprio Claude Code."""
    token, expira, tem_refresh = _ler_token_claude(pasta)
    if token and tem_refresh and expira <= (agora or time.time()) + 60:
        renovar(pasta)
        token, expira, _ = _ler_token_claude(pasta)
    if not token or expira <= (agora or time.time()) + 60:
        return None
    pedido = urllib.request.Request(URL_USO_CLAUDE, headers={
        "Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20", "User-Agent": "tagteam"})
    try:
        with abrir(pedido, timeout=PRAZO_COTA_S) as r:
            d = json.loads(r.read(MAX_ARQUIVO))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    saida = {}
    for chave, nome in (("five_hour", "5h"), ("seven_day", "7d")):
        j = d.get(chave) or {}
        if isinstance(j.get("utilization"), (int, float)):
            saida[nome] = (float(j["utilization"]), _epoch(j.get("resets_at")))
    return saida or None


def cota_codex(pasta):
    try:
        import codex
        with codex.Servidor(home=pasta) as srv:
            r = srv.chamar("account/rateLimits/read", {}, prazo=PRAZO_COTA_S).get("rateLimits") or {}
    except Exception:  # noqa: BLE001 - cota e informativa: sem ela a conta aparece com "?"
        return None
    saida = {}
    for chave, nome in (("primary", "5h"), ("secondary", "7d")):
        j = r.get(chave) or {}
        if isinstance(j.get("usedPercent"), (int, float)):
            saida[nome] = (float(j["usedPercent"]), j.get("resetsAt"))
    return saida or None


def ler_cotas(lista):
    """Le a cota de todas as contas logadas ao mesmo tempo (cada uma com prazo proprio)."""
    def ler(c):
        c["cota"] = (cota_claude if c["ia"] == "claude" else cota_codex)(c["pasta"]) if c["logada"] else None
    fios = [threading.Thread(target=ler, args=(c,), daemon=True) for c in lista]
    for f in fios:
        f.start()
    for f in fios:
        f.join(PRAZO_RENOVAR_S + PRAZO_COTA_S + 15)
    for c in lista:
        c.setdefault("cota", None)
    return lista


def sugerida(lista):
    """A conta com mais folga: logada, 5 h e semana abaixo de 100%, menor uso na semana (depois na janela de 5 h)."""
    def chave(i):
        cota = lista[i].get("cota") or {}
        p5, p7 = (cota.get("5h") or (None,))[0], (cota.get("7d") or (None,))[0]
        if not lista[i]["logada"] or (p5 or 0) >= 100 or (p7 or 0) >= 100:
            return (2, 0, 0, i)
        if p5 is None and p7 is None:
            return (1, 0, 0, i)
        return (0, p7 or 0, p5 or 0, i)
    return min(range(len(lista)), key=chave) if lista else 0


# ---------------------------------------------------------------- ligar a conta a principal
def _juncao(link, alvo):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(alvo, link)
    else:
        os.symlink(alvo, link, target_is_directory=True)


def _aponta_para(link, alvo):
    try:
        return os.path.normcase(os.path.realpath(link)) == os.path.normcase(os.path.realpath(alvo))
    except OSError:
        return False


def _eh_link(caminho):
    if os.path.islink(caminho):
        return True
    try:
        return bool(os.lstat(caminho).st_file_attributes & 0x400)   # FILE_ATTRIBUTE_REPARSE_POINT (juncao)
    except (OSError, AttributeError):
        return False


def _ligar_pasta(link, alvo, log):
    if os.path.lexists(link):
        if not _eh_link(link) or _aponta_para(link, alvo):
            return False                    # pasta propria da conta ou ja ligada
        os.rmdir(link) if os.path.isdir(link) else os.remove(link)   # link velho: tira so o link
    _juncao(link, alvo)
    log(f"juncao {link} -> {alvo}")
    return True


ESTADO_LIGADOS = ".tagteam-ligados.json"


def _ligar_arquivo(link, alvo, log, copia_se_falhar):
    """Link simbolico do arquivo da principal (sem permissao, copia, se copia_se_falhar). O que o TagTeam ligou fica
    em <pasta>/.tagteam-ligados.json: se o CLI regravou o link como arquivo comum (gravacao atomica), a mudanca mais
    nova volta para a principal e o link e refeito. Arquivo comum que nao foi o TagTeam que pos e da conta: fica."""
    pasta, nome = os.path.dirname(link), os.path.basename(link)
    estado_caminho = os.path.join(pasta, ESTADO_LIGADOS)
    estado = _ler_json(estado_caminho, {}) or {}
    if os.path.islink(link):
        if _aponta_para(link, alvo):
            return False
        os.remove(link)
    elif os.path.isfile(link):
        if nome not in estado:
            return False
        atual, original = _ler_bytes(link), _ler_bytes(alvo)
        if atual == original:
            if estado[nome] == "copia":
                return False
        elif os.path.getmtime(link) > os.path.getmtime(alvo):
            shutil.copyfile(link, alvo)     # mudado nesta conta depois da principal: vale para todas
            log(f"{link} mudou nesta conta: levado para {alvo}")
        elif estado[nome] == "copia":
            shutil.copyfile(alvo, link)
            return True
        os.remove(link)
    try:
        os.symlink(alvo, link)
        estado[nome] = "link"
        log(f"link {link} -> {alvo}")
    except OSError:
        if not copia_se_falhar:
            return False
        shutil.copyfile(alvo, link)
        estado[nome] = "copia"
        log(f"copia {alvo} -> {link} (sem permissao para link simbolico)")
    _gravar_json(estado_caminho, estado)
    return True


def _ler_bytes(caminho):
    try:
        with open(caminho, "rb") as f:
            return f.read(MAX_ARQUIVO)
    except OSError:
        return None


def _proprio_claude(nome):
    return any(nome == p or nome.startswith(p) for p in PROPRIOS_CLAUDE)


def preparar_claude(pasta, home=HOME, log=print):
    """Liga ~/.claude-<n> a ~/.claude (tudo menos o que e da conta) e mantem o .claude.json dela."""
    base = principal("claude", home)
    if pasta == base:
        return
    os.makedirs(pasta, exist_ok=True)
    for nome in sorted(os.listdir(base)):
        if _proprio_claude(nome):
            continue
        alvo, link = os.path.join(base, nome), os.path.join(pasta, nome)
        if os.path.isdir(alvo):
            _ligar_pasta(link, alvo, log)
        elif os.path.isfile(alvo):
            _ligar_arquivo(link, alvo, log, copia_se_falhar=True)
    atual_caminho = _claude_json(pasta, home)
    principal_json = _ler_json(_claude_json(base, home), {}) or {}
    atual = _ler_json(atual_caminho)
    if atual is None:
        if os.path.exists(atual_caminho):
            return                          # existe e nao le (gravando agora, corrompido): nao sobrescreve
        novo = {k: principal_json[k] for k in CHAVES_CLAUDE_JSON if k in principal_json}
        _gravar_json(atual_caminho, novo)
        log(f"criado {atual_caminho}")
        return
    mudou = False
    for k in MCP_SEGUE_PRINCIPAL:
        if k in principal_json and atual.get(k) != principal_json[k]:
            atual[k] = principal_json[k]
            mudou = True
    if mudou:
        _gravar_json(atual_caminho, atual)
        log(f"MCP atualizado em {atual_caminho}")


def _sandbox_da_conta(pasta):
    try:
        import tomllib
        with open(os.path.join(pasta, "config.toml"), "rb") as f:
            return ((tomllib.load(f).get("windows") or {}).get("sandbox")) or "unelevated"
    except (OSError, ValueError, ImportError):
        return "unelevated"


SECAO_RE = re.compile(r"^\s*\[")


def config_codex_da_conta(texto_principal, sandbox):
    """config.toml da principal com o [windows] sandbox da conta (o "elevated" pede preparo de admin por pasta)."""
    linhas, saida, dentro, achou = texto_principal.splitlines(), [], False, False
    for linha in linhas:
        if SECAO_RE.match(linha):
            dentro = linha.strip() == "[windows]"
            achou = achou or dentro
        elif dentro and re.match(r"^\s*sandbox\s*=", linha):
            continue
        saida.append(linha)
        if dentro and linha.strip() == "[windows]":
            saida.append(f'sandbox = "{sandbox}"')
    if not achou:
        saida += ["", "[windows]", f'sandbox = "{sandbox}"']
    return "\n".join(saida) + "\n"


def _mexida_ha_pouco(pasta, agora):
    for raiz, _, arquivos in os.walk(pasta):
        for a in arquivos:
            try:
                if agora - os.path.getmtime(os.path.join(raiz, a)) < PARADO_S:
                    return True
            except OSError:
                continue
    return False


def _mover_conversas(origem, destino, log):
    """Leva os arquivos da pasta da conta para a da principal (nome repetido fica onde esta) e apaga a vazia."""
    ficou = 0
    for raiz, _, arquivos in os.walk(origem):
        rel = os.path.relpath(raiz, origem)
        for a in arquivos:
            novo = os.path.join(destino, rel, a)
            if os.path.exists(novo):
                ficou += 1
                continue
            os.makedirs(os.path.dirname(novo), exist_ok=True)
            shutil.move(os.path.join(raiz, a), novo)
    if ficou:
        log(f"{ficou} arquivo(s) com o mesmo nome ficaram em {origem}")
        return False
    shutil.rmtree(origem)
    return True


def _guardar(caminho, pasta, log):
    """Tira do caminho uma pasta/arquivo proprio da conta, guardando em <pasta>/.tagteam-antes (nada se perde)."""
    destino = os.path.join(pasta, ".tagteam-antes", os.path.basename(caminho))
    if os.path.lexists(destino):
        return False
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    shutil.move(caminho, destino)
    log(f"guardado {caminho} em {destino}")
    return True


def preparar_codex(pasta, home=HOME, log=print, agora=None):
    """Liga ~/.codex-<n> a ~/.codex: conversas, skills, memorias, AGENTS.md, hooks e indice; config.toml copiado."""
    base = principal("codex", home)
    if pasta == base:
        return
    agora = agora or time.time()
    os.makedirs(pasta, exist_ok=True)
    for nome in PASTAS_CODEX:
        alvo, link = os.path.join(base, nome), os.path.join(pasta, nome)
        if not os.path.isdir(alvo):
            continue
        if os.path.isdir(link) and not _eh_link(link):
            if _mexida_ha_pouco(link, agora):
                log(f"{link} mexida ha menos de {PARADO_S // 60} min (Codex rodando nela?): fica para a proxima")
                continue
            ok = _mover_conversas(link, alvo, log) if nome in PASTAS_CODEX_MOVER else _guardar(link, pasta, log)
            if not ok:
                continue
        _ligar_pasta(link, alvo, log)
    for nome in ARQUIVOS_CODEX:
        alvo, link = os.path.join(base, nome), os.path.join(pasta, nome)
        if not os.path.isfile(alvo):
            continue
        if os.path.isfile(link) and not os.path.islink(link) and nome == "session_index.jsonl":
            if agora - os.path.getmtime(link) < PARADO_S or not _guardar(link, pasta, log):
                continue
        _ligar_arquivo(link, alvo, log, copia_se_falhar=nome in ARQUIVOS_CODEX_COPIA)
    try:
        with open(os.path.join(base, "config.toml"), encoding="utf-8") as f:
            texto = f.read(MAX_ARQUIVO)
    except OSError:
        texto = ""
    novo = config_codex_da_conta(texto, _sandbox_da_conta(pasta))
    caminho = os.path.join(pasta, "config.toml")
    try:
        with open(caminho, encoding="utf-8") as f:
            igual = f.read(MAX_ARQUIVO) == novo
    except OSError:
        igual = False
    if not igual:
        tmp = caminho + ".tagteam-novo"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(novo)
        os.replace(tmp, caminho)
        log(f"config.toml da principal copiado para {pasta}")


def preparar(ia, pasta, home=HOME, log=print):
    (preparar_claude if ia == "claude" else preparar_codex)(pasta, home=home, log=log)


# ---------------------------------------------------------------- abrir
def _claude_exe():
    achado = shutil.which("claude")
    if achado:
        return achado
    padrao = os.path.join(HOME, ".local", "bin", "claude.exe")
    return padrao if os.path.isfile(padrao) else None


def _codex_exe():
    import codex
    return codex.executavel()


def comando(ia, resume, livre):
    """Lista de argumentos do CLI (sem shell)."""
    if ia == "claude":
        exe = _claude_exe()
        return exe and [exe, *(["--dangerously-skip-permissions"] if livre else []), *(["--resume"] if resume else [])]
    exe = _codex_exe()
    return exe and [exe, *(["resume", "--all"] if resume else []),
                    *(["--dangerously-bypass-approvals-and-sandbox"] if livre else [])]


def ambiente(ia, pasta, home=HOME, base=None):
    env = dict(os.environ if base is None else base)
    for chave in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "CODEX_SQLITE_HOME"):
        env.pop(chave, None)
    if pasta != principal(ia, home):
        if ia == "claude":
            env["CLAUDE_CONFIG_DIR"] = pasta
        else:
            env["CODEX_HOME"] = pasta
            env["CODEX_SQLITE_HOME"] = principal(ia, home)
    return env


def abrir(ia, pasta, resume, livre, log=print):
    try:
        preparar(ia, pasta, log=log)
    except OSError as e:       # nao impede de abrir: a conta so nao ve o que faltou ligar
        log(_t("aviso_ligar", erro=e))
    cmd = comando(ia, resume, livre)
    if not cmd:
        print(_t("nao_instalado", ia=TITULO[ia]))
        return 1
    return subprocess.call(cmd, env=ambiente(ia, pasta))


def nova_conta(ia, livre):
    pasta = proxima_pasta(ia)
    print(_t("nova_em", pasta=pasta))
    print(_t("dica"))
    preparar(ia, pasta)
    if ia == "codex":
        exe = _codex_exe()
        if not exe:
            print(_t("nao_instalado", ia="Codex"))
            return 1
        r = subprocess.call([exe, "login", "--device-auth"], env=ambiente(ia, pasta))
        if r != 0 or not conta(ia, pasta)["logada"]:
            print(_t("login_falhou"))
            return r or 1
        print(_t("logado", nome=conta(ia, pasta)["nome"]))
    return abrir(ia, pasta, resume=False, livre=livre)


# ---------------------------------------------------------------- tela
def _quando(epoch, agora):
    if not epoch:
        return ""
    d = datetime.fromtimestamp(epoch)
    return d.strftime("%H:%M") if d.date() == datetime.fromtimestamp(agora).date() else d.strftime("%d/%m %H:%M")


def _pct(par, agora, cores=True):
    if not par:
        return "   ?", ""
    pct, renova = par
    texto = f"{pct:3.0f}%"
    if cores:
        texto = tela.cor(texto, "vermelho" if pct >= 90 else "amarelo" if pct >= 70 else "verde")
    return texto, _quando(renova, agora)


def linhas_conta(c, cores=True, agora=None):
    nome = c["nome"] or (_t("sem_login") if not c["logada"] else _t("sem_email"))
    plano = c["plano"] or ""
    if not c["logada"]:
        return f"{nome:<34} {plano:<8} " + (tela.cor(_t("entrar"), "fraco") if cores else _t("entrar"))
    cota = c.get("cota") or {}
    if not cota:
        return f"{nome:<34} {plano:<8} " + (tela.cor(_t("sem_cota"), "fraco") if cores else _t("sem_cota"))
    agora = time.time() if agora is None else agora
    p5, r5 = _pct(cota.get("5h"), agora, cores)
    p7, r7 = _pct(cota.get("7d"), agora, cores)
    fraco = (lambda t: tela.cor(t, "fraco")) if cores else (lambda t: t)
    return f"{nome:<34} {plano:<8} 5 h {p5} {fraco(f'{r5:<11}')}  {_t('semana')} {p7} {fraco(r7)}"


def escolher(ia, lista, resume):
    """Tela de escolha. Devolve o indice da conta, "nova" ou None (sair)."""
    sel = sugerida(lista)
    with tela.Tela() as t:
        while True:
            titulo = TITULO[ia] + (" --resume" if resume else "")
            linhas = [tela.cor(_t("titulo", titulo=titulo), "negrito"), ""]
            for i, c in enumerate(lista):
                marca = ">" if i == sel else " "
                texto = f" {marca} {i + 1}  {linhas_conta(c)}"
                linhas.append(tela.cor(tela.ANSI_RE.sub("", texto), "inverso") if i == sel else texto)
            nova = len(lista)
            texto = f" {'>' if sel == nova else ' '} +  {_t('nova')}"
            linhas.append(tela.cor(texto, "inverso") if sel == nova else tela.cor(texto, "fraco"))
            linhas += ["", tela.cor(_t("rodape"), "fraco")]
            t.desenhar(linhas)
            k = tela.tecla()
            if k in ("cima", "k"):
                sel = (sel - 1) % (nova + 1)
            elif k in ("baixo", "j", "tab"):
                sel = (sel + 1) % (nova + 1)
            elif k == "enter":
                return "nova" if sel == nova else sel
            elif k in ("esc", "sair", "q"):
                return None
            elif k == "n" or k == "+":
                return "nova"
            elif isinstance(k, str) and k.isdigit() and 1 <= int(k) <= len(lista):
                return int(k) - 1


def main(argv):
    if not argv or argv[0] not in TITULO:
        print(__doc__)
        return 2
    ia, resto = argv[0], argv[1:]
    resume = "--resume" in resto
    livre = cfgmod.carregar()["atalhos_sem_aprovacao"]
    if "--preparar" in resto:
        for p in pastas(ia)[1:]:
            preparar(ia, p)
        return 0
    lista = contas(ia)
    if "--listar" in resto:
        ler_cotas(lista)
        for i, c in enumerate(lista, 1):
            print(f"{i}  {linhas_conta(c, cores=False)}  [{c['pasta']}]")
        return 0
    if not tela.interativo():
        return abrir(ia, lista[0]["pasta"], resume, livre)
    print(_t("lendo", ia=TITULO[ia]), flush=True)
    ler_cotas(lista)
    escolha = escolher(ia, lista, resume)
    if escolha is None:
        return 0
    if escolha == "nova":
        return nova_conta(ia, livre)
    c = lista[escolha]
    print(_t("abrindo", ia=TITULO[ia], nome=c["nome"] or c["pasta"]), flush=True)
    return abrir(ia, c["pasta"], resume, livre)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
