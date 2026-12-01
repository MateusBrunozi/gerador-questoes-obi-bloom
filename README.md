# Gerador de questões no estilo da OBI por nível da Taxonomia de Bloom

Código do Trabalho de Conclusão de Curso de **Mateus Brunozi** (Bacharelado em Ciência da Computação, Instituto Federal Goiano, Campus Iporá, 2026), com orientação do Prof. Newarney Torrezão da Costa.

O sistema gera questões de múltipla escolha de lógica no estilo da **Olimpíada Brasileira de Informática (OBI), modalidade Iniciação**. Ele usa um modelo de linguagem de código aberto executado localmente, o Gemma 3 de 4 bilhões de parâmetros via LM Studio. A geração parte de objetivos educacionais estruturados e de um nível da Taxonomia de Bloom revisada. A estrutura do prompt e das dimensões dos objetivos segue o framework de Cheng et al. (2025), adaptado ao formato da OBI.

Este repositório contém:

- o gerador, com os prompts e os exemplos few-shot por nível;
- a validação estrutural das questões;
- o módulo **Critic** de avaliação automática, com verificação de solucionabilidade e julgamento por critérios (LLM-as-a-Judge);
- a aplicação web usada na coleta com os participantes (Streamlit);
- os scripts de análise;
- o **banco de questões** aprovadas na auditoria.

O conjunto de dados das questões da OBI, classificadas por nível de Bloom, está em um repositório separado: <https://github.com/MateusBrunozi/obi-iniciacao-questoes>.

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| `config.py` | Parâmetros centrais: modelo, temperatura (0,7), limite de tokens, número de exemplos, limiar de similaridade, questão-âncora |
| `objetivos.py` | Objetivos educacionais estruturados e sorteio dos objetivos por nível |
| `prompts.py` | Prompt de sistema e blocos específicos de cada nível de Bloom |
| `exemplos_fewshot.json` | Os 25 exemplos few-shot, cinco por nível, usados na coleta |
| `gerador.py` | Montagem da requisição, chamada ao modelo e novas tentativas |
| `cliente.py`, `fila.py` | Cliente HTTP do LM Studio e fila de geração, uma requisição por vez |
| `validacao.py` | Validação estrutural da questão e verificação de similaridade com os exemplos |
| `critic.py` | Módulo Critic: solver às cegas e julgamento nos cinco critérios |
| `sessao.py`, `tcle.py`, `feedback.py`, `tam.py`, `coleta.py` | Sessões anônimas, termo de consentimento, avaliação humana, questionário de aceitação (TAM) e leitura dos dados da coleta |
| `rodar_critic_coleta.py` | Aplica o Critic em lote às questões da coleta |
| `analisar_coleta.py` | Análises estatísticas e exportação do banco público |
| `teste_offline.py` | Bateria de testes que não precisa do LM Studio |
| `_casos_teste/` | Questões de controle usadas nos testes e no Critic |
| `questoes_geradas/questao_lembrar_20261110-193751.json` | Questão-âncora, a mesma questão do nível Lembrar avaliada por todos os participantes |
| `servidor/` | Aplicação web (Streamlit) |
| `banco_questoes/` | As 19 questões aprovadas na auditoria, em JSON, com README próprio |

## Requisitos

- Python 3.11
- [LM Studio](https://lmstudio.ai/) rodando em `http://localhost:1234`, com o modelo `google/gemma-3-4b` carregado e o contexto configurado em pelo menos 16384 tokens
- Dependências: `pip install -r requirements.txt`

## Como usar

Testes, sem precisar do LM Studio:

```
python teste_offline.py
```

No Windows, se aparecer erro de codificação no terminal, rode antes `set PYTHONIOENCODING=utf-8`.

Gerar uma questão pela linha de comando:

```
python gerador.py
```

Avaliar questões com o Critic:

```
python critic.py questoes_geradas/questao_lembrar_20261110-193751.json --amostras 5
```

Aplicação web, a mesma usada na coleta:

```
cd servidor
streamlit run app.py
```

Ou use `servidor/iniciar_servidor.bat`. O arquivo `servidor/iniciar_com_ngrok.bat` publica a aplicação por um túnel do ngrok. Ele exige o ngrok instalado e configurado com um token próprio, e a senha do painel de resultados deve ser definida na variável `GERADOR_SENHA_ADMIN` dentro do arquivo.

## Dados da coleta

Os dados dos participantes **não estão neste repositório**. Isso inclui as sessões, as avaliações, os comentários, os questionários de aceitação e a planilha de auditoria. O Termo de Consentimento Livre e Esclarecido prevê que esses dados fiquem armazenados com o pesquisador e sejam usados apenas de forma agregada. Por isso, `rodar_critic_coleta.py` e `analisar_coleta.py` são publicados para documentar como as análises foram feitas, mas só rodam com os dados da coleta. A aplicação grava os dados de novas sessões em `questoes_geradas/sessoes/`.

`analisar_coleta.py` também lê o corpus deduplicado `OBI_bloom_dedup.csv` uma pasta acima. Esse arquivo está no repositório do conjunto de dados.

## Banco de questões

A pasta `banco_questoes/` reúne as 19 questões aprovadas na auditoria manual do autor. Em cada uma, o gabarito foi conferido resolvendo a questão, e foram verificados a ausência de dados faltantes, de mais de uma alternativa correta, de regras contraditórias e de erro na justificativa. As questões são inéditas e se destinam a treino. Mesmo aprovadas, as questões podem conter falhas e recomenda-se revisá-las antes do uso com estudantes.

## Licenças

- **Código:** licença MIT (arquivo `LICENSE`).
- **Banco de questões** (`banco_questoes/`): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Os exemplos few-shot em `exemplos_fewshot.json` são questões da Olimpíada Brasileira de Informática, promovida pela Sociedade Brasileira de Computação. Os direitos sobre o texto dessas questões continuam sendo da OBI e da SBC.

## Como citar

BRUNOZI, Mateus. **Gerador de questões no estilo da OBI por nível da Taxonomia de Bloom**. 2026. Disponível em: <https://github.com/MateusBrunozi/gerador-questoes-obi-bloom>.
