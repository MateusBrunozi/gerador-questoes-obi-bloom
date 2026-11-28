"""
Interface web do gerador de questões OBI — versão agosto.

Executar:
    streamlit run app.py
ou pelo atalho iniciar_servidor.bat

Diferente da interface anterior, aqui a entrada não é um campo de texto livre:
são as cinco dimensões de objetivos educacionais de Cheng et al. (2025), que
podem ser sorteadas (com seed, para reprodutibilidade) e editadas uma a uma.
"""

import json
import os
import random
import sys
from datetime import datetime

import requests
import streamlit as st

# O pacote do gerador fica um nível acima desta pasta.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cliente
import comum
import config
import fila
import gerador
import prompts
import sessao
import tam
import tcle
import aba_feedback
import aba_roteiro
import aba_tam
from objetivos import (
    CONCEITOS,
    CONTEXTOS_LUDICOS,
    NIVEIS_LISTA,
    NIVEL_LABELS,
    QUALIDADES_CENTRAIS,
    ObjetivosEducacionais,
    sortear_objetivos,
)

# ──────────────────────────────────────────────
# CONFIGURAÇÃO DA PÁGINA
# ──────────────────────────────────────────────
st.set_page_config(
    page_title="Gerador OBI — Objetivos Educacionais",
    page_icon="🎓",
    layout="wide",
    # Recolhida por padrão: a tela que o participante abre não tem barra
    # lateral nenhuma, só a seta do Streamlit no canto para quem precisar
    # dela. O conteúdo dentro dela também é filtrado (ver a montagem da
    # barra, mais abaixo) — a seta abre uma barra que já não tem os
    # controles de modelo.
    initial_sidebar_state="collapsed",
)


# ──────────────────────────────────────────────
# ENTRADA: CONSENTIMENTO, SEM IDENTIFICAÇÃO
# ──────────────────────────────────────────────
# A entrada do site já foi senha fixa, depois nome, e agora é o aceite do
# TCLE. Nome saiu de vez: a coleta é anônima, então não há em lugar nenhum um
# campo que peça nome ou apelido. A pessoa aceita o termo e recebe um código
# aleatório, que isola o que ela gera e responde em
# questoes_geradas/sessoes/<id_sessao>/ sem dizer quem ela é (ver sessao.py).
#
# O painel agregado de resultados CONTINUA atrás de uma segunda senha. Ele não
# expõe mais nomes — não existem —, mas expõe os comentários livres de todo
# mundo, onde alguém pode se identificar sem querer. Ver
# comum.exigir_senha_admin() e a variável GERADOR_SENHA_ADMIN.
# Interruptor dos controles de modelo na barra lateral, para quando não há
# senha configurada. Fica no session_state, não em disco: vale só para a aba
# aberta, e a próxima pessoa começa com a barra limpa de novo.
CHAVE_CONFIG_MODELO = "mostrar_config_modelo"

# Gabarito revelado na aba de geração. Volta a False a cada nova questão: o
# estado é "já vi a resposta DESTA questão", não uma preferência da pessoa.
CHAVE_REVELAR = "revelar_gabarito"


def _consentir() -> None:
    if comum.CHAVE_SESSAO in st.session_state:
        return

    st.title("🎓 Gerador de Questões OBI")
    st.caption("Teste para o TCC — geração automática de questões da OBI com IA local.")

    # O aviso de "minuta" aparecia aqui enquanto tcle.PENDENTE_APROVACAO era
    # True. Com o texto aprovado, ele sai sozinho — mas a condição continua,
    # para o aviso voltar automaticamente se uma revisão futura reabrir o
    # termo (ver tcle.py).
    if tcle.PENDENTE_APROVACAO:
        st.warning(
            "⚠️ **Versão de teste deste termo.** O texto abaixo ainda é uma "
            "minuta, não aprovada pelo orientador nem por Comitê de Ética. "
            "Não use esta tela para coleta de dados definitiva."
        )

    with st.container(border=True):
        st.markdown(tcle.texto())

    aceitou = st.checkbox(
        "**Li e concordo em participar voluntariamente desta pesquisa.**",
        key="aceite_tcle",
    )

    # O perfil é perguntado AQUI, e não no questionário, porque é ele que
    # define quais itens do TAM a pessoa vai ver. Perguntar no formulário
    # significaria desenhar o formulário antes de saber o que mostrar.
    st.markdown("**Para continuar, informe o seu perfil:**")
    tipo = st.radio(
        "Você é:",
        tam.TIPOS_PARTICIPANTE,
        index=None,
        key="tipo_participante",
        help="O questionário final é adaptado ao seu perfil — por isso a "
             "pergunta vem antes.",
    )

    pronto = aceitou and tipo is not None

    # O botão só habilita com as duas coisas resolvidas. Um botão que aceita o
    # clique e depois reclama deixa a pessoa achar que consentiu quando não
    # consentiu.
    if st.button("Começar", type="primary", disabled=not pronto):
        st.session_state[comum.CHAVE_SESSAO] = sessao.iniciar(
            consentiu=True, tipo=tipo
        )
        # O botão fica no fim de um termo longo. Sem isto a pessoa clica lá
        # embaixo e a tela nova abre na mesma altura — no meio do formulário
        # de geração, sem o título nem as abas à vista.
        comum.pedir_rolagem_ao_topo()
        st.rerun()

    if not pronto:
        faltando = []
        if not aceitou:
            faltando.append("marque a caixa de concordância")
        if tipo is None:
            faltando.append("informe o seu perfil")
        st.caption(
            f"Para habilitar o botão, {' e '.join(faltando)}. Se preferir não "
            "participar, basta fechar esta página."
        )

    st.stop()


# ANTES do portão, não depois: `_consentir()` termina em `st.stop()` quando
# não há sessão, então uma chamada posterior nunca rodaria na tela do TCLE —
# e é justamente para lá que o "Encerrar sessão" manda a pessoa de volta.
comum.rolar_ao_topo_se_pedido()

_consentir()

st.markdown("""
<style>
    .gabarito-badge {
        display: inline-block;
        background-color: #2e7d32;
        color: white;
        padding: 4px 14px;
        border-radius: 15px;
        font-weight: bold;
    }
    .origem-obi {
        display: inline-block;
        background-color: #1565c0;
        color: white;
        padding: 2px 10px;
        border-radius: 12px;
        font-size: 0.75rem;
        font-weight: bold;
    }
    .origem-sint {
        display: inline-block;
        background-color: #ef6c00;
        color: white;
        padding: 2px 10px;
        border-radius: 12px;
        font-size: 0.75rem;
        font-weight: bold;
    }
    .dim-box {
        background-color: rgba(128,128,128,0.08);
        border-left: 4px solid #1E88E5;
        border-radius: 6px;
        padding: 12px 16px;
        margin-bottom: 10px;
    }

    /* Navegação maior e centralizada. Os participantes do teste de
       novembro/2026 não perceberam que as abas eram as ETAPAS do roteiro:
       pequenas e encostadas na margem esquerda, pareciam um detalhe da
       página em vez do caminho a seguir.

       É CSS sobre interno de biblioteca: se um dia os botões voltarem ao
       tamanho padrão depois de atualizar o Streamlit, é aqui que se olha.
       Nada quebra, só volta ao visual padrão. */
    div[data-testid="stButtonGroup"] button {
        font-size: 1.02rem;
        font-weight: 600;
        padding: 12px 20px;
    }
    /* No celular os quatro botões comem a tela; menores, continuam
       legíveis. */
    @media (max-width: 640px) {
        div[data-testid="stButtonGroup"] button {
            font-size: 0.85rem;
            padding: 8px 10px;
        }
    }
</style>
""", unsafe_allow_html=True)

DESCRICOES_BLOOM = {
    "lembrar":     "Recuperar informações da memória. Reconhecer e identificar o que está explícito no enunciado.",
    "compreender": "Demonstrar entendimento. Interpretar tabelas, diagramas e processos, traduzindo a informação.",
    "aplicar":     "Executar um procedimento dado ou aplicar uma regra conhecida a um caso concreto.",
    "analisar":    "Decompor o problema, examinar restrições simultâneas e suas interdependências.",
    "avaliar":     "Julgar validade, viabilidade ou otimalidade a partir de critérios dados.",
}


# ──────────────────────────────────────────────
# BARRA LATERAL
# ──────────────────────────────────────────────
with st.sidebar:
    # Os controles de modelo ficam atrás da senha de pesquisador. Durante a
    # coleta quem abre o link é participante, e um campo visível é um convite
    # a mexer: trocar o modelo, a temperatura ou o número de exemplos faria
    # cada pessoa rodar um experimento diferente, enquanto o ROTEIRO-1 exige
    # esses parâmetros FIXOS para que as respostas sejam comparáveis entre si.
    #
    # Travados, os valores vêm de config.py — os mesmos que o gerador de
    # linha de comando usa, então a coleta pela web e a bateria do roteiro
    # rodam na mesma configuração.
    #
    # Ocultos por PADRÃO, com ou sem senha configurada. Isto já dependeu de
    # `GERADOR_SENHA_ADMIN` estar definida, e o resultado era traiçoeiro: o
    # `iniciar_servidor.bat` não define a senha, então na máquina do
    # pesquisador a barra aparecia inteira — justamente onde se confere se a
    # proteção funciona. Agora o padrão é o mesmo nos dois caminhos.
    _config_visivel = bool(
        st.session_state.get(comum.CHAVE_ADMIN)
        or st.session_state.get(CHAVE_CONFIG_MODELO)
    )

    if _config_visivel:
        st.header("⚙️ Modelo")

        lm_host = st.text_input("URL do LM Studio:", value="http://localhost:1234")

        # Escolher de uma lista evita o erro "Invalid model identifier": o LM
        # Studio exige o id exato de /v1/models, que nem sempre é o nome
        # exibido na interface dele (hoje leva o prefixo do publicador).
        config.LM_STUDIO_URL = f"{lm_host.rstrip('/')}/v1/chat/completions"
        modelos_carregados = [
            m for m in cliente.listar_modelos() if "embed" not in m.lower()
        ]
        if modelos_carregados:
            indice = (modelos_carregados.index(config.MODEL_NAME)
                      if config.MODEL_NAME in modelos_carregados else 0)
            modelo = st.selectbox("Modelo:", modelos_carregados, index=indice)
        else:
            st.warning("Não consegui listar os modelos — o LM Studio está no ar?")
            modelo = st.text_input("Nome do modelo:", value=config.MODEL_NAME)
        temperatura = st.slider(
            "Temperatura:", 0.0, 1.0, value=config.TEMPERATURE, step=0.05,
            help="Cheng et al. (2025), Apêndice A.5, usam 0.7.",
        )
        max_tokens = st.number_input(
            "max_tokens:", min_value=1024, max_value=16384,
            value=config.MAX_TOKENS, step=512,
        )
        tentativas_max = st.number_input(
            "Tentativas em caso de falha:", min_value=1, max_value=6,
            value=config.MAX_TENTATIVAS,
        )

        if st.button("🔌 Testar conexão", use_container_width=True):
            try:
                resp = requests.get(f"{lm_host.rstrip('/')}/v1/models", timeout=5)
                if resp.ok:
                    ids = [m.get("id", "") for m in resp.json().get("data", [])]
                    st.success(
                        "Conectado. Modelos carregados: "
                        + (", ".join(ids) if ids else "nenhum")
                    )
                else:
                    st.error(f"HTTP {resp.status_code}")
            except Exception as e:
                st.error(f"Não foi possível conectar: {e}")

        st.divider()
        st.header("📎 Few-shot")

        n_exemplos = st.slider(
            "Exemplos por nível:", 0, 5, value=config.N_EXEMPLOS,
            help="0 equivale a zero-shot.",
        )

        st.divider()
        st.caption(f"Versão do prompt: `{prompts.VERSAO_PROMPT}`")
        st.caption("Entrada estruturada nas 5 dimensões de Cheng et al. (2025).")
        st.caption(
            "O nível 6 (Criar) está fora do escopo: o corpus da OBI tem apenas "
            "1 questão nesse nível, insuficiente para o few-shot."
        )
        st.divider()
    else:
        # Participante: nenhum controle de modelo na tela. Os valores vêm de
        # config.py, iguais para todo mundo.
        lm_host = config.LM_STUDIO_URL.rsplit("/v1/", 1)[0]
        modelo = config.MODEL_NAME
        temperatura = config.TEMPERATURE
        max_tokens = config.MAX_TOKENS
        tentativas_max = config.MAX_TENTATIVAS
        n_exemplos = config.N_EXEMPLOS


    _sessao_atual = st.session_state[comum.CHAVE_SESSAO]
    st.caption(f"🔑 Seu código: **{_sessao_atual['id_sessao']}**")
    st.caption(
        "Código anônimo, sorteado ao acaso — serve só para agrupar as suas "
        "respostas. Nenhum nome é registrado."
    )
    if st.button("Encerrar sessão", use_container_width=True):
        # Limpa tudo que é específico da pessoa, inclusive o desbloqueio do
        # painel admin e o "já respondeu o TAM": pensado para quando a mesma
        # máquina é reaproveitada entre participantes (ver Roteiro 2, cenário
        # acompanhado) — sem isso, a próxima pessoa herdaria acesso ao painel
        # de resultados de quem usou antes, ou ficaria travada no TAM.
        #
        # "aceite_tcle" entra na lista por um motivo mais sério que os outros:
        # se a caixa do termo continuasse marcada, a próxima pessoa encontraria
        # o consentimento já dado e entraria sem nunca ter consentido.
        # "tipo_participante" pelo mesmo motivo, em menor grau: a próxima
        # pessoa herdaria o perfil da anterior e responderia o questionário
        # errado sem perceber.
        for _chave in (
            comum.CHAVE_SESSAO,
            comum.CHAVE_ADMIN,
            "aceite_tcle",
            "tipo_participante",
            CHAVE_CONFIG_MODELO,
            "ultimo_resultado",
            "ultimo_lote",
            CHAVE_REVELAR,
            "ultima_avaliacao",
            "tam_respondido_na_sessao",
        ):
            st.session_state.pop(_chave, None)
        # As do lote são dinâmicas (uma por posição), então saem por prefixo.
        for _k in [k for k in st.session_state if k.startswith(f"{CHAVE_REVELAR}_lote_")]:
            st.session_state.pop(_k, None)
        # Volta para o TCLE, que é longo: sem subir, a pessoa cai no meio do
        # termo em vez de no começo dele.
        comum.pedir_rolagem_ao_topo()
        st.rerun()

    # Porta de entrada do pesquisador para os controles de modelo. Fica
    # recolhida e no rodapé de propósito: quem está participando não tem
    # motivo para abrir, e quem precisa sabe onde está. Some assim que os
    # controles aparecem, para não virar um botão sem função.
    #
    # Com senha configurada, pede a senha. Sem senha (modo local), é só um
    # interruptor: não há o que proteger, mas o padrão continua oculto, para
    # a tela ser a mesma que o participante vai ver.
    if not _config_visivel:
        with st.expander("🔒 Pesquisador"):
            if comum.admin_liberado():
                st.checkbox(
                    "Mostrar controles do modelo",
                    key=CHAVE_CONFIG_MODELO,
                    help="Sem senha configurada nesta execução "
                         "(GERADOR_SENHA_ADMIN em branco).",
                )
            else:
                comum.exigir_senha_admin(
                    "Libera os parâmetros do modelo nesta barra."
                )


# Aplica as escolhas da barra lateral ao módulo de configuração antes de gerar.
config.LM_STUDIO_URL = f"{lm_host.rstrip('/')}/v1/chat/completions"
config.MODEL_NAME = modelo
config.TEMPERATURE = temperatura
config.MAX_TOKENS = int(max_tokens)
config.MAX_TENTATIVAS = int(tentativas_max)

# Recarrega os exemplos se o número escolhido na barra lateral mudou.
if n_exemplos != config.N_EXEMPLOS:
    config.N_EXEMPLOS = n_exemplos
    gerador.EXEMPLOS = gerador.carregar_exemplos()


# ──────────────────────────────────────────────
# PAINEL PRINCIPAL
# ──────────────────────────────────────────────
st.title("🎓 Gerador de Questões OBI")
st.markdown(
    "Geração a partir de **objetivos educacionais estruturados** — o framework "
    "de Cheng et al. (2025) adaptado para a OBI Iniciação."
)
st.divider()

def aba_gerar() -> None:
    # ──────────────────────────────────────────────
    # CAMINHO PRINCIPAL: AS QUESTÕES DO ROTEIRO
    # ──────────────────────────────────────────────
    # Fica no TOPO e fora de expansor por um motivo medido: na coleta de
    # novembro/2026 este botão estava no fim da aba, recolhido, e vários
    # participantes nem o viram — geraram à mão o que quiseram, ou nem isso.
    # O protocolo precisa de uma questão por nível de Bloom; se o caminho
    # certo não é o mais visível, ele não é o caminho seguido.
    #
    # Os níveis são FIXOS: exatamente os que o participante vai avaliar. O de
    # `config.NIVEL_FIXO` (Lembrar) fica de fora porque essa questão já está
    # pronta e é a mesma para todo mundo.
    NIVEIS_DO_ROTEIRO = [n for n in NIVEIS_LISTA if n != config.NIVEL_FIXO]

    with st.container(border=True):
        st.markdown("### 📦 Comece por aqui — gere as questões do roteiro")
        st.markdown(
            "Um clique gera **uma questão em cada nível** que você vai "
            f"avaliar: **{', '.join(NIVEL_LABELS[n] for n in NIVEIS_DO_ROTEIRO)}**. "
            "Os temas são sorteados na hora e tudo é salvo automaticamente."
        )

        col_a, col_b = st.columns([1, 2])
        quantas = col_a.number_input(
            "Quantas?",
            min_value=1, max_value=len(NIVEIS_DO_ROTEIRO),
            value=len(NIVEIS_DO_ROTEIRO), step=1,
            key="lote_quantas",
            help="O roteiro pede as quatro.",
        )
        niveis_lote = NIVEIS_DO_ROTEIRO[: int(quantas)]
        with col_b:
            st.write("")
            lote_btn = st.button(
                f"🚀 Gerar {int(quantas)} "
                + ("questão" if int(quantas) == 1 else "questões")
                + " e salvar",
                type="primary",
                use_container_width=True,
                key="lote_btn",
            )

        st.caption(
            f"Leva cerca de {int(quantas) * 25 // 60} a "
            f"{int(quantas) * 40 // 60 + 1} minutos — **não feche a aba**. "
            f"O nível **{NIVEL_LABELS[config.NIVEL_FIXO]}** não entra: essa "
            "questão já está pronta e é a mesma para todos, e você a encontra "
            "na aba 💬 Feedback humano."
        )

    st.divider()
    # O fluxo manual continua abaixo, mas enquadrado como alternativa: quem
    # só precisa cumprir o roteiro já resolveu tudo no bloco acima.
    st.markdown(
        "#### Ou monte uma questão por vez"
    )
    st.caption(
        "Só se quiser escolher o tema e o nível você mesmo. Para seguir o "
        "roteiro, o botão acima basta."
    )

    st.subheader("1. Nível cognitivo")

    col_n1, col_n2 = st.columns([2, 3])
    with col_n1:
        nivel = st.selectbox(
            "Nível da Taxonomia de Bloom:",
            options=NIVEIS_LISTA,
            index=3,
            format_func=lambda n: (
                f"{NIVEL_LABELS[n]} ({len(gerador.EXEMPLOS.get(n, []))} ex.)"
            ),
        )
    with col_n2:
        st.info(f"**{NIVEL_LABELS[nivel]}** — {DESCRICOES_BLOOM[nivel]}")

    st.subheader("2. Objetivos educacionais")
    st.caption(
        "As cinco dimensões do Apêndice A.2 de Cheng et al. (2025). "
        "Sorteie e edite o que quiser — o nível de Bloom vem da seção acima."
    )

    # Estado do sorteio: mantém os valores entre execuções do script.
    if "sorteio" not in st.session_state or st.session_state.get("sorteio_nivel") != nivel:
        st.session_state.sorteio = sortear_objetivos(nivel)
        st.session_state.sorteio_nivel = nivel

    col_s1, col_s2 = st.columns([1, 3])
    with col_s1:
        seed_txt = st.text_input(
            "Seed:", value="", placeholder="opcional",
            help="Um número aqui torna o sorteio reprodutível — útil para repetir "
                 "um experimento exatamente.",
        )
    with col_s2:
        st.write("")
        if st.button("🎲 Sortear objetivos", use_container_width=True):
            rng = random.Random(int(seed_txt)) if seed_txt.strip().isdigit() else random.Random()
            st.session_state.sorteio = sortear_objetivos(nivel, rng=rng)
            st.session_state.sorteio_nivel = nivel

    s = st.session_state.sorteio

    col_a, col_b = st.columns(2)
    with col_a:
        lista_conceitos = list(CONCEITOS.keys())
        conceito = st.selectbox(
            "**Conceito** — o conteúdo avaliado",
            options=lista_conceitos,
            index=lista_conceitos.index(s.conceito) if s.conceito in lista_conceitos else 0,
        )
        qualidade = st.selectbox(
            "**Qualidade Central** — a competência desenvolvida",
            options=QUALIDADES_CENTRAIS,
            index=(QUALIDADES_CENTRAIS.index(s.qualidade_central)
                   if s.qualidade_central in QUALIDADES_CENTRAIS else 0),
        )

    with col_b:
        habilidade = st.text_area(
            "**Habilidade Central** — a capacidade concreta exigida do aluno",
            value=s.habilidade_central,
            height=100,
        )
        contexto = st.text_area(
            "**Contexto** — o cenário lúdico em que o problema é ambientado",
            value=s.contexto,
            height=100,
        )

    with st.expander("💡 Exemplo de contexto"):
        st.write(" · ".join(f"`{c}`" for c in CONTEXTOS_LUDICOS))

    # ──────────────────────────────────────────────
    # EXEMPLOS FEW-SHOT DO NÍVEL
    # ──────────────────────────────────────────────
    exemplos_nivel = gerador.EXEMPLOS.get(nivel, [])
    with st.expander(
        f"🔍 Os {len(exemplos_nivel)} exemplos reais da OBI que guiam o modelo neste nível"
    ):
        if not exemplos_nivel:
            st.info("Nenhum exemplo: o modelo vai gerar em regime zero-shot.")
        for idx, ex in enumerate(exemplos_nivel, 1):
            origem = ex.get("origem", "?")
            classe = "origem-obi" if origem == "obi" else "origem-sint"
            texto_origem = "questão real da OBI" if origem == "obi" else f"origem: {origem}"
            st.markdown(
                f"**Exemplo {idx}** &nbsp; "
                f"<span class='{classe}'>{texto_origem}</span>",
                unsafe_allow_html=True,
            )
            obj_ex = ex["objetivos"]
            st.caption(
                f"Conceito: {obj_ex['conceito']} · "
                f"Qualidade: {obj_ex['qualidade_central']} · "
                f"Contexto: {obj_ex['contexto']}"
            )
            q = ex["questao"]
            st.markdown(q.get("contexto", ""))
            st.markdown(f"**{q.get('pergunta', '')}**")
            for letra, txt in q.get("alternativas", {}).items():
                st.markdown(f"- **{letra})** {txt}")
            st.markdown(f"Gabarito: `{q.get('gabarito', '')}`")
            st.divider()

    with st.expander("🧾 Ver o prompt exato que será enviado"):
        try:
            preview = ObjetivosEducacionais(
                conceito=conceito,
                qualidade_central=qualidade,
                habilidade_central=habilidade,
                nivel_bloom=nivel,
                contexto=contexto,
            )
            st.markdown("**Prompt do sistema**")
            st.code(prompts.montar_system_prompt(nivel), language="text")
            st.markdown("**Mensagem final do usuário**")
            st.code(prompts.montar_pedido(preview), language="text")
            msgs = gerador.montar_mensagens(preview)
            chars = sum(len(m["content"]) for m in msgs)
            st.caption(
                f"{len(msgs)} mensagens · ~{chars} caracteres · ~{chars // 3} tokens "
                f"(+ até {config.MAX_TOKENS} de resposta). Confirme que o contexto do "
                f"modelo no LM Studio comporta isso."
            )
        except ValueError as e:
            st.warning(f"Objetivos incompletos: {e}")

    st.write("")
    gerar_btn = st.button("🚀 Gerar questão", type="primary", use_container_width=True)

    if lote_btn:
        # Zera os "já revelei" do lote anterior: as chaves são por POSIÇÃO, e
        # sem isto a questão 1 do lote novo nasceria com o gabarito à mostra
        # porque alguém revelou a questão 1 do lote passado.
        for _k in [k for k in st.session_state if k.startswith(f"{CHAVE_REVELAR}_lote_")]:
            st.session_state.pop(_k, None)

        resultados: list[dict] = []
        falhas: list[str] = []
        # Guardado para ser exibido FORA do `st.status`: o painel de status
        # se fecha ao terminar, e a mensagem lá dentro ia junto — a pessoa
        # via só "Lote interrompido", sem saber que o LM Studio estava
        # fechado, que é a causa mais comum.
        erro_fatal: str | None = None
        with st.status(
            f"Gerando {int(quantas)} questões…", expanded=True
        ) as status:
            barra = st.progress(0.0)
            for i, nivel_i in enumerate(niveis_lote, start=1):
                st.write(f"**{i}/{len(niveis_lote)}** — {NIVEL_LABELS[nivel_i]}…")
                obj_i = sortear_objetivos(nivel_i)
                try:
                    # O lugar na fila é pedido A CADA questão, não uma vez
                    # para o lote inteiro: um lote de 10 seguraria a fila por
                    # cinco minutos, e quem só quer uma questão ficaria preso
                    # atrás dele. Assim os pedidos se intercalam.
                    with fila.vez():
                        r = gerador.gerar_questao(obj_i, verboso=False)
                except fila.FilaCheia as e:
                    status.update(label="Lote interrompido", state="error")
                    erro_fatal = f"{e} As questões já geradas foram salvas."
                    break
                except RuntimeError as e:
                    # Erro não recuperável (modelo inválido, LM Studio fora do
                    # ar): insistir nas demais só repetiria a mesma falha.
                    status.update(label="Lote interrompido", state="error")
                    erro_fatal = str(e)
                    break

                if not r.get("ok"):
                    erros = "; ".join(r["validacao"]["erros"]) or "sem detalhe"
                    falhas.append(f"{NIVEL_LABELS[nivel_i]}: {erros}")
                    st.write(f"   ⚠️ falhou — {erros}")
                else:
                    r["meta"]["id_sessao"] = (
                        st.session_state[comum.CHAVE_SESSAO]["id_sessao"]
                    )
                    caminho = gerador.salvar(
                        r, pasta=comum.pasta_da_sessao_atual()
                    )
                    r["_arquivo"] = str(caminho)
                    resultados.append(r)
                    st.write(f"   ✅ salva em `{caminho.name}`")

                barra.progress(i / len(niveis_lote))
            else:
                status.update(
                    label=f"{len(resultados)} de {len(niveis_lote)} geradas",
                    state="complete",
                )

        # Fora do `with st.status(...)`, para a mensagem sobreviver ao
        # fechamento do painel.
        if erro_fatal:
            st.error(f"**Lote interrompido.** {erro_fatal}")

        st.session_state.ultimo_lote = {
            "resultados": resultados,
            "falhas": falhas,
            "total": len(niveis_lote),
        }
        # Some com o resultado avulso: senão a tela mostraria o resumo do lote
        # E o painel detalhado de uma questão antiga logo abaixo, e não há como
        # a pessoa saber que aquela não faz parte do lote.
        st.session_state.pop("ultimo_resultado", None)

    lote = st.session_state.get("ultimo_lote")
    if lote:
        st.divider()
        if lote["resultados"]:
            st.success(
                f"**{len(lote['resultados'])} de {lote['total']} questões "
                "geradas e salvas.** Vá para a aba 💬 Feedback humano: elas "
                "já estão lá, junto com a questão fixa — são essas que você "
                "vai avaliar."
            )
            st.caption(
                "O gabarito de cada uma fica oculto — você vai resolvê-las na "
                "aba 💬 Feedback humano."
            )
            for i, r in enumerate(lote["resultados"]):
                nome = NIVEL_LABELS[r["objetivos"]["nivel_bloom"]]
                with st.expander(f"**{nome}** — {r['questao']['pergunta'][:70]}…"):
                    comum.mostrar_questao(
                        r["questao"], r["objetivos"], mostrar_gabarito=False
                    )
                    # Uma chave por questão do lote: revelar uma não pode
                    # revelar as outras quatro de brinde.
                    chave = f"{CHAVE_REVELAR}_lote_{i}"
                    if st.session_state.get(chave):
                        st.success(
                            f"Gabarito: **{r['questao'].get('gabarito', '')}**"
                        )
                        st.caption(r["questao"].get("justificativa_tecnica", ""))
                    elif st.button("🔓 Revelar gabarito", key=f"btn_{chave}"):
                        st.session_state[chave] = True
                        st.rerun()
        if lote["falhas"]:
            st.warning(
                "**Não saíram:**\n\n"
                + "\n".join(f"- {f}" for f in lote["falhas"])
                + "\n\nGere essas avulsas, ou rode o lote de novo — o modelo "
                "não é determinístico e a mesma pedida costuma funcionar na "
                "segunda vez."
            )


    # ──────────────────────────────────────────────
    # GERAÇÃO
    # ──────────────────────────────────────────────
    if gerar_btn:
        try:
            objetivos = ObjetivosEducacionais(
                conceito=conceito,
                qualidade_central=qualidade,
                habilidade_central=habilidade,
                nivel_bloom=nivel,
                contexto=contexto,
            )
        except ValueError as e:
            st.error(f"Objetivos educacionais incompletos: {e}")
            return

        na_frente = fila.quantos_na_frente()
        aviso = (
            f"Gerando questão de nível '{NIVEL_LABELS[nivel]}'…"
            if na_frente == 0 else
            f"Na fila: {na_frente} geração(ões) à frente. A sua começa em "
            "seguida — não feche a aba."
        )
        with st.spinner(aviso):
            try:
                # Uma geração por vez em todo o servidor. Sem isto, dois
                # participantes simultâneos disputam o cache do modelo, a
                # velocidade despenca e os dois estouram o tempo — ver fila.py.
                with fila.vez():
                    resultado = gerador.gerar_questao(objetivos, verboso=False)
            except fila.FilaCheia as e:
                st.error(f"{e} Tente de novo em alguns minutos.")
                return
            except RuntimeError as e:
                st.error(str(e))
                return

        if seed_txt.strip().isdigit():
            resultado["meta"]["seed"] = int(seed_txt)
        resultado["meta"]["id_sessao"] = st.session_state[comum.CHAVE_SESSAO]["id_sessao"]

        # Salva direto na pasta da sessão — sem isso, a pessoa geraria a
        # questão e ainda precisaria lembrar de clicar em "Salvar" para ela
        # aparecer na lista da aba de feedback (ver comum.listar_questoes).
        caminho_auto = gerador.salvar(resultado, pasta=comum.pasta_da_sessao_atual())
        resultado["_arquivo"] = str(caminho_auto)

        st.session_state.ultimo_resultado = resultado
        # Pelo mesmo motivo do inverso, no lote: uma tela, um resultado.
        st.session_state.pop("ultimo_lote", None)
        # Questão nova, gabarito oculto de novo.
        st.session_state[CHAVE_REVELAR] = False


    # ──────────────────────────────────────────────
    # RESULTADO
    # ──────────────────────────────────────────────
    resultado = st.session_state.get("ultimo_resultado")

    if resultado:
        st.divider()
        questao = resultado.get("questao")
        val = resultado["validacao"]
        meta = resultado["meta"]

        if resultado["ok"]:
            st.success(f"Questão gerada e validada em {meta['segundos']}s.")
        elif questao:
            st.warning(
                "A questão foi gerada mas **não passou na validação**. "
                "Ela aparece abaixo para inspeção — não use sem revisar."
            )
        else:
            st.error("Nenhuma questão utilizável foi produzida.")

        # Erros e avisos
        for e in val["erros"]:
            st.error(f"**Erro de validação:** {e}")
        for a in val["avisos"]:
            st.warning(f"**Aviso:** {a}")

        # Falhas e respostas brutas das tentativas
        falhas = [t for t in meta.get("tentativas", []) if "falha" in t]
        if falhas:
            with st.expander(f"⚠️ {len(falhas)} tentativa(s) falharam — ver detalhes"):
                for t in falhas:
                    st.markdown(f"**Tentativa {t['tentativa']}:** {t['falha']}")
                    if t.get("resposta_bruta"):
                        st.code(t["resposta_bruta"], language="text")

        if questao:
            st.markdown("### 📋 Questão")

            obj = resultado["objetivos"]
            st.markdown(
                f"<div class='dim-box'>"
                f"<b>Conceito:</b> {obj['conceito']}<br>"
                f"<b>Qualidade Central:</b> {obj['qualidade_central']}<br>"
                f"<b>Habilidade Central:</b> {obj['habilidade_central']}<br>"
                f"<b>Nível de Bloom:</b> {NIVEL_LABELS[obj['nivel_bloom']]}<br>"
                f"<b>Contexto:</b> {obj['contexto']}"
                f"</div>",
                unsafe_allow_html=True,
            )

            # A resposta fica escondida até a pessoa pedir. Quem gera a questão
            # é a mesma que vai avaliá-la na aba de feedback, e lá se pede que
            # ela RESOLVA antes de pontuar — comparar a resposta humana com a
            # do modelo é o que mostra se a questão é mesmo solucionável. Ver o
            # gabarito aqui destrói essa medida: ninguém resolve um problema
            # cuja resposta já está na tela.
            revelado = bool(st.session_state.get(CHAVE_REVELAR))

            st.markdown("#### 📖 Contexto")
            st.markdown(questao.get("contexto", ""))

            st.markdown("#### ❓ Pergunta")
            st.markdown(f"**{questao.get('pergunta', '')}**")

            st.markdown("#### 🔤 Alternativas")
            alts = questao.get("alternativas", {})
            gab = str(questao.get("gabarito", "")).strip().upper()[:1]
            for letra in ("A", "B", "C", "D", "E"):
                if letra in alts:
                    marca = " ✅" if (revelado and letra == gab) else ""
                    st.markdown(f"**({letra})** {alts[letra]}{marca}")

            st.divider()
            if revelado:
                st.markdown("#### 🎯 Gabarito")
                st.markdown(
                    f"<span class='gabarito-badge'>Alternativa {gab}</span>",
                    unsafe_allow_html=True,
                )

                st.markdown("#### 📝 Justificativa técnica")
                st.write(questao.get("justificativa_tecnica", ""))

                if questao.get("question_design_thought"):
                    with st.expander(
                        "💡 Planejamento da questão (question_design_thought)"
                    ):
                        st.info(questao["question_design_thought"])
            else:
                st.info(
                    "🔒 **Gabarito oculto.** Tente resolver antes de revelar — "
                    "na aba 💬 Feedback humano você vai marcar a sua resposta, "
                    "e saber a correta de antemão tira o sentido dessa pergunta."
                )
                if st.button(
                    "🔓 Revelar gabarito e justificativa",
                    use_container_width=True,
                    key="btn_revelar",
                ):
                    st.session_state[CHAVE_REVELAR] = True
                    st.rerun()

            with st.expander("🔧 Metadados da geração (reprodutibilidade)"):
                st.json(meta)

            st.divider()

            carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
            col_d1, col_d2 = st.columns(2)

            with col_d1:
                st.download_button(
                    "💾 Baixar JSON completo",
                    data=json.dumps(resultado, ensure_ascii=False, indent=2),
                    file_name=f"questao_{nivel}_{carimbo}.json",
                    mime="application/json",
                    use_container_width=True,
                    help="Inclui objetivos, validação e metadados — o que o TCC precisa "
                         "para reproduzir a geração.",
                )

            linhas = [
                f"# Questão OBI — {NIVEL_LABELS[obj['nivel_bloom']]}",
                "",
                "## Objetivos educacionais",
                f"- **Conceito:** {obj['conceito']}",
                f"- **Qualidade Central:** {obj['qualidade_central']}",
                f"- **Habilidade Central:** {obj['habilidade_central']}",
                f"- **Nível de Bloom:** {NIVEL_LABELS[obj['nivel_bloom']]}",
                f"- **Contexto:** {obj['contexto']}",
                "",
                "## Contexto",
                questao.get("contexto", ""),
                "",
                "## Pergunta",
                questao.get("pergunta", ""),
                "",
                "## Alternativas",
            ]
            linhas += [
                f"- **{letra})** {alts[letra]}"
                for letra in ("A", "B", "C", "D", "E") if letra in alts
            ]
            linhas += [
                "",
                f"**Gabarito:** {gab}",
                "",
                "## Justificativa técnica",
                questao.get("justificativa_tecnica", ""),
            ]

            with col_d2:
                st.download_button(
                    "📄 Baixar Markdown",
                    data="\n".join(linhas),
                    file_name=f"questao_{nivel}_{carimbo}.md",
                    mime="text/markdown",
                    use_container_width=True,
                )

            if resultado.get("_arquivo"):
                st.caption(f"💾 Salvo automaticamente em `{resultado['_arquivo']}`")
            elif st.button("💾 Salvar em questoes_geradas/", use_container_width=True):
                caminho = gerador.salvar(resultado, pasta=comum.pasta_da_sessao_atual())
                st.success(f"Salvo em `{caminho}`")


# ══════════════════════════════════════════════════════════════════════
#  ABAS
# ══════════════════════════════════════════════════════════════════════

# A aba do Critic saiu: era exploratória e não entra nos resultados.
# O módulo critic.py continua no repositório e roda pela linha de comando.
# NAVEGAÇÃO
#
# Era `st.tabs`, e saiu por um defeito concreto: a aba selecionada vive no
# navegador, não no servidor, e certos recarregamentos a devolviam para a
# primeira — a pessoa clicava em "Responder" no meio de uma avaliação e caía
# no Roteiro. Medido em 10/11/2026: um clique de rádio preservava a aba, um
# clique de botão não.
#
# `st.segmented_control` guarda a escolha em `session_state`, do lado do
# servidor. Sobreviver a recarregamento deixa de ser comportamento do
# componente e passa a ser garantia da linguagem.
#
# O Roteiro é o primeiro e o padrão: num teste com participantes reais as
# pessoas caíam direto no formulário de geração sem saber que aquilo era a
# etapa 1 de três.
ABAS = ["📋 Roteiro", "🚀 Gerar questão", "💬 Feedback humano", "📐 Aceitação (TAM)"]

_aba = st.segmented_control(
    "Navegação",
    ABAS,
    default=ABAS[0],
    key="aba_ativa",
    label_visibility="collapsed",
    width="stretch",
)

# `segmented_control` permite desmarcar clicando no item já ativo, o que
# deixaria a tela em branco. Sem seleção, cai no Roteiro.
if _aba is None:
    _aba = ABAS[0]

st.divider()

if _aba == ABAS[0]:
    aba_roteiro.renderizar()
elif _aba == ABAS[1]:
    aba_gerar()
elif _aba == ABAS[2]:
    aba_feedback.renderizar()
else:
    aba_tam.renderizar()
