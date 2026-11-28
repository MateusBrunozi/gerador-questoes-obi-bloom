"""
Roda o módulo Critic em lote sobre as questões da coleta.

A metodologia prevê que o Critic NÃO rode durante a coleta: encerrada a coleta,
ele é aplicado de uma vez a todas as questões geradas nas sessões válidas e à
questão-âncora, nas mesmas condições para todas (versão do prompt e número de
amostras de config.py). A avaliação automática não depende da humana, então
entram também as questões que nenhum participante chegou a avaliar.

Cada questão leva 10 chamadas ao modelo (5 do solver e 5 do julgamento), então
a bateria inteira leva horas. Por isso o script é RETOMÁVEL: cada resultado é
gravado assim que fica pronto, em questoes_geradas/avaliacoes_coleta/<id>.json,
e uma nova execução pula o que já existe. Pode interromper com Ctrl+C a
qualquer momento. Não rode com participantes usando o site: os dois disputariam
o mesmo modelo no LM Studio.

Uso:
    python rodar_critic_coleta.py --listar        # só mostra o que seria avaliado
    python rodar_critic_coleta.py                 # roda (ou continua) a bateria
    python rodar_critic_coleta.py --limite 3      # avalia no máximo 3 agora
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime

import coleta
import config
import critic

DESTINO = coleta.RAIZ / "avaliacoes_coleta"


def questoes_a_avaliar() -> list[dict]:
    """Uma entrada por questão distinta, com a questão e os objetivos embutidos."""
    validas, _, _ = coleta.classificar(coleta.carregar_sessoes())
    ancora = coleta.id_ancora()
    alvo: dict[str, dict] = {}

    q, obj = coleta.questao_ancora()
    alvo[ancora] = {"id_questao": ancora, "questao": q, "objetivos": obj,
                    "origem": "ancora", "id_sessao": ""}

    for s in validas:
        for d in s.questoes_geradas():
            if d["id_questao"] == ancora or not d.get("objetivos"):
                continue
            alvo.setdefault(d["id_questao"], {
                "id_questao": d["id_questao"], "questao": d["questao"],
                "objetivos": d["objetivos"], "origem": "participante", "id_sessao": s.id,
            })
        # questões avaliadas cujo arquivo não esteja na pasta da sessão
        for fb in s.feedback_proprio(ancora):
            alvo.setdefault(fb["id_questao"], {
                "id_questao": fb["id_questao"], "questao": fb["questao"],
                "objetivos": fb["objetivos"], "origem": "participante", "id_sessao": s.id,
            })
    return list(alvo.values())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--listar", action="store_true", help="só lista, não avalia")
    ap.add_argument("--limite", type=int, default=None, help="máximo de questões nesta execução")
    args = ap.parse_args()

    DESTINO.mkdir(parents=True, exist_ok=True)
    todas = questoes_a_avaliar()
    feitas = {p.stem for p in DESTINO.glob("*.json")}
    pendentes = [q for q in todas if q["id_questao"] not in feitas]

    print(f"Questões no escopo: {len(todas)} | já avaliadas: {len(todas) - len(pendentes)}"
          f" | pendentes: {len(pendentes)}")
    print(f"Amostras por etapa: {config.N_AMOSTRAS_JUIZ} | versão do prompt: "
          f"{critic.VERSAO_PROMPT_CRITIC}")
    if args.listar:
        for q in pendentes:
            print(f"  {q['id_questao']}  {q['origem']:<12} {q['objetivos'].get('nivel_bloom', ''):<12}"
                  f"  {q['id_sessao']}")
        return

    if args.limite is not None:
        pendentes = pendentes[: args.limite]

    for i, q in enumerate(pendentes, 1):
        inicio = time.time()
        print(f"\n[{i}/{len(pendentes)}] {q['id_questao']} ({q['origem']}, "
              f"{q['objetivos'].get('nivel_bloom', '')})", flush=True)
        av = critic.avaliar(q["questao"], q["objetivos"])
        if not av.get("ok"):
            print(f"   falhou: {av.get('erro')} (será tentada de novo na próxima execução)")
            continue
        registro = {
            "id_questao": q["id_questao"],
            "origem": q["origem"],
            "id_sessao": q["id_sessao"],
            "avaliado_em": datetime.now().isoformat(timespec="seconds"),
            "avaliacao": av,
        }
        caminho = DESTINO / f"{q['id_questao']}.json"
        tmp = caminho.with_suffix(".tmp")
        tmp.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(caminho)
        print(f"   ok em {time.time() - inicio:.0f}s · nota {av.get('score')} · "
              f"{av['metricas']['diagnostico']}")


if __name__ == "__main__":
    main()
