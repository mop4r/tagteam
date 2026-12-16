<p align="center">
  <img src="assets/banner.svg" alt="TagTeam — uma conversa, cinco IAs: Claude Code, Gemini (Antigravity), Grok CLI, OpenAI Codex e Grok Build (antigo Cursor)" width="100%">
</p>

<h1 align="center">TagTeam — Sincronize conversas entre Claude Code, Gemini (Antigravity), Grok CLI, OpenAI Codex e Grok Build (Cursor)</h1>

<p align="center">
  <a href="README.md">English</a> · <b>Português (Brasil)</b> · <a href="https://mop4r.github.io/tagteam/pt-br/">Site do projeto</a>
</p>

<p align="center">
  <a href="https://github.com/mop4r/tagteam/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/mop4r/tagteam/tests.yml?branch=main&style=for-the-badge&label=testes" alt="Testes"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licen%C3%A7a-MIT-8B7CF6?style=for-the-badge" alt="Licença MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Windows-0078D4?style=for-the-badge&logo=windows&logoColor=white" alt="Windows">
</p>

<h3 align="center">Bateu o limite no meio da tarefa? <i>Toque a mão.</i><br>A próxima IA continua a <u>mesma conversa</u>, com histórico, contexto e um bilhete de passagem.</h3>

<p align="center">
  <img src="assets/demo.svg" alt="Demo: o Claude Code chega a 95% do limite e escreve a passagem; o Gemini continua a mesma conversa, depois o Grok, e tudo volta ao claude --resume" width="100%">
</p>

## ✨ Por quê?

Você está no meio de uma refatoração no **Claude Code** e o limite de 5 horas acaba. Abre o **Gemini** (Antigravity),
o **Grok CLI**, o **OpenAI Codex** ou o **Grok Build** (antigo Cursor)… e começa do zero, colando contexto e explicando tudo de novo.

**Com o TagTeam as conversas viajam.** Toda sessão do Claude Code aparece no Gemini, no Grok, no
Codex e no Grok Build, e toda sessão deles aparece no `claude --resume` (e dali nas outras), sozinhas, nos dois sentidos e com o título certo. Perto do limite, a IA que
vai parar **escreve uma passagem de cinco linhas** para a próxima saber exatamente onde continuar.

## 🚀 Recursos

- 🔁 **Sincronização entre as cinco, nos dois sentidos**, por hooks: Claude Code ⇄ Gemini (app **e** CLI `agy`) ⇄ Grok CLI ⇄ OpenAI Codex (app **e** CLI) ⇄ Grok Build, antigo Cursor (app de desktop **e** CLI `cursor-agent`).
- ▶️ **Resume nativo em todas:** `claude --resume`, a lista do Antigravity, `agy`, `grok --resume`, o app do Codex, `codex resume`, a lista do app do Grok Build e `cursor-agent --resume`.
- 🤝 **Passagem automática** a 95% do limite do Claude (ou da cota do Gemini).
- 🧠 **O mesmo cérebro:** Gemini e Grok leem o seu `~/.claude/CLAUDE.md`, as skills, os plugins do Claude e os servidores MCP, por referência; o Codex recebe um bloco no `AGENTS.md`, uma junção por skill, os plugins do Claude e os mesmos MCP; o Grok Build já lê sozinho as skills, o `CLAUDE.md` e os plugins do Claude, e o TagTeam acrescenta os MCP e o hook.
- 🛡️ **Linhagem única sem perder trabalho:** revezar a mesma conversa entre as IAs faz *fast-forward* no mesmo fio sem duplicar; quando duas IAs continuam ao mesmo tempo, os turnos novos das duas entram na mesma sessão do Claude (sem fork, sem perder nada). Espelho nunca volta.
- 👥 **Várias contas, as mesmas conversas:** os atalhos "Claude Code" e "Codex" abrem um seletor com cada conta logada (e-mail, plano e uso de 5 h e da semana), já marcando a de mais folga, e "+ nova conta" para logar outra. Cada conta tem o próprio login (`~/.claude-<n>`, `~/.codex-<n>`); conversas, configuração, skills, plugins e hooks apontam para a pasta principal, então o chat novo e o `--resume` mostram o mesmo histórico em todas.
- 💻 **Vários PCs:** caminhos de outra máquina são trocados pelos desta; o estado é por PC.
- 🪶 **Zero dependências** e 🔒 **tudo local**, sem telemetria.

## ⚡ Começando

> **Requisitos:** Windows 10/11 e [Claude Code](https://claude.com/claude-code). Python 3.11+ (o instalador oferece
> instalar pelo winget). As outras IAs são opcionais: o TagTeam mostra quais você tem e instala os CLIs oficiais do
> `agy`, do Grok e do Codex se você marcar.

Cole no PowerShell:

```powershell
irm https://mop4r.github.io/tagteam/install.ps1 | iex
```

Ele baixa a versão mais nova (conferida pelo SHA-256 que o GitHub publica) e abre a instalação do TagTeam:

1. **Escolha as IAs.** Mostra o que está instalado no seu PC; marque as que vão dividir as conversas com o Claude Code.
2. **Escolha as opções.** Pasta padrão, o mesmo ambiente do Claude (CLAUDE.md, skills, plugins, MCP) em cada IA, atalhos
   no Menu Iniciar (como administrador e sem pedir aprovação só se você quiser), o status line do uso, a passagem
   automática e o seu %, pastas cujas conversas nunca saem do Claude e **manter os CLIs do `agy`, do Grok, do Codex e
   do Grok Build (`cursor-agent`) atualizados sozinhos** (o `update` oficial de cada um, uma vez por dia, em segundo plano; o que falhou tenta de novo depois de 1 h, com o
   motivo no log, e do Codex standalone fica só a versão atual).
3. **Acompanhe a instalação.** Cada passo com ✓ ou o motivo da falha; no fim, abra cada CLI uma vez para o login.

<p align="center"><img src="assets/screens/assistente-pt.png" alt="Instalação do TagTeam: escolha quais IAs sincronizar com o Claude Code" width="88%"></p>

### O monitor

Abra o **TagTeam** pelo Menu Iniciar (ou rode de novo) e o mesmo programa vira um **monitor ao vivo**: saúde, conversas
em cada sentido por IA, quando o hook de cada IA foi chamado, as rodadas das últimas 24 h e as falhas. Dali dá para
sincronizar agora, simular, acrescentar ou tirar uma IA (uma que ficou de fora ou que você instalou depois), mudar as
opções, reparar a instalação, abrir o log, atualizar o TagTeam ou desinstalar (saem hooks, atalhos e blocos gerados;
nenhuma conversa é apagada).

<p align="center"><img src="assets/screens/monitor-pt.png" alt="Monitor do TagTeam: saúde por IA, conversas em cada sentido, rodadas e falhas" width="88%"></p>

Pronto: comece uma conversa em qualquer uma das cinco e abra outra; ela já está lá.

<details>
<summary><b>Instalar com git (ou sem as telas)</b></summary>

```powershell
git clone https://github.com/mop4r/tagteam "$HOME\.claude\skills\tagteam"
python -I "$HOME\.claude\skills\tagteam\scripts\tagteam.py"            # instalação + monitor
python -I "$HOME\.claude\skills\tagteam\scripts\tagteam.py" --simples  # perguntas numeradas, sem tela cheia
python -I "$HOME\.claude\skills\tagteam\scripts\tagteam.py" --status   # imprime a saúde e sai
```

Sem o `~/.tagteam/config.json` o TagTeam funciona como antes dele (todas as IAs, atalhos como administrador e sem pedir
aprovação): uma instalação antiga não muda nada até você salvar opções no monitor.
</details>

## 🧩 Como funciona

O Claude Code é o centro: cada IA sincroniza com ele, e o que acabou de chegar de uma segue para as outras na mesma
rodada. O Codex entra pela API local oficial dele (`codex app-server`) e pela importação nativa de sessões; o app e o
CLI do Codex dividem o `~/.codex`. Os hooks de cada ferramenta chamam o TagTeam depois de cada resposta (no máximo uma vez a cada
2 minutos por conversa). Cada cópia importada leva uma marca, e cópia que ninguém continuou nunca volta. Detalhes
(em inglês) em [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md).

## 🔵 Grok Build (antigo Cursor)

O Cursor virou Grok Build no fim de novembro de 2026; o app de desktop e o CLI `cursor-agent` mantiveram as pastas de
dados, e o TagTeam acompanha os dois com o nome novo. Desde a versão 3.32 o app guarda as conversas num *agent host*
local (`~/.grok/agent-host-daemon/sessions`) e, ao abrir, migra as antigas do banco anterior, mas só as que têm o
estado de conversa do agente. O TagTeam grava as sessões do Claude nesse banco já com esse estado (o mesmo protobuf do
CLI) e as libera para a migração: o app as importa na abertura seguinte, com o histórico inteiro, e dá para continuar
lá. O que nasce ou continua no app é lido do agent host e chega ao Claude (e às outras). A gravação só acontece com o
app fechado, nas pastas que ele já conhece, nas 50 sessões mais recentes dos últimos 30 dias.

Atualizou o Cursor / Grok Build e as conversas sincronizadas sumiram do app? Atualize o TagTeam (0.6+), feche o app e
deixe uma sincronização rodar (ou `python -I sincronizar.py --direcao cursor`): as cópias são regravadas com o estado e
o app importa na próxima abertura.

Desde dezembro de 2026 o update do `cursor-agent` instala o **Grok CLI 2.x unificado**: `grok` e `cursor-agent` viram
o mesmo programa, com as conversas em `~/.grok/agent-host/sessions`. O TagTeam 0.7.4+ as lê (como Grok), leva a
continuação de uma cópia de volta para a mesma conversa do Claude e para de gravar a cópia duplicada do `cursor-agent`
(a de `~/.cursor/chats` nem abre no CLI novo). Desde a 0.7.6 a rodada completa também apaga as cópias antigas do
`~/.cursor/chats` que já estão no Claude e no Grok (apareciam duas vezes e não abriam). O app de desktop não muda.

**O que fica de fora, em qualquer sentido** (contado como `vazias` no resumo da rodada): conversa sem nenhuma mensagem
de gente; conversa cujo primeiro pedido começa com `[orquestrador]` (quem usa um orquestrador que delega trabalho a
esses CLIs põe essa marca no começo de cada pedido delegado, e essas sessões descartáveis não aparecem no `--resume` do
Claude nem nas outras IAs; a marca é achada mesmo depois do `<timestamp>`/`<user_query>` que o Grok CLI 2.x acrescenta);
e conversa feita numa **pasta excluída** ou subpasta (monitor → opções `C`, `pastas_excluidas` no `config.json`), que
desde a 0.7.5 vale também para o que nasce nas outras IAs, não só para o que sai do Claude.

Servidores MCP locais (`node.exe`, `wsl.exe`…) abrem sem janela de console (o worker do app abria um terminal para
cada um a cada abertura).

**Grok CLI e Grok Build são ferramentas diferentes:** o Grok CLI (`grok`, da xAI, sessões em `~/.grok/sessions`) e o
Grok Build (antigo Cursor) têm conversas separadas; o TagTeam sincroniza os dois, cada um no seu formato.

## 🛠️ Comandos

```powershell
cd "$HOME\.claude\skills\tagteam\scripts"
python -I sincronizar.py                       # tudo, em todas as direções
python -I sincronizar.py --direcao cursor      # só Claude -> Grok Build (veja as outras no README em inglês)
python -I sincronizar.py --seco                # mostra o que faria, sem gravar
python -m unittest discover -p "test_*.py"     # 300+ testes
python -I dev.py pausar "motivo"               # mexendo nos scripts: as rodadas automáticas (hooks) não gravam por 8 h
python -I dev.py liberar                       # roda os testes; a pausa só sai com tudo verde
```

## 🤝 A passagem

```markdown
## Handoff to Gemini or Grok
- Request: o que foi pedido, em uma frase.
- Done: o que está pronto e verificado.
- In progress: o que ficou no meio.
- Next step: a primeira ação de quem continuar.
- Watch out: o que não fazer, onde estão as credenciais.
```

Para testar sem esperar o limite: `set TAGTEAM_HANDOFF_THRESHOLD=10`.

## 🙌 Contribua

Issues e PRs são bem-vindos ([CONTRIBUTING.md](CONTRIBUTING.md)). Se o TagTeam salvou o seu fluxo, uma ⭐ ajuda outras
pessoas a acharem.

## 📄 Licença

[MIT](LICENSE). Claude, Gemini, Antigravity, Grok, Grok Build, Cursor, OpenAI e Codex são marcas dos seus donos; o TagTeam é independente
(sem vínculo com Anthropic, Google, xAI, OpenAI ou Anysphere).
