from datetime import datetime
import json
import re
from urllib.parse import urljoin
import requests
from PySide6.QtCore import QDate, Qt, Signal, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

try:
    from telas.produtos import API_BASE_URL_PADRAO
except ImportError:
    try:
        from produtos import API_BASE_URL_PADRAO
    except ImportError:
        API_BASE_URL_PADRAO = "http://127.0.0.1:8000"

# --- PALETA ALINHADA AO principal.pyw ---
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

PERIODO_RE = re.compile(r"^(0[1-9]|1[0-2])/\d{4}$")


def formatar_moeda_brl(valor: float) -> str:
    try:
        num = float(valor or 0.0)
    except (TypeError, ValueError):
        num = 0.0
    return f"R$ {num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _to_int(valor, default: int = 0) -> int:
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return default


def _to_float(valor, default: float = 0.0) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return default


class ResumoAcertoDialog(QDialog):
    """Modal de conferência antes de fechar o acerto com a indústria."""

    def __init__(self, itens: list[dict], periodo: str, total_acerto: float, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Conferência de Acerto — {periodo or 'Período atual'}")
        self.resize(780, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        lbl_info = QLabel(
            f"<b>Período:</b> {periodo or 'Não informado'} &nbsp;•&nbsp; "
            f"<b>Regra:</b> Vendido = Pedido entregue − Contado no fim do mês"
        )
        lbl_info.setStyleSheet(
            f"background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; "
            f"padding: 10px 14px; border-radius: 8px; font-size: 12px;"
        )
        layout.addWidget(lbl_info)

        tabela = QTableWidget(len(itens), 5)
        tabela.setHorizontalHeaderLabels(["Código", "Descrição", "Pedido", "Contado", "Vendido / Acerto"])
        hdr = tabela.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        tabela.setSelectionMode(QTableWidget.NoSelection)

        for row, item in enumerate(itens):
            tabela.setItem(row, 0, QTableWidgetItem(item["codigo"]))
            tabela.setItem(row, 1, QTableWidgetItem(item["descricao"]))

            it_ped = QTableWidgetItem(str(item["qtd_pedida"]))
            it_ped.setTextAlignment(Qt.AlignCenter)
            tabela.setItem(row, 2, it_ped)

            it_cnt = QTableWidgetItem(str(item["qtd_contada"]))
            it_cnt.setTextAlignment(Qt.AlignCenter)
            tabela.setItem(row, 3, it_cnt)

            it_ac = QTableWidgetItem(
                f"{item['qtd_vendida']} un. • {formatar_moeda_brl(item['valor_acerto'])}"
            )
            it_ac.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tabela.setItem(row, 4, it_ac)

        layout.addWidget(tabela, 1)

        total_vendido = sum(item["qtd_vendida"] for item in itens)
        lbl_total = QLabel(
            f"Total vendido: {total_vendido} unidade(s) • "
            f"Valor total a acertar: {formatar_moeda_brl(total_acerto)}"
        )
        lbl_total.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 800; font-size: 13px;")
        layout.addWidget(lbl_total)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        buttons.button(QDialogButtonBox.Ok).setText("Confirmar Acerto")
        buttons.button(QDialogButtonBox.Cancel).setText("Voltar e Conferir")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class InventarioPage(QFrame):
    """Tela de Inventário (Estoques > Inventário) com bipagem e acerto com a indústria."""

    acerto_concluido = Signal(dict)

    def __init__(
        self,
        itens: list[dict] | None = None,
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

        self._itens: list[dict] = [self._normalizar_item(i) for i in (itens or [])]
        self._status_acerto: str = "Aberto"
        self._usando_fallback_api = False

        self._apply_styles()
        self._build_ui()
        self._renderizar_tabela()
        self._atualizar_cards()

        if auto_carregar:
            QTimer.singleShot(0, lambda: self.carregar_da_api(silencioso=True))

    @staticmethod
    def _normalizar_item(item: dict) -> dict:
        return {
            "codigo": str(item.get("codigo", "")).strip().upper(),
            "descricao": str(item.get("descricao") or item.get("nome") or "Item").strip(),
            "qtd_pedida": _to_int(item.get("qtd_pedida", item.get("pedido", item.get("saldo_inicial", 0)))),
            "qtd_contada": _to_int(item.get("qtd_contada", item.get("contado", 0))),
            "preco_acerto": _to_float(item.get("preco_acerto", item.get("preco", 0.0))),
        }

    def _periodo_normalizado(self, periodo: str = "") -> str:
        valor = (periodo or "").strip()
        if PERIODO_RE.match(valor):
            return valor
        if hasattr(self, "dt_periodo") and isinstance(self.dt_periodo, QDateEdit):
            return self.dt_periodo.date().toString("MM/yyyy")
        return datetime.now().strftime("%m/%Y")

    def _definir_periodo_ui(self, periodo: str):
        if not hasattr(self, "dt_periodo") or not PERIODO_RE.match(periodo):
            return
        mes_str, ano_str = periodo.split("/")
        nova_data = QDate(int(ano_str), int(mes_str), 1)
        if nova_data.isValid():
            self.dt_periodo.blockSignals(True)
            self.dt_periodo.setDate(nova_data)
            self.dt_periodo.blockSignals(False)

    def _on_periodo_calendario_alterado(self, nova_data: QDate):
        if not nova_data.isValid():
            return
        periodo = nova_data.toString("MM/yyyy")
        self.carregar_da_api(periodo=periodo, silencioso=True)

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

    def _api_request(self, method: str, path: str, params: dict | None = None, payload: dict | None = None):
        if self.api_client is not None and hasattr(self.api_client, "request"):
            return self.api_client.request(method, path, params=params, payload=payload)

        url = urljoin(self.api_base_url.rstrip("/") + "/", f"api/v1/{path.lstrip('/')}")
        resp = requests.request(
            method=method.upper(),
            url=url,
            params=params,
            json=payload,
            headers=self._headers(),
            timeout=15,
        )
        if resp.status_code >= 400:
            try:
                detalhe = json.dumps(resp.json(), ensure_ascii=False)
            except Exception:
                detalhe = resp.text.strip()
            raise RuntimeError(f"HTTP {resp.status_code}: {detalhe or 'Erro na requisição.'}")
        return resp.json() if resp.text.strip() else {}

    def carregar_da_api(self, periodo: str = "", silencioso: bool = False) -> bool:
        periodo_alvo = self._periodo_normalizado(periodo)
        self._definir_periodo_ui(periodo_alvo)
        try:
            data = self._api_request("GET", "/estoques/acerto/", params={"periodo": periodo_alvo})
            if isinstance(data, dict):
                lista = data.get("itens") or data.get("items") or data.get("data") or []
                status_api = str(data.get("status") or "Aberto")
            elif isinstance(data, list):
                lista = data
                status_api = "Aberto"
            else:
                lista = []
                status_api = "Aberto"

            self._itens = [self._normalizar_item(i) for i in lista if isinstance(i, dict)]
            self._usando_fallback_api = False
            self._aplicar_estado_acerto(status_api)
            self._renderizar_tabela()
            self._atualizar_cards()
            if not self._itens:
                self.lbl_status_bip.setText("Nenhum item com entrega confirmada neste período.")
            elif status_api.lower() != "fechado":
                self.lbl_status_bip.setText("Inventário sincronizado com a API.")
            return True
        except Exception as exc:
            self._usando_fallback_api = True
            self.lbl_status_bip.setText("API de estoques indisponível.")
            if not silencioso:
                QMessageBox.warning(self, "Inventário", f"Falha ao buscar inventário na API:\n{exc}")
            return False

    def _salvar_contagem_api(self, codigo: str, qtd_contada: int):
        periodo = self._periodo_normalizado()
        try:
            self._api_request(
                "POST",
                "/estoques/acerto/contagem/",
                payload={"periodo": periodo, "codigo": codigo, "contado": _to_int(qtd_contada)},
            )
        except Exception:
            pass

    def _aplicar_estado_acerto(self, status: str):
        self._status_acerto = status or "Aberto"
        fechado = self._status_acerto.lower() == "fechado"
        self.btn_fechar.setEnabled(not fechado)
        self.btn_bip.setEnabled(not fechado)
        self.btn_zerar_contagem.setEnabled(not fechado)
        self.txt_barcode.setEnabled(not fechado)
        if fechado:
            self.btn_fechar.setText("Acerto Fechado")
            self.lbl_status_bip.setText(
                f"Período {self._periodo_normalizado()} fechado com a indústria."
            )
        else:
            self.btn_fechar.setText("Fechar Acerto com a Indústria")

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
            QFrame#scannerBox {{
                background-color: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 12px;
            }}
            QLineEdit, QDateEdit {{
                background-color: {COLOR_WHITE};
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit:focus, QDateEdit:focus {{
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
            QPushButton#btnPrimary {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 9px 18px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#btnPrimary:hover {{
                background-color: {COLOR_PRIMARY_HOVER};
            }}
            QPushButton#btnPrimary:disabled {{
                background-color: #94A3B8;
            }}
            QPushButton#btnSecondary {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #A5B4FC;
                border-radius: 8px;
                padding: 8px 14px;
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

        self.lbl_kpi_pedido, c1 = self._criar_kpi("PEDIDO (ENTREGUE)", "0", False)
        self.lbl_kpi_contado, c2 = self._criar_kpi("CONTADO NA LOJA", "0", False)
        self.lbl_kpi_vendido, c3 = self._criar_kpi("VENDIDO NO PERÍODO", "0", False)
        self.lbl_kpi_valor, c4 = self._criar_kpi("VALOR A ACERTAR", formatar_moeda_brl(0.0), True)

        kpi_row.addWidget(c1, 1)
        kpi_row.addWidget(c2, 1)
        kpi_row.addWidget(c3, 1)
        kpi_row.addWidget(c4, 2)
        root.addLayout(kpi_row)

        periodo_row = QHBoxLayout()
        periodo_row.setSpacing(10)

        lbl_per = QLabel("Período:")
        lbl_per.setStyleSheet(f"color: {COLOR_TEXT}; font-weight: 700; font-size: 12px;")

        hoje = QDate.currentDate()
        self.dt_periodo = QDateEdit(QDate(hoje.year(), hoje.month(), 1))
        self.dt_periodo.setDisplayFormat("MM/yyyy")
        self.dt_periodo.setCalendarPopup(True)
        self.dt_periodo.setFixedWidth(135)
        self.dt_periodo.dateChanged.connect(self._on_periodo_calendario_alterado)

        self.txt_filtro = QLineEdit()
        self.txt_filtro.setPlaceholderText("Filtrar tabela por código ou descrição...")
        self.txt_filtro.setClearButtonEnabled(True)
        self.txt_filtro.textChanged.connect(self._renderizar_tabela)

        btn_sync = QPushButton("Atualizar da API")
        btn_sync.setObjectName("btnSecondary")
        btn_sync.setCursor(QCursor(Qt.PointingHandCursor))
        btn_sync.clicked.connect(lambda: self.carregar_da_api(silencioso=False))

        periodo_row.addWidget(lbl_per)
        periodo_row.addWidget(self.dt_periodo)
        periodo_row.addWidget(self.txt_filtro, 1)
        periodo_row.addWidget(btn_sync)
        root.addLayout(periodo_row)

        scanner = QFrame()
        scanner.setObjectName("scannerBox")
        scan_layout = QHBoxLayout(scanner)
        scan_layout.setContentsMargins(14, 10, 14, 10)
        scan_layout.setSpacing(10)

        lbl_scan = QLabel("Código de barras / SKU:")
        lbl_scan.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 12px;")

        self.txt_barcode = QLineEdit()
        self.txt_barcode.setPlaceholderText("Bipe ou digite o código do produto e pressione Enter...")
        self.txt_barcode.returnPressed.connect(self._registrar_bip)

        self.btn_bip = QPushButton("Registrar leitura (+1)")
        self.btn_bip.setObjectName("btnSecondary")
        self.btn_bip.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_bip.clicked.connect(self._registrar_bip)

        self.btn_zerar_contagem = QPushButton("Zerar contagem")
        self.btn_zerar_contagem.setObjectName("btnSecondary")
        self.btn_zerar_contagem.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_zerar_contagem.clicked.connect(self._zerar_contagem)

        scan_layout.addWidget(lbl_scan)
        scan_layout.addWidget(self.txt_barcode, 1)
        scan_layout.addWidget(self.btn_bip)
        scan_layout.addWidget(self.btn_zerar_contagem)
        root.addWidget(scanner)

        self.tabela = QTableWidget(0, 7)
        self.tabela.setHorizontalHeaderLabels([
            "Código", "Descrição", "Pedido", "Contado (Fim do mês)", "Vendido", "Preço Acerto", "Total a Acertar"
        ])
        hdr = self.tabela.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        root.addWidget(self.tabela, 1)

        footer = QHBoxLayout()
        self.lbl_status_bip = QLabel("Aguardando sincronização com a API...")
        self.lbl_status_bip.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-weight: 600;")

        self.btn_fechar = QPushButton("Fechar Acerto com a Indústria")
        self.btn_fechar.setObjectName("btnPrimary")
        self.btn_fechar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_fechar.clicked.connect(self._fechar_acerto)

        footer.addWidget(self.lbl_status_bip, 1)
        footer.addWidget(self.btn_fechar)
        root.addLayout(footer)

    def _criar_kpi(self, titulo: str, valor: str, highlight: bool):
        card = QFrame()
        card.setObjectName("kpiHighlight" if highlight else "kpiCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(
            f"color: {COLOR_PRIMARY_LIGHT if highlight else COLOR_TEXT_MUTED}; "
            f"font-size: 10px; font-weight: 700; letter-spacing: 0.6px;"
        )
        lbl_v = QLabel(valor)
        lbl_v.setStyleSheet(
            f"color: {COLOR_WHITE if highlight else COLOR_PRIMARY}; "
            f"font-size: 18px; font-weight: 800;"
        )
        layout.addWidget(lbl_t)
        layout.addWidget(lbl_v)
        return lbl_v, card

    def _itens_visiveis(self) -> list[tuple[int, dict]]:
        termo = self.txt_filtro.text().strip().lower() if hasattr(self, "txt_filtro") else ""
        resultado = []
        for idx, item in enumerate(self._itens):
            if termo:
                alvo = f"{item.get('codigo', '')} {item.get('descricao', '')}".lower()
                if termo not in alvo:
                    continue
            resultado.append((idx, item))
        return resultado

    def _renderizar_tabela(self):
        visiveis = self._itens_visiveis()
        self.tabela.setRowCount(len(visiveis))
        bloqueado = self._status_acerto.lower() == "fechado"

        for row, (_, item) in enumerate(visiveis):
            pedido = _to_int(item.get("qtd_pedida"))
            contado = _to_int(item.get("qtd_contada"))
            vendido = max(0, pedido - contado)
            preco = _to_float(item.get("preco_acerto"))
            valor_acerto = vendido * preco

            self.tabela.setItem(row, 0, QTableWidgetItem(item["codigo"]))
            self.tabela.setItem(row, 1, QTableWidgetItem(item["descricao"]))

            it_ped = QTableWidgetItem(str(pedido))
            it_ped.setTextAlignment(Qt.AlignCenter)
            self.tabela.setItem(row, 2, it_ped)

            spn = QSpinBox()
            spn.setRange(0, 99999)
            spn.blockSignals(True)
            spn.setValue(contado)
            spn.blockSignals(False)
            spn.setEnabled(not bloqueado)
            spn.setAlignment(Qt.AlignCenter)
            spn.setProperty("codigo_item", item["codigo"])
            spn.valueChanged.connect(
                lambda val, s=spn: self._on_contagem_por_codigo(s.property("codigo_item"), val)
            )
            self.tabela.setCellWidget(row, 3, spn)

            it_vend = QTableWidgetItem(str(vendido))
            it_vend.setTextAlignment(Qt.AlignCenter)
            self.tabela.setItem(row, 4, it_vend)

            it_preco = QTableWidgetItem(formatar_moeda_brl(preco))
            it_preco.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tabela.setItem(row, 5, it_preco)

            it_val = QTableWidgetItem(formatar_moeda_brl(valor_acerto))
            it_val.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tabela.setItem(row, 6, it_val)

    def _on_contagem_por_codigo(self, codigo: str, valor: int):
        if not codigo:
            return
        idx_real = next((i for i, it in enumerate(self._itens) if it["codigo"] == codigo), -1)
        if idx_real < 0:
            return
        contado = _to_int(valor)
        self._itens[idx_real]["qtd_contada"] = contado
        self._renderizar_tabela()
        self._atualizar_cards()
        self._salvar_contagem_api(codigo, contado)

    def _registrar_bip(self):
        if self._status_acerto.lower() == "fechado":
            return
        codigo = self.txt_barcode.text().strip().upper()
        if not codigo:
            return

        for item in self._itens:
            if item["codigo"].upper() == codigo:
                nova_qtd = _to_int(item.get("qtd_contada")) + 1
                item["qtd_contada"] = nova_qtd
                self._renderizar_tabela()
                self._atualizar_cards()
                self._salvar_contagem_api(codigo, nova_qtd)
                self.lbl_status_bip.setText(f"Bipado {codigo}: contagem atual = {nova_qtd}.")
                self.txt_barcode.clear()
                self.txt_barcode.setFocus()
                return

        self.lbl_status_bip.setText(f"Código '{codigo}' não encontrado no inventário.")
        self.txt_barcode.clear()
        self.txt_barcode.setFocus()

    def _zerar_contagem(self):
        if self._status_acerto.lower() == "fechado":
            return
        for item in self._itens:
            item["qtd_contada"] = 0
            self._salvar_contagem_api(item["codigo"], 0)
        self._renderizar_tabela()
        self._atualizar_cards()
        self.lbl_status_bip.setText("Contagem zerada para nova conferência.")
        self.txt_barcode.setFocus()

    def _atualizar_cards(self):
        total_pedido = sum(_to_int(i.get("qtd_pedida")) for i in self._itens)
        total_contado = sum(_to_int(i.get("qtd_contada")) for i in self._itens)
        total_vendido = sum(
            max(0, _to_int(i.get("qtd_pedida")) - _to_int(i.get("qtd_contada")))
            for i in self._itens
        )
        total_acerto = sum(
            max(0, _to_int(i.get("qtd_pedida")) - _to_int(i.get("qtd_contada")))
            * _to_float(i.get("preco_acerto"))
            for i in self._itens
        )

        self.lbl_kpi_pedido.setText(str(total_pedido))
        self.lbl_kpi_contado.setText(str(total_contado))
        self.lbl_kpi_vendido.setText(str(total_vendido))
        self.lbl_kpi_valor.setText(formatar_moeda_brl(total_acerto))

    def _fechar_acerto(self):
        if not self._itens:
            QMessageBox.information(
                self, "Inventário", "Não há itens entregues neste período para fechar acerto."
            )
            return

        resumo_itens = []
        total_acerto = 0.0
        for item in self._itens:
            pedido = _to_int(item.get("qtd_pedida"))
            contado = _to_int(item.get("qtd_contada"))
            preco = _to_float(item.get("preco_acerto"))
            vendido = max(0, pedido - contado)
            subtotal = vendido * preco
            total_acerto += subtotal
            resumo_itens.append({
                "codigo": item["codigo"],
                "descricao": item["descricao"],
                "qtd_pedida": pedido,
                "qtd_contada": contado,
                "qtd_vendida": vendido,
                "preco_acerto": preco,
                "valor_acerto": subtotal,
            })

        periodo = self._periodo_normalizado()
        dialog = ResumoAcertoDialog(resumo_itens, periodo, total_acerto, self)
        if dialog.exec() != QDialog.Accepted:
            return

        payload = {
            "periodo": periodo,
            "itens": resumo_itens,
            "total_acerto": total_acerto,
            "fechado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        }

        try:
            resp_fechar = self._api_request("POST", "/estoques/acerto/fechar/", payload=payload)
        except Exception as exc:
            QMessageBox.warning(self, "API de Acerto", f"Não foi possível enviar o acerto:\n{exc}")
            return

        self._aplicar_estado_acerto("Fechado")
        self._renderizar_tabela()
        self.acerto_concluido.emit(payload)

        prox_periodo = ""
        if isinstance(resp_fechar, dict):
            prox_periodo = str(
                resp_fechar.get("proximo_periodo")
                or (resp_fechar.get("acerto_proximo") or {}).get("periodo")
                or ""
            ).strip()

        msg = (
            f"Inventário fechado ({periodo}).\n"
            f"Total a acertar: {formatar_moeda_brl(total_acerto)}."
        )
        if prox_periodo and PERIODO_RE.match(prox_periodo):
            msg += f"\n\nSaldo restante virado para {prox_periodo}. Deseja abrir {prox_periodo} agora?"
            resp = QMessageBox.question(
                self,
                "Acerto com a Indústria",
                msg,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if resp == QMessageBox.Yes:
                self.carregar_da_api(periodo=prox_periodo, silencioso=True)
        else:
            QMessageBox.information(self, "Acerto com a Indústria", msg)
