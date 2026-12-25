import json
import os
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal, QSettings, QThread
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
    QPushButton, QFrame, QMessageBox, QScrollArea
)

COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_SUCCESS = "#16A34A"
COLOR_ERROR = "#DC2626"

API_BASE_URL = os.getenv("DUSONO_API_BASE_URL", "http://127.0.0.1:8000")
API_TROCAR_SENHA_ENDPOINT = os.getenv(
    "DUSONO_API_TROCAR_SENHA_ENDPOINT",
    "/api/v1/perfil/trocar-senha",
)
API_ROTACIONAR_KEY_ENDPOINT = os.getenv(
    "DUSONO_API_ROTACIONAR_KEY_ENDPOINT",
    "/api/v1/perfil/rotacionar-api-key",
)


def _criar_botao_olhinho(alvo: QLineEdit, parent=None) -> QPushButton:
    btn = QPushButton("👁", parent)
    btn.setCheckable(True)
    btn.setFixedSize(40, 38)
    btn.setCursor(QCursor(Qt.PointingHandCursor))
    btn.setToolTip("Mostrar / ocultar")
    btn.setStyleSheet(f"""
        QPushButton {{
            background-color: #F8FAFC;
            border: 1.5px solid {COLOR_BORDER};
            border-radius: 8px;
            font-size: 14px;
            color: {COLOR_TEXT};
        }}
        QPushButton:hover, QPushButton:checked {{
            background-color: {COLOR_PRIMARY_LIGHT};
            border-color: {COLOR_PRIMARY};
            color: {COLOR_PRIMARY};
        }}
    """)
    btn.toggled.connect(
        lambda checked: alvo.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
    )
    return btn


class _TrocarSenhaWorker(QThread):
    finished = Signal(bool, str)

    def __init__(self, url: str, headers: dict, payload: dict):
        super().__init__()
        self.url = url
        self.headers = headers
        self.payload = payload

    def run(self):
        try:
            resp = requests.post(self.url, json=self.payload, headers=self.headers, timeout=10)
            try:
                data = resp.json()
            except ValueError:
                data = {}
            msg = data.get("message") or data.get("detail") or resp.text.strip() or "Falha ao trocar senha."
            if resp.status_code == 200:
                self.finished.emit(True, msg)
            else:
                self.finished.emit(False, f"[{resp.status_code}] {msg}")
        except requests.exceptions.RequestException as exc:
            self.finished.emit(False, f"Erro de conexão:\n{exc}")


class _RotacionarKeyWorker(QThread):
    finished = Signal(bool, str, str)

    def __init__(self, url: str, headers: dict, payload: dict):
        super().__init__()
        self.url = url
        self.headers = headers
        self.payload = payload

    def run(self):
        try:
            resp = requests.post(self.url, json=self.payload, headers=self.headers, timeout=10)
            try:
                data = resp.json()
            except ValueError:
                data = {}
            msg = data.get("message") or data.get("detail") or resp.text.strip() or "Falha ao rotacionar API Key."
            nova_key = str(
                data.get("api_key")
                or data.get("nova_api_key")
                or (data.get("dados", {}).get("api_key") if isinstance(data.get("dados"), dict) else "")
                or ""
            ).strip()
            if resp.status_code == 200 and nova_key:
                self.finished.emit(True, msg, nova_key)
            elif resp.status_code == 200:
                self.finished.emit(False, "API respondeu 200, mas não retornou a nova API Key.", "")
            else:
                self.finished.emit(False, f"[{resp.status_code}] {msg}", "")
        except requests.exceptions.RequestException as exc:
            self.finished.emit(False, f"Erro de conexão:\n{exc}", "")


class PerfilPage(QWidget):
    api_key_alterada = Signal(str)
    senha_alterada = Signal()

    def __init__(
        self,
        username: str = "",
        parceiro_info: dict | None = None,
        api_client=None,
        parent=None,
    ):
        super().__init__(parent)
        self.username = (username or "").strip()
        self.parceiro_info = dict(parceiro_info) if isinstance(parceiro_info, dict) else {}
        self.api_client = api_client
        self.settings = QSettings("DuSono", "SistemaLogin")
        self._worker = None
        self._key_worker = None

        self._build_ui()
        self.atualizar_dados_parceiro(self.parceiro_info)

    def _base_url(self) -> str:
        if self.api_client is not None and getattr(self.api_client, "base_url", ""):
            return str(self.api_client.base_url).rstrip("/")
        return API_BASE_URL.rstrip("/")

    def _api_key_atual(self) -> str:
        if self.api_client is not None and getattr(self.api_client, "api_key", ""):
            return str(self.api_client.api_key).strip()
        return str(self.settings.value("api_key", "") or "").strip()

    def _token_atual(self) -> str:
        if self.api_client is not None and getattr(self.api_client, "token", ""):
            return str(self.api_client.token).strip()
        return ""

    def _resolver_email(self) -> str:
        email = (
            self.parceiro_info.get("email")
            or self.parceiro_info.get("login")
            or self.username
            or ""
        )
        return str(email).strip()

    def atualizar_dados_parceiro(self, dados: dict | None):
        if isinstance(dados, dict) and dados:
            self.parceiro_info = {**self.parceiro_info, **dados}

        if self.api_client is not None and hasattr(self.api_client, "obter_parceiro"):
            try:
                remoto = self.api_client.obter_parceiro()
                if isinstance(remoto, dict) and remoto:
                    self.parceiro_info = {**self.parceiro_info, **remoto}
            except Exception:
                pass

        email = self._resolver_email()
        loja = self.parceiro_info.get("nome_fantasia") or self.parceiro_info.get("razao_social") or "-"
        cnpj = self.parceiro_info.get("cnpj") or "-"
        responsavel = self.parceiro_info.get("responsavel") or "-"

        self.lbl_email.setText(email or "Não informado")
        self.lbl_loja.setText(str(loja))
        self.lbl_cnpj.setText(str(cnpj))
        self.lbl_responsavel.setText(str(responsavel))
        self.input_api_key.setText(self._api_key_atual())

    def _card(self, titulo: str, subtitulo: str) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setStyleSheet(f"""
            QFrame {{
                background-color: {COLOR_WHITE};
                border: 1px solid #E2E8F0;
                border-radius: 14px;
            }}
        """)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)

        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 15px; font-weight: bold; border: none;")
        lbl_s = QLabel(subtitulo)
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; border: none;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_s)
        return frame, lay

    def _input_estilo(self) -> str:
        return f"""
            QLineEdit {{
                background-color: #F8FAFC;
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit:focus {{
                border-color: {COLOR_PRIMARY};
                background-color: {COLOR_WHITE};
            }}
        """

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 12)
        layout.setSpacing(14)

        card_info, lay_info = self._card(
            "Dados da Conta do Parceiro",
            "Informações carregadas da sessão autenticada e da API.",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)

        self.lbl_email = QLabel("-")
        self.lbl_loja = QLabel("-")
        self.lbl_cnpj = QLabel("-")
        self.lbl_responsavel = QLabel("-")
        for lbl in (self.lbl_email, self.lbl_loja, self.lbl_cnpj, self.lbl_responsavel):
            lbl.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 13px; font-weight: 600; border: none;")

        def rotulo(txt: str) -> QLabel:
            lbl = QLabel(txt)
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; border: none;")
            return lbl

        grid.addWidget(rotulo("E-mail / Login:"), 0, 0)
        grid.addWidget(self.lbl_email, 0, 1)
        grid.addWidget(rotulo("Loja:"), 0, 2)
        grid.addWidget(self.lbl_loja, 0, 3)
        grid.addWidget(rotulo("CNPJ:"), 1, 0)
        grid.addWidget(self.lbl_cnpj, 1, 1)
        grid.addWidget(rotulo("Responsável:"), 1, 2)
        grid.addWidget(self.lbl_responsavel, 1, 3)
        lay_info.addLayout(grid)

        card_key, lay_key = self._card(
            "Chave de Acesso (API Key)",
            "Atualiza ou rotaciona a chave usada no cabeçalho X-API-KEY deste terminal.",
        )
        row_key = QHBoxLayout()
        self.input_api_key = QLineEdit()
        self.input_api_key.setEchoMode(QLineEdit.Password)
        self.input_api_key.setPlaceholderText("Cole a nova API Key...")
        self.input_api_key.setStyleSheet(self._input_estilo())

        btn_eye_key = _criar_botao_olhinho(self.input_api_key, self)

        self.btn_salvar_key = QPushButton("Salvar API Key")
        self.btn_salvar_key.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_salvar_key.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 9px 18px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
            QPushButton:disabled {{ background-color: #94A3B8; }}
        """)
        self.btn_salvar_key.clicked.connect(self._salvar_api_key)

        self.btn_rotacionar_key = QPushButton("Rotacionar API Key")
        self.btn_rotacionar_key.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_rotacionar_key.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1.5px solid {COLOR_PRIMARY};
                border-radius: 8px;
                padding: 9px 16px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: #D1D9FF; }}
            QPushButton:disabled {{ color: #94A3B8; border-color: #CBD5E1; }}
        """)
        self.btn_rotacionar_key.clicked.connect(self._rotacionar_api_key)

        row_key.addWidget(self.input_api_key, 1)
        row_key.addWidget(btn_eye_key)
        row_key.addWidget(self.btn_salvar_key)
        row_key.addWidget(self.btn_rotacionar_key)
        lay_key.addLayout(row_key)

        self.lbl_status_key = QLabel("")
        self.lbl_status_key.setStyleSheet("font-size: 12px; border: none;")
        lay_key.addWidget(self.lbl_status_key)

        card_senha, lay_senha = self._card(
            "Alterar Senha",
            "Informe sua senha atual e defina uma nova senha (mínimo de 6 caracteres).",
        )
        form_grid = QGridLayout()
        form_grid.setHorizontalSpacing(10)
        form_grid.setVerticalSpacing(10)

        self.input_senha_atual = QLineEdit()
        self.input_senha_atual.setEchoMode(QLineEdit.Password)
        self.input_senha_atual.setPlaceholderText("Senha atual")
        self.input_senha_atual.setStyleSheet(self._input_estilo())

        self.input_senha_nova = QLineEdit()
        self.input_senha_nova.setEchoMode(QLineEdit.Password)
        self.input_senha_nova.setPlaceholderText("Nova senha")
        self.input_senha_nova.setStyleSheet(self._input_estilo())

        self.input_senha_conf = QLineEdit()
        self.input_senha_conf.setEchoMode(QLineEdit.Password)
        self.input_senha_conf.setPlaceholderText("Confirmar nova senha")
        self.input_senha_conf.setStyleSheet(self._input_estilo())

        form_grid.addWidget(QLabel("Senha atual"), 0, 0)
        form_grid.addWidget(self.input_senha_atual, 0, 1)
        form_grid.addWidget(_criar_botao_olhinho(self.input_senha_atual, self), 0, 2)

        form_grid.addWidget(QLabel("Nova senha"), 1, 0)
        form_grid.addWidget(self.input_senha_nova, 1, 1)
        form_grid.addWidget(_criar_botao_olhinho(self.input_senha_nova, self), 1, 2)

        form_grid.addWidget(QLabel("Confirmar"), 2, 0)
        form_grid.addWidget(self.input_senha_conf, 2, 1)
        form_grid.addWidget(_criar_botao_olhinho(self.input_senha_conf, self), 2, 2)
        lay_senha.addLayout(form_grid)

        row_btn_senha = QHBoxLayout()
        row_btn_senha.addStretch()
        self.btn_salvar_senha = QPushButton("Trocar Senha")
        self.btn_salvar_senha.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_salvar_senha.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 10px 22px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
            QPushButton:disabled {{ background-color: #94A3B8; }}
        """)
        self.btn_salvar_senha.clicked.connect(self._trocar_senha)
        row_btn_senha.addWidget(self.btn_salvar_senha)
        lay_senha.addLayout(row_btn_senha)

        self.lbl_status_senha = QLabel("")
        self.lbl_status_senha.setStyleSheet("font-size: 12px; border: none;")
        lay_senha.addWidget(self.lbl_status_senha)

        layout.addWidget(card_info)
        layout.addWidget(card_key)
        layout.addWidget(card_senha)
        layout.addStretch()

        scroll.setWidget(container)
        root.addWidget(scroll)

    def _salvar_api_key(self):
        nova_key = self.input_api_key.text().strip()
        if not nova_key:
            QMessageBox.warning(self, "Atenção", "A API Key não pode ficar vazia.")
            return

        self.settings.setValue("api_key", nova_key)

        if self.api_client is not None:
            self.api_client.api_key = nova_key

        janela = self.window()
        if hasattr(janela, "api_key"):
            janela.api_key = nova_key

        self.lbl_status_key.setText("API Key atualizada com sucesso.")
        self.lbl_status_key.setStyleSheet(f"color: {COLOR_SUCCESS}; font-size: 12px; font-weight: 600; border: none;")
        self.api_key_alterada.emit(nova_key)

    def _rotacionar_api_key(self):
        api_key_atual = self._api_key_atual()
        if not api_key_atual:
            QMessageBox.warning(self, "Atenção", "Não há API Key configurada para rotacionar.")
            return

        confirmacao = QMessageBox.question(
            self,
            "Rotacionar API Key",
            "Deseja gerar uma nova API Key? A chave atual deixará de funcionar imediatamente.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirmacao != QMessageBox.Yes:
            return

        url = urljoin(self._base_url() + "/", API_ROTACIONAR_KEY_ENDPOINT.lstrip("/"))
        headers = {"Content-Type": "application/json", "X-API-KEY": api_key_atual}
        token = self._token_atual()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = {"usuario": self._resolver_email()}

        self.btn_salvar_key.setEnabled(False)
        self.btn_rotacionar_key.setEnabled(False)
        self.lbl_status_key.setText("Rotacionando API Key...")
        self.lbl_status_key.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; border: none;")

        self._key_worker = _RotacionarKeyWorker(url, headers, payload)
        self._key_worker.finished.connect(self._on_rotacionar_key_finished)
        self._key_worker.start()

    def _on_rotacionar_key_finished(self, ok: bool, mensagem: str, nova_key: str):
        self.btn_salvar_key.setEnabled(True)
        self.btn_rotacionar_key.setEnabled(True)

        if not ok:
            self.lbl_status_key.setText(mensagem)
            self.lbl_status_key.setStyleSheet(f"color: {COLOR_ERROR}; font-size: 12px; font-weight: 600; border: none;")
            return

        self.settings.setValue("api_key", nova_key)
        if self.api_client is not None:
            self.api_client.api_key = nova_key

        janela = self.window()
        if hasattr(janela, "api_key"):
            janela.api_key = nova_key

        self.input_api_key.setText(nova_key)
        self.lbl_status_key.setText(mensagem or "API Key rotacionada com sucesso.")
        self.lbl_status_key.setStyleSheet(f"color: {COLOR_SUCCESS}; font-size: 12px; font-weight: 600; border: none;")
        self.api_key_alterada.emit(nova_key)

    def _trocar_senha(self):
        email = self._resolver_email()
        atual = self.input_senha_atual.text()
        nova = self.input_senha_nova.text()
        conf = self.input_senha_conf.text()

        if not email:
            QMessageBox.warning(self, "Atenção", "E-mail do parceiro não encontrado na sessão.")
            return
        if not atual or not nova or not conf:
            QMessageBox.warning(self, "Atenção", "Preencha senha atual, nova senha e confirmação.")
            return
        if len(nova) < 6:
            QMessageBox.warning(self, "Atenção", "A nova senha deve ter pelo menos 6 caracteres.")
            return
        if nova != conf:
            QMessageBox.warning(self, "Atenção", "A nova senha e a confirmação não conferem.")
            return

        api_key = self._api_key_atual()
        if not api_key:
            QMessageBox.warning(self, "Atenção", "Configure uma API Key antes de trocar a senha.")
            return

        url = urljoin(self._base_url() + "/", API_TROCAR_SENHA_ENDPOINT.lstrip("/"))
        headers = {"Content-Type": "application/json", "X-API-KEY": api_key}
        token = self._token_atual()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = {
            "usuario": email,
            "senha_atual": atual,
            "nova_senha": nova,
        }

        self.btn_salvar_senha.setEnabled(False)
        self.lbl_status_senha.setText("Salvando nova senha...")
        self.lbl_status_senha.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; border: none;")

        self._worker = _TrocarSenhaWorker(url, headers, payload)
        self._worker.finished.connect(self._on_trocar_senha_finished)
        self._worker.start()

    def _on_trocar_senha_finished(self, ok: bool, mensagem: str):
        self.btn_salvar_senha.setEnabled(True)
        if ok:
            self.input_senha_atual.clear()
            self.input_senha_nova.clear()
            self.input_senha_conf.clear()
            self.lbl_status_senha.setText(mensagem)
            self.lbl_status_senha.setStyleSheet(f"color: {COLOR_SUCCESS}; font-size: 12px; font-weight: 600; border: none;")
            self.senha_alterada.emit()
        else:
            self.lbl_status_senha.setText(mensagem)
            self.lbl_status_senha.setStyleSheet(f"color: {COLOR_ERROR}; font-size: 12px; font-weight: 600; border: none;")
