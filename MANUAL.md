# Manual de continuidade do projeto

Este manual é para quem vai continuar o projeto. Ele explica como colocar o sistema para funcionar, como fazer uma nova coleta com participantes, onde mexer para cada tipo de mudança e o que já se sabe que precisa melhorar. O `README.md` apresenta o projeto; o texto do TCC traz a fundamentação e os resultados.

1. [O que existe hoje](#1-o-que-existe-hoje)
2. [Instalação](#2-instalação)
3. [Uso pela linha de comando](#3-uso-pela-linha-de-comando)
4. [Como o código se organiza](#4-como-o-código-se-organiza)
5. [Como fazer uma nova coleta](#5-como-fazer-uma-nova-coleta)
6. [Como analisar uma coleta](#6-como-analisar-uma-coleta)
7. [Onde mexer para cada mudança](#7-onde-mexer-para-cada-mudança)
8. [O que saber antes de usar os resultados anteriores](#8-o-que-saber-antes-de-usar-os-resultados-anteriores)
9. [Por onde continuar](#9-por-onde-continuar)
10. [Problemas comuns](#10-problemas-comuns)

## 1. O que existe hoje

| Parte | Onde está |
|---|---|
| Gerador, Critic, aplicação web e scripts de análise | este repositório |
| 19 questões aprovadas na auditoria | `banco_questoes/` |
| Corpus da OBI classificado (2.444 questões; 659 depois da deduplicação) | <https://github.com/MateusBrunozi/obi-iniciacao-questoes> |
| Dados dos participantes e planilha de auditoria | **não são públicos**; ficam com o pesquisador, como prevê o TCLE |

O sistema gera questões com a forma das questões da OBI, mas erra com frequência na lógica. Das 85 questões geradas na coleta de novembro de 2026, a auditoria encontrou ao menos uma falha em 66 (77,6%), e em 34 (40,0%) o gabarito estava errado. **Nenhuma questão deve chegar a estudantes sem revisão humana.** Reduzir essa taxa é o principal desafio de quem continuar.

## 2. Instalação

Você precisa de **Python 3.11**, do **[LM Studio](https://lmstudio.ai/)** e, de preferência, de uma placa de vídeo dedicada. O trabalho usou uma placa com 16 GB de memória; máquinas menores não foram testadas.

### 2.1 Código

No PowerShell:

```powershell
git clone https://github.com/MateusBrunozi/gerador-questoes-obi-bloom.git
cd gerador-questoes-obi-bloom
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Se o PowerShell recusar a ativação do ambiente, rode antes `Set-ExecutionPolicy -Scope Process RemoteSigned`.

### 2.2 Testes, sem o modelo

```powershell
$env:PYTHONIOENCODING = "utf-8"
python teste_offline.py
```

A bateria tem 222 verificações e deve terminar com `Tudo certo`. Rode-a depois de **toda** mudança no código, nos prompts ou nos exemplos.

### 2.3 Modelo

1. No LM Studio, baixe o modelo `google/gemma-3-4b`.
2. Ao carregá-lo, configure o contexto em **16384 tokens ou mais**. Um valor menor corta o prompt, que chega a cerca de 5.000 tokens, ou a resposta.
3. Inicie o servidor local na porta 1234.
4. Confira se ele responde. O comando abaixo lista os modelos, e o `id` precisa ser igual ao `MODEL_NAME` de `config.py`:

```powershell
curl.exe http://localhost:1234/v1/models
```

## 3. Uso pela linha de comando

**Gerar uma questão.** O script pergunta o nível e mostra objetivos sorteados, que você aceita com Enter ou troca. Informar uma *seed* repete o sorteio dos objetivos, mas não o texto da questão, porque o modelo usa temperatura 0,7.

```powershell
python gerador.py
```

**Avaliar uma questão com o Critic.** Com `--salvar`, o resultado vai para `questoes_geradas/avaliacoes/`.

```powershell
python critic.py questoes_geradas/questao_lembrar_20261110-193751.json --amostras 5 --salvar
```

**Avaliar várias de uma vez.** No Windows, o script não entende `*.json` sozinho; use:

```powershell
python critic.py (Get-ChildItem _casos_teste/*.json) --amostras 5 --salvar
```

**Usar de dentro de outro script:**

```python
from objetivos import sortear_objetivos
from gerador import gerar_questao
from critic import avaliar

obj = sortear_objetivos("analisar", conceito="Restrições simultâneas")
res = gerar_questao(obj)
if res["ok"]:
    av = avaliar(res["questao"], res["objetivos"])
    print(av["score"], av["metricas"]["diagnostico"])
```

Para saber se uma mudança no Critic ajudou, use as três questões de `_casos_teste/`: `questao_obi_autentica.json` é correta, e `questao_bolos_defeituosa.json` e `questao_gabarito_trocado.json` têm defeitos conhecidos. Um bom Critic separa a primeira das outras duas.

## 4. Como o código se organiza

```
objetivos.py      sorteia ou recebe os 5 objetivos educacionais
      |
prompts.py        prompt do sistema + exemplos_fewshot.json do nível
      |
gerador.py        chama o modelo (cliente.py) e tenta até 3 vezes
      |
validacao.py      confere a FORMA: 5 alternativas distintas, gabarito existente,
      |           contexto diferente do dos exemplos
critic.py         confere o CONTEÚDO, em duas chamadas:
      |             1) resolver(): resolve sem ver gabarito nem justificativa
      |             2) avaliar(): dá as notas, com tudo à vista
auditoria humana  decide se a questão pode ser usada
```

Três decisões que convém preservar:

- **O solver não vê o gabarito.** Quando via, ele lia na justificativa os dados que faltavam no enunciado e aprovava questões sem solução. Um teste da bateria protege esse isolamento.
- **A geração passa por uma fila** (`fila.py`), um pedido por vez. Pedidos simultâneos disputavam a memória da placa e estouravam o tempo limite. A fila só funciona dentro de um processo; se o servidor passar a rodar em vários, ela precisa ser refeita.
- **Cada questão guarda a versão do prompt e o modelo usado.** Ao mudar um prompt, mude também `VERSAO_PROMPT` (em `prompts.py`) ou `VERSAO_PROMPT_CRITIC` (em `critic.py`). Sem isso, questões de versões diferentes se misturam na análise. Os identificadores atuais trazem "2025" por erro de digitação; as versões são de 2026.

Os comentários no início de cada arquivo explicam por que ele é como é. Alguns citam nomes de pastas e etapas de versões anteriores que não estão neste repositório.

## 5. Como fazer uma nova coleta

A aplicação web conduz o participante por quatro telas: termo de consentimento, geração de quatro questões, avaliação de cinco (as quatro mais a questão-âncora, igual para todos) e questionário de aceitação. O Critic não roda durante a coleta.

### 5.1 Antes de começar

1. **Aspectos éticos.** O TCLE deste repositório foi escrito para o TCC de 2026. Uma nova pesquisa precisa de termo próprio e de uma nova avaliação, com a orientação, sobre a necessidade de submissão ao comitê de ética, principalmente se houver **menores de idade**, que são o público da OBI Iniciação.
2. **Atualize `tcle.py`:** título, pesquisador, contatos, texto e `VERSAO`. Cada participação grava a versão aceita.
3. **Tire a resposta pré-marcada do questionário.** Veja a [seção 7.6](#76-questionário-de-aceitação-sem-resposta-pré-marcada).
4. **Use uma cópia limpa do projeto**, sem sessões antigas em `questoes_geradas/sessoes/`.
5. **Decida sobre a questão-âncora.** Manter a atual permite comparar com a coleta de 2026, mas ela é fácil demais e é do nível Lembrar. Para trocar, ponha o novo arquivo em `questoes_geradas/` e ajuste `QUESTAO_FIXA` e `NIVEL_FIXO` em `config.py`.
6. **Faça um piloto completo** com duas ou três pessoas e confira os arquivos gravados. Na coleta de 2026, um erro na geração em lote só foi percebido depois do primeiro dia.

### 5.2 Abrir a aplicação

Na mesma rede ou no próprio computador:

```powershell
cd servidor
$env:GERADOR_SENHA_ADMIN = "escolha-uma-senha"
streamlit run app.py
```

A página abre em `http://localhost:8501`. Para participantes de fora da rede, `servidor/iniciar_com_ngrok.bat` cria um endereço público temporário; instale o ngrok, cadastre o seu token e **defina a senha dentro do arquivo antes de usar**.

- **Sem a senha definida, o painel com as respostas de todos fica aberto para quem tiver o link.** Com ela, o acesso é pela barra lateral, em "Pesquisador".
- Não envie ao GitHub o `.bat` com a senha preenchida.
- As mensagens do `.bat` ainda falam em "digitar um nome". Isso é de uma versão antiga: hoje a entrada é só o aceite do termo e a escolha do perfil.
- Depois de mudar qualquer arquivo `.py`, reinicie o servidor.

### 5.3 O que é gravado

```
questoes_geradas/sessoes/p-xxxxxx/
    sessao.json        perfil, horário e versão do termo aceita
    questao_*.json     questões geradas
    feedback/          avaliações
    tam/               questionário de aceitação
```

O código `p-xxxxxx` é aleatório e não identifica a pessoa. Faça cópia de segurança dessa pasta ao fim de cada dia e **nunca a envie ao GitHub**. O `.gitignore` já a exclui; não o remova.

## 6. Como analisar uma coleta

1. Copie `OBI_bloom_dedup.csv`, do repositório do corpus, para a pasta **acima** deste projeto. A comparação com as questões reais usa esse arquivo.
2. Se houver sessões de teste, exclua-as em `coleta.py`, com `DATA_INICIO_COLETA` ou `SESSOES_EXCLUIDAS`. Decida isso antes de ver os resultados.
3. Com a coleta encerrada e ninguém usando o site, rode o Critic em todas as questões. São dez chamadas ao modelo por questão, e a bateria leva horas. Pode interromper com Ctrl+C: ao rodar de novo, ela continua de onde parou.

   ```powershell
   python rodar_critic_coleta.py --listar
   python rodar_critic_coleta.py
   ```

4. Rode a análise. Ela cria a pasta `analise_coleta/`, com as planilhas, as tabelas em LaTeX e o `auditoria.csv`.

   ```powershell
   python analisar_coleta.py
   ```

5. Faça a auditoria: leia `auditoria_questoes.md` e preencha `auditoria.csv`, marcando as falhas com os códigos abaixo. O que você preenche não é apagado nas próximas execuções.

   | Código | Falha |
   |---|---|
   | `G` | Gabarito incorreto |
   | `D` | Dados insuficientes no enunciado |
   | `M` | Mais de uma alternativa correta |
   | `C` | Regras contraditórias |
   | `J` | Justificativa inconsistente |

6. Rode `analisar_coleta.py` outra vez. Agora ele calcula a taxa de alucinação e exporta as questões aprovadas para `analise_coleta/banco_publico/`.

Na auditoria, **resolva a questão e anote a sua classificação antes de ver qualquer sugestão de ferramenta de IA**, e tenha mais de um avaliador desde o início.

## 7. Onde mexer para cada mudança

Depois de cada mudança, rode `teste_offline.py`. Alguns testes fixam o desenho atual, como a existência de cinco níveis; se a mudança for intencional, atualize o teste junto.

### 7.1 Trocar o modelo

Em `config.py`, ajuste `MODEL_NAME` com o `id` listado pelo LM Studio. Para usar outro modelo só como avaliador, preencha `MODELO_JUIZ` ou passe `--juiz` ao `critic.py`. Com um modelo maior ou uma máquina mais lenta, pode ser preciso aumentar `TIMEOUT_SEGUNDOS`.

### 7.2 Pedir a resolução antes do gabarito

Hoje o modelo escreve a letra do gabarito **antes** da justificativa. Isso pode explicar o erro mais comum: a justificativa chega à resposta certa e o gabarito aponta outra letra. A hipótese ainda não foi testada, e o experimento é simples. Inverta os dois campos em todos estes lugares:

1. `FORMATO_SAIDA`, em `prompts.py`;
2. `ESQUEMA_QUESTAO`, em `prompts.py`, tanto em `properties` quanto em `required`;
3. as 25 questões de `exemplos_fewshot.json`, porque o modelo imita a ordem dos exemplos.

Mude `VERSAO_PROMPT`, gere questões com os mesmos objetivos nas duas versões e compare a taxa de gabarito incorreto.

### 7.3 Criar a reescrita iterativa

O Critic já devolve, no campo `direction`, um texto dizendo o que corrigir na questão, mas nada usa esse texto. Falta um módulo novo, por exemplo `reescrita.py`, que:

1. receba a questão, os objetivos e o `direction`;
2. chame o modelo com `cliente.chamar(...)` e o `RESPONSE_FORMAT` de `prompts.py`;
3. passe o resultado por `validar(...)` e por `avaliar(...)`;
4. repita até um número máximo de rodadas, guardando todas as versões.

Meça o ganho com auditoria humana, e não só pela nota do Critic: quem reescreve e quem avalia seriam o mesmo modelo.

### 7.4 Melhorar o Critic

Dois problemas conhecidos no prompt de `critic.py`:

- ele manda "na dúvida, atribua 0", o que conflita com a escala de 0 a 1 em passos de 0,1;
- ele proíbe nota global acima de 3 para questões sem solução ou com gabarito errado, mas o modelo não obedece. Na coleta, todas as questões com essas falhas passaram de 3. O limite pode ser aplicado no código, em `avaliar()`, quando o diagnóstico do solver for `insoluvel_dados_faltantes`. Nos casos de divergência de gabarito, o erro pode ser do próprio solver, e a questão deve ir para revisão humana.

### 7.5 Trocar exemplos, conceitos ou níveis

- **Exemplos few-shot:** `exemplos_fewshot.json`, cinco por nível. Cada um tem `origem`, `objetivos` e `questao`.
- **Conceitos, qualidades e contextos sorteados:** listas em `objetivos.py`.
- **Texto de cada nível de Bloom:** `BLOCOS_BLOOM`, em `prompts.py`.
- **Incluir o nível Criar:** `objetivos.py` (`NiveisBloom`, `NIVEL_LABELS`, `FOCO_POR_NIVEL`), `prompts.py` (`BLOCOS_BLOOM`), exemplos novos e o teste `[2b]`. O corpus tem uma única questão desse nível.
- **Separar Júnior, nível 1 e nível 2:** hoje o prompt pede só "nível Iniciação". É preciso informar a faixa no prompt e no critério de Dificuldade e escolher exemplos do mesmo nível; o corpus traz essa coluna.
- **Comparar com todo o corpus:** a checagem de similaridade só olha os cinco exemplos do nível. A função `validar()` aceita qualquer lista de contextos; em `gerador.py`, passe também os do corpus.

### 7.6 Questionário de aceitação sem resposta pré-marcada

Em `servidor/aba_tam.py`, os 16 itens aparecem com "3 · Neutro" marcado, e os minutos de uso com 10. Quem envia sem ler registra uma resposta que não deu. Troque `index=tam.ESCALA.index(tam.NEUTRO)` por `index=None` e o `value=10` dos minutos por `value=None`, e bloqueie o envio enquanto faltar resposta, como `aba_feedback.py` já faz. Mude também `VERSAO_INSTRUMENTO`, em `tam.py`.

### 7.7 Ampliar o corpus

O repositório do corpus tem os scripts de classificação e de deduplicação. A extração das provas em PDF foi feita com apoio de modelos de linguagem e **não tem script publicado**; para incluir provas novas, monte um CSV com as mesmas colunas e rode os dois scripts. Questões que dependem de figura ficaram de fora.

## 8. O que saber antes de usar os resultados anteriores

- **Amostra pequena:** 20 sessões válidas, 8 completas, 15 questionários. Todos estudantes de Computação, e não o público da OBI Iniciação.
- **Níveis de Bloom pouco confiáveis:** a classificação do corpus é automática e concordou pouco com a manual (kappa de 0,19). Os exemplos few-shot foram escolhidos por essa classificação.
- **Exemplos condensados:** em 13 dos 25 exemplos usados na coleta, o contexto da questão da OBI foi resumido. O `exemplos_fewshot.json` é essa versão. O texto original está no corpus.
- **Questionário de aceitação:** por causa da opção pré-marcada, 3 dos 15 respondentes têm "Neutro" nos 16 itens, o que pode ser resposta real ou formulário não preenchido.
- **Auditoria:** em 79 das 85 questões, uma ferramenta de IA propôs a classificação, e o autor a revisou depois de resolver a questão. Uma segunda avaliadora conferiu 15 questões e concordou em 13 quanto à presença de falha (kappa de 0,67).
- **Banco de questões:** as duas discordâncias foram em questões aprovadas. O banco pode ter falhas.
- **Deduplicação:** o agrupamento é em cadeia e não foi conferido à mão; questões diferentes podem ter sido descartadas.
- **Comentários:** os 32 comentários dos participantes não foram analisados.

## 9. Por onde continuar

Uma ordem possível, do mais barato ao mais trabalhoso:

1. Instalar, rodar os testes e gerar algumas questões de cada nível, resolvendo cada uma antes de ver o gabarito.
2. Testar a resolução antes do gabarito (7.2).
3. Comparar com um modelo maior que rode na mesma máquina (7.1) e com outro modelo como avaliador.
4. Corrigir o prompt e o limite de nota do Critic (7.4).
5. Criar a reescrita iterativa (7.3).
6. Trocar os exemplos few-shot por questões classificadas por mais de uma pessoa, separadas por nível da Iniciação (7.5).
7. Fazer nova coleta com professores e com mais de um avaliador por questão (seção 5).

Mude uma coisa de cada vez, mantenha os mesmos objetivos sorteados entre as versões e audite às cegas. Assim dá para saber o que causou a diferença.

## 10. Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `Não foi possível conectar ao LM Studio` | Abra o LM Studio e inicie o servidor local na porta 1234. |
| `O LM Studio não reconhece o modelo` | Copie para `MODEL_NAME` o `id` mostrado na própria mensagem. |
| `resposta truncada em max_tokens` | Confira se o contexto do modelo está em 16384 ou mais; se estiver, aumente `MAX_TOKENS`. |
| `timeout` | O modelo está lento. Feche outros programas que usem a placa ou aumente `TIMEOUT_SEGUNDOS`. |
| `UnicodeEncodeError` | Rode `$env:PYTHONIOENCODING = "utf-8"` antes do comando. |
| `AttributeError` na página depois de editar o código | Reinicie o servidor; o Streamlit não recarrega os módulos importados. |
| Página presa em "Connecting..." pelo ngrok | Abra a aplicação a partir da pasta `servidor/`, para o Streamlit ler `servidor/.streamlit/config.toml`. |
| Questão reprovada por "alternativas idênticas" | É a reprovação mais comum. O sistema tenta de novo até três vezes; se persistir, mude os objetivos. |
