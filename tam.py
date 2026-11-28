"""
Aceitação da ferramenta — Technology Acceptance Model (TAM).

Instrumento de aceitação adaptado de Davis (1989), com o bloco de Confiança
inspirado nos antecedentes de Qualidade e Demonstrabilidade do Resultado do
TAM2 (Venkatesh & Davis, 2000).

Responde a uma pergunta que o resto do pipeline não responde. O Critic e o
feedback humano avaliam a QUESTÃO gerada; o TAM avalia a FERRAMENTA. Um gerador
pode produzir questões boas e ainda assim não ser adotado por ninguém.

Diferença de unidade de análise, e é ela que define o desenho:

    feedback.py -> uma resposta por QUESTÃO  (várias por pessoa)
    tam.py      -> uma resposta por PESSOA   (uma só, após usar o sistema)

RESSALVA METODOLÓGICA, para constar no texto do TCC: o TAM é normalmente
validado por modelagem de equações estruturais, testando os caminhos causais
entre os construtos. Isso exige amostra muito maior do que um TCC costuma
reunir. Aqui o instrumento é usado de forma DESCRITIVA — médias, desvios e
consistência interna por construto — e não como teste do modelo causal. O
painel avisa quando o N é pequeno demais até para o alfa de Cronbach.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import statistics
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import config

PASTA = Path(__file__).resolve().parent

# ── Ancoragem parcial ────────────────────────────────────────────────
# True  (v3): um item de CADA construto tem redação idêntica nos dois
#             perfis — são os itens-âncora.
# False (v2): todos os itens adaptáveis usam a redação do perfil, sem
#             âncora nos construtos UP, AT e IU.
#
# POR QUE AS ÂNCORAS. Reescrever o enunciado entre grupos ameaça a
# invariância de medida: uma diferença de média entre estudantes e docentes
# passa a poder ser efeito do que foi PERGUNTADO, e não do que as pessoas
# acham. A prática usual é invariância parcial, com itens de redação
# idêntica servindo de âncora. Sem elas, UP, AT e IU não tinham nenhum item
# comum — justamente os construtos em que se quer comparar os dois grupos.
#
# Ressalva que vale no texto do TCC: com N de TCC o TAM é usado de forma
# descritiva (ver o cabeçalho do módulo), então não há como TESTAR
# invariância por análise fatorial multigrupo. As âncoras valem como
# argumento de desenho e como limitação declarada, não como teste.
#
# Referência da prática de reescrever itens mantendo-os o mais próximo
# possível do original: Mayer & Girwidz (2019), Frontiers in Education,
# 4:73, doi:10.3389/feduc.2019.00073 — que também separa a utilidade
# percebida PARA O ALUNO da utilidade percebida PARA SI.
#
# Trocar para False restaura exatamente o instrumento anterior, inclusive a
# string de versão: nenhuma resposta fica declarando um enunciado que não foi
# o exibido.
ANCORAGEM_PARCIAL = True

VERSAO_INSTRUMENTO = "tam-v3-ancorado" if ANCORAGEM_PARCIAL else "tam-v2-perfil"

# ── Escala Likert de 5 pontos ────────────────────────────────────────
ESCALA = (1, 2, 3, 4, 5)

ROTULOS_ESCALA = {
    1: "1 · Discordo totalmente",
    2: "2 · Discordo",
    3: "3 · Neutro",
    4: "4 · Concordo",
    5: "5 · Concordo totalmente",
}

NEUTRO = 3


@dataclass(frozen=True)
class Item:
    codigo: str
    construto: str
    # Redação para docentes (a original do instrumento).
    texto: str
    # Redação paralela para estudantes. Vazio = o item serve aos dois sem
    # mudança (os de Facilidade de Uso, por exemplo, falam só da interface).
    #
    # As duas redações medem o MESMO construto, com o mesmo código e o mesmo
    # número de itens — é isso que mantém os escores comparáveis entre os dois
    # grupos. Um estudante não tem como responder "minha produtividade na
    # preparação de avaliações"; obrigá-lo a marcar algo ali produziria um
    # número sem significado, pior do que não perguntar.
    texto_estudante: str = ""
    # Redação neutra, usada pelos DOIS perfis quando ANCORAGEM_PARCIAL está
    # ligada. É o item-âncora do construto: o ponto de comparação cujo
    # enunciado não muda entre os grupos. As redações por perfil continuam
    # guardadas acima, para o instrumento anterior poder ser restaurado.
    texto_ancora: str = ""
    # Item reverso: concordar indica MENOS do construto. Precisa ser invertido
    # antes de entrar na média, senão o escore do construto não significa nada.
    reverso: bool = False

    @property
    def ancora(self) -> bool:
        """Este item serve de âncora na configuração atual?"""
        return bool(ANCORAGEM_PARCIAL and self.texto_ancora)

    def texto_para(self, tipo: str) -> str:
        """A redação adequada ao papel do respondente."""
        if self.ancora:
            return self.texto_ancora
        if tipo == "Estudante" and self.texto_estudante:
            return self.texto_estudante
        return self.texto


CONSTRUTOS = {
    "UP":   "Utilidade Percebida",
    "FUP":  "Facilidade de Uso Percebida",
    "AT":   "Atitude",
    "IU":   "Intenção de Uso",
    "CONF": "Confiança no resultado",
}

DESCRICOES_CONSTRUTOS = {
    "UP":   "O quanto a pessoa acredita que a ferramenta melhora seu desempenho.",
    "FUP":  "O quanto a pessoa acredita que usar a ferramenta exige pouco esforço.",
    "AT":   "A avaliação afetiva sobre usar a ferramenta.",
    "IU":   "A intenção declarada de usar a ferramenta se ela estiver disponível.",
    "CONF": "O quanto a pessoa confia na saída sem revisão — extensão inspirada no TAM2.",
}

ITENS: tuple[Item, ...] = (
    # ── Utilidade Percebida ──
    # ÂNCORA de UP — redação neutra, igual para os dois perfis.
    Item("UP1", "UP",
         "Usar o gerador me permitiria elaborar questões mais rapidamente.",
         "Usar o gerador me permitiria obter questões para praticar mais rapidamente.",
         texto_ancora="Usar o gerador me pouparia tempo."),
    Item("UP2", "UP",
         "Usar o gerador aumentaria minha produtividade na preparação de avaliações.",
         "Usar o gerador tornaria meus estudos de lógica de programação mais produtivos."),
    Item("UP3", "UP",
         "O gerador seria útil no meu trabalho de preparar questões de computação.",
         "O gerador seria útil nos meus estudos de computação."),
    Item("UP4", "UP",
         "Com o gerador, eu conseguiria montar um banco de questões maior do que conseguiria sozinho(a).",
         "Com o gerador, eu teria mais questões para praticar do que conseguiria reunir sozinho(a)."),
    # ── Facilidade de Uso Percebida ──
    # Sem redação separada: falam da interface, não do que a pessoa faz com ela.
    Item("FUP1", "FUP", "Aprender a usar o gerador foi fácil para mim."),
    Item("FUP2", "FUP", "Consegui fazer o gerador produzir o tipo de questão que eu queria."),
    Item("FUP3", "FUP", "A interface é clara e compreensível."),
    Item("FUP4", "FUP", "No geral, considero o gerador fácil de usar."),
    # ── Atitude ──
    Item("AT1", "AT",
         "Usar o gerador para preparar questões é uma boa ideia.",
         "Usar o gerador para conseguir questões de prática é uma boa ideia."),
    # ÂNCORA de AT.
    Item("AT2", "AT",
         "Gosto da ideia de usar esse tipo de ferramenta no meu trabalho.",
         "Gosto da ideia de usar esse tipo de ferramenta nos meus estudos.",
         texto_ancora="Gosto da ideia de usar esse tipo de ferramenta."),
    # ── Intenção de Uso ──
    # ÂNCORA de IU.
    Item("IU1", "IU",
         "Pretendo usar o gerador para preparar questões, se ele estiver disponível.",
         "Pretendo usar o gerador para praticar, se ele estiver disponível.",
         texto_ancora="Pretendo usar o gerador, se ele estiver disponível."),
    Item("IU2", "IU",
         "Recomendaria o gerador a outros professores de computação.",
         "Recomendaria o gerador a outros estudantes de computação."),
    Item("IU3", "IU",
         "Usaria o gerador para montar simulados de treinamento para a OBI.",
         "Usaria o gerador para treinar para a OBI ou para provas de lógica de programação."),
    # ── Confiança no resultado ──
    Item("CONF1", "CONF", "Confio que as questões geradas estão corretas."),
    Item("CONF2", "CONF",
         "Eu revisaria toda questão antes de usar com alunos.",
         "Eu conferiria o gabarito de toda questão antes de confiar nele.",
         reverso=True),
    Item("CONF3", "CONF", "A ferramenta deixa claro quando uma questão tem algum problema."),
)

ITENS_POR_CONSTRUTO: dict[str, tuple[Item, ...]] = {
    c: tuple(i for i in ITENS if i.construto == c) for c in CONSTRUTOS
}

CODIGOS = tuple(i.codigo for i in ITENS)


def ancoras_por_construto() -> dict[str, tuple[str, ...]]:
    """
    Quais itens de cada construto têm redação idêntica nos dois perfis.

    Um construto sem âncora nenhuma não permite separar "os grupos pensam
    diferente" de "os grupos leram enunciados diferentes". Serve para o
    teste automatizado e para reportar a cobertura no texto do TCC.
    """
    return {
        c: tuple(
            i.codigo for i in itens
            if i.ancora or not i.texto_estudante  # âncora explícita ou item já comum
        )
        for c, itens in ITENS_POR_CONSTRUTO.items()
    }

# ── Perfil do participante ───────────────────────────────────────────
# O perfil tem dois ramos. O que descreve um estudante (curso, período) não
# descreve um docente (titulação, tempo de docência), e pedir tudo a todo
# mundo produz campos em branco que depois não dá para distinguir de "não
# quis responder". Separar já na coleta é o que permite comparar os dois
# grupos na análise — que é o motivo de o tipo ser perguntado primeiro.
TIPOS_PARTICIPANTE = ("Estudante", "Professor(a)")

# Campos específicos de cada ramo. Os demais (identificação, idade,
# experiência com IA, contato com a OBI) são comuns aos dois.
CAMPOS_POR_TIPO = {
    "Estudante": ("curso", "periodo"),
    "Professor(a)": ("titulacao", "tempo_docencia"),
}

PERIODOS = tuple(f"{n}º período" for n in range(1, 11)) + ("Outro",)

TITULACOES = ("Graduação", "Especialização", "Mestrado", "Doutorado", "Outro")

TEMPO_DOCENCIA = (
    "Não leciono",
    "Menos de 2 anos",
    "2 a 5 anos",
    "6 a 10 anos",
    "Mais de 10 anos",
)

EXPERIENCIA_IA = (
    "Nunca usei IA generativa",
    "Usei poucas vezes",
    "Uso ocasionalmente",
    "Uso com frequência",
)

CONTATO_OBI = (
    "Nunca tive contato com a OBI",
    "Conheço, mas nunca participei",
    "Já preparei alunos para a OBI",
    "Já participei da organização",
)


def descrever_participante(p: dict) -> str:
    """
    Linha curta de perfil, montada conforme o ramo do respondente.

    Registros anteriores à separação estudante/docente não têm a chave
    `tipo`; eles caem no ramo do professor, que é exatamente o conjunto de
    campos que traziam.
    """
    tipo = p.get("tipo") or "Professor(a)"
    partes = [tipo]
    if p.get("idade"):
        partes.append(f"{p['idade']} anos")
    partes += [
        str(p.get(campo)) for campo in CAMPOS_POR_TIPO.get(tipo, ()) if p.get(campo)
    ]
    return " · ".join(partes)


def _slug(texto: str, tamanho: int = 20) -> str:
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^\w]+", "-", texto.lower()).strip("-")
    return texto[:tamanho] or "anonimo"


def pontuar_item(item: Item, resposta: int) -> int:
    """Aplica a inversão quando o item é reverso. Numa escala de 5: 1↔5, 2↔4."""
    valor = int(resposta)
    return (len(ESCALA) + 1 - valor) if item.reverso else valor


def escores_por_construto(respostas: dict[str, int]) -> dict[str, float]:
    """Média dos itens de cada construto, já com os reversos invertidos."""
    escores: dict[str, float] = {}
    for construto, itens in ITENS_POR_CONSTRUTO.items():
        valores = [
            pontuar_item(i, respostas[i.codigo])
            for i in itens
            if i.codigo in respostas
        ]
        if valores:
            escores[construto] = round(statistics.mean(valores), 2)
    return escores


def pasta_tam(base: Path | None = None) -> Path:
    """`base` é a pasta da sessão (sessao.pasta_da_sessao(...)); ver feedback.py."""
    destino = Path(base) / "tam" if base else PASTA / config.PASTA_SAIDA / "tam"
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def montar_registro(
    participante: dict,
    respostas: dict[str, int],
    uso: dict,
    comentario: str,
    id_sessao: str = "",
) -> dict:
    """Monta o registro de uma resposta ao instrumento."""
    carimbo = datetime.now().isoformat(timespec="seconds")
    # A semente já incluía a identificação do respondente. Sem ela, sobrariam
    # só o código da sessão e o carimbo — e o carimbo tem resolução de segundo,
    # então dois registros do mesmo segundo receberiam o mesmo id. O sufixo
    # aleatório torna o id único sem voltar a depender de dado pessoal.
    semente = f"{id_sessao}{carimbo}{secrets.token_hex(4)}"
    return {
        "id_resposta": hashlib.sha1(semente.encode("utf-8")).hexdigest()[:12],
        "id_sessao": id_sessao,
        "participante": participante,
        "uso": uso,
        # As respostas cruas, como a pessoa marcou. A inversão do item reverso
        # só acontece no cálculo do construto — quem for reanalisar os dados
        # precisa ver o que foi realmente marcado.
        "respostas": {c: int(respostas[c]) for c in CODIGOS if c in respostas},
        "construtos": escores_por_construto(respostas),
        "comentario": comentario.strip(),
        "registrado_em": carimbo,
        "versao_instrumento": VERSAO_INSTRUMENTO,
        "itens_reversos": [i.codigo for i in ITENS if i.reverso],
    }


def salvar(registro: dict, base: Path | None = None) -> Path:
    # O nome do arquivo já foi derivado da identificação do respondente. Não é
    # mais: um nome de arquivo é um lugar onde um dado pessoal vaza sem que
    # ninguém perceba — aparece em backup, em listagem de pasta, em captura de
    # tela. Agora usa o código anônimo da sessão.
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    codigo = _slug(registro.get("id_sessao") or "sem-sessao")
    caminho = pasta_tam(base) / f"tam_{codigo}_{carimbo}.json"
    caminho.write_text(
        json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return caminho


def carregar_todos() -> list[dict]:
    """Agrega as pastas de sessão de cada participante + a pasta legada."""
    registros: list[dict] = []
    raiz = PASTA / config.PASTA_SAIDA
    padroes = (raiz / "sessoes").glob("*/tam/tam_*.json")
    legado = (raiz / "tam").glob("tam_*.json")
    for arq in list(padroes) + list(legado):
        try:
            registros.append(json.loads(arq.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return sorted(registros, key=lambda r: r.get("registrado_em", ""), reverse=True)


# ══════════════════════════════════════════════════════════════════════
#  ANÁLISE
# ══════════════════════════════════════════════════════════════════════

def alfa_de_cronbach(registros: list[dict], construto: str) -> float | None:
    """
    Consistência interna dos itens de um construto.

        α = (k / (k-1)) · (1 − Σσ²ᵢ / σ²_total)

    Devolve None quando não há dados suficientes: são necessários ao menos
    2 itens, 2 respondentes e variância total diferente de zero (se todo mundo
    respondeu igual, não há variância para decompor).
    """
    itens = ITENS_POR_CONSTRUTO.get(construto, ())
    k = len(itens)
    if k < 2 or len(registros) < 2:
        return None

    # Uma coluna por item, já com os reversos invertidos.
    colunas: list[list[float]] = []
    totais: list[float] = []
    for reg in registros:
        respostas = reg.get("respostas", {})
        if not all(i.codigo in respostas for i in itens):
            return None  # registro incompleto invalida o cálculo
    for item in itens:
        colunas.append([
            pontuar_item(item, reg["respostas"][item.codigo]) for reg in registros
        ])
    for idx in range(len(registros)):
        totais.append(sum(coluna[idx] for coluna in colunas))

    try:
        var_total = statistics.variance(totais)
        soma_var_itens = sum(statistics.variance(coluna) for coluna in colunas)
    except statistics.StatisticsError:
        return None

    if var_total == 0:
        return None
    return round((k / (k - 1)) * (1 - soma_var_itens / var_total), 3)


def interpretar_alfa(alfa: float | None) -> str:
    if alfa is None:
        return "não calculável"
    if alfa >= 0.9:
        return "excelente"
    if alfa >= 0.8:
        return "boa"
    if alfa >= 0.7:
        return "aceitável"
    if alfa >= 0.6:
        return "questionável"
    return "insuficiente"


def resumo(registros: list[dict]) -> dict:
    """Agregados descritivos, prontos para o capítulo de resultados."""
    if not registros:
        return {"n": 0}

    por_construto: dict[str, dict] = {}
    for construto in CONSTRUTOS:
        valores = [
            r["construtos"][construto]
            for r in registros
            if construto in r.get("construtos", {})
        ]
        if not valores:
            continue
        por_construto[construto] = {
            "media": round(statistics.mean(valores), 2),
            "mediana": round(statistics.median(valores), 2),
            "desvio": round(statistics.stdev(valores), 2) if len(valores) > 1 else 0.0,
            "minimo": min(valores),
            "maximo": max(valores),
            "alfa": alfa_de_cronbach(registros, construto),
            "n_itens": len(ITENS_POR_CONSTRUTO[construto]),
        }

    por_item: dict[str, dict] = {}
    for item in ITENS:
        brutos = [
            r["respostas"][item.codigo]
            for r in registros
            if item.codigo in r.get("respostas", {})
        ]
        if not brutos:
            continue
        por_item[item.codigo] = {
            "texto": item.texto,
            "construto": item.construto,
            "reverso": item.reverso,
            "media_bruta": round(statistics.mean(brutos), 2),
            "distribuicao": {v: brutos.count(v) for v in ESCALA},
        }

    # Separar estudantes de docentes é o motivo de o tipo ser perguntado.
    # Aqui só descritivo: com amostras pequenas, comparar as médias dos dois
    # grupos por teste de hipótese não se sustenta.
    por_tipo: dict[str, dict] = {}
    for reg in registros:
        tipo = reg.get("participante", {}).get("tipo") or "(não informado)"
        por_tipo.setdefault(tipo, {"n": 0, "construtos": {}})
        por_tipo[tipo]["n"] += 1
    for tipo, dados in por_tipo.items():
        do_tipo = [
            r for r in registros
            if (r.get("participante", {}).get("tipo") or "(não informado)") == tipo
        ]
        for construto in CONSTRUTOS:
            valores = [
                r["construtos"][construto]
                for r in do_tipo
                if construto in r.get("construtos", {})
            ]
            if valores:
                dados["construtos"][construto] = round(statistics.mean(valores), 2)

    return {
        "n": len(registros),
        "por_construto": por_construto,
        "por_item": por_item,
        "por_tipo": por_tipo,
        # Abaixo disso não há sentido em falar de consistência interna, e muito
        # menos em modelagem de equações estruturais.
        "amostra_suficiente_para_alfa": len(registros) >= 10,
    }


def exportar_csv(registros: list[dict]) -> str:
    """
    Uma linha por respondente, uma coluna por item — o formato que SPSS, R ou
    pandas esperam. Traz as respostas cruas E os escores por construto.
    """
    # `tipo` vem logo no começo: é a variável de agrupamento da análise, e as
    # colunas de cada ramo ficam vazias para quem é do outro ramo — o formato
    # que SPSS e R esperam para comparar dois grupos.
    colunas = [
        "id_resposta", "id_sessao", "registrado_em", "tipo", "idade",
        "curso", "periodo", "titulacao", "tempo_docencia",
        "experiencia_ia", "contato_obi", "minutos_de_uso",
        *CODIGOS,
        *[f"escore_{c}" for c in CONSTRUTOS],
        "comentario",
    ]
    linhas = [";".join(colunas)]
    for r in registros:
        p, u = r.get("participante", {}), r.get("uso", {})
        valores = [
            r.get("id_resposta", ""),
            r.get("id_sessao", ""),
            r.get("registrado_em", ""),
            p.get("tipo", ""),
            str(p.get("idade") or ""),
            p.get("curso", ""),
            p.get("periodo", ""),
            p.get("titulacao", ""),
            p.get("tempo_docencia", ""),
            p.get("experiencia_ia", ""),
            p.get("contato_obi", ""),
            str(u.get("minutos_de_uso", "")),
            *[str(r.get("respostas", {}).get(c, "")) for c in CODIGOS],
            *[str(r.get("construtos", {}).get(c, "")) for c in CONSTRUTOS],
            (r.get("comentario", "") or "").replace(";", ",").replace("\n", " "),
        ]
        linhas.append(";".join(f'"{v}"' for v in valores))
    return "\n".join(linhas)
