"""
Teste de fumaça — roda sem o LM Studio ligado.

Verifica o que não depende do modelo: montagem dos prompts, integridade dos
exemplos few-shot, o validador e a extração de JSON. Rode isto antes de
qualquer bateria de geração:

    python teste_offline.py
"""

from __future__ import annotations

import json
import sys

import config
import gerador
import prompts
from objetivos import (
    NIVEIS_LISTA,
    NIVEL_LABELS,
    ObjetivosEducacionais,
    sortear_objetivos,
)
from validacao import validar

falhas: list[str] = []


def checar(condicao: bool, descricao: str) -> None:
    print(f"  {'ok  ' if condicao else 'FALHA'}  {descricao}")
    if not condicao:
        falhas.append(descricao)


print("\n[1] Exemplos few-shot")
for nivel in NIVEIS_LISTA:
    exemplos = gerador.EXEMPLOS.get(nivel, [])
    checar(len(exemplos) > 0, f"{NIVEL_LABELS[nivel]}: {len(exemplos)} exemplo(s)")
    for i, ex in enumerate(exemplos):
        # os objetivos de cada exemplo precisam ser válidos e do nível certo
        try:
            obj = ObjetivosEducacionais(**ex["objetivos"])
            ok_nivel = obj.nivel_bloom == nivel
        except (TypeError, ValueError) as e:
            ok_nivel = False
            print(f"        erro nos objetivos de {nivel}[{i}]: {e}")
        checar(ok_nivel, f"  {nivel}[{i}] objetivos completos e no nível correto")

        # cada exemplo deve passar no próprio validador
        rel = validar(ex["questao"])
        checar(rel.ok, f"  {nivel}[{i}] passa na validação")
        if not rel.ok:
            print("        " + "; ".join(rel.erros))

print("\n[2] Origem dos exemplos (rastreabilidade para o TCC)")
# Todo exemplo do few-shot precisa ser questão autêntica da OBI. Foi por não
# haver material autêntico suficiente que o nível 'Criar' saiu do escopo.
for nivel in NIVEIS_LISTA:
    origens = [ex.get("origem", "?") for ex in gerador.EXEMPLOS.get(nivel, [])]
    checar(
        bool(origens) and all(o == "obi" for o in origens),
        f"{NIVEL_LABELS[nivel]:<12} {origens}",
    )

print("\n[2b] O nível 'Criar' está fora do escopo")
checar("criar" not in NIVEIS_LISTA, "'criar' ausente de NIVEIS_LISTA")
checar("criar" not in prompts.BLOCOS_BLOOM, "'criar' ausente de BLOCOS_BLOOM")
checar(len(NIVEIS_LISTA) == 5, f"{len(NIVEIS_LISTA)} níveis ativos (esperado 5)")

print("\n[3] Montagem dos prompts")
for nivel in NIVEIS_LISTA:
    obj = sortear_objetivos(nivel)
    msgs = gerador.montar_mensagens(obj)
    n_chars = sum(len(m["content"]) for m in msgs)
    esperado = 1 + 2 * len(gerador.EXEMPLOS.get(nivel, [])) + 1
    checar(len(msgs) == esperado, f"{nivel}: {len(msgs)} mensagens (esperado {esperado})")
    print(f"        ~{n_chars} caracteres  (~{n_chars // 3} tokens)")

print("\n[4] Conteúdo do prompt do sistema")
sp = prompts.montar_system_prompt("analisar")
for trecho in ("Desenvolvimento de Competências", "Qualidade Central",
               "Habilidade Central", "5 alternativas", "solucionável",
               "educação tecnológica", "lógica de programação"):
    checar(trecho in sp, f"prompt contém {trecho!r}")

print("\n[5] Bloco de entradas (5 dimensões de Cheng)")
pedido = prompts.montar_pedido(sortear_objetivos("avaliar"))
for dim in ("Conceito:", "Qualidade Central:", "Habilidade Central:",
            "Nível de Bloom:", "Contexto:"):
    checar(dim in pedido, f"pedido contém {dim!r}")

print("\n[6] Extração de JSON")
casos = [
    ('{"a": 1}', True),
    ('```json\n{"a": 1}\n```', True),
    ('Claro! Segue:\n{"a": 1}\nEspero ter ajudado.', True),
    ('{"a": "use ``` assim"}', True),
    ('sem json aqui', False),
]
for bruto, deve_funcionar in casos:
    try:
        gerador._extrair_json(bruto)
        obtido = True
    except gerador.ErroGeracao:
        obtido = False
    checar(obtido == deve_funcionar, f"extrair de {bruto[:34]!r}")

print("\n[7] Validador rejeita questões defeituosas")
base = json.loads(json.dumps(gerador.EXEMPLOS["analisar"][0]["questao"]))

ruim = json.loads(json.dumps(base)); ruim["gabarito"] = "Z"
checar(not validar(ruim).ok, "gabarito fora de A-E é rejeitado")

ruim = json.loads(json.dumps(base)); ruim["alternativas"].pop("E")
checar(not validar(ruim).ok, "menos de 5 alternativas é rejeitado")

ruim = json.loads(json.dumps(base))
ruim["alternativas"]["B"] = ruim["alternativas"]["A"]
checar(not validar(ruim).ok, "alternativas duplicadas são rejeitadas")

ruim = json.loads(json.dumps(base)); ruim.pop("justificativa_tecnica")
checar(not validar(ruim).ok, "chave ausente é rejeitada")

copia = json.loads(json.dumps(base))
checar(
    not validar(copia, contextos_fewshot=[base["contexto"]]).ok,
    "cópia literal de um exemplo few-shot é rejeitada",
)

ruim = json.loads(json.dumps(base))
ruim["alternativas"]["E"] = "Nenhuma das anteriores"
checar(validar(ruim).avisos != [], "'nenhuma das anteriores' gera aviso")

print("\n[7b] Critic — prompts, esquema e isolamento do solver")
import critic

caso = json.loads(
    (gerador.PASTA / "_casos_teste" / "questao_bolos_defeituosa.json")
    .read_text(encoding="utf-8")
)
q_teste = caso["questao"]

# O isolamento do solver é o ponto crítico do módulo: se o gabarito ou a
# justificativa vazarem para o prompt de resolução, a métrica de
# solucionabilidade deixa de medir qualquer coisa.
pedido_solver = critic.montar_pedido_solver(q_teste)
checar(q_teste["contexto"][:60] in pedido_solver, "solver recebe o contexto")
checar(q_teste["pergunta"][:40] in pedido_solver, "solver recebe a pergunta")
checar(
    q_teste["justificativa_tecnica"][:60] not in pedido_solver,
    "solver NÃO recebe a justificativa técnica",
)
checar("GABARITO" not in pedido_solver, "solver NÃO recebe o gabarito")

# O critic, ao contrário, precisa ver tudo mais o veredito do solver.
res_falsa = {
    "ok": True, "resposta_do_solver": "indeterminavel", "votos": "3/3",
    "gabarito_informado": "D", "confere_com_gabarito": False,
    "informacao_faltante": ["faltam os atributos dos bolos"],
    "passos": ["..."], "diagnostico": "insoluvel_dados_faltantes",
}
obj_teste = ObjetivosEducacionais(**caso["objetivos"])
pedido_critic = critic.montar_pedido_critic(q_teste, obj_teste, res_falsa)
for trecho in ("Entradas (Objetivos Educacionais)", "GABARITO INFORMADO",
               "JUSTIFICATIVA INFORMADA", "RESOLUÇÃO INDEPENDENTE",
               "faltam os atributos dos bolos"):
    checar(trecho in pedido_critic, f"critic recebe {trecho!r}")

for trecho in ("correcao", "alinhamento", "NÃO conclua automaticamente",
               "não basta para zerar"):
    checar(trecho in critic.SYSTEM_CRITIC, f"prompt do critic menciona {trecho!r}")

checar(
    set(critic.ESQUEMA_CRITIC["properties"]["criterios"]["properties"])
    == set(critic.CRITERIOS),
    "esquema cobre os 5 critérios da seção 5.4",
)
checar(
    set(critic.ESQUEMA_CRITIC["properties"]["alinhamento"]["properties"])
    == set(critic.DIMENSOES),
    "esquema cobre as 5 dimensões de objetivos",
)
checar(
    critic.ESQUEMA_SOLVER["properties"]["resposta"]["enum"][-1] == "indeterminavel",
    "solver pode declarar a questão indeterminável",
)

print("\n[7c] Feedback humano — estrutura dos registros")
import feedback

checar(
    tuple(feedback.CRITERIOS) == tuple(critic.CRITERIOS),
    "os critérios do feedback humano são os mesmos do Critic",
)

checar(
    tuple(feedback.ESCALA) == tuple(round(i / 10, 1) for i in range(11)),
    f"a escala humana vai de 0 a 1 em passos de 0,1 ({len(feedback.ESCALA)} posições)",
)
checar(
    feedback.ESCALA[0] == 0.0 and feedback.ESCALA[-1] == 1.0,
    "a escala inclui o zero e o um",
)
checar(
    feedback.faixa_da_nota(0.0) == "não atende"
    and feedback.faixa_da_nota(0.2) == "atende muito pouco"
    and feedback.faixa_da_nota(0.5) == "atende parcialmente"
    and feedback.faixa_da_nota(0.8) == "atende bem, com ressalvas"
    and feedback.faixa_da_nota(1.0) == "atende plenamente",
    "cada faixa qualitativa cobre a parte certa da escala",
)
checar(
    all(v in feedback.ROTULOS_ESCALA for v in feedback.ESCALA),
    "todo nível da escala tem rótulo",
)
checar(
    critic.ESQUEMA_CRITIC["properties"]["criterios"]["properties"]["clareza"]
    ["properties"]["nota"] == {"type": "number", "minimum": 0, "maximum": 1},
    "o Critic também pontua de 0 a 1 (não binário)",
)
checar(
    [critic.arredondar_decimo(v) for v in (0.12, 0.35, 0.67, 0.9, 1.4, -0.2)]
    == [0.1, 0.4, 0.7, 0.9, 1.0, 0.0],
    "notas do modelo são presas à grade de 0,1 e ao intervalo [0,1]",
)
checar(
    all(critic.arredondar_decimo(v) in feedback.ESCALA for v in
        (0.0, 0.13, 0.29, 0.44, 0.55, 0.61, 0.78, 0.83, 0.96, 1.0)),
    "toda nota arredondada cai sobre um valor da escala humana",
)

reg = feedback.montar_registro(
    questao=q_teste,
    objetivos=caso["objetivos"],
    avaliador={"papel": "Outro"},
    criterios={"clareza": 0.7, "correcao": 0, "dificuldade": 1,
               "estilo_obi": 0.5, "criatividade": 0.3},
    nota_global=4,
    uso=feedback.USOS[1],
    comentario="comentário; com ponto-e-vírgula\ne quebra de linha",
    resolucao_humana={"tentou": True, "resposta": "E"},
    referencia="teste",
)
checar(reg["pontuacao_obi"] == 2.5,
       f"pontuação somada = {reg['pontuacao_obi']} (esperado 2.5)")
checar(
    0.0 <= reg["pontuacao_obi"] <= 5.0,
    "a soma dos 5 critérios fica entre 0 e 5",
)
checar(reg["resolucao_humana"]["acertou"] is False,
       "resposta E contra gabarito D é marcada como erro")
checar("questao" in reg and "objetivos" in reg,
       "o registro embute a questão (sobrevive ao arquivo de origem sumir)")
checar(
    feedback.id_da_questao(q_teste) == feedback.id_da_questao(
        json.loads(json.dumps(q_teste))
    ),
    "o id da questão é estável entre cópias",
)

csv = feedback.exportar_csv([reg])
checar(len(csv.splitlines()) == 2,
       "o CSV não quebra em linhas extras por causa do comentário")
checar(csv.splitlines()[0].startswith("id_questao"), "o CSV tem cabeçalho")
cab_fb = csv.splitlines()[0]
for proibido in ("avaliador", "nome", "identificacao", "email"):
    checar(proibido not in cab_fb,
           f"o CSV de feedback não tem coluna '{proibido}'")
checar("id_sessao" in cab_fb,
       "o CSV de feedback traz o código anônimo da sessão no lugar")

print("\n[7d] TAM — instrumento de aceitação")
import tam

checar(len(tam.ITENS) == 16, f"{len(tam.ITENS)} itens no instrumento")
checar(
    len({i.codigo for i in tam.ITENS}) == len(tam.ITENS),
    "não há código de item repetido",
)
checar(
    all(i.construto in tam.CONSTRUTOS for i in tam.ITENS),
    "todo item pertence a um construto declarado",
)
checar(
    all(len(tam.ITENS_POR_CONSTRUTO[c]) >= 2 for c in tam.CONSTRUTOS),
    "todo construto tem ao menos 2 itens (mínimo para consistência interna)",
)

# O item reverso é onde um erro silencioso estragaria o escore do construto.
checar(
    [i.codigo for i in tam.ITENS if i.reverso] == ["CONF2"],
    "CONF2 é o único item reverso",
)
reverso = next(i for i in tam.ITENS if i.reverso)
direto = next(i for i in tam.ITENS if not i.reverso)
checar(tam.pontuar_item(reverso, 5) == 1 and tam.pontuar_item(reverso, 1) == 5,
       "o item reverso é invertido na pontuação")
checar(tam.pontuar_item(direto, 5) == 5, "o item direto não é invertido")
checar(
    tam.escores_por_construto({"CONF1": 5, "CONF2": 1, "CONF3": 5})["CONF"] == 5.0,
    "confiança alta com o reverso marcado em 1 dá escore 5",
)

# Alfa de Cronbach: precisa recusar dados insuficientes em vez de inventar número.
checar(tam.alfa_de_cronbach([], "UP") is None, "alfa recusa lista vazia")
um_so = [tam.montar_registro({}, {i.codigo: 4 for i in tam.ITENS}, {}, "")]
checar(tam.alfa_de_cronbach(um_so, "UP") is None, "alfa recusa 1 respondente")
iguais = [tam.montar_registro({}, {i.codigo: 4 for i in tam.ITENS}, {}, "")
          for _ in range(5)]
checar(tam.alfa_de_cronbach(iguais, "UP") is None,
       "alfa recusa variância zero (todos responderam igual)")

coerentes = []
for nivel in (2, 3, 4, 5, 2, 5, 3, 4, 5, 2, 4, 3):
    resp = {i.codigo: (6 - nivel if i.reverso else nivel) for i in tam.ITENS}
    coerentes.append(tam.montar_registro({}, resp, {}, ""))
alfa = tam.alfa_de_cronbach(coerentes, "UP")
checar(alfa is not None and alfa > 0.9,
       f"alfa detecta consistência interna real (α = {alfa})")

r_tam = tam.resumo(coerentes)
checar(r_tam["n"] == 12 and r_tam["amostra_suficiente_para_alfa"],
       "resumo marca amostra suficiente a partir de 10 respondentes")
checar(set(r_tam["por_construto"]) == set(tam.CONSTRUTOS),
       "o resumo cobre os 5 construtos")

csv_tam = tam.exportar_csv(coerentes)
checar(len(csv_tam.splitlines()) == 13, "o CSV tem uma linha por respondente")
checar(all(c in csv_tam.splitlines()[0] for c in tam.CODIGOS),
       "o CSV traz uma coluna por item (formato SPSS/R)")

# ── perfil em dois ramos: estudante x docente ────────────────────────
checar(set(tam.CAMPOS_POR_TIPO) == set(tam.TIPOS_PARTICIPANTE),
       "cada tipo de participante tem seus campos declarados")

aluno = {"tipo": "Estudante", "idade": 21,
         "curso": "Ciência da Computação", "periodo": "5º período"}
docente = {"tipo": "Professor(a)", "idade": 40,
           "titulacao": "Mestrado", "tempo_docencia": "6 a 10 anos"}

d_aluno = tam.descrever_participante(aluno)
checar("Ciência da Computação" in d_aluno and "5º período" in d_aluno,
       "o perfil do estudante mostra curso e período")
checar("Mestrado" not in d_aluno,
       "o perfil do estudante não vaza campos do ramo docente")
checar("Mestrado" in tam.descrever_participante(docente),
       "o perfil do docente mostra a titulação")
# Registros anteriores à separação não têm a chave `tipo`.
checar("Doutorado" in tam.descrever_participante(
           {"titulacao": "Doutorado", "tempo_docencia": "Mais de 10 anos"}),
       "registro antigo, sem `tipo`, ainda é descrito corretamente")

respostas_ok = {i.codigo: 4 for i in tam.ITENS}
mistos = [tam.montar_registro(aluno, respostas_ok, {"minutos_de_uso": 10}, ""),
          tam.montar_registro(aluno, respostas_ok, {"minutos_de_uso": 10}, ""),
          tam.montar_registro(docente, respostas_ok, {"minutos_de_uso": 10}, "")]
r_mistos = tam.resumo(mistos)
checar(r_mistos["por_tipo"]["Estudante"]["n"] == 2
       and r_mistos["por_tipo"]["Professor(a)"]["n"] == 1,
       "o resumo conta os respondentes separados por tipo")
checar(set(r_mistos["por_tipo"]["Estudante"]["construtos"]) == set(tam.CONSTRUTOS),
       "cada tipo traz a média de todos os construtos")

cabecalho = tam.exportar_csv(mistos).splitlines()[0]
checar(all(col in cabecalho for col in ("tipo", "curso", "periodo", "idade")),
       "o CSV traz as colunas do perfil dos dois ramos")
checar("gerou_questoes" not in cabecalho and "usou_critic" not in cabecalho,
       "as colunas das caixas de seleção removidas saíram do CSV")

# ── anonimato na exportação ──────────────────────────────────────────
# O CSV é o arquivo que sai do computador do pesquisador e vai parar em
# planilha, anexo de e-mail, apêndice do TCC. É o último lugar onde um
# campo de identificação pode passar despercebido.
for proibido in ("identificacao", "nome", "avaliador", "email"):
    checar(proibido not in cabecalho,
           f"o CSV do TAM não tem coluna '{proibido}'")
checar("id_sessao" in cabecalho,
       "o CSV do TAM traz o código anônimo da sessão no lugar")

# ── redação paralela por perfil ──────────────────────────────────────
# As duas versões precisam medir o MESMO construto com o MESMO código: é
# isso que mantém os escores comparáveis entre estudantes e docentes. Se um
# item ganhasse redação só num dos lados do construto, a comparação entre os
# grupos passaria a misturar "o que a pessoa acha" com "o que foi perguntado".
_com_versao = [i for i in tam.ITENS if i.texto_estudante]
checar(len(_com_versao) >= 10,
       f"{len(_com_versao)} dos {len(tam.ITENS)} itens têm redação de estudante")
_adaptados = [i for i in _com_versao if not i.ancora]
checar(all(i.texto_para("Estudante") == i.texto_estudante for i in _adaptados),
       "o estudante vê a redação de estudante nos itens adaptados")
checar(all(i.texto_para("Professor(a)") == i.texto
           for i in tam.ITENS if not i.ancora),
       "o docente vê a redação original nos itens adaptados")

# ── ancoragem parcial ────────────────────────────────────────────────
# Um construto sem nenhum item de redação idêntica não permite separar "os
# grupos pensam diferente" de "os grupos leram enunciados diferentes".
_ancoras = tam.ancoras_por_construto()
for _c, _cods in _ancoras.items():
    checar(len(_cods) >= 1,
           f"{tam.CONSTRUTOS[_c]} tem ao menos um item-âncora ({len(_cods)} de "
           f"{len(tam.ITENS_POR_CONSTRUTO[_c])})")
_explicitas = [i for i in tam.ITENS if i.ancora]
checar(all(i.texto_para("Estudante") == i.texto_para("Professor(a)")
           for i in tam.ITENS if i.codigo in
           {c for cods in _ancoras.values() for c in cods}),
       "todo item-âncora mostra texto idêntico aos dois perfis")
checar(all(i.texto_estudante and i.texto for i in _explicitas),
       "a âncora preserva as duas redações antigas, para a reversão ser possível")
checar(tam.VERSAO_INSTRUMENTO ==
       ("tam-v3-ancorado" if tam.ANCORAGEM_PARCIAL else "tam-v2-perfil"),
       f"a versão do instrumento acompanha o interruptor ({tam.VERSAO_INSTRUMENTO})")
_sem_versao = [i for i in tam.ITENS if not i.texto_estudante]
checar(all(i.texto_para("Estudante") == i.texto for i in _sem_versao),
       "item sem redação própria cai na original para os dois perfis")
checar(all("professor" not in i.texto_para("Estudante").lower()
           for i in tam.ITENS),
       "nenhum item mostrado ao estudante fala em 'professor'")
checar(all("alun" not in i.texto_para("Estudante").lower() for i in tam.ITENS),
       "nenhum item mostrado ao estudante trata o respondente como docente")
# O reverso vale para as duas redações — inverter depende do item, não do texto.
_rev = next(i for i in tam.ITENS if i.reverso)
checar(bool(_rev.texto_estudante),
       "o item reverso (CONF2) também tem redação de estudante")
linha_aluno = tam.exportar_csv(mistos).splitlines()[1]
checar('"Ciência da Computação"' in linha_aluno and '"Mestrado"' not in linha_aluno,
       "a linha do estudante preenche o ramo dele e deixa o outro vazio")

print("\n[7f] Questão fixa — a âncora comum da coleta")
# Se este arquivo for renomeado ou apagado, todo participante perde a única
# questão que todo mundo avalia, e a concordância entre avaliadores deixa de
# ser calculável. O erro só apareceria na análise, tarde demais.
from pathlib import Path as _Path
_fixa = _Path(__file__).resolve().parent / config.PASTA_SAIDA / config.QUESTAO_FIXA
checar(_fixa.is_file(),
       f"a questão fixa existe: {config.QUESTAO_FIXA}")
if _fixa.is_file():
    _dados = json.loads(_fixa.read_text(encoding="utf-8"))
    _q = _dados.get("questao", _dados)
    _obj = _dados.get("objetivos") or {}
    checar(bool(_obj), "a questão fixa traz o bloco 'objetivos'")
    checar(_obj.get("nivel_bloom") == config.NIVEL_FIXO,
           f"a questão fixa é do nível {config.NIVEL_FIXO} "
           f"(achei: {_obj.get('nivel_bloom')})")
    checar(str(_q.get("gabarito", "")).strip().upper()[:1] in tuple("ABCDE"),
           "a questão fixa tem gabarito válido")
    checar(len(_q.get("alternativas") or []) == 5,
           "a questão fixa tem 5 alternativas")

checar(config.NIVEL_FIXO in NIVEL_LABELS,
       "o nível fixo é um nível de Bloom conhecido")

# O lote da interface gera exatamente os níveis que o participante avalia.
# Se alguém mexer em NIVEIS_LISTA ou em NIVEL_FIXO, isto falha antes de a
# coleta começar — e não quando um participante gerar 5 questões e ficar com
# uma Lembrar duplicada, fora do protocolo.
_niveis_roteiro = [n for n in NIVEIS_LISTA if n != config.NIVEL_FIXO]
checar(len(_niveis_roteiro) == 4,
       f"o lote cobre 4 níveis ({', '.join(_niveis_roteiro)})")
checar(config.NIVEL_FIXO not in _niveis_roteiro,
       "o nível da questão fixa fica FORA do lote")
checar(len(set(_niveis_roteiro)) == len(_niveis_roteiro),
       "nenhum nível se repete no lote")
# A ferramenta continua gerando os 5 níveis; quem pede 4 é o roteiro.
checar(len(gerador.EXEMPLOS.get(config.NIVEL_FIXO, [])) > 0,
       "o nível fixo continua gerável (tem exemplos few-shot)")
checar(len([n for n in NIVEIS_LISTA if n != config.NIVEL_FIXO]) == 4,
       "o roteiro pede 4 níveis ao participante, além da questão fixa")

print("\n[7e] Sessão do participante — anônima, isolada, com consentimento")
import sessao
import tcle
import shutil

s1 = sessao.iniciar(tipo="Estudante")
s2 = sessao.iniciar(tipo="Professor(a)")
checar(s1["id_sessao"] != s2["id_sessao"],
       "duas sessões recebem códigos e pastas diferentes")
checar(sessao.pasta_da_sessao(s1["id_sessao"]).exists(),
       "a pasta da sessão é criada na hora")
checar((sessao.pasta_da_sessao(s1["id_sessao"]) / "feedback").exists(),
       "a subpasta feedback/ é criada junto")
checar((sessao.pasta_da_sessao(s1["id_sessao"]) / "tam").exists(),
       "a subpasta tam/ é criada junto")

# ── anonimato ────────────────────────────────────────────────────────
checar("nome" not in s1, "a sessão não guarda nome nenhum")
checar(s1["id_sessao"].startswith(sessao.PREFIXO)
       and len(s1["id_sessao"]) == len(sessao.PREFIXO) + 6,
       "o código da sessão é um prefixo + sorteio, sem dado da pessoa")
ids = {sessao.novo_id() for _ in range(200)}
checar(len(ids) == 200, "200 códigos sorteados saem todos distintos")

# ── consentimento ────────────────────────────────────────────────────
checar(s1["consentimento"]["aceito"] is True,
       "a sessão registra o aceite do TCLE")
checar(s1["consentimento"]["versao_tcle"] == tcle.VERSAO,
       "o registro guarda QUAL versão do termo foi aceita")
checar("nome" not in json.dumps(s1["consentimento"]).lower(),
       "o registro de consentimento não guarda identificação")
try:
    sessao.iniciar(consentiu=False, tipo="Estudante")
    checar(False, "sessão sem consentimento deveria ser recusada")
except ValueError:
    checar(True, "sessão sem consentimento é recusada")

checar(s1["tipo"] == "Estudante" and s2["tipo"] == "Professor(a)",
       "a sessão guarda o perfil declarado na entrada")
for _ruim in ("", "Aluno", "professor"):
    try:
        sessao.iniciar(tipo=_ruim)
        checar(False, f"perfil {_ruim!r} deveria ser recusado")
    except ValueError:
        checar(True, f"perfil inválido {_ruim!r} é recusado")

texto_tcle = tcle.texto()
for termo in ("anônim", "voluntári", "desistir", "Riscos"):
    checar(termo in texto_tcle, f"o termo cobre '{termo}...'")

# feedback e TAM gravam DENTRO da pasta da sessão, não na global.
pasta_s1 = sessao.pasta_da_sessao(s1["id_sessao"])
reg_fb = feedback.montar_registro(
    questao=q_teste, objetivos=caso["objetivos"],
    avaliador={"papel": "Outro"},
    criterios={c: 0.5 for c in feedback.CRITERIOS},
    nota_global=5, uso=feedback.USOS[0], comentario="",
    resolucao_humana={"tentou": False, "resposta": "nao_respondeu"},
    id_sessao=s1["id_sessao"],
)
caminho_fb = feedback.salvar(reg_fb, base=pasta_s1)
checar(
    caminho_fb.is_relative_to(pasta_s1),
    "o feedback é gravado dentro da pasta da própria sessão",
)
checar(
    caminho_fb in list((pasta_s1 / "feedback").glob("fb_*.json")),
    "o arquivo aparece dentro de <sessão>/feedback/",
)

reg_tam = tam.montar_registro(
    participante={"tipo": "Estudante", "idade": 21},
    respostas={i.codigo: 4 for i in tam.ITENS},
    uso={"minutos_de_uso": 10}, comentario="",
    id_sessao=s1["id_sessao"],
)
caminho_tam = tam.salvar(reg_tam, base=pasta_s1)
checar(
    caminho_tam.is_relative_to(pasta_s1),
    "a resposta do TAM é gravada dentro da pasta da própria sessão",
)

# O nome do arquivo é um vazamento fácil de não notar: ele aparece em
# listagem de pasta e em backup mesmo que ninguém abra o JSON.
checar(s1["id_sessao"] in caminho_tam.name and "maria" not in caminho_tam.name.lower(),
       "o arquivo do TAM é nomeado pelo código da sessão, não por pessoa")
checar(s1["id_sessao"] in caminho_fb.name,
       "o arquivo de feedback é nomeado pelo código da sessão")

# Dois envios no mesmo segundo não podem colidir no id.
ids_resp = {
    tam.montar_registro({"tipo": "Estudante"}, {i.codigo: 4 for i in tam.ITENS},
                        {"minutos_de_uso": 5}, "", id_sessao=s1["id_sessao"])["id_resposta"]
    for _ in range(50)
}
checar(len(ids_resp) == 50, "50 registros do mesmo segundo recebem ids distintos")

# carregar_todos() de feedback e tam precisa achar isso, mesmo estando dentro
# de sessoes/<id>/ em vez da pasta global antiga.
achou_fb = any(
    r["id_questao"] == reg_fb["id_questao"] and r["id_sessao"] == s1["id_sessao"]
    for r in feedback.carregar_todos()
)
checar(achou_fb, "feedback.carregar_todos() agrega as pastas de sessão")

achou_tam = any(
    r["id_resposta"] == reg_tam["id_resposta"] for r in tam.carregar_todos()
)
checar(achou_tam, "tam.carregar_todos() agrega as pastas de sessão")

checar(
    any(s["id_sessao"] == s1["id_sessao"] for s in sessao.listar_sessoes()),
    "a sessão aparece em sessao.listar_sessoes()",
)

# limpeza — não deixa lixo de teste na pasta que o site vai servir de verdade
for _pasta in (
    sessao.pasta_da_sessao(s1["id_sessao"]),
    sessao.pasta_da_sessao(s2["id_sessao"]),
):
    shutil.rmtree(_pasta, ignore_errors=True)

print("\n[7g] Fila de geração — uma por vez")
# O bug de 28/10/2026: dois participantes gerando ao mesmo tempo disputavam o
# cache do modelo, a velocidade caía para ~8,8 tokens/s e os dois estouravam o
# timeout. A fila serializa; estes testes garantem que ela serializa mesmo.
import fila
import threading as _th
import time as _tm

_dentro = []          # quantos estavam no bloco crítico em cada instante
_maximo = [0]
_trava = _th.Lock()

def _trabalhador(_):
    with fila.vez(espera_maxima=10):
        with _trava:
            _dentro.append(1)
            _maximo[0] = max(_maximo[0], len(_dentro))
        _tm.sleep(0.05)
        with _trava:
            _dentro.pop()

_threads = [_th.Thread(target=_trabalhador, args=(i,)) for i in range(8)]
for t in _threads: t.start()
for t in _threads: t.join()

checar(_maximo[0] == 1,
       f"8 pedidos simultâneos nunca se sobrepõem (máximo observado: {_maximo[0]})")
checar(fila.quantos_na_frente() == 0,
       "a fila volta a zero depois que todos passam")

# Uma exceção no meio não pode deixar a fila contando um fantasma.
try:
    with fila.vez(espera_maxima=5):
        raise ValueError("falha simulada no meio da geração")
except ValueError:
    pass
checar(fila.quantos_na_frente() == 0,
       "exceção durante a geração não deixa a fila travada")
with fila.vez(espera_maxima=5):
    pass
checar(True, "a fila continua utilizável depois de uma exceção")

# Timeout deixou de ser repetido: repetir empilha pedidos no servidor lento.
from cliente import ErroLLM
checar(ErroLLM("x").recuperavel is True,
       "falha comum continua recuperável (vale tentar de novo)")
checar(ErroLLM("timeout", recuperavel=False).recuperavel is False,
       "timeout é marcado como não recuperável")
checar(config.TIMEOUT_SEGUNDOS >= 300,
       f"timeout com folga para máquina lenta ({config.TIMEOUT_SEGUNDOS}s)")

print("\n[8] Orçamento de contexto (LM Studio)")
maior = 0
for nivel in NIVEIS_LISTA:
    msgs = gerador.montar_mensagens(sortear_objetivos(nivel))
    maior = max(maior, sum(len(m["content"]) for m in msgs) // 3)
necessario = maior + config.MAX_TOKENS
checar(
    necessario <= config.CONTEXTO_MODELO,
    f"maior prompt (~{maior} tk) + MAX_TOKENS ({config.MAX_TOKENS}) = ~{necessario} tk "
    f"cabe em CONTEXTO_MODELO ({config.CONTEXTO_MODELO})",
)
print(f"        Confirme que o contexto do modelo no LM Studio é >= {config.CONTEXTO_MODELO}.")

print("\n[9] Configuração")
checar(config.MAX_TOKENS >= 4096, f"MAX_TOKENS = {config.MAX_TOKENS} (>= 4096)")
checar(config.TEMPERATURE == 0.7, f"temperatura = {config.TEMPERATURE} (Cheng usa 0.7)")

print("\n" + "=" * 60)
if falhas:
    print(f"{len(falhas)} FALHA(S):")
    for f in falhas:
        print(f"  - {f}")
    sys.exit(1)
print("Tudo certo. O gerador está pronto para conversar com o LM Studio.")
