"""Linhagem unica entre as 5 IAs: fast-forward (continuacao linear sem duplicar) e fork explicito (divergencia real).

Quando uma copia de uma sessao do Claude e continuada em outra IA:
- se a sessao do Claude nao mudou desde o ultimo sync (95% dos casos: revezamento), acrescenta so os turnos novos
  direto na mesma sessao do Claude (fast-forward) e atualiza a marca da IA no estado (sem ping-pong, sem duplicata);
- se a sessao do Claude tambem andou por conta propria (aberta nas duas IAs ao mesmo tempo), nao mistura: sinaliza
  divergencia para criar um fork separado com o sufixo de ramo no titulo, sem perder nenhuma mensagem.
"""
import contextlib
import os
import re
import shutil
import sys
import time

import claude_jsonl
import para_claude

ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DIAS_ARQUIVO_MORTO = 7


def marca_arquivo(caminho):
    """(tamanho, mtime arredondado em 3 casas) do arquivo."""
    st = os.stat(caminho)
    return (st.st_size, round(st.st_mtime, 3))


def sessao_da_marca(valor):
    """Extrai o UUID da sessao do Claude de 'claude:<uuid>' ou '<uuid>'; None se invalido."""
    if not isinstance(valor, str):
        return None
    bruto = valor[len("claude:"):] if valor.startswith("claude:") else valor
    return bruto if ID_RE.match(bruto) else None


def achar_importada(mapa, chave_id, valor_id):
    """Busca reversa em importadas_* ({sessao: rec}): devolve (sessao, rec) onde rec[chave_id] == valor_id."""
    for sessao, rec in mapa.items():
        if isinstance(rec, dict) and rec.get(chave_id) == valor_id:
            return sessao, rec
    return None, None


def tem_conteudo(turnos):
    return any(getattr(t, "texto", "").strip() for t in turnos)


def _chave(t):
    """(papel, comeco do texto, hora em ms). O comeco, e nao o texto todo: texto longo ganha marca de corte ao gravar e
    outra ao reler. Milissegundo truncado, como o gravador escreve."""
    q = getattr(t, "quando", None)
    if q is None:
        return None
    ms = int(q.replace(microsecond=0).timestamp()) * 1000 + q.microsecond // 1000
    return (t.papel, " ".join((t.texto or "").split())[:400], ms)


def sem_os_que_ja_estao(caminho, sessao, novos):
    """Tira as trocas (pergunta e respostas dela) que ja estao na sessao com a mesma hora e o mesmo texto: rodada que
    caiu entre gravar a sessao e gravar o cursor, cursor perdido, copia antiga sem cursor. Texto igual em outra hora
    ("continue") entra normal. Turno sem hora nunca e tirado. Pergunta que entrou sem resposta: so as respostas entram.
    Hora dividida por perguntas de textos diferentes nao e a hora da mensagem (fonte sem hora por mensagem cai na hora
    de criacao da conversa): por ela nada e tirado, senao o segundo "continue" sumiria."""
    turnos = claude_jsonl.ler_conversa(caminho, sessao).turnos
    textos_por_ms = {}
    for t in [*turnos, *novos]:
        k = _chave(t)
        if k is not None and t.papel == "usuario":
            textos_por_ms.setdefault(k[2], set()).add(k[1])
    falsas = {ms for ms, textos in textos_por_ms.items() if len(textos) > 1}
    ja, respondida = set(), {}
    for i, t in enumerate(turnos):
        k = _chave(t)
        if k is None or k[2] in falsas:
            continue
        ja.add(k)
        if t.papel == "usuario":
            seguinte = turnos[i + 1] if i + 1 < len(turnos) else None
            respondida[k] = respondida.get(k, False) or bool(seguinte and seguinte.papel == "assistente")
    if not ja:
        return novos
    trocas, saida = [], []
    for t in novos:
        if t.papel == "usuario" or not trocas:
            trocas.append([])
        trocas[-1].append(t)
    for troca in trocas:
        k = _chave(troca[0])
        if troca[0].papel == "usuario" and k in respondida:
            if not respondida[k]:
                saida.extend(troca[1:])
        elif k not in ja:
            saida.extend(troca)
    return saida


def tentar_avancar_claude(sessao_origem, turnos_base, marca_base, novos_turnos, origem, versao_cc, caminho=None):
    """Tenta fast-forward dos turnos novos sobre a sessao do Claude de origem.

    Devolve:
    - ("sem_novos", None) se nao ha turno novo com texto;
    - ("divergiu", None) se a sessao do Claude sumiu (apagada): a copia vira conversa propria;
    - ("depois", None) se o Claude gravava a sessao nesse instante: nada muda, tenta na proxima rodada;
    - ("avancou", (novo_tamanho, novo_mtime, total_turnos)) se os turnos foram anexados com sucesso.
    Sessao que tambem andou no Claude NAO diverge: os turnos da outra IA entram no fim dela (desde a
    v0.7.0: uma conversa so, nunca "(... branch)"). turnos_base e marca_base ficam na assinatura por compatibilidade.
    """
    if not tem_conteudo(novos_turnos):
        return "sem_novos", None
    caminho = caminho or para_claude.achar_sessao(sessao_origem)
    if caminho is None or not os.path.isfile(caminho):
        return "divergiu", None
    novos_turnos = sem_os_que_ja_estao(caminho, sessao_origem, novos_turnos)
    if not tem_conteudo(novos_turnos):
        return "sem_novos", None
    nova_marca = para_claude.acrescentar_turnos(caminho, sessao_origem, novos_turnos, versao_cc, origem,
                                                marca_esperada=marca_arquivo(caminho))
    if nova_marca is None:
        return "depois", None
    total = len(claude_jsonl.ler_conversa(caminho, sessao_origem).turnos)
    return "avancou", (nova_marca[0], nova_marca[1], total)


def _limpar_arquivo_morto(pasta_ia, agora):
    limite = agora - DIAS_ARQUIVO_MORTO * 86400
    for nome in os.listdir(pasta_ia):
        alvo = os.path.join(pasta_ia, nome)
        with contextlib.suppress(OSError):
            if os.path.getmtime(alvo) < limite:
                if os.path.isdir(alvo):
                    shutil.rmtree(alvo)
                else:
                    os.remove(alvo)


def arquivar_substituida(pasta_estado, ia, item_id, caminho_origem):
    """Guarda uma copia de seguranca de conversa nativa substituida em fast-forward (retida por 7 dias)."""
    if not caminho_origem or not os.path.exists(caminho_origem):
        return
    try:
        pasta_ia = os.path.join(pasta_estado, "substituidas", ia)
        os.makedirs(pasta_ia, exist_ok=True)
        agora = time.time()
        destino = os.path.join(pasta_ia, f"{int(agora)}-{item_id}")
        if os.path.isdir(caminho_origem):
            shutil.copytree(caminho_origem, destino, dirs_exist_ok=True)
        else:
            shutil.copy2(caminho_origem, destino + os.path.splitext(caminho_origem)[1])
        _limpar_arquivo_morto(pasta_ia, agora)
    except OSError as e:
        print(f"aviso: nao arquivou copia substituida ({ia}/{item_id}): {e}", file=sys.stderr)
