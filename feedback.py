"""
Feedback humano sobre as questões geradas.

É a curadoria humana da seção 5.4 do relatório de qualificação, em formato de
dados. A estrutura espelha de propósito a do Critic — os MESMOS cinco critérios,
a MESMA escala graduada de 0 a 1, a MESMA nota global de 1 a 10 — para que
humano e máquina sejam diretamente comparáveis. Sem isso o feedback vira texto solto, e não dá
para responder à pergunta que o TCC faz: o julgamento automático bate com o de
uma pessoa?

Cada resposta vira um JSON em `questoes_geradas/feedback/`. Nada é sobrescrito:
várias pessoas podem avaliar a mesma questão, que é justamente o necessário para
calcular concordância entre avaliadores.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import config

PASTA = Path(__file__).resolve().parent

# Os mesmos critérios do critic.py, na mesma ordem.
CRITERIOS = ("clareza", "correcao", "dificuldade", "estilo_obi", "criatividade")

ROTULOS_CRITERIOS = {
    "clareza":      "Clareza — o enunciado é compreensível e sem ambiguidade?",
    "correcao":     "Correção — a questão tem uma resposta certa, e o gabarito aponta para ela?",
    "dificuldade":  "Dificuldade — está no nível da OBI Iniciação e no nível de Bloom pedido?",
    "estilo_obi":   "Estilo OBI — parece uma questão da competição?",
    "criatividade": "Criatividade — o contexto é original, não uma variação óbvia?",
}

# Uma linha de apoio por critério, exibida abaixo do rótulo.
#
# Existe porque o Critic recebe um PARÁGRAFO explicando cada critério (ver o
# prompt em critic.py) enquanto a pessoa recebia só o rótulo — e os dois
# precisam pontuar a mesma coisa para a comparação humano × máquina da seção
# 5.4 significar alguma coisa. Sem isso, divergência entre eles pode ser só
# diferença de enunciado.
#
# "correcao" ganhou a explicação mais longa de propósito: o rótulo antigo
# ("existe uma resposta certa, única, e o gabarito é ela?") empacotava três
# perguntas numa nota só e não dizia o que fazer quando uma falha e as outras
# não — justamente o caso mais comum nas questões geradas, em que o modelo
# resolve certo e transcreve a letra errada.
AJUDAS_CRITERIOS = {
    "clareza": (
        "**0** você não entendeu o que era pedido · **0,5** dá para entender, "
        "mas relendo ou adivinhando · **1** claro de primeira."
    ),
    "correcao": (
        "**0** faltam dados para resolver, mais de uma alternativa serve, ou "
        "o gabarito aponta para a errada · **0,5** dá para resolver, mas com "
        "ressalva · **1** uma resposta certa, e o gabarito é ela.  \n"
        "Se você resolveu e chegou a outra letra, **confira sua conta antes "
        "de zerar** — mas, tendo certeza, zere: encontrar gabarito errado é "
        "um dos achados mais úteis desta pesquisa."
    ),
    "dificuldade": (
        "São duas coisas: adequada a quem está começando (nem trivial, nem "
        "fora de alcance) **e** compatível com o nível de Bloom pedido, que "
        "aparece na caixa de objetivos acima da questão."
    ),
    "estilo_obi": (
        "A OBI usa contexto com história e personagens, regras explícitas e "
        "linguagem acessível. **0** parece exercício de livro didático · "
        "**1** passaria por questão da prova."
    ),
    "criatividade": (
        "**0** o contexto é genérico ou repete um clichê · **1** a situação é "
        "original e o contexto ajuda a entender o problema, em vez de só "
        "enfeitar."
    ),
}

# A mesma grade que o Critic usa nos critérios: 0 a 1 em passos de 0,1. Manter
# humano e máquina na MESMA escala é o que permite comparar os dois julgamentos.
# São 11 posições e não 10 porque o zero precisa existir: sem ele não há como
# dizer que um critério simplesmente não é atendido.
ESCALA = tuple(round(i / 10, 1) for i in range(11))

# Com 11 níveis não faz sentido escrever uma definição para cada um. As faixas
# abaixo ancoram a leitura sem obrigar ninguém a decorar onze descrições.
FAIXAS = (
    (0.0, 0.0, "não atende"),
    (0.1, 0.3, "atende muito pouco"),
    (0.4, 0.6, "atende parcialmente"),
    (0.7, 0.9, "atende bem, com ressalvas"),
    (1.0, 1.0, "atende plenamente"),
)


def faixa_da_nota(valor: float) -> str:
    """O rótulo qualitativo da faixa em que a nota cai."""
    v = round(float(valor), 1)
    for minimo, maximo, rotulo in FAIXAS:
        if minimo <= v <= maximo:
            return rotulo
    return ""


ROTULOS_ESCALA = {
    v: f"{v:.1f}".replace(".", ",") + f" · {faixa_da_nota(v)}" for v in ESCALA
}

PAPEIS = ("Professor(a)", "Estudante", "Pesquisador(a)", "Outro")

USOS = (
    "Sim, usaria como está",
    "Usaria com pequenos ajustes",
    "Não usaria",
)

LETRAS = ("A", "B", "C", "D", "E")


def _slug(texto: str, tamanho: int = 40) -> str:
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^\w]+", "-", texto.lower()).strip("-")
    return texto[:tamanho] or "questao"


def id_da_questao(questao: dict) -> str:
    """
    Identificador estável de uma questão, derivado do próprio conteúdo.

    Serve para juntar avaliações de pessoas diferentes sobre a mesma questão
    mesmo quando ela chegou por caminhos distintos (arquivo, upload, sessão).
    """
    base = (
        str(questao.get("contexto", ""))
        + str(questao.get("pergunta", ""))
        + json.dumps(questao.get("alternativas", {}), sort_keys=True, ensure_ascii=False)
    )
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def pasta_feedback(base: Path | None = None) -> Path:
    """
    Pasta onde o feedback é salvo.

    `base` é a pasta da sessão do participante (sessao.pasta_da_sessao(...)).
    Sem ela, cai na pasta global legada — usada só por quem chama o módulo
    fora do fluxo de sessão (por exemplo, testes ou uso direto por linha de
    comando).
    """
    destino = Path(base) / "feedback" if base else PASTA / config.PASTA_SAIDA / "feedback"
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def montar_registro(
    questao: dict,
    objetivos: dict,
    avaliador: dict,
    criterios: dict[str, float],
    nota_global: int,
    uso: str,
    comentario: str,
    resolucao_humana: dict | None = None,
    referencia: str = "",
    id_sessao: str = "",
) -> dict:
    """Monta o registro de feedback, com a questão embutida."""
    gabarito = str(questao.get("gabarito", "")).strip().upper()[:1]
    resolucao = dict(resolucao_humana or {})
    if resolucao.get("resposta") in LETRAS:
        resolucao["acertou"] = resolucao["resposta"] == gabarito
    else:
        resolucao["acertou"] = None
    resolucao["gabarito_informado"] = gabarito

    return {
        "id_questao": id_da_questao(questao),
        "id_sessao": id_sessao,
        "referencia": referencia,
        "avaliador": avaliador,
        "criterios": {c: float(criterios.get(c, 0)) for c in CRITERIOS},
        "pontuacao_obi": round(
            sum(float(criterios.get(c, 0)) for c in CRITERIOS), 2
        ),
        "nota_global": int(nota_global),
        "usaria_em_prova": uso,
        "comentario": comentario.strip(),
        "resolucao_humana": resolucao,
        # A questão vai embutida de propósito: se o arquivo de origem for
        # alterado ou apagado, o feedback continua interpretável.
        "objetivos": objetivos,
        "questao": questao,
        "registrado_em": datetime.now().isoformat(timespec="seconds"),
        "versao_formulario": "feedback-v2-graduado",
    }


def salvar(registro: dict, base: Path | None = None) -> Path:
    """Grava o feedback como um arquivo novo; nunca sobrescreve outro."""
    # O nome do arquivo já foi derivado do nome do avaliador. Não é mais: um
    # nome de arquivo é um lugar onde um dado pessoal vaza sem ninguém
    # perceber — backup, listagem de pasta, captura de tela. Agora usa o
    # código anônimo da sessão.
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    nome = (
        f"fb_{registro['id_questao']}_"
        f"{_slug(registro.get('id_sessao') or 'sem-sessao', 20)}_{carimbo}.json"
    )
    caminho = pasta_feedback(base) / nome
    caminho.write_text(
        json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return caminho


def carregar_todos() -> list[dict]:
    """
    Todos os feedbacks já registrados, do mais recente para o mais antigo.

    Agrega duas origens: a pasta de cada sessão de participante
    (questoes_geradas/sessoes/*/feedback/) e a pasta global legada
    (questoes_geradas/feedback/), usada antes de existir pasta por sessão.
    `Path.glob` num diretório inexistente não levanta erro — só não acha nada.
    """
    registros: list[dict] = []
    raiz = PASTA / config.PASTA_SAIDA
    padroes = (raiz / "sessoes").glob("*/feedback/fb_*.json")
    legado = (raiz / "feedback").glob("fb_*.json")
    for arq in list(padroes) + list(legado):
        try:
            registros.append(json.loads(arq.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return sorted(registros, key=lambda r: r.get("registrado_em", ""), reverse=True)


def resumo(registros: list[dict]) -> dict:
    """Agregados simples para a tela e para o capítulo de resultados."""
    if not registros:
        return {"n": 0}

    notas = [r["nota_global"] for r in registros]
    pontuacoes = [r["pontuacao_obi"] for r in registros]
    tentaram = [
        r for r in registros
        if r.get("resolucao_humana", {}).get("acertou") is not None
    ]
    acertos = [r for r in tentaram if r["resolucao_humana"]["acertou"]]

    return {
        "n": len(registros),
        "questoes_avaliadas": len({r["id_questao"] for r in registros}),
        # Contado por sessão, não por nome: sem nome, é o código anônimo que
        # diz se dois feedbacks vieram da mesma pessoa. Registros antigos sem
        # sessão contam cada um como um avaliador distinto — é o melhor que se
        # pode afirmar sobre eles.
        "avaliadores": len({
            r.get("id_sessao") or f"sem-sessao-{i}"
            for i, r in enumerate(registros)
        }),
        "nota_media": round(sum(notas) / len(notas), 1),
        "pontuacao_obi_media": round(sum(pontuacoes) / len(pontuacoes), 1),
        "por_criterio": {
            c: round(
                sum(float(r["criterios"][c]) for r in registros) / len(registros), 2
            )
            for c in CRITERIOS
        },
        "usaria": {
            u: sum(1 for r in registros if r["usaria_em_prova"] == u) for u in USOS
        },
        "resolveram": len(tentaram),
        "acertaram": len(acertos),
    }


def exportar_csv(registros: list[dict]) -> str:
    """Uma linha por feedback, para abrir em planilha ou levar para o R/pandas."""
    colunas = [
        "id_questao", "referencia", "id_sessao", "papel", "registrado_em",
        *CRITERIOS, "pontuacao_obi", "nota_global", "usaria_em_prova",
        "resposta_humana", "gabarito", "acertou", "comentario",
    ]
    linhas = [";".join(colunas)]
    for r in registros:
        res = r.get("resolucao_humana", {})
        valores = [
            r.get("id_questao", ""),
            r.get("referencia", ""),
            r.get("id_sessao", ""),
            r["avaliador"].get("papel", ""),
            r.get("registrado_em", ""),
            *[f"{float(r['criterios'][c]):.2f}" for c in CRITERIOS],
            str(r.get("pontuacao_obi", "")),
            str(r.get("nota_global", "")),
            r.get("usaria_em_prova", ""),
            str(res.get("resposta", "")),
            str(res.get("gabarito_informado", "")),
            "" if res.get("acertou") is None else str(res["acertou"]).lower(),
            (r.get("comentario", "") or "").replace(";", ",").replace("\n", " "),
        ]
        linhas.append(";".join(f'"{v}"' for v in valores))
    return "\n".join(linhas)
