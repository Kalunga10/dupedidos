from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QDialog, QFormLayout,
    QDoubleSpinBox, QCheckBox, QMessageBox, QWidget
)

COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_DANGER = "#DC2626"

API_BASE_URL_DEFAULT = "http://127.0.0.1:8000"
API_PARCEIROS_ENDPOINT = "/api/v1/parceiros"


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


class ParceiroFormDialog(QDialog):
    """Modal para criar ou editar um parceiro."""

    def __init__(self, dados: dict | None = None, parent=None):
        super().__init__(parent)
        self._dados = dict(dados or {})
        self._editando = bool(self._dados.get("id"))
        self.setWindowTitle("Editar Parceiro" if self._editando else "Novo Parceiro")
        self.setMinimumWidth(460)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(9)

        self.inp_nome_fantasia = QLineEdit(str(self._dados.get("nome_fantasia") or self._dados.get("nome") or ""))
        self.inp_razao_social = QLineEdit(str(self._dados.get("razao_social") or ""))
        self.inp_cnpj = QLineEdit(str(self._dados.get("cnpj") or ""))
        self.inp_responsavel = QLineEdit(str(self._dados.get("responsavel") or ""))
        self.inp_telefone = QLineEdit(str(self._dados.get("telefone") or ""))
        self.inp_email = QLineEdit(str(self._dados.get("email") or ""))
        self.inp_endereco = QLineEdit(str(self._dados.get("endereco") or ""))
        self.inp_cidade = QLineEdit(str(self._dados.get("cidade") or ""))
        self.inp_estado = QLineEdit(str(self._dados.get("estado") or ""))
        self.inp_estado.setMaxLength(2)

        self.spin_limite = QDoubleSpinBox()
        self.spin_limite.setRange(0.0, 99999999.99)
        self.spin_limite.setDecimals(2)
        self.spin_limite.setPrefix("R$ ")
        self.spin_limite.setGroupSeparatorShown(True)
        self.spin_limite.setValue(_to_float(self._dados.get("limite_credito"), 0.0))

        self.chk_ativo = QCheckBox("Parceiro ativo")
        self.chk_ativo.setChecked(bool(self._dados.get("ativo", True)))

        form.addRow("Nome fantasia*:", self.inp_nome_fantasia)
        form.addRow("Razão social:", self.inp_razao_social)
        form.addRow("CNPJ:", self.inp_cnpj)
        form.addRow("Responsável:", self.inp_responsavel)
        form.addRow("Telefone:", self.inp_telefone)
        form.addRow("E-mail:", self.inp_email)
        form.addRow("Endereço:", self.inp_endereco)
        form.addRow("Cidade:", self.inp_cidade)
        form.addRow("UF:", self.inp_estado)
        form.addRow("Limite de crédito:", self.spin_limite)
        form.addRow("", self.chk_ativo)
        layout.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("Salvar")
        btn_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 8px 18px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
        """)
        btn_save.clicked.connect(self._validar_e_aceitar)

        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        layout.addLayout(btns)

    def _validar_e_aceitar(self):
        if not self.inp_nome_fantasia.text().strip():
            QMessageBox.warning(self, "Campo obrigatório", "Informe o Nome fantasia do parceiro.")
            return
        self.accept()

    def obter_payload(self) -> dict:
        nome = self.inp_nome_fantasia.text().strip()
        return {
            "nome_fantasia": nome,
            "nome": nome,
            "razao_social": self.inp_razao_social.text().strip() or nome,
            "cnpj": self.inp_cnpj.text().strip(),
            "responsavel": self.inp_responsavel.text().strip(),
            "telefone": self.inp_telefone.text().strip(),
            "email": self.inp_email.text().strip(),
            "endereco": self.inp_endereco.text().strip(),
            "cidade": self.inp_cidade.text().strip(),
            "estado": self.inp_estado.text().strip().upper(),
            "limite_credito": round(float(self.spin_limite.value()), 2),
            "ativo": bool(self.chk_ativo.isChecked()),
        }


class AdminParceirosPage(QFrame):
    """Tela administrativa de gestão de Parceiros (Lojas)."""

    parceiros_atualizados = Signal()

    def __init__(self, api_context_getter=None, endpoint: str = API_PARCEIROS_ENDPOINT, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._parceiros: list[dict] = []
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
            "headers": headers,
        }

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        top = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_tit = QLabel("Administração — Parceiros / Lojas")
        lbl_tit.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_sub = QLabel("Gerencie lojas parceiras, contatos e limite de crédito diretamente pela API.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_tit)
        tit_box.addWidget(lbl_sub)
        top.addLayout(tit_box)
        top.addStretch()

        self.btn_novo = QPushButton("+ Novo parceiro")
        self.btn_novo.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_novo.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 9px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
        """)
        self.btn_novo.clicked.connect(self._novo_parceiro)

        self.btn_editar = QPushButton("Editar selecionado")
        self.btn_editar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_editar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #C7D2FE;
                border-radius: 8px;
                padding: 9px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #D1D9FF; }}
        """)
        self.btn_editar.clicked.connect(self._editar_selecionado)

        self.btn_atualizar = QPushButton("Atualizar")
        self.btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_atualizar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 9px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
        """)
        self.btn_atualizar.clicked.connect(self.carregar_dados)

        top.addWidget(self.btn_novo)
        top.addWidget(self.btn_editar)
        top.addWidget(self.btn_atualizar)
        layout.addLayout(top)

        barra_busca = QHBoxLayout()
        self.inp_busca = QLineEdit()
        self.inp_busca.setPlaceholderText("Buscar por nome, CNPJ, cidade ou responsável...")
        self.inp_busca.textChanged.connect(self._renderizar_tabela)
        self.inp_busca.setStyleSheet(f"""
            QLineEdit {{
                background-color: {COLOR_WHITE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
            }}
        """)
        self.lbl_status = QLabel("0 parceiros")
        self.lbl_status.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 12px; font-weight: 700;")
        barra_busca.addWidget(self.inp_busca, 1)
        barra_busca.addWidget(self.lbl_status)
        layout.addLayout(barra_busca)

        self.tabela = QTableWidget(0, 7)
        self.tabela.setHorizontalHeaderLabels([
            "ID", "Loja / Nome fantasia", "CNPJ", "Cidade/UF", "Telefone", "Limite de crédito", "Status"
        ])
        self.tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tabela.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.tabela.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabela.setSelectionMode(QTableWidget.SingleSelection)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.doubleClicked.connect(self._editar_selecionado)
        layout.addWidget(self.tabela, 1)

    def carregar_dados(self):
        cfg = self._ctx()
        erro = None
        itens = []
        try:
            resp = requests.get(cfg["url"], headers=cfg["headers"], timeout=5)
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
                itens = [p for p in brutos if isinstance(p, dict)]
        except Exception as exc:
            erro = str(exc)

        self._parceiros = itens
        self._renderizar_tabela(erro_api=erro)

    def _renderizar_tabela(self, erro_api: str | None = None):
        termo = self.inp_busca.text().strip().lower()
        filtrados = []
        for p in self._parceiros:
            nome = str(p.get("nome_fantasia") or p.get("nome") or p.get("razao_social") or "")
            cnpj = str(p.get("cnpj") or "")
            cidade = str(p.get("cidade") or "")
            resp_nome = str(p.get("responsavel") or "")
            if termo and termo not in f"{nome} {cnpj} {cidade} {resp_nome}".lower():
                continue
            filtrados.append(p)

        self.tabela.setRowCount(len(filtrados))
        for row, p in enumerate(filtrados):
            pid = p.get("id", "")
            nome = str(p.get("nome_fantasia") or p.get("nome") or p.get("razao_social") or "—")
            cnpj = str(p.get("cnpj") or "—")
            cidade_uf = f"{p.get('cidade', '')} - {p.get('estado', '')}".strip(" -") or "—"
            tel = str(p.get("telefone") or "—")
            limite = _fmt_brl(p.get("limite_credito", 0))
            status_txt = "Ativo" if p.get("ativo", True) else "Inativo"

            item_id = QTableWidgetItem(str(pid))
            item_id.setData(Qt.UserRole, p)
            self.tabela.setItem(row, 0, item_id)
            self.tabela.setItem(row, 1, QTableWidgetItem(nome))
            self.tabela.setItem(row, 2, QTableWidgetItem(cnpj))
            self.tabela.setItem(row, 3, QTableWidgetItem(cidade_uf))
            self.tabela.setItem(row, 4, QTableWidgetItem(tel))
            self.tabela.setItem(row, 5, QTableWidgetItem(limite))
            self.tabela.setItem(row, 6, QTableWidgetItem(status_txt))

        if erro_api:
            self.lbl_status.setText(f"API indisponível ({erro_api})")
        else:
            self.lbl_status.setText(f"{len(filtrados)} parceiro(s)")

    def _parceiro_selecionado(self) -> dict | None:
        row = self.tabela.currentRow()
        if row < 0:
            return None
        item = self.tabela.item(row, 0)
        return item.data(Qt.UserRole) if item is not None else None

    def _novo_parceiro(self):
        dlg = ParceiroFormDialog(parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        cfg = self._ctx()
        try:
            resp = requests.post(cfg["url"], headers=cfg["headers"], json=dlg.obter_payload(), timeout=6)
            if resp.status_code in (200, 201):
                QMessageBox.information(self, "Sucesso", "Parceiro cadastrado com sucesso.")
                self.carregar_dados()
                self.parceiros_atualizados.emit()
                return
            QMessageBox.warning(self, "Erro ao cadastrar", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao cadastrar parceiro: {exc}")

    def _editar_selecionado(self):
        dados = self._parceiro_selecionado()
        if not dados:
            QMessageBox.information(self, "Seleção necessária", "Selecione um parceiro na tabela para editar.")
            return
        pid = dados.get("id")
        if pid is None:
            return

        dlg = ParceiroFormDialog(dados=dados, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return

        cfg = self._ctx()
        url_item = f"{cfg['url'].rstrip('/')}/{pid}/"
        try:
            resp = requests.patch(url_item, headers=cfg["headers"], json=dlg.obter_payload(), timeout=6)
            if resp.status_code in (200, 204):
                QMessageBox.information(self, "Sucesso", "Parceiro atualizado com sucesso.")
                self.carregar_dados()
                self.parceiros_atualizados.emit()
                return
            QMessageBox.warning(self, "Erro ao atualizar", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao atualizar parceiro: {exc}")
