"""
Fila de geração — uma questão por vez, por todo o servidor.

POR QUE EXISTE
Dois participantes gerando ao mesmo tempo derrubavam a geração. O log do
LM Studio de 28/10/2026 mostra o mecanismo:

    n_slots = 4, n_ctx_slot = 8192, kv_unified = 'true'
    W decode: failed to find a memory slot for batch of size 1916
    W srv decode: failed to find free space in the KV cache, retrying with
                  smaller batch size...

Com três pedidos simultâneos o cache de chave-valor do modelo não cabia, e o
servidor passava a reprocessar em lotes cada vez menores. A geração não
quebrava: ela ficava **lenta demais**. As 28 medições do log dão de 7,8 a 9,6
tokens/s (mediana 8,8) — contra algo em torno de 40 t/s com um pedido só.

A conta fecha com o sintoma: uma resposta típica tem ~1.200 a 1.500 tokens,
o que a 8,8 t/s leva de 137 a 171 segundos, mais o processamento do prompt.
O `config.TIMEOUT_SEGUNDOS` era 180. Daí o "deu erro".

E havia um agravante: timeout levanta `ErroLLM`, que é recuperável, então o
gerador tentava de novo — até três vezes. Cada nova tentativa entrava na fila
do LM Studio enquanto a anterior ainda rodava lá dentro, piorando a
concorrência que causou o problema.

A SOLUÇÃO
Serializar. Uma geração por vez, as outras esperam. Não é desperdício: dois
pedidos simultâneos num modelo local não rodam em paralelo de verdade — eles
disputam a mesma GPU e o mesmo cache, e as duas pessoas esperam MAIS do que
esperariam em fila. Serializado, cada um leva ~30 s e o segundo recebe a dele
em ~60 s, em vez de os dois travarem em 170 s e estourarem o tempo.

O `threading.Lock` basta porque o Streamlit atende todas as sessões no mesmo
processo, em threads. Se um dia o servidor rodar em vários processos, isto
precisa virar um lock de verdade (arquivo ou Redis).
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

# Tempo máximo que alguém espera na fila antes de desistir. Generoso de
# propósito: o custo de esperar é uma barra girando, e o de desistir cedo é a
# pessoa achar que a ferramenta quebrou.
ESPERA_MAXIMA_SEGUNDOS = 600

_turno = threading.Lock()
_contagem = threading.Lock()
_na_fila = 0


class FilaCheia(Exception):
    """Ninguém conseguiu a vez dentro de `ESPERA_MAXIMA_SEGUNDOS`."""


def quantos_na_frente() -> int:
    """Quantos pedidos estão esperando ou em execução neste instante."""
    with _contagem:
        return _na_fila


@contextmanager
def vez(espera_maxima: float = ESPERA_MAXIMA_SEGUNDOS):
    """
    Segura o lugar na fila e só devolve o controle quando for a vez.

    Uso:
        with fila.vez():
            resultado = gerador.gerar_questao(objetivos)

    O contador sobe ANTES de tentar o lock e desce no fim, no `finally`: é ele
    que permite dizer à pessoa quantas estão na frente, e uma exceção no meio
    da geração não pode deixar a fila contando um fantasma para sempre.
    """
    global _na_fila
    with _contagem:
        _na_fila += 1
    try:
        if not _turno.acquire(timeout=espera_maxima):
            raise FilaCheia(
                f"não foi possível gerar: a fila passou de "
                f"{int(espera_maxima / 60)} minutos de espera."
            )
        try:
            yield
        finally:
            _turno.release()
    finally:
        with _contagem:
            _na_fila -= 1
