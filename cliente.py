"""
Camada de comunicação com o LM Studio.

Compartilhada pelo gerador e pelo Critic: os dois precisam do mesmo tratamento
de erro de rede, detecção de truncamento, recuo quando o modelo não aceita
JSON Schema e extração defensiva do JSON.
"""

from __future__ import annotations

import json

import requests

import config


class ErroLLM(Exception):
    """
    Falha recuperável na chamada ao modelo: vale tentar de novo.

    Carrega a resposta bruta quando houver. A seção 5.3 do relatório de
    qualificação registra que, em falhas de formatação, o texto cru é preservado
    em vez de descartado — assim o raciocínio do modelo continua disponível para
    inspeção manual mesmo quando o JSON não presta.
    """

    def __init__(
        self,
        mensagem: str,
        resposta_bruta: str | None = None,
        recuperavel: bool = True,
    ):
        super().__init__(mensagem)
        self.resposta_bruta = resposta_bruta
        # Nem toda falha melhora ao repetir. O timeout é o caso claro: o
        # servidor provavelmente AINDA ESTÁ gerando a resposta anterior, e
        # uma nova tentativa só soma carga ao que já está lento. Ver fila.py.
        self.recuperavel = recuperavel


def extrair_json(bruto: str) -> dict:
    """
    Extrai o objeto JSON de uma resposta de texto.

    Rede de segurança: com response_format ativo o conteúdo já vem limpo, mas
    nem todo modelo do LM Studio respeita o esquema. Recorta do primeiro '{' até
    o último '}' em vez de fatiar por cercas de markdown, que quebram quando o
    modelo usa crase tripla dentro do JSON.
    """
    inicio = bruto.find("{")
    fim = bruto.rfind("}")
    if inicio == -1 or fim == -1 or fim <= inicio:
        raise ErroLLM("a resposta não contém um objeto JSON", bruto)
    try:
        return json.loads(bruto[inicio:fim + 1])
    except json.JSONDecodeError as e:
        raise ErroLLM(f"JSON malformado: {e}", bruto) from e


def listar_modelos(timeout: int = 6) -> list[str]:
    """
    Ids dos modelos carregados no LM Studio. Lista vazia se ele não responder.

    Use sempre estes valores como `modelo`: o LM Studio recusa qualquer outro
    identificador, e o nome que aparece na interface dele nem sempre é o id.
    """
    base = config.LM_STUDIO_URL.split("/v1/")[0]
    try:
        resposta = requests.get(f"{base}/v1/models", timeout=timeout)
        resposta.raise_for_status()
    except requests.exceptions.RequestException:
        return []
    return [m.get("id", "") for m in resposta.json().get("data", []) if m.get("id")]


def chamar(
    mensagens: list[dict],
    *,
    response_format: dict | None = None,
    modelo: str | None = None,
    temperatura: float | None = None,
    max_tokens: int | None = None,
    timeout: int | None = None,
    _usar_esquema: bool = True,
) -> tuple[dict, dict]:
    """
    Envia mensagens ao LM Studio e devolve (objeto_json, metadados_da_chamada).

    Levanta ErroLLM para falhas que valem nova tentativa e RuntimeError para
    falhas de infraestrutura (servidor fora do ar) — estas não adianta repetir.
    """
    modelo = modelo or config.MODEL_NAME
    temperatura = config.TEMPERATURE if temperatura is None else temperatura
    max_tokens = max_tokens or config.MAX_TOKENS
    timeout = timeout or config.TIMEOUT_SEGUNDOS

    payload = {
        "model":       modelo,
        "temperature": temperatura,
        "max_tokens":  max_tokens,
        "messages":    mensagens,
    }
    if response_format and _usar_esquema:
        payload["response_format"] = response_format

    try:
        resposta = requests.post(
            config.LM_STUDIO_URL, json=payload, timeout=timeout
        )
    except requests.exceptions.ConnectionError as e:
        raise RuntimeError(
            "Não foi possível conectar ao LM Studio. Verifique se o servidor "
            f"está rodando em {config.LM_STUDIO_URL}"
        ) from e
    except requests.exceptions.Timeout as e:
        # Não recuperável de propósito: desistimos da requisição, mas o
        # LM Studio continua gerando a resposta do outro lado. Repetir
        # enfileira um segundo pedido por cima do primeiro e deixa tudo mais
        # lento — foi assim que duas pessoas gerando ao mesmo tempo viraram
        # seis requisições concorrentes no log de 28/10/2026.
        raise ErroLLM(
            f"timeout: o modelo passou de {timeout}s sem responder",
            recuperavel=False,
        ) from e

    # Nome de modelo errado é erro de configuração, não falha transitória:
    # repetir não resolve, e sem esta checagem o usuário levava 3 tentativas
    # até ver um "HTTP 400" sem explicação. O LM Studio mudou o formato dos
    # identificadores (passou a exigir o prefixo do publicador), então este
    # caso é frequente o bastante para merecer mensagem própria.
    if resposta.status_code == 400 and "Invalid model identifier" in resposta.text:
        disponiveis = listar_modelos()
        lista = (
            "\n".join(f"  - {m}" for m in disponiveis)
            if disponiveis else "  (nenhum — o LM Studio não listou modelos)"
        )
        raise RuntimeError(
            f"O LM Studio não reconhece o modelo '{modelo}'.\n"
            f"Modelos carregados agora:\n{lista}\n"
            "Ajuste MODEL_NAME em config.py, ou escolha o modelo na barra "
            "lateral da interface."
        )

    # Alguns modelos do LM Studio não aceitam response_format json_schema.
    if resposta.status_code == 400 and response_format and _usar_esquema:
        return chamar(
            mensagens,
            response_format=response_format,
            modelo=modelo,
            temperatura=temperatura,
            max_tokens=max_tokens,
            timeout=timeout,
            _usar_esquema=False,
        )

    if not resposta.ok:
        raise ErroLLM(f"HTTP {resposta.status_code}: {resposta.text[:300]}")

    corpo = resposta.json()
    escolha = corpo["choices"][0]
    motivo = escolha.get("finish_reason")
    bruto = escolha["message"]["content"].strip()

    # Truncamento silencioso era o modo de falha mais confuso da versão
    # anterior: o JSON cortado no meio virava "o modelo não retornou JSON válido".
    if motivo == "length":
        raise ErroLLM(
            f"resposta truncada em max_tokens={max_tokens}; "
            "aumente o limite ou reduza o tamanho do prompt",
            bruto,
        )

    meta = {
        "modelo": modelo,
        "temperatura": temperatura,
        "finish_reason": motivo,
        "esquema_json_usado": bool(response_format) and _usar_esquema,
        "uso_tokens": corpo.get("usage", {}),
    }
    return extrair_json(bruto), meta
