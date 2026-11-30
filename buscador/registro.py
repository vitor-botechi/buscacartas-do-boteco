"""Registros de diagnóstico em debug/ (navegador.txt, lista.txt): texto simples, uma linha por passo,
para quem tiver um problema mandar o arquivo. Só lojas, endereços, nomes de cartas e tempos: nada da
pessoa. O arquivo recomeça do zero quando passa de REGISTRO_MAX."""

import os
import platform
import threading
import time

from buscador.config import app_dir

REGISTRO_MAX = 256 * 1024


class Registro:
    """Anota linhas num arquivo de debug/. caminho: nome do arquivo (vai para a pasta debug/ do programa)
    ou caminho completo. Cada vez que o programa abre, a primeira linha anotada vem depois de um
    cabeçalho com a versão, a data e o sistema. Erro ao gravar nunca atrapalha o programa."""

    def __init__(self, caminho):
        if not os.path.dirname(caminho):
            caminho = os.path.join(app_dir(), "debug", caminho)
        self._caminho = caminho
        self._lock = threading.Lock()
        self._comecou = False

    def __call__(self, texto):
        with self._lock:
            try:
                if not self._comecou:
                    self._comecou = True
                    os.makedirs(os.path.dirname(self._caminho), exist_ok=True)
                    grande = os.path.exists(self._caminho) and os.path.getsize(self._caminho) > REGISTRO_MAX
                    from buscador import __version__
                    with open(self._caminho, "w" if grande else "a", encoding="utf-8") as f:
                        f.write(f"\n=== BuscaCartas {__version__} | {time.strftime('%d/%m/%Y %H:%M:%S')} | "
                                f"{platform.platform()} ===\n")
                with open(self._caminho, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} {texto}\n")
            except OSError:
                pass
