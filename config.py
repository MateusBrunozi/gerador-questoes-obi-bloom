"""Configuração central do gerador. Um lugar só para tudo que muda entre experimentos."""

from __future__ import annotations

# ── LM Studio ────────────────────────────────────────────────────────
LM_STUDIO_URL = "http://localhost:1234/v1/chat/completions"
# O identificador precisa ser exatamente o que o LM Studio expõe em /v1/models.
# Versões recentes usam o prefixo do publicador ("google/gemma-3-4b"); nomes
# antigos como "gemma-3-4b" passaram a ser recusados com "Invalid model
# identifier". A barra lateral da interface lista os modelos carregados.
MODEL_NAME    = "google/gemma-3-4b"

# ── Parâmetros de geração ────────────────────────────────────────────
# Cheng et al. (2025), Apêndice A.5, usam temperatura 0.7 em todos os modelos.
# Mantido igual para que a comparação com o artigo seja legítima.
TEMPERATURE = 0.7

# O prompt com 5 exemplos few-shot chega a ~4.000 tokens; a saída JSON completa
# (design thought + contexto + 5 alternativas + justificativa) passa de 1.200.
# 2048 truncava silenciosamente e o erro aparecia disfarçado de "JSON inválido".
MAX_TOKENS = 4096

# Era 180 e estourava quando duas pessoas geravam ao mesmo tempo: a disputa
# pelo cache do modelo derrubava a velocidade para ~8,8 tokens/s, e uma
# resposta de ~1.400 tokens passava de 160 s só gerando (log de 28/10/2026).
# Com a fila de geração (fila.py) a concorrência deixou de existir, mas a
# folga aqui é de graça — e cobre uma máquina mais lenta que a de teste.
TIMEOUT_SEGUNDOS = 420

# Tamanho de contexto configurado NO LM STUDIO para o modelo carregado.
# Serve só para o teste_offline.py avisar quando prompt + resposta não cabem.
# O LM Studio costuma vir com 4096 por padrão, valor insuficiente aqui: o
# maior prompt passa de 5.000 tokens antes mesmo da resposta.
CONTEXTO_MODELO = 16384

# Quantas vezes tentar de novo quando a resposta vem truncada, malformada
# ou reprovada pelo validador.
MAX_TENTATIVAS = 3

# ── Few-shot ─────────────────────────────────────────────────────────
# Número máximo de exemplos por nível injetados no prompt.
N_EXEMPLOS = 5

# ── Validação ────────────────────────────────────────────────────────
# Similaridade máxima tolerada entre o contexto gerado e o contexto de um
# exemplo few-shot. Acima disso, a questão é tratada como cópia do exemplo.
LIMIAR_SIMILARIDADE = 0.60

# ── Saída ────────────────────────────────────────────────────────────
PASTA_SAIDA = "questoes_geradas"

# ── Questão fixa da coleta (âncora comum) ────────────────────────────
# O nível Lembrar não é gerado pelos participantes: todos avaliam ESTA
# mesma questão, já pronta. A razão é metodológica — se cada pessoa avalia
# só questões que ela mesma gerou, não há duas avaliações do mesmo objeto e
# não dá para medir concordância entre avaliadores. A questão fixa é o
# único item que todo mundo pontua, e é ela que permite comparar
# julgamentos (e separar "a questão é ruim" de "esse avaliador é severo").
#
# Arquivo dentro de PASTA_SAIDA. Se for trocado, troque aqui: o seletor da
# aba de feedback e o teste offline leem este nome.
# Trocada em 10/11/2026. A anterior (questao_lembrar_20260826-122204.json,
# "casas para pintar") tinha o GABARITO ERRADO: a conta dá 3×3 = 9, que é a
# alternativa C, e o campo apontava B. A própria justificativa gerada dizia
# "C - 9. Correto." O validador estrutural aprovou, porque ele confere se o
# gabarito existe entre as alternativas, não se é o certo — exatamente o
# limite que motiva a curadoria humana da seção 5.4 do relatório. Ela foi
# preservada em _casos_teste/questao_gabarito_trocado.json como evidência
# desse modo de falha.
#
# A substituta foi escolhida por um critério fixado ANTES de gerar: entre as
# questões produzidas, a PRIMEIRA que passasse na verificação manual de
# gabarito e solucionabilidade. Escolher "a melhor" entre várias deixaria a
# âncora acima do que o sistema produz tipicamente, e é ela que todos os
# participantes pontuam.
QUESTAO_FIXA = "questao_lembrar_20261110-193751.json"

# Nível que a questão fixa cobre. A ferramenta continua gerando este nível
# normalmente — a restrição é do roteiro, não do sistema: o participante é
# instruído a gerar os outros quatro, já que este item já está pronto.
NIVEL_FIXO = "lembrar"

# ── Critic / LLM-as-a-Judge ──────────────────────────────────────────
# Modelo que julga. None = o mesmo que gerou (autoavaliação, seção 5.4 do
# relatório). Preencha com outro modelo para fazer validação cruzada.
MODELO_JUIZ = None

# Cheng et al. mantêm 0.7 em todas as chamadas, inclusive nas de avaliação;
# a variância entre amostras é justamente o que a votação majoritária explora.
TEMPERATURA_JUIZ = 0.7

# A avaliação escreve resolução passo a passo + 10 justificativas, então precisa
# de mais espaço de saída do que a geração.
MAX_TOKENS_JUIZ = 4096

# Avaliações independentes por questão, fundidas por voto majoritário
# (self-consistency do EQGEVAL). Cheng usa 5, e a bateria final do TCC também:
# é o número que a metodologia declara (seção do Critic e da análise dos
# dados). Era 3 durante o desenvolvimento, para reduzir o custo de rodar local.
N_AMOSTRAS_JUIZ = 5
