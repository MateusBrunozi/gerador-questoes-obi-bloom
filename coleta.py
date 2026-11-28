"""
Leitura dos dados da coleta com participantes, com as regras de inclusão.

Usado por `rodar_critic_coleta.py` e por `analisar_coleta.py`, para que os dois
partam exatamente dos mesmos conjuntos. A metodologia ("Preparação dos Dados")
define DOIS conjuntos:

    VÁLIDAS   — sessões com termo de consentimento aceito, que não sejam testes.
                Servem às análises feitas por questão ou por resposta: correção
                do gabarito, humano × Critic, questão-âncora, aceitação,
                comentários, aderência ao padrão OBI, alucinações e auditoria.

    COMPLETAS — válidas com as cinco avaliações: uma questão de cada nível do
                roteiro (Compreender, Aplicar, Analisar, Avaliar) e a âncora.
                Servem à comparação entre níveis de Bloom dentro de cada
                participante (teste de Friedman), que exige os quatro níveis.

Sessões de teste feitas antes da coleta real podem ser descartadas por data
(DATA_INICIO_COLETA) ou uma a uma (SESSOES_EXCLUIDAS). As sessões de 11/11/2026
são de participantes reais (confirmado pelo autor em 23/11/2026) e entram.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import config
import feedback

PASTA = Path(__file__).resolve().parent
RAIZ = PASTA / config.PASTA_SAIDA
RAIZ_SESSOES = RAIZ / "sessoes"

# Níveis que cada participante gera (o Lembrar é a questão-âncora, fixa).
NIVEIS_ROTEIRO = ("compreender", "aplicar", "analisar", "avaliar")

# ── Filtros de sessões de teste ──────────────────────────────────────
# Data (AAAA-MM-DD) a partir da qual as sessões contam como coleta real.
# None = não filtra por data.
DATA_INICIO_COLETA: str | None = None

# Códigos de sessão a descartar, por exemplo testes feitos pelo próprio autor.
SESSOES_EXCLUIDAS: set[str] = set()


def _ler(caminho: Path) -> dict | None:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def id_ancora() -> str:
    """Identificador (pelo conteúdo) da questão-âncora em uso."""
    dados = _ler(RAIZ / config.QUESTAO_FIXA)
    if not dados:
        raise FileNotFoundError(f"questão-âncora não encontrada: {config.QUESTAO_FIXA}")
    return feedback.id_da_questao(dados.get("questao", dados))


def questao_ancora() -> tuple[dict, dict]:
    dados = _ler(RAIZ / config.QUESTAO_FIXA)
    return dados["questao"], dados["objetivos"]


@dataclass
class Sessao:
    id: str
    dados: dict
    pasta: Path
    # o último feedback de cada questão (uma pessoa pode reenviar)
    feedbacks: dict[str, dict] = field(default_factory=dict)
    tam: dict | None = None
    motivo_exclusao: str = ""      # vazio = válida
    completa: bool = False
    motivo_incompleta: str = ""

    @property
    def iniciada_em(self) -> str:
        return self.dados.get("iniciada_em", "")

    def questoes_geradas(self) -> list[dict]:
        """Os arquivos de questão gerados nesta sessão, com o id de cada uma."""
        saida = []
        for arq in sorted(self.pasta.glob("questao_*.json")):
            d = _ler(arq)
            if d and d.get("questao"):
                saida.append({**d, "id_questao": feedback.id_da_questao(d["questao"]),
                              "arquivo": arq.name})
        return saida

    def feedback_proprio(self, ancora: str) -> list[dict]:
        """Todas as avaliações de questões geradas pelo participante (sem a âncora)."""
        return [fb for idq, fb in self.feedbacks.items() if idq != ancora]

    def feedback_por_nivel(self, ancora: str) -> dict[str, dict]:
        """O feedback mais recente de cada nível, sem a âncora."""
        por_nivel: dict[str, dict] = {}
        for fb in self.feedback_proprio(ancora):
            nivel = (fb.get("objetivos") or {}).get("nivel_bloom", "")
            atual = por_nivel.get(nivel)
            if atual is None or fb.get("registrado_em", "") > atual.get("registrado_em", ""):
                por_nivel[nivel] = fb
        return por_nivel


def carregar_sessoes() -> list[Sessao]:
    sessoes: list[Sessao] = []
    for pasta in sorted(RAIZ_SESSOES.glob("*/")):
        dados = _ler(pasta / "sessao.json")
        if not dados:
            continue
        s = Sessao(id=dados.get("id_sessao", pasta.name), dados=dados, pasta=pasta)
        for arq in sorted((pasta / "feedback").glob("fb_*.json")):
            fb = _ler(arq)
            if not fb:
                continue
            idq = fb.get("id_questao")
            atual = s.feedbacks.get(idq)
            if atual is None or fb.get("registrado_em", "") > atual.get("registrado_em", ""):
                s.feedbacks[idq] = fb
        tams = [t for t in (_ler(a) for a in sorted((pasta / "tam").glob("tam_*.json"))) if t]
        if tams:
            s.tam = max(tams, key=lambda t: t.get("registrado_em", ""))
        sessoes.append(s)
    return sessoes


def classificar(sessoes: list[Sessao]) -> tuple[list[Sessao], list[Sessao], list[Sessao]]:
    """Devolve (válidas, completas, excluídas). Completas ⊂ válidas."""
    ancora = id_ancora()
    validas, completas, excluidas = [], [], []
    for s in sessoes:
        if s.id in SESSOES_EXCLUIDAS:
            s.motivo_exclusao = "sessão de teste (lista de exclusão)"
        elif DATA_INICIO_COLETA and s.iniciada_em[:10] < DATA_INICIO_COLETA:
            s.motivo_exclusao = "anterior ao início da coleta"
        elif not (s.dados.get("consentimento") or {}).get("aceito"):
            s.motivo_exclusao = "sem termo de consentimento aceito"
        elif not s.feedbacks and not s.tam and not s.questoes_geradas():
            s.motivo_exclusao = "sessão sem nenhum dado"
        if s.motivo_exclusao:
            excluidas.append(s)
            continue
        validas.append(s)
        faltam = [n for n in NIVEIS_ROTEIRO if n not in s.feedback_por_nivel(ancora)]
        if not s.feedbacks:
            s.motivo_incompleta = "nenhuma avaliação enviada"
        elif ancora not in s.feedbacks:
            s.motivo_incompleta = "sem avaliação da questão-âncora"
        elif faltam:
            s.motivo_incompleta = "avaliações incompletas (falta " + ", ".join(faltam) + ")"
        s.completa = not s.motivo_incompleta
        if s.completa:
            completas.append(s)
    return validas, completas, excluidas


def aplicar_regras(sessoes: list[Sessao]) -> tuple[list[Sessao], list[Sessao]]:
    """Compatibilidade: devolve (completas, demais)."""
    validas, completas, excluidas = classificar(sessoes)
    return completas, [s for s in sessoes if s not in completas]
