"""
database.py — Camada de banco de dados (SQLite local) pronta para rodar local
e também servir como base de uma API (FastAPI / Flask).

Tabelas:
- parceiros: dados da loja/parceiro exibidos no cabeçalho.
- produtos: catálogo de colchões, bases box e estofados (com preço unitário).
- pedidos: cabeçalho dos pedidos criados (número único, loja, status, obs, total_congelado).
- pedido_itens: itens de cada pedido com preço congelado no momento do envio.
- inventarios: fechamentos de acerto com a indústria (período, total_acerto, data).
- inventario_itens: detalhe por produto (pedido - contado = vendido -> valor_acerto).

Uso local:
    from database import Database
    db = Database()  # cria/abre sistema_pedidos.db
    db.init_db(seed=True)

Uso via API (FastAPI/Flask):
    - Basta instanciar Database("caminho/do/banco.db") no backend.
    - Os métodos já retornam dicionários/listas prontos para JSON.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "sistema_pedidos.db"

PARCEIRO_SEED = {
    "nome": "Du'sono Colchões e Estofados",
    "cnpj": "00.000.000/0001-00",
    "endereco": "Av. Principal, 123 — Centro",
    "telefone": "(62) 0000-0000",
    "cidade": "Palmeiras de Goiás",
    "estado": "GO",
    "responsavel": "Responsável não informado",
}

PRODUTOS_SEED = [
    {
        "codigo": "COL-QUEEN-01",
        "descricao": "Colchão Queen Molas Ensacadas",
        "categoria": "Colchões",
        "preco": 1890.00,
        "estoque": "Pronta entrega",
        "imagem": "col_queen_01.png",
        "detalhes": "Molas ensacadas individualmente, tampo em malha fria, suporte até 130 kg por pessoa.",
    },
    {
        "codigo": "COL-CASAL-D33",
        "descricao": "Colchão Casal Espuma D33",
        "categoria": "Colchões",
        "preco": 1150.00,
        "estoque": "Pronta entrega",
        "imagem": "col_casal_d33.png",
        "detalhes": "Espuma selada D33 de alta densidade, tecido antiderrapante e tratamento antiácaro.",
    },
    {
        "codigo": "COL-SOLT-04",
        "descricao": "Colchão Solteiro Ortopédico",
        "categoria": "Colchões",
        "preco": 790.00,
        "estoque": "Sob encomenda",
        "imagem": "col_solt_04.png",
        "detalhes": "Estrutura ortopédica firme para alinhamento da coluna, revestimento bordado.",
    },
    {
        "codigo": "COL-KING-02",
        "descricao": "Colchão King Viscoelástico",
        "categoria": "Colchões",
        "preco": 2490.00,
        "estoque": "Pronta entrega",
        "imagem": "col_king_02.png",
        "detalhes": "Camada viscoelástica que alivia pontos de pressão, pillow top duplo.",
    },
    {
        "codigo": "BOX-QUEEN-01",
        "descricao": "Base Box Queen Suede",
        "categoria": "Bases Box",
        "preco": 680.00,
        "estoque": "Pronta entrega",
        "imagem": "box_queen_01.png",
        "detalhes": "Madeira de reflorestamento tratada, revestimento suede e pés rosqueáveis.",
    },
    {
        "codigo": "EST-SOFA-03",
        "descricao": "Estofado Retrátil 3 Lugares",
        "categoria": "Estofados",
        "preco": 2950.00,
        "estoque": "Sob encomenda",
        "imagem": "est_sofa_03.png",
        "detalhes": "Assentos retráteis com molas bonnel, encosto reclinável e tecido veludo.",
    },
]


class Database:
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self, seed: bool = True) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS parceiros (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    cnpj TEXT NOT NULL UNIQUE,
                    endereco TEXT DEFAULT '',
                    telefone TEXT DEFAULT '',
                    cidade TEXT DEFAULT '',
                    estado TEXT DEFAULT '',
                    responsavel TEXT DEFAULT '',
                    atualizado_em TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS produtos (
                    codigo TEXT PRIMARY KEY,
                    descricao TEXT NOT NULL,
                    categoria TEXT NOT NULL DEFAULT 'Geral',
                    preco REAL NOT NULL DEFAULT 0.0,
                    estoque TEXT NOT NULL DEFAULT 'Pronta entrega',
                    imagem TEXT DEFAULT '',
                    detalhes TEXT DEFAULT '',
                    ativo INTEGER NOT NULL DEFAULT 1,
                    atualizado_em TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS pedidos (
                    numero TEXT PRIMARY KEY,
                    loja_cnpj TEXT DEFAULT '',
                    loja_nome TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Em análise',
                    obs TEXT DEFAULT '',
                    total_congelado REAL NOT NULL DEFAULT 0.0,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (loja_cnpj) REFERENCES parceiros(cnpj) ON UPDATE CASCADE ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS pedido_itens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pedido_numero TEXT NOT NULL,
                    codigo TEXT NOT NULL,
                    descricao TEXT NOT NULL,
                    quantidade INTEGER NOT NULL CHECK(quantidade > 0),
                    preco_congelado REAL NOT NULL DEFAULT 0.0,
                    subtotal REAL NOT NULL DEFAULT 0.0,
                    FOREIGN KEY (pedido_numero) REFERENCES pedidos(numero) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS inventarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    periodo TEXT NOT NULL,
                    loja_cnpj TEXT DEFAULT '',
                    total_acerto REAL NOT NULL DEFAULT 0.0,
                    fechado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inventario_itens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    inventario_id INTEGER NOT NULL,
                    codigo TEXT NOT NULL,
                    descricao TEXT NOT NULL,
                    qtd_pedida INTEGER NOT NULL DEFAULT 0,
                    qtd_contada INTEGER NOT NULL DEFAULT 0,
                    qtd_vendida INTEGER NOT NULL DEFAULT 0,
                    preco_acerto REAL NOT NULL DEFAULT 0.0,
                    valor_acerto REAL NOT NULL DEFAULT 0.0,
                    FOREIGN KEY (inventario_id) REFERENCES inventarios(id) ON DELETE CASCADE
                );
                """
            )
            if seed:
                self._seed_if_empty(conn)

    def _seed_if_empty(self, conn: sqlite3.Connection) -> None:
        agora = datetime.now().strftime("%d/%m/%Y %H:%M")
        qtd_parceiros = conn.execute("SELECT COUNT(*) FROM parceiros").fetchone()[0]
        if qtd_parceiros == 0:
            conn.execute(
                """
                INSERT INTO parceiros (nome, cnpj, endereco, telefone, cidade, estado, responsavel, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    PARCEIRO_SEED["nome"],
                    PARCEIRO_SEED["cnpj"],
                    PARCEIRO_SEED["endereco"],
                    PARCEIRO_SEED["telefone"],
                    PARCEIRO_SEED["cidade"],
                    PARCEIRO_SEED["estado"],
                    PARCEIRO_SEED["responsavel"],
                    agora,
                ),
            )

        qtd_produtos = conn.execute("SELECT COUNT(*) FROM produtos").fetchone()[0]
        if qtd_produtos == 0:
            conn.executemany(
                """
                INSERT INTO produtos (codigo, descricao, categoria, preco, estoque, imagem, detalhes, ativo, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                [
                    (
                        p["codigo"],
                        p["descricao"],
                        p["categoria"],
                        float(p["preco"]),
                        p["estoque"],
                        p["imagem"],
                        p["detalhes"],
                        agora,
                    )
                    for p in PRODUTOS_SEED
                ],
            )

    # --- PARCEIRO ---
    def obter_parceiro(self, cnpj: str | None = None) -> dict[str, Any]:
        with self._connect() as conn:
            if cnpj:
                row = conn.execute("SELECT * FROM parceiros WHERE cnpj = ?", (cnpj,)).fetchone()
            else:
                row = conn.execute("SELECT * FROM parceiros ORDER BY id ASC LIMIT 1").fetchone()
            return dict(row) if row else {}

    # --- PRODUTOS ---
    def listar_produtos(self, q: str = "", categoria: str = "", ordem: str = "") -> list[dict[str, Any]]:
        sql = "SELECT codigo, descricao, categoria, preco, estoque, imagem, detalhes FROM produtos WHERE ativo = 1"
        params: list[Any] = []

        if categoria and categoria != "Todas":
            sql += " AND categoria = ?"
            params.append(categoria)

        if q:
            termo = f"%{q.strip().lower()}%"
            sql += " AND (LOWER(codigo) LIKE ? OR LOWER(descricao) LIKE ? OR LOWER(categoria) LIKE ?)"
            params.extend([termo, termo, termo])

        if ordem == "Menor preço":
            sql += " ORDER BY preco ASC"
        elif ordem == "Maior preço":
            sql += " ORDER BY preco DESC"
        elif ordem == "Nome (A–Z)":
            sql += " ORDER BY descricao ASC"
        else:
            sql += " ORDER BY codigo ASC"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def obter_produto(self, codigo: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT codigo, descricao, categoria, preco, estoque, imagem, detalhes FROM produtos WHERE codigo = ?",
                (codigo.strip().upper(),),
            ).fetchone()
            return dict(row) if row else None

    # --- PEDIDOS ---
    def _gerar_numero_pedido(self, conn: sqlite3.Connection) -> str:
        prefixo = f"PED-{datetime.now().strftime('%Y%m%d')}-"
        row = conn.execute(
            "SELECT numero FROM pedidos WHERE numero LIKE ? ORDER BY numero DESC LIMIT 1",
            (f"{prefixo}%",),
        ).fetchone()
        if row:
            seq = int(row["numero"].rsplit("-", 1)[-1]) + 1
        else:
            seq = 1
        return f"{prefixo}{seq:03d}"

    def criar_pedido(self, payload: dict[str, Any]) -> dict[str, Any]:
        itens_entrada = payload.get("itens") or []
        if not itens_entrada:
            raise ValueError("O pedido precisa ter pelo menos um item.")

        loja = payload.get("loja") or {}
        loja_cnpj = (payload.get("loja_cnpj") or loja.get("cnpj") or "").strip() or None
        loja_nome = (payload.get("loja_nome") or loja.get("nome") or "").strip()
        obs = (payload.get("obs") or "").strip()
        status = (payload.get("status") or "Em análise").strip()
        criado_em = datetime.now().strftime("%d/%m/%Y %H:%M")

        with self._connect() as conn:
            numero = (payload.get("numero") or "").strip() or self._gerar_numero_pedido(conn)

            itens_congelados: list[dict[str, Any]] = []
            total_congelado = 0.0

            for item in itens_entrada:
                codigo = str(item.get("codigo", "")).strip().upper()
                if not codigo:
                    continue
                qtd = int(item.get("quantidade", 1))
                prod = conn.execute(
                    "SELECT descricao, preco FROM produtos WHERE codigo = ?",
                    (codigo,),
                ).fetchone()

                if prod:
                    descricao = prod["descricao"]
                    preco_congelado = float(prod["preco"])
                else:
                    descricao = str(item.get("descricao") or "Item avulso")
                    preco_congelado = float(item.get("preco_congelado", 0.0))

                subtotal = qtd * preco_congelado
                total_congelado += subtotal
                itens_congelados.append(
                    {
                        "codigo": codigo,
                        "descricao": descricao,
                        "quantidade": qtd,
                        "preco_congelado": preco_congelado,
                        "subtotal": subtotal,
                    }
                )

            if not itens_congelados:
                raise ValueError("Nenhum item válido informado para o pedido.")

            conn.execute(
                """
                INSERT INTO pedidos (numero, loja_cnpj, loja_nome, status, obs, total_congelado, criado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (numero, loja_cnpj, loja_nome, status, obs, total_congelado, criado_em),
            )
            conn.executemany(
                """
                INSERT INTO pedido_itens (pedido_numero, codigo, descricao, quantidade, preco_congelado, subtotal)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        numero,
                        i["codigo"],
                        i["descricao"],
                        i["quantidade"],
                        i["preco_congelado"],
                        i["subtotal"],
                    )
                    for i in itens_congelados
                ],
            )

            return {
                "numero": numero,
                "loja": {"cnpj": loja_cnpj or "", "nome": loja_nome},
                "status": status,
                "obs": obs,
                "total_congelado": total_congelado,
                "criado_em": criado_em,
                "itens": itens_congelados,
            }

    def listar_pedidos(self, status: str = "", q: str = "") -> list[dict[str, Any]]:
        sql = "SELECT * FROM pedidos WHERE 1=1"
        params: list[Any] = []

        if status and status != "Todos":
            sql += " AND status = ?"
            params.append(status)

        with self._connect() as conn:
            rows = conn.execute(sql + " ORDER BY numero DESC", params).fetchall()
            pedidos: list[dict[str, Any]] = []
            termo = q.strip().lower()

            for r in rows:
                itens_rows = conn.execute(
                    "SELECT codigo, descricao, quantidade, preco_congelado, subtotal FROM pedido_itens WHERE pedido_numero = ?",
                    (r["numero"],),
                ).fetchall()
                itens = [dict(ir) for ir in itens_rows]

                if termo:
                    alvo = " ".join(
                        [r["numero"], r["obs"] or "", *(i["codigo"] for i in itens)]
                    ).lower()
                    if termo not in alvo:
                        continue

                pedidos.append(
                    {
                        "numero": r["numero"],
                        "loja": {"cnpj": r["loja_cnpj"] or "", "nome": r["loja_nome"] or ""},
                        "status": r["status"],
                        "obs": r["obs"] or "",
                        "total_congelado": float(r["total_congelado"]),
                        "criado_em": r["criado_em"],
                        "itens": itens,
                    }
                )
            return pedidos

    # --- INVENTÁRIO / ACERTO COM A INDÚSTRIA ---
    def obter_saldo_inventario(self) -> list[dict[str, Any]]:
        """Agrega o total pedido por produto para conferência contra a contagem física."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    pi.codigo,
                    MAX(pi.descricao) AS descricao,
                    SUM(pi.quantidade) AS qtd_pedida,
                    COALESCE(p.preco, MAX(pi.preco_congelado), 0.0) AS preco_acerto
                FROM pedido_itens pi
                LEFT JOIN produtos p ON p.codigo = pi.codigo
                GROUP BY pi.codigo
                ORDER BY pi.codigo ASC
                """
            ).fetchall()
            return [
                {
                    "codigo": r["codigo"],
                    "descricao": r["descricao"],
                    "qtd_pedida": int(r["qtd_pedida"]),
                    "qtd_contada": 0,
                    "preco_acerto": float(r["preco_acerto"]),
                }
                for r in rows
            ]

    def fechar_inventario(self, payload: dict[str, Any]) -> dict[str, Any]:
        periodo = (payload.get("periodo") or datetime.now().strftime("%m/%Y")).strip()
        loja_cnpj = (payload.get("loja_cnpj") or "").strip()
        itens = payload.get("itens") or []
        fechado_em = datetime.now().strftime("%d/%m/%Y %H:%M")

        itens_proc = []
        total_acerto = 0.0
        for i in itens:
            qtd_pedida = int(i.get("qtd_pedida", 0))
            qtd_contada = int(i.get("qtd_contada", 0))
            qtd_vendida = max(0, qtd_pedida - qtd_contada)
            preco = float(i.get("preco_acerto", 0.0))
            valor = qtd_vendida * preco
            total_acerto += valor
            itens_proc.append(
                {
                    "codigo": str(i.get("codigo", "")).strip().upper(),
                    "descricao": str(i.get("descricao", "")).strip(),
                    "qtd_pedida": qtd_pedida,
                    "qtd_contada": qtd_contada,
                    "qtd_vendida": qtd_vendida,
                    "preco_acerto": preco,
                    "valor_acerto": valor,
                }
            )

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO inventarios (periodo, loja_cnpj, total_acerto, fechado_em)
                VALUES (?, ?, ?, ?)
                """,
                (periodo, loja_cnpj, total_acerto, fechado_em),
            )
            inv_id = cur.lastrowid
            conn.executemany(
                """
                INSERT INTO inventario_itens (
                    inventario_id, codigo, descricao, qtd_pedida, qtd_contada,
                    qtd_vendida, preco_acerto, valor_acerto
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        inv_id,
                        i["codigo"],
                        i["descricao"],
                        i["qtd_pedida"],
                        i["qtd_contada"],
                        i["qtd_vendida"],
                        i["preco_acerto"],
                        i["valor_acerto"],
                    )
                    for i in itens_proc
                ],
            )

        return {
            "id": inv_id,
            "periodo": periodo,
            "total_acerto": total_acerto,
            "fechado_em": fechado_em,
            "itens": itens_proc,
        }


if __name__ == "__main__":
    db = Database()
    db.init_db(seed=True)
    print(f"Banco de dados pronto em: {db.db_path}")
