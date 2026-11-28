"""
Objetivos Educacionais — as cinco dimensões de Cheng et al. (2025).

O artigo "From Objectives to Questions" define a entrada obrigatória do prompt
como um conjunto de objetivos educacionais explicitamente separados
(Apêndice A.2 do artigo):

    Concept       -> o conteúdo/tema a ser avaliado
    Core Quality  -> a qualidade/competência central desenvolvida
    Core Ability  -> a capacidade concreta que o aluno precisa exercer
    Bloom Level   -> o nível cognitivo alvo
    Context       -> o cenário em que o problema é ambientado

Este módulo materializa essas cinco dimensões como dados estruturados, em vez
de um único campo de texto livre. É essa separação que permite, depois,
verificar objetivo por objetivo se a questão gerada cumpre o que foi pedido
(métrica Pass Rate do EQGEVAL).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, asdict
from typing import Literal

# O nível 6 (Criar) foi retirado do escopo: o corpus da OBI tem apenas 1 questão
# classificada nesse nível, insuficiente para o few-shot. Ver _removidos/LEIA-ME.md.
NiveisBloom = Literal[
    "lembrar",
    "compreender",
    "aplicar",
    "analisar",
    "avaliar",
]

NIVEL_LABELS: dict[str, str] = {
    "lembrar":     "Lembrar",
    "compreender": "Compreender",
    "aplicar":     "Aplicar",
    "analisar":    "Analisar",
    "avaliar":     "Avaliar",
}

NIVEIS_LISTA: list[str] = list(NIVEL_LABELS.keys())


# ══════════════════════════════════════════════════════════════════════
#  A ESTRUTURA DE OBJETIVOS
# ══════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class ObjetivosEducacionais:
    """As cinco dimensões que alimentam o bloco 'Entradas' do prompt."""

    conceito: str
    qualidade_central: str
    habilidade_central: str
    nivel_bloom: str
    contexto: str

    def __post_init__(self) -> None:
        if self.nivel_bloom not in NIVEL_LABELS:
            raise ValueError(
                f"nivel_bloom inválido: {self.nivel_bloom!r}. "
                f"Use um de: {NIVEIS_LISTA}"
            )
        vazios = [
            campo
            for campo in ("conceito", "qualidade_central",
                          "habilidade_central", "contexto")
            if not str(getattr(self, campo)).strip()
        ]
        if vazios:
            raise ValueError(
                "Objetivos educacionais incompletos. "
                f"Dimensões vazias: {', '.join(vazios)}"
            )

    @property
    def rotulo_bloom(self) -> str:
        return NIVEL_LABELS[self.nivel_bloom]

    def para_prompt(self) -> str:
        """Renderiza o bloco 'Entradas (Objetivos Educacionais)' do prompt."""
        return (
            "Entradas (Objetivos Educacionais):\n"
            f"- Conceito: {self.conceito}\n"
            f"- Qualidade Central: {self.qualidade_central}\n"
            f"- Habilidade Central: {self.habilidade_central}\n"
            f"- Nível de Bloom: {self.rotulo_bloom}\n"
            f"- Contexto: {self.contexto}"
        )

    def para_dict(self) -> dict[str, str]:
        return asdict(self)

    def resumo_curto(self) -> str:
        return f"{self.rotulo_bloom} · {self.conceito} · {self.contexto}"


# ══════════════════════════════════════════════════════════════════════
#  CATÁLOGOS PARA SORTEIO
#  Usados quando o professor não informa uma dimensão. O PDF do
#  planejamento prevê "ESCOLHA ALEATORIAMENTE um conceito ... e um
#  contexto lúdico criativo"; sorteando em Python, e não dentro do
#  modelo, a escolha fica registrada e reprodutível via seed.
# ══════════════════════════════════════════════════════════════════════

# Cada conceito lista OBJETOS de estudo (sintagmas nominais), não habilidades
# prontas. A habilidade é montada juntando o foco cognitivo do nível de Bloom
# ao objeto — assim o sorteio nunca produz uma Habilidade Central cujo verbo
# contradiga o nível pedido (por exemplo, "executar" em uma questão de Analisar).
CONCEITOS: dict[str, list[str]] = {
    "Raciocínio lógico-dedutivo": [
        "as conclusões que decorrem das premissas dadas",
        "quais hipóteses sobrevivem às restrições do enunciado",
    ],
    "Sequências e padrões": [
        "a regra que governa uma sequência",
        "o próximo termo de uma série de símbolos ou números",
    ],
    "Condicionais": [
        "o desfecho de uma regra condicional aplicada a um caso",
        "o efeito combinado de várias condições encadeadas",
    ],
    "Laços e repetição": [
        "o resultado de um procedimento executado repetidamente",
        "quantas vezes uma ação se repete até o laço parar",
    ],
    "Variáveis e estado": [
        "a mudança de valores ao longo de uma sequência de passos",
        "o valor final de uma grandeza após uma série de operações",
    ],
    "Algoritmos passo a passo": [
        "o resultado de um procedimento descrito em linguagem natural",
        "a ordem correta das etapas de um procedimento",
    ],
    "Ordenação e classificação": [
        "a posição de cada elemento segundo um critério dado",
        "o agrupamento de elementos a partir de critérios simultâneos",
    ],
    "Contagem e combinatória": [
        "o número de possibilidades de uma situação concreta",
        "a enumeração sistemática de casos, sem repetir nem omitir",
    ],
    "Restrições simultâneas": [
        "a configuração que satisfaz todas as restrições dadas",
        "qual restrição torna determinada configuração inviável",
    ],
    "Grafos e caminhos": [
        "uma rota válida através das conexões entre os elementos",
        "o caminho de menor custo entre dois pontos",
    ],
    "Otimização simples": [
        "a escolha que minimiza ou maximiza um valor",
        "por que uma solução não pode ser melhorada",
    ],
    "Codificação e representação de símbolos": [
        "a correspondência entre símbolos codificados e o que eles representam",
    ],
    "Representação numérica e padrões": [
        "a propriedade que caracteriza um conjunto de números",
        "a representação de um número em outra forma",
    ],
    "Representação de dados em tabelas": [
        "o significado de um valor dentro de uma tabela",
        "a informação que uma tabela organiza",
    ],
}

# Foco cognitivo de cada nível, usado para montar a Habilidade Central.
FOCO_POR_NIVEL: dict[str, str] = {
    "lembrar":     "reconhecer, diretamente no enunciado,",
    "compreender": "interpretar corretamente",
    "aplicar":     "aplicar as regras dadas para determinar",
    "analisar":    "decompor o problema para determinar",
    "avaliar":     "julgar, contra os critérios do enunciado,",
}

QUALIDADES_CENTRAIS: list[str] = [
    "Raciocínio lógico",
    "Abstração e modelagem do problema",
    "Pensamento algorítmico",
    "Pensamento computacional",
    "Análise sistemática de casos",
    "Argumentação e justificativa",
]

CONTEXTOS_LUDICOS: list[str] = [
    "uma feira de ciências escolar organizada por três amigos",
    "uma oficina de robôs de brinquedo que seguem instruções",
    "um clube de jardinagem que planta canteiros em ordem",
    "uma padaria de bairro que monta encomendas de bolos",
    "uma trilha de escoteiros com placas de sinalização",
    "um torneio de jogos de tabuleiro entre turmas",
    "uma biblioteca escolar reorganizando suas estantes",
    "um festival de pipas com regras de largada",
    "uma cozinha comunitária preparando receitas em etapas",
    "um observatório amador registrando estrelas em cadernos",
    "uma banda escolar ensaiando a ordem das músicas",
    "um mercadinho de trocas onde figurinhas valem pontos",
    "um zoológico organizando o horário de alimentação",
    "uma estação de trem de brinquedo com trilhos e desvios",
    "um ateliê de artesanato pintando peças de cerâmica",
]


def sortear_objetivos(
    nivel_bloom: str,
    rng: random.Random | None = None,
    conceito: str | None = None,
    contexto: str | None = None,
) -> ObjetivosEducacionais:
    """
    Sorteia um conjunto completo de objetivos educacionais para um nível
    de Bloom. Dimensões informadas explicitamente são preservadas.

    Passar um `random.Random(seed)` torna o sorteio reprodutível — importante
    para que os experimentos do TCC possam ser repetidos.
    """
    rng = rng or random.Random()

    if conceito is None:
        conceito = rng.choice(list(CONCEITOS.keys()))

    objeto = rng.choice(
        CONCEITOS.get(conceito, ["o problema proposto no enunciado"])
    )
    habilidade = f"{FOCO_POR_NIVEL[nivel_bloom]} {objeto}"

    return ObjetivosEducacionais(
        conceito=conceito,
        qualidade_central=rng.choice(QUALIDADES_CENTRAIS),
        habilidade_central=habilidade,
        nivel_bloom=nivel_bloom,
        contexto=contexto or rng.choice(CONTEXTOS_LUDICOS),
    )
