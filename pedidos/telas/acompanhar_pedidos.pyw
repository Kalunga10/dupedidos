from datetime import datetime
import json
import re
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QPushButton,
    QFrame,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
)

try:
    from telas.produtos import API_BASE_URL_PADRAO
except ImportError:
    try:
        from produtos import API_BASE_URL_PADRAO
    except ImportError:
        API_BASE_URL_PADRAO = "http://127.0.0.1:8000"

# --- PALETA ALINHADA AO principal.pyw / novo_pedido.pyw ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_SUCCESS_BG = "#DCFCE7"
COLOR_SUCCESS_FG = "#166534"
COLOR_WARN_BG = "#FEF3C7"
COLOR_WARN_FG = "#92400E"
COLOR_INFO_BG = "#DBEAFE"
COLOR_INFO_FG = "#1E40AF"
COLOR_CANCEL_BG = "#FEE2E2"
COLOR_CANCEL_FG = "#991B1B"

STATUS_OPCOES = [
    "Todos",
    "Criado",
    "Em análise",
    "Aprovado",
    "Em produção",
    "Faturado",
    "Em rota",
    "Entregue",
    "Enviado",
    "Cancelado",
]


def formatar_moeda_brl(valor: float) -> str:
    try:
        num = float(valor or 0.0)
    except (TypeError, ValueError):
        num = 0.0
    return f"R$ {num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _formatar_data_hora(pedido: dict) -> str:
    criado_em = str(pedido.get("criado_em") or "").strip()
    if criado_em:
        try:
            dt = datetime.fromisoformat(criado_em.replace("Z", "+00:00"))
            return dt.astimezone().strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return criado_em[:16]
    dia = str(pedido.get("dia_criacao") or "").strip()
    if dia:
        semana = str(pedido.get("dia_semana") or "").strip()
        return f"{dia} ({semana})" if semana else dia
    return "—"


def _normalizar_chave_nfe(chave: str) -> str:
    return re.sub(r"\D", "", chave or "")


def _formatar_chave_nfe(chave: str) -> str:
    digitos = _normalizar_chave_nfe(chave)
    if not digitos:
        return ""
    return " ".join(digitos[i : i + 4] for i in range(0, len(digitos), 4))


class DetalhesPedidoDialog(QDialog):
    """Modal com os itens, preços congelados, subtotais, NF-e e observações do pedido."""

    entrega_confirmada = Signal(dict)

    def __init__(
        self,
        pedido: dict,
        api_base_url: str = API_BASE_URL_PADRAO,
        headers: dict | None = None,
        api_client=None,
        parent=None,
    ):
        super().__init__(parent)
        self._pedido = dict(pedido)
        self._api_base_url = api_base_url
        self._headers = dict(headers or {})
        self._api_client = api_client

        numero = self._pedido.get("numero", "—")
        self.setWindowTitle(f"Detalhes do Pedido — {numero}")
        self.resize(800, 490)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.cabecalho = QLabel()
        self.cabecalho.setStyleSheet(
            f"background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; "
            f"padding: 10px 14px; border-radius: 8px; font-size: 12px;"
        )
        layout.addWidget(self.cabecalho)
        self._atualizar_cabecalho()

        self.box_nf = QFrame()
        self.box_nf.setStyleSheet(
            "background-color: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 8px;"
        )
        nf_layout = QHBoxLayout(self.box_nf)
        nf_layout.setContentsMargins(12, 8, 12, 8)
        nf_layout.setSpacing(10)

        self.lbl_nf = QLabel()
        self.lbl_nf.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px;")
        self.lbl_nf.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.btn_copiar_nf = QPushButton("Copiar chave")
        self.btn_copiar_nf.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_copiar_nf.setStyleSheet(
            f"background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; "
            f"border: 1px solid #A5B4FC; border-radius: 6px; padding: 4px 10px; font-weight: 700;"
        )
        self.btn_copiar_nf.clicked.connect(self._copiar_chave_nfe)

        self.btn_baixar_nf = QPushButton("Baixar NF-e")
        self.btn_baixar_nf.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_baixar_nf.setEnabled(False)
        self.btn_baixar_nf.setToolTip("Download da NF-e será habilitado na próxima integração de API.")
        self.btn_baixar_nf.setStyleSheet(
            f"background-color: {COLOR_WHITE}; color: {COLOR_PRIMARY}; "
            f"border: 1px solid #CBD5E1; border-radius: 6px; padding: 4px 10px; font-weight: 700;"
        )
        self.btn_baixar_nf.clicked.connect(self._baixar_nfe)

        nf_layout.addWidget(self.lbl_nf, 1)
        nf_layout.addWidget(self.btn_copiar_nf)
        nf_layout.addWidget(self.btn_baixar_nf)
        layout.addWidget(self.box_nf)
        self._atualizar_bloco_nf()

        itens = self._pedido.get("itens", [])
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
            qtd = int(item.get("quantidade", 0))
            preco = float(item.get("preco_congelado", 0.0))
            subtotal = float(item.get("subtotal", qtd * preco))
            total_unidades += qtd
            total_valor += subtotal

            tabela.setItem(row, 0, QTableWidgetItem(str(item.get("codigo", ""))))
            tabela.setItem(row, 1, QTableWidgetItem(str(item.get("descricao", ""))))

            item_qtd = QTableWidgetItem(str(qtd))
            item_qtd.setTextAlignment(Qt.AlignCenter)
            tabela.setItem(row, 2, item_qtd)

            item_preco = QTableWidgetItem(formatar_moeda_brl(preco))
            item_preco.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tabela.setItem(row, 3, item_preco)

            item_sub = QTableWidgetItem(formatar_moeda_brl(subtotal))
            item_sub.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tabela.setItem(row, 4, item_sub)

        layout.addWidget(tabela, 1)

        obs = (self._pedido.get("obs") or "").strip()
        if obs:
            lbl_obs = QLabel(f"<b>Observações:</b> {obs}")
            lbl_obs.setWordWrap(True)
            lbl_obs.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px;")
            layout.addWidget(lbl_obs)

        total_congelado = float(self._pedido.get("total_congelado", total_valor))
        lbl_total = QLabel(
            f"Itens: {len(itens)} • Unidades: {total_unidades} • "
            f"Total Congelado: {formatar_moeda_brl(total_congelado)}"
        )
        lbl_total.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 13px;")
        layout.addWidget(lbl_total)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self._buttons.button(QDialogButtonBox.Close).setText("Fechar")
        self._buttons.rejected.connect(self.reject)

        self.btn_confirmar_entrega = QPushButton("Confirmar entrega")
        self.btn_confirmar_entrega.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_confirmar_entrega.setStyleSheet(
            f"background-color: {COLOR_PRIMARY}; color: {COLOR_WHITE}; "
            f"border: none; border-radius: 7px; padding: 6px 14px; font-weight: 700;"
        )
        self.btn_confirmar_entrega.clicked.connect(self._confirmar_entrega)
        self._buttons.addButton(self.btn_confirmar_entrega, QDialogButtonBox.ActionRole)
        layout.addWidget(self._buttons)

        self._atualizar_estado_entrega()

    def _atualizar_cabecalho(self):
        numero = self._pedido.get("numero", "—")
        status = self._pedido.get("status", "Criado")
        data_hora = _formatar_data_hora(self._pedido)
        loja = self._pedido.get("loja") or {}
        nome_loja = (
            self._pedido.get("loja_nome")
            or loja.get("nome_fantasia")
            or loja.get("razao_social")
            or loja.get("nome")
            or "—"
        )
        cnpj = self._pedido.get("parceiro_cnpj") or loja.get("cnpj") or "—"

        self.cabecalho.setText(
            f"<b>Pedido:</b> {numero} &nbsp;•&nbsp; "
            f"<b>Status:</b> {status} &nbsp;•&nbsp; "
            f"<b>Data:</b> {data_hora}<br>"
            f"<b>Loja:</b> {nome_loja} &nbsp;•&nbsp; <b>CNPJ:</b> {cnpj}"
        )

    def _atualizar_bloco_nf(self):
        status_atual = str(self._pedido.get("status") or "").strip()
        chave = _normalizar_chave_nfe(str(self._pedido.get("chave_nf") or ""))
        visivel = status_atual in ("Faturado", "Em rota", "Entregue") and bool(chave)
        self.box_nf.setVisible(visivel)
        if visivel:
            self.lbl_nf.setText(
                f"<b>NF-e:</b> <span style='font-family: Consolas, monospace;'>"
                f"{_formatar_chave_nfe(chave)}</span>"
            )
            habilitar_download = bool(
                self._api_client is not None and hasattr(self._api_client, "baixar_nfe")
            )
            self.btn_baixar_nf.setEnabled(habilitar_download)

    def _copiar_chave_nfe(self):
        chave = _normalizar_chave_nfe(str(self._pedido.get("chave_nf") or ""))
        if not chave:
            return
        QApplication.clipboard().setText(chave)
        QMessageBox.information(self, "NF-e", "Chave da NF-e copiada para a área de transferência.")

    def _baixar_nfe(self):
        pedido_id = self._pedido.get("id")
        if self._api_client is None or not hasattr(self._api_client, "baixar_nfe"):
            QMessageBox.information(self, "NF-e", "Download da NF-e ainda não configurado.")
            return
        try:
            self._api_client.baixar_nfe(pedido_id=pedido_id, chave_nf=self._pedido.get("chave_nf"))
        except Exception as exc:
            QMessageBox.critical(self, "NF-e", f"Falha ao baixar a NF-e.\n\nDetalhe: {exc}")

    def _atualizar_estado_entrega(self):
        status_atual = str(self._pedido.get("status") or "").strip()
        pode_confirmar = status_atual == "Em rota"
        self.btn_confirmar_entrega.setVisible(pode_confirmar)
        if not pode_confirmar:
            self.btn_confirmar_entrega.hide()
            self._buttons.removeButton(self.btn_confirmar_entrega)

    def _confirmar_entrega(self):
        pedido_id = self._pedido.get("id")
        if not pedido_id:
            QMessageBox.warning(self, "Pedidos", "Pedido sem ID da API para confirmar entrega.")
            return

        resposta = QMessageBox.question(
            self,
            "Confirmar entrega",
            f"Confirma o recebimento do pedido {self._pedido.get('numero', '')}?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if resposta != QMessageBox.Yes:
            return

        self.btn_confirmar_entrega.setEnabled(False)
        try:
            if self._api_client is not None and hasattr(self._api_client, "confirmar_entrega_pedido"):
                atualizado = self._api_client.confirmar_entrega_pedido(pedido_id)
            else:
                url = urljoin(
                    self._api_base_url.rstrip("/") + "/",
                    f"api/v1/pedidos/{pedido_id}/confirmar-entrega/",
                )
                resp = requests.post(url, headers=self._headers, timeout=15)
                if resp.status_code >= 400:
                    try:
                        detalhe = json.dumps(resp.json(), ensure_ascii=False)
                    except Exception:
                        detalhe = resp.text.strip()
                    raise RuntimeError(f"HTTP {resp.status_code}: {detalhe or 'Falha ao confirmar entrega.'}")
                atualizado = resp.json()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Erro ao confirmar entrega",
                f"Não foi possível confirmar a entrega.\n\nDetalhe: {exc}",
            )
            self.btn_confirmar_entrega.setEnabled(True)
            return

        if isinstance(atualizado, dict):
            self._pedido.update(atualizado)
        else:
            self._pedido["status"] = "Entregue"

        self._atualizar_cabecalho()
        self._atualizar_bloco_nf()
        self._atualizar_estado_entrega()
        self.entrega_confirmada.emit(dict(self._pedido))
        QMessageBox.information(self, "Pedidos", "Entrega confirmada com sucesso.")
        self.accept()


class AcompanharPedidosPage(QFrame):
    """Tela para acompanhar pedidos criados, filtrar por status/código e inspecionar detalhes."""

    pedido_selecionado = Signal(dict)
    entrega_confirmada = Signal(dict)

    def __init__(
        self,
        pedidos: list[dict] | None = None,
        loja_info: dict | None = None,
        parceiro_info: dict | None = None,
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
        self.api_client = api_client
        self.api_base_url = (
            (api_base_url or "").strip()
            or str(getattr(api_client, "base_url", "") or "").strip()
            or str(self.loja_info.get("api_base_url") or API_BASE_URL_PADRAO).strip()
        )
        self.api_key = (
            (api_key or "").strip()
            or str(getattr(api_client, "api_key", "") or getattr(api_client, "x_api_key", "") or "").strip()
            or str(self.loja_info.get("api_key") or self.loja_info.get("x_api_key") or "").strip()
        )

        self._pedidos: list[dict] = []
        self._pedidos_filtrados: list[dict] = []

        self._apply_styles()
        self._build_ui()

        for pedido in pedidos or []:
            self.adicionar_pedido(pedido, atualizar_ui=False)
        self._aplicar_filtros()

        if auto_carregar:
            QTimer.singleShot(0, lambda: self.carregar_da_api(silencioso=True))

    def set_api_client(self, api_client, auto_carregar: bool = True):
        self.api_client = api_client
        if api_client is not None:
            self.api_base_url = (
                str(getattr(api_client, "base_url", "") or "").strip() or self.api_base_url
            )
            self.api_key = (
                str(
                    getattr(api_client, "api_key", "")
                    or getattr(api_client, "x_api_key", "")
                    or ""
                ).strip()
                or self.api_key
            )
        if auto_carregar:
            self.carregar_da_api(silencioso=True)

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        token = str(getattr(self.api_client, "token", "") or self.loja_info.get("token") or "").strip()
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def carregar_da_api(self, api_client=None, silencioso: bool = False) -> bool:
        cliente = api_client or self.api_client
        if cliente is not None:
            self.api_client = cliente
            self.api_base_url = (
                str(getattr(cliente, "base_url", "") or "").strip() or self.api_base_url
            )
            self.api_key = (
                str(
                    getattr(cliente, "api_key", "")
                    or getattr(cliente, "x_api_key", "")
                    or ""
                ).strip()
                or self.api_key
            )

        params = {}
        status_alvo = self.cmb_status.currentText() if hasattr(self, "cmb_status") else "Todos"
        if status_alvo and status_alvo != "Todos":
            params["status"] = "Criado" if status_alvo == "Criados" else status_alvo

        try:
            if cliente is not None and hasattr(cliente, "listar_pedidos"):
                dados = cliente.listar_pedidos(params=params)
            else:
                url = urljoin(self.api_base_url.rstrip("/") + "/", "api/v1/pedidos/")
                resp = requests.get(url, params=params, headers=self._headers(), timeout=15)
                if resp.status_code >= 400:
                    try:
                        detalhe = json.dumps(resp.json(), ensure_ascii=False)
                    except Exception:
                        detalhe = resp.text.strip()
                    raise RuntimeError(f"HTTP {resp.status_code}: {detalhe or 'Falha ao listar pedidos.'}")
                dados = resp.json()
        except Exception as exc:
            if not silencioso:
                QMessageBox.warning(
                    self,
                    "Pedidos",
                    f"Não foi possível carregar os pedidos da API.\n\nDetalhe: {exc}",
                )
            return False

        if isinstance(dados, dict) and "results" in dados:
            lista = list(dados["results"] or [])
        elif isinstance(dados, list):
            lista = dados
        else:
            lista = []

        self.set_pedidos(lista)
        return True

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QFrame#card {{
                background-color: {COLOR_WHITE};
                border-radius: 14px;
                border: 1px solid #E2E8F0;
            }}
            QFrame#kpiCard {{
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }}
            QFrame#kpiHighlight {{
                background-color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_PRIMARY_HOVER};
                border-radius: 12px;
            }}
            QLineEdit, QComboBox {{
                background-color: {COLOR_WHITE};
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit:focus, QComboBox:focus {{
                border-color: {COLOR_PRIMARY};
            }}
            QTableWidget {{
                background-color: {COLOR_WHITE};
                border: 1px solid #E2E8F0;
                border-radius: 10px;
                gridline-color: #E2E8F0;
                font-size: 12px;
                color: {COLOR_TEXT};
            }}
            QHeaderView::section {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                font-weight: 700;
                padding: 8px 10px;
                border: none;
                border-bottom: 1px solid #CBD5E1;
            }}
            QPushButton#btnSecondary {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #A5B4FC;
                border-radius: 7px;
                padding: 5px 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#btnSecondary:hover {{
                background-color: #C7D2FE;
            }}
        """)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)

        self.lbl_kpi_total, card_total = self._criar_kpi("PEDIDOS", "0", highlight=False)
        self.lbl_kpi_analise, card_analise = self._criar_kpi("EM ANÁLISE", "0", highlight=False)
        self.lbl_kpi_unidades, card_unidades = self._criar_kpi("UNIDADES", "0", highlight=False)
        self.lbl_kpi_valor, card_valor = self._criar_kpi(
            "TOTAL CONGELADO", formatar_moeda_brl(0.0), highlight=True
        )

        kpi_row.addWidget(card_total, 1)
        kpi_row.addWidget(card_analise, 1)
        kpi_row.addWidget(card_unidades, 1)
        kpi_row.addWidget(card_valor, 2)
        root.addLayout(kpi_row)

        filtros_row = QHBoxLayout()
        filtros_row.setSpacing(10)

        self.txt_busca = QLineEdit()
        self.txt_busca.setPlaceholderText("Buscar por número, NF-e, código de item ou observação...")
        self.txt_busca.setClearButtonEnabled(True)
        self.txt_busca.textChanged.connect(self._aplicar_filtros)

        self.cmb_status = QComboBox()
        self.cmb_status.addItems(STATUS_OPCOES)
        self.cmb_status.setFixedWidth(175)
        self.cmb_status.currentTextChanged.connect(self._aplicar_filtros)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setObjectName("btnSecondary")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.clicked.connect(lambda: self.carregar_da_api(silencioso=False))

        btn_limpar = QPushButton("Limpar filtros")
        btn_limpar.setObjectName("btnSecondary")
        btn_limpar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_limpar.clicked.connect(self._limpar_filtros)

        filtros_row.addWidget(self.txt_busca, 1)
        filtros_row.addWidget(self.cmb_status)
        filtros_row.addWidget(btn_atualizar)
        filtros_row.addWidget(btn_limpar)
        root.addLayout(filtros_row)

        self.tabela = QTableWidget(0, 7)
        self.tabela.setHorizontalHeaderLabels([
            "Número", "Data/Hora", "Itens", "Unidades", "Total Congelado", "Status", "Ações"
        ])
        header = self.tabela.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.cellDoubleClicked.connect(self._abrir_detalhes_por_linha)
        root.addWidget(self.tabela, 1)

        rodape = QHBoxLayout()
        self.lbl_contador = QLabel("Exibindo 0 pedido(s)")
        self.lbl_contador.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-weight: 600;")
        rodape.addWidget(self.lbl_contador)
        rodape.addStretch()
        root.addLayout(rodape)

    def _criar_kpi(self, titulo: str, valor: str, highlight: bool = False):
        card = QFrame()
        card.setObjectName("kpiHighlight" if highlight else "kpiCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(
            f"color: {COLOR_PRIMARY_LIGHT if highlight else COLOR_TEXT_MUTED}; "
            f"font-size: 10px; font-weight: 700; letter-spacing: 0.7px;"
        )
        lbl_v = QLabel(valor)
        lbl_v.setStyleSheet(
            f"color: {COLOR_WHITE if highlight else COLOR_PRIMARY}; "
            f"font-size: 18px; font-weight: 800;"
        )
        layout.addWidget(lbl_t)
        layout.addWidget(lbl_v)
        return lbl_v, card

    def adicionar_pedido(self, pedido: dict, atualizar_ui: bool = True):
        """Recebe um dicionário emitido por CriarPedidoPage.pedido_criado ou da API."""
        copia = dict(pedido)
        copia.setdefault("criado_em", datetime.now().strftime("%d/%m/%Y %H:%M"))
        copia.setdefault("status", "Criado")
        itens = copia.get("itens", [])
        if "total_congelado" not in copia:
            copia["total_congelado"] = sum(
                float(i.get("subtotal", float(i.get("preco_congelado", 0.0)) * int(i.get("quantidade", 0))))
                for i in itens
            )

        numero = copia.get("numero")
        pedido_id = copia.get("id")
        self._pedidos = [
            p for p in self._pedidos
            if not (
                (pedido_id is not None and p.get("id") == pedido_id)
                or (numero and p.get("numero") == numero)
            )
        ]
        self._pedidos.insert(0, copia)
        if atualizar_ui:
            self._aplicar_filtros()

    def set_pedidos(self, pedidos: list[dict]):
        self._pedidos = []
        for pedido in pedidos:
            self.adicionar_pedido(pedido, atualizar_ui=False)
        self._aplicar_filtros()

    def _limpar_filtros(self):
        self.txt_busca.clear()
        self.cmb_status.setCurrentIndex(0)

    def _aplicar_filtros(self):
        termo = self.txt_busca.text().strip().lower()
        status_alvo = self.cmb_status.currentText()
        if status_alvo == "Criados":
            status_alvo = "Criado"

        filtrados = []
        for pedido in self._pedidos:
            status = pedido.get("status", "Criado")
            if status_alvo != "Todos" and status != status_alvo:
                continue

            if termo:
                numero = str(pedido.get("numero", "")).lower()
                obs = str(pedido.get("obs", "")).lower()
                loja_nome = str(pedido.get("loja_nome", "")).lower()
                chave_nf = _normalizar_chave_nfe(str(pedido.get("chave_nf", ""))).lower()
                codigos = " ".join(str(i.get("codigo", "")).lower() for i in pedido.get("itens", []))
                if (
                    termo not in numero
                    and termo not in obs
                    and termo not in loja_nome
                    and termo not in chave_nf
                    and termo not in codigos
                ):
                    continue

            filtrados.append(pedido)

        self._pedidos_filtrados = filtrados
        self._renderizar_tabela()
        self._atualizar_kpis()

    def _renderizar_tabela(self):
        self.tabela.setRowCount(len(self._pedidos_filtrados))

        for row_idx, pedido in enumerate(self._pedidos_filtrados):
            itens = pedido.get("itens", [])
            qtd_total = sum(int(i.get("quantidade", 0)) for i in itens)
            total_congelado = float(pedido.get("total_congelado", 0.0))
            status = pedido.get("status", "Criado")

            self.tabela.setItem(row_idx, 0, QTableWidgetItem(str(pedido.get("numero", "—"))))
            self.tabela.setItem(row_idx, 1, QTableWidgetItem(_formatar_data_hora(pedido)))

            item_qtd_itens = QTableWidgetItem(str(len(itens)))
            item_qtd_itens.setTextAlignment(Qt.AlignCenter)
            self.tabela.setItem(row_idx, 2, item_qtd_itens)

            item_qtd_un = QTableWidgetItem(str(qtd_total))
            item_qtd_un.setTextAlignment(Qt.AlignCenter)
            self.tabela.setItem(row_idx, 3, item_qtd_un)

            item_valor = QTableWidgetItem(formatar_moeda_brl(total_congelado))
            item_valor.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tabela.setItem(row_idx, 4, item_valor)

            lbl_status = QLabel(status)
            lbl_status.setAlignment(Qt.AlignCenter)
            lbl_status.setStyleSheet(self._estilo_status(status))
            self.tabela.setCellWidget(row_idx, 5, lbl_status)

            btn_ver = QPushButton("Detalhes")
            btn_ver.setObjectName("btnSecondary")
            btn_ver.setCursor(QCursor(Qt.PointingHandCursor))
            btn_ver.clicked.connect(lambda _checked=False, p=pedido: self._abrir_detalhes(p))
            self.tabela.setCellWidget(row_idx, 6, btn_ver)

        self.lbl_contador.setText(
            f"Exibindo {len(self._pedidos_filtrados)} de {len(self._pedidos)} pedido(s)"
        )

    def _estilo_status(self, status: str) -> str:
        cores = {
            "Criado": (COLOR_INFO_BG, COLOR_INFO_FG),
            "Em análise": (COLOR_WARN_BG, COLOR_WARN_FG),
            "Aprovado": (COLOR_SUCCESS_BG, COLOR_SUCCESS_FG),
            "Em produção": (COLOR_INFO_BG, COLOR_INFO_FG),
            "Faturado": (COLOR_PRIMARY_LIGHT, COLOR_PRIMARY),
            "Em rota": (COLOR_WARN_BG, COLOR_WARN_FG),
            "Entregue": (COLOR_SUCCESS_BG, COLOR_SUCCESS_FG),
            "Enviado": (COLOR_PRIMARY_LIGHT, COLOR_PRIMARY),
            "Cancelado": (COLOR_CANCEL_BG, COLOR_CANCEL_FG),
        }
        bg, fg = cores.get(status, ("#F1F5F9", COLOR_TEXT))
        return (
            f"background-color: {bg}; color: {fg}; font-weight: 700; "
            f"font-size: 11px; border-radius: 6px; padding: 4px 10px; margin: 4px 8px;"
        )

    def _atualizar_kpis(self):
        total_pedidos = len(self._pedidos_filtrados)
        em_analise = sum(
            1 for p in self._pedidos_filtrados if p.get("status") == "Em análise"
        )
        total_unidades = sum(
            int(i.get("quantidade", 0))
            for p in self._pedidos_filtrados
            for i in p.get("itens", [])
        )
        total_valor = sum(float(p.get("total_congelado", 0.0)) for p in self._pedidos_filtrados)

        self.lbl_kpi_total.setText(str(total_pedidos))
        self.lbl_kpi_analise.setText(str(em_analise))
        self.lbl_kpi_unidades.setText(str(total_unidades))
        self.lbl_kpi_valor.setText(formatar_moeda_brl(total_valor))

    def _abrir_detalhes_por_linha(self, row: int, _col: int):
        if 0 <= row < len(self._pedidos_filtrados):
            self._abrir_detalhes(self._pedidos_filtrados[row])

    def _abrir_detalhes(self, pedido: dict):
        self.pedido_selecionado.emit(pedido)
        dialog = DetalhesPedidoDialog(
            pedido,
            api_base_url=self.api_base_url,
            headers=self._headers(),
            api_client=self.api_client,
            parent=self,
        )
        dialog.entrega_confirmada.connect(self._on_entrega_confirmada)
        dialog.exec()

    def _on_entrega_confirmada(self, pedido_atualizado: dict):
        self.adicionar_pedido(pedido_atualizado, atualizar_ui=True)
        self.entrega_confirmada.emit(pedido_atualizado)
