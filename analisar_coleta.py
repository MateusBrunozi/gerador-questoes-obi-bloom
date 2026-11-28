"""
Análise dos dados da coleta, conforme a seção "Análise dos Dados" da metodologia.

Lê as sessões (conjuntos de `coleta.py`), as avaliações do Critic produzidas por
`rodar_critic_coleta.py`, os questionários de aceitação e a planilha de
auditoria preenchida pelo autor, e calcula as medidas previstas:

    1. descrição da amostra;
    2. qualidade das questões por nível de Bloom (sessões completas: mediana e
       IIQ; Friedman com W de Kendall);
    3. avaliação automática por nível (solucionáveis, Pass Rate, nota);
    4. aderência ao padrão OBI (Estilo OBI; comparação estrutural com o corpus;
       exemplo escolhido por regra fixa);
    5. correção do gabarito: gabarito × participante × solver (kappa de Cohen);
    6. concordância na questão-âncora (r_wg, amplitude, IIQ);
    7. humano × Critic (Spearman, ICC de concordância absoluta, Wilcoxon) e
       casos de divergência;
    8. alucinações: taxa, por categoria e por nível, e quais sinais as detectaram
       (a partir da auditoria);
    9. aceitação (escores por construto, alfa de Cronbach);
   10. comentários, para a análise temática (feita à mão);
   11. exportação do banco público com as questões aprovadas na auditoria.

Saídas:
    analise_coleta/                              planilhas, auditoria e resumo.md
    analise_coleta/tabelas_para_o_tcc.md         todas as tabelas em LaTeX, para copiar
    analise_coleta/nota_global_por_nivel.pdf     a figura, para a pasta Figuras/ do Overleaf
    analise_coleta/banco_publico/                questões aprovadas, para o GitHub

Nada é gravado dentro do projeto LaTeX, que segue a estrutura de arquivos do modelo.

A planilha analise_coleta/auditoria.csv é criada na primeira execução e, nas
seguintes, só tem as colunas automáticas atualizadas: o que o autor preencheu
nunca é apagado.

Uso:
    python analisar_coleta.py
"""

from __future__ import annotations

import csv
import json
import math
import random
import re
import statistics
import textwrap
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy import stats

import coleta
import config
import feedback
import tam

PASTA = Path(__file__).resolve().parent
SAIDA = PASTA / "analise_coleta"
ESCRITA = PASTA.parent / "Escrita"
# Nada é gravado dentro do projeto LaTeX (que segue a estrutura do modelo): as
# tabelas vão todas para um arquivo só, para copiar para o experimentos.tex, e a
# figura fica aqui também, para ser enviada à pasta Figuras/ do Overleaf.
ARQ_TABELAS = SAIDA / "tabelas_para_o_tcc.md"
FIG = SAIDA
TABELAS: dict[str, str] = {}
CRITIC = coleta.RAIZ / "avaliacoes_coleta"
CORPUS = PASTA.parent / "OBI_bloom_dedup.csv"
FEWSHOT = PASTA / "exemplos_fewshot.json"

NIVEIS = coleta.NIVEIS_ROTEIRO
TODOS_NIVEIS = ("lembrar", *NIVEIS)
ROTULO = {"lembrar": "Lembrar", "compreender": "Compreender", "aplicar": "Aplicar",
          "analisar": "Analisar", "avaliar": "Avaliar"}
CRITERIOS = feedback.CRITERIOS
ROTULO_CRIT = {"clareza": "Clareza", "correcao": "Correção", "dificuldade": "Dificuldade",
               "estilo_obi": "Estilo OBI", "criatividade": "Criatividade",
               "nota_global": "Nota global"}

# Variância de uma distribuição uniforme discreta sobre os pontos da escala
# (O'Neill, 2017): (A² − 1) / 12, na unidade da escala.
SIGMA2_EU = {**{c: (11 ** 2 - 1) / 12 * 0.01 for c in CRITERIOS}, "nota_global": (10 ** 2 - 1) / 12}

# Divergência humano × Critic, examinada caso a caso. Fixados antes dos dados.
LIMIAR_CRITIC_APROVA = 7
LIMIAR_HUMANO_REPROVA = 4
LIMIAR_CORRECAO = (0.7, 0.3)
# Sinal de alerta de correção baixa, usado na detecção de alucinações.
LIMIAR_CORRECAO_BAIXA = 0.3
# Critério considerado atendido (resposta ao problema de pesquisa): mediana dos
# participantes ≥ 0,7, início da faixa "atende bem" (feedback.FAIXAS).
LIMIAR_ATENDE = 0.7

# Categorias de alucinação registradas na auditoria (coluna "falhas").
CATEGORIAS = {
    "G": "Gabarito incorreto",
    "D": "Dados insuficientes no enunciado",
    "M": "Mais de uma alternativa correta",
    "C": "Regras contraditórias",
    "J": "Justificativa inconsistente ou com erro de raciocínio",
}
COLUNAS_AUTOR = ["auditada", "alternativa_correta", "falhas", "aprovada_banco", "observacoes"]

N_BOOTSTRAP = 2000
SEMENTE = 2026
LICENCA_BANCO = "CC BY 4.0"


# ══════════════════════════════════════════════════════════════════════
#  utilidades
# ══════════════════════════════════════════════════════════════════════

def num(x, casas: int = 2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "--"
    return f"{x:.{casas}f}".replace(".", ",")


def pct(a: int, b: int) -> str:
    return "--" if not b else num(100 * a / b, 1) + "\\%"


def mediana_iiq(v: list[float], casas: int = 2) -> str:
    if not v:
        return "--"
    q1, md, q3 = np.percentile(v, [25, 50, 75])
    return f"{num(md, casas)} [{num(q1, casas)}; {num(q3, casas)}]"


def valor_p(p) -> str:
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return "--"
    return "< 0,001" if p < 0.001 else num(p, 3)


def ler_json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def gravar(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    tmp.replace(caminho)


def gravar_csv(caminho: Path, linhas: list[dict], campos: list[str] | None = None) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if campos is None:
        campos = []
        for l in linhas:
            for k in l:
                if k not in campos:
                    campos.append(k)
    tmp = caminho.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=campos or ["vazio"], delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)
    tmp.replace(caminho)


def ler_csv(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with caminho.open(encoding="utf-8-sig", newline="") as fh:
        # O Excel pode salvar com vírgula em vez de ponto e vírgula; decide pelo cabeçalho.
        cabecalho = fh.readline()
        fh.seek(0)
        delim = "," if cabecalho.count(",") > cabecalho.count(";") else ";"
        return list(csv.DictReader(fh, delimiter=delim))


def sim(v) -> bool:
    return str(v or "").strip().lower() in ("sim", "s", "x", "1", "true")


def palavras(texto: str) -> int:
    return len(re.findall(r"\w+", str(texto or "")))


def tabela_tex(rotulo, legenda, colunas, cabecalho, linhas, nota="") -> str:
    corpo = []
    for i, l in enumerate(linhas):
        cor = "\\rowcolor[HTML]{EFEFEF}\n" if i % 2 == 0 else ""
        corpo.append(cor + " & ".join(l) + " \\\\")
    if not corpo:
        corpo = [" & ".join(["--"] * len(cabecalho)) + " \\\\"]
    fonte = "Elaborado pelo autor." + (f" {nota}" if nota else "")
    return (
        "% GERADO por agosto/analisar_coleta.py. Não edite à mão: rode o script de novo.\n"
        "\\begin{table}[htbp]\n\\centering\n"
        f"\\caption{{{legenda}}}\n\\label{{{rotulo}}}\n\\footnotesize\n"
        f"\\begin{{tabular}}{{{colunas}}}\n\\hline\n\\rowcolor[HTML]{{C0C0C0}}\n"
        + " & ".join(f"\\textbf{{{c}}}" for c in cabecalho) + " \\\\\n\\hline\n"
        + "\n".join(corpo) + "\n\\hline\n\\end{tabular}\n"
        f"\\fonte{{{fonte}}}\n\\end{{table}}\n"
    )


def guardar_tabela(nome: str, conteudo: str) -> None:
    """Guarda o LaTeX de uma tabela; tudo é gravado junto em ARQ_TABELAS no fim."""
    TABELAS[nome] = conteudo.replace(
        "% GERADO por agosto/analisar_coleta.py. Não edite à mão: rode o script de novo.\n", "")


def quebrar(texto: str, largura: int = 72) -> str:
    linhas = []
    for par in str(texto).split("\n"):
        linhas.extend(textwrap.wrap(par, largura, break_long_words=False) or [""])
    return "\n".join(linhas)


def questao_em_texto(q: dict) -> str:
    alts = q.get("alternativas", {})
    partes = [q.get("contexto", ""), "", q.get("pergunta", ""), ""]
    partes += [f"{k}) {alts[k]}" for k in sorted(alts)]
    return quebrar("\n".join(partes)).replace("\\end{Verbatim}", "\\end {Verbatim}")


# ══════════════════════════════════════════════════════════════════════
#  medidas
# ══════════════════════════════════════════════════════════════════════

def rwg(notas, sigma2):
    if len(notas) < 2:
        return None
    return 1 - statistics.variance(notas) / sigma2


def kappa_cohen(a, b):
    if not a:
        return None
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n ** 2
    return None if pe == 1 else (po - pe) / (1 - pe)


def icc_a1(x, y):
    """ICC(A,1): concordância absoluta, medida única, dois fatores (Koo e Li, 2016)."""
    m = np.column_stack([x, y]).astype(float)
    n, k = m.shape
    if n < 3:
        return None
    g = m.mean()
    msr = k * ((m.mean(axis=1) - g) ** 2).sum() / (n - 1)
    msc = n * ((m.mean(axis=0) - g) ** 2).sum() / (k - 1)
    sse = ((m - m.mean(axis=1, keepdims=True) - m.mean(axis=0, keepdims=True) + g) ** 2).sum()
    mse = sse / ((n - 1) * (k - 1))
    den = msr + (k - 1) * mse + k * (msc - mse) / n
    return None if den == 0 else (msr - mse) / den


def icc_ic95(x, y):
    if len(x) < 5:
        return None, None
    rng = random.Random(SEMENTE)
    idx = list(range(len(x)))
    vals = []
    for _ in range(N_BOOTSTRAP):
        a = [rng.choice(idx) for _ in idx]
        v = icc_a1([x[i] for i in a], [y[i] for i in a])
        if v is not None and not math.isnan(v):
            vals.append(v)
    if len(vals) < 100:
        return None, None
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def wilcoxon_r(x, y):
    d = [a - b for a, b in zip(x, y) if abs(a - b) > 1e-9]
    if len(d) < 5:
        return None, None, len(d)
    res = stats.wilcoxon(d, method="approx")
    z = getattr(res, "zstatistic", None)
    if z is None:
        z = stats.norm.isf(res.pvalue / 2)
    sinal = 1 if statistics.median(d) > 0 else -1
    return float(res.pvalue), sinal * abs(float(z)) / math.sqrt(len(d)), len(d)


# ══════════════════════════════════════════════════════════════════════
#  análise
# ══════════════════════════════════════════════════════════════════════

def main() -> None:
    random.seed(SEMENTE)
    for p in (SAIDA,):
        p.mkdir(parents=True, exist_ok=True)

    todas = coleta.carregar_sessoes()
    validas, completas, excluidas = coleta.classificar(todas)
    ancora = coleta.id_ancora()
    resumo = [f"# Análise da coleta — {datetime.now():%d/%m/%Y %H:%M}", ""]
    macros: dict[str, str] = {}

    # ── dados de base ────────────────────────────────────────────────
    # Questões geradas nas sessões válidas (uma entrada por questão distinta).
    geradas: dict[str, dict] = {}
    for s in validas:
        for d in s.questoes_geradas():
            if d["id_questao"] != ancora:
                geradas.setdefault(d["id_questao"], {**d, "id_sessao": s.id})
    # Avaliações humanas de questões próprias (sessões válidas).
    proprias: dict[str, dict] = {}
    for s in validas:
        for fb in s.feedback_proprio(ancora):
            proprias.setdefault(fb["id_questao"], fb)
            geradas.setdefault(fb["id_questao"], {"questao": fb["questao"],
                                                  "objetivos": fb["objetivos"],
                                                  "id_questao": fb["id_questao"],
                                                  "id_sessao": s.id, "validacao": {}})
    fbs_anc = [s.feedbacks[ancora] for s in validas if ancora in s.feedbacks]
    tams = [s.tam for s in validas if s.tam]
    criticas = {}
    for p in CRITIC.glob("*.json"):
        r = ler_json(p)
        if r and r.get("avaliacao", {}).get("ok"):
            criticas[r["id_questao"]] = r["avaliacao"]

    def nivel_de(idq):
        return (geradas.get(idq, {}).get("objetivos") or {}).get("nivel_bloom", "")

    # ── 1. amostra ───────────────────────────────────────────────────
    incompletas = Counter(s.motivo_incompleta.split(" (")[0] for s in validas if not s.completa)
    minutos = [t["uso"].get("minutos_de_uso") for t in tams if t["uso"].get("minutos_de_uso") is not None]
    macros.update({
        "NSessoesTotal": str(len(todas)), "NExcluidas": str(len(excluidas)),
        "NValidas": str(len(validas)), "NCompletas": str(len(completas)),
        "NIncluidas": str(len(completas)),
        "NQuestoesGeradas": str(len(geradas)), "NAvaliacoesProprias": str(len(proprias)),
        "NAvaliacoesAncora": str(len(fbs_anc)), "NTam": str(len(tams)),
        "NAvaliacoesHumanas": str(len(proprias) + len(fbs_anc)),
        "NQuestoesProprias": str(len(proprias)),
        "MinutosUso": mediana_iiq(minutos, 0) if minutos else "--",
        "DataAnalise": datetime.now().strftime("%d/%m/%Y"),
        "ColetaParcial": "1" if len(validas) < 30 else "0",
    })
    gravar_csv(SAIDA / "sessoes.csv", [
        {"id_sessao": s.id, "iniciada_em": s.iniciada_em, "valida": not s.motivo_exclusao,
         "completa": s.completa, "motivo": s.motivo_exclusao or s.motivo_incompleta,
         "questoes_geradas": len(s.questoes_geradas()), "avaliacoes": len(s.feedbacks),
         "respondeu_tam": bool(s.tam)} for s in todas])
    linhas_am = [["Sessões iniciadas", str(len(todas))],
                 ["\\quad Excluídas (sem nenhum dado ou de teste)", str(len(excluidas))],
                 ["Sessões válidas", str(len(validas))],
                 ["\\quad Completas (cinco avaliações)", str(len(completas))],
                 *[[f"\\quad Incompletas: {m}", str(k)] for m, k in incompletas.most_common()],
                 ["Questões geradas nas sessões válidas", str(len(geradas))],
                 ["Avaliações humanas de questões geradas", str(len(proprias))],
                 ["Avaliações da questão-âncora", str(len(fbs_anc))],
                 ["Questionários de aceitação respondidos", str(len(tams))],
                 ["Tempo de uso declarado, min (mediana [IIQ])", macros["MinutosUso"]]]
    guardar_tabela("tab_amostra", tabela_tex(
        "tab:amostra", "Composição da amostra", "lr", ["Item", "Valor"], linhas_am))

    def tab_contagem(rotulo, legenda, cont):
        tot = sum(cont.values())
        return tabela_tex(rotulo, legenda, "lrr", ["Categoria", "n", "\\%"],
                          [[k, str(v), pct(v, tot)] for k, v in cont.most_common()])
    guardar_tabela("tab_perfil",
           tab_contagem("tab:perfil-periodo", "Período dos participantes",
                        Counter((t["participante"].get("periodo") or "não informado") for t in tams))
           + "\n" + tab_contagem("tab:perfil-ia", "Experiência prévia com IA generativa",
                                 Counter((t["participante"].get("experiencia_ia") or "não informado") for t in tams))
           + "\n" + tab_contagem("tab:perfil-obi", "Contato prévio com a OBI",
                                 Counter((t["participante"].get("contato_obi") or "não informado") for t in tams)))

    # ── 2. qualidade por nível (sessões completas) ───────────────────
    por_nivel = {nv: {c: [] for c in (*CRITERIOS, "nota_global")} for nv in NIVEIS}
    for s in completas:
        for nv, fb in s.feedback_por_nivel(ancora).items():
            if nv in NIVEIS:
                for c in CRITERIOS:
                    por_nivel[nv][c].append(float(fb["criterios"][c]))
                por_nivel[nv]["nota_global"].append(float(fb["nota_global"]))
    n_c = len(completas)
    linhas_q = []
    for c in (*CRITERIOS, "nota_global"):
        chi2 = p = w = float("nan")
        if n_c >= 3:
            dados = [[float(s.feedback_por_nivel(ancora)[nv]["nota_global"] if c == "nota_global"
                            else s.feedback_por_nivel(ancora)[nv]["criterios"][c]) for nv in NIVEIS]
                     for s in completas]
            try:
                chi2, p = stats.friedmanchisquare(*zip(*dados))
                w = chi2 / (n_c * (len(NIVEIS) - 1))
            except ValueError:
                pass
        casas = 1 if c == "nota_global" else 2
        linhas_q.append([ROTULO_CRIT[c], *[mediana_iiq(por_nivel[nv][c], casas) for nv in NIVEIS],
                         num(chi2, 2), valor_p(p), num(w, 2)])
    guardar_tabela("tab_qualidade_nivel", tabela_tex(
        "tab:qualidade-nivel",
        "Avaliação humana por nível de Bloom nas sessões completas: mediana [IIQ] e teste de Friedman",
        "lccccccc", ["Critério", *[ROTULO[nv] for nv in NIVEIS], "$\\chi^2$", "p", "W"], linhas_q,
        f"n = {n_c} participantes, cada um com uma questão de cada nível."))

    usos = {nv: Counter() for nv in NIVEIS}
    for fb in proprias.values():
        nv = fb["objetivos"].get("nivel_bloom")
        if nv in usos:
            usos[nv][fb.get("usaria_em_prova", "")] += 1
    guardar_tabela("tab_uso_nivel", tabela_tex(
        "tab:uso-nivel", "Disposição do participante para usar a questão, por nível de Bloom",
        "l" + "c" * len(NIVEIS), ["Resposta", *[ROTULO[nv] for nv in NIVEIS]],
        [[u, *[pct(usos[nv][u], sum(usos[nv].values())) for nv in NIVEIS]] for u in feedback.USOS],
        f"Todas as avaliações das sessões válidas ({len(proprias)})."))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(6.3, 3.4))
        ax.boxplot([por_nivel[nv]["nota_global"] or [float("nan")] for nv in NIVEIS])
        ax.set_xticks(range(1, len(NIVEIS) + 1), [ROTULO[nv] for nv in NIVEIS])
        ax.set_ylabel("Nota global (1 a 10)")
        ax.set_ylim(0.5, 10.5)
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(FIG / "nota_global_por_nivel.pdf")
        plt.close(fig)
    except Exception as e:
        resumo.append(f"(figura não gerada: {e})")

    # ── 3. Critic por nível ──────────────────────────────────────────
    cobertos = [i for i in geradas if i in criticas]
    critic_pronto = bool(geradas) and len(cobertos) == len(geradas) and ancora in criticas
    macros["CriticCobertura"] = f"{len(cobertos)} de {len(geradas)}"
    macros["CriticPendente"] = "0" if critic_pronto else "1"
    linhas_c = []
    for nv in TODOS_NIVEIS:
        ids = [i for i in cobertos if nivel_de(i) == nv]
        if not ids:
            continue
        sol = sum(criticas[i]["metricas"]["solucionavel"] for i in ids)
        pr = sum(criticas[i]["metricas"]["pass_rate_ok"] for i in ids)
        linhas_c.append([ROTULO[nv], str(len(ids)), pct(sol, len(ids)), pct(pr, len(ids)),
                         mediana_iiq([criticas[i]["score"] for i in ids], 1)])
    guardar_tabela("tab_critic_nivel", tabela_tex(
        "tab:critic-nivel", "Avaliação automática das questões geradas, por nível de Bloom",
        "lcccc", ["Nível", "n", "Solucionáveis", "\\textit{Pass Rate}", "Nota global"], linhas_c,
        f"Critic com {config.N_AMOSTRAS_JUIZ} amostras por etapa."))

    # ── 4. aderência ao padrão OBI ───────────────────────────────────
    linhas_e = []
    for nv in TODOS_NIVEIS:
        h = [float(fb["criterios"]["estilo_obi"]) for fb in proprias.values()
             if fb["objetivos"].get("nivel_bloom") == nv]
        m = [float(criticas[i]["criterios"]["estilo_obi"]["nota"]) for i in cobertos if nivel_de(i) == nv]
        if h or m:
            linhas_e.append([ROTULO[nv], str(len(h)), mediana_iiq(h), str(len(m)), mediana_iiq(m)])
    guardar_tabela("tab_estilo_obi", tabela_tex(
        "tab:estilo-obi", "Critério Estilo OBI por nível de Bloom, segundo participantes e \\textit{Critic}",
        "lcccc", ["Nível", "n", "Participantes", "n", "Critic"], linhas_e,
        "Mediana [IIQ] na escala de 0 a 1."))

    corpus_por_nivel = {nv: {"palavras": [], "alts": []} for nv in TODOS_NIVEIS}
    if CORPUS.exists():
        with CORPUS.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                nv = str(r.get("nivel_bloom", "")).strip().lower()
                if nv in corpus_por_nivel:
                    corpus_por_nivel[nv]["palavras"].append(
                        palavras(r.get("contexto")) + palavras(r.get("enunciado")))
                    corpus_por_nivel[nv]["alts"].append(
                        sum(1 for l in "ABCDE" if str(r.get(f"alternativa_{l}", "")).strip()
                            not in ("", "nan")))
    linhas_s = []
    for nv in TODOS_NIVEIS:
        g = [d for d in geradas.values() if (d.get("objetivos") or {}).get("nivel_bloom") == nv]
        cp = corpus_por_nivel[nv]
        if not g and not cp["palavras"]:
            continue
        pg = [palavras(d["questao"].get("contexto")) + palavras(d["questao"].get("pergunta")) for d in g]
        ag = [len([k for k, v in d["questao"].get("alternativas", {}).items() if str(v).strip()]) for d in g]
        linhas_s.append([ROTULO[nv], str(len(cp["palavras"])), mediana_iiq(cp["palavras"], 0),
                         pct(sum(a == 5 for a in cp["alts"]), len(cp["alts"])),
                         str(len(g)), mediana_iiq(pg, 0), pct(sum(a == 5 for a in ag), len(ag))])
    guardar_tabela("tab_estrutura_obi", tabela_tex(
        "tab:estrutura-obi",
        "Comparação estrutural entre as questões reais da OBI e as questões geradas",
        "lcccccc", ["Nível", "n OBI", "Palavras OBI", "5 alternativas", "n geradas",
                    "Palavras geradas", "5 alternativas"], linhas_s,
        "Palavras: contexto mais enunciado, mediana [IIQ]. Corpus deduplicado da OBI."))

    # Exemplo para o capítulo, escolhido por regra fixada antes dos dados:
    # a questão gerada cuja nota de Estilo OBI (participante) está mais próxima
    # da mediana de todas, desempatando pela avaliação mais antiga; ao lado, o
    # primeiro exemplo few-shot do mesmo nível, que é uma questão real da OBI.
    exemplo_tex = ""
    if proprias:
        md = statistics.median(float(fb["criterios"]["estilo_obi"]) for fb in proprias.values())
        escolhida = min(proprias.values(),
                        key=lambda fb: (abs(float(fb["criterios"]["estilo_obi"]) - md),
                                        fb.get("registrado_em", "")))
        nv = escolhida["objetivos"].get("nivel_bloom")
        real = (ler_json(FEWSHOT) or {}).get(nv, [{}])[0].get("questao")
        blocos = [("Questão gerada (nível " + ROTULO.get(nv, nv) + ")",
                   questao_em_texto(escolhida["questao"]), "qua:exemplo-gerada")]
        if real:
            blocos.append(("Questão real da OBI usada como exemplo do mesmo nível",
                           questao_em_texto(real), "qua:exemplo-obi"))
        for leg, txt, rot in blocos:
            exemplo_tex += (
                "\\begin{quadro}[htbp]\n\\centering\n"
                f"\\caption{{{leg}}}\n\\label{{{rot}}}\n"
                "\\begin{Verbatim}[frame=single, fontsize=\\footnotesize]\n"
                f"{txt}\n\\end{{Verbatim}}\n"
                "\\fonte{" + ("Gerada pelo sistema." if rot.endswith("gerada")
                              else "Olimpíada Brasileira de Informática.") + "}\n\\end{quadro}\n\n")
        macros["ExemploEstiloMediana"] = num(md, 2)
    guardar_tabela("quadro_exemplo",
           "% GERADO por agosto/analisar_coleta.py. Não edite à mão: rode o script de novo.\n"
           + exemplo_tex)

    # ── 5. correção do gabarito ──────────────────────────────────────
    categorias = Counter()
    linhas_t, h_letras, s_letras = [], [], []
    for idq, fb in proprias.items():
        h = (fb.get("resolucao_humana") or {}).get("resposta") or None
        g = (fb.get("resolucao_humana") or {}).get("gabarito_informado") or fb["questao"].get("gabarito")
        sv = criticas.get(idq, {}).get("resolucao", {}).get("resposta_do_solver") if idq in criticas else None
        if h is None:
            cat = "Participante não respondeu"
        elif sv is None:
            cat = "Solver pendente"
        elif sv == "indeterminavel":
            cat = "Solver: insolúvel"
        elif h == g == sv:
            cat = "Os três concordam"
        elif h == sv != g:
            cat = "Participante e solver contra o gabarito"
        elif sv == g != h:
            cat = "Só o participante diverge"
        elif h == g != sv:
            cat = "Só o solver diverge"
        else:
            cat = "Três respostas diferentes"
        categorias[cat] += 1
        if h and sv and sv != "indeterminavel":
            h_letras.append(h)
            s_letras.append(sv)
        linhas_t.append({"id_questao": idq, "nivel": fb["objetivos"].get("nivel_bloom"),
                         "gabarito": g, "participante": h, "solver": sv, "categoria": cat})
    gravar_csv(SAIDA / "correcao_gabarito.csv", linhas_t)
    k = kappa_cohen(h_letras, s_letras)
    macros.update({"KappaParticipanteSolver": num(k, 2), "NParesKappa": str(len(h_letras))})
    tot = sum(categorias.values())
    guardar_tabela("tab_correcao_gabarito", tabela_tex(
        "tab:correcao-gabarito",
        "Comparação entre o gabarito, a resposta do participante e a do solver",
        "lrr", ["Situação", "n", "\\%"],
        [[c, str(v), pct(v, tot)] for c, v in categorias.most_common()],
        f"Kappa de Cohen entre participante e solver: {num(k, 2)} ({len(h_letras)} pares)."))
    acertos = sum((f.get("resolucao_humana") or {}).get("acertou") is True for f in fbs_anc)
    macros["AncoraAcertos"] = f"{acertos} de {len(fbs_anc)}"

    # ── 6. concordância na âncora ────────────────────────────────────
    linhas_a = []
    for c in (*CRITERIOS, "nota_global"):
        v = [float(f["nota_global"] if c == "nota_global" else f["criterios"][c]) for f in fbs_anc]
        casas = 1 if c == "nota_global" else 2
        linhas_a.append([ROTULO_CRIT[c], mediana_iiq(v, casas),
                         num((max(v) - min(v)) if v else None, casas), num(rwg(v, SIGMA2_EU[c]), 2)])
    guardar_tabela("tab_ancora", tabela_tex(
        "tab:ancora", "Notas atribuídas à questão-âncora e concordância entre os participantes",
        "lccc", ["Critério", "Mediana [IIQ]", "Amplitude", "$r_{wg}$"], linhas_a,
        f"n = {len(fbs_anc)} participantes."))

    # ── 7. humano × Critic ───────────────────────────────────────────
    pares = [(fb, criticas[idq]) for idq, fb in proprias.items() if idq in criticas]
    linhas_hc, divergencias = [], []
    for c in (*CRITERIOS, "nota_global"):
        if c == "nota_global":
            hx = [float(fb["nota_global"]) for fb, _ in pares]
            mx = [float(cr["score"]) for _, cr in pares]
        else:
            hx = [float(fb["criterios"][c]) for fb, _ in pares]
            mx = [float(cr["criterios"][c]["nota"]) for _, cr in pares]
        rho = icc = lo = hi = pw = rw = None
        if len(pares) >= 5:
            rho, _ = stats.spearmanr(hx, mx)
            icc = icc_a1(hx, mx)
            lo, hi = icc_ic95(hx, mx)
            pw, rw, _ = wilcoxon_r(mx, hx)
        casas = 1 if c == "nota_global" else 2
        linhas_hc.append([ROTULO_CRIT[c], mediana_iiq(hx, casas), mediana_iiq(mx, casas),
                          num(rho, 2), num(icc, 2),
                          f"[{num(lo, 2)}; {num(hi, 2)}]" if lo is not None else "--",
                          num(rw, 2), valor_p(pw)])
    for fb, cr in pares:
        motivo = []
        if cr["score"] >= LIMIAR_CRITIC_APROVA and fb["nota_global"] <= LIMIAR_HUMANO_REPROVA:
            motivo.append("nota global")
        if (cr["criterios"]["correcao"]["nota"] >= LIMIAR_CORRECAO[0]
                and fb["criterios"]["correcao"] <= LIMIAR_CORRECAO[1]):
            motivo.append("correção")
        if motivo:
            divergencias.append({"id_questao": fb["id_questao"], "id_sessao": fb["id_sessao"],
                                 "nivel": fb["objetivos"]["nivel_bloom"], "motivo": " e ".join(motivo),
                                 "nota_humano": fb["nota_global"], "nota_critic": cr["score"],
                                 "correcao_humano": fb["criterios"]["correcao"],
                                 "correcao_critic": cr["criterios"]["correcao"]["nota"],
                                 "comentario": fb.get("comentario", "")})
    gravar_csv(SAIDA / "divergencias.csv", divergencias)
    macros.update({"NPares": str(len(pares)), "NDivergencias": str(len(divergencias))})
    guardar_tabela("tab_humano_critic", tabela_tex(
        "tab:humano-critic", "Comparação entre a avaliação humana e a do módulo \\textit{Critic}",
        "lccccccc", ["Critério", "Humano", "Critic", "$\\rho$", "ICC", "IC 95\\%", "r", "p"], linhas_hc,
        f"{len(pares)} questões. Humano e Critic: mediana [IIQ]. $\\rho$: Spearman. ICC: concordância "
        "absoluta, medida única, com intervalo por \\textit{bootstrap}. r e p: Wilcoxon pareado; "
        "r positivo indica Critic mais generoso."))

    # ── 8. auditoria e alucinações ───────────────────────────────────
    anteriores = {r["id_questao"]: r for r in ler_csv(SAIDA / "auditoria.csv")}
    linhas_aud = []
    for idq, d in sorted(geradas.items(), key=lambda kv: (nivel_de(kv[0]), kv[0])):
        q = d["questao"]
        fb = proprias.get(idq, {})
        cr = criticas.get(idq, {})
        auto = {
            "id_questao": idq, "id_sessao": d.get("id_sessao", ""), "nivel": nivel_de(idq),
            "avaliada_por_participante": "sim" if fb else "não",
            "gabarito": q.get("gabarito", ""),
            "resposta_participante": (fb.get("resolucao_humana") or {}).get("resposta", "") if fb else "",
            "resposta_solver": cr.get("resolucao", {}).get("resposta_do_solver", ""),
            "diagnostico_solver": cr.get("metricas", {}).get("diagnostico", ""),
            "correcao_participante": fb.get("criterios", {}).get("correcao", "") if fb else "",
            "correcao_critic": cr.get("criterios", {}).get("correcao", {}).get("nota", "") if cr else "",
            "avisos_validador": " | ".join((d.get("validacao") or {}).get("avisos", [])),
            "comentario_participante": fb.get("comentario", "") if fb else "",
        }
        autor = {c: anteriores.get(idq, {}).get(c, "") for c in COLUNAS_AUTOR}
        linhas_aud.append({**auto, **autor})
    # Questões que saíram do escopo (por exemplo, de sessões de teste apagadas):
    # se o autor já tinha preenchido algo, a linha fica, marcada uma vez só;
    # se não, ela sai da planilha.
    MARCA = "[fora do escopo atual]"
    for idq, r in anteriores.items():
        if idq in geradas:
            continue
        if not any(str(r.get(c, "")).replace(MARCA, "").strip() for c in COLUNAS_AUTOR):
            continue
        obs = str(r.get("observacoes", ""))
        if MARCA not in obs:
            obs = (obs + " " + MARCA).strip()
        linhas_aud.append({**r, "observacoes": obs})
    campos_aud = list(linhas_aud[0].keys()) if linhas_aud else ["id_questao", *COLUNAS_AUTOR]
    gravar_csv(SAIDA / "auditoria.csv", linhas_aud, campos_aud)

    leia = ["# Auditoria das questões geradas", "",
            "Preencha em `auditoria.csv` (abre no Excel), uma linha por questão:", "",
            "- `auditada`: `sim` quando terminar de revisar a questão.",
            "- `alternativa_correta`: a letra que você, resolvendo, considera correta; "
            "`nenhuma` se nenhuma serve; `várias` se mais de uma serve.",
            "- `falhas`: códigos separados por vírgula, ou vazio se não há falha:", "",
            *[f"  - `{k}` {v}" for k, v in CATEGORIAS.items()], "",
            "- `aprovada_banco`: `sim` se a questão entra no banco público.",
            "- `observacoes`: livre.", "",
            "As demais colunas são preenchidas pelo script e atualizadas a cada execução; "
            "as suas nunca são apagadas.", "", "---", ""]
    for r in linhas_aud:
        d = geradas.get(r["id_questao"])
        if not d:
            continue
        q = d["questao"]
        leia += [f"## {r['id_questao']} · {ROTULO.get(r['nivel'], r['nivel'])} · sessão {r['id_sessao']}", "",
                 q.get("contexto", ""), "", f"**{q.get('pergunta', '')}**", "",
                 *[f"- {k}) {v}" for k, v in sorted(q.get("alternativas", {}).items())], "",
                 f"Gabarito do modelo: **{q.get('gabarito', '')}**", "",
                 f"Justificativa do modelo: {q.get('justificativa_tecnica', '')}", "", "---", ""]
    gravar(SAIDA / "auditoria_questoes.md", "\n".join(leia))

    auditadas = [r for r in linhas_aud if sim(r.get("auditada")) and r["id_questao"] in geradas]
    com_falha = [r for r in auditadas if str(r.get("falhas", "")).strip()]
    def codigos(r):
        return {c.strip().upper() for c in str(r.get("falhas", "")).split(",") if c.strip()}
    macros.update({"NAuditadas": str(len(auditadas)), "NComFalha": str(len(com_falha)),
                   "TaxaAlucinacao": pct(len(com_falha), len(auditadas)),
                   "AuditoriaPendente": "0" if geradas and len(auditadas) == len(geradas) else "1"})
    linhas_al = []
    for nv in TODOS_NIVEIS:
        a = [r for r in auditadas if r["nivel"] == nv]
        if not a:
            continue
        f = [r for r in a if codigos(r)]
        linhas_al.append([ROTULO[nv], str(len(a)), str(len(a) - len(f)), str(len(f)), pct(len(f), len(a))])
    linhas_al.append(["\\textbf{Total}", str(len(auditadas)), str(len(auditadas) - len(com_falha)),
                      str(len(com_falha)), pct(len(com_falha), len(auditadas))])
    guardar_tabela("tab_alucinacao_nivel", tabela_tex(
        "tab:alucinacao-nivel", "Questões sem falha e com alucinação confirmada na auditoria, por nível",
        "lcccc", ["Nível", "Auditadas", "Sem falha", "Com alucinação", "Taxa"], linhas_al))
    cont_cat = Counter(c for r in com_falha for c in codigos(r))
    guardar_tabela("tab_alucinacao_categoria", tabela_tex(
        "tab:alucinacao-categoria", "Alucinações confirmadas por categoria",
        "lcc", ["Categoria", "Questões", "\\% das auditadas"],
        [[CATEGORIAS.get(c, c), str(v), pct(v, len(auditadas))] for c, v in cont_cat.most_common()],
        "Uma questão pode ter mais de uma categoria."))

    def sinais(r):
        s = {}
        if r.get("diagnostico_solver"):
            s["Solver não confirmou o gabarito"] = r["diagnostico_solver"] != "solucionavel"
        if r.get("resposta_participante"):
            s["Participante marcou outra alternativa"] = r["resposta_participante"] != r["gabarito"]
        if str(r.get("correcao_participante", "")) not in ("",):
            s["Participante deu Correção baixa"] = float(r["correcao_participante"]) <= LIMIAR_CORRECAO_BAIXA
        if str(r.get("correcao_critic", "")) not in ("",):
            s["Critic deu Correção baixa"] = float(r["correcao_critic"]) <= LIMIAR_CORRECAO_BAIXA
        return s
    nomes_sinais = ["Solver não confirmou o gabarito", "Participante marcou outra alternativa",
                    "Participante deu Correção baixa", "Critic deu Correção baixa"]
    linhas_det = []
    for nome in nomes_sinais:
        cf = [sinais(r)[nome] for r in com_falha if nome in sinais(r)]
        sf = [sinais(r)[nome] for r in auditadas if not codigos(r) and nome in sinais(r)]
        linhas_det.append([nome, f"{sum(cf)} de {len(cf)}", pct(sum(cf), len(cf)),
                           f"{sum(sf)} de {len(sf)}", pct(sum(sf), len(sf))])
    guardar_tabela("tab_deteccao", tabela_tex(
        "tab:deteccao", "Sinais automáticos e humanos diante das alucinações confirmadas na auditoria",
        "lcccc", ["Sinal", "Nas com falha", "Detecção", "Nas sem falha", "Falso alarme"], linhas_det,
        f"Correção baixa: nota menor ou igual a {num(LIMIAR_CORRECAO_BAIXA, 1)}."))

    # ── resposta ao problema de pesquisa ─────────────────────────────
    # Regra fixada antes da análise: um critério é considerado atendido quando a
    # mediana das notas dos participantes é de pelo menos 0,7, início da faixa
    # "atende bem" da escala apresentada aos participantes e ao Critic.
    palavras_obi = [p for nv in TODOS_NIVEIS for p in corpus_por_nivel[nv]["palavras"]]
    palavras_ger = [palavras(d["questao"].get("contexto")) + palavras(d["questao"].get("pergunta"))
                    for d in geradas.values()]
    complementar = {
        "correcao": (f"Sem alucinação na auditoria: {pct(len(auditadas) - len(com_falha), len(auditadas))}"
                     if auditadas else "Auditoria pendente"),
        "estilo_obi": (f"Palavras: {mediana_iiq(palavras_ger, 0).split(' [')[0]} nas geradas, "
                       f"{mediana_iiq(palavras_obi, 0).split(' [')[0]} nas da OBI"),
        "dificuldade": "Julgada por estudantes de computação",
        "clareza": "--", "criatividade": "--",
    }
    linhas_rp = []
    for c in CRITERIOS:
        h = [float(fb["criterios"][c]) for fb in proprias.values()]
        m = [float(criticas[i]["criterios"][c]["nota"]) for i in cobertos]
        md_h = statistics.median(h) if h else None
        atende = "--" if md_h is None else ("Sim" if md_h >= LIMIAR_ATENDE else "Não")
        linhas_rp.append([ROTULO_CRIT[c], mediana_iiq(h), pct(sum(v >= LIMIAR_ATENDE for v in h), len(h)),
                          mediana_iiq(m), complementar[c], atende])
        macros[f"Atende{c.title().replace('_', '')}"] = atende
    guardar_tabela("tab_resposta_problema", tabela_tex(
        "tab:resposta-problema",
        "Síntese dos resultados para cada critério do problema de pesquisa",
        "lcccp{4.2cm}c",
        ["Critério", "Participantes", "Notas $\\geq$ 0,7", "Critic", "Evidência complementar",
         "Atendido"], linhas_rp,
        f"Participantes e Critic: mediana [IIQ] na escala de 0 a 1. Atendido: mediana dos "
        f"participantes de pelo menos {num(LIMIAR_ATENDE, 1)}, regra fixada antes da análise. "
        f"{len(proprias)} avaliações humanas e {len(cobertos)} avaliações do Critic."))

    # ── 9. aceitação ─────────────────────────────────────────────────
    linhas_tam = []
    for cod, nome in tam.CONSTRUTOS.items():
        esc = [t["construtos"][cod] for t in tams if t.get("construtos", {}).get(cod) is not None]
        linhas_tam.append([nome, str(len(tam.ITENS_POR_CONSTRUTO[cod])), mediana_iiq(esc, 2),
                           num(tam.alfa_de_cronbach(tams, cod), 2)])
    guardar_tabela("tab_tam", tabela_tex(
        "tab:tam", "Escores de aceitação por construto e consistência interna",
        "lccc", ["Construto", "Itens", "Escore (mediana [IIQ])", "$\\alpha$"], linhas_tam,
        f"n = {len(tams)}. Escala de 1 a 5; item reverso invertido antes do cálculo."))

    # ── 10. comentários ──────────────────────────────────────────────
    coment = []
    for s in validas:
        for fb in s.feedbacks.values():
            if (fb.get("comentario") or "").strip():
                coment.append({"id_sessao": s.id, "id_questao": fb["id_questao"],
                               "nivel": fb["objetivos"].get("nivel_bloom"),
                               "ancora": fb["id_questao"] == ancora,
                               "comentario": fb["comentario"].strip(), "codigos": "", "tema": ""})
        if s.tam and (s.tam.get("comentario") or "").strip():
            coment.append({"id_sessao": s.id, "id_questao": "", "nivel": "questionário", "ancora": False,
                           "comentario": s.tam["comentario"].strip(), "codigos": "", "tema": ""})
    antigos = {(r["id_sessao"], r["id_questao"], r["comentario"]): r
               for r in ler_csv(SAIDA / "comentarios_para_codificar.csv")}
    for c in coment:
        a = antigos.get((c["id_sessao"], c["id_questao"], c["comentario"]))
        if a:
            c["codigos"], c["tema"] = a.get("codigos", ""), a.get("tema", "")
    gravar_csv(SAIDA / "comentarios_para_codificar.csv", coment)
    macros["NComentarios"] = str(len(coment))

    # ── 11. banco público ────────────────────────────────────────────
    aprovadas = [r for r in auditadas if sim(r.get("aprovada_banco")) and not codigos(r)]
    banco = []
    for r in aprovadas:
        d = geradas[r["id_questao"]]
        q = d["questao"]
        banco.append({
            "id": r["id_questao"],
            "nivel_bloom": nivel_de(r["id_questao"]),
            "objetivos_educacionais": d.get("objetivos", {}),
            "contexto": q.get("contexto"), "pergunta": q.get("pergunta"),
            "alternativas": q.get("alternativas"), "gabarito": q.get("gabarito"),
            "justificativa": q.get("justificativa_tecnica"),
            "modelo": (d.get("meta") or {}).get("modelo", config.MODEL_NAME),
            "versao_prompt": (d.get("meta") or {}).get("versao_prompt", ""),
        })
    pasta_banco = SAIDA / "banco_publico"
    gravar(pasta_banco / "questoes.json", json.dumps(banco, ensure_ascii=False, indent=2))
    gravar(pasta_banco / "README.md", "\n".join([
        "# Banco de questões de treino no formato da OBI (Iniciação)", "",
        "Questões de múltipla escolha geradas pelo modelo de linguagem de código aberto "
        f"`{config.MODEL_NAME}`, executado localmente, e aprovadas na auditoria manual do "
        "autor (gabarito conferido resolvendo a questão; sem dados faltantes, sem mais de uma "
        "alternativa correta, sem regras contraditórias e sem erro na justificativa).", "",
        f"- Questões: {len(banco)}",
        f"- Gerado em: {datetime.now():%d/%m/%Y}",
        f"- Licença: {LICENCA_BANCO} (https://creativecommons.org/licenses/by/4.0/)", "",
        "As questões são inéditas: o sistema rejeita questões com contexto semelhante aos "
        "exemplos reais da OBI usados no prompt. Nenhuma questão original da OBI é distribuída "
        "aqui, e nenhum dado dos participantes da pesquisa está incluído.", "",
        "Trabalho de Conclusão de Curso, Bacharelado em Ciência da Computação, IF Goiano, "
        "Campus Iporá.", ""]))
    macros["NBanco"] = str(len(banco))

    # ── números para o texto ─────────────────────────────────────────
    guardar_tabela("numeros",
           "% GERADO por agosto/analisar_coleta.py. Não edite à mão: rode o script de novo.\n"
           + "".join(f"\\providecommand{{\\{k}}}{{}}\\renewcommand{{\\{k}}}{{{v}}}\n"
                     for k, v in sorted(macros.items())))
    resumo += [f"Sessões: {len(todas)} | válidas: {len(validas)} | completas: {len(completas)}",
               f"Questões geradas: {len(geradas)} | avaliações próprias: {len(proprias)} | "
               f"âncora: {len(fbs_anc)} | TAM: {len(tams)}",
               f"Critic: {macros['CriticCobertura']} | auditadas: {len(auditadas)} | "
               f"com alucinação: {len(com_falha)} | no banco: {len(banco)}", "",
               "Números para o texto:", *[f"  {k} = {v}" for k, v in sorted(macros.items())], "",
               "Para conferir em analise_coleta/: sessoes.csv, correcao_gabarito.csv, divergencias.csv,",
               "auditoria.csv (preencher), auditoria_questoes.md (ler), comentarios_para_codificar.csv,",
               "banco_publico/."]
    blocos = ["# Tabelas para o capítulo de resultados (experimentos.tex)", "",
              f"Geradas em {datetime.now():%d/%m/%Y %H:%M} a partir dos dados da coleta. Para "
              "atualizar o TCC, substitua no experimentos.tex cada tabela pelo bloco de mesmo "
              "nome abaixo (o rótulo \\label de cada uma é o mesmo). A figura "
              "nota_global_por_nivel.pdf, nesta mesma pasta, vai para a pasta Figuras/ do Overleaf.", ""]
    for nome, conteudo in TABELAS.items():
        if nome == "numeros":
            continue
        blocos += [f"## {nome}", "", "```latex", conteudo.strip(), "```", ""]
    gravar(ARQ_TABELAS, "\n".join(blocos))
    gravar(SAIDA / "resumo.md", "\n".join(resumo) + "\n")
    print("\n".join(resumo))


if __name__ == "__main__":
    main()
