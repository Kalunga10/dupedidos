from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor, QColor
from PySide6.QtWidgets import (
    QApplication, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QDialog, QFormLayout,
    QDoubleSpinBox, QCheckBox, QMessageBox
)

COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_DANGER = "#DC2626"
COLOR_DANGER_LIGHT = "#FEE2E2"
COLOR_SUCCESS = "#16A34A"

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


def _create_eye_btn(target: QLineEdit, parent=None) -> QPushButton:
    btn = QPushButton("👁", parent)
    btn.setCheckable(True)
    btn.setFixedWidth(36)
    btn.setCursor(QCursor(Qt.PointingHandCursor))
    btn.setToolTip("Mostrar / ocultar")

    def _toggle(checked: bool):
        target.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)

    btn.toggled.connect(_toggle)
    return btn


class ParceiroFormDialog(QDialog):
    """Modal para criar ou editar um parceiro completo (incluindo login e senha)."""

    def __init__(self, dados: dict | None = None, parent=None):
        super().__init__(parent)
        self._dados = dict(dados or {})
        self._editando = bool(self._dados.get("id"))
        self.setWindowTitle("Editar Parceiro" if self._editando else "Novo Parceiro")
        self.setMinimumWidth(500)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(8)

        self.inp_nome_fantasia = QLineEdit(str(self._dados.get("nome_fantasia") or self._dados.get("nome") or ""))
        self.inp_razao_social = QLineEdit(str(self._dados.get("razao_social") or ""))
        self.inp_cnpj = QLineEdit(str(self._dados.get("cnpj") or ""))
        self.inp_responsavel = QLineEdit(str(self._dados.get("responsavel") or ""))
        self.inp_tel_resp = QLineEdit(str(self._dados.get("telefone_responsavel") or ""))
        self.inp_telefone = QLineEdit(str(self._dados.get("telefone") or ""))
        self.inp_whatsapp = QLineEdit(str(self._dados.get("whatsapp") or ""))
        self.inp_email = QLineEdit(str(self._dados.get("email") or ""))
        self.inp_endereco = QLineEdit(str(self._dados.get("endereco") or ""))
        self.inp_cidade = QLineEdit(str(self._dados.get("cidade") or ""))
        self.inp_cep = QLineEdit(str(self._dados.get("cep") or ""))
        self.inp_estado = QLineEdit(str(self._dados.get("estado") or ""))
        self.inp_estado.setMaxLength(2)

        self.inp_login = QLineEdit(str(self._dados.get("login") or ""))
        self.inp_senha = QLineEdit()
        self.inp_senha.setEchoMode(QLineEdit.Password)
        self.inp_senha.setPlaceholderText(
            "Deixe em branco para manter a senha atual" if self._editando else "Mínimo 6 caracteres"
        )
        senha_row = QHBoxLayout()
        senha_row.setSpacing(6)
        senha_row.addWidget(self.inp_senha)
        senha_row.addWidget(_create_eye_btn(self.inp_senha, self))

        self.spin_limite = QDoubleSpinBox()
        self.spin_limite.setRange(0.0, 99999999.99)
        self.spin_limite.setDecimals(2)
        self.spin_limite.setPrefix("R$ ")
        self.spin_limite.setGroupSeparatorShown(True)
        self.spin_limite.setValue(_to_float(self._dados.get("limite_credito"), 0.0))

        self.chk_ativo = QCheckBox("Parceiro ativo (desmarque para bloquear acesso)")
        self.chk_ativo.setChecked(bool(self._dados.get("ativo", True)))

        form.addRow("Nome fantasia*:", self.inp_nome_fantasia)
        form.addRow("Razão social:", self.inp_razao_social)
        form.addRow("CNPJ:", self.inp_cnpj)
        form.addRow("Responsável:", self.inp_responsavel)
        form.addRow("Tel. responsável:", self.inp_tel_resp)
        form.addRow("Telefone:", self.inp_telefone)
        form.addRow("WhatsApp:", self.inp_whatsapp)
        form.addRow("E-mail:", self.inp_email)
        form.addRow("Endereço:", self.inp_endereco)
        form.addRow("Cidade:", self.inp_cidade)
        form.addRow("CEP:", self.inp_cep)
        form.addRow("UF:", self.inp_estado)
        form.addRow("Login*:", self.inp_login)
        form.addRow("Senha inicial / nova:", senha_row)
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
        if not self.inp_login.text().strip():
            QMessageBox.warning(self, "Campo obrigatório", "Informe o Login do parceiro.")
            return
        senha = self.inp_senha.text().strip()
        if not self._editando and len(senha) < 6:
            QMessageBox.warning(self, "Senha inválida", "Informe uma senha inicial com pelo menos 6 caracteres.")
            return
        if self._editando and senha and len(senha) < 6:
            QMessageBox.warning(self, "Senha inválida", "A nova senha deve ter pelo menos 6 caracteres.")
            return
        self.accept()

    def obter_payload(self) -> dict:
        nome = self.inp_nome_fantasia.text().strip()
        payload = {
            "nome_fantasia": nome,
            "nome": nome,
            "razao_social": self.inp_razao_social.text().strip() or nome,
            "cnpj": self.inp_cnpj.text().strip(),
            "responsavel": self.inp_responsavel.text().strip(),
            "telefone_responsavel": self.inp_tel_resp.text().strip(),
            "telefone": self.inp_telefone.text().strip(),
            "whatsapp": self.inp_whatsapp.text().strip(),
            "email": self.inp_email.text().strip(),
            "endereco": self.inp_endereco.text().strip(),
            "cidade": self.inp_cidade.text().strip(),
            "cep": self.inp_cep.text().strip(),
            "estado": self.inp_estado.text().strip().upper(),
            "login": self.inp_login.text().strip(),
            "limite_credito": round(float(self.spin_limite.value()), 2),
            "ativo": bool(self.chk_ativo.isChecked()),
        }
        senha = self.inp_senha.text().strip()
        if senha:
            payload["senha"] = senha
        return payload


class ResetSenhaDialog(QDialog):
    """Modal rápido para redefinir senha do parceiro."""

    def __init__(self, nome_parceiro: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Redefinir senha — {nome_parceiro}")
        self.setMinimumWidth(400)
        self.nova_senha = ""
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        lbl = QLabel("Digite a nova senha para este parceiro (mínimo 6 caracteres):")
        lbl.setWordWrap(True)
        layout.addWidget(lbl)

        row1 = QHBoxLayout()
        self.inp_senha = QLineEdit()
        self.inp_senha.setEchoMode(QLineEdit.Password)
        self.inp_senha.setPlaceholderText("Nova senha")
        row1.addWidget(self.inp_senha)
        row1.addWidget(_create_eye_btn(self.inp_senha, self))
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.inp_conf = QLineEdit()
        self.inp_conf.setEchoMode(QLineEdit.Password)
        self.inp_conf.setPlaceholderText("Confirmar nova senha")
        row2.addWidget(self.inp_conf)
        row2.addWidget(_create_eye_btn(self.inp_conf, self))
        layout.addLayout(row2)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Salvar senha")
        btn_ok.setStyleSheet(f"""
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
        btn_ok.clicked.connect(self._validar)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)

    def _validar(self):
        s1 = self.inp_senha.text().strip()
        s2 = self.inp_conf.text().strip()
        if len(s1) < 6:
            QMessageBox.warning(self, "Senha curta", "A senha deve ter pelo menos 6 caracteres.")
            return
        if s1 != s2:
            QMessageBox.warning(self, "Senhas diferentes", "A confirmação não confere com a nova senha.")
            return
        self.nova_senha = s1
        self.accept()


class ApiKeyManagerDialog(QDialog):
    """Modal para exibir a chave recém-gerada e copiar com um clique."""

    def __init__(self, nome_parceiro: str, api_key_gerada: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"API Key — {nome_parceiro}")
        self.setMinimumWidth(460)
        self._key = api_key_gerada
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        lbl = QLabel(
            "Copie a API Key abaixo agora. Por segurança, ela não será exibida novamente:"
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {COLOR_TEXT}; font-weight: 600;")
        layout.addWidget(lbl)

        self.inp_key = QLineEdit(self._key)
        self.inp_key.setReadOnly(True)
        self.inp_key.setStyleSheet(f"""
            QLineEdit {{
                background-color: #F8FAFC;
                border: 1.5px solid {COLOR_PRIMARY};
                border-radius: 8px;
                padding: 10px;
                font-family: Consolas, monospace;
                font-size: 13px;
            }}
        """)
        layout.addWidget(self.inp_key)

        btns = QHBoxLayout()
        btn_copiar = QPushButton("Copiar chave")
        btn_copiar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_copiar.setStyleSheet(f"""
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
        btn_copiar.clicked.connect(self._copiar)

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(self.accept)

        btns.addStretch()
        btns.addWidget(btn_copiar)
        btns.addWidget(btn_fechar)
        layout.addLayout(btns)

    def _copiar(self):
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._key)
            QMessageBox.information(self, "Copiado", "API Key copiada para a área de transferência.")


class AdminParceirosPage(QFrame):
    """Tela administrativa completa de Parceiros: cadastro, senhas, API Keys e bloqueio."""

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

    def _btn_style(self, bg: str, fg: str, border: str = "none", hover: str = "") -> str:
        hv = hover or bg
        return f"""
            QPushButton {{
                background-color: {bg};
                color: {fg};
                border: {border};
                border-radius: 8px;
                padding: 8px 13px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {hv}; }}
        """

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        top = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_tit = QLabel("Administração — Parceiros / Lojas")
        lbl_tit.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_sub = QLabel("Cadastro completo, senhas, API Keys, crédito e bloqueio de acesso.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_tit)
        tit_box.addWidget(lbl_sub)
        top.addLayout(tit_box)
        top.addStretch()

        self.btn_atualizar = QPushButton("Atualizar")
        self.btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_atualizar.setStyleSheet(
            self._btn_style(COLOR_WHITE, COLOR_PRIMARY, f"1px solid {COLOR_BORDER}", COLOR_PRIMARY_LIGHT)
        )
        self.btn_atualizar.clicked.connect(self.carregar_dados)
        top.addWidget(self.btn_atualizar)
        layout.addLayout(top)

        acoes = QHBoxLayout()
        acoes.setSpacing(8)

        self.btn_novo = QPushButton("+ Novo parceiro")
        self.btn_novo.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_novo.setStyleSheet(self._btn_style(COLOR_PRIMARY, COLOR_WHITE, "none", COLOR_PRIMARY_HOVER))
        self.btn_novo.clicked.connect(self._novo_parceiro)

        self.btn_editar = QPushButton("Editar")
        self.btn_editar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_editar.setStyleSheet(
            self._btn_style(COLOR_PRIMARY_LIGHT, COLOR_PRIMARY, "1px solid #C7D2FE", "#D1D9FF")
        )
        self.btn_editar.clicked.connect(self._editar_selecionado)

        self.btn_bloquear = QPushButton("Bloquear / Ativar")
        self.btn_bloquear.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_bloquear.setStyleSheet(
            self._btn_style(COLOR_DANGER_LIGHT, COLOR_DANGER, "1px solid #FECACA", "#FCA5A5")
        )
        self.btn_bloquear.clicked.connect(self._alternar_status_acesso)

        self.btn_senha = QPushButton("Redefinir senha")
        self.btn_senha.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_senha.setStyleSheet(
            self._btn_style(COLOR_WHITE, COLOR_TEXT, f"1px solid {COLOR_BORDER}", "#F1F5F9")
        )
        self.btn_senha.clicked.connect(self._redefinir_senha)

        self.btn_gerar_key = QPushButton("Gerar / Rotacionar API Key")
        self.btn_gerar_key.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_gerar_key.setStyleSheet(
            self._btn_style(COLOR_WHITE, COLOR_PRIMARY, f"1px solid {COLOR_BORDER}", COLOR_PRIMARY_LIGHT)
        )
        self.btn_gerar_key.clicked.connect(self._gerar_ou_rotacionar_key)

        self.btn_revogar_key = QPushButton("Revogar Keys")
        self.btn_revogar_key.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_revogar_key.setStyleSheet(
            self._btn_style(COLOR_WHITE, COLOR_DANGER, "1px solid #FECACA", COLOR_DANGER_LIGHT)
        )
        self.btn_revogar_key.clicked.connect(self._revogar_keys)

        acoes.addWidget(self.btn_novo)
        acoes.addWidget(self.btn_editar)
        acoes.addWidget(self.btn_bloquear)
        acoes.addWidget(self.btn_senha)
        acoes.addWidget(self.btn_gerar_key)
        acoes.addWidget(self.btn_revogar_key)
        acoes.addStretch()
        layout.addLayout(acoes)

        barra_busca = QHBoxLayout()
        self.inp_busca = QLineEdit()
        self.inp_busca.setPlaceholderText("Buscar por nome, CNPJ, cidade, login ou responsável...")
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

        self.tabela = QTableWidget(0, 9)
        self.tabela.setHorizontalHeaderLabels([
            "ID", "Loja / Nome fantasia", "CNPJ", "Cidade/UF", "Login",
            "Limite", "Usado", "Disponível", "Status"
        ])
        self.tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for col in (2, 3, 4, 5, 6, 7, 8):
            self.tabela.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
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
            resp = requests.get(cfg["url"], headers=cfg["headers"], timeout=6)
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
            texto = " ".join(str(p.get(k) or "") for k in ("nome_fantasia", "nome", "razao_social", "cnpj", "cidade", "login", "responsavel")).lower()
            if termo and termo not in texto:
                continue
            filtrados.append(p)

        self.tabela.setRowCount(len(filtrados))
        for row, p in enumerate(filtrados):
            pid = p.get("id", "")
            nome = str(p.get("nome_fantasia") or p.get("nome") or p.get("razao_social") or "—")
            cnpj = str(p.get("cnpj") or "—")
            cidade_uf = f"{p.get('cidade', '')} - {p.get('estado', '')}".strip(" -") or "—"
            login = str(p.get("login") or "—")
            limite = _fmt_brl(p.get("limite_credito", 0))
            usado = _fmt_brl(p.get("credito_usado", 0))
            disp = _fmt_brl(p.get("credito_disponivel", 0))
            ativo = bool(p.get("ativo", True))

            item_id = QTableWidgetItem(str(pid))
            item_id.setData(Qt.UserRole, p)
            item_status = QTableWidgetItem("Ativo" if ativo else "Bloqueado")
            item_status.setForeground(QColor(COLOR_SUCCESS if ativo else COLOR_DANGER))

            self.tabela.setItem(row, 0, item_id)
            self.tabela.setItem(row, 1, QTableWidgetItem(nome))
            self.tabela.setItem(row, 2, QTableWidgetItem(cnpj))
            self.tabela.setItem(row, 3, QTableWidgetItem(cidade_uf))
            self.tabela.setItem(row, 4, QTableWidgetItem(login))
            self.tabela.setItem(row, 5, QTableWidgetItem(limite))
            self.tabela.setItem(row, 6, QTableWidgetItem(usado))
            self.tabela.setItem(row, 7, QTableWidgetItem(disp))
            self.tabela.setItem(row, 8, item_status)

        if erro_api:
            self.lbl_status.setText(f"API indisponível ({erro_api})")
        else:
            self.lbl_status.setText(f"{len(filtrados)} parceiro(s)")

    def _parceiro_selecionado(self) -> dict | None:
        row = self.tabela.currentRow()
        if row < 0:
            QMessageBox.information(self, "Seleção necessária", "Selecione um parceiro na tabela.")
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

    def _alternar_status_acesso(self):
        dados = self._parceiro_selecionado()
        if not dados:
            return
        pid = dados.get("id")
        nome = dados.get("nome_fantasia") or dados.get("nome") or f"#{pid}"
        ativo_atual = bool(dados.get("ativo", True))
        novo_status = not ativo_atual
        acao_txt = "ativar" if novo_status else "bloquear"

        confirm = QMessageBox.question(
            self,
            f"{acao_txt.capitalize()} acesso",
            f"Deseja {acao_txt} o acesso do parceiro '{nome}'?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        cfg = self._ctx()
        url_item = f"{cfg['url'].rstrip('/')}/{pid}/"
        try:
            resp = requests.patch(url_item, headers=cfg["headers"], json={"ativo": novo_status}, timeout=6)
            if resp.status_code in (200, 204):
                QMessageBox.information(self, "Sucesso", f"Acesso {'ativado' if novo_status else 'bloqueado'}.")
                self.carregar_dados()
                self.parceiros_atualizados.emit()
                return
            QMessageBox.warning(self, "Erro", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao alterar status: {exc}")

    def _redefinir_senha(self):
        dados = self._parceiro_selecionado()
        if not dados:
            return
        pid = dados.get("id")
        nome = dados.get("nome_fantasia") or dados.get("nome") or f"#{pid}"
        dlg = ResetSenhaDialog(nome, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return

        cfg = self._ctx()
        url_item = f"{cfg['url'].rstrip('/')}/{pid}/"
        try:
            resp = requests.patch(url_item, headers=cfg["headers"], json={"senha": dlg.nova_senha}, timeout=6)
            if resp.status_code in (200, 204):
                QMessageBox.information(self, "Sucesso", f"Senha de '{nome}' redefinida com sucesso.")
                return
            QMessageBox.warning(self, "Erro", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao redefinir senha: {exc}")

    def _gerar_ou_rotacionar_key(self):
        dados = self._parceiro_selecionado()
        if not dados:
            return
        pid = dados.get("id")
        nome = dados.get("nome_fantasia") or dados.get("nome") or f"#{pid}"
        confirm = QMessageBox.question(
            self,
            "Gerar / Rotacionar API Key",
            f"Isso irá gerar uma nova API Key para '{nome}' (e substituir/rotacionar a chave atual). Continuar?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        cfg = self._ctx()
        url_key = f"{cfg['url'].rstrip('/')}/{pid}/api-key/"
        try:
            resp = requests.post(url_key, headers=cfg["headers"], timeout=6)
            if resp.status_code in (200, 201):
                body = resp.json()
                raw_key = body.get("api_key", "")
                ApiKeyManagerDialog(nome, api_key_gerada=raw_key, parent=self).exec()
                return
            QMessageBox.warning(self, "Erro", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao gerar API Key: {exc}")

    def _revogar_keys(self):
        dados = self._parceiro_selecionado()
        if not dados:
            return
        pid = dados.get("id")
        nome = dados.get("nome_fantasia") or dados.get("nome") or f"#{pid}"
        confirm = QMessageBox.question(
            self,
            "Revogar API Keys",
            f"Desativar todas as API Keys de '{nome}'? O acesso desktop deste parceiro será interrompido imediatamente.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        cfg = self._ctx()
        url_revogar = f"{cfg['url'].rstrip('/')}/{pid}/api-key/revogar/"
        try:
            resp = requests.post(url_revogar, headers=cfg["headers"], timeout=6)
            if resp.status_code in (200, 204):
                QMessageBox.information(self, "Sucesso", f"API Keys de '{nome}' revogadas.")
                return
            QMessageBox.warning(self, "Erro", f"HTTP {resp.status_code}: {resp.text}")
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao revogar API Keys: {exc}")
