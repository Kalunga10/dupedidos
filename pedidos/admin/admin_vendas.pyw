from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QCursor, QColor
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QDialog, QDateEdit, QDoubleSpinBox, QSpinBox,
    QLineEdit, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QFormLayout, QMessageBox, QButtonGroup
)

# --- CONFIGURAÇÕES DA MARCA ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_BG = "#F4F6FA"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"

COLOR_DANGER = "#DC2626"
COLOR_DANGER_BG = "#FEF2F2"
COLOR_DANGER_BORDER = "#FCA5A5"
COLOR_DANGER_BADGE = "#FEE2E2"

COLOR_SUCCESS = "#15803D"
COLOR_SUCCESS_BG = "#F0FDF4"
COLOR_SUCCESS_BORDER = "#86EFAC"
COLOR_SUCCESS_BADGE = "#DCFCE7"

API_BASE_URL_DEFAULT = "http://127.0.0.1:8000"
API_PARCEIROS_ENDPOINT = "/api/v1/parceiros"
API_VENDAS_ENDPOINT = "/api/v1/vendas-diarias"

MESES_PT = [
    (0, "Todos os meses"),
    (1, "Janeiro"),
    (2, "Fevereiro"),
    (3, "Março"),
    (4, "Abril"),
    (5, "Maio"),
    (6, "Junho"),
    (7, "Julho"),
    (8, "Agosto"),
    (9, "Setembro"),
    (10, "Outubro"),
    (11, "Novembro"),
    (12, "Dezembro"),
]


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


def formatar_moeda_brl(valor: float) -> str:
    return f"R$ {_to_float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _normalizar_registro_venda(item: dict) -> dict:
    data_raw = str(item.get("data") or "").strip()
    dt = QDate.fromString(data_raw, "yyyy-MM-dd")
    if not dt.isValid():
        dt = QDate.fromString(data_raw, "dd/MM/yyyy")
    data_iso = dt.toString("yyyy-MM-dd") if dt.isValid() else data_raw
    data_fmt = item.get("data_formatada") or (dt.toString("dd/MM/yyyy") if dt.isValid() else data_raw)
    mes = int(item.get("mes") or (dt.month() if dt.isValid() else 0) or 0)
    ano = int(item.get("ano") or (dt.year() if dt.isValid() else 0) or 0)

    parceiro_id = item.get("parceiro_id")
    parceiro_nome = str(item.get("loja") or item.get("parceiro_nome") or "")
    if isinstance(item.get("parceiro"), dict):
        parceiro_id = item["parceiro"].get("id", parceiro_id)
        parceiro_nome = (
            item["parceiro"].get("nome_fantasia")
            or item["parceiro"].get("nome")
            or parceiro_nome
        )
    elif parceiro_id is None and isinstance(item.get("parceiro"), int):
        parceiro_id = item.get("parceiro")

    return {
        "id": item.get("id"),
        "parceiro_id": parceiro_id,
        "parceiro_nome": parceiro_nome or (f"Loja #{parceiro_id}" if parceiro_id is not None else "—"),
        "data": data_iso,
        "data_formatada": data_fmt,
        "mes": mes,
        "ano": ano,
        "valor": round(_to_float(item.get("valor"), 0.0), 2),
        "quantidade": int(item.get("quantidade") or 0),
        "observacao": str(item.get("observacao") or "").strip(),
    }


def _nome_parceiro(p: dict) -> str:
    return str(
        p.get("nome_fantasia")
        or p.get("nome")
        or p.get("razao_social")
        or f"Loja #{p.get('id')}"
    )


class AdminInformarVendaDialog(QDialog):
    """Modal administrativo para informar venda diária de uma loja."""

    def __init__(
        self,
        parceiros: list[dict],
        parceiro_id_inicial=None,
        data_inicial: QDate | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Administração — Informar venda diária")
        self.setMinimumWidth(430)
        self._parceiros = parceiros
        self._parceiro_id_inicial = parceiro_id_inicial
        self._data_inicial = data_inicial or QDate.currentDate()
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)

        self.combo_parceiro = QComboBox()
        for p in self._parceiros:
            pid = p.get("id")
            self.combo_parceiro.addItem(f"{pid} — {_nome_parceiro(p)}", pid)
        if self._parceiro_id_inicial is not None:
            idx = self.combo_parceiro.findData(self._parceiro_id_inicial)
            if idx != -1:
                self.combo_parceiro.setCurrentIndex(idx)

        self.date_edit = QDateEdit(self._data_inicial)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")

        self.valor_spin = QDoubleSpinBox()
        self.valor_spin.setRange(0.0, 99999999.99)
        self.valor_spin.setDecimals(2)
        self.valor_spin.setPrefix("R$ ")
        self.valor_spin.setGroupSeparatorShown(True)

        self.qtd_spin = QSpinBox()
        self.qtd_spin.setRange(0, 999999)
        self.qtd_spin.setValue(1)

        self.obs_input = QLineEdit()
        self.obs_input.setPlaceholderText("Ex.: fechamento caixa, conferência admin...")

        form.addRow("Loja / Parceiro:", self.combo_parceiro)
        form.addRow("Data:", self.date_edit)
        form.addRow("Valor total:", self.valor_spin)
        form.addRow("Qtd. vendas:", self.qtd_spin)
        form.addRow("Observação:", self.obs_input)
        layout.addLayout(form)

        botoes = QHBoxLayout()
        botoes.addStretch()
        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.clicked.connect(self.reject)

        btn_salvar = QPushButton("Salvar venda")
        btn_salvar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_salvar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
        """)
        btn_salvar.clicked.connect(self._validar_e_aceitar)
        botoes.addWidget(btn_cancelar)
        botoes.addWidget(btn_salvar)
        layout.addLayout(botoes)

    def _validar_e_aceitar(self):
        if self.combo_parceiro.currentData() is None:
            QMessageBox.warning(self, "Parceiro obrigatório", "Selecione uma loja/parceiro.")
            return
        if self.valor_spin.value() <= 0:
            eh_hoje = self.date_edit.date() == QDate.currentDate()
            alvo = "hoje" if eh_hoje else self.date_edit.date().toString("dd/MM/yyyy")
            resposta = QMessageBox.question(
                self,
                "Venda zerada",
                f"Poxa hoje não vendeu nada, deseja gravar valor 0 (zero) para {alvo}?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if resposta != QMessageBox.Yes:
                return
            self.qtd_spin.setValue(0)
        self.accept()

    def obter_dados(self) -> dict:
        data = self.date_edit.date()
        return {
            "parceiro_id": self.combo_parceiro.currentData(),
            "data": data.toString("yyyy-MM-dd"),
            "data_formatada": data.toString("dd/MM/yyyy"),
            "mes": data.month(),
            "ano": data.year(),
            "valor": round(float(self.valor_spin.value()), 2),
            "quantidade": int(self.qtd_spin.value()),
            "observacao": self.obs_input.text().strip(),
        }


class RankingVendasDialog(QDialog):
    """Modal moderno com Ranking de Vendas: pódio Top 3 + lista dos demais."""

    def __init__(
        self,
        api_context_getter,
        parceiros: list[dict],
        data_inicial: QDate | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Ranking de Vendas — Pódio")
        self.resize(820, 620)
        self.setMinimumSize(720, 520)
        self._api_context_getter = api_context_getter
        self._parceiros = parceiros
        self._data_inicial = data_inicial or QDate.currentDate()
        self._modo = "mes"  # "mes" | "dia"
        self._build_ui()
        self.carregar_ranking()

    def _build_ui(self):
        self.setStyleSheet(f"QDialog {{ background-color: {COLOR_BG}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Cabeçalho
        top = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_tit = QLabel("🏆 Ranking de Vendas")
        lbl_tit.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 800;")
        self.lbl_sub = QLabel("Selecione o período para visualizar o pódio e a classificação geral.")
        self.lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        tit_box.addWidget(lbl_tit)
        tit_box.addWidget(self.lbl_sub)
        top.addLayout(tit_box)
        top.addStretch()

        btn_fechar = QPushButton("Fechar")
        btn_fechar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_fechar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_TEXT};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 8px 14px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
        """)
        btn_fechar.clicked.connect(self.accept)
        top.addWidget(btn_fechar)
        layout.addLayout(top)

        # Barra de filtros
        filtro = QFrame()
        filtro.setStyleSheet(f"""
            QFrame {{
                background-color: {COLOR_WHITE};
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }}
        """)
        f_lay = QHBoxLayout(filtro)
        f_lay.setContentsMargins(14, 10, 14, 10)
        f_lay.setSpacing(10)

        self.btn_modo_mes = QPushButton("Por Mês")
        self.btn_modo_dia = QPushButton("Por Dia")
        self.btn_modo_mes.setCheckable(True)
        self.btn_modo_dia.setCheckable(True)
        self.btn_modo_mes.setChecked(True)
        self.btn_modo_mes.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_modo_dia.setCursor(QCursor(Qt.PointingHandCursor))

        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        grupo.addButton(self.btn_modo_mes)
        grupo.addButton(self.btn_modo_dia)

        estilo_modo = f"""
            QPushButton {{
                background-color: #F1F5F9;
                color: {COLOR_TEXT};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:checked {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: 1px solid {COLOR_PRIMARY};
            }}
        """
        self.btn_modo_mes.setStyleSheet(estilo_modo)
        self.btn_modo_dia.setStyleSheet(estilo_modo)
        self.btn_modo_mes.clicked.connect(lambda: self._trocar_modo("mes"))
        self.btn_modo_dia.clicked.connect(lambda: self._trocar_modo("dia"))

        f_lay.addWidget(self.btn_modo_mes)
        f_lay.addWidget(self.btn_modo_dia)
        f_lay.addSpacing(8)

        # Filtro Mês/Ano
        self.lbl_mes = QLabel("Mês:")
        self.combo_mes = QComboBox()
        for num, nome in MESES_PT[1:]:
            self.combo_mes.addItem(nome, num)
        idx_mes = self.combo_mes.findData(self._data_inicial.month())
        if idx_mes != -1:
            self.combo_mes.setCurrentIndex(idx_mes)
        self.combo_mes.currentIndexChanged.connect(self.carregar_ranking)

        self.lbl_ano = QLabel("Ano:")
        self.combo_ano = QComboBox()
        ano_atual = QDate.currentDate().year()
        for ano in range(ano_atual + 1, ano_atual - 5, -1):
            self.combo_ano.addItem(str(ano), ano)
        idx_ano = self.combo_ano.findData(self._data_inicial.year())
        if idx_ano != -1:
            self.combo_ano.setCurrentIndex(idx_ano)
        self.combo_ano.currentIndexChanged.connect(self.carregar_ranking)

        # Filtro Dia
        self.lbl_dia = QLabel("Data:")
        self.date_dia = QDateEdit(self._data_inicial)
        self.date_dia.setCalendarPopup(True)
        self.date_dia.setDisplayFormat("dd/MM/yyyy")
        self.date_dia.dateChanged.connect(self.carregar_ranking)

        f_lay.addWidget(self.lbl_mes)
        f_lay.addWidget(self.combo_mes)
        f_lay.addWidget(self.lbl_ano)
        f_lay.addWidget(self.combo_ano)
        f_lay.addWidget(self.lbl_dia)
        f_lay.addWidget(self.date_dia)
        f_lay.addStretch()

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #C7D2FE;
                border-radius: 8px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #D1D9FF; }}
        """)
        btn_atualizar.clicked.connect(self.carregar_ranking)
        f_lay.addWidget(btn_atualizar)
        layout.addWidget(filtro)

        # Área do pódio (2º | 1º | 3º)
        self.podio_frame = QFrame()
        self.podio_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLOR_WHITE};
                border: 1px solid #E2E8F0;
                border-radius: 14px;
            }}
        """)
        self.podio_layout = QHBoxLayout(self.podio_frame)
        self.podio_layout.setContentsMargins(20, 18, 20, 16)
        self.podio_layout.setSpacing(14)
        layout.addWidget(self.podio_frame)

        # Lista do restante (4º em diante)
        lbl_lista = QLabel("Demais posições")
        lbl_lista.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 13px; font-weight: 700;")
        layout.addWidget(lbl_lista)

        self.tabela_resto = QTableWidget(0, 4)
        self.tabela_resto.setHorizontalHeaderLabels(["Posição", "Loja / Parceiro", "Qtd. vendas", "Total vendido"])
        self.tabela_resto.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela_resto.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tabela_resto.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela_resto.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tabela_resto.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela_resto.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabela_resto.setAlternatingRowColors(True)
        layout.addWidget(self.tabela_resto, 1)

        self._atualizar_visibilidade_filtros()

    def _trocar_modo(self, modo: str):
        self._modo = modo
        self._atualizar_visibilidade_filtros()
        self.carregar_ranking()

    def _atualizar_visibilidade_filtros(self):
        eh_mes = self._modo == "mes"
        self.lbl_mes.setVisible(eh_mes)
        self.combo_mes.setVisible(eh_mes)
        self.lbl_ano.setVisible(eh_mes)
        self.combo_ano.setVisible(eh_mes)
        self.lbl_dia.setVisible(not eh_mes)
        self.date_dia.setVisible(not eh_mes)

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        headers = {"Content-Type": "application/json"}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {"base_url": base_url, "headers": headers}

    def carregar_ranking(self):
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/"))
        params = {}

        if self._modo == "mes":
            mes = self.combo_mes.currentData()
            ano = self.combo_ano.currentData()
            params["mes"] = mes
            params["ano"] = ano
            alvo_label = f"{self.combo_mes.currentText()} / {ano}"
            data_iso_filtro = None
        else:
            dt = self.date_dia.date()
            params["mes"] = dt.month()
            params["ano"] = dt.year()
            data_iso_filtro = dt.toString("yyyy-MM-dd")
            alvo_label = dt.toString("dd/MM/yyyy")

        registros = []
        erro = None
        try:
            resp = requests.get(url, headers=cfg["headers"], params=params, timeout=6)
            if resp.status_code != 200:
                erro = f"HTTP {resp.status_code}"
            else:
                payload = resp.json()
                if isinstance(payload, dict):
                    brutos = payload.get("resultados") or payload.get("results") or []
                elif isinstance(payload, list):
                    brutos = payload
                else:
                    brutos = []
                registros = [_normalizar_registro_venda(x) for x in brutos if isinstance(x, dict)]
        except Exception as exc:
            erro = str(exc)

        if data_iso_filtro:
            registros = [r for r in registros if r["data"] == data_iso_filtro]

        # Agrupa por parceiro (incluindo todos os parceiros cadastrados)
        mapa_nome = {p.get("id"): _nome_parceiro(p) for p in self._parceiros if p.get("id") is not None}
        totais: dict = {}
        for p in self._parceiros:
            pid = p.get("id")
            if pid is not None:
                totais[pid] = {"parceiro_id": pid, "nome": _nome_parceiro(p), "valor": 0.0, "quantidade": 0}

        for r in registros:
            pid = r["parceiro_id"]
            if pid not in totais:
                totais[pid] = {
                    "parceiro_id": pid,
                    "nome": mapa_nome.get(pid) or r["parceiro_nome"],
                    "valor": 0.0,
                    "quantidade": 0,
                }
            totais[pid]["valor"] += r["valor"]
            totais[pid]["quantidade"] += r["quantidade"]

        ranking = sorted(totais.values(), key=lambda x: (-x["valor"], -x["quantidade"], x["nome"]))

        if erro:
            self.lbl_sub.setText(f"Erro ao carregar ranking ({erro})")
        else:
            self.lbl_sub.setText(f"Classificação de {alvo_label} — {len(ranking)} loja(s)")

        self._renderizar_podio(ranking[:3])
        self._renderizar_lista(ranking[3:])

    def _limpar_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _criar_bloco_podio(self, posicao: int, item: dict | None, altura_base: int, cor_borda: str, cor_fundo: str, medalha: str) -> QWidget:
        wrapper = QWidget()
        v = QVBoxLayout(wrapper)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addStretch()

        nome = item["nome"] if item else "—"
        valor = formatar_moeda_brl(item["valor"]) if item else "R$ 0,00"
        qtd = f"{item['quantidade']} venda(s)" if item else "0 vendas"

        lbl_medalha = QLabel(medalha)
        lbl_medalha.setAlignment(Qt.AlignCenter)
        lbl_medalha.setStyleSheet("font-size: 28px; border: none; background: transparent;")
        v.addWidget(lbl_medalha)

        lbl_nome = QLabel(nome)
        lbl_nome.setAlignment(Qt.AlignCenter)
        lbl_nome.setWordWrap(True)
        lbl_nome.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 13px; font-weight: 700; border: none; background: transparent;")
        v.addWidget(lbl_nome)

        bloco = QFrame()
        bloco.setMinimumHeight(altura_base)
        bloco.setStyleSheet(f"""
            QFrame {{
                background-color: {cor_fundo};
                border: 2px solid {cor_borda};
                border-radius: 12px;
            }}
        """)
        bv = QVBoxLayout(bloco)
        bv.setContentsMargins(12, 10, 12, 10)
        bv.setSpacing(4)
        bv.setAlignment(Qt.AlignCenter)

        lbl_pos = QLabel(f"{posicao}º LUGAR")
        lbl_pos.setAlignment(Qt.AlignCenter)
        lbl_pos.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 11px; font-weight: 800; border: none; background: transparent;")

        lbl_val = QLabel(valor)
        lbl_val.setAlignment(Qt.AlignCenter)
        lbl_val.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 16px; font-weight: 800; border: none; background: transparent;")

        lbl_qtd = QLabel(qtd)
        lbl_qtd.setAlignment(Qt.AlignCenter)
        lbl_qtd.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-weight: 600; border: none; background: transparent;")

        bv.addWidget(lbl_pos)
        bv.addWidget(lbl_val)
        bv.addWidget(lbl_qtd)
        v.addWidget(bloco)
        return wrapper

    def _renderizar_podio(self, top3: list[dict]):
        self._limpar_layout(self.podio_layout)
        p1 = top3[0] if len(top3) >= 1 else None
        p2 = top3[1] if len(top3) >= 2 else None
        p3 = top3[2] if len(top3) >= 3 else None

        # Ordem visual: 2º (esquerda) | 1º (centro, mais alto) | 3º (direita)
        self.podio_layout.addWidget(
            self._criar_bloco_podio(2, p2, 108, "#94A3B8", "#F1F5F9", "🥈"), 1
        )
        self.podio_layout.addWidget(
            self._criar_bloco_podio(1, p1, 146, "#F59E0B", "#FFFBEB", "🥇"), 1
        )
        self.podio_layout.addWidget(
            self._criar_bloco_podio(3, p3, 92, "#D97706", "#FFF7ED", "🥉"), 1
        )

    def _renderizar_lista(self, demais: list[dict]):
        self.tabela_resto.setRowCount(len(demais))
        for idx, item in enumerate(demais):
            pos = idx + 4
            it_pos = QTableWidgetItem(f"{pos}º")
            it_pos.setTextAlignment(Qt.AlignCenter)
            it_qtd = QTableWidgetItem(str(item["quantidade"]))
            it_qtd.setTextAlignment(Qt.AlignCenter)
            it_val = QTableWidgetItem(formatar_moeda_brl(item["valor"]))
            it_val.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if item["valor"] <= 0:
                it_val.setForeground(QColor(COLOR_TEXT_MUTED))

            self.tabela_resto.setItem(idx, 0, it_pos)
            self.tabela_resto.setItem(idx, 1, QTableWidgetItem(item["nome"]))
            self.tabela_resto.setItem(idx, 2, it_qtd)
            self.tabela_resto.setItem(idx, 3, it_val)


class AdminVendasPage(QFrame):
    """Tela moderna em cards para acompanhamento de vendas diárias de todos os parceiros."""

    def __init__(self, api_context_getter=None, pode_lancar: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._pode_lancar = pode_lancar
        self._parceiros: list[dict] = []
        self._registros_mes: list[dict] = []
        self._mes_carregado: tuple[int, int] | None = None
        self._build_ui()

    def _btn_style(self, bg: str, fg: str, border: str = "none", hover: str = "") -> str:
        hv = hover or bg
        return f"""
            QPushButton {{
                background-color: {bg};
                color: {fg};
                border: {border};
                border-radius: 8px;
                padding: 9px 15px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {hv}; }}
        """

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        self._main_layout = QVBoxLayout(container)
        self._main_layout.setContentsMargins(24, 22, 24, 22)
        self._main_layout.setSpacing(16)

        # Cabeçalho
        header = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_titulo = QLabel("Administração — Vendas Diárias")
        lbl_titulo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_sub = QLabel("Acompanhe em cards quem já atualizou e quem está pendente no dia selecionado.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_titulo)
        tit_box.addWidget(lbl_sub)
        header.addLayout(tit_box)
        header.addStretch()

        self.btn_ranking = QPushButton("🏆 Ranking de vendas")
        self.btn_ranking.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_ranking.setStyleSheet(
            self._btn_style("#FEF3C7", "#92400E", "1px solid #FCD34D", "#FDE68A")
        )
        self.btn_ranking.clicked.connect(self._abrir_ranking)

        self.btn_novo = QPushButton("+ Informar venda")
        self.btn_novo.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_novo.setStyleSheet(
            self._btn_style(COLOR_PRIMARY, COLOR_WHITE, "none", COLOR_PRIMARY_HOVER)
        )
        self.btn_novo.clicked.connect(lambda: self._abrir_dialog_venda(None))
        self.btn_novo.setVisible(self._pode_lancar)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(
            self._btn_style(COLOR_WHITE, COLOR_PRIMARY, f"1px solid {COLOR_BORDER}", COLOR_PRIMARY_LIGHT)
        )
        btn_atualizar.clicked.connect(self.carregar_dados)

        header.addWidget(self.btn_ranking)
        header.addWidget(self.btn_novo)
        header.addWidget(btn_atualizar)
        self._main_layout.addLayout(header)

        # Barra de filtro por data
        filtro_box = QFrame()
        filtro_box.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }
        """)
        filtro_row = QHBoxLayout(filtro_box)
        filtro_row.setContentsMargins(16, 12, 16, 12)
        filtro_row.setSpacing(10)

        lbl_data = QLabel("Dia selecionado:")
        lbl_data.setStyleSheet(f"color: {COLOR_TEXT}; font-weight: 600; border: none;")
        filtro_row.addWidget(lbl_data)

        btn_ant = QPushButton("◀")
        btn_ant.setFixedWidth(34)
        btn_ant.setCursor(QCursor(Qt.PointingHandCursor))
        btn_ant.setStyleSheet(self._btn_style(COLOR_WHITE, COLOR_PRIMARY, f"1px solid {COLOR_BORDER}", COLOR_PRIMARY_LIGHT))
        btn_ant.clicked.connect(lambda: self.date_filtro.setDate(self.date_filtro.date().addDays(-1)))

        self.date_filtro = QDateEdit(QDate.currentDate())
        self.date_filtro.setCalendarPopup(True)
        self.date_filtro.setDisplayFormat("dd/MM/yyyy")
        self.date_filtro.setStyleSheet(f"""
            QDateEdit {{
                background-color: {COLOR_WHITE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 13px;
                font-weight: 600;
            }}
        """)
        self.date_filtro.dateChanged.connect(self._on_data_mudou)

        btn_prox = QPushButton("▶")
        btn_prox.setFixedWidth(34)
        btn_prox.setCursor(QCursor(Qt.PointingHandCursor))
        btn_prox.setStyleSheet(self._btn_style(COLOR_WHITE, COLOR_PRIMARY, f"1px solid {COLOR_BORDER}", COLOR_PRIMARY_LIGHT))
        btn_prox.clicked.connect(lambda: self.date_filtro.setDate(self.date_filtro.date().addDays(1)))

        btn_hoje = QPushButton("Hoje")
        btn_hoje.setCursor(QCursor(Qt.PointingHandCursor))
        btn_hoje.setStyleSheet(self._btn_style(COLOR_PRIMARY_LIGHT, COLOR_PRIMARY, "1px solid #C7D2FE", "#D1D9FF"))
        btn_hoje.clicked.connect(lambda: self.date_filtro.setDate(QDate.currentDate()))

        filtro_row.addWidget(btn_ant)
        filtro_row.addWidget(self.date_filtro)
        filtro_row.addWidget(btn_prox)
        filtro_row.addWidget(btn_hoje)
        filtro_row.addStretch()

        self.lbl_status_api = QLabel("Pronto")
        self.lbl_status_api.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-weight: 600; border: none;")
        filtro_row.addWidget(self.lbl_status_api)
        self._main_layout.addWidget(filtro_box)

        # KPIs / Cards de resumo
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.card_total_dia, self.lbl_kpi_total = self._criar_kpi_card("TOTAL NO DIA", "R$ 0,00", COLOR_PRIMARY, COLOR_PRIMARY_LIGHT)
        self.card_atualizados, self.lbl_kpi_ok = self._criar_kpi_card("ATUALIZADOS", "0 lojas", COLOR_SUCCESS, COLOR_SUCCESS_BG)
        self.card_pendentes, self.lbl_kpi_pend = self._criar_kpi_card("SEM ATUALIZAÇÃO", "0 lojas", COLOR_DANGER, COLOR_DANGER_BG)
        kpi_row.addWidget(self.card_total_dia, 1)
        kpi_row.addWidget(self.card_atualizados, 1)
        kpi_row.addWidget(self.card_pendentes, 1)
        self._main_layout.addLayout(kpi_row)

        # Grid de cards dos parceiros
        self.cards_container = QWidget()
        self.cards_grid = QGridLayout(self.cards_container)
        self.cards_grid.setContentsMargins(0, 4, 0, 4)
        self.cards_grid.setSpacing(14)
        self._main_layout.addWidget(self.cards_container)
        self._main_layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _criar_kpi_card(self, titulo: str, valor_inicial: str, cor_texto: str, cor_fundo: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {cor_fundo};
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }}
        """)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(2)
        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-weight: 700; border: none; background: transparent;")
        lbl_v = QLabel(valor_inicial)
        lbl_v.setStyleSheet(f"color: {cor_texto}; font-size: 20px; font-weight: 800; border: none; background: transparent;")
        v.addWidget(lbl_t)
        v.addWidget(lbl_v)
        return card, lbl_v

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        headers = {"Content-Type": "application/json"}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {"base_url": base_url, "headers": headers}

    def carregar_dados(self):
        self._carregar_parceiros()
        self.carregar_vendas()

    def _carregar_parceiros(self):
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_PARCEIROS_ENDPOINT.lstrip("/"))
        parceiros = []
        try:
            resp = requests.get(url, headers=cfg["headers"], timeout=5)
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, dict):
                    brutos = payload.get("resultados") or payload.get("results") or []
                elif isinstance(payload, list):
                    brutos = payload
                else:
                    brutos = []
                parceiros = [p for p in brutos if isinstance(p, dict)]
        except Exception:
            parceiros = []
        self._parceiros = parceiros

    def _on_data_mudou(self, nova_data: QDate):
        chave = (nova_data.month(), nova_data.year())
        if self._mes_carregado != chave:
            self.carregar_vendas()
        else:
            self._renderizar_cards()

    def carregar_vendas(self):
        dt = self.date_filtro.date()
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/"))
        params = {"mes": dt.month(), "ano": dt.year()}

        erro = None
        registros = []
        try:
            resp = requests.get(url, headers=cfg["headers"], params=params, timeout=5)
            if resp.status_code != 200:
                erro = f"HTTP {resp.status_code}"
            else:
                payload = resp.json()
                if isinstance(payload, dict):
                    brutos = payload.get("resultados") or payload.get("results") or []
                elif isinstance(payload, list):
                    brutos = payload
                else:
                    brutos = []
                registros = [_normalizar_registro_venda(x) for x in brutos if isinstance(x, dict)]
                self._mes_carregado = (dt.month(), dt.year())
        except Exception as exc:
            erro = str(exc)

        self._registros_mes = registros
        if erro:
            self.lbl_status_api.setText(f"API indisponível ({erro})")
            self.lbl_status_api.setStyleSheet(f"color: {COLOR_DANGER}; font-size: 12px; font-weight: 700; border: none;")
        else:
            self.lbl_status_api.setText(f"Atualizado • {dt.toString('dd/MM/yyyy')}")
            self.lbl_status_api.setStyleSheet(f"color: {COLOR_SUCCESS}; font-size: 12px; font-weight: 600; border: none;")

        self._renderizar_cards()

    def _renderizar_cards(self):
        while self.cards_grid.count():
            item = self.cards_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        data_iso = self.date_filtro.date().toString("yyyy-MM-dd")
        vendas_do_dia: dict = {}
        for r in self._registros_mes:
            if r["data"] != data_iso:
                continue
            pid = r["parceiro_id"]
            if pid not in vendas_do_dia:
                vendas_do_dia[pid] = {
                    "valor": 0.0,
                    "quantidade": 0,
                    "observacoes": [],
                }
            vendas_do_dia[pid]["valor"] += r["valor"]
            vendas_do_dia[pid]["quantidade"] += r["quantidade"]
            if r["observacao"]:
                vendas_do_dia[pid]["observacoes"].append(r["observacao"])

        # Garante que todos os parceiros apareçam (mesmo os sem lançamento)
        parceiros_exibicao = list(self._parceiros)
        ids_conhecidos = {p.get("id") for p in parceiros_exibicao}
        for r in self._registros_mes:
            if r["data"] == data_iso and r["parceiro_id"] not in ids_conhecidos:
                parceiros_exibicao.append({"id": r["parceiro_id"], "nome": r["parceiro_nome"]})
                ids_conhecidos.add(r["parceiro_id"])

        total_dia = 0.0
        qtd_ok = 0
        qtd_pendente = 0
        colunas = 3

        for idx, p in enumerate(parceiros_exibicao):
            pid = p.get("id")
            info = vendas_do_dia.get(pid)
            atualizado = info is not None
            if atualizado:
                qtd_ok += 1
                total_dia += info["valor"]
            else:
                qtd_pendente += 1

            card = self._criar_card_parceiro(p, info)
            self.cards_grid.addWidget(card, idx // colunas, idx % colunas)

        for c in range(colunas):
            self.cards_grid.setColumnStretch(c, 1)

        self.lbl_kpi_total.setText(formatar_moeda_brl(total_dia))
        self.lbl_kpi_ok.setText(f"{qtd_ok} loja(s)")
        self.lbl_kpi_pend.setText(f"{qtd_pendente} loja(s)")

    def _criar_card_parceiro(self, parceiro: dict, info_venda: dict | None) -> QFrame:
        pid = parceiro.get("id")
        nome = _nome_parceiro(parceiro)
        cidade = str(parceiro.get("cidade") or "").strip()
        uf = str(parceiro.get("estado") or "").strip()
        local = f"{cidade} - {uf}".strip(" -") or "Loja parceira"

        atualizado = info_venda is not None
        bg = COLOR_SUCCESS_BG if atualizado else COLOR_DANGER_BG
        border = COLOR_SUCCESS_BORDER if atualizado else COLOR_DANGER_BORDER
        badge_bg = COLOR_SUCCESS_BADGE if atualizado else COLOR_DANGER_BADGE
        badge_fg = COLOR_SUCCESS if atualizado else COLOR_DANGER
        badge_txt = "ATUALIZADO" if atualizado else "SEM ATUALIZAÇÃO"

        card = QFrame()
        card.setMinimumHeight(175)
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {bg};
                border: 1.5px solid {border};
                border-radius: 14px;
            }}
        """)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)

        # Topo: badge de status + ID
        top = QHBoxLayout()
        lbl_badge = QLabel(badge_txt)
        lbl_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {badge_bg};
                color: {badge_fg};
                border: none;
                border-radius: 6px;
                padding: 3px 8px;
                font-size: 10px;
                font-weight: 800;
            }}
        """)
        lbl_id = QLabel(f"#{pid}")
        lbl_id.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-weight: 700; border: none; background: transparent;")
        top.addWidget(lbl_badge)
        top.addStretch()
        top.addWidget(lbl_id)
        v.addLayout(top)

        # Nome e cidade
        lbl_nome = QLabel(nome)
        lbl_nome.setWordWrap(True)
        lbl_nome.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 14px; font-weight: 800; border: none; background: transparent;")
        v.addWidget(lbl_nome)

        lbl_local = QLabel(local)
        lbl_local.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; border: none; background: transparent;")
        v.addWidget(lbl_local)

        v.addStretch()

        if atualizado:
            lbl_valor = QLabel(formatar_moeda_brl(info_venda["valor"]))
            lbl_valor.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 800; border: none; background: transparent;")
            v.addWidget(lbl_valor)

            obs_txt = " | ".join(info_venda["observacoes"]) if info_venda["observacoes"] else "Sem observação"
            lbl_det = QLabel(f"{info_venda['quantidade']} venda(s) • {obs_txt}")
            lbl_det.setWordWrap(True)
            lbl_det.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; border: none; background: transparent;")
            v.addWidget(lbl_det)
        else:
            lbl_alerta = QLabel("Nenhuma venda lançada nesta data.")
            lbl_alerta.setStyleSheet(f"color: {COLOR_DANGER}; font-size: 12px; font-weight: 700; border: none; background: transparent;")
            v.addWidget(lbl_alerta)

            if self._pode_lancar:
                btn_lancar = QPushButton("+ Informar venda")
                btn_lancar.setCursor(QCursor(Qt.PointingHandCursor))
                btn_lancar.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {COLOR_DANGER};
                        color: {COLOR_WHITE};
                        border: none;
                        border-radius: 8px;
                        padding: 7px 12px;
                        font-size: 12px;
                        font-weight: 700;
                    }}
                    QPushButton:hover {{ background-color: #B91C1C; }}
                """)
                btn_lancar.clicked.connect(lambda _, p_id=pid: self._abrir_dialog_venda(p_id))
                v.addWidget(btn_lancar)

        return card

    def _abrir_ranking(self):
        dlg = RankingVendasDialog(
            self._api_context_getter,
            self._parceiros,
            data_inicial=self.date_filtro.date(),
            parent=self,
        )
        dlg.exec()

    def _abrir_dialog_venda(self, parceiro_id=None):
        if not self._pode_lancar:
            QMessageBox.information(self, "Permissão restrita", "Apenas gerentes podem lançar vendas.")
            return
        if not self._parceiros:
            self._carregar_parceiros()
        if not self._parceiros:
            QMessageBox.warning(self, "Sem lojas", "Não foi possível carregar parceiros da API.")
            return

        dialog = AdminInformarVendaDialog(
            self._parceiros,
            parceiro_id_inicial=parceiro_id,
            data_inicial=self.date_filtro.date(),
            parent=self,
        )
        if dialog.exec() != QDialog.Accepted:
            return

        payload = dialog.obter_dados()
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/"))
        try:
            resp = requests.post(url, headers=cfg["headers"], json=payload, timeout=6)
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao enviar venda: {exc}")
            return

        if resp.status_code == 409:
            QMessageBox.warning(
                self,
                "Lançamento duplicado",
                f"Já existe venda diária registrada para esta loja em {payload['data_formatada']}.",
            )
            self.carregar_vendas()
            return

        if resp.status_code not in (200, 201):
            try:
                detalhe = resp.json().get("detail") or resp.text
            except Exception:
                detalhe = resp.text or f"HTTP {resp.status_code}"
            QMessageBox.warning(self, "Falha ao cadastrar", f"Não foi possível salvar ({detalhe}).")
            return

        QMessageBox.information(self, "Venda registrada", "Venda diária salva com sucesso.")
        self.carregar_vendas()
