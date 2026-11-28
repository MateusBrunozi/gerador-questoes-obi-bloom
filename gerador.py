"""
Gerador de questões OBI a partir de objetivos educacionais.

Implementa o prompt de geração de Cheng et al. (2025), Tabela 7, adaptado para
a OBI: entrada estruturada nas cinco dimensões de objetivos educacionais,
few-shot por nível de Bloom, planejamento antes da escrita (question_design_thought)
e saída JSON verificada.

Uso na linha de comando:
    python gerador.py

Uso programático:
    from objetivos import ObjetivosEducacionais, sortear_objetivos
    from gerador import gerar_questao

    obj = sortear_objetivos("analisar", conceito="Restrições simultâneas")
    res = gerar_questao(obj)
    print(res["questao"]["pergunta"])
"""

from __future__ import annotations

import json
import random
import time
from datetime import datetime
from pathlib import Path

import cliente
import config
import prompts
from cliente import ErroLLM, extrair_json
from objetivos import (
    NIVEIS_LISTA,
    NIVEL_LABELS,
    ObjetivosEducacionais,
    sortear_objetivos,
)
from validacao import Relatorio, validar

PASTA = Path(__file__).resolve().parent


# ══════════════════════════════════════════════════════════════════════
#  CARGA DOS EXEMPLOS FEW-SHOT
# ══════════════════════════════════════════════════════════════════════

def carregar_exemplos() -> dict[str, list[dict]]:
    """Carrega os exemplos few-shot, no máximo config.N_EXEMPLOS por nível."""
    dados = json.loads(
        (PASTA / "exemplos_fewshot.json").read_text(encoding="utf-8")
    )
    return {
        nivel: exemplos[: config.N_EXEMPLOS]
        for nivel, exemplos in dados.items()
    }


EXEMPLOS: dict[str, list[dict]] = carregar_exemplos()


def contextos_fewshot(nivel: str) -> list[str]:
    """Os textos de contexto dos exemplos, para detectar cópia na validação."""
    return [ex["questao"]["contexto"] for ex in EXEMPLOS.get(nivel, [])]


# ══════════════════════════════════════════════════════════════════════
#  MONTAGEM DAS MENSAGENS
# ══════════════════════════════════════════════════════════════════════

def montar_mensagens(objetivos: ObjetivosEducacionais) -> list[dict]:
    """
    Monta o histórico de chat: system → (pedido, resposta) × N → pedido real.

    Os turnos few-shot usam exatamente o mesmo formato de pedido da requisição
    real, de modo que o exemplo demonstre o mapeamento objetivos → questão.
    """
    nivel = objetivos.nivel_bloom
    mensagens: list[dict] = [
        {"role": "system", "content": prompts.montar_system_prompt(nivel)}
    ]

    for ex in EXEMPLOS.get(nivel, []):
        obj_ex = ObjetivosEducacionais(**ex["objetivos"])
        mensagens.append({
            "role": "user",
            "content": prompts.montar_pedido(obj_ex),
        })
        mensagens.append({
            "role": "assistant",
            "content": json.dumps(ex["questao"], ensure_ascii=False, indent=2),
        })

    mensagens.append({
        "role": "user",
        "content": prompts.montar_pedido(objetivos),
    })
    return mensagens


# ══════════════════════════════════════════════════════════════════════
#  CHAMADA AO MODELO
#  A mecânica HTTP mora em cliente.py, compartilhada com o Critic.
# ══════════════════════════════════════════════════════════════════════

# Mantido como alias para não quebrar quem já importava ErroGeracao daqui.
ErroGeracao = ErroLLM
_extrair_json = extrair_json


def _chamar_modelo(mensagens: list[dict]) -> tuple[dict, dict]:
    """Envia o prompt de geração ao LM Studio."""
    return cliente.chamar(mensagens, response_format=prompts.RESPONSE_FORMAT)


# ══════════════════════════════════════════════════════════════════════
#  GERAÇÃO COM VALIDAÇÃO E NOVAS TENTATIVAS
# ══════════════════════════════════════════════════════════════════════

def gerar_questao(objetivos: ObjetivosEducacionais, verboso: bool = True) -> dict:
    """
    Gera uma questão e a valida, tentando de novo enquanto houver tentativas.

    Devolve sempre um dicionário com metadados completos:
        {
          "ok": bool,
          "questao": {...} | None,
          "objetivos": {...},          # as 5 dimensões usadas
          "validacao": {"erros": [...], "avisos": [...]},
          "meta": {...},               # modelo, temperatura, versão do prompt, ...
        }
    """
    mensagens = montar_mensagens(objetivos)
    nivel = objetivos.nivel_bloom
    referencias = contextos_fewshot(nivel)

    if verboso:
        n = len(EXEMPLOS.get(nivel, []))
        print(f"   Few-shot: {n} exemplo(s) para '{NIVEL_LABELS[nivel]}'")

    tentativas: list[dict] = []
    questao: dict | None = None
    relatorio = Relatorio()
    meta_chamada: dict = {}
    inicio = time.time()

    for tentativa in range(1, config.MAX_TENTATIVAS + 1):
        if verboso and tentativa > 1:
            print(f"   Tentativa {tentativa}/{config.MAX_TENTATIVAS}...")

        try:
            candidata, meta_chamada = _chamar_modelo(mensagens)
        except ErroGeracao as e:
            registro = {"tentativa": tentativa, "falha": str(e)}
            if e.resposta_bruta:
                registro["resposta_bruta"] = e.resposta_bruta
            tentativas.append(registro)
            if verboso:
                print(f"   Falhou: {e}")
            # Timeout e afins não melhoram ao repetir: o servidor ainda está
            # ocupado com o pedido anterior, e insistir só agrava (ver
            # cliente.ErroLLM.recuperavel e fila.py).
            if not getattr(e, "recuperavel", True):
                if verboso:
                    print("   Falha não recuperável — parando aqui.")
                break
            continue

        relatorio = validar(
            candidata,
            contextos_fewshot=referencias,
            limiar_similaridade=config.LIMIAR_SIMILARIDADE,
        )
        tentativas.append({
            "tentativa": tentativa,
            "erros": relatorio.erros,
            "avisos": relatorio.avisos,
        })

        if relatorio.ok:
            questao = candidata
            break

        questao = candidata  # guarda a última, mesmo reprovada
        if verboso:
            print(f"   Reprovada na validação: {'; '.join(relatorio.erros)}")

    return {
        "ok": bool(questao) and relatorio.ok,
        "questao": questao,
        "objetivos": objetivos.para_dict(),
        "validacao": {"erros": relatorio.erros, "avisos": relatorio.avisos},
        "meta": {
            "modelo": config.MODEL_NAME,
            "temperatura": config.TEMPERATURE,
            "max_tokens": config.MAX_TOKENS,
            "versao_prompt": prompts.VERSAO_PROMPT,
            "n_exemplos_fewshot": len(EXEMPLOS.get(nivel, [])),
            "tentativas": tentativas,
            "segundos": round(time.time() - inicio, 1),
            "gerado_em": datetime.now().isoformat(timespec="seconds"),
            **meta_chamada,
        },
    }


# ══════════════════════════════════════════════════════════════════════
#  EXIBIÇÃO E PERSISTÊNCIA
# ══════════════════════════════════════════════════════════════════════

def exibir(resultado: dict) -> None:
    sep = "=" * 72
    obj = resultado["objetivos"]

    print(f"\n{sep}")
    print(f"  NÍVEL DE BLOOM: {NIVEL_LABELS[obj['nivel_bloom']]}")
    print(sep)
    print("\nOBJETIVOS EDUCACIONAIS")
    print(f"  Conceito ............ {obj['conceito']}")
    print(f"  Qualidade Central ... {obj['qualidade_central']}")
    print(f"  Habilidade Central .. {obj['habilidade_central']}")
    print(f"  Contexto ............ {obj['contexto']}")

    questao = resultado.get("questao")
    if not questao:
        print("\nNenhuma questão foi produzida.")
        print("Erros:", "; ".join(resultado["validacao"]["erros"]) or "—")
        for t in resultado["meta"]["tentativas"]:
            if "falha" in t:
                print(f"  tentativa {t['tentativa']}: {t['falha']}")
        return

    print(f"\nDESIGN DA QUESTÃO\n{questao.get('question_design_thought', '')}")
    print(f"\nCONTEXTO\n{questao.get('contexto', '')}")
    print(f"\nPERGUNTA\n{questao.get('pergunta', '')}")
    print("\nALTERNATIVAS")
    for letra, texto in questao.get("alternativas", {}).items():
        print(f"  {letra}) {texto}")
    print(f"\nGABARITO: {questao.get('gabarito', '')}")
    print(f"\nJUSTIFICATIVA\n{questao.get('justificativa_tecnica', '')}")

    val = resultado["validacao"]
    if val["erros"] or val["avisos"]:
        print("\nVALIDAÇÃO")
        for e in val["erros"]:
            print(f"  [ERRO]  {e}")
        for a in val["avisos"]:
            print(f"  [AVISO] {a}")
    else:
        print("\nVALIDAÇÃO: sem problemas.")
    print(f"\n{sep}\n")


def salvar(resultado: dict, pasta: str | Path = None) -> Path:
    """Salva a questão com todos os metadados de reprodutibilidade."""
    destino = Path(pasta) if pasta else PASTA / config.PASTA_SAIDA
    destino.mkdir(parents=True, exist_ok=True)

    nivel = resultado["objetivos"]["nivel_bloom"]
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    caminho = destino / f"questao_{nivel}_{carimbo}.json"
    caminho.write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return caminho


# ══════════════════════════════════════════════════════════════════════
#  MENU
# ══════════════════════════════════════════════════════════════════════

def _escolher_nivel() -> str | None:
    largura = 54
    borda = "+" + "-" * largura + "+"
    print(f"\n{borda}")
    print("|" + " GERADOR OBI — objetivos + Taxonomia de Bloom ".center(largura) + "|")
    print(borda)
    for i, nivel in enumerate(NIVEIS_LISTA, 1):
        n = len(EXEMPLOS.get(nivel, []))
        rotulo = f"{i}. {NIVEL_LABELS[nivel]} ({n} ex.)"
        print("|  " + rotulo.ljust(largura - 2) + "|")
    print("|  " + "0. Sair".ljust(largura - 2) + "|")
    print(borda)

    while True:
        escolha = input("Escolha o nível de Bloom (0-5): ").strip()
        if escolha == "0":
            return None
        if escolha in {str(i) for i in range(1, len(NIVEIS_LISTA) + 1)}:
            return NIVEIS_LISTA[int(escolha) - 1]
        print("Opção inválida.")


def _perguntar(rotulo: str, padrao: str) -> str:
    """Pergunta uma dimensão; Enter aceita o valor sorteado."""
    resposta = input(f"  {rotulo}\n    [{padrao}]\n    > ").strip()
    return resposta or padrao


def main() -> None:
    print("\nGerador de Questões OBI — versão agosto")
    print(f"Modelo: {config.MODEL_NAME} | temperatura: {config.TEMPERATURE} "
          f"| prompt: {prompts.VERSAO_PROMPT}")

    while True:
        nivel = _escolher_nivel()
        if nivel is None:
            print("\nAté logo.\n")
            return

        semente_txt = input(
            "Seed para o sorteio (Enter para aleatório): "
        ).strip()
        rng = random.Random(int(semente_txt)) if semente_txt.isdigit() else random.Random()

        sugestao = sortear_objetivos(nivel, rng=rng)
        print("\nObjetivos educacionais sorteados. "
              "Pressione Enter para aceitar ou digite outro valor:\n")
        objetivos = ObjetivosEducacionais(
            conceito=_perguntar("Conceito:", sugestao.conceito),
            qualidade_central=_perguntar("Qualidade Central:", sugestao.qualidade_central),
            habilidade_central=_perguntar("Habilidade Central:", sugestao.habilidade_central),
            nivel_bloom=nivel,
            contexto=_perguntar("Contexto:", sugestao.contexto),
        )

        print("\nGerando...\n")
        try:
            resultado = gerar_questao(objetivos)
        except RuntimeError as e:
            print(f"\n{e}\n")
            continue

        if semente_txt.isdigit():
            resultado["meta"]["seed"] = int(semente_txt)

        exibir(resultado)

        if input("Salvar em JSON? (s/N): ").strip().lower() == "s":
            print(f"Salvo em: {salvar(resultado)}")

        if input("Gerar outra? (S/n): ").strip().lower() == "n":
            print("\nAté logo.\n")
            return


if __name__ == "__main__":
    main()
