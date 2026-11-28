"""
Sessão do participante — anônima.

Ao entrar no site, a pessoa aceita o TCLE (ver tcle.py) e recebe um **código
aleatório**. Nenhum nome é pedido em lugar nenhum. Tudo que ela gera, avalia e
responde fica isolado em `questoes_geradas/sessoes/<id_sessao>/`.

Por que o código é aleatório e não derivado de nada:

1. **Anonimato.** Um id derivado de nome, e-mail ou horário de entrada é um
   identificador indireto — daria para reconhecer quem respondeu o quê. Um
   `secrets.token_hex` não carrega informação nenhuma sobre a pessoa.

2. **Separação das respostas.** O código ainda cumpre o papel de agrupar o que
   é de uma mesma pessoa, que é o que permite dizer "n participantes" em vez de
   "n formulários", e é o que faz o participante achar as próprias questões na
   lista compartilhada (ver comum.listar_questoes).

O painel agregado de resultados continua atrás de uma segunda senha (ver
comum.exigir_senha_admin). Ele não expõe mais nomes — não há nomes —, mas
expõe comentários livres de todo mundo, onde alguém pode acabar se
identificando sem querer.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path

import config
import tam
import tcle

PASTA = Path(__file__).resolve().parent
RAIZ_SESSOES = PASTA / config.PASTA_SAIDA / "sessoes"

# Prefixo só para o código ser reconhecível como "código de participante"
# quando aparecer numa planilha ou num nome de pasta.
PREFIXO = "p-"


def novo_id() -> str:
    """
    Código aleatório de participante, sem relação com quem é a pessoa.

    Usa `secrets`, não `random`: o módulo `random` é previsível a partir do
    estado do gerador, e um código de participante adivinhável permitiria
    forjar ou localizar a sessão de outra pessoa.

    Não recebe mais nome nenhum — ver o cabeçalho do módulo.
    """
    return f"{PREFIXO}{secrets.token_hex(3)}"


def iniciar(consentiu: bool = True, tipo: str = "") -> dict:
    """
    Cria a pasta da sessão (com subpastas feedback/ e tam/) e a registra.

    `consentiu` é obrigatório ser True: a sessão só existe depois do aceite do
    TCLE. A checagem fica aqui, e não só na interface, para que nenhum caminho
    de código crie uma sessão pulando o termo.

    `tipo` é o perfil declarado na entrada (estudante ou docente). Fica na
    sessão, e não no formulário do TAM, porque define QUAIS itens o
    questionário mostra — precisa estar decidido antes de o formulário ser
    desenhado. Validado aqui pelo mesmo motivo do consentimento: um tipo
    inválido escolheria a redação errada dos itens em silêncio.
    """
    if not consentiu:
        raise ValueError(
            "A sessão só pode ser criada após o aceite do TCLE."
        )
    if tipo not in tam.TIPOS_PARTICIPANTE:
        raise ValueError(
            f"Perfil inválido: {tipo!r}. Use um de {tam.TIPOS_PARTICIPANTE}."
        )

    # O código é aleatório, então em tese dois sorteios podem coincidir. A
    # chance é baixíssima, mas uma colisão silenciosa misturaria os dados de
    # duas pessoas — que é justamente o erro que a pasta por sessão existe
    # para evitar. Barato de checar, caro de descobrir depois.
    for _ in range(50):
        id_sessao = novo_id()
        pasta = RAIZ_SESSOES / id_sessao
        if not pasta.exists():
            break
    else:
        raise RuntimeError(
            "Não foi possível gerar um código de sessão livre após 50 tentativas."
        )

    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "feedback").mkdir(exist_ok=True)
    (pasta / "tam").mkdir(exist_ok=True)

    carimbo = datetime.now().isoformat(timespec="seconds")
    registro = {
        "id_sessao": id_sessao,
        "tipo": tipo,
        "iniciada_em": carimbo,
        "consentimento": tcle.registro_consentimento(carimbo),
    }
    (pasta / "sessao.json").write_text(
        json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return registro


def pasta_da_sessao(id_sessao: str) -> Path:
    return RAIZ_SESSOES / id_sessao


def listar_sessoes() -> list[dict]:
    """Todas as sessões já iniciadas — para o painel administrativo."""
    sessoes: list[dict] = []
    for arq in RAIZ_SESSOES.glob("*/sessao.json"):
        try:
            sessoes.append(json.loads(arq.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return sorted(sessoes, key=lambda s: s.get("iniciada_em", ""), reverse=True)
