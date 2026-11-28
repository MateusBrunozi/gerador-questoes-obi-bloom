"""
Aba de roteiro — a primeira que abre, logo depois do aceite do termo.

POR QUE EXISTE
Num teste com participantes reais (novembro/2026) as pessoas entraram e não
souberam o que fazer: a tela abria direto no formulário de geração, cheio de
campos — nível de Bloom, conceito, qualidade central, contexto —, sem dizer
que aquilo era a Etapa 1 de três, nem quantas questões gerar, nem que depois
viria uma avaliação. O roteiro existia, mas num arquivo .md fora do site.

Esta aba é o resumo desse roteiro, na tela, antes de qualquer campo. Ela não
substitui o `Roteiro de testes.md` enviado junto com o link — repete o
essencial para quem já está dentro e precisa saber onde pisar.

Mantida curta de propósito: um resumo que ninguém lê não guia ninguém. Os
detalhes ficam nos avisos de cada aba, onde a pessoa já está no contexto.
"""

from __future__ import annotations

import streamlit as st

import comum
import config
from objetivos import NIVEL_LABELS, NIVEIS_LISTA


def renderizar() -> None:
    tipo = st.session_state.get(comum.CHAVE_SESSAO, {}).get("tipo", "")

    st.subheader("Bem-vindo! Veja o que você vai fazer aqui")
    # O código da sessão saiu daqui: ele não ajuda a pessoa a fazer nada, e
    # nesta tela — que existe para orientar — só competia por atenção com as
    # etapas. Continua visível na barra lateral, para quem precisar citá-lo.
    st.caption(
        f"Perfil: **{tipo or 'não informado'}** · "
        "Tempo estimado: **30 a 35 minutos**"
    )

    st.info(
        "São **três etapas, nesta ordem**, uma em cada aba acima. "
        "Siga a ordem: ela existe para que a sua avaliação não seja "
        "influenciada pelo que vem depois."
    )

    niveis_lote = [n for n in NIVEIS_LISTA if n != config.NIVEL_FIXO]
    lista_niveis = ", ".join(NIVEL_LABELS[n] for n in niveis_lote)

    # ── etapa 1 ──────────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("### 1️⃣ Gerar questões · aba 🚀 Gerar questão")
        st.markdown(
            f"""
Gere **4 questões**, uma em cada nível: **{lista_niveis}**.

**Atalho:** abra **📦 Gerar as questões do roteiro** e clique no botão. Ele
faz as quatro de uma vez, com temas sorteados, em cerca de 2 minutos. Se
preferir escolher os temas, gere uma de cada vez.

O **gabarito fica oculto** — você vai tentar resolver as questões na próxima
etapa, e saber a resposta antes tiraria o sentido disso.
"""
        )

    # ── etapa 2 ──────────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("### 2️⃣ Avaliar questões · aba 💬 Feedback humano")
        st.markdown(
            f"""
Avalie **5 questões**: as 4 que você gerou mais a **questão fixa**
(nível {NIVEL_LABELS[config.NIVEL_FIXO]}, marcada `[{config.NIVEL_FIXO}]`),
que é a mesma para todos os participantes.

Cada uma fica numa faixa, identificada pelo nível. As que **faltam** ficam em
🟡 amarelo; as já enviadas viram 🟢 verde. Uma barra no topo mostra quanto
falta, então não tem como se perder.

Em cada questão: **tente resolver primeiro**, marque a sua resposta e clique
em **Responder e ver o gabarito** — ele aparece dizendo se bate ou não com a
sua, e você vai precisar dele para o critério de **Correção**. Depois pontue
os cinco critérios, dê a nota e termine com um **comentário**: é a parte mais
valiosa, mesmo que curto.
"""
        )

    # ── etapa 3 ──────────────────────────────────────────────────────
    with st.container(border=True):
        st.markdown("### 3️⃣ Responder o questionário · aba 📐 Aceitação (TAM)")
        st.markdown(
            """
16 afirmações curtas sobre a **ferramenta** (não sobre as questões), numa
escala de 1 a 5. As perguntas já vêm ajustadas ao seu perfil.

Responda **só depois** de usar o site de verdade, e preencha com sinceridade
o campo de **minutos de uso** — é o único registro de que você realmente
testou antes de opinar. Pode ser respondido **uma vez só**.
"""
        )

    st.divider()
    with st.expander("❓ Dúvidas frequentes"):
        st.markdown(
            """
**As questões saem com erro, é normal?**
Sim, e é isso que está sendo medido. A ferramenta usa inteligência artificial
rodando localmente, e ela erra. Avalie com nota baixa e **explique o problema
no comentário** — esse é justamente o dado mais útil.

**A geração está demorando.**
Cada questão leva de 20 a 40 segundos. Se outra pessoa estiver gerando ao
mesmo tempo, a sua entra numa fila e o site avisa quantas estão na frente.
Não feche a aba.

**Errei meu perfil (estudante/professor) na entrada.**
Abra a barra lateral pela seta **»** no canto superior esquerdo, clique em
**Encerrar sessão** e entre de novo.

**Nada vem preenchido no formulário de avaliação.**
É de propósito: um valor já marcado seria indistinguível de uma resposta sua.
Se faltar algum campo, o envio é recusado e o site diz exatamente o que falta.

**Meus dados são anônimos?**
Sim. Não é pedido nome nem e-mail. O código `p-…` que aparece na barra
lateral é sorteado e serve só para agrupar as suas respostas.
"""
        )

    st.success(
        "Pronto para começar? Vá para a aba **🚀 Gerar questão**, aqui em cima."
    )
