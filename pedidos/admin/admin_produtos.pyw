import html
import math
import mimetypes
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin
import requests
from PySide6.QtCore import QMarginsF, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QPageLayout,
    QPageSize,
    QPixmap,
    QTextDocument,
)
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# --- IDENTIDADE VISUAL DU'SONO ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_BG_SOFT = "#F1F5F9"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#E2E8F0"
COLOR_GREEN = "#00A650"

API_BASE_URL_DEFAULT = os.getenv("DUSONO_API_BASE_URL", "http://127.0.0.1:8000")
API_PRODUTOS_ENDPOINT_DEFAULT = os.getenv("DUSONO_API_PRODUTOS_ENDPOINT", "/api/v1/produtos")
API_TIPOS_PRODUTO_ENDPOINT_DEFAULT = os.getenv(
    "DUSONO_API_TIPOS_PRODUTO_ENDPOINT", "/api/v1/produtos/tipos"
)

PRODUTOS_POR_PAGINA = 20  # 5 colunas x 4 linhas
COLUNAS_GRID = 5

CATEGORIAS_PRODUTO = [
    ("OURO", "Ouro"),
    ("PRATA", "Prata"),
    ("BRONZE", "Bronze"),
]

TIPOS_PADRAO_INICIAIS = [
    "Colchões de espuma",
    "Colchonetes",
    "Mantas",
    "Colchões molas ensacadas",
]


def _normalizar_categoria(valor: str | None) -> str:
    limpo = str(valor or "").strip().upper()
    if limpo == "BROZE":
        return "BRONZE"
    if limpo in ("OURO", "PRATA", "BRONZE"):
        return limpo
    return "PRATA"


def _normalizar_tipo_nome(valor: str | None) -> str:
    return " ".join(str(valor or "").strip().split())


def _to_float(valor, padrao: float = 0.0) -> float:
    if valor is None or valor == "":
        return padrao
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return padrao


def _fmt_brl(valor) -> str:
    return f"R$ {_to_float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_num_brl(valor) -> str:
    return f"{_to_float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _resolver_logo_path() -> Path | None:
    base_dir = Path(__file__).resolve().parent
    candidatos = (
        "../img/logo_dusono.png",
        "../img/logo_dusono.jpg",
        "../img/logo_dusono.jpeg",
        "img/logo_dusono.png",
        "img/logo_dusono.jpg",
    )
    for rel in candidatos:
        for root in (base_dir, base_dir.parent, Path.cwd()):
            cand = (root / rel).resolve()
            if cand.exists():
                return cand
    return None


def _resolver_placeholder_pixmap() -> QPixmap | None:
    base_dir = Path(__file__).resolve().parent
    candidatos = (
        "../img/sem_imagem.png",
        "../img/sem_imagem.jpg",
        "../img/sem_imagem.jpeg",
        "img/sem_imagem.png",
        "img/sem_imagem.jpg",
        "img/sem_imagem.jpeg",
    )
    for rel in candidatos:
        for root in (base_dir, base_dir.parent, Path.cwd()):
            cand = (root / rel).resolve()
            if cand.exists():
                pm = QPixmap(str(cand))
                if not pm.isNull():
                    return pm
    return None


def _carregar_pixmap_url(url: str | None, largura: int, altura: int, cache: dict) -> QPixmap:
    if url:
        chave = (url, largura, altura)
        if chave in cache:
            return cache[chave]
        try:
            resp = requests.get(url, timeout=4)
            if resp.status_code == 200 and resp.content:
                pm = QPixmap()
                if pm.loadFromData(resp.content):
                    scaled = pm.scaled(largura, altura, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    cache[chave] = scaled
                    return scaled
        except Exception:
            pass

    chave_ph = ("__PLACEHOLDER__", largura, altura)
    if chave_ph in cache:
        return cache[chave_ph]

    ph = _resolver_placeholder_pixmap()
    if ph is not None:
        scaled = ph.scaled(largura, altura, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        cache[chave_ph] = scaled
        return scaled

    vazio = QPixmap(largura, altura)
    vazio.fill(QColor(COLOR_BG_SOFT))
    cache[chave_ph] = vazio
    return vazio


def _cor_linha_pdf(categoria: str) -> str:
    cat = _normalizar_categoria(categoria)
    if cat == "OURO":
        return "#FFFF00"  # Amarelo
    if cat == "PRATA":
        return "#CBD5E1"  # Cinza
    if cat == "BRONZE":
        return "#D9A066"  # Marrom claro
    return "#FFFFFF"


def _gerar_html_relatorio_produtos(produtos: list[dict], filtro_resumo: str = "") -> str:
    logo_path = _resolver_logo_path()
    if logo_path is not None:
        logo_html = f'<img src="{logo_path.as_uri()}" height="54" />'
    else:
        logo_html = (
            f'<div style="font-size:24px;font-weight:900;color:{COLOR_PRIMARY};">'
            "Du'sono<br/><span style=\"font-size:9px;font-weight:600;color:#475569;\">"
            "COLCHÕES E ESTOFADOS</span></div>"
        )

    data_emissao = datetime.now().strftime("%d/%m/%Y %H:%M")

    ordem_cat = {"OURO": 0, "PRATA": 1, "BRONZE": 2}
    ordenados = sorted(
        produtos,
        key=lambda p: (
            _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome")).upper(),
            ordem_cat.get(_normalizar_categoria(p.get("categoria")), 9),
            str(p.get("nome") or "").upper(),
            str(p.get("codigo") or "").upper(),
        ),
    )

    grupos_html = []
    grupos: list[tuple[str, list[dict]]] = []
    mapa_grupos: dict[str, list[dict]] = {}
    for p in ordenados:
        tipo_rotulo = _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome")) or "SEM TIPO"
        chave = tipo_rotulo.upper()
        if chave not in mapa_grupos:
            mapa_grupos[chave] = []
            grupos.append((tipo_rotulo.upper(), mapa_grupos[chave]))
        mapa_grupos[chave].append(p)

    for tipo_titulo, itens in grupos:
        linhas_tipo = []
        for p in itens:
            codigo = html.escape(str(p.get("codigo") or ""))
            linha = _normalizar_categoria(p.get("categoria"))
            cor_linha = _cor_linha_pdf(linha)
            nome = html.escape(str(p.get("nome") or ""))
            medida = html.escape(str(p.get("medida") or p.get("descricao") or "—"))

            consignado = _to_float(p.get("preco_unitario"), 0.0)
            varejo = round(consignado * 1.5, 2)

            linhas_tipo.append(
                f"""
                <tr>
                    <td width="11%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:9px;">{codigo}</td>
                    <td width="10%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:9px; font-weight:700; background-color:{cor_linha};">{linha}</td>
                    <td width="34%" style="border:1px solid #000000; padding:3.5px 6px; text-align:left; font-size:9px;">{nome}</td>
                    <td width="21%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:8.5px;">{medida}</td>
                    <td width="12%" style="border:1px solid #000000; padding:3.5px 6px; text-align:right; font-size:9px;">{_fmt_num_brl(consignado)}</td>
                    <td width="12%" style="border:1px solid #000000; padding:3.5px 6px; text-align:right; font-size:9px; font-weight:700;">{_fmt_num_brl(varejo)}</td>
                </tr>
                """
            )

        grupos_html.append(
            f"""
            <table width="100%" cellspacing="0" cellpadding="2" style="border-collapse:collapse; border:1.5px solid #000000; margin-bottom:10px;">
                <thead>
                    <tr>
                        <td colspan="6" style="border:1px solid #000000; background-color:#E2E8F0; color:#B91C1C; font-weight:800; font-size:9.5px; padding:4px 6px; text-transform:uppercase;">
                            {html.escape(tipo_titulo)}
                        </td>
                    </tr>
                    <tr style="background-color:#F1F5F9; font-weight:800; font-size:9px;">
                        <th width="11%" style="border:1px solid #000000; padding:4px; text-align:center;">CODIGO</th>
                        <th width="10%" style="border:1px solid #000000; padding:4px; text-align:center;">LINHA</th>
                        <th width="34%" style="border:1px solid #000000; padding:4px 6px; text-align:center;">DESCRICAO</th>
                        <th width="21%" style="border:1px solid #000000; padding:4px; text-align:center;">MEDIDA</th>
                        <th width="12%" style="border:1px solid #000000; padding:4px 5px; text-align:center;">CONSIGNADO</th>
                        <th width="12%" style="border:1px solid #000000; padding:4px 5px; text-align:center; background-color:#FFFF00;">VAREJO</th>
                    </tr>
                </thead>
                <tbody>
                    {"".join(linhas_tipo)}
                </tbody>
            </table>
            """
        )

    sub_filtro = f" | Filtro: {html.escape(filtro_resumo)}" if filtro_resumo else ""

    return f"""
    <html>
    <head>
        <meta charset="utf-8" />
    </head>
    <body style="font-family: Arial, Helvetica, sans-serif; color:#000000; margin:0; padding:0;">
        <table width="100%" cellspacing="0" cellpadding="5" style="border-collapse:collapse; border:1.5px solid #000000; margin-bottom:8px;">
            <tr>
                <td width="30%" valign="middle" style="padding:8px 10px; border-right:1px solid #000000;">
                    {logo_html}
                </td>
                <td width="70%" valign="middle" style="padding:8px 10px; font-size:10px;">
                    <div style="color:#B91C1C; font-weight:800; font-size:11px; margin-bottom:4px;">
                        TABELA GERAL DE PRODUTOS — DU'SONO
                    </div>
                    <div style="font-weight:700; color:#000000; font-size:9.5px;">
                        TRABALHAR NA CONDIÇÃO À VISTA / PARCELAMENTO EM ATÉ 5X
                    </div>
                    <div style="color:#475569; font-size:8.5px; margin-top:4px;">
                        Emitido em: {data_emissao} | Total: {len(ordenados)} produto(s){sub_filtro}
                    </div>
                </td>
            </tr>
        </table>
        {"".join(grupos_html)}
    </body>
    </html>
    """


class TiposProdutoDialog(QDialog):
    """Tabela CRUD para cadastrar, atualizar e deletar Tipos de produto."""

    def __init__(
        self,
        api_context_getter,
        endpoint_tipos: str = API_TIPOS_PRODUTO_ENDPOINT_DEFAULT,
        tipos_iniciais: list[dict] | None = None,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self._api_context_getter = api_context_getter
        self._endpoint_tipos = endpoint_tipos
        self._pode_editar = pode_editar
        self._tipos: list[dict] = [dict(t) for t in (tipos_iniciais or [])]
        self._id_em_edicao = None
        self.alterado = False

        self.setWindowTitle("Tipos de Produto — Cadastro, Atualização e Exclusão")
        self.resize(620, 460)
        self._build_ui()
        self._carregar_tipos()

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        headers = {"Content-Type": "application/json"}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {
            "url": urljoin(base_url.rstrip("/") + "/", self._endpoint_tipos.lstrip("/")),
            "headers": headers,
        }

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        lbl_tit = QLabel("Tabela de Tipos de Produto")
        lbl_tit.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 17px; font-weight: 700;")
        lbl_sub = QLabel("Ex.: Colchões de espuma, Colchonetes, Mantas. Clique numa linha para editar.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        layout.addWidget(lbl_tit)
        layout.addWidget(lbl_sub)

        if self._pode_editar:
            form_row = QHBoxLayout()
            form_row.setSpacing(8)

            self.input_nome = QLineEdit()
            self.input_nome.setPlaceholderText("Nome do tipo (ex.: Colchões de espuma)")
            self.input_nome.setMaxLength(80)

            self.chk_ativo = QCheckBox("Ativo")
            self.chk_ativo.setChecked(True)

            self.btn_salvar = QPushButton("Adicionar")
            self.btn_salvar.setCursor(QCursor(Qt.PointingHandCursor))
            self.btn_salvar.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {COLOR_PRIMARY};
                    color: {COLOR_WHITE};
                    border: none;
                    border-radius: 8px;
                    padding: 7px 14px;
                    font-weight: 700;
                }}
                QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
                """
            )
            self.btn_salvar.clicked.connect(self._salvar_tipo)

            self.btn_limpar = QPushButton("Limpar")
            self.btn_limpar.setCursor(QCursor(Qt.PointingHandCursor))
            self.btn_limpar.clicked.connect(self._limpar_formulario)

            form_row.addWidget(self.input_nome, 1)
            form_row.addWidget(self.chk_ativo)
            form_row.addWidget(self.btn_salvar)
            form_row.addWidget(self.btn_limpar)
            layout.addLayout(form_row)

        self.tabela = QTableWidget(0, 4)
        self.tabela.setHorizontalHeaderLabels(["ID", "Tipo", "Status", "Ações"])
        self.tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tabela.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tabela.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.cellClicked.connect(self._on_linha_clicada)
        layout.addWidget(self.tabela, 1)

        rodape = QHBoxLayout()
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px;")
        rodape.addWidget(self.lbl_status)
        rodape.addStretch()

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(self.accept)
        rodape.addWidget(btn_fechar)
        layout.addLayout(rodape)

    def _carregar_tipos(self):
        cfg = self._ctx()
        try:
            resp = requests.get(cfg["url"], headers=cfg["headers"], params={"todos": "1"}, timeout=6)
            if resp.status_code == 200:
                dados = resp.json()
                if isinstance(dados, dict):
                    brutos = dados.get("tipos") or dados.get("resultados") or dados.get("results") or []
                elif isinstance(dados, list):
                    brutos = dados
                else:
                    brutos = []
                self._tipos = [dict(x) for x in brutos if isinstance(x, dict)]
                self.lbl_status.setText(f"{len(self._tipos)} tipo(s) na API")
            else:
                self.lbl_status.setText(f"API HTTP {resp.status_code} — exibindo lista local")
        except Exception:
            self.lbl_status.setText("API indisponível — exibindo lista local")

        if not self._tipos:
            self._tipos = [
                {"id": idx + 1, "nome": nome, "ativo": True}
                for idx, nome in enumerate(TIPOS_PADRAO_INICIAIS)
            ]
        self._render_tabela()

    def _render_tabela(self):
        self.tabela.setRowCount(len(self._tipos))
        for row, t in enumerate(self._tipos):
            tid = t.get("id", row + 1)
            nome = _normalizar_tipo_nome(t.get("nome"))
            ativo = bool(t.get("ativo", True))

            self.tabela.setItem(row, 0, QTableWidgetItem(str(tid)))
            self.tabela.setItem(row, 1, QTableWidgetItem(nome))
            self.tabela.setItem(row, 2, QTableWidgetItem("Ativo" if ativo else "Inativo"))

            if self._pode_editar:
                btn_del = QPushButton("Deletar")
                btn_del.setCursor(QCursor(Qt.PointingHandCursor))
                btn_del.setStyleSheet(
                    "background-color: #FEE2E2; color: #B91C1C; border: 1px solid #FCA5A5; "
                    "border-radius: 6px; padding: 3px 10px; font-weight: 700; font-size: 11px;"
                )
                btn_del.clicked.connect(lambda _=False, item=t: self._deletar_tipo(item))
                self.tabela.setCellWidget(row, 3, btn_del)
            else:
                self.tabela.setItem(row, 3, QTableWidgetItem("—"))

    def _on_linha_clicada(self, row: int, _col: int):
        if not self._pode_editar or row < 0 or row >= len(self._tipos):
            return
        item = self._tipos[row]
        self._id_em_edicao = item.get("id")
        self.input_nome.setText(_normalizar_tipo_nome(item.get("nome")))
        self.chk_ativo.setChecked(bool(item.get("ativo", True)))
        self.btn_salvar.setText("Atualizar")

    def _limpar_formulario(self):
        self._id_em_edicao = None
        self.input_nome.clear()
        self.chk_ativo.setChecked(True)
        self.btn_salvar.setText("Adicionar")

    def _salvar_tipo(self):
        nome = _normalizar_tipo_nome(self.input_nome.text())
        if not nome:
            QMessageBox.warning(self, "Campo obrigatório", "Informe o nome do tipo de produto.")
            return

        payload = {"nome": nome, "ativo": self.chk_ativo.isChecked()}
        cfg = self._ctx()

        try:
            if self._id_em_edicao is not None:
                url = f"{cfg['url'].rstrip('/')}/{self._id_em_edicao}"
                resp = requests.patch(url, headers=cfg["headers"], json=payload, timeout=8)
                if resp.status_code not in (200, 201):
                    resp = requests.put(url, headers=cfg["headers"], json=payload, timeout=8)
                if resp.status_code not in (200, 201):
                    QMessageBox.warning(self, "Erro ao atualizar", f"HTTP {resp.status_code}: {resp.text}")
                    return
            else:
                resp = requests.post(cfg["url"], headers=cfg["headers"], json=payload, timeout=8)
                if resp.status_code not in (200, 201):
                    QMessageBox.warning(self, "Erro ao cadastrar", f"HTTP {resp.status_code}: {resp.text}")
                    return
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Não foi possível salvar o tipo: {exc}")
            return

        self.alterado = True
        self._limpar_formulario()
        self._carregar_tipos()

    def _deletar_tipo(self, item: dict):
        tid = item.get("id")
        nome = _normalizar_tipo_nome(item.get("nome"))
        resp_q = QMessageBox.question(
            self,
            "Confirmar exclusão",
            f"Deseja realmente deletar o tipo '{nome}'?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp_q != QMessageBox.Yes:
            return

        cfg = self._ctx()
        url = f"{cfg['url'].rstrip('/')}/{tid}"
        try:
            resp = requests.delete(url, headers=cfg["headers"], timeout=8)
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Não foi possível deletar o tipo: {exc}")
            return

        if resp.status_code not in (200, 204):
            QMessageBox.warning(self, "Erro ao deletar", f"HTTP {resp.status_code}: {resp.text}")
            return

        self.alterado = True
        if self._id_em_edicao == tid:
            self._limpar_formulario()
        self._carregar_tipos()

    def obter_tipos(self) -> list[dict]:
        return list(self._tipos)


class ProdutoFormDialog(QDialog):
    """Modal para cadastro e edição de produto via API (com upload de imagem e Tipo)."""

    def __init__(
        self,
        api_context_getter,
        endpoint: str,
        produto: dict | None = None,
        tipos_produto: list[dict] | None = None,
        endpoint_tipos: str = API_TIPOS_PRODUTO_ENDPOINT_DEFAULT,
        pode_editar: bool = True,
        imagem_cache: dict | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._endpoint_tipos = endpoint_tipos
        self._produto = dict(produto or {})
        self._tipos = [dict(t) for t in (tipos_produto or [])]
        self._pode_editar = pode_editar
        self._cache = imagem_cache if imagem_cache is not None else {}
        self._imagem_caminho: Path | None = None
        self.alterado = False
        self.tipos_alterados = False

        editando = bool(self._produto.get("id"))
        self.setWindowTitle("Editar Produto" if editando else "Novo Produto")
        self.resize(590, 590)
        self._build_ui()

    def _ctx(self, incluir_json_content_type: bool = True) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        if isinstance(ctx.get("headers"), dict) and ctx["headers"]:
            headers = dict(ctx["headers"])
            if not incluir_json_content_type:
                headers.pop("Content-Type", None)
                headers.pop("content-type", None)
        else:
            headers = {"Content-Type": "application/json"} if incluir_json_content_type else {}
            if ctx.get("api_key"):
                headers["X-API-KEY"] = str(ctx["api_key"]).strip()
            if ctx.get("token"):
                headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {
            "base_url": base_url,
            "url": urljoin(base_url.rstrip("/") + "/", self._endpoint.lstrip("/")),
            "headers": headers,
        }

    def _popular_combo_tipos(self, selecionado: str = ""):
        alvo = _normalizar_tipo_nome(selecionado)
        self.combo_tipo.clear()
        self.combo_tipo.addItem("Sem tipo", "")
        nomes_vistos = set()
        for t in self._tipos:
            nome = _normalizar_tipo_nome(t.get("nome"))
            if not nome:
                continue
            chave = nome.lower()
            if chave in nomes_vistos:
                continue
            nomes_vistos.add(chave)
            self.combo_tipo.addItem(nome, nome)
        if alvo and alvo.lower() not in nomes_vistos:
            self.combo_tipo.addItem(alvo, alvo)
        if alvo:
            idx = self.combo_tipo.findData(alvo)
            if idx < 0:
                idx = self.combo_tipo.findText(alvo, Qt.MatchFixedString)
            if idx >= 0:
                self.combo_tipo.setCurrentIndex(idx)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        top = QHBoxLayout()
        self.lbl_img = QLabel()
        self.lbl_img.setFixedSize(116, 116)
        self.lbl_img.setAlignment(Qt.AlignCenter)
        self.lbl_img.setStyleSheet(
            f"background-color: {COLOR_BG_SOFT}; border: 1px solid {COLOR_BORDER}; border-radius: 8px;"
        )
        pm = _carregar_pixmap_url(self._produto.get("imagem_url"), 106, 106, self._cache)
        self.lbl_img.setPixmap(pm)
        top.addWidget(self.lbl_img)

        info_box = QVBoxLayout()
        titulo = QLabel(
            f"Editando: {self._produto.get('nome')}"
            if self._produto.get("id")
            else "Cadastrar novo produto"
        )
        titulo.setWordWrap(True)
        titulo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 16px; font-weight: 700;")

        self.lbl_arquivo_img = QLabel(
            "Imagem atual do servidor" if self._produto.get("imagem_url") else "Sem ficheiro selecionado"
        )
        self.lbl_arquivo_img.setWordWrap(True)
        self.lbl_arquivo_img.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")

        img_btns = QHBoxLayout()
        img_btns.setSpacing(8)
        if self._pode_editar:
            btn_escolher = QPushButton("Escolher imagem...")
            btn_escolher.setCursor(QCursor(Qt.PointingHandCursor))
            btn_escolher.clicked.connect(self._escolher_imagem)
            img_btns.addWidget(btn_escolher)

            self.btn_limpar_img = QPushButton("Limpar seleção")
            self.btn_limpar_img.setCursor(QCursor(Qt.PointingHandCursor))
            self.btn_limpar_img.setEnabled(False)
            self.btn_limpar_img.clicked.connect(self._limpar_imagem)
            img_btns.addWidget(self.btn_limpar_img)
        img_btns.addStretch()

        info_box.addWidget(titulo)
        info_box.addWidget(self.lbl_arquivo_img)
        info_box.addLayout(img_btns)
        info_box.addStretch()
        top.addLayout(info_box, 1)
        layout.addLayout(top)

        form_card = QFrame()
        form_card.setStyleSheet(
            f"QFrame {{ background-color: {COLOR_WHITE}; border: 1px solid {COLOR_BORDER}; border-radius: 10px; }}"
        )
        form = QFormLayout(form_card)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.input_codigo = QLineEdit(str(self._produto.get("codigo") or ""))
        self.input_codigo.setMaxLength(40)
        self.input_codigo.setReadOnly(not self._pode_editar)

        self.input_nome = QLineEdit(str(self._produto.get("nome") or ""))
        self.input_nome.setMaxLength(160)
        self.input_nome.setReadOnly(not self._pode_editar)

        tipo_row = QHBoxLayout()
        tipo_row.setSpacing(6)
        self.combo_tipo = QComboBox()
        self.combo_tipo.setEnabled(self._pode_editar)
        tipo_atual = _normalizar_tipo_nome(self._produto.get("tipo") or self._produto.get("tipo_nome"))
        self._popular_combo_tipos(tipo_atual)
        tipo_row.addWidget(self.combo_tipo, 1)

        btn_tipos = QPushButton("Gerir tipos...")
        btn_tipos.setCursor(QCursor(Qt.PointingHandCursor))
        btn_tipos.clicked.connect(self._abrir_gerenciador_tipos)
        tipo_row.addWidget(btn_tipos)

        self.combo_categoria = QComboBox()
        for valor, rotulo in CATEGORIAS_PRODUTO:
            self.combo_categoria.addItem(rotulo, valor)
        cat_atual = _normalizar_categoria(self._produto.get("categoria"))
        idx_cat = self.combo_categoria.findData(cat_atual)
        self.combo_categoria.setCurrentIndex(idx_cat if idx_cat >= 0 else 1)
        self.combo_categoria.setEnabled(self._pode_editar)

        self.input_preco = QDoubleSpinBox()
        self.input_preco.setRange(0.0, 9999999.99)
        self.input_preco.setDecimals(2)
        self.input_preco.setPrefix("R$ ")
        self.input_preco.setValue(_to_float(self._produto.get("preco_unitario"), 0.0))
        self.input_preco.setEnabled(self._pode_editar)

        self.input_estoque = QSpinBox()
        self.input_estoque.setRange(0, 999999)
        try:
            self.input_estoque.setValue(int(self._produto.get("estoque") or 0))
        except (TypeError, ValueError):
            self.input_estoque.setValue(0)
        self.input_estoque.setEnabled(self._pode_editar)

        self.chk_ativo = QCheckBox("Produto ativo no catálogo")
        self.chk_ativo.setChecked(bool(self._produto.get("ativo", True)))
        self.chk_ativo.setEnabled(self._pode_editar)

        self.txt_descricao = QTextEdit()
        self.txt_descricao.setPlainText(str(self._produto.get("descricao") or ""))
        self.txt_descricao.setMaximumHeight(95)
        self.txt_descricao.setReadOnly(not self._pode_editar)

        form.addRow("Código / SKU:", self.input_codigo)
        form.addRow("Nome:", self.input_nome)
        form.addRow("Tipo:", tipo_row)
        form.addRow("Categoria:", self.combo_categoria)
        form.addRow("Preço unitário:", self.input_preco)
        form.addRow("Estoque:", self.input_estoque)
        form.addRow("Status:", self.chk_ativo)
        form.addRow("Descrição:", self.txt_descricao)
        layout.addWidget(form_card, 1)

        if self._produto.get("atualizado_por"):
            lbl_autor = QLabel(f"Última atualização por: {self._produto.get('atualizado_por')}")
            lbl_autor.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px;")
            layout.addWidget(lbl_autor)

        btns = QHBoxLayout()
        btns.addStretch()
        if self._pode_editar:
            btn_salvar = QPushButton("Salvar produto")
            btn_salvar.setCursor(QCursor(Qt.PointingHandCursor))
            btn_salvar.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {COLOR_PRIMARY};
                    color: {COLOR_WHITE};
                    border: none;
                    border-radius: 8px;
                    padding: 8px 18px;
                    font-weight: 700;
                }}
                QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
                """
            )
            btn_salvar.clicked.connect(self._salvar)
            btns.addWidget(btn_salvar)

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(self.reject)
        btns.addWidget(btn_fechar)
        layout.addLayout(btns)

    def _abrir_gerenciador_tipos(self):
        dlg = TiposProdutoDialog(
            api_context_getter=self._api_context_getter,
            endpoint_tipos=self._endpoint_tipos,
            tipos_iniciais=self._tipos,
            pode_editar=self._pode_editar,
            parent=self,
        )
        dlg.exec()
        self._tipos = dlg.obter_tipos()
        if dlg.alterado:
            self.tipos_alterados = True
        selecionado = _normalizar_tipo_nome(self.combo_tipo.currentData())
        self._popular_combo_tipos(selecionado)

    def _escolher_imagem(self):
        caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar imagem do produto",
            "",
            "Imagens (*.png *.jpg *.jpeg *.webp);;Todos os ficheiros (*.*)",
        )
        if not caminho:
            return
        path = Path(caminho)
        pm = QPixmap(str(path))
        if pm.isNull():
            QMessageBox.warning(self, "Imagem inválida", "Não foi possível ler o ficheiro selecionado.")
            return
        self._imagem_caminho = path
        self.lbl_img.setPixmap(pm.scaled(106, 106, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.lbl_arquivo_img.setText(f"Selecionado: {path.name}")
        if hasattr(self, "btn_limpar_img"):
            self.btn_limpar_img.setEnabled(True)

    def _limpar_imagem(self):
        self._imagem_caminho = None
        pm = _carregar_pixmap_url(self._produto.get("imagem_url"), 106, 106, self._cache)
        self.lbl_img.setPixmap(pm)
        self.lbl_arquivo_img.setText(
            "Imagem atual do servidor" if self._produto.get("imagem_url") else "Sem ficheiro selecionado"
        )
        if hasattr(self, "btn_limpar_img"):
            self.btn_limpar_img.setEnabled(False)

    def _salvar(self):
        codigo = self.input_codigo.text().strip()
        nome = self.input_nome.text().strip()
        if not codigo or not nome:
            QMessageBox.warning(self, "Campos obrigatórios", "Informe código e nome do produto.")
            return

        categoria = _normalizar_categoria(self.combo_categoria.currentData())
        tipo_nome = _normalizar_tipo_nome(self.combo_tipo.currentData())

        payload = {
            "codigo": codigo,
            "nome": nome,
            "tipo": tipo_nome,
            "categoria": categoria,
            "descricao": self.txt_descricao.toPlainText().strip(),
            "preco_unitario": f"{self.input_preco.value():.2f}",
            "estoque": int(self.input_estoque.value()),
            "ativo": "true" if self.chk_ativo.isChecked() else "false",
        }

        pid = self._produto.get("id")
        tem_arquivo = self._imagem_caminho is not None and self._imagem_caminho.exists()
        cfg = self._ctx(incluir_json_content_type=not tem_arquivo)
        url = f"{cfg['url'].rstrip('/')}/{pid}" if pid else cfg["url"]

        try:
            if tem_arquivo:
                mime_type = mimetypes.guess_type(self._imagem_caminho.name)[0] or "application/octet-stream"
                with open(self._imagem_caminho, "rb") as fp:
                    files = {"imagem": (self._imagem_caminho.name, fp, mime_type)}
                    if pid:
                        resp = requests.patch(url, headers=cfg["headers"], data=payload, files=files, timeout=15)
                    else:
                        resp = requests.post(url, headers=cfg["headers"], data=payload, files=files, timeout=15)
            else:
                payload_json = {**payload, "ativo": self.chk_ativo.isChecked()}
                if pid:
                    resp = requests.patch(url, headers=cfg["headers"], json=payload_json, timeout=10)
                else:
                    resp = requests.post(url, headers=cfg["headers"], json=payload_json, timeout=10)
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao salvar produto: {exc}")
            return

        if resp.status_code in (200, 201):
            self.alterado = True
            QMessageBox.information(self, "Sucesso", "Produto salvo com sucesso.")
            self.accept()
            return

        QMessageBox.warning(self, "Erro ao salvar", f"HTTP {resp.status_code}: {resp.text}")


class ProdutoCard(QFrame):
    """Card visual estilo Mercado Livre para cada produto na grade 5x4."""

    def __init__(self, produto: dict, cache: dict, on_click, parent=None):
        super().__init__(parent)
        self._produto = produto
        self._on_click = on_click
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(290)
        self.setStyleSheet(
            f"""
            QFrame#produtoCard {{
                background-color: {COLOR_WHITE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
            QFrame#produtoCard:hover {{
                border: 1.5px solid {COLOR_PRIMARY};
                background-color: #FAFBFF;
            }}
            """
        )
        self.setObjectName("produtoCard")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        img_box = QLabel()
        img_box.setFixedHeight(145)
        img_box.setAlignment(Qt.AlignCenter)
        img_box.setStyleSheet(
            f"background-color: {COLOR_BG_SOFT}; border-radius: 6px; border: none;"
        )
        pm = _carregar_pixmap_url(produto.get("imagem_url"), 160, 138, cache)
        img_box.setPixmap(pm)
        lay.addWidget(img_box)

        row_meta = QHBoxLayout()
        row_meta.setSpacing(4)
        lbl_sku = QLabel(str(produto.get("codigo") or "—"))
        lbl_sku.setStyleSheet(
            f"color: {COLOR_TEXT_MUTED}; font-size: 10px; font-weight: 700; border: none;"
        )
        ativo = bool(produto.get("ativo", True))
        lbl_status = QLabel("ATIVO" if ativo else "INATIVO")
        if ativo:
            lbl_status.setStyleSheet(
                "background-color: #DCFCE7; color: #15803D; font-size: 9px; "
                "font-weight: 800; padding: 2px 6px; border-radius: 4px; border: none;"
            )
        else:
            lbl_status.setStyleSheet(
                "background-color: #FEE2E2; color: #B91C1C; font-size: 9px; "
                "font-weight: 800; padding: 2px 6px; border-radius: 4px; border: none;"
            )
        row_meta.addWidget(lbl_sku)
        row_meta.addStretch()
        row_meta.addWidget(lbl_status)
        lay.addLayout(row_meta)

        lbl_preco = QLabel(_fmt_brl(produto.get("preco_unitario", 0)))
        lbl_preco.setStyleSheet(
            f"color: {COLOR_TEXT}; font-size: 17px; font-weight: 800; border: none;"
        )
        lay.addWidget(lbl_preco)

        lbl_nome = QLabel(str(produto.get("nome") or "Sem nome"))
        lbl_nome.setWordWrap(True)
        lbl_nome.setStyleSheet(
            f"color: {COLOR_TEXT}; font-size: 12px; font-weight: 500; border: none;"
        )
        lbl_nome.setMaximumHeight(34)
        lay.addWidget(lbl_nome)

        lay.addStretch()

        row_foot = QHBoxLayout()
        estoque = int(produto.get("estoque") or 0)
        cor_est = COLOR_GREEN if estoque > 0 else "#B91C1C"
        txt_est = f"Estoque: {estoque}" if estoque > 0 else "Sem estoque"
        lbl_est = QLabel(txt_est)
        lbl_est.setStyleSheet(
            f"color: {cor_est}; font-size: 11px; font-weight: 700; border: none;"
        )
        tipo_txt = _normalizar_tipo_nome(produto.get("tipo") or produto.get("tipo_nome"))
        cat = _normalizar_categoria(produto.get("categoria")).capitalize()
        lbl_cat = QLabel(f"{tipo_txt} • {cat}" if tipo_txt else cat)
        lbl_cat.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 10px; border: none;")
        row_foot.addWidget(lbl_est)
        row_foot.addStretch()
        row_foot.addWidget(lbl_cat)
        lay.addLayout(row_foot)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self._on_click):
            self._on_click(self._produto)
        super().mousePressEvent(event)


class AdminProdutosPage(QFrame):
    """Catálogo administrativo de produtos estilo Mercado Livre (5x4 = 20 por página)."""

    def __init__(
        self,
        api_context_getter=None,
        endpoint: str = API_PRODUTOS_ENDPOINT_DEFAULT,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._endpoint_tipos = API_TIPOS_PRODUTO_ENDPOINT_DEFAULT
        self._pode_editar = pode_editar
        self._produtos: list[dict] = []
        self._filtrados: list[dict] = []
        self._tipos: list[dict] = []
        self._pagina_atual = 1
        self._imagem_cache: dict = {}
        self._build_ui()

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        headers = {"Content-Type": "application/json"}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {
            "base_url": base_url,
            "url": urljoin(base_url.rstrip("/") + "/", self._endpoint.lstrip("/")),
            "tipos_url": urljoin(base_url.rstrip("/") + "/", self._endpoint_tipos.lstrip("/")),
            "headers": headers,
        }

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(12)

        top = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_t = QLabel("Administração — Produtos")
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_s = QLabel("Catálogo visual (5×4 = até 20 produtos por página).")
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_t)
        tit_box.addWidget(lbl_s)
        top.addLayout(tit_box)
        top.addStretch()

        btn_tipos = QPushButton("Tipos (CRUD)")
        btn_tipos.setCursor(QCursor(Qt.PointingHandCursor))
        btn_tipos.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_TEXT};
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: {COLOR_BG_SOFT}; }}
            """
        )
        btn_tipos.clicked.connect(self._abrir_tabela_tipos)
        top.addWidget(btn_tipos)

        btn_pdf = QPushButton("Impressão (PDF)")
        btn_pdf.setCursor(QCursor(Qt.PointingHandCursor))
        btn_pdf.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_PRIMARY};
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
            """
        )
        btn_pdf.clicked.connect(self._exportar_pdf)
        top.addWidget(btn_pdf)

        if self._pode_editar:
            btn_novo = QPushButton("+ Novo produto")
            btn_novo.setCursor(QCursor(Qt.PointingHandCursor))
            btn_novo.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {COLOR_PRIMARY};
                    color: {COLOR_WHITE};
                    border: none;
                    border-radius: 8px;
                    padding: 8px 16px;
                    font-size: 12px;
                    font-weight: 700;
                }}
                QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
                """
            )
            btn_novo.clicked.connect(lambda: self._abrir_modal(None))
            top.addWidget(btn_novo)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
            """
        )
        btn_atualizar.clicked.connect(self.carregar_dados)
        top.addWidget(btn_atualizar)
        layout.addLayout(top)

        f_row = QHBoxLayout()
        f_row.setSpacing(10)

        self.input_busca = QLineEdit()
        self.input_busca.setPlaceholderText("Buscar por código/SKU, nome, tipo ou categoria...")
        self.input_busca.textChanged.connect(self._aplicar_filtros_reset_pagina)
        f_row.addWidget(self.input_busca, 1)

        self.combo_tipo = QComboBox()
        self.combo_tipo.addItem("Todos os tipos", "")
        self.combo_tipo.currentIndexChanged.connect(self._aplicar_filtros_reset_pagina)
        f_row.addWidget(self.combo_tipo)

        self.combo_categoria = QComboBox()
        self.combo_categoria.addItem("Todas as categorias", "")
        for valor, rotulo in CATEGORIAS_PRODUTO:
            self.combo_categoria.addItem(rotulo, valor)
        self.combo_categoria.currentIndexChanged.connect(self._aplicar_filtros_reset_pagina)
        f_row.addWidget(self.combo_categoria)

        self.combo_ativo = QComboBox()
        self.combo_ativo.addItem("Todos os status", "todos")
        self.combo_ativo.addItem("Apenas ativos", "ativos")
        self.combo_ativo.addItem("Apenas inativos", "inativos")
        self.combo_ativo.currentIndexChanged.connect(self._aplicar_filtros_reset_pagina)
        f_row.addWidget(self.combo_ativo)

        self.lbl_status = QLabel("0 produto(s)")
        self.lbl_status.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        f_row.addWidget(self.lbl_status)
        layout.addLayout(f_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: transparent; }")

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 2, 4)
        self.grid_layout.setSpacing(14)
        self.scroll.setWidget(self.grid_container)
        layout.addWidget(self.scroll, 1)

        pag_row = QHBoxLayout()
        pag_row.setSpacing(10)

        self.btn_ant = QPushButton("← Anterior")
        self.btn_ant.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_ant.clicked.connect(self._pagina_anterior)

        self.lbl_pag = QLabel("Página 1 de 1")
        self.lbl_pag.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 12px;")

        self.btn_prox = QPushButton("Próxima →")
        self.btn_prox.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_prox.clicked.connect(self._proxima_pagina)

        pag_row.addStretch()
        pag_row.addWidget(self.btn_ant)
        pag_row.addWidget(self.lbl_pag)
        pag_row.addWidget(self.btn_prox)
        pag_row.addStretch()
        layout.addLayout(pag_row)

    def _sincronizar_combo_tipos(self):
        atual = _normalizar_tipo_nome(self.combo_tipo.currentData())
        nomes = []
        for t in self._tipos:
            nome = _normalizar_tipo_nome(t.get("nome"))
            if nome and nome.lower() not in {n.lower() for n in nomes}:
                nomes.append(nome)
        for p in self._produtos:
            nome = _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome"))
            if nome and nome.lower() not in {n.lower() for n in nomes}:
                nomes.append(nome)
        nomes.sort(key=lambda s: s.upper())

        self.combo_tipo.blockSignals(True)
        self.combo_tipo.clear()
        self.combo_tipo.addItem("Todos os tipos", "")
        for nome in nomes:
            self.combo_tipo.addItem(nome, nome)
        if atual:
            idx = self.combo_tipo.findData(atual)
            if idx >= 0:
                self.combo_tipo.setCurrentIndex(idx)
        self.combo_tipo.blockSignals(False)

    def _carregar_tipos_api(self):
        cfg = self._ctx()
        try:
            resp = requests.get(cfg["tipos_url"], headers=cfg["headers"], params={"todos": "1"}, timeout=5)
            if resp.status_code == 200:
                dados = resp.json()
                if isinstance(dados, dict):
                    brutos = dados.get("tipos") or dados.get("resultados") or dados.get("results") or []
                elif isinstance(dados, list):
                    brutos = dados
                else:
                    brutos = []
                self._tipos = [dict(x) for x in brutos if isinstance(x, dict)]
        except Exception:
            pass

    def _abrir_tabela_tipos(self):
        dlg = TiposProdutoDialog(
            api_context_getter=self._api_context_getter,
            endpoint_tipos=self._endpoint_tipos,
            tipos_iniciais=self._tipos,
            pode_editar=self._pode_editar,
            parent=self,
        )
        dlg.exec()
        self._tipos = dlg.obter_tipos()
        self._sincronizar_combo_tipos()
        if dlg.alterado:
            self.carregar_dados()

    def _exportar_pdf(self):
        lista = self._filtrados if self._filtrados else self._produtos
        if not lista:
            QMessageBox.information(self, "Sem produtos", "Não há produtos carregados para gerar o PDF.")
            return

        nome_padrao = f"tabela_geral_produtos_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        caminho, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar Relatório Geral de Produtos (PDF)",
            nome_padrao,
            "Arquivos PDF (*.pdf)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"

        partes_filtro = []
        tipo_sel = _normalizar_tipo_nome(self.combo_tipo.currentData())
        if tipo_sel:
            partes_filtro.append(f"Tipo {tipo_sel}")
        cat_sel = self.combo_categoria.currentData() or ""
        if cat_sel:
            partes_filtro.append(f"Linha {cat_sel}")
        status_sel = self.combo_ativo.currentData() or "todos"
        if status_sel != "todos":
            partes_filtro.append(self.combo_ativo.currentText())
        termo = self.input_busca.text().strip()
        if termo:
            partes_filtro.append(f'Busca "{termo}"')

        html_doc = _gerar_html_relatorio_produtos(lista, " • ".join(partes_filtro))

        try:
            printer = QPrinter(QPrinter.ScreenResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(caminho)
            printer.setPageOrientation(QPageLayout.Portrait)
            printer.setPageSize(QPageSize(QPageSize.A4))
            printer.setPageMargins(QMarginsF(8, 8, 8, 8), QPageLayout.Millimeter)

            doc = QTextDocument()
            page_rect = printer.pageRect(QPrinter.Point)
            doc.setPageSize(page_rect.size())
            doc.setHtml(html_doc)
            doc.print_(printer)
        except Exception as exc:
            QMessageBox.warning(self, "Erro ao gerar PDF", f"Não foi possível exportar o PDF: {exc}")
            return

        QMessageBox.information(
            self,
            "PDF gerado",
            f"Relatório geral de produtos salvo com sucesso em:\n{caminho}",
        )

    def carregar_dados(self):
        self._carregar_tipos_api()
        cfg = self._ctx()
        params = {"todos": "1"}
        try:
            resp = requests.get(cfg["url"], headers=cfg["headers"], params=params, timeout=6)
            if resp.status_code != 200:
                self.lbl_status.setText(f"HTTP {resp.status_code}")
                self._produtos = []
                self._sincronizar_combo_tipos()
                self._aplicar_filtros_reset_pagina()
                return
            dados = resp.json()
            lista = dados.get("produtos") if isinstance(dados, dict) else []
            self._produtos = [x for x in (lista or []) if isinstance(x, dict)]
        except Exception as exc:
            self.lbl_status.setText(f"Erro: {exc}")
            self._produtos = []

        self._sincronizar_combo_tipos()
        self._aplicar_filtros_reset_pagina()

    def _aplicar_filtros_reset_pagina(self):
        self._pagina_atual = 1
        self._aplicar_filtros()

    def _aplicar_filtros(self):
        termo = self.input_busca.text().strip().lower()
        tipo_sel = _normalizar_tipo_nome(self.combo_tipo.currentData()).lower()
        cat_sel = self.combo_categoria.currentData() or ""
        status_sel = self.combo_ativo.currentData() or "todos"

        filtrados = []
        for p in self._produtos:
            ativo = bool(p.get("ativo", True))
            if status_sel == "ativos" and not ativo:
                continue
            if status_sel == "inativos" and ativo:
                continue
            tipo_prod = _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome"))
            if tipo_sel and tipo_prod.lower() != tipo_sel:
                continue
            cat_prod = _normalizar_categoria(p.get("categoria"))
            if cat_sel and cat_prod != cat_sel:
                continue
            if termo:
                alvo = " ".join(
                    [
                        str(p.get("codigo") or ""),
                        str(p.get("nome") or ""),
                        tipo_prod,
                        cat_prod,
                    ]
                ).lower()
                if termo not in alvo:
                    continue
            filtrados.append(p)

        self._filtrados = filtrados
        self._renderizar_pagina()

    def _limpar_grid(self):
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _renderizar_pagina(self):
        self._limpar_grid()
        total = len(self._filtrados)
        total_paginas = max(1, math.ceil(total / PRODUTOS_POR_PAGINA))
        if self._pagina_atual > total_paginas:
            self._pagina_atual = total_paginas
        if self._pagina_atual < 1:
            self._pagina_atual = 1

        ini = (self._pagina_atual - 1) * PRODUTOS_POR_PAGINA
        fim = ini + PRODUTOS_POR_PAGINA
        pagina_itens = self._filtrados[ini:fim]

        if not pagina_itens:
            lbl_vazio = QLabel("Nenhum produto encontrado com os filtros atuais.")
            lbl_vazio.setAlignment(Qt.AlignCenter)
            lbl_vazio.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 14px; padding: 40px;")
            self.grid_layout.addWidget(lbl_vazio, 0, 0, 1, COLUNAS_GRID)
        else:
            for idx, prod in enumerate(pagina_itens):
                row = idx // COLUNAS_GRID
                col = idx % COLUNAS_GRID
                card = ProdutoCard(
                    prod,
                    self._imagem_cache,
                    on_click=self._abrir_modal,
                )
                self.grid_layout.addWidget(card, row, col)

            for c in range(COLUNAS_GRID):
                self.grid_layout.setColumnStretch(c, 1)

        self.lbl_status.setText(f"{total} produto(s)")
        self.lbl_pag.setText(f"Página {self._pagina_atual} de {total_paginas}")
        self.btn_ant.setEnabled(self._pagina_atual > 1)
        self.btn_prox.setEnabled(self._pagina_atual < total_paginas)
        self.scroll.verticalScrollBar().setValue(0)

    def _pagina_anterior(self):
        if self._pagina_atual > 1:
            self._pagina_atual -= 1
            self._renderizar_pagina()

    def _proxima_pagina(self):
        total_paginas = max(1, math.ceil(len(self._filtrados) / PRODUTOS_POR_PAGINA))
        if self._pagina_atual < total_paginas:
            self._pagina_atual += 1
            self._renderizar_pagina()

    def _abrir_modal(self, produto: dict | None):
        dlg = ProdutoFormDialog(
            api_context_getter=self._api_context_getter,
            endpoint=self._endpoint,
            produto=produto,
            tipos_produto=self._tipos,
            endpoint_tipos=self._endpoint_tipos,
            pode_editar=self._pode_editar,
            imagem_cache=self._imagem_cache,
            parent=self,
        )
        dlg.exec()
        if dlg.alterado or dlg.tipos_alterados:
            self.carregar_dados()
