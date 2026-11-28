"""
Prompts — implementação do template de Cheng et al. (2025), Tabela 7.

O prompt do sistema é montado a partir de UM template único, e não de uma
cópia quase idêntica por nível. Cada nível de Bloom contribui apenas com o seu bloco
específico (definição, diretrizes e tipo de distrator), de modo que uma regra
geral — "5 alternativas", por exemplo — existe em um só lugar.

Ordem dos blocos, seguindo o artigo:
    1. Papel e Objetivo          (Role and Goal)
    2. Regras e Diretrizes       (Status Determination Rules)
    3. Diretrizes do nível alvo  (extensão de domínio: Bloom + OBI)
    4. Exemplos                  (few_shots — entregues como turnos de chat)
    5. Formato de Saída          (JSON com question_design_thought primeiro)
    6. Entradas                  (objetivos educacionais — na mensagem do usuário)
"""

from __future__ import annotations

from objetivos import NIVEL_LABELS, ObjetivosEducacionais

VERSAO_PROMPT = "agosto-2025-v1"


# ══════════════════════════════════════════════════════════════════════
#  1. PAPEL E OBJETIVO
# ══════════════════════════════════════════════════════════════════════

PERSONA = (
    "Você é um professor especialista em educação tecnológica e membro da banca "
    "organizadora da OBI (Olimpíada Brasileira de Informática). Você está analisando "
    "objetivos educacionais para projetar e criar uma questão de múltipla escolha "
    "inédita de lógica de programação, do nível Iniciação.\n"
    "Seu objetivo é desenvolver uma questão bem estruturada que se alinhe aos "
    "objetivos educacionais fornecidos, ao mesmo tempo em que fomenta as "
    "competências essenciais do aluno."
)


# ══════════════════════════════════════════════════════════════════════
#  2. REGRAS E DIRETRIZES DE QUALIDADE
#     (Status Determination Rules — Conceitos + Desenvolvimento de
#      Competências, este último ausente na versão anterior do gerador)
# ══════════════════════════════════════════════════════════════════════

REGRAS_QUALIDADE = """\
Regras e Diretrizes de Qualidade:

Conceitos:
- Garanta o alinhamento completo com o Conceito exigido nos objetivos educacionais.
- Defina o problema de forma clara e sem ambiguidades, mantendo o rigor lógico e uma
  progressão clara do raciocínio.
- Considere o nível cognitivo do público-alvo: estudantes do nível Iniciação da OBI.

Desenvolvimento de Competências:
- Integre a Qualidade Central e a Habilidade Central de forma natural ao conteúdo da
  questão, e não como um rótulo acrescentado ao final.
- Construa conexões sólidas entre os conceitos envolvidos: resolver a questão deve
  exigir articulá-los, e não tratá-los isoladamente.
- A questão tem responsabilidade pedagógica. O contexto lúdico existe para dar
  concretude ao raciocínio exigido, nunca para substituí-lo.

Estrutura e solucionabilidade:
- Crie um contexto lúdico com personagens e narrativa coerente, ambientado no Contexto
  informado nos objetivos educacionais.
- A questão deve ser solucionável: a resposta correta precisa ser única e demonstrável
  usando apenas as informações do enunciado.
- Forneça exatamente 5 alternativas (A, B, C, D, E), das quais obrigatoriamente apenas
  uma é correta.
- Os distratores devem ser plausíveis e representar erros de raciocínio, lacunas de
  conhecimento ou concepções equivocadas comuns entre estudantes. Nunca use alternativas
  obviamente absurdas nem alternativas que possam ser eliminadas por suposição superficial.
- Varie a letra do gabarito de uma geração para outra; não privilegie nenhuma posição."""


# ══════════════════════════════════════════════════════════════════════
#  3. BLOCOS POR NÍVEL DE BLOOM
# ══════════════════════════════════════════════════════════════════════

BLOCOS_BLOOM: dict[str, dict[str, str]] = {

    "lembrar": {
        "numero": "1",
        "significado": (
            "- Recuperar informações da memória de longo prazo.\n"
            "- Reconhecer, identificar, listar, nomear, definir, memorizar.\n"
            "- O aluno deve localizar informações diretamente fornecidas ou reconhecer "
            "padrões simples."
        ),
        "diretrizes": (
            "- A questão deve exigir que o aluno RECONHEÇA ou IDENTIFIQUE algo com base em\n"
            "  informações explicitamente fornecidas no enunciado.\n"
            "- Pode envolver: verificar se uma regra é satisfeita, identificar elementos de\n"
            "  uma lista, reconhecer padrões em sequências dadas.\n"
            "- NÃO deve exigir análise complexa, dedução profunda ou criação de estratégias."
        ),
        "distratores": "erros de leitura do enunciado ou confusão entre elementos parecidos",
    },

    "compreender": {
        "numero": "2",
        "significado": (
            "- Demonstrar entendimento de fatos e ideias.\n"
            "- Interpretar, explicar, classificar, resumir, inferir, comparar, traduzir.\n"
            "- O aluno deve mostrar que entendeu um conceito, não apenas memorizou."
        ),
        "diretrizes": (
            "- A questão deve exigir que o aluno INTERPRETE uma definição, diagrama, tabela\n"
            "  ou processo e demonstre compreensão traduzindo a informação de uma forma para outra.\n"
            "- Pode envolver: interpretar padrões visuais ou numéricos, explicar o resultado\n"
            "  de um processo simples, classificar elementos segundo critérios dados.\n"
            "- Deve ir ALÉM do simples reconhecimento, mas NÃO deve exigir aplicação a\n"
            "  situações completamente novas."
        ),
        "distratores": "erros de interpretação comuns",
    },

    "aplicar": {
        "numero": "3",
        "significado": (
            "- Usar informação em situações novas ou concretas.\n"
            "- Executar, implementar, usar, calcular, resolver, demonstrar.\n"
            "- O aluno deve aplicar um procedimento ou método conhecido a um caso específico."
        ),
        "diretrizes": (
            "- A questão deve exigir que o aluno EXECUTE um procedimento dado ou APLIQUE uma\n"
            "  regra conhecida a uma situação concreta.\n"
            "- Pode envolver: seguir um algoritmo passo a passo, calcular um resultado usando\n"
            "  regras definidas, aplicar métodos a dados específicos.\n"
            "- Deve ser mais do que compreensão passiva, mas NÃO requer decompor o problema\n"
            "  nem criar soluções originais."
        ),
        "distratores": "erros de cálculo ou aplicação incorreta de uma das regras",
    },

    "analisar": {
        "numero": "4",
        "significado": (
            "- Decompor informação em partes, encontrar padrões, identificar relações e estruturas.\n"
            "- Diferenciar, organizar, comparar, deduzir, examinar, decompor, distinguir.\n"
            "- O aluno deve examinar relações entre partes e identificar como elas se conectam."
        ),
        "diretrizes": (
            "- A questão deve exigir que o aluno DECOMPONHA um problema em partes, ANALISE\n"
            "  múltiplas restrições e suas interdependências, ou DEDUZA conclusões a partir\n"
            "  de premissas.\n"
            "- Pode envolver: analisar restrições simultâneas, identificar relações de\n"
            "  causa-efeito, examinar a estrutura lógica de argumentos complexos.\n"
            "- Deve ir ALÉM de aplicar um procedimento: exige pensar sobre a ESTRUTURA do problema."
        ),
        "distratores": "análises parciais, que consideram apenas parte das restrições",
    },

    "avaliar": {
        "numero": "5",
        "significado": (
            "- Fazer julgamentos baseados em critérios e padrões.\n"
            "- Julgar, justificar, validar, criticar, verificar, defender, argumentar.\n"
            "- O aluno deve tomar uma decisão fundamentada sobre correção, viabilidade ou otimalidade."
        ),
        "diretrizes": (
            "- A questão deve exigir que o aluno JULGUE a validade de afirmações, JUSTIFIQUE\n"
            "  por que algo é impossível, ou AVALIE qual solução é melhor segundo critérios dados.\n"
            "- Pode envolver: determinar se uma solução é ótima, verificar a correção de uma\n"
            "  afirmação, comparar estratégias e decidir qual é a melhor.\n"
            "- Deve ir ALÉM da análise: exige um JULGAMENTO fundamentado em raciocínio crítico."
        ),
        "distratores": "julgamentos parciais, corretos sob apenas um dos critérios",
    },

}


# ══════════════════════════════════════════════════════════════════════
#  5. FORMATO DE SAÍDA
# ══════════════════════════════════════════════════════════════════════

FORMATO_SAIDA = """\
Formato de Saída (JSON):
Para garantir a qualidade, você deve primeiro PLANEJAR a questão e só depois escrevê-la.
A chave "question_design_thought" vem primeiro por isso: descreva nela todo o seu
planejamento — como integrou o Conceito, a Qualidade Central, a Habilidade Central, o
nível de Bloom e o Contexto, e como garantiu que existe uma única resposta correta —
ANTES de redigir o enunciado e as alternativas.

Retorne EXCLUSIVAMENTE o JSON abaixo, sem nenhum texto antes ou depois:
{
  "question_design_thought": "explicação detalhada da sua abordagem de design da questão",
  "contexto": "apenas o texto contendo a historinha, as regras e o cenário lúdico",
  "pergunta": "a pergunta direta ao aluno sobre o problema apresentado no contexto",
  "alternativas": {"A": "...", "B": "...", "C": "...", "D": "...", "E": "..."},
  "gabarito": "letra da alternativa correta (A, B, C, D ou E)",
  "justificativa_tecnica": "por que a resposta está correta e por que cada distrator está incorreto"
}"""


# ══════════════════════════════════════════════════════════════════════
#  MONTAGEM
# ══════════════════════════════════════════════════════════════════════

def montar_system_prompt(nivel: str) -> str:
    """Monta o prompt do sistema para um nível de Bloom a partir do template único."""
    if nivel not in BLOCOS_BLOOM:
        raise ValueError(f"Nível inválido: {nivel!r}. Use um de: {list(BLOCOS_BLOOM)}")

    b = BLOCOS_BLOOM[nivel]
    rotulo = NIVEL_LABELS[nivel].upper()

    return (
        f"{PERSONA}\n\n"
        f"A questão deve avaliar o NÍVEL {b['numero']} da Taxonomia de Bloom: {rotulo}.\n\n"
        f"O que significa \"{NIVEL_LABELS[nivel]}\":\n{b['significado']}\n\n"
        f"Diretrizes do nível:\n{b['diretrizes']}\n\n"
        f"{REGRAS_QUALIDADE}\n"
        f"- Neste nível, baseie os distratores em {b['distratores']}.\n\n"
        f"{FORMATO_SAIDA}"
    )


def montar_pedido(objetivos: ObjetivosEducacionais) -> str:
    """
    Monta a mensagem do usuário: o bloco 'Entradas (Objetivos Educacionais)'.

    O MESMO texto é usado nos turnos few-shot e na requisição real, para que os
    exemplos demonstrem exatamente o mapeamento entrada -> saída esperado.
    """
    return (
        "Projete e escreva uma questão de múltipla escolha inédita da OBI "
        "(nível Iniciação) a partir dos objetivos educacionais abaixo.\n\n"
        f"{objetivos.para_prompt()}\n\n"
        "Retorne APENAS o JSON solicitado, sem texto antes ou depois."
    )


# ══════════════════════════════════════════════════════════════════════
#  ESQUEMA JSON — usado em response_format (structured output)
# ══════════════════════════════════════════════════════════════════════

ESQUEMA_QUESTAO: dict = {
    "type": "object",
    "properties": {
        "question_design_thought": {"type": "string"},
        "contexto": {"type": "string"},
        "pergunta": {"type": "string"},
        "alternativas": {
            "type": "object",
            "properties": {
                "A": {"type": "string"},
                "B": {"type": "string"},
                "C": {"type": "string"},
                "D": {"type": "string"},
                "E": {"type": "string"},
            },
            "required": ["A", "B", "C", "D", "E"],
            "additionalProperties": False,
        },
        "gabarito": {"type": "string", "enum": ["A", "B", "C", "D", "E"]},
        "justificativa_tecnica": {"type": "string"},
    },
    "required": [
        "question_design_thought",
        "contexto",
        "pergunta",
        "alternativas",
        "gabarito",
        "justificativa_tecnica",
    ],
    "additionalProperties": False,
}

RESPONSE_FORMAT: dict = {
    "type": "json_schema",
    "json_schema": {
        "name": "questao_obi",
        "strict": True,
        "schema": ESQUEMA_QUESTAO,
    },
}
