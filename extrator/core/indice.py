import logging
import os
import sqlite3
import sys
import threading
import time
from collections.abc import Iterable
from pathlib import Path

log = logging.getLogger(__name__)

VERSAO = 3
_BITS_PAGINA = 20


def pasta_dados() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    pasta = base / "ExtratorPapeletas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def chave(caminho: Path | str) -> str:
    return os.path.normcase(os.path.abspath(caminho))


class Indice:
    def __init__(self, caminho: Path | None = None):
        self.caminho = Path(caminho) if caminho else pasta_dados() / "indice.db"
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._trava = threading.Lock()
        self._con = sqlite3.connect(self.caminho, check_same_thread=False, timeout=30, isolation_level=None)
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._migrar()

    def _migrar(self) -> None:
        with self._trava:
            versao = self._con.execute("PRAGMA user_version").fetchone()[0]
            if versao < 1:
                self._con.executescript(
                    """
                    BEGIN;
                    CREATE TABLE IF NOT EXISTS arquivos(
                        id INTEGER PRIMARY KEY,
                        caminho TEXT NOT NULL UNIQUE,
                        tamanho INTEGER NOT NULL,
                        mtime_ns INTEGER NOT NULL,
                        total_paginas INTEGER NOT NULL,
                        indexado_em REAL NOT NULL
                    );
                    CREATE VIRTUAL TABLE IF NOT EXISTS paginas_fts USING fts5(
                        texto, arquivo_id UNINDEXED, pagina UNINDEXED,
                        tokenize='unicode61 remove_diacritics 2'
                    );
                    PRAGMA user_version=1;
                    COMMIT;
                    """
                )
                versao = 1
            if versao < 2:
                self._con.execute("BEGIN IMMEDIATE")
                self._con.execute("ALTER TABLE arquivos ADD COLUMN sem_texto INTEGER NOT NULL DEFAULT 0")
                for (aid,) in self._con.execute("SELECT id FROM arquivos").fetchall():
                    ini = aid << _BITS_PAGINA
                    n = self._con.execute(
                        "SELECT COUNT(*) FROM paginas_fts WHERE rowid BETWEEN ? AND ? AND trim(texto) = ''",
                        (ini, ini + (1 << _BITS_PAGINA) - 1),
                    ).fetchone()[0]
                    self._con.execute("UPDATE arquivos SET sem_texto=? WHERE id=?", (n, aid))
                self._con.execute("PRAGMA user_version=2")
                self._con.execute("COMMIT")
                versao = 2
            if versao < 3:
                self._con.execute("BEGIN IMMEDIATE")
                self._con.execute("ALTER TABLE arquivos ADD COLUMN completo INTEGER NOT NULL DEFAULT 1")
                self._con.execute("PRAGMA user_version=3")
                self._con.execute("COMMIT")

    def fechar(self) -> None:
        with self._trava:
            self._con.close()

    def localizar(self, caminho: Path, tamanho: int, mtime_ns: int, com_ocr: bool = False) -> int | None:
        with self._trava:
            linha = self._con.execute(
                "SELECT id, sem_texto FROM arquivos WHERE caminho=? AND tamanho=? AND mtime_ns=? AND completo=1",
                (chave(caminho), tamanho, mtime_ns),
            ).fetchone()
        if not linha or (com_ocr and linha[1] > 0):
            return None
        return linha[0]

    def prefixo(self, caminho: Path, tamanho: int, mtime_ns: int, com_ocr: bool = False) -> list[str]:
        with self._trava:
            linha = self._con.execute(
                "SELECT id, sem_texto FROM arquivos WHERE caminho=? AND tamanho=? AND mtime_ns=? AND completo=0",
                (chave(caminho), tamanho, mtime_ns),
            ).fetchone()
        if not linha or (com_ocr and linha[1] > 0):
            return []
        return self.textos(linha[0])

    def textos(self, arquivo_id: int) -> list[str]:
        ini = arquivo_id << _BITS_PAGINA
        with self._trava:
            linhas = self._con.execute(
                "SELECT texto FROM paginas_fts WHERE rowid BETWEEN ? AND ? ORDER BY rowid",
                (ini, ini + (1 << _BITS_PAGINA) - 1),
            ).fetchall()
        return [t for (t,) in linhas]

    def _apagar(self, arquivo_id: int) -> None:
        ini = arquivo_id << _BITS_PAGINA
        self._con.execute("DELETE FROM paginas_fts WHERE rowid BETWEEN ? AND ?", (ini, ini + (1 << _BITS_PAGINA) - 1))
        self._con.execute("DELETE FROM arquivos WHERE id=?", (arquivo_id,))

    def gravar(
        self, caminho: Path, tamanho: int, mtime_ns: int, textos: list[str], sem_texto: int = 0, completo: bool = True
    ) -> int:
        if len(textos) >= 1 << _BITS_PAGINA:
            raise ValueError("Arquivo com páginas demais para o índice.")
        k = chave(caminho)
        with self._trava:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                antigo = self._con.execute("SELECT id FROM arquivos WHERE caminho=?", (k,)).fetchone()
                if antigo:
                    self._apagar(antigo[0])
                cur = self._con.execute(
                    "INSERT INTO arquivos(caminho, tamanho, mtime_ns, total_paginas, indexado_em, sem_texto, completo) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (k, tamanho, mtime_ns, len(textos), time.time(), sem_texto, int(completo)),
                )
                aid = cur.lastrowid
                base = aid << _BITS_PAGINA
                self._con.executemany(
                    "INSERT INTO paginas_fts(rowid, texto, arquivo_id, pagina) VALUES (?,?,?,?)",
                    ((base + i, t, aid, i) for i, t in enumerate(textos)),
                )
                self._con.execute("COMMIT")
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
        return aid

    def buscar_termo(self, termo: str) -> list[tuple[str, int]]:
        frase = '"' + termo.replace('"', '""') + '"'
        with self._trava:
            linhas = self._con.execute(
                "SELECT a.caminho, p.pagina FROM paginas_fts p JOIN arquivos a ON a.id = p.arquivo_id "
                "WHERE paginas_fts MATCH ? ORDER BY a.caminho, p.pagina",
                (frase,),
            ).fetchall()
        return [(c, int(p)) for c, p in linhas]

    def limpar_orfaos(self, existe=os.path.exists) -> int:
        with self._trava:
            linhas = self._con.execute("SELECT id, caminho FROM arquivos").fetchall()
        orfaos = [aid for aid, c in linhas if not existe(c)]
        if orfaos:
            with self._trava:
                self._con.execute("BEGIN IMMEDIATE")
                for aid in orfaos:
                    self._apagar(aid)
                self._con.execute("COMMIT")
                self._con.execute("INSERT INTO paginas_fts(paginas_fts) VALUES('optimize')")
            log.info("Índice: %d entradas órfãs removidas", len(orfaos))
        return len(orfaos)

    def estatisticas(self) -> dict:
        with self._trava:
            arquivos, paginas = self._con.execute(
                "SELECT COUNT(*), COALESCE(SUM(total_paginas), 0) FROM arquivos"
            ).fetchone()
        tamanho = sum(p.stat().st_size for p in self.caminho.parent.glob(self.caminho.name + "*") if p.is_file())
        return {"arquivos": arquivos, "paginas": paginas, "bytes": tamanho}

    def indexados(self, itens: Iterable[tuple[Path, int, int]], com_ocr: bool = False) -> set[str]:
        return {chave(c) for c, t, m in itens if self.localizar(c, t, m, com_ocr) is not None}
