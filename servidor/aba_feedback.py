"""
Aba de feedback humano.

A pessoa lê a questão, tenta responder, pontua os cinco critérios da OBI e
escreve o que achou. Os campos espelham os do Critic de propósito: é isso que
permite comparar depois o julgamento humano com o automático, que é a curadoria
descrita na seção 5.4 do relatório de qualificação.

O questionário de aceitação (TAM) NÃO aparece mais aqui — ficou só na aba
📐 Aceitação (TAM). Chegou a ficar embutido ao final desta aba (mesmo
formulário, reaproveitado via `aba_tam.formulario()`), mas o conjunto
feedback + TAM numa avaliação só ficou longo demais; por recomendação do
orientador (25/09/2026), voltou a ser duas etapas separadas.
"""

from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

import comum
import config
import feedback
from objetivos import NIVEL_LABELS

# Guarda o que mostrar depois de um envio. O envio termina em `st.rerun()`,
# para o rótulo do expansor virar "avaliada" na hora — e o rerun apagaria a
# revelação do gabarito se ela não ficasse guardada aqui.
CHAVE_RESULTADO = "feedback_resultado"


def _ids_avaliados() -> set[str]:
    """
    Ids das questões que ESTA sessão já avaliou, lidos do disco.

    Do disco, e não da memória da sessão: se a pessoa recarregar a página, o
    `session_state` zera e ela veria tudo como pendente de novo — perdendo
    justamente o controle do que já fez, que é o motivo desta marcação existir.
    """
    pasta = comum.pasta_da_sessao_atual()
    if not pasta:
        return set()
    ids: set[str] = set()
    for arq in (pasta / "feedback").glob("fb_*.json"):
        try:
            ids.add(json.loads(arq.read_text(encoding="utf-8"))["id_questao"])
        except (json.JSONDecodeError, OSError, KeyError):
            continue
    return ids


def _nivel_da(objetivos: dict) -> str:
    bruto = str(objetivos.get("nivel_bloom", "")).strip().lower()
    return NIVEL_LABELS.get(bruto, bruto.capitalize() or "Sem nível")


def _revelar_gabarito(res: dict) -> None:
    """
    Confirmação do envio.

    Enxuta de propósito: o gabarito e a justificativa já foram mostrados
    ANTES da avaliação, logo que a pessoa confirmou a própria resposta.
    Repetir tudo aqui só empurraria para baixo a indicação da próxima
    questão, que é o que ela precisa ver agora.
    """
    st.success(f"Feedback registrado. Obrigado! (`{res['arquivo']}`)")
    resposta, gabarito = res["resposta"], res["gabarito"]
    if resposta in feedback.LETRAS and resposta != gabarito:
        st.caption(
            f"Lembrando: você respondeu **{resposta}** e o gabarito informado "
            f"é **{gabarito}**."
        )


def _formulario(questao: dict, objetivos: dict, referencia: str) -> None:
    gabarito = str(questao.get("gabarito", "")).strip().upper()[:1]
    id_q = feedback.id_da_questao(questao)

    # ── a questão, sem o gabarito ──────────────────────────────────
    st.markdown("#### 📖 A questão")
    st.caption(
        "Leia e **tente resolver** antes de abrir o gabarito — resolver "
        "primeiro é o que mostra se a questão é mesmo solucionável, ou se só "
        "o modelo se perdeu."
    )
    comum.mostrar_questao(questao, objetivos, mostrar_gabarito=False)

    # ── responder primeiro, depois ver o gabarito ────────────────────
    # O critério "Correção" pergunta se o gabarito aponta para a resposta
    # certa, então a pessoa precisa VER o gabarito para pontuá-lo. Mas ver
    # antes de tentar destrói a medida de solucionabilidade. A saída é travar
    # a resposta primeiro e revelar em seguida.
    #
    # O radio fica FORA de `st.form` de propósito: dentro de um formulário o
    # valor só chega ao servidor no envio, e o botão aqui precisa enxergar a
    # letra marcada no mesmo instante.
    #
    # E o botão NÃO chama `st.rerun()`. O clique já provoca um
    # recarregamento natural do script, que preserva a aba selecionada; o
    # `st.rerun()` explícito é que recria o componente de abas e joga a
    # pessoa de volta na primeira. Por isso o estado é guardado em
    # session_state e o resto da página é desenhado na sequência, no mesmo
    # ciclo.
    chave_resp = f"resposta_confirmada_{id_q}"

    st.markdown("#### ✏️ Você consegue resolver?")
    st.caption(
        "Comparar a sua resposta com a do modelo é o que mostra se a questão "
        "é realmente solucionável — ou se só o modelo se perdeu."
    )

    if st.session_state.get(chave_resp) is None:
        marcada = st.radio(
            "Sua resposta:",
            [*feedback.LETRAS, "Não consegui resolver", "Prefiro não responder"],
            horizontal=True,
            index=None,
            key=f"{id_q}_resposta",
        )
        if st.button(
            "✅ Responder e ver o gabarito",
            key=f"{id_q}_responder",
            type="primary",
            use_container_width=True,
        ):
            if marcada is None:
                st.error(
                    "Marque uma alternativa antes de continuar — ou escolha "
                    "'Não consegui resolver'."
                )
            else:
                st.session_state[chave_resp] = marcada
    resposta = st.session_state.get(chave_resp)

    # O formulário de avaliação abaixo fica SEMPRE visível, mesmo antes de
    # responder. Esconder o resto não protegia nada: o que precisa vir antes
    # é a tentativa de resolver, e para isso basta a ordem na tela. Quem
    # seguir a página de cima para baixo começa respondendo, que é o caminho
    # desejado; quem quiser ler os critérios antes, pode.
    if resposta is not None:
        # ── gabarito revelado ────────────────────────────────────────
        st.markdown(f"Sua resposta: **{resposta}**")
        if resposta in feedback.LETRAS:
            if resposta == gabarito:
                st.success(
                    f"Gabarito informado: **{gabarito}** — **bate** com a sua."
                )
            else:
                st.warning(
                    f"Gabarito informado: **{gabarito}** — **não bate** com a "
                    "sua. Se você tem certeza da sua resposta, isso é indício "
                    "de que a questão está errada, e o critério **Correção** "
                    "abaixo é onde registrar isso."
                )
        else:
            st.info(f"Gabarito informado: **{gabarito}**.")

        with st.expander("📝 Justificativa técnica da questão"):
            st.write(
                questao.get("justificativa_tecnica", "") or "(sem justificativa)"
            )
    else:
        st.caption(
            "O gabarito aparece aqui assim que você responder — e você vai "
            "precisar dele para o critério **Correção**, logo abaixo."
        )

    st.divider()

    # Toda chave de widget leva o id da questão. Os cinco formulários agora
    # existem na tela ao mesmo tempo, um por expansor: sem esse prefixo, os
    # controles de mesma posição em questões diferentes colidiriam
    # (DuplicateWidgetID) ou, pior, compartilhariam valor em silêncio.
    with st.form(f"feedback_{id_q}", clear_on_submit=False):
        # ── quem está avaliando ────────────────────────────────────
        # Sem campo de nome: a coleta é anônima e o código da sessão já agrupa
        # as avaliações de uma mesma pessoa. Só o papel é perguntado, porque é
        # característica do grupo, não identificação de indivíduo.
        # Nenhum campo de JULGAMENTO deste formulário vem preenchido. Um padrão
        # visível é indistinguível de uma resposta dada: a pessoa passa direto
        # achando que já pontuou, e o registro guarda uma nota que ninguém
        # escolheu. Com tudo em branco, cada valor gravado foi uma decisão.
        #
        # O papel é a exceção, e por um motivo que vale distinguir: ele não é
        # julgamento, é um dado de identidade que a pessoa JÁ declarou na tela
        # do TCLE. Perguntar de novo não acrescenta informação — só abre espaço
        # para a mesma pessoa responder "Estudante" na entrada e "Professor(a)"
        # aqui, e aí não há como saber qual das duas vale. A da sessão é a
        # autoritativa: é ela que escolhe a redação dos itens do TAM.
        st.markdown("#### 👤 Quem está avaliando")
        papel = st.session_state.get(comum.CHAVE_SESSAO, {}).get("tipo", "")
        if papel:
            st.markdown(f"Você está avaliando como **{papel}**.")
            st.caption(
                "Vem do perfil que você informou ao entrar. Para mudar, abra a "
                "barra lateral pela seta no canto superior esquerdo, encerre a "
                "sessão e entre de novo."
            )
        else:
            # Sessão antiga, de antes de o perfil ser pedido na entrada.
            papel = st.selectbox(
                "Papel:", feedback.PAPEIS, index=None,
                placeholder="Selecione…", key=f"{id_q}_papel",
            )

        # A resposta já foi dada acima, antes do gabarito ser revelado.

        # ── critérios ──────────────────────────────────────────────
        st.markdown("#### 📊 Critérios da OBI")
        st.caption(
            "Os mesmos cinco que o Critic usa, na mesma escala de 0 a 1 em "
            "passos de 0,1. Faixas: **0,0** não atende · **0,1–0,3** muito pouco · "
            "**0,4–0,6** parcialmente · **0,7–0,9** bem, com ressalvas · "
            "**1,0** plenamente."
        )
        # Rádio, e não `select_slider`: um slider SEMPRE tem um valor, não
        # existe estado "ainda não respondi". Ele começaria em 0,5 e um 0,5
        # não tocado entraria nos dados como se fosse julgamento. O rádio
        # aceita `index=None` e começa em branco.
        marcados: dict[str, float | None] = {}
        for c in feedback.CRITERIOS:
            st.markdown(f"**{feedback.ROTULOS_CRITERIOS[c]}**")
            if feedback.AJUDAS_CRITERIOS.get(c):
                st.caption(feedback.AJUDAS_CRITERIOS[c])
            marcados[c] = st.radio(
                feedback.ROTULOS_CRITERIOS[c],
                options=feedback.ESCALA,
                index=None,
                horizontal=True,
                format_func=lambda v: f"{v:.1f}".replace(".", ","),
                label_visibility="collapsed",
                key=f"{id_q}_crit_{c}",
            )

        # ── nota e uso ─────────────────────────────────────────────
        st.markdown("#### 🎯 Avaliação geral")
        nota = st.radio(
            "Nota global (1 a 10):",
            options=list(range(1, 11)),
            index=None,
            horizontal=True,
            help="Mesma escala do Critic (Tabela 8 de Cheng et al., 2025).",
            key=f"{id_q}_nota",
        )
        uso = st.radio(
            "Usaria esta questão em uma prova?", feedback.USOS,
            index=None,
            key=f"{id_q}_uso",
        )

        # ── texto livre ────────────────────────────────────────────
        st.markdown("#### 💬 Sua opinião")
        comentario = st.text_area(
            "O que você achou da questão?",
            height=170,
            placeholder=(
                "Escreva à vontade: o que funcionou, o que ficou confuso, se os "
                "distratores enganam de verdade, se o contexto ajuda ou atrapalha, "
                "se dá para usar com alunos…"
            ),
            key=f"{id_q}_comentario",
        )

        enviado = st.form_submit_button(
            "✅ Enviar feedback", type="primary", use_container_width=True
        )

    if not enviado:
        return

    # Com tudo começando em branco, é preciso barrar o envio incompleto — do
    # contrário o campo não respondido viraria `None` no registro e o arquivo
    # guardaria uma avaliação pela metade, indistinguível de uma completa na
    # hora de somar os critérios.
    # `resposta` volta a ser exigida aqui: o formulário agora aparece antes
    # de a pessoa responder, então dá para chegar ao envio sem ter respondido.
    faltando: list[str] = []
    if papel is None:
        faltando.append("o seu papel")
    if resposta is None:
        faltando.append(
            "a sua resposta à questão (use o botão **Responder** lá em cima)"
        )
    # Só o nome do critério, não o rótulo inteiro: com a pergunta completa de
    # cada um, a mensagem de erro virava um parágrafo e deixava de dizer, num
    # relance, o que falta.
    sem_nota = [
        feedback.ROTULOS_CRITERIOS[c].split("—")[0].strip()
        for c in feedback.CRITERIOS if marcados.get(c) is None
    ]
    if sem_nota:
        faltando.append("os critérios: " + ", ".join(sem_nota))
    if nota is None:
        faltando.append("a nota global")
    if uso is None:
        faltando.append("se usaria a questão em uma prova")

    if faltando:
        st.error(
            "**Faltou preencher " + "; ".join(faltando) + ".** "
            "Nada foi gravado — complete os campos e envie de novo."
        )
        return

    if resposta in feedback.LETRAS:
        resolucao = {"tentou": True, "resposta": resposta}
    elif resposta == "Não consegui resolver":
        resolucao = {"tentou": True, "resposta": "nao_consegui"}
    else:
        resolucao = {"tentou": False, "resposta": "nao_respondeu"}

    id_sessao = st.session_state.get(comum.CHAVE_SESSAO, {}).get("id_sessao", "")
    registro = feedback.montar_registro(
        questao=questao,
        objetivos=objetivos,
        avaliador={"papel": papel},
        criterios=marcados,
        nota_global=nota,
        uso=uso,
        comentario=comentario,
        resolucao_humana=resolucao,
        referencia=referencia,
        id_sessao=id_sessao,
    )
    caminho = feedback.salvar(registro, base=comum.pasta_da_sessao_atual())

    # A revelação do gabarito fica guardada e o script recomeça: é o rerun que
    # repinta o rótulo do expansor como "avaliada". Sem ele, a pessoa enviaria
    # e continuaria vendo a questão como pendente até mexer em outra coisa —
    # exatamente a dúvida que esta tela existe para eliminar.
    st.session_state[CHAVE_RESULTADO] = {
        "id_questao": id_q,
        "arquivo": caminho.name,
        "resposta": resposta,
        "gabarito": gabarito,
        "justificativa": questao.get("justificativa_tecnica", ""),
    }
    st.rerun()


def _painel_respostas() -> None:
    if not comum.exigir_senha_admin(
        "Este painel mostra os comentários de TODOS os participantes. Embora "
        "a coleta seja anônima, alguém pode acabar se identificando num "
        "comentário — acesso restrito ao pesquisador."
    ):
        return

    registros = feedback.carregar_todos()
    r = feedback.resumo(registros)

    if not r["n"]:
        st.info(
            "Nenhum feedback registrado ainda. As respostas ficam em "
            "`questoes_geradas/feedback/`, um arquivo por envio."
        )
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Respostas", r["n"])
    c2.metric("Questões avaliadas", r["questoes_avaliadas"])
    c3.metric("Nota média", f"{r['nota_media']}/10")
    c4.metric("Critérios OBI", f"{r['pontuacao_obi_media']:.2f}/5")

    st.markdown("**Média por critério** (0 a 1)")
    st.bar_chart(r["por_criterio"], height=200)

    col_e, col_f = st.columns(2)
    with col_e:
        st.markdown("**Usaria em prova?**")
        for uso, n in r["usaria"].items():
            st.markdown(f"- {uso}: **{n}**")
    with col_f:
        st.markdown("**Resolução humana**")
        st.markdown(f"- tentaram e responderam: **{r['resolveram']}**")
        st.markdown(f"- bateram com o gabarito: **{r['acertaram']}**")

    st.divider()
    st.markdown("#### 💬 Comentários")
    for reg in registros:
        if not reg.get("comentario"):
            continue
        with st.expander(
            f"{reg.get('id_sessao') or '—'} ({reg['avaliador'].get('papel', '')}) · "
            f"nota {reg['nota_global']}/10 · {reg['registrado_em'][:16]}"
        ):
            st.caption(f"Questão: {reg.get('referencia') or reg['id_questao']}")
            st.markdown(f"> {reg['comentario']}")
            st.caption(
                "Critérios: "
                + ", ".join(
                    f"{c}={float(reg['criterios'][c]):.2f}"
                    for c in feedback.CRITERIOS
                )
                + f" · usaria: {reg['usaria_em_prova']}"
            )

    st.divider()
    col_g, col_h = st.columns(2)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    with col_g:
        st.download_button(
            "📊 Baixar CSV (para planilha ou análise)",
            data=feedback.exportar_csv(registros).encode("utf-8-sig"),
            file_name=f"feedback_{carimbo}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with col_h:
        st.download_button(
            "💾 Baixar JSON completo",
            data=json.dumps(registros, ensure_ascii=False, indent=2),
            file_name=f"feedback_{carimbo}.json",
            mime="application/json",
            use_container_width=True,
        )


def renderizar() -> None:
    st.subheader("Feedback humano")
    st.caption(
        "A curadoria humana da seção 5.4 do relatório. Os critérios são os "
        "mesmos que o Critic usa, na mesma escala — é isso que permite comparar "
        "depois o julgamento da pessoa com o da máquina."
    )
    st.info(
        "**Avalie 5 questões:** as **4 que você gerou** (marcadas `[minha]`) "
        f"e a questão marcada `{comum.ROTULO_FIXA}`, que é a mesma para todos "
        "os participantes — é ela que permite comparar as avaliações entre "
        "pessoas."
    )

    visao = st.radio(
        "", ["✍️ Avaliar uma questão", "📈 Respostas recebidas"],
        horizontal=True, label_visibility="collapsed", key="feedback_visao",
    )

    if visao == "📈 Respostas recebidas":
        _painel_respostas()
        return

    arquivos = comum.listar_questoes()
    if not arquivos:
        st.info(
            "Nenhuma questão disponível ainda. Gere as suas na aba "
            "**🚀 Gerar questão** primeiro."
        )
        return

    if not comum.caminho_questao_fixa():
        st.warning(
            f"A questão fixa (`{config.QUESTAO_FIXA}`) não foi encontrada em "
            f"`{config.PASTA_SAIDA}/`. Avise o pesquisador: sem ela, falta a "
            "questão que todos os participantes avaliam."
        )

    # Carrega tudo antes de desenhar, porque o cabeçalho de progresso precisa
    # saber quantas são e quantas já foram.
    avaliados = _ids_avaliados()
    itens: list[dict] = []
    for rotulo, caminho in arquivos.items():
        try:
            questao, objetivos = comum.carregar_arquivo(caminho)
        except (ValueError, json.JSONDecodeError, OSError) as e:
            st.error(f"{caminho.name}: {e}")
            continue
        itens.append({
            "questao": questao,
            "objetivos": objetivos,
            "referencia": rotulo,
            "id": feedback.id_da_questao(questao),
            "nivel": _nivel_da(objetivos),
            "fixa": rotulo.startswith(comum.ROTULO_FIXA),
        })

    feitos = sum(1 for i in itens if i["id"] in avaliados)
    st.progress(
        feitos / len(itens) if itens else 0.0,
        text=f"**{feitos} de {len(itens)} questões avaliadas**",
    )
    if feitos < len(itens):
        faltam = [i["nivel"] for i in itens if i["id"] not in avaliados]
        st.caption("Ainda falta avaliar: " + ", ".join(faltam) + ".")
    else:
        st.success("Você avaliou todas as questões. Pode seguir para a aba 📐 Aceitação.")

    resultado = st.session_state.get(CHAVE_RESULTADO) or {}

    # Qual expansor abre sozinho. Normalmente o primeiro pendente, para a
    # pessoa não precisar procurar onde parou. Mas logo após um envio abre o
    # da questão enviada, e só ele: é ali que aparece a conferência do
    # gabarito, e ela se perderia se o painel fechasse no mesmo instante em
    # que o rótulo vira "já avaliada".
    primeiro_pendente = next(
        (i["id"] for i in itens if i["id"] not in avaliados), None
    )
    abrir = resultado.get("id_questao") or primeiro_pendente

    for item in itens:
        ja = item["id"] in avaliados
        sufixo = " · questão fixa" if item["fixa"] else ""
        # Amarelo = ainda falta, verde = pronta. O emoji carrega a cor sozinho,
        # caso a diretiva de cor não seja interpretada no rótulo; e o Streamlit
        # não tem "yellow" na paleta de texto, então o amarelo fica no emoji e
        # o texto acompanha em laranja.
        if ja:
            rotulo = f"🟢 :green[**{item['nivel']}**{sufixo} — já avaliada]"
        else:
            rotulo = f"🟡 :orange[**{item['nivel']}**{sufixo} — avaliar]"

        with st.expander(rotulo, expanded=(item["id"] == abrir)):
            if resultado.get("id_questao") == item["id"]:
                _revelar_gabarito(resultado)
                if primeiro_pendente:
                    proximo = next(
                        i["nivel"] for i in itens if i["id"] == primeiro_pendente
                    )
                    st.info(f"Próxima questão a avaliar: **{proximo}**.")
            elif ja:
                # Sem formulário: `feedback.salvar` nunca sobrescreve, então um
                # segundo envio viraria um registro extra da mesma pessoa para
                # a mesma questão, inflando o N da análise.
                st.warning(
                    "Você já enviou o feedback desta questão. "
                    "Ela conta como concluída."
                )
                st.caption(
                    "Para refazer uma avaliação, fale com o pesquisador — o "
                    "sistema não sobrescreve um envio."
                )
            else:
                _formulario(item["questao"], item["objetivos"], item["referencia"])
