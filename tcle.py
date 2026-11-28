"""
Termo de Consentimento Livre e Esclarecido (TCLE).

O texto fica aqui, versionado, e não solto na interface: cada registro de
consentimento grava a VERSÃO que a pessoa aceitou. Se o termo mudar depois
(por exigência do orientador ou do Comitê de Ética), os consentimentos antigos
continuam dizendo a que texto se referiam — que é exatamente o que se precisa
demonstrar se alguém questionar a coleta.

Texto aprovado pelo orientador em 13/10/2026, com os contatos preenchidos.
Antes disso ele circulou como minuta (`tcle-v1-minuta`), e a tela de entrada
exibia um aviso de que era provisório — ambos saíram na aprovação.

SE O TEXTO MUDAR DE NOVO: suba `VERSAO`. Os consentimentos já gravados
apontam para a versão vigente quando foram dados, e sobrescrever uma versão
em uso faria registros antigos declararem um texto que a pessoa não leu.
"""

from __future__ import annotations

VERSAO = "tcle-v1"

# Fica True apenas enquanto o texto ainda for minuta — nesse caso a tela de
# entrada avisa o participante de que o termo é provisório.
PENDENTE_APROVACAO = False

CONTATO_PESQUISADOR = "mateus.silva@estudante.ifgoiano.edu.br"
CONTATO_ORIENTADOR = "newarney@ifgoiano.edu.br"

TITULO = (
    "Geração automática de questões de múltipla escolha utilizando LLMs: "
    "uma abordagem aplicada à área da computação"
)

PESQUISADOR = "Mateus Brunozi"
ORIENTADOR = "Prof. Newarney Torrezão da Costa"
INSTITUICAO = "Instituto Federal Goiano — Campus Iporá"

DURACAO_ESTIMADA = "30 a 35 minutos"


def texto() -> str:
    """O termo completo, em Markdown, pronto para `st.markdown`."""
    return f"""
### Termo de Consentimento Livre e Esclarecido

**Pesquisa:** {TITULO}

**Pesquisador:** {PESQUISADOR} · **Orientador:** {ORIENTADOR}
**Instituição:** {INSTITUICAO}

---

#### Por que você está sendo convidado

Você está sendo convidado a participar de uma pesquisa de Trabalho de
Conclusão de Curso que avalia uma ferramenta de geração automática de questões
de múltipla escolha de lógica de programação, no estilo da Olimpíada Brasileira
de Informática (OBI), usando inteligência artificial executada localmente.

#### O que você vai fazer

Usar a ferramenta para gerar algumas questões, avaliar a qualidade de algumas
delas e responder a um questionário sobre a sua experiência de uso. A
participação leva cerca de **{DURACAO_ESTIMADA}** e acontece inteiramente pelo
site, no seu próprio ritmo.

#### Seus dados são anônimos

**Não é coletado o seu nome, e-mail ou qualquer dado que identifique você.**
Ao entrar, o sistema gera um código aleatório (por exemplo, `P-4f9a2c`) que
serve apenas para agrupar as suas respostas — ele não é ligado a você de
nenhuma forma, e nem o pesquisador consegue saber de quem é.

São registrados: a sua idade, se você é estudante ou docente, o seu
curso e período **ou** titulação e tempo de docência, as questões que você
gerar, as suas avaliações e as suas respostas ao questionário.

Os dados ficam armazenados no computador do pesquisador e serão usados de
forma **agregada** no texto do TCC e em eventuais publicações e apresentações
decorrentes dele. Nenhum comentário será publicado de modo que permita
identificar quem o escreveu.

#### Riscos e benefícios

Os riscos são mínimos: o desconforto possível é o cansaço de responder a um
questionário ou a frustração caso a ferramenta apresente falhas. Você pode
interromper a qualquer momento.

Você não recebe pagamento nem tem benefício direto. A sua contribuição ajuda a
avaliar se ferramentas desse tipo são úteis na preparação de avaliações.

#### Participação voluntária

A participação é **voluntária**. Você pode desistir a qualquer momento, basta
fechar a página — não há qualquer prejuízo ou penalidade para você.

**Atenção:** como os dados são anônimos, depois que você envia um formulário
não é possível localizar e excluir as *suas* respostas especificamente, porque
não há como saber quais são as suas. Se quiser desistir, faça isso **antes** de
enviar.

#### Dúvidas

Em caso de dúvidas sobre a pesquisa, entre em contato:

- Pesquisador: {CONTATO_PESQUISADOR}
- Orientador: {CONTATO_ORIENTADOR}

---

Ao marcar a caixa abaixo, você declara que **leu e compreendeu** as informações
acima e que **concorda em participar** voluntariamente desta pesquisa.
"""


def registro_consentimento(carimbo: str) -> dict:
    """
    O que fica gravado em `sessao.json` como prova do consentimento.

    Sem nome e sem IP de propósito — guardar qualquer um dos dois destruiria a
    anonimidade que o próprio termo promete. O que se registra é que ALGUÉM
    aceitou a versão X do texto em tal momento, o que é o suficiente para
    demonstrar que ninguém participou sem passar pela tela do termo.
    """
    return {
        "aceito": True,
        "versao_tcle": VERSAO,
        "aceito_em": carimbo,
        "texto_pendente_de_aprovacao": PENDENTE_APROVACAO,
    }
