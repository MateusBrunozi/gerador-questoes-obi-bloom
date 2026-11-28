"""
Critic — avaliação da questão gerada.

Implementa o módulo Critic de Cheng et al. (2025), seção 4.2 e Tabela 8, fundido
com o protocolo LLM-as-a-Judge da seção 5.4 do relatório de qualificação. São o
mesmo mecanismo: um LLM que recebe os objetivos educacionais e a questão,
raciocina em cadeia e emite um julgamento.

A avaliação acontece em DUAS chamadas separadas, e a separação é essencial:

1. SOLVER (`resolver`) — recebe apenas contexto, pergunta e alternativas.
   Não vê o gabarito nem a justificativa técnica. Resolve a questão do zero,
   N vezes, e o resultado sai por voto majoritário. É a métrica Solvability do
   EQGEVAL (Cheng, Apêndice A.4), que no artigo também é uma passada própria.

   Na primeira versão deste módulo o solver era um passo interno do prompt do
   Critic, que enxergava a justificativa técnica junto. O teste com a questão
   dos bolos mostrou o problema na prática: os dados que faltavam no enunciado
   estavam presentes na justificativa, o juiz os leu de lá e declarou que "nenhuma
   informação faltou". Sem o isolamento, a métrica de solucionabilidade não mede
   nada.

2. CRITIC (`avaliar`) — recebe tudo, inclusive o veredito do solver como
   evidência, e emite:

    criterios    -> os 5 critérios da seção 5.4 (Clareza, Correção, Dificuldade,
                    Estilo OBI, Criatividade), nota de 0 a 1 em cada.
    alinhamento  -> uma marcação por dimensão de objetivo educacional. Todas
                    atendidas = a questão "passa", que é a definição de Pass Rate
                    do artigo (Apêndice A.4).
    score        -> nota de 1 a 10 na escala da Tabela 8.
    direction    -> o texto acionável que o módulo Reflection consumirá depois.

Por que isso existe além do validacao.py: aquele módulo é código Python e olha a
FORMA da questão (5 alternativas, gabarito existente, nada duplicado). Julgar
CONTEÚDO exige outro modelo.

Uso:
    python critic.py questoes_geradas/questao_analisar_....json
    python critic.py _casos_teste/*.json --amostras 5 --salvar
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import cliente
import config
from cliente import ErroLLM
from objetivos import ObjetivosEducacionais

PASTA = Path(__file__).resolve().parent

LETRAS = ("A", "B", "C", "D", "E")

CRITERIOS = ("clareza", "correcao", "dificuldade", "estilo_obi", "criatividade")

DIMENSOES = ("conceito", "qualidade_central", "habilidade_central",
             "nivel_bloom", "contexto")

VERSAO_PROMPT_CRITIC = "critic-agosto-2025-v2"


# ══════════════════════════════════════════════════════════════════════
#  1. SOLVER — mede solucionabilidade em isolamento
# ══════════════════════════════════════════════════════════════════════

SYSTEM_SOLVER = """\
Você é um estudante aplicado resolvendo uma questão de múltipla escolha da OBI \
(Olimpíada Brasileira de Informática), nível Iniciação.

Resolva a questão passo a passo usando EXCLUSIVAMENTE o que está escrito no \
contexto, na pergunta e nas alternativas. Você não tem acesso a nenhuma outra \
informação, e não deve supor nada que não esteja escrito.

Regras importantes:
- Se qualquer dado necessário para chegar à resposta não estiver no enunciado, \
  responda "indeterminavel" e diga exatamente qual informação falta. NÃO invente \
  o dado ausente, e não escolha a alternativa que lhe parecer mais provável.
- Se mais de uma alternativa satisfizer o enunciado, também responda \
  "indeterminavel": a resposta precisa ser única.
- Se as regras do enunciado se contradisserem, responda "indeterminavel" e \
  aponte a contradição.
- Ao escolher uma alternativa, copie o texto dela exatamente como aparece, para \
  confirmar que você está marcando a letra certa.

Responda EXCLUSIVAMENTE com o JSON no formato pedido."""

ESQUEMA_SOLVER: dict = {
    "type": "object",
    "properties": {
        "passos": {"type": "string"},
        "resposta": {"type": "string", "enum": [*LETRAS, "indeterminavel"]},
        "texto_escolhido": {"type": "string"},
        "informacao_faltante": {"type": "string"},
    },
    "required": ["passos", "resposta", "texto_escolhido", "informacao_faltante"],
    "additionalProperties": False,
}

RESPONSE_FORMAT_SOLVER: dict = {
    "type": "json_schema",
    "json_schema": {"name": "resolucao", "strict": True, "schema": ESQUEMA_SOLVER},
}


def _alternativas_texto(questao: dict) -> str:
    alts = questao.get("alternativas", {})
    return "\n".join(
        f"  {letra}) {alts.get(letra, '')}" for letra in LETRAS if letra in alts
    )


def montar_pedido_solver(questao: dict) -> str:
    """Só contexto, pergunta e alternativas. Sem gabarito, sem justificativa."""
    return (
        f"CONTEXTO:\n{questao.get('contexto', '')}\n\n"
        f"PERGUNTA:\n{questao.get('pergunta', '')}\n\n"
        f"ALTERNATIVAS:\n{_alternativas_texto(questao)}\n\n"
        "Resolva passo a passo e indique a alternativa correta."
    )


def _normalizar(texto: str) -> str:
    return " ".join(str(texto).lower().split())


def resolver(
    questao: dict,
    n_amostras: int | None = None,
    modelo: str | None = None,
    verboso: bool = True,
) -> dict:
    """
    Resolve a questão N vezes, às cegas, e consolida por voto majoritário.

    É a Solvability do EQGEVAL. O gabarito informado NÃO entra no prompt.
    """
    n = n_amostras or config.N_AMOSTRAS_JUIZ
    juiz = modelo or config.MODELO_JUIZ or config.MODEL_NAME
    gabarito = str(questao.get("gabarito", "")).strip().upper()[:1]
    alts = questao.get("alternativas", {})

    mensagens = [
        {"role": "system", "content": SYSTEM_SOLVER},
        {"role": "user", "content": montar_pedido_solver(questao)},
    ]

    amostras: list[dict] = []
    falhas: list[dict] = []
    for i in range(1, n + 1):
        if verboso:
            print(f"   Resolução {i}/{n} (às cegas)...", flush=True)
        try:
            bruta, _ = cliente.chamar(
                mensagens,
                response_format=RESPONSE_FORMAT_SOLVER,
                modelo=juiz,
                temperatura=config.TEMPERATURA_JUIZ,
                max_tokens=config.MAX_TOKENS_JUIZ,
            )
            amostras.append(bruta)
        except ErroLLM as e:
            falhas.append({"amostra": i, "falha": str(e)})
            if verboso:
                print(f"      falhou: {e}")

    if not amostras:
        return {"ok": False, "erro": "nenhuma resolução concluída", "falhas": falhas}

    respostas = [a["resposta"] for a in amostras]
    maioria, votos = Counter(respostas).most_common(1)[0]

    # O modelo às vezes acerta o raciocínio e erra a letra. Comparar o texto que
    # ele diz ter escolhido com o texto real da alternativa pega esse caso.
    incoerencias = [
        {
            "resposta": a["resposta"],
            "texto_escolhido": a["texto_escolhido"],
            "texto_da_alternativa": alts.get(a["resposta"], ""),
        }
        for a in amostras
        if a["resposta"] in alts
        and _normalizar(a["texto_escolhido"]) != _normalizar(alts[a["resposta"]])
    ]

    # O modelo às vezes preenche informacao_faltante com "indeterminavel" ou
    # "nenhuma"; isso não é informação faltante, é ruído do preenchimento.
    RUIDO = ("indeterminavel", "nenhuma", "n/a", "-", "nao ha", "não há")
    faltantes = [
        a["informacao_faltante"] for a in amostras
        if a["informacao_faltante"].strip()
        and not a["informacao_faltante"].strip().lower().startswith(RUIDO)
    ]

    # Distinguir os dois modos de falha é essencial: "não consegui resolver por
    # falta de dado" é evidência forte contra a QUESTÃO; "resolvi e deu outra
    # letra" pode ser gabarito errado OU incompetência do juiz, e só a revisão
    # humana separa os dois.
    if maioria == gabarito:
        diagnostico = "solucionavel"
    elif maioria == "indeterminavel":
        diagnostico = "insoluvel_dados_faltantes"
    elif votos < len(amostras) / 2 + 0.5:
        diagnostico = "solver_inconsistente"
    else:
        diagnostico = "divergencia_requer_revisao_humana"

    return {
        "ok": True,
        "diagnostico": diagnostico,
        "requer_revisao_humana": diagnostico in (
            "divergencia_requer_revisao_humana", "solver_inconsistente"
        ),
        "resposta_do_solver": maioria,
        "votos": f"{votos}/{len(amostras)}",
        "unanime": votos == len(amostras),
        "respostas_por_amostra": respostas,
        "gabarito_informado": gabarito,
        "confere_com_gabarito": maioria == gabarito,
        "solucionavel": maioria != "indeterminavel" and maioria == gabarito,
        "passos": [a["passos"] for a in amostras],
        "informacao_faltante": faltantes,
        "incoerencias_letra_texto": incoerencias,
        "falhas": falhas,
    }


# ══════════════════════════════════════════════════════════════════════
#  2. CRITIC — julga alinhamento e qualidade
# ══════════════════════════════════════════════════════════════════════

SYSTEM_CRITIC = """\
Você é um professor especialista em educação tecnológica e membro da banca \
organizadora da OBI (Olimpíada Brasileira de Informática). Sua tarefa é AVALIAR \
uma questão de múltipla escolha de nível Iniciação, à luz dos objetivos \
educacionais que orientaram sua criação.

Você não deve reescrever a questão. Deve julgá-la com rigor e apontar o que \
precisa mudar.

Junto com a questão você receberá o RESULTADO DE UMA RESOLUÇÃO INDEPENDENTE: \
outro avaliador resolveu a questão vendo apenas o contexto, a pergunta e as \
alternativas, sem acesso ao gabarito nem à justificativa. Trate esse resultado \
como evidência forte:
- Se a resolução independente chegou a "indeterminavel", a questão é insolúvel \
  a partir do enunciado. Isso costuma acontecer quando dados citados na \
  justificativa nunca foram informados no contexto. É um defeito grave.
- Se ela chegou a uma letra diferente do gabarito, NÃO conclua automaticamente \
  que o gabarito está errado. Há três possibilidades: o gabarito está errado, o \
  enunciado é ambíguo, ou a própria resolução independente errou. Refaça o \
  raciocínio você mesmo, do zero, e decida pela sua própria conclusão. Se a sua \
  análise confirmar o gabarito, mantenha correcao = 1 e registre a divergência \
  na direção de melhoria.
- Se ela bateu com o gabarito, isso é evidência de que a questão é solucionável, \
  mas não garante que ela seja boa.
- Questões da OBI podem ser legitimamente difíceis. Complexidade não é defeito: \
  não penalize clareza nem estilo apenas porque a questão exige muitos passos de \
  raciocínio.

CRITÉRIOS DA OBI (nota de 0 a 1 em cada, em passos de 0,1)
Use apenas valores com uma casa decimal: 0.0, 0.1, 0.2, ... 0.9, 1.0.
Como ler a escala:
  0.0        — não atende
  0.1 a 0.3  — atende muito pouco
  0.4 a 0.6  — atende parcialmente
  0.7 a 0.9  — atende bem, com ressalvas
  1.0        — atende plenamente

- clareza: o enunciado é compreensível e livre de ambiguidades?
- correcao: existe resposta correta válida e única, e o gabarito indicado é ela? \
  Recebe 0 quando o enunciado não traz os dados necessários para chegar à \
  resposta, quando mais de uma alternativa serve, ou quando você mesmo verificou \
  que o gabarito está errado. Uma divergência da resolução independente que você \
  não conseguiu confirmar não basta para zerar este critério — nesse caso deixe \
  1 e descreva a dúvida na direção de melhoria.
- dificuldade: a exigência cognitiva é adequada ao nível Iniciação da OBI e ao \
  nível de Bloom pedido — nem trivial demais, nem fora do alcance?
- estilo_obi: a narrativa e a estrutura lembram uma questão real da competição \
  (contexto lúdico com personagens, regras explícitas, rigor lógico)?
- criatividade: o contexto e a formulação são originais, e não uma variação \
  óbvia de um problema padrão?

Atribua 1 apenas quando o critério é claramente atendido. Na dúvida, atribua 0 e \
explique. Seja rigoroso: aprovar uma questão defeituosa é pior do que reprovar \
uma questão aceitável.

ALINHAMENTO AOS OBJETIVOS EDUCACIONAIS
Para cada uma das cinco dimensões, diga se a questão a atende de fato:
- conceito: o conteúdo avaliado é mesmo esse?
- qualidade_central: a competência é exercitada de verdade, não só mencionada?
- habilidade_central: resolver a questão exige exatamente essa capacidade?
- nivel_bloom: a operação cognitiva exigida corresponde ao nível pedido? \
  Reconhecer não é analisar; aplicar um procedimento não é avaliar.
- contexto: o cenário pedido foi usado, e de forma integrada ao raciocínio?

NOTA GLOBAL (1 a 10)
10 — Excelente: alinhamento completo com conceito e competências, design claro e \
estruturado, profundidade pedagógica, nível cognitivo adequado.
8-9 — Bom: atende os objetivos educacionais, com desvios pequenos de nível cognitivo.
6-7 — Regular: cumpre o conteúdo, mas não desenvolve competência, ou o nível \
cognitivo está desalinhado.
4-5 — Fraco: atende apenas parcialmente o conteúdo exigido; desalinhamento \
cognitivo significativo.
1-3 — Ruim: desvio grave dos objetivos, ou questão de baixa qualidade.
Uma questão insolúvel ou com gabarito incorreto NÃO PODE receber mais que 3, por \
melhor que seja a redação.

DIREÇÃO DE MELHORIA
Escreva o que precisa ser corrigido e como, de forma acionável. Esse texto será \
usado depois para reescrever a questão, então seja específico: aponte o trecho \
problemático e diga o que colocar no lugar. Não reescreva a questão inteira aqui.

Responda EXCLUSIVAMENTE com o JSON no formato pedido, sem texto antes ou depois."""


def montar_pedido_critic(
    questao: dict,
    objetivos: ObjetivosEducacionais,
    resolucao: dict,
) -> str:
    """Objetivos + questão completa + o veredito do solver como evidência."""
    if resolucao.get("ok"):
        if resolucao["resposta_do_solver"] == "indeterminavel":
            veredito = (
                "NÃO CONSEGUIU RESOLVER — considerou a questão indeterminável "
                f"({resolucao['votos']} das tentativas)."
            )
        else:
            veredito = (
                f"chegou à alternativa {resolucao['resposta_do_solver']} "
                f"({resolucao['votos']} das tentativas); o gabarito informado é "
                f"{resolucao['gabarito_informado']} — "
                + ("CONFEREM." if resolucao["confere_com_gabarito"] else "NÃO CONFEREM.")
            )
        faltante = resolucao.get("informacao_faltante") or []
        bloco = f"RESOLUÇÃO INDEPENDENTE (às cegas): {veredito}"
        if faltante:
            bloco += "\nInformação apontada como ausente do enunciado:\n" + "\n".join(
                f"  - {t}" for t in faltante[:3]
            )
        bloco += f"\nRaciocínio de uma das tentativas:\n{resolucao['passos'][0][:1200]}"
    else:
        bloco = "RESOLUÇÃO INDEPENDENTE: não disponível (falha técnica)."

    return (
        f"{objetivos.para_prompt()}\n\n"
        "Questão a avaliar:\n\n"
        f"CONTEXTO:\n{questao.get('contexto', '')}\n\n"
        f"PERGUNTA:\n{questao.get('pergunta', '')}\n\n"
        f"ALTERNATIVAS:\n{_alternativas_texto(questao)}\n\n"
        f"GABARITO INFORMADO: {questao.get('gabarito', '')}\n\n"
        f"JUSTIFICATIVA INFORMADA:\n{questao.get('justificativa_tecnica', '')}\n\n"
        f"{bloco}\n\n"
        "Avalie a questão. Atenção: o gabarito e a justificativa acima fazem "
        "parte do que está sendo avaliado — não os tome como verdade."
    )


def _criterio_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "nota": {"type": "number", "minimum": 0, "maximum": 1},
            "justificativa": {"type": "string"},
        },
        "required": ["nota", "justificativa"],
        "additionalProperties": False,
    }


def _dimensao_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "atende": {"type": "boolean"},
            "justificativa": {"type": "string"},
        },
        "required": ["atende", "justificativa"],
        "additionalProperties": False,
    }


ESQUEMA_CRITIC: dict = {
    "type": "object",
    "properties": {
        "analise": {"type": "string"},
        "criterios": {
            "type": "object",
            "properties": {c: _criterio_schema() for c in CRITERIOS},
            "required": list(CRITERIOS),
            "additionalProperties": False,
        },
        "alinhamento": {
            "type": "object",
            "properties": {d: _dimensao_schema() for d in DIMENSOES},
            "required": list(DIMENSOES),
            "additionalProperties": False,
        },
        "score": {"type": "integer", "minimum": 1, "maximum": 10},
        "direction": {"type": "string"},
    },
    "required": ["analise", "criterios", "alinhamento", "score", "direction"],
    "additionalProperties": False,
}

RESPONSE_FORMAT_CRITIC: dict = {
    "type": "json_schema",
    "json_schema": {
        "name": "avaliacao_questao",
        "strict": True,
        "schema": ESQUEMA_CRITIC,
    },
}


def arredondar_decimo(valor: float) -> float:
    """Prende a nota à grade de 0,1 e ao intervalo [0, 1]."""
    return round(min(1.0, max(0.0, round(float(valor) * 10) / 10)), 1)


def _consolidar_critic(amostras: list[dict]) -> dict:
    """
    Funde N julgamentos (self-consistency).

    Com os critérios em escala graduada, voto majoritário deixa de servir: com
    11 valores possíveis, três amostras quase nunca coincidem. A MEDIANA é o
    análogo natural para valores ordinais — resiste a uma amostra destoante e
    sempre cai sobre um valor da própria grade quando N é ímpar.
    """
    criterios: dict[str, dict] = {}
    for c in CRITERIOS:
        notas = [arredondar_decimo(a["criterios"][c]["nota"]) for a in amostras]
        criterios[c] = {
            "nota": arredondar_decimo(statistics.median(notas)),
            "notas_por_amostra": notas,
            # A dispersão diz se o juiz está seguro: 0 significa unanimidade.
            "amplitude": round(max(notas) - min(notas), 2),
            "justificativas": [a["criterios"][c]["justificativa"] for a in amostras],
        }

    alinhamento: dict[str, dict] = {}
    for d in DIMENSOES:
        marcas = [a["alinhamento"][d]["atende"] for a in amostras]
        atende, votos = Counter(marcas).most_common(1)[0]
        alinhamento[d] = {
            "atende": atende,
            "votos": f"{votos}/{len(amostras)}",
            "justificativas": [a["alinhamento"][d]["justificativa"] for a in amostras],
        }

    scores = [a["score"] for a in amostras]
    return {
        "criterios": criterios,
        "alinhamento": alinhamento,
        "score": round(statistics.mean(scores), 1),
        "scores_por_amostra": scores,
        "analises": [a["analise"] for a in amostras],
        "direction": max((a["direction"] for a in amostras), key=len),
    }


def avaliar(
    questao: dict,
    objetivos: ObjetivosEducacionais | dict,
    n_amostras: int | None = None,
    modelo_juiz: str | None = None,
    verboso: bool = True,
) -> dict:
    """
    Avalia uma questão: resolve às cegas, depois julga. Devolve o consolidado.

    n_amostras > 1 ativa self-consistency por voto majoritário (Cheng usa 5),
    aplicada às duas etapas. modelo_juiz diferente do gerador é a validação
    cruzada da seção 5.4 do relatório.
    """
    if isinstance(objetivos, dict):
        objetivos = ObjetivosEducacionais(**objetivos)

    n = n_amostras or config.N_AMOSTRAS_JUIZ
    juiz = modelo_juiz or config.MODELO_JUIZ or config.MODEL_NAME
    inicio = time.time()

    # ── etapa 1: solucionabilidade, em isolamento ──
    resolucao = resolver(questao, n, juiz, verboso)

    # ── etapa 2: julgamento ──
    mensagens = [
        {"role": "system", "content": SYSTEM_CRITIC},
        {"role": "user", "content": montar_pedido_critic(questao, objetivos, resolucao)},
    ]

    amostras: list[dict] = []
    falhas: list[dict] = []
    meta_chamada: dict = {}
    for i in range(1, n + 1):
        if verboso:
            print(f"   Julgamento {i}/{n} ({juiz})...", flush=True)
        try:
            bruta, meta_chamada = cliente.chamar(
                mensagens,
                response_format=RESPONSE_FORMAT_CRITIC,
                modelo=juiz,
                temperatura=config.TEMPERATURA_JUIZ,
                max_tokens=config.MAX_TOKENS_JUIZ,
            )
            amostras.append(bruta)
        except ErroLLM as e:
            registro = {"amostra": i, "falha": str(e)}
            if e.resposta_bruta:
                registro["resposta_bruta"] = e.resposta_bruta
            falhas.append(registro)
            if verboso:
                print(f"      falhou: {e}")

    if not amostras:
        return {
            "ok": False,
            "erro": "nenhum julgamento foi concluído",
            "resolucao": resolucao,
            "falhas": falhas,
            "objetivos": objetivos.para_dict(),
        }

    resultado = _consolidar_critic(amostras)
    resultado.update({
        "ok": True,
        "resolucao": resolucao,
        "objetivos": objetivos.para_dict(),
        "gabarito_informado": str(questao.get("gabarito", "")).strip().upper()[:1],
        "metricas": {
            # Seção 5.4 do relatório: soma dos 5 critérios, de 0 a 5.
            "pontuacao_obi": round(
                sum(resultado["criterios"][c]["nota"] for c in CRITERIOS), 2
            ),
            # Pass Rate (Cheng, A.4): falha se QUALQUER objetivo não for atendido.
            "pass_rate_ok": all(
                resultado["alinhamento"][d]["atende"] for d in DIMENSOES
            ),
            # Solvability (Cheng, A.4): vem do solver isolado, não do juiz.
            "solucionavel": resolucao.get("solucionavel", False),
            # Separa "a questão está quebrada" de "o juiz não deu conta".
            "diagnostico": resolucao.get("diagnostico", "indisponivel"),
            "requer_revisao_humana": resolucao.get("requer_revisao_humana", True),
        },
        "meta": {
            "modelo_juiz": juiz,
            "modelo_gerador": config.MODEL_NAME,
            "autoavaliacao": juiz == config.MODEL_NAME,
            "temperatura_juiz": config.TEMPERATURA_JUIZ,
            "versao_prompt_critic": VERSAO_PROMPT_CRITIC,
            "n_amostras_pedidas": n,
            "n_amostras_validas": len(amostras),
            "falhas": falhas,
            "segundos": round(time.time() - inicio, 1),
            "avaliado_em": datetime.now().isoformat(timespec="seconds"),
            "uso_tokens": meta_chamada.get("uso_tokens", {}),
            "esquema_json_usado": meta_chamada.get("esquema_json_usado"),
        },
    })
    return resultado


# ══════════════════════════════════════════════════════════════════════
#  EXIBIÇÃO
# ══════════════════════════════════════════════════════════════════════

def exibir(av: dict) -> None:
    sep = "=" * 72

    if not av.get("ok"):
        print(f"\n{av.get('erro', 'falha na avaliação')}")
        for f in av.get("falhas", []):
            print(f"  amostra {f['amostra']}: {f['falha']}")
        return

    m = av["metricas"]
    r = av["resolucao"]

    print(f"\n{sep}")
    print(f"  AVALIAÇÃO — juiz: {av['meta']['modelo_juiz']}"
          f"{'  (autoavaliação)' if av['meta']['autoavaliacao'] else '  (validação cruzada)'}")
    print(sep)

    print("\nRESOLUÇÃO ÀS CEGAS  (sem ver gabarito nem justificativa)")
    if r.get("ok"):
        print(f"  Resposta do solver .. {r['resposta_do_solver']}  ({r['votos']})")
        print(f"  Gabarito informado .. {r['gabarito_informado']}")
        print(f"  Confere ............. {'sim' if r['confere_com_gabarito'] else 'NÃO'}")
        print(f"  Diagnóstico ......... {r.get('diagnostico', '?')}")
        for txt in r.get("informacao_faltante", [])[:3]:
            print(f"  Falta no enunciado .. {txt[:100]}")
        for inc in r.get("incoerencias_letra_texto", [])[:2]:
            print(f"  ⚠ letra/texto ....... marcou {inc['resposta']} mas citou "
                  f"{inc['texto_escolhido'][:50]!r}")
    else:
        print(f"  {r.get('erro')}")

    print(f"\nCRITÉRIOS OBI  ({m['pontuacao_obi']}/5)")
    for c in CRITERIOS:
        dado = av["criterios"][c]
        print(f"  {'✓' if dado['nota'] else '✗'} {c:<14} {dado['votos']:>6}   "
              f"{dado['justificativas'][0][:74]}")

    print(f"\nALINHAMENTO AOS OBJETIVOS  ({'PASSA' if m['pass_rate_ok'] else 'FALHA'})")
    for d in DIMENSOES:
        dado = av["alinhamento"][d]
        print(f"  {'✓' if dado['atende'] else '✗'} {d:<20} {dado['votos']:>6}   "
              f"{dado['justificativas'][0][:68]}")

    print(f"\nNOTA GLOBAL: {av['score']}/10   (amostras: {av['scores_por_amostra']})")
    print(f"SOLUCIONÁVEL: {'sim' if m['solucionavel'] else 'NÃO'}")
    if m.get("requer_revisao_humana"):
        print("⚠ REQUER REVISÃO HUMANA: o solver divergiu do gabarito sem apontar")
        print("  dado faltante. Pode ser gabarito errado OU limitação do modelo")
        print("  juiz — só uma pessoa separa os dois.")
    print(f"\nDIREÇÃO DE MELHORIA\n{av['direction']}")
    print(f"\n{sep}\n")


def salvar(av: dict, origem: Path | None = None) -> Path:
    destino = PASTA / config.PASTA_SAIDA / "avaliacoes"
    destino.mkdir(parents=True, exist_ok=True)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = origem.stem if origem else "questao"
    caminho = destino / f"avaliacao_{base}_{carimbo}.json"
    caminho.write_text(json.dumps(av, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho


# ══════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════

def carregar_arquivo(caminho: Path) -> tuple[dict, dict]:
    """Lê um JSON do gerador (ou caso de teste) e devolve (questao, objetivos)."""
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    questao = dados.get("questao", dados)
    objetivos = dados.get("objetivos")
    if not objetivos:
        raise ValueError(
            f"{caminho.name} não traz o bloco 'objetivos'. O Critic precisa dos "
            "objetivos educacionais para julgar alinhamento."
        )
    return questao, objetivos


def main() -> None:
    ap = argparse.ArgumentParser(description="Avalia questões geradas (módulo Critic).")
    ap.add_argument("arquivos", nargs="+", type=Path,
                    help="JSON(s) salvos pelo gerador")
    ap.add_argument("--amostras", type=int, default=None,
                    help=f"avaliações por etapa (padrão {config.N_AMOSTRAS_JUIZ})")
    ap.add_argument("--juiz", default=None,
                    help="modelo juiz; diferente do gerador = validação cruzada")
    ap.add_argument("--salvar", action="store_true",
                    help="grava o resultado em questoes_geradas/avaliacoes/")
    args = ap.parse_args()

    for caminho in args.arquivos:
        if not caminho.exists():
            print(f"não encontrado: {caminho}")
            continue

        print(f"\n### {caminho.name}")
        try:
            questao, objetivos = carregar_arquivo(caminho)
        except ValueError as e:
            print(f"  {e}")
            continue

        try:
            av = avaliar(questao, objetivos, args.amostras, args.juiz)
        except RuntimeError as e:
            print(f"\n{e}\n")
            sys.exit(1)

        exibir(av)
        if args.salvar and av.get("ok"):
            print(f"Salvo em: {salvar(av, caminho)}")


if __name__ == "__main__":
    main()
