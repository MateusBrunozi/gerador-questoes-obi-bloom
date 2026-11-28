"""
Peças compartilhadas entre as abas da interface.

A escolha da questão e a prévia são usadas por mais de uma aba. Cada widget
recebe uma `chave` distinta por aba: sem isso o Streamlit trata os seletores
como um widget só e as abas passam a interferir uma na outra.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import config
from objetivos import NIVEL_LABELS

# ── Rolagem ao topo ──────────────────────────────────────────────────
# O Streamlit não reposiciona a rolagem num `st.rerun()`: a tela nova é
# desenhada, mas a página continua onde estava. Isso dói na saída do TCLE,
# que é longo — a pessoa clica em "Começar" lá embaixo e cai no meio do
# formulário de geração, sem o título nem as abas à vista, sem entender que
# a tela mudou.
#
# Não há API oficial para isso, então vai por um componente HTML de altura
# zero que alcança o documento pai e rola. Os seletores são tentados em
# ordem porque o contêiner rolável do Streamlit já mudou de nome entre
# versões; `scrollingElement` é o fallback que vale em qualquer uma.
CHAVE_ROLAR_TOPO = "rolar_para_o_topo"


def pedir_rolagem_ao_topo() -> None:
    """Marca que a PRÓXIMA execução do script deve subir a página."""
    st.session_state[CHAVE_ROLAR_TOPO] = True


def rolar_ao_topo_se_pedido() -> None:
    """Consome a marca e emite a rolagem. Chamar uma vez por execução."""
    if not st.session_state.pop(CHAVE_ROLAR_TOPO, False):
        return
    components.html(
        """
        <script>
            function subir() {
                const doc = window.parent.document;
                const alvos = [
                    doc.querySelector('section.main'),
                    doc.querySelector('[data-testid="stAppViewContainer"]'),
                    doc.querySelector('[data-testid="stMain"]'),
                    doc.scrollingElement,
                ];
                for (const alvo of alvos) {
                    if (alvo && typeof alvo.scrollTo === 'function') {
                        alvo.scrollTo({top: 0, behavior: 'instant'});
                    }
                }
                window.parent.scrollTo({top: 0, behavior: 'instant'});
            }
            // Insistir por ~1,2 s, e não só uma vez: este componente carrega
            // ANTES de o resto da página terminar de ser desenhado. Na volta
            // ao TCLE, que é um bloco de texto longo, o conteúdo aparece
            // depois e leva a rolagem junto — três tentativas curtas não
            // seguravam.
            subir();
            requestAnimationFrame(subir);
            let tentativas = 0;
            const relogio = setInterval(() => {
                subir();
                if (++tentativas >= 12) clearInterval(relogio);
            }, 100);
            // Se a pessoa mexer na página nesse meio tempo, a vontade dela
            // ganha: insistir contra um gesto em andamento é pior do que não
            // ter subido.
            for (const ev of ['wheel', 'touchstart', 'keydown']) {
                window.parent.addEventListener(
                    ev, () => clearInterval(relogio),
                    {once: true, passive: true}
                );
            }
        </script>
        """,
        height=0,
    )

PASTA_BASE = Path(__file__).resolve().parent.parent

CHAVE_SESSAO = "sessao"
CHAVE_ADMIN = "admin_liberado"


def pasta_da_sessao_atual() -> Path | None:
    """A pasta da sessão da pessoa que está usando o navegador agora, se houver."""
    sessao = st.session_state.get(CHAVE_SESSAO)
    if not sessao:
        return None
    return PASTA_BASE / config.PASTA_SAIDA / "sessoes" / sessao["id_sessao"]


def admin_liberado() -> bool:
    """
    A sessão atual tem acesso de pesquisador? Só consulta, não desenha nada.

    Separado de `exigir_senha_admin` porque há lugares — a barra lateral — que
    precisam saber se devem exibir algo, sem que a pergunta em si faça
    aparecer um formulário de senha na tela do participante.

    Sem `GERADOR_SENHA_ADMIN` definida, devolve True: é o modo local, de
    desenvolvimento, em que não há participante nenhum para proteger.
    """
    if not os.environ.get("GERADOR_SENHA_ADMIN", "").strip():
        return True
    return bool(st.session_state.get(CHAVE_ADMIN))


def exigir_senha_admin(motivo: str = "") -> bool:
    """
    Bloqueia um painel atrás de uma segunda senha, só do pesquisador.
    Devolve True quando o conteúdo pode ser mostrado.

    Existe porque o site não pede senha para entrar — a entrada agora é o
    aceite do TCLE (ver app.py). Sem esta trava, qualquer participante com o
    link veria os comentários de todos os outros nos painéis agregados. A
    coleta é anônima e não há nomes ali, mas comentário livre é campo onde
    alguém se identifica sem querer.

    Ativa com a variável de ambiente GERADOR_SENHA_ADMIN. Sem ela definida, o
    painel fica aberto (era o comportamento de antes, quando uma senha única
    já filtrava quem chegava até aqui).
    """
    senha = os.environ.get("GERADOR_SENHA_ADMIN", "").strip()
    if not senha:
        return True
    if st.session_state.get(CHAVE_ADMIN):
        return True

    if motivo:
        st.info(motivo)
    with st.form(f"admin_{abs(hash(motivo)) % 10_000}"):
        digitada = st.text_input("Senha de administrador:", type="password")
        entrou = st.form_submit_button("Ver painel")
    if entrou:
        if digitada == senha:
            st.session_state[CHAVE_ADMIN] = True
            st.rerun()
        else:
            st.error("Senha incorreta.")
    return False


def carregar_arquivo(caminho: Path) -> tuple[dict, dict]:
    """
    Lê um JSON salvo pelo gerador (ou um caso de teste) e devolve
    (questao, objetivos).

    Vivia em critic.py. Com o Critic fora do escopo dos resultados, as abas que
    continuam no ar não devem depender daquele módulo só para abrir um arquivo.
    """
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    objetivos = dados.get("objetivos")
    if not objetivos:
        raise ValueError(
            f"{caminho.name} não traz o bloco 'objetivos'. São necessários os "
            "cinco objetivos educacionais para avaliar alinhamento."
        )
    return dados.get("questao", dados), objetivos


# Derivado do nível, e não escrito à mão, para o rótulo acompanhar
# automaticamente uma eventual troca da questão-âncora em config.NIVEL_FIXO.
ROTULO_FIXA = f"[{config.NIVEL_FIXO}]"


def caminho_questao_fixa() -> Path | None:
    """A questão-âncora de `config.QUESTAO_FIXA`, ou None se ela sumiu."""
    caminho = PASTA_BASE / config.PASTA_SAIDA / config.QUESTAO_FIXA
    return caminho if caminho.is_file() else None


def listar_questoes() -> dict[str, Path]:
    """
    JSONs disponíveis para avaliar: as da própria sessão + a questão fixa.

    A lista é curta de propósito. Ela já listou também os casos de teste do
    Critic e tudo que houvesse na pasta legada `questoes_geradas/` — e isso
    confunde quem está seguindo o roteiro, porque o participante não tem como
    saber quais daqueles arquivos são para ele avaliar. Agora aparecem só as
    quatro que ele gerou e a única que todo mundo avalia; as questões de
    outras pessoas continuam acessíveis pela caixa de seleção do seletor.

    Os casos de teste do Critic continuam no disco, em `_casos_teste/`, usados
    por `teste_offline.py` e pelo Critic de linha de comando — eles só não
    aparecem mais para o participante.
    """
    achados: dict[str, Path] = {}

    pasta_propria = pasta_da_sessao_atual()
    if pasta_propria and pasta_propria.exists():
        for arq in sorted(pasta_propria.glob("questao_*.json")):
            achados[f"[minha] {arq.name}"] = arq

    fixa = caminho_questao_fixa()
    if fixa:
        achados[f"{ROTULO_FIXA} {fixa.name}"] = fixa

    return achados


# Havia aqui uma `listar_questoes_de_outras_sessoes()`, ligada a uma caixa
# "Ver também questões de outras sessões" — a "avaliação aberta" opcional de
# uma versão anterior do roteiro. Saiu junto com a caixa: o protocolo agora é
# fechado (4 questões próprias + a questão fixa), e deixar o participante ver
# o que os outros geraram abre uma porta para contaminação entre avaliadores,
# que é justamente o que a questão fixa existe para medir sem ruído.


# A `escolher_questao()` ficava aqui: um seletor com rádio de origem
# ("arquivo salvo" / "enviar JSON") mais um dropdown de arquivo. Saiu quando
# a aba de feedback passou a listar as questões como expansores, um por
# nível, com marcação do que já foi avaliado — escolher num dropdown era
# justamente o que fazia a pessoa perder o fio e pular uma questão.
# Quem monta a lista agora é `listar_questoes()`, acima, lida direto pela aba.


def caixa_objetivos(objetivos: dict) -> str:
    """HTML da caixinha com as cinco dimensões."""
    return (
        f"<div class='dim-box'>"
        f"<b>Conceito:</b> {objetivos['conceito']}<br>"
        f"<b>Qualidade Central:</b> {objetivos['qualidade_central']}<br>"
        f"<b>Habilidade Central:</b> {objetivos['habilidade_central']}<br>"
        f"<b>Nível de Bloom:</b> "
        f"{NIVEL_LABELS.get(objetivos['nivel_bloom'], objetivos['nivel_bloom'])}<br>"
        f"<b>Contexto:</b> {objetivos['contexto']}"
        f"</div>"
    )


def mostrar_questao(
    questao: dict,
    objetivos: dict | None = None,
    mostrar_gabarito: bool = True,
) -> None:
    """
    Renderiza a questão.

    `mostrar_gabarito=False` é usado na aba de feedback enquanto a pessoa ainda
    está respondendo: ver a resposta antes de tentar contamina o julgamento
    sobre clareza e dificuldade.
    """
    if objetivos:
        st.markdown(caixa_objetivos(objetivos), unsafe_allow_html=True)
    st.markdown(questao.get("contexto", ""))
    st.markdown(f"**{questao.get('pergunta', '')}**")
    for letra, txt in questao.get("alternativas", {}).items():
        st.markdown(f"- **{letra})** {txt}")
    if mostrar_gabarito:
        st.markdown(f"Gabarito informado: `{questao.get('gabarito', '')}`")


def previa(questao: dict, objetivos: dict, titulo: str = "👁️ Ver a questão") -> None:
    with st.expander(titulo):
        mostrar_questao(questao, objetivos)
