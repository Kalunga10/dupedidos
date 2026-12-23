from datetime import datetime
import json
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal, QStringListModel, QTimer
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QSpinBox, QPushButton, QFrame, QScrollArea, QCompleter, QTextEdit,
    QMessageBox, QDialog, QTableWidget, QTableWidgetItem, QHeaderView,
    QDialogButtonBox
)

try:
    from telas.produtos import (
        API_BASE_URL_PADRAO,
        ApiProdutosClient,
        resolver_imagem_produto,
    )
except ImportError:
    from produtos import (
        API_BASE_URL_PADRAO,
        ApiProdutosClient,
        resolver_imagem_produto,
    )

# --- PALETA ALINHADA AO principal.pyw / produtos.pyw ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_ERROR = "#DC2626"
COLOR_FROZEN_BG = "#F1F5F9"


def formatar_moeda_brl(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _parse_preco_item(item: dict) -> float:
    bruto = item.get("preco")
    if bruto is None:
        bruto = item.get("preco_unitario", item.get("preco_congelado", 0.0))
    if isinstance(bruto, (int, float)):
        return float(bruto)
    texto = str(bruto).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _extrair_nome_curto(texto: str) -> str:
    linhas = [linha.strip() for linha in str(texto or "").splitlines() if linha.strip()]
    return linhas[0] if linhas else "Produto sem descrição"


def _normalizar_catalogo_item(item: dict) -> dict:
    codigo = str(item.get("codigo") or item.get("sku") or "").strip().upper()
    descricao_bruta = str(item.get("nome") or item.get("descricao") or "Produto sem descrição").strip()
    nome = _extrair_nome_curto(descricao_bruta)
    estoque_raw = item.get("estoque", item.get("estoque_qtd", 0))
    try:
        estoque = max(0, int(float(estoque_raw)))
    except (TypeError, ValueError):
        estoque = 0
    return {
        "id": item.get("id"),
        "codigo": codigo,
        "nome": nome,
        "descricao": nome,
        "categoria": str(item.get("categoria") or "Geral").strip(),
        "preco": _parse_preco_item(item),
        "estoque": estoque,
        "imagem": str(item.get("imagem") or "").strip(),
        "imagem_url": str(item.get("imagem_url") or "").strip(),
    }


def _aplicar_miniatura(label: QLabel, entry: dict | None, largura: int = 44, altura: int = 30):
    if not entry:
        label.clear()
        label.setText("—")
        return
    origem = entry.get("imagem_url") or entry.get("imagem") or ""
    img_path = resolver_imagem_produto(origem)
    pix = QPixmap(str(img_path)) if img_path else QPixmap()
    if not pix.isNull():
        label.setText("")
        label.setPixmap(pix.scaled(largura, altura, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    else:
        label.clear()
        label.setText(entry.get("codigo", "")[:4])


class ResumoPedidoDialog(QDialog):
    """Modal de conferência do resumo do pedido antes do envio final."""

    def __init__(self, itens: list[dict], obs: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resumo do Pedido — Conferência antes do envio")
        self.resize(800, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        tabela = QTableWidget(len(itens), 5)
        tabela.setHorizontalHeaderLabels(["Código", "Descrição", "Qtd", "Preço Congelado", "Subtotal"])
        tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        tabela.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        tabela.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        tabela.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        tabela.setSelectionMode(QTableWidget.NoSelection)

        total_unidades = 0
        total_valor = 0.0
        for row, item in enumerate(itens):
            qtd = item["quantidade"]
            preco = float(item.get("preco_congelado", 0.0))
            subtotal = qtd * preco
            total_unidades += qtd
            total_valor += subtotal

            tabela.setItem(row, 0, QTableWidgetItem(item["codigo"]))
            tabela.setItem(row, 1, QTableWidgetItem(item["descricao"]))

            qtd_item = QTableWidgetItem(str(qtd))
            qtd_item.setTextAlignment(Qt.AlignCenter)
            tabela.setItem(row, 2, qtd_item)

            preco_item = QTableWidgetItem(formatar_moeda_brl(preco))
            preco_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tabela.setItem(row, 3, preco_item)

            sub_item = QTableWidgetItem(formatar_moeda_brl(subtotal))
            sub_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tabela.setItem(row, 4, sub_item)

        layout.addWidget(tabela, 1)

        if obs:
            lbl_obs = QLabel(f"<b>Observações:</b> {obs}")
            lbl_obs.setWordWrap(True)
            lbl_obs.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px;")
            layout.addWidget(lbl_obs)

        lbl_total = QLabel(
            f"Total: {len(itens)} código(s) • {total_unidades} unidade(s) • "
            f"Soma dos subtotais: {formatar_moeda_brl(total_valor)}"
        )
        lbl_total.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 13px;")
        layout.addWidget(lbl_total)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        buttons.button(QDialogButtonBox.Ok).setText("Confirmar e Enviar")
        buttons.button(QDialogButtonBox.Cancel).setText("Voltar e Editar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ItemPedidoRow(QFrame):
    remove_requested = Signal(QWidget)
    codigo_confirmed = Signal(QWidget)
    create_next_requested = Signal(QWidget)
    changed = Signal()

    def __init__(
        self,
        index: int,
        catalogo_entries: list[str],
        catalogo_map: dict[str, dict],
        can_remove: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("itemRowCard")
        self._catalogo_map = catalogo_map
        self._preco_unitario = 0.0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        self.lbl_idx = QLabel(f"#{index}")
        self.lbl_idx.setFixedWidth(30)
        self.lbl_idx.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-weight: 700;")

        self.lbl_thumb = QLabel("—")
        self.lbl_thumb.setFixedSize(44, 32)
        self.lbl_thumb.setAlignment(Qt.AlignCenter)
        self.lbl_thumb.setStyleSheet(
            "background-color: #EEF2FF; border: 1px solid #CBD5E1; "
            f"border-radius: 6px; color: {COLOR_TEXT_MUTED}; font-size: 10px; font-weight: 700;"
        )

        self.txt_codigo = QLineEdit()
        self.txt_codigo.setObjectName("googleSearch")
        self.txt_codigo.setPlaceholderText("Digite código ou modelo (ex: 1010)...")
        self.txt_codigo.setClearButtonEnabled(True)

        self.completer = QCompleter(self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setMaxVisibleItems(8)
        self.completer.setModel(QStringListModel(catalogo_entries, self.completer))
        self.completer.activated.connect(self._on_completer_selected)
        self.txt_codigo.setCompleter(self.completer)

        self.txt_codigo.textChanged.connect(self._on_text_changed)
        self.txt_codigo.returnPressed.connect(lambda: self.codigo_confirmed.emit(self))

        self.lbl_desc = QLabel("—")
        self.lbl_desc.setMinimumWidth(160)
        self.lbl_desc.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")

        self.txt_preco_congelado = QLineEdit()
        self.txt_preco_congelado.setObjectName("frozenPrice")
        self.txt_preco_congelado.setReadOnly(True)
        self.txt_preco_congelado.setFocusPolicy(Qt.NoFocus)
        self.txt_preco_congelado.setFixedWidth(128)
        self.txt_preco_congelado.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.txt_preco_congelado.setPlaceholderText("Preço congelado")
        self.txt_preco_congelado.setToolTip("Preço congelado do catálogo (somente leitura)")
        self.txt_preco_congelado.setText(formatar_moeda_brl(0.0))

        self.spn_qtd = QSpinBox()
        self.spn_qtd.setRange(1, 9999)
        self.spn_qtd.setValue(1)
        self.spn_qtd.setFixedWidth(88)
        self.spn_qtd.setAlignment(Qt.AlignCenter)
        self.spn_qtd.valueChanged.connect(self._on_qtd_changed)
        if self.spn_qtd.lineEdit() is not None:
            self.spn_qtd.lineEdit().returnPressed.connect(
                lambda: self.create_next_requested.emit(self)
            )

        self.txt_subtotal = QLineEdit()
        self.txt_subtotal.setObjectName("subtotalField")
        self.txt_subtotal.setReadOnly(True)
        self.txt_subtotal.setFocusPolicy(Qt.NoFocus)
        self.txt_subtotal.setFixedWidth(134)
        self.txt_subtotal.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.txt_subtotal.setToolTip("Subtotal = preço unitário congelado × quantidade")
        self._atualizar_subtotal()

        layout.addWidget(self.lbl_idx)
        layout.addWidget(self.lbl_thumb)
        layout.addWidget(self.txt_codigo, 2)
        layout.addWidget(self.lbl_desc, 2)
        layout.addWidget(self.txt_preco_congelado)
        layout.addWidget(self.spn_qtd)
        layout.addWidget(self.txt_subtotal)

        btn_remove = QPushButton("✕")
        btn_remove.setObjectName("btnRemoveRow")
        btn_remove.setFixedSize(34, 34)
        btn_remove.setToolTip("Remover item ou limpar linha")
        btn_remove.setCursor(QCursor(Qt.PointingHandCursor))
        btn_remove.clicked.connect(lambda: self.remove_requested.emit(self))
        layout.addWidget(btn_remove)

    def _on_completer_selected(self, text: str):
        codigo = text.split(" - ", 1)[0].strip().upper()
        self.txt_codigo.setText(codigo)
        self._atualizar_dados_catalogo(codigo)
        self.spn_qtd.setFocus()
        self.spn_qtd.selectAll()

    def _on_text_changed(self, text: str):
        codigo = text.strip().upper()
        self._atualizar_dados_catalogo(codigo)
        self.changed.emit()

    def _on_qtd_changed(self, _value: int):
        self._atualizar_subtotal()
        self.changed.emit()

    def _atualizar_subtotal(self):
        subtotal = self._preco_unitario * self.spn_qtd.value()
        self.txt_subtotal.setText(formatar_moeda_brl(subtotal))

    def _atualizar_dados_catalogo(self, codigo: str):
        entry = self._catalogo_map.get(codigo)
        _aplicar_miniatura(self.lbl_thumb, entry, 40, 28)
        if entry:
            self._preco_unitario = float(entry["preco"])
            self.lbl_desc.setText(entry["nome"])
            self.lbl_desc.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 12px; font-weight: 600;")
            self.txt_preco_congelado.setText(formatar_moeda_brl(self._preco_unitario))
        else:
            self._preco_unitario = 0.0
            if codigo:
                self.lbl_desc.setText("Código livre / não cadastrado")
            else:
                self.lbl_desc.setText("—")
            self.lbl_desc.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
            self.txt_preco_congelado.setText(formatar_moeda_brl(0.0))
        self._atualizar_subtotal()

    def reset_linha(self):
        popup = self.completer.popup()
        if popup is not None:
            popup.hide()
        self.txt_codigo.blockSignals(True)
        self.spn_qtd.blockSignals(True)
        self.txt_codigo.clear()
        self.spn_qtd.setValue(1)
        self._preco_unitario = 0.0
        _aplicar_miniatura(self.lbl_thumb, None, 40, 28)
        self.lbl_desc.setText("—")
        self.lbl_desc.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        self.txt_preco_congelado.setText(formatar_moeda_brl(0.0))
        self._atualizar_subtotal()
        self.txt_codigo.blockSignals(False)
        self.spn_qtd.blockSignals(False)

    def get_item(self) -> dict | None:
        codigo = self.txt_codigo.text().strip().upper()
        if not codigo:
            return None
        entry = self._catalogo_map.get(codigo)
        preco = float(entry["preco"]) if entry else 0.0
        qtd = self.spn_qtd.value()
        return {
            "id": entry.get("id") if entry else None,
            "codigo": codigo,
            "descricao": entry["nome"] if entry else "Item avulso",
            "quantidade": qtd,
            "preco_congelado": preco,
            "subtotal": qtd * preco,
        }


class CriarPedidoPage(QFrame):
    """Tela de criação de pedidos com pesquisa igual à vitrine e carrinho por linhas."""

    pedido_criado = Signal(dict)

    def __init__(
        self,
        loja_info: dict | None = None,
        parceiro_info: dict | None = None,
        catalogo: list[dict] | None = None,
        api_client=None,
        api_base_url: str = API_BASE_URL_PADRAO,
        api_key: str = "",
        auto_carregar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("card")

        base_info = parceiro_info if isinstance(parceiro_info, dict) and parceiro_info else loja_info
        self.loja_info = dict(base_info or {})
        chave_api = (
            (api_key or "").strip()
            or str(getattr(api_client, "api_key", "") or getattr(api_client, "x_api_key", "") or "").strip()
            or str(self.loja_info.get("api_key") or self.loja_info.get("x_api_key") or "").strip()
        )
        base_url = (
            (api_base_url or "").strip()
            or str(getattr(api_client, "base_url", "") or "").strip()
            or str(self.loja_info.get("api_base_url") or API_BASE_URL_PADRAO).strip()
        )
        self.api_client = api_client or ApiProdutosClient(base_url=base_url, api_key=chave_api)
        self._seq_pedido = 0

        self._catalogo_map: dict[str, dict] = {}
        self._catalogo_entries: list[str] = []
        self._rows: list[ItemPedidoRow] = []

        self._apply_styles()
        self._build_ui()
        if catalogo:
            self.set_catalogo(catalogo)
        self._adicionar_linha(can_remove=True, focus=False)

        if auto_carregar:
            QTimer.singleShot(0, lambda: self.carregar_da_api(silencioso=True))

    def set_api_client(self, api_client, auto_carregar: bool = True):
        self.api_client = api_client
        if api_client is not None and auto_carregar:
            self.carregar_da_api(silencioso=True)

    def carregar_da_api(self, api_client=None, silencioso: bool = False) -> bool:
        cliente = api_client or self.api_client
        if cliente is None:
            return False

        try:
            if hasattr(cliente, "listar_produtos"):
                itens = cliente.listar_produtos(q="")
            else:
                http_client = ApiProdutosClient(
                    base_url=getattr(cliente, "base_url", API_BASE_URL_PADRAO),
                    api_key=getattr(cliente, "api_key", "") or getattr(cliente, "x_api_key", ""),
                )
                itens = http_client.listar_produtos(q="")
        except Exception as exc:
            if not silencioso:
                QMessageBox.warning(
                    self,
                    "API de Produtos",
                    f"Não foi possível carregar os produtos da API.\n\nDetalhe: {exc}",
                )
            return False

        self.set_catalogo(itens or [])
        return True

    def _gerar_numero_pedido(self) -> str:
        self._seq_pedido += 1
        prefixo = datetime.now().strftime("%Y%m%d")
        return f"PED-{prefixo}-{self._seq_pedido:03d}"

    def _enviar_pedido_api(self, payload: dict) -> dict:
        cliente = self.api_client
        if cliente is not None:
            for metodo in ("criar_pedido", "post_pedido"):
                fn = getattr(cliente, metodo, None)
                if callable(fn):
                    resultado = fn(payload)
                    if isinstance(resultado, dict):
                        return resultado

        base_url = (
            str(getattr(cliente, "base_url", "") or "").strip()
            or str(self.loja_info.get("api_base_url") or API_BASE_URL_PADRAO).strip()
        )
        api_key = (
            str(getattr(cliente, "api_key", "") or getattr(cliente, "x_api_key", "") or "").strip()
            or str(self.loja_info.get("api_key") or self.loja_info.get("x_api_key") or "").strip()
        )
        token = str(getattr(cliente, "token", "") or self.loja_info.get("token") or "").strip()

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["X-API-KEY"] = api_key
        if token:
            headers["Authorization"] = f"Bearer {token}"

        url = urljoin(base_url.rstrip("/") + "/", "api/v1/pedidos/")
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        if resp.status_code >= 400:
            try:
                detalhe = json.dumps(resp.json(), ensure_ascii=False)
            except Exception:
                detalhe = resp.text.strip()
            raise RuntimeError(f"HTTP {resp.status_code}: {detalhe or 'Falha ao criar pedido.'}")

        dados = resp.json()
        return dados if isinstance(dados, dict) else {}

    def set_catalogo(self, catalogo: list[dict]):
        normalizados = [
            _normalizar_catalogo_item(c)
            for c in (catalogo or [])
            if (c.get("codigo") or c.get("sku"))
        ]
        self._catalogo_map = {c["codigo"]: c for c in normalizados}
        self._catalogo_entries = [f"{c['codigo']} - {c['nome']}" for c in normalizados]

        if hasattr(self, "busca_completer"):
            self.busca_completer.setModel(QStringListModel(self._catalogo_entries, self.busca_completer))

        model = QStringListModel(self._catalogo_entries)
        for row in self._rows:
            row._catalogo_map = self._catalogo_map
            row.completer.setModel(model)
            row._atualizar_dados_catalogo(row.txt_codigo.text().strip().upper())

        if hasattr(self, "lbl_busca_thumb"):
            self._atualizar_miniatura_busca()
        self._atualizar_resumo()

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QFrame#card {{
                background-color: {COLOR_WHITE};
                border-radius: 14px;
                border: 1px solid #E2E8F0;
            }}
            QFrame#quickSearchCard {{
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }}
            QFrame#itemRowCard {{
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
            QFrame#totalCard {{
                background-color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_PRIMARY_HOVER};
                border-radius: 12px;
            }}
            QScrollArea#itemsScroll {{
                background: transparent;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
            QLineEdit#googleSearch {{
                background-color: {COLOR_WHITE};
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 20px;
                padding: 8px 16px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit#googleSearch:focus {{
                border-color: {COLOR_PRIMARY};
            }}
            QLineEdit, QSpinBox, QTextEdit {{
                background-color: {COLOR_WHITE};
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit#frozenPrice {{
                background-color: {COLOR_FROZEN_BG};
                border: 1.5px solid #CBD5E1;
                color: {COLOR_PRIMARY};
                font-weight: 700;
            }}
            QLineEdit#subtotalField {{
                background-color: {COLOR_PRIMARY_LIGHT};
                border: 1.5px solid #A5B4FC;
                color: {COLOR_PRIMARY};
                font-weight: 700;
            }}
            QLineEdit:focus, QSpinBox:focus, QTextEdit:focus {{
                border-color: {COLOR_PRIMARY};
            }}
            QPushButton#btnAddRow {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1.5px solid {COLOR_PRIMARY};
                border-radius: 8px;
                font-size: 18px;
                font-weight: bold;
            }}
            QPushButton#btnSecondary {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #A5B4FC;
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#btnSecondary:hover {{
                background-color: #C7D2FE;
            }}
            QPushButton#btnRemoveRow {{
                background-color: #FEE2E2;
                color: {COLOR_ERROR};
                border: 1px solid #FCA5A5;
                border-radius: 8px;
                font-weight: bold;
            }}
            QPushButton#btnPrimary {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton#btnPrimary:hover {{
                background-color: {COLOR_PRIMARY_HOVER};
            }}
        """)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        search_card = QFrame()
        search_card.setObjectName("quickSearchCard")
        search_layout = QHBoxLayout(search_card)
        search_layout.setContentsMargins(14, 10, 14, 10)
        search_layout.setSpacing(10)

        self.txt_busca_rapida = QLineEdit()
        self.txt_busca_rapida.setObjectName("googleSearch")
        self.txt_busca_rapida.setPlaceholderText("Pesquisar colchão, código ou modelo...")
        self.txt_busca_rapida.setClearButtonEnabled(True)

        self.busca_completer = QCompleter(self)
        self.busca_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.busca_completer.setFilterMode(Qt.MatchContains)
        self.busca_completer.setCompletionMode(QCompleter.PopupCompletion)
        self.busca_completer.setMaxVisibleItems(8)
        self.busca_completer.activated.connect(self._on_busca_rapida_selecionada)
        self.txt_busca_rapida.setCompleter(self.busca_completer)
        self.txt_busca_rapida.textChanged.connect(self._atualizar_miniatura_busca)
        self.txt_busca_rapida.returnPressed.connect(self._inserir_busca_no_carrinho)

        self.lbl_busca_thumb = QLabel("—")
        self.lbl_busca_thumb.setFixedSize(48, 34)
        self.lbl_busca_thumb.setAlignment(Qt.AlignCenter)
        self.lbl_busca_thumb.setStyleSheet(
            "background-color: #EEF2FF; border: 1px solid #CBD5E1; "
            f"border-radius: 6px; color: {COLOR_TEXT_MUTED}; font-size: 10px; font-weight: 700;"
        )

        self.spn_busca_qtd = QSpinBox()
        self.spn_busca_qtd.setRange(1, 9999)
        self.spn_busca_qtd.setValue(1)
        self.spn_busca_qtd.setFixedWidth(78)
        self.spn_busca_qtd.setAlignment(Qt.AlignCenter)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setObjectName("btnSecondary")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.clicked.connect(lambda: self.carregar_da_api(silencioso=False))

        btn_inserir = QPushButton("Inserir")
        btn_inserir.setObjectName("btnSecondary")
        btn_inserir.setCursor(QCursor(Qt.PointingHandCursor))
        btn_inserir.clicked.connect(self._inserir_busca_no_carrinho)

        search_layout.addWidget(self.txt_busca_rapida, 1)
        search_layout.addWidget(self.lbl_busca_thumb)
        search_layout.addWidget(self.spn_busca_qtd)
        search_layout.addWidget(btn_atualizar)
        search_layout.addWidget(btn_inserir)
        root.addWidget(search_card)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(10, 0, 10, 0)

        lbl_idx = QLabel("#")
        lbl_idx.setFixedWidth(30)
        lbl_foto = QLabel("Foto")
        lbl_foto.setFixedWidth(44)
        lbl_foto.setAlignment(Qt.AlignCenter)
        lbl_cod = QLabel("Código")
        lbl_desc = QLabel("Descrição")
        lbl_preco = QLabel("Preço congelado")
        lbl_preco.setFixedWidth(128)
        lbl_preco.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl_qtd = QLabel("Qtd")
        lbl_qtd.setFixedWidth(88)
        lbl_qtd.setAlignment(Qt.AlignCenter)
        lbl_sub = QLabel("Subtotal")
        lbl_sub.setFixedWidth(134)
        lbl_sub.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        btn_add = QPushButton("+")
        btn_add.setObjectName("btnAddRow")
        btn_add.setFixedSize(34, 34)
        btn_add.setToolTip("Adicionar nova linha")
        btn_add.setCursor(QCursor(Qt.PointingHandCursor))
        btn_add.clicked.connect(lambda: self._adicionar_linha(can_remove=True, focus=True))

        for w in (lbl_idx, lbl_foto, lbl_cod, lbl_desc, lbl_preco, lbl_qtd, lbl_sub):
            w.setStyleSheet(f"color: {COLOR_TEXT}; font-weight: 700; font-size: 12px;")

        header_row.addWidget(lbl_idx)
        header_row.addWidget(lbl_foto)
        header_row.addWidget(lbl_cod, 2)
        header_row.addWidget(lbl_desc, 2)
        header_row.addWidget(lbl_preco)
        header_row.addWidget(lbl_qtd)
        header_row.addWidget(lbl_sub)
        header_row.addWidget(btn_add)
        root.addLayout(header_row)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(6, 6, 6, 6)
        self.rows_layout.setSpacing(8)
        self.rows_layout.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("itemsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidget(self.rows_container)
        root.addWidget(self.scroll, 1)

        self.txt_obs = QTextEdit()
        self.txt_obs.setPlaceholderText("Observações de entrega, cor, prazo...")
        self.txt_obs.setFixedHeight(68)
        root.addWidget(self.txt_obs)

        footer = QHBoxLayout()
        footer.setSpacing(14)

        self.lbl_resumo = QLabel("Resumo: 0 item(ns) • 0 un.")
        self.lbl_resumo.setStyleSheet(
            f"background-color: #F1F5F9; color: {COLOR_TEXT}; "
            f"padding: 12px 16px; border-radius: 10px; font-weight: 600; font-size: 12px;"
        )

        total_card = QFrame()
        total_card.setObjectName("totalCard")
        total_card.setMinimumWidth(220)
        total_layout = QVBoxLayout(total_card)
        total_layout.setContentsMargins(16, 8, 16, 8)
        total_layout.setSpacing(1)

        lbl_total_titulo = QLabel("TOTAL DO PEDIDO")
        lbl_total_titulo.setStyleSheet(
            f"color: {COLOR_PRIMARY_LIGHT}; font-size: 10px; font-weight: 700; letter-spacing: 0.8px;"
        )
        self.lbl_total_valor = QLabel(formatar_moeda_brl(0.0))
        self.lbl_total_valor.setStyleSheet(
            f"color: {COLOR_WHITE}; font-size: 19px; font-weight: 800;"
        )
        total_layout.addWidget(lbl_total_titulo)
        total_layout.addWidget(self.lbl_total_valor)

        self.btn_resumo = QPushButton("Revisar e Enviar Pedido")
        self.btn_resumo.setObjectName("btnPrimary")
        self.btn_resumo.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_resumo.clicked.connect(self._abrir_resumo_e_enviar)

        footer.addWidget(self.lbl_resumo, 1)
        footer.addWidget(total_card)
        footer.addWidget(self.btn_resumo)
        root.addLayout(footer)

    def _atualizar_miniatura_busca(self):
        entry = self._resolver_produto_busca(self.txt_busca_rapida.text())
        _aplicar_miniatura(self.lbl_busca_thumb, entry, 44, 30)

    def _on_busca_rapida_selecionada(self, text: str):
        codigo = text.split(" - ", 1)[0].strip().upper()
        self.txt_busca_rapida.setText(codigo)
        self._atualizar_miniatura_busca()
        self.spn_busca_qtd.setFocus()
        self.spn_busca_qtd.selectAll()

    def _resolver_produto_busca(self, termo: str) -> dict | None:
        limpo = (termo or "").strip().upper()
        if not limpo:
            return None
        if " - " in limpo:
            limpo = limpo.split(" - ", 1)[0].strip()
        if limpo in self._catalogo_map:
            return self._catalogo_map[limpo]
        for codigo, entry in self._catalogo_map.items():
            if limpo in codigo or limpo in entry["nome"].upper():
                return entry
        return None

    def _inserir_busca_no_carrinho(self):
        termo = self.txt_busca_rapida.text().strip()
        if not termo:
            self.txt_busca_rapida.setFocus()
            return

        entry = self._resolver_produto_busca(termo)
        codigo = entry["codigo"] if entry else termo.split(" - ", 1)[0].strip().upper()
        qtd = self.spn_busca_qtd.value()

        if entry and entry.get("estoque", 0) > 0:
            qtd_atual = sum(
                r.spn_qtd.value()
                for r in self._rows
                if r.txt_codigo.text().strip().upper() == codigo
            )
            if qtd_atual + qtd > entry["estoque"]:
                QMessageBox.warning(
                    self,
                    "Estoque insuficiente",
                    f"Estoque disponível para {codigo}: {entry['estoque']} un.",
                )
                return

        for row in self._rows:
            if row.txt_codigo.text().strip().upper() == codigo:
                row.spn_qtd.setValue(row.spn_qtd.value() + qtd)
                self._posicionar_insercao_limpa()
                return

        if self._rows and not self._rows[-1].txt_codigo.text().strip():
            alvo = self._rows[-1]
        else:
            self._adicionar_linha(can_remove=True, focus=False)
            alvo = self._rows[-1]

        alvo.txt_codigo.setText(codigo)
        alvo.spn_qtd.setValue(qtd)
        self._posicionar_insercao_limpa()

    def _posicionar_insercao_limpa(self):
        popup = self.busca_completer.popup()
        if popup is not None:
            popup.hide()
        self.txt_busca_rapida.blockSignals(True)
        self.txt_busca_rapida.clear()
        self.txt_busca_rapida.blockSignals(False)
        self._atualizar_miniatura_busca()
        self.spn_busca_qtd.setValue(1)
        self._atualizar_resumo()
        self.txt_busca_rapida.setFocus()

    def _adicionar_linha(self, can_remove: bool = True, focus: bool = False):
        idx = len(self._rows) + 1
        row = ItemPedidoRow(
            index=idx,
            catalogo_entries=self._catalogo_entries,
            catalogo_map=self._catalogo_map,
            can_remove=True,
        )
        row.remove_requested.connect(self._remover_linha)
        row.codigo_confirmed.connect(self._on_codigo_confirmed)
        row.create_next_requested.connect(self._on_create_next)
        row.changed.connect(self._atualizar_resumo)

        self._rows.append(row)
        self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
        self._atualizar_resumo()
        if focus:
            row.txt_codigo.setFocus()

    def _remover_linha(self, row: QWidget):
        if len(self._rows) <= 1:
            if isinstance(row, ItemPedidoRow):
                row.reset_linha()
            self._atualizar_resumo()
            return
        self._rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.deleteLater()
        for i, r in enumerate(self._rows, start=1):
            r.lbl_idx.setText(f"#{i}")
        self._atualizar_resumo()

    def _on_codigo_confirmed(self, row: ItemPedidoRow):
        if not row.txt_codigo.text().strip():
            row.txt_codigo.setFocus()
            return
        row.spn_qtd.setFocus()
        row.spn_qtd.selectAll()

    def _on_create_next(self, row: ItemPedidoRow):
        if not row.txt_codigo.text().strip():
            row.txt_codigo.setFocus()
            return
        if row is self._rows[-1]:
            self._adicionar_linha(can_remove=True, focus=True)
        else:
            prox = self._rows[self._rows.index(row) + 1]
            prox.txt_codigo.setFocus()

    def _coletar_itens(self) -> list[dict]:
        itens = []
        for row in self._rows:
            item = row.get_item()
            if item:
                itens.append(item)
        return itens

    def _atualizar_resumo(self):
        itens = self._coletar_itens()
        total_unidades = sum(i["quantidade"] for i in itens)
        total_valor = sum(i["subtotal"] for i in itens)
        codigos = ", ".join(f"{i['codigo']} (x{i['quantidade']})" for i in itens[:3])
        extra = f" +{len(itens) - 3}" if len(itens) > 3 else ""
        detalhe = f" — {codigos}{extra}" if codigos else ""
        self.lbl_resumo.setText(f"Resumo: {len(itens)} item(ns) • {total_unidades} un.{detalhe}")
        self.lbl_total_valor.setText(formatar_moeda_brl(total_valor))

    def _abrir_resumo_e_enviar(self):
        itens = self._coletar_itens()
        if not itens:
            QMessageBox.warning(self, "Atenção", "Informe pelo menos um código de colchão.")
            return

        obs = self.txt_obs.toPlainText().strip()
        dialog = ResumoPedidoDialog(itens, obs, self)
        if dialog.exec() != QDialog.Accepted:
            return

        numero_pedido = self._gerar_numero_pedido()
        payload = {
            "numero": numero_pedido,
            "obs": obs,
            "itens": [
                {
                    "id": item["id"],
                    "codigo": item["codigo"],
                    "descricao": item["descricao"],
                    "quantidade": item["quantidade"],
                    "preco_congelado": f"{float(item['preco_congelado']):.2f}",
                }
                for item in itens
            ],
        }

        self.btn_resumo.setEnabled(False)
        try:
            pedido_api = self._enviar_pedido_api(payload)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Erro ao enviar pedido",
                f"Não foi possível registar o pedido na API.\n\nDetalhe: {exc}",
            )
            return
        finally:
            self.btn_resumo.setEnabled(True)

        total_valor = sum(i["subtotal"] for i in itens)
        pedido = {
            "numero": pedido_api.get("numero") or numero_pedido,
            "loja": dict(self.loja_info),
            "parceiro_cnpj": pedido_api.get("parceiro_cnpj") or self.loja_info.get("cnpj", ""),
            "loja_nome": pedido_api.get("loja_nome") or self.loja_info.get("nome", ""),
            "itens": pedido_api.get("itens") or itens,
            "total_congelado": pedido_api.get("total_congelado", total_valor),
            "status": pedido_api.get("status") or "Criado",
            "dia_criacao": pedido_api.get("dia_criacao"),
            "dia_semana": pedido_api.get("dia_semana"),
            "criado_em": pedido_api.get("criado_em"),
            "obs": pedido_api.get("obs", obs),
        }
        self.pedido_criado.emit(pedido)
        self._resetar()
        QMessageBox.information(
            self,
            "Pedidos",
            f"Pedido {pedido['numero']} registado com sucesso (status: {pedido['status']}).",
        )

    def _resetar(self):
        for row in self._rows:
            popup = row.completer.popup()
            if popup is not None:
                popup.hide()
            self.rows_layout.removeWidget(row)
            row.deleteLater()
        self._rows.clear()

        if hasattr(self, "txt_busca_rapida"):
            self.txt_busca_rapida.blockSignals(True)
            self.txt_busca_rapida.clear()
            self.txt_busca_rapida.blockSignals(False)
            self._atualizar_miniatura_busca()
        if hasattr(self, "spn_busca_qtd"):
            self.spn_busca_qtd.setValue(1)
        self.txt_obs.clear()
        self.scroll.verticalScrollBar().setValue(0)
        self.scroll.horizontalScrollBar().setValue(0)

        self._adicionar_linha(can_remove=True, focus=False)
        self._rows[0].reset_linha()
        self._atualizar_resumo()
