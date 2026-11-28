"""
Validação da questão gerada.

O PDF "Definição de boa Questão" fixa dois requisitos que nenhum prompt garante
sozinho: a resposta correta deve ser única e inequivocamente válida, e os
distratores devem ser plausíveis sem serem elimináveis por suposição superficial.
Este módulo faz as verificações que dá para fazer por programa — as demais
(solucionabilidade real, qualidade pedagógica) exigem um avaliador, humano ou LLM.

Separa ERROS (a questão é inutilizável, vale gerar de novo) de AVISOS (a questão
serve, mas o problema deve ser registrado para a análise do TCC).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

LETRAS = ("A", "B", "C", "D", "E")

CHAVES_OBRIGATORIAS = (
    "question_design_thought",
    "contexto",
    "pergunta",
    "alternativas",
    "gabarito",
    "justificativa_tecnica",
)

# Formulações que enfraquecem uma questão de múltipla escolha.
PADROES_RUINS = (
    r"\bnenhuma\s+das\s+(alternativas|anteriores|op[çc][õo]es)\b",
    r"\btodas\s+as\s+(alternativas|anteriores|op[çc][õo]es)\b",
    r"\bn\.?d\.?a\.?\b",
)


@dataclass
class Relatorio:
    erros: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.erros

    def resumo(self) -> str:
        partes = []
        if self.erros:
            partes.append("ERROS:\n  - " + "\n  - ".join(self.erros))
        if self.avisos:
            partes.append("AVISOS:\n  - " + "\n  - ".join(self.avisos))
        return "\n".join(partes) if partes else "Nenhum problema encontrado."


def _normalizar(texto: str) -> str:
    """Minúsculas, sem acentos, sem pontuação, espaços colapsados."""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^\w\s]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def _similaridade(a: str, b: str) -> float:
    return SequenceMatcher(None, _normalizar(a), _normalizar(b)).ratio()


def validar(
    questao: dict,
    contextos_fewshot: list[str] | None = None,
    limiar_similaridade: float = 0.60,
) -> Relatorio:
    """Valida a estrutura e a higiene básica de uma questão gerada."""
    rel = Relatorio()

    # ── 1. Chaves obrigatórias ───────────────────────────────────────
    faltando = [k for k in CHAVES_OBRIGATORIAS if k not in questao]
    if faltando:
        rel.erros.append(f"chaves ausentes no JSON: {', '.join(faltando)}")
        return rel  # sem as chaves, o resto não faz sentido

    # ── 2. Campos de texto não vazios ────────────────────────────────
    for campo, minimo in (("contexto", 80), ("pergunta", 10),
                          ("question_design_thought", 80),
                          ("justificativa_tecnica", 40)):
        valor = str(questao.get(campo, "")).strip()
        if not valor:
            rel.erros.append(f"campo '{campo}' vazio")
        elif len(valor) < minimo:
            rel.avisos.append(
                f"campo '{campo}' muito curto ({len(valor)} caracteres)"
            )

    # ── 3. Alternativas ──────────────────────────────────────────────
    alts = questao.get("alternativas")
    if not isinstance(alts, dict):
        rel.erros.append("'alternativas' não é um objeto JSON")
        return rel

    if set(alts.keys()) != set(LETRAS):
        rel.erros.append(
            f"as alternativas devem ser exatamente A-E; vieram: "
            f"{sorted(alts.keys())}"
        )
    else:
        vazias = [letra for letra in LETRAS if not str(alts[letra]).strip()]
        if vazias:
            rel.erros.append(f"alternativas vazias: {', '.join(vazias)}")

        # duplicatas entre alternativas quebram a unicidade da resposta
        vistos: dict[str, str] = {}
        for letra in LETRAS:
            chave = _normalizar(alts[letra])
            if chave and chave in vistos:
                rel.erros.append(
                    f"alternativas {vistos[chave]} e {letra} são idênticas"
                )
            vistos[chave] = letra

    # ── 4. Gabarito ──────────────────────────────────────────────────
    gabarito = str(questao.get("gabarito", "")).strip().upper()[:1]
    if gabarito not in LETRAS:
        rel.erros.append(f"gabarito inválido: {questao.get('gabarito')!r}")
    elif gabarito not in alts:
        rel.erros.append(f"gabarito '{gabarito}' não existe entre as alternativas")

    # ── 5. Formulações que enfraquecem a questão ─────────────────────
    texto_alts = " ".join(str(v) for v in alts.values())
    for padrao in PADROES_RUINS:
        if re.search(padrao, _normalizar(texto_alts)):
            rel.avisos.append(
                "alternativa do tipo 'todas/nenhuma das anteriores' — "
                "má prática em múltipla escolha"
            )
            break

    # ── 6. A justificativa deve discutir o gabarito ──────────────────
    if gabarito in LETRAS:
        justificativa = str(questao.get("justificativa_tecnica", ""))
        if gabarito not in justificativa.upper():
            rel.avisos.append(
                f"a justificativa técnica não menciona a letra do gabarito ({gabarito})"
            )

    # ── 7. Regurgitação de um exemplo few-shot ───────────────────────
    # Os exemplos são questões reais da OBI: se o modelo copiar um deles, a
    # questão deixa de ser inédita.
    if contextos_fewshot:
        contexto_gerado = str(questao.get("contexto", ""))
        for i, referencia in enumerate(contextos_fewshot):
            s = _similaridade(contexto_gerado, referencia)
            if s >= limiar_similaridade:
                rel.erros.append(
                    f"contexto {s:.0%} similar ao exemplo few-shot #{i + 1} "
                    f"— a questão não é inédita"
                )
                break

    return rel
