import os
import re
import secrets
import sys
from decimal import Decimal, InvalidOperation
import requests
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

API_BASE_URL = os.getenv("DUSONO_API_URL", "http://127.0.0.1:8000").rstrip("/")
ADMIN_API_KEY = os.getenv("DUSONO_ADMIN_API_KEY", "")

STATUS_CONSOME_CREDITO = ("Criado", "Em análise", "Em rota", "Entregue", "Faturado")

QSS_DUSONO = """
QMainWindow, QWidget#root {
    background-color: #F4F6FA;
    font-family: "Segoe UI", Arial, sans-serif;
    color: #1E293B;
}
QFrame#sidebar {
    background-color: #1B2380;
    min-width: 235px;
    max-width: 235px;
}
QLabel#brandTitle {
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 700;
}
QLabel#brandSub {
    color: #C7CEFA;
    font-size: 12px;
}
QPushButton#navBtn {
    text-align: left;
    color: #E2E8F0;
    background-color: transparent;
    border: none;
    border-radius: 10px;
    padding: 11px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#navBtn:hover {
    background-color: rgba(255, 255, 255, 0.12);
    color: #FFFFFF;
}
QPushButton#navBtn:checked {
    background-color: rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
}
QFrame#card, QFrame#topbar, QFrame#kpiCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}
QLabel#pageTitle {
    color: #1B2380;
    font-size: 20px;
    font-weight: 700;
}
QLabel#pageSub {
    color: #64748B;
    font-size: 12px;
}
QLabel#kpiLabel {
    color: #64748B;
    font-size: 11px;
    font-weight: 700;
}
QLabel#kpiValue {
    color: #1B2380;
    font-size: 20px;
    font-weight: 700;
}
QLineEdit, QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 13px;
    color: #1E293B;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #1B2380;
}
QPushButton#btnPrimary {
    background-color: #1B2380;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#btnPrimary:hover {
    background-color: #141A63;
}
QPushButton#btnSecondary {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#btnSecondary:hover {
    background-color: #F1F5F9;
}
QPushButton#btnDanger {
    background-color: #FEF2F2;
    color: #991B1B;
    border: 1px solid #FECACA;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#btnDanger:hover {
    background-color: #FEE2E2;
}
QTableWidget {
    background-color: #FFFFFF;
    border: none;
    gridline-color: #E2E8F0;
    font-size: 13px;
    selection-background-color: #E8EAF6;
    selection-color: #1B2380;
}
QHeaderView::section {
    background-color: #F8FAFC;
    color: #64748B;
    font-size: 11px;
    font-weight: 700;
    padding: 9px 8px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
}
"""


def fmt_brl(valor) -> str:
    quant = Decimal(str(valor or "0.00")).quantize(Decimal("0.01"))
    return "R$ " + f"{quant:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def parse_decimal(valor: str) -> Decimal | None:
    limpo = (valor or "").strip().replace("R$", "").replace(" ", "")
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return Decimal(limpo).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


class DialogoNFe(QDialog):
    def __init__(self, numero: str = "", chave: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Registar Chave NF-e")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.inp_numero = QLineEdit(numero)
        self.inp_numero.setPlaceholderText("Ex.: PED-20261223-001")
        self.inp_chave = QLineEdit(chave)
        self.inp_chave.setMaxLength(44)
        self.inp_chave.setPlaceholderText("Apenas os 44 dígitos da NF-e")

        form.addRow("Número do pedido:", self.inp_numero)
        form.addRow("Chave NF-e (44 dígitos):", self.inp_chave)
        layout.addLayout(form)

        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.accepted.connect(self._validar_e_aceitar)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def _validar_e_aceitar(self):
        chave = somente_digitos(self.inp_chave.text())
        if not self.inp_numero.text().strip():
            QMessageBox.warning(self, "Atenção", "Informe o número do pedido.")
            return
        if len(chave) != 44:
            QMessageBox.warning(self, "Atenção", "A chave da NF-e precisa ter exatamente 44 dígitos.")
            return
        self.inp_chave.setText(chave)
        self.accept()

    def valores(self):
        return self.inp_numero.text().strip(), self.inp_chave.text().strip()


class DialogoParceiro(QDialog):
    def __init__(self, parceiro: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Editar Parceiro — {parceiro.get('nome_fantasia', '')}")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.inp_limite = QLineEdit(str(parceiro.get("limite_credito", "0.00")))
        self.chk_ativo = QCheckBox("Parceiro ativo")
        self.chk_ativo.setChecked(bool(parceiro.get("ativo", True)))

        form.addRow("CNPJ:", QLabel(str(parceiro.get("cnpj", ""))))
        form.addRow("Limite de crédito (R$):", self.inp_limite)
        form.addRow("", self.chk_ativo)
        layout.addLayout(form)

        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.accepted.connect(self._validar)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def _validar(self):
        val = parse_decimal(self.inp_limite.text())
        if val is None or val < 0:
            QMessageBox.warning(self, "Atenção", "Informe um limite de crédito válido.")
            return
        self.valor_limite = str(val)
        self.accept()

    def valores(self):
        return self.valor_limite, self.chk_ativo.isChecked()


class DialogoNovoParceiro(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cadastrar Novo Parceiro")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.inp_nome = QLineEdit()
        self.inp_nome.setPlaceholderText("Ex.: Colchões Du' Sono - Goiânia")
        self.inp_cnpj = QLineEdit()
        self.inp_cnpj.setPlaceholderText("Apenas os 14 dígitos")
        self.inp_cidade_uf = QLineEdit()
        self.inp_cidade_uf.setPlaceholderText("Ex.: Goiânia/GO")
        self.inp_login = QLineEdit()
        self.inp_login.setPlaceholderText("Login de acesso (opcional)")
        self.inp_email = QLineEdit()
        self.inp_email.setPlaceholderText("contato@loja.com.br (opcional)")
        self.inp_limite = QLineEdit("0.00")
        self.chk_ativo = QCheckBox("Parceiro ativo")
        self.chk_ativo.setChecked(True)

        form.addRow("Nome fantasia *:", self.inp_nome)
        form.addRow("CNPJ (14 dígitos) *:", self.inp_cnpj)
        form.addRow("Cidade / UF:", self.inp_cidade_uf)
        form.addRow("Login:", self.inp_login)
        form.addRow("E-mail:", self.inp_email)
        form.addRow("Limite de crédito (R$):", self.inp_limite)
        form.addRow("", self.chk_ativo)
        layout.addLayout(form)

        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.accepted.connect(self._validar)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def _validar(self):
        nome = self.inp_nome.text().strip()
        cnpj = somente_digitos(self.inp_cnpj.text())
        limite = parse_decimal(self.inp_limite.text())

        if not nome:
            QMessageBox.warning(self, "Atenção", "Informe o nome fantasia do parceiro.")
            return
        if len(cnpj) != 14:
            QMessageBox.warning(self, "Atenção", "O CNPJ deve conter exatamente 14 dígitos.")
            return
        if limite is None or limite < 0:
            QMessageBox.warning(self, "Atenção", "Informe um limite de crédito válido.")
            return

        self.dados = {
            "nome_fantasia": nome,
            "cnpj": cnpj,
            "cidade_uf": self.inp_cidade_uf.text().strip() or "—",
            "login": self.inp_login.text().strip(),
            "email": self.inp_email.text().strip(),
            "limite_credito": str(limite),
            "credito_usado": "0.00",
            "ativo": self.chk_ativo.isChecked(),
        }
        self.accept()

    def valores(self) -> dict:
        return self.dados


class AdminPrincipalWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Du' Sono — Administração Interna")
        self.resize(1260, 760)
        self.setStyleSheet(QSS_DUSONO)

        self.pedidos = []
        self.parceiros = []
        self.acertos = []
        self.api_keys = []
        self.modo_local = False

        self._montar_ui()
        self.carregar_dados()

    def _montar_ui(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame(objectName="sidebar")
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(16, 24, 16, 20)
        sb_layout.setSpacing(6)

        sb_layout.addWidget(QLabel("Du' Sono", objectName="brandTitle"))
        sb_layout.addWidget(QLabel("Administração Interna", objectName="brandSub"))
        sb_layout.addSpacing(18)

        self.nav_buttons = []
        for texto, idx in [
            ("Pedidos & NF-e", 0),
            ("Parceiros & Crédito", 1),
            ("Acertos Mensais", 2),
            ("API Keys", 3),
        ]:
            btn = QPushButton(texto, objectName="navBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked, i=idx: self.trocar_aba(i))
            sb_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        sb_layout.addStretch()
        self.lbl_status_api = QLabel("API: a ligar...", objectName="brandSub")
        self.lbl_status_api.setWordWrap(True)
        sb_layout.addWidget(self.lbl_status_api)
        main_layout.addWidget(sidebar)

        # Conteúdo
        content = QWidget()
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(22, 18, 22, 18)
        c_layout.setSpacing(14)

        # Topbar
        topbar = QFrame(objectName="topbar")
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(18, 12, 18, 12)
        tit_box = QVBoxLayout()
        self.lbl_titulo = QLabel("Pedidos & NF-e", objectName="pageTitle")
        self.lbl_sub = QLabel("Acompanhamento de pedidos, faturamento e crédito", objectName="pageSub")
        tit_box.addWidget(self.lbl_titulo)
        tit_box.addWidget(self.lbl_sub)
        tb_layout.addLayout(tit_box)
        tb_layout.addStretch()

        btn_atualizar = QPushButton("Atualizar", objectName="btnSecondary")
        btn_atualizar.clicked.connect(self.carregar_dados)
        self.btn_acao_principal = QPushButton("Informar NF-e", objectName="btnPrimary")
        self.btn_acao_principal.clicked.connect(self._executar_acao_principal)
        tb_layout.addWidget(btn_atualizar)
        tb_layout.addWidget(self.btn_acao_principal)
        c_layout.addWidget(topbar)

        # KPIs
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        self.kpi_limite = self._criar_kpi("LIMITE TOTAL", "R$ 0,00")
        self.kpi_usado = self._criar_kpi("CRÉDITO COMPROMETIDO", "R$ 0,00")
        self.kpi_abertos = self._criar_kpi("PEDIDOS EM ABERTO", "0")
        self.kpi_acertos = self._criar_kpi("ACERTOS PENDENTES", "0")
        for i, (frame, _) in enumerate([self.kpi_limite, self.kpi_usado, self.kpi_abertos, self.kpi_acertos]):
            kpi_grid.addWidget(frame, 0, i)
        c_layout.addLayout(kpi_grid)

        # Card principal
        card = QFrame(objectName="card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        # Filtros
        filtro_row = QHBoxLayout()
        self.inp_busca = QLineEdit()
        self.inp_busca.setPlaceholderText("Pesquisar por número, loja, CNPJ ou NF-e...")
        self.inp_busca.textChanged.connect(self._aplicar_filtros)
        self.cmb_status = QComboBox()
        self.cmb_status.addItems(["Todos", "Criado", "Em rota", "Entregue", "Faturado", "Cancelado"])
        self.cmb_status.currentTextChanged.connect(self._aplicar_filtros)
        filtro_row.addWidget(self.inp_busca, 1)
        filtro_row.addWidget(self.cmb_status)
        card_layout.addLayout(filtro_row)

        # Barra de ações rápidas contextual
        self.barra_acoes = QStackedWidget()
        self.barra_acoes.setMaximumHeight(44)
        self.barra_acoes.addWidget(self._acoes_pedidos())
        self.barra_acoes.addWidget(self._acoes_parceiros())
        self.barra_acoes.addWidget(self._acoes_acertos())
        self.barra_acoes.addWidget(self._acoes_keys())
        card_layout.addWidget(self.barra_acoes)

        # Tabelas
        self.stack = QStackedWidget()
        self.tab_pedidos = self._criar_tabela(["Número", "Loja", "CNPJ", "Status", "Total", "NF-e"])
        self.tab_pedidos.doubleClicked.connect(self._nfe_linha_selecionada)
        self.tab_parceiros = self._criar_tabela(["Nome Fantasia", "CNPJ", "Cidade/UF", "Limite", "Usado", "Ativo"])
        self.tab_parceiros.doubleClicked.connect(self.editar_parceiro_selecionado)
        self.tab_acertos = self._criar_tabela(["Período", "CNPJ", "Status", "Total", "Fechado em", "Saldo Virado"])
        self.tab_keys = self._criar_tabela(["Cliente", "Parceiro", "Prefixo", "Ativa"])

        self.stack.addWidget(self.tab_pedidos)
        self.stack.addWidget(self.tab_parceiros)
        self.stack.addWidget(self.tab_acertos)
        self.stack.addWidget(self.tab_keys)
        card_layout.addWidget(self.stack, 1)
        c_layout.addWidget(card, 1)

        main_layout.addWidget(content, 1)
        self.trocar_aba(0)

    def _acoes_pedidos(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        b_rota = QPushButton("Marcar Em rota", objectName="btnSecondary")
        b_rota.clicked.connect(lambda: self.alterar_status_pedido("Em rota"))
        b_entregue = QPushButton("Marcar Entregue", objectName="btnSecondary")
        b_entregue.clicked.connect(lambda: self.alterar_status_pedido("Entregue"))
        b_nfe = QPushButton("Informar NF-e / Faturar", objectName="btnPrimary")
        b_nfe.clicked.connect(self._nfe_linha_selecionada)
        b_cancel = QPushButton("Cancelar Pedido", objectName="btnDanger")
        b_cancel.clicked.connect(lambda: self.alterar_status_pedido("Cancelado"))
        for b in (b_rota, b_entregue, b_nfe, b_cancel):
            lay.addWidget(b)
        lay.addStretch()
        return w

    def _acoes_parceiros(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        b_novo = QPushButton("+ Novo Parceiro", objectName="btnPrimary")
        b_novo.clicked.connect(self.cadastrar_parceiro)
        b_edit = QPushButton("Editar Limite / Estado", objectName="btnSecondary")
        b_edit.clicked.connect(self.editar_parceiro_selecionado)
        b_toggle = QPushButton("Ativar / Desativar", objectName="btnSecondary")
        b_toggle.clicked.connect(self.alternar_ativo_parceiro)
        b_recalc = QPushButton("Recalcular Crédito (Todos)", objectName="btnSecondary")
        b_recalc.clicked.connect(self.recalcular_todos_creditos)
        for b in (b_novo, b_edit, b_toggle, b_recalc):
            lay.addWidget(b)
        lay.addStretch()
        return w

    def _acoes_acertos(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        b_fechar = QPushButton("Fechar Acerto e Virar Saldo", objectName="btnPrimary")
        b_fechar.clicked.connect(self.fechar_acerto_selecionado)
        lay.addWidget(b_fechar)
        lay.addStretch()
        return w

    def _acoes_keys(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        b_rot = QPushButton("Rotacionar API Key", objectName="btnPrimary")
        b_rot.clicked.connect(self.rotacionar_key_selecionada)
        b_tog = QPushButton("Ativar / Desativar Key", objectName="btnSecondary")
        b_tog.clicked.connect(self.alternar_ativo_key)
        lay.addWidget(b_rot)
        lay.addWidget(b_tog)
        lay.addStretch()
        return w

    def _criar_kpi(self, titulo: str, valor: str):
        frame = QFrame(objectName="kpiCard")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.addWidget(QLabel(titulo, objectName="kpiLabel"))
        val = QLabel(valor, objectName="kpiValue")
        lay.addWidget(val)
        return frame, val

    def _criar_tabela(self, colunas: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(colunas))
        t.setHorizontalHeaderLabels(colunas)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSelectionBehavior(QTableWidget.SelectRows)
        t.setSelectionMode(QTableWidget.SingleSelection)
        t.verticalHeader().setVisible(False)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        return t

    def trocar_aba(self, idx: int):
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == idx)
        self.stack.setCurrentIndex(idx)
        self.barra_acoes.setCurrentIndex(idx)
        titulos = [
            ("Pedidos & NF-e", "Acompanhamento de pedidos, faturamento e crédito", "Informar NF-e"),
            ("Parceiros & Crédito", "Lojas ativas, limite disponível e consumo atual", "Recalcular Créditos"),
            ("Acertos Mensais", "Fechamento consignado MM/AAAA e viragem de saldo", "Fechar e Virar Saldo"),
            ("API Keys", "Chaves de integração dos clientes desktop", "Rotacionar Chave"),
        ]
        self.lbl_titulo.setText(titulos[idx][0])
        self.lbl_sub.setText(titulos[idx][1])
        self.btn_acao_principal.setText(titulos[idx][2])
        self.cmb_status.setVisible(idx == 0)
        self._aplicar_filtros()

    def _executar_acao_principal(self):
        idx = self.stack.currentIndex()
        if idx == 0:
            self._nfe_linha_selecionada()
        elif idx == 1:
            self.recalcular_todos_creditos()
        elif idx == 2:
            self.fechar_acerto_selecionado()
        elif idx == 3:
            self.rotacionar_key_selecionada()

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if ADMIN_API_KEY:
            h["X-API-KEY"] = ADMIN_API_KEY
        return h

    def _post_api(self, rota: str, payload: dict) -> dict | None:
        if self.modo_local:
            return None
        try:
            r = requests.post(f"{API_BASE_URL}{rota}", json=payload, headers=self._headers(), timeout=5)
            if r.ok:
                return r.json()
        except Exception:
            pass
        return None

    def carregar_dados(self):
        try:
            resp = requests.get(f"{API_BASE_URL}/api/admin/resumo/", headers=self._headers(), timeout=4)
            if resp.ok:
                dados = resp.json()
                self.pedidos = dados.get("pedidos", [])
                self.parceiros = dados.get("parceiros", [])
                self.acertos = dados.get("acertos", [])
                self.api_keys = dados.get("api_keys", [])
                self.modo_local = False
                self.lbl_status_api.setText(f"API ligada\n{API_BASE_URL}")
            else:
                self._carregar_mock()
        except Exception:
            self._carregar_mock()
        self._renderizar_tudo()

    def _carregar_mock(self):
        self.modo_local = True
        self.lbl_status_api.setText("Modo local (demo)\nSem /api/admin/resumo/")
        self.pedidos = [
            {"numero": "PED-20261223-005", "loja_nome": "Colchões Du' Sono - Palmeiras", "parceiro_cnpj": "50046447000170", "status": "Em rota", "total_congelado": "690.86", "chave_nf": ""},
            {"numero": "PED-20261223-003", "loja_nome": "Du' Sono Rio Verde", "parceiro_cnpj": "11485715000602", "status": "Em rota", "total_congelado": "1840.00", "chave_nf": ""},
        ]
        self.parceiros = [
            {"nome_fantasia": "Colchões Du' Sono - Palmeiras", "cnpj": "50046447000170", "cidade_uf": "Palmeiras de Goiás/GO", "limite_credito": "1000000.00", "credito_usado": "690.86", "ativo": True},
            {"nome_fantasia": "Du' Sono Rio Verde", "cnpj": "11485715000602", "cidade_uf": "Rio Verde/GO", "limite_credito": "1000000.00", "credito_usado": "1840.00", "ativo": True},
        ]
        self.acertos = [
            {"periodo": "12/2026", "parceiro_cnpj": "50046447000170", "status": "Aberto", "total_acerto": "0.00", "fechado_em": "—", "saldo_virado_em": "Pendente"},
        ]
        self.api_keys = [
            {"nome_cliente": "Rio Verde", "parceiro": "Du' Sono Rio Verde", "prefixo": "ds_live_V9yY", "ativo": True},
        ]

    def _renderizar_tudo(self):
        limite = sum(Decimal(str(p.get("limite_credito", "0.00"))) for p in self.parceiros if p.get("ativo", True))
        usado = sum(Decimal(str(p.get("credito_usado", "0.00"))) for p in self.parceiros if p.get("ativo", True))
        abertos = sum(1 for p in self.pedidos if p.get("status") != "Cancelado")
        acertos_pend = sum(1 for a in self.acertos if a.get("status") != "Fechado")

        self.kpi_limite[1].setText(fmt_brl(limite))
        self.kpi_usado[1].setText(fmt_brl(usado))
        self.kpi_abertos[1].setText(str(abertos))
        self.kpi_acertos[1].setText(str(acertos_pend))

        self._preencher_tabela(
            self.tab_pedidos,
            [[p["numero"], p["loja_nome"], p["parceiro_cnpj"], p["status"], fmt_brl(p["total_congelado"]), p.get("chave_nf") or "—"] for p in self.pedidos],
        )
        self._preencher_tabela(
            self.tab_parceiros,
            [[p["nome_fantasia"], p["cnpj"], p.get("cidade_uf", "—"), fmt_brl(p["limite_credito"]), fmt_brl(p["credito_usado"]), "Sim" if p.get("ativo") else "Não"] for p in self.parceiros],
        )
        self._preencher_tabela(
            self.tab_acertos,
            [[a["periodo"], a["parceiro_cnpj"], a["status"], fmt_brl(a.get("total_acerto", "0.00")), a.get("fechado_em", "—"), a.get("saldo_virado_em", "Pendente")] for a in self.acertos],
        )
        self._preencher_tabela(
            self.tab_keys,
            [[k["nome_cliente"], k.get("parceiro", "—"), k.get("prefixo", "—"), "Sim" if k.get("ativo") else "Não"] for k in self.api_keys],
        )
        self._aplicar_filtros()

    def _preencher_tabela(self, tabela: QTableWidget, linhas: list[list[str]]):
        tabela.setRowCount(len(linhas))
        for r, cols in enumerate(linhas):
            for c, txt in enumerate(cols):
                item = QTableWidgetItem(str(txt))
                item.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
                tabela.setItem(r, c, item)

    def _aplicar_filtros(self):
        termo = self.inp_busca.text().strip().lower()
        status_filtro = self.cmb_status.currentText()
        tabela = self.stack.currentWidget()
        for r in range(tabela.rowCount()):
            texto_linha = " ".join((tabela.item(r, c).text() if tabela.item(r, c) else "") for c in range(tabela.columnCount())).lower()
            ok_texto = not termo or termo in texto_linha
            ok_status = True
            if tabela is self.tab_pedidos and status_filtro != "Todos":
                st_item = tabela.item(r, 3)
                ok_status = (st_item.text() == status_filtro) if st_item else True
            tabela.setRowHidden(r, not (ok_texto and ok_status))

    def _linha_pedido_selecionado(self) -> dict | None:
        row = self.tab_pedidos.currentRow()
        if row < 0:
            QMessageBox.information(self, "Seleção", "Selecione um pedido na tabela.")
            return None
        numero = self.tab_pedidos.item(row, 0).text()
        return next((p for p in self.pedidos if p["numero"] == numero), None)

    def _nfe_linha_selecionada(self):
        p = self._linha_pedido_selecionado()
        if p:
            self.abrir_modal_nfe(p["numero"], p.get("chave_nf") or "")

    def abrir_modal_nfe(self, numero: str = "", chave: str = ""):
        dlg = DialogoNFe(numero=numero, chave=chave, parent=self)
        if dlg.exec() == QDialog.Accepted:
            num, chv = dlg.valores()
            self._post_api("/api/admin/pedidos/faturar/", {"numero": num, "chave_nf": chv})
            for p in self.pedidos:
                if p["numero"] == num:
                    p["chave_nf"] = chv
                    p["status"] = "Faturado"
            self.recalcular_todos_creditos(silencioso=True)
            QMessageBox.information(self, "NF-e registada", f"Pedido {num} faturado com sucesso.")

    def alterar_status_pedido(self, novo_status: str):
        p = self._linha_pedido_selecionado()
        if not p:
            return
        if novo_status == "Cancelado":
            if QMessageBox.question(self, "Confirmar", f"Cancelar o pedido {p['numero']}?") != QMessageBox.Yes:
                return
        self._post_api("/api/admin/pedidos/status/", {"numero": p["numero"], "status": novo_status})
        p["status"] = novo_status
        self.recalcular_todos_creditos(silencioso=True)
        QMessageBox.information(self, "Atualizado", f"Pedido {p['numero']} marcado como {novo_status}.")

    def _linha_parceiro_selecionado(self) -> dict | None:
        row = self.tab_parceiros.currentRow()
        if row < 0:
            QMessageBox.information(self, "Seleção", "Selecione um parceiro na tabela.")
            return None
        cnpj = self.tab_parceiros.item(row, 1).text()
        return next((pa for pa in self.parceiros if pa["cnpj"] == cnpj), None)

    def cadastrar_parceiro(self):
        dlg = DialogoNovoParceiro(parent=self)
        if dlg.exec() == QDialog.Accepted:
            novo = dlg.valores()
            if any(somente_digitos(p["cnpj"]) == novo["cnpj"] for p in self.parceiros):
                QMessageBox.warning(self, "Duplicado", "Já existe um parceiro cadastrado com este CNPJ.")
                return
            self._post_api("/api/admin/parceiros/criar/", novo)
            self.parceiros.append(novo)
            self._renderizar_tudo()
            QMessageBox.information(self, "Cadastrado", f"Parceiro {novo['nome_fantasia']} adicionado.")

    def editar_parceiro_selecionado(self):
        pa = self._linha_parceiro_selecionado()
        if not pa:
            return
        dlg = DialogoParceiro(pa, parent=self)
        if dlg.exec() == QDialog.Accepted:
            limite, ativo = dlg.valores()
            self._post_api("/api/admin/parceiros/atualizar/", {"cnpj": pa["cnpj"], "limite_credito": limite, "ativo": ativo})
            pa["limite_credito"] = limite
            pa["ativo"] = ativo
            self._renderizar_tudo()
            QMessageBox.information(self, "Guardado", f"Parceiro {pa['nome_fantasia']} atualizado.")

    def alternar_ativo_parceiro(self):
        pa = self._linha_parceiro_selecionado()
        if not pa:
            return
        pa["ativo"] = not pa.get("ativo", True)
        self._post_api("/api/admin/parceiros/atualizar/", {"cnpj": pa["cnpj"], "limite_credito": pa["limite_credito"], "ativo": pa["ativo"]})
        self._renderizar_tudo()

    def recalcular_todos_creditos(self, silencioso: bool = False):
        self._post_api("/api/admin/parceiros/recalcular-credito/", {})
        for pa in self.parceiros:
            cnpj = somente_digitos(pa["cnpj"])
            soma = sum(
                Decimal(str(p.get("total_congelado", "0.00")))
                for p in self.pedidos
                if somente_digitos(p.get("parceiro_cnpj", "")) == cnpj
                and p.get("status") in STATUS_CONSOME_CREDITO
            )
            pa["credito_usado"] = str(soma.quantize(Decimal("0.01")))
        self._renderizar_tudo()
        if not silencioso:
            QMessageBox.information(self, "Crédito recalculado", "Crédito usado atualizado para todos os parceiros.")

    def fechar_acerto_selecionado(self):
        row = self.tab_acertos.currentRow()
        if row < 0:
            QMessageBox.information(self, "Seleção", "Selecione um acerto na tabela.")
            return
        periodo = self.tab_acertos.item(row, 0).text()
        cnpj = self.tab_acertos.item(row, 1).text()
        if QMessageBox.question(self, "Confirmar fecho", f"Fechar acerto {periodo} ({cnpj}) e virar saldo?") != QMessageBox.Yes:
            return
        self._post_api("/api/admin/acertos/fechar/", {"periodo": periodo, "parceiro_cnpj": cnpj})
        for a in self.acertos:
            if a["periodo"] == periodo and a["parceiro_cnpj"] == cnpj:
                a["status"] = "Fechado"
                a["saldo_virado_em"] = "Concluído"
        self._renderizar_tudo()
        QMessageBox.information(self, "Acerto fechado", f"Acerto {periodo} fechado e saldo virado.")

    def _linha_key_selecionada(self) -> dict | None:
        row = self.tab_keys.currentRow()
        if row < 0:
            QMessageBox.information(self, "Seleção", "Selecione uma API Key na tabela.")
            return None
        nome = self.tab_keys.item(row, 0).text()
        return next((k for k in self.api_keys if k["nome_cliente"] == nome), None)

    def rotacionar_key_selecionada(self):
        k = self._linha_key_selecionada()
        if not k:
            return
        if QMessageBox.question(self, "Rotacionar chave", f"Gerar nova API Key para {k['nome_cliente']}?\nA chave antiga deixará de funcionar.") != QMessageBox.Yes:
            return
        resp = self._post_api("/api/admin/api-keys/rotacionar/", {"nome_cliente": k["nome_cliente"]})
        nova_key = (resp or {}).get("nova_key") or f"ds_live_{secrets.token_urlsafe(24)}"
        k["prefixo"] = nova_key[:12]
        self._renderizar_tudo()
        QApplication.clipboard().setText(nova_key)
        QMessageBox.warning(
            self,
            "Nova API Key (copiada)",
            f"Cliente: {k['nome_cliente']}\nChave: {nova_key}\n\nJá foi copiada para a área de transferência.",
        )

    def alternar_ativo_key(self):
        k = self._linha_key_selecionada()
        if not k:
            return
        k["ativo"] = not k.get("ativo", True)
        self._post_api("/api/admin/api-keys/status/", {"nome_cliente": k["nome_cliente"], "ativo": k["ativo"]})
        self._renderizar_tudo()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    win = AdminPrincipalWindow()
    win.show()
    sys.exit(app.exec())