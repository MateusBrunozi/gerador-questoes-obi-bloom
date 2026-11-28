"""
Aba de aceitação da ferramenta (TAM).

Separada da aba de feedback porque a unidade de análise é outra: o feedback é
uma resposta por questão, este é uma resposta por pessoa, respondida uma única
vez depois de a pessoa ter usado o sistema.

Chegou a ser embutido também ao final da aba de feedback (mesmo formulário,
mesma função). Por recomendação do orientador (25/09/2026), voltou a existir
só aqui: feedback + os 16 itens do TAM numa avaliação só ficava um
questionário longo demais. `formulario()` manteve os parâmetros `prefixo` e
`mostrar_confirmacao` mesmo com um único chamador — não custa nada e evita
reescrever a função se essa decisão for revista.
"""

from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

import comum
import tam


# Marca na sessão que a pessoa já respondeu. O TAM é UMA resposta por pessoa:
# se o formulário aparece também na aba de feedback, nada impede que alguém
# avalie cinco questões e preencha o questionário cinco vezes, inflando o N com
# respostas da mesma pessoa. Este guarda evita isso dentro da sessão.
CHAVE_JA_RESPONDEU = "tam_respondido_na_sessao"


def ja_respondeu() -> bool:
    return bool(st.session_state.get(CHAVE_JA_RESPONDEU))


def confirmacao(registro: dict) -> None:
    """Mensagem de sucesso e escores do respondente, após o envio."""
    st.success("Questionário de aceitação registrado. Obrigado!")
    st.markdown("**Seus escores por construto** (média dos itens, 1 a 5)")
    cols = st.columns(len(registro["construtos"]))
    for col, (c, valor) in zip(cols, registro["construtos"].items()):
        col.metric(tam.CONSTRUTOS[c], f"{valor:.2f}")
    if registro.get("uso", {}).get("minutos_de_uso", 99) < 5:
        st.warning(
            "Você registrou menos de 5 minutos de uso. A resposta foi gravada, "
            "mas vale anotar isso na análise: o TAM pressupõe uso efetivo."
        )


def formulario(
    prefixo: str = "tam",
    mostrar_aviso: bool = True,
    mostrar_confirmacao: bool = True,
) -> dict | None:
    """
    Renderiza o questionário de aceitação e devolve o registro salvo.

    `prefixo` isola as chaves dos widgets, para o caso de este formulário
    voltar a aparecer em mais de um lugar da interface (era o caso até
    25/09/2026 — ver o cabeçalho do módulo).

    `mostrar_confirmacao=False` devolve o registro sem exibir nada, para quem
    quiser controlar onde a confirmação aparece na tela.
    """
    if mostrar_aviso:
        st.info(
            "**Responda depois de usar a ferramenta.** O TAM mede a experiência "
            "de uso real — gere pelo menos uma questão e, se possível, rode uma "
            "avaliação antes de preencher."
        )

    # O perfil vem da sessão, declarado na tela do TCLE. Ele já chegou aqui
    # decidido de propósito: é ele que escolhe a redação dos itens, e um
    # seletor dentro do `st.form` não dispararia rerun para trocar o
    # questionário embaixo dele.
    tipo = st.session_state.get(comum.CHAVE_SESSAO, {}).get("tipo", "")
    if tipo not in tam.TIPOS_PARTICIPANTE:
        st.error(
            "Esta sessão não registrou um perfil válido. Abra a barra lateral "
            "pela seta no canto superior esquerdo, encerre a sessão e entre de "
            "novo, informando se você é estudante ou professor(a)."
        )
        return None
    e_estudante = tipo == "Estudante"

    st.markdown(f"#### 👤 Perfil — *{tipo}*")
    st.caption(
        "Informado na entrada. As perguntas abaixo são as da sua categoria. "
        "Para trocar, abra a barra lateral pela seta no canto superior "
        "esquerdo, encerre a sessão e entre de novo."
    )

    with st.form(prefixo, clear_on_submit=False):
        # Não há campo de nome: a coleta é anônima e o código da sessão já
        # agrupa as respostas de uma mesma pessoa.
        idade = st.number_input(
            "Idade:", min_value=10, max_value=99, value=None, step=1,
            help="Opcional. Deixe em branco se preferir não informar.",
            key=f"{prefixo}_idade",
        )

        curso = periodo = titulacao = tempo = ""
        col_c, col_d = st.columns(2)
        if e_estudante:
            curso = col_c.text_input(
                "Curso:", placeholder="ex.: Ciência da Computação",
                key=f"{prefixo}_curso",
            )
            periodo = col_d.selectbox(
                "Período:", tam.PERIODOS, key=f"{prefixo}_periodo"
            )
        else:
            titulacao = col_c.selectbox(
                "Titulação:", tam.TITULACOES, key=f"{prefixo}_titulacao"
            )
            tempo = col_d.selectbox(
                "Tempo de docência:", tam.TEMPO_DOCENCIA,
                key=f"{prefixo}_tempo",
            )

        col_e, col_f = st.columns(2)
        experiencia = col_e.selectbox(
            "Experiência com IA generativa:", tam.EXPERIENCIA_IA,
            key=f"{prefixo}_experiencia",
        )
        contato = col_f.selectbox(
            "Contato com a OBI:", tam.CONTATO_OBI, key=f"{prefixo}_contato"
        )

        # ── uso ────────────────────────────────────────────────────
        st.markdown("#### ⏱️ Sobre o seu uso")
        st.caption(
            "O TAM pressupõe experiência de uso, não impressão de quem só viu a "
            "tela. Este campo registra isso."
        )
        # Havia aqui duas caixas de seleção ("Gerei questões", "Usei o Critic").
        # Saíram: o Critic deixou de fazer parte da ferramenta avaliada e gerar
        # questões passou a ser a única coisa que se faz nela, então marcar isso
        # não distinguia ninguém de ninguém. Sobrou o tempo de uso, que é o que
        # de fato varia entre respondentes.
        minutos = st.number_input(
            "Quantos minutos você usou a ferramenta?",
            min_value=0, max_value=600, value=10, step=5,
            key=f"{prefixo}_minutos",
        )

        # ── itens ──────────────────────────────────────────────────
        st.markdown("#### 📋 Questionário")
        st.caption(
            "Escala de 5 pontos: **1** discordo totalmente · **2** discordo · "
            "**3** neutro · **4** concordo · **5** concordo totalmente."
        )

        respostas: dict[str, int] = {}
        for construto, nome in tam.CONSTRUTOS.items():
            st.markdown(f"**{nome}**")
            for item in tam.ITENS_POR_CONSTRUTO[construto]:
                respostas[item.codigo] = st.radio(
                    f"{item.codigo} — {item.texto_para(tipo)}",
                    options=tam.ESCALA,
                    format_func=lambda v: tam.ROTULOS_ESCALA[v],
                    index=tam.ESCALA.index(tam.NEUTRO),
                    horizontal=True,
                    key=f"{prefixo}_{item.codigo}",
                )
            st.write("")

        # ── aberta ─────────────────────────────────────────────────
        st.markdown("#### 💬 Comentário livre")
        comentario = st.text_area(
            "O que faria você usar (ou não usar) esta ferramenta no seu trabalho?",
            height=140,
            placeholder=(
                "O que ajudaria mais, o que atrapalhou, o que faltou, em que "
                "situação você usaria…"
            ),
            key=f"{prefixo}_comentario",
        )

        enviado = st.form_submit_button(
            "✅ Enviar respostas", type="primary", use_container_width=True
        )

    if not enviado:
        return None

    # Guarda no momento do envio, não na renderização. Trocar de aba não
    # dispara rerun no Streamlit, então a tela pode estar "velha" e ainda
    # mostrar o formulário a quem já respondeu. Sem esta checagem, um segundo
    # envio nessa tela parada gravaria duas respostas da mesma pessoa e
    # inflaria o N — justamente o que o TAM não admite.
    if ja_respondeu():
        st.warning(
            "Você já respondeu o questionário de aceitação nesta sessão. "
            "Esta segunda resposta não foi gravada: o TAM é uma resposta por "
            "pessoa."
        )
        return None

    id_sessao = st.session_state.get(comum.CHAVE_SESSAO, {}).get("id_sessao", "")

    # Só as chaves do ramo respondido entram no registro. Gravar as do outro
    # ramo vazias faria "não se aplica" virar indistinguível de "não respondeu"
    # na hora de analisar.
    participante = {
        "tipo": tipo,
        "idade": int(idade) if idade is not None else None,
        "experiencia_ia": experiencia,
        "contato_obi": contato,
    }
    if e_estudante:
        participante["curso"] = curso.strip()
        participante["periodo"] = periodo
    else:
        participante["titulacao"] = titulacao
        participante["tempo_docencia"] = tempo

    registro = tam.montar_registro(
        participante=participante,
        respostas=respostas,
        uso={"minutos_de_uso": int(minutos)},
        comentario=comentario,
        id_sessao=id_sessao,
    )
    caminho = tam.salvar(registro, base=comum.pasta_da_sessao_atual())
    st.session_state[CHAVE_JA_RESPONDEU] = registro["id_resposta"]
    registro["_arquivo"] = caminho.name

    if mostrar_confirmacao:
        st.success(f"Respostas registradas. Obrigado! (`{caminho.name}`)")
        st.markdown("**Seus escores por construto** (média dos itens, 1 a 5)")
        cols = st.columns(len(registro["construtos"]))
        for col, (c, valor) in zip(cols, registro["construtos"].items()):
            col.metric(tam.CONSTRUTOS[c], f"{valor:.2f}")
        if minutos < 5:
            st.warning(
                "Você registrou menos de 5 minutos de uso. A resposta foi "
                "gravada, mas vale anotar isso na análise: o TAM pressupõe "
                "uso efetivo."
            )

    return registro


def _painel_resultados() -> None:
    if not comum.exigir_senha_admin(
        "Este painel mostra os comentários de TODOS os participantes. Embora "
        "a coleta seja anônima, alguém pode acabar se identificando num "
        "comentário — acesso restrito ao pesquisador."
    ):
        return

    registros = tam.carregar_todos()
    r = tam.resumo(registros)

    if not r["n"]:
        st.info(
            "Nenhuma resposta ainda. Elas ficam em `questoes_geradas/tam/`, "
            "um arquivo por respondente."
        )
        return

    cols = st.columns(1 + len(r["por_tipo"]))
    cols[0].metric("Respondentes", r["n"])
    for col, (tipo, d) in zip(cols[1:], r["por_tipo"].items()):
        col.metric(tipo, d["n"])

    if not r["amostra_suficiente_para_alfa"]:
        st.warning(
            f"**Amostra pequena (n = {r['n']}).** Com este número, trate os "
            "resultados como descritivos: médias, medianas e distribuições. "
            "Não teste o modelo causal do TAM por equações estruturais — não se "
            "sustenta com poucos respondentes, e a banca vai perguntar. "
            "O alfa de Cronbach abaixo de n = 10 também é instável."
        )

    # ── construtos ─────────────────────────────────────────────────
    st.markdown("#### 📊 Escores por construto")
    st.bar_chart(
        {tam.CONSTRUTOS[c]: d["media"] for c, d in r["por_construto"].items()},
        height=240,
    )

    for c, d in r["por_construto"].items():
        alfa_txt = (
            f"α = {d['alfa']} ({tam.interpretar_alfa(d['alfa'])})"
            if d["alfa"] is not None
            else "α não calculável"
        )
        with st.expander(
            f"{tam.CONSTRUTOS[c]} · média {d['media']} · dp {d['desvio']} · {alfa_txt}"
        ):
            st.caption(tam.DESCRICOES_CONSTRUTOS[c])
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Média", d["media"])
            col2.metric("Mediana", d["mediana"])
            col3.metric("Desvio-padrão", d["desvio"])
            col4.metric("Amplitude", f"{d['minimo']} – {d['maximo']}")
            st.caption(
                f"{d['n_itens']} itens · consistência interna: {alfa_txt}"
            )

    # ── estudantes x docentes ──────────────────────────────────────
    if len(r["por_tipo"]) > 1:
        st.markdown("#### 👥 Estudantes x docentes")
        st.caption(
            "Médias por construto em cada grupo. Comparação **descritiva**: "
            "com amostras deste tamanho, uma diferença aqui é um indício a "
            "discutir, não um resultado a testar estatisticamente."
        )
        st.table({
            tam.CONSTRUTOS[c]: {
                f"{tipo} (n={d['n']})": d["construtos"].get(c, "—")
                for tipo, d in r["por_tipo"].items()
            }
            for c in tam.CONSTRUTOS
        })

    # ── itens ──────────────────────────────────────────────────────
    st.markdown("#### 🔎 Item a item")
    st.caption(
        "Médias das respostas **cruas**, como foram marcadas. O item reverso "
        "aparece sinalizado: nele, concordar indica MENOS do construto, e a "
        "inversão só é aplicada no cálculo do escore."
    )
    for codigo, d in r["por_item"].items():
        marca = " 🔄 reverso" if d["reverso"] else ""
        dist = " ".join(f"{v}:{n}" for v, n in d["distribuicao"].items() if n)
        st.markdown(
            f"**{codigo}** ({d['construto']}){marca} — média {d['media_bruta']}  \n"
            f"<span style='color:gray'>{d['texto']}</span>  \n"
            f"<code>{dist}</code>",
            unsafe_allow_html=True,
        )

    # ── comentários ────────────────────────────────────────────────
    comentados = [x for x in registros if x.get("comentario")]
    if comentados:
        st.markdown("#### 💬 Comentários")
        for reg in comentados:
            p = reg["participante"]
            with st.expander(
                f"{reg.get('id_sessao') or '—'} · {tam.descrever_participante(p)} · "
                f"{reg['registrado_em'][:16]}"
            ):
                st.markdown(f"> {reg['comentario']}")
                st.caption(
                    " · ".join(
                        f"{c}={reg['construtos'][c]}" for c in reg["construtos"]
                    )
                    + f" · {reg['uso'].get('minutos_de_uso', '?')} min de uso"
                )

    # ── exportação ─────────────────────────────────────────────────
    st.divider()
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    col_a, col_b = st.columns(2)
    with col_a:
        st.download_button(
            "📊 Baixar CSV (SPSS / R / pandas)",
            data=tam.exportar_csv(registros).encode("utf-8-sig"),
            file_name=f"tam_{carimbo}.csv",
            mime="text/csv",
            use_container_width=True,
            help="Uma linha por respondente, uma coluna por item, mais os "
                 "escores por construto.",
        )
    with col_b:
        st.download_button(
            "💾 Baixar JSON completo",
            data=json.dumps(registros, ensure_ascii=False, indent=2),
            file_name=f"tam_{carimbo}.json",
            mime="application/json",
            use_container_width=True,
        )


def renderizar() -> None:
    st.subheader("Aceitação da ferramenta (TAM)")
    st.caption(
        "Instrumento adaptado de Davis (1989), com o bloco de Confiança "
        "inspirado no TAM2 (Venkatesh & Davis, 2000). Mede a aceitação da "
        "**ferramenta** — diferente das outras abas, que avaliam a **questão**."
    )

    visao = st.radio(
        "", ["✍️ Responder o questionário", "📈 Resultados"],
        horizontal=True, label_visibility="collapsed", key="tam_visao",
    )

    if visao == "📈 Resultados":
        _painel_resultados()
    elif ja_respondeu():
        st.success(
            "Você já respondeu o questionário de aceitação nesta sessão. "
            "O TAM é uma resposta por pessoa — veja os agregados em "
            "**📈 Resultados**."
        )
    else:
        formulario("tam")
