import importlib.util
import inspect
import os
import sys
import warnings
import webbrowser
from pathlib import Path
import requests
from PySide6.QtCore import (
    Qt, QThread, Signal, QSettings, QPropertyAnimation,
    QEasingCurve, Property, QPointF
)
from PySide6.QtGui import (
    QPixmap, QColor, QCursor, QPainter, QLinearGradient, QBrush
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QWidget, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QMessageBox, QGraphicsDropShadowEffect,
    QFrame, QRadioButton, QButtonGroup
)

# --- CONFIGURAÇÕES DA MARCA, LOGO E API ---
COLOR_PRIMARY = "#1B2380"      # Azul principal da logo Du'sono
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_GLOW = "#5C6BC0"         # Tom de brilho azulado compatível com a logo
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_BG = "#F4F6FA"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"
COLOR_ERROR = "#DC2626"

DEFAULT_API_LOGIN_URL = os.getenv(
    "DUSONO_API_LOGIN_URL",
    "http://127.0.0.1:8000/api/v1/login",
)
RESET_PASSWORD_URL = "https://seu-sistema.com.br/resetar-senha"
SINGLE_INSTANCE_KEY = "dusono_sistema_instancia_unica_v1"
LOGO_PATH = "img/logo_dusono.png"

# Credenciais configuradas para acesso local / fallback
DEFAULT_LOGIN_EMAIL = ""
DEFAULT_LOGIN_PASSWORD = ""

MAIN_WINDOW_CANDIDATES = [
    "telas/principal.pyw",
    "telas/principal.py",
    "principal.pyw",
]

FACTORY_WINDOW_CANDIDATES = [
    "admin/admin.pyw",
    "admin/admin.py",
    "telas/fabrica.pyw",
    "telas/fabrica.py",
    "telas/admin_fabrica.pyw",
    "telas/principal_fabrica.pyw",
]

# Controle de tamanho da logo (mantém proporção e nitidez)
LOGO_MAX_WIDTH = 300
LOGO_MAX_HEIGHT = 96
LOGO_GLOW_ENABLED = True


def normalize_login_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    if not clean:
        return DEFAULT_API_LOGIN_URL
    if clean.endswith("/api/v1/login"):
        return clean
    if clean.endswith("/api/v1"):
        return f"{clean}/login"
    return f"{clean}/api/v1/login"


def _sync_api_env_vars(login_url: str) -> str:
    normalized = normalize_login_url(login_url)
    base_url = normalized.rsplit("/api/v1/login", 1)[0].rstrip("/")
    os.environ["DUSONO_API_LOGIN_URL"] = normalized
    os.environ["DUSONO_API_URL"] = base_url
    os.environ["DUSONO_API_BASE_URL"] = base_url
    return base_url


class DusonoApiClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        token: str = "",
        parceiro: dict | None = None,
        perfil: str = "logista",
        papel: str = "",
    ):
        normalized = normalize_login_url(base_url)
        self.base_url = normalized.rsplit("/api/v1/login", 1)[0].rstrip("/")
        self.api_key = (api_key or "").strip()
        self.token = token
        self.perfil = perfil
        self.papel = papel
        self._parceiro = dict(parceiro) if isinstance(parceiro, dict) else {}

    def _headers(self) -> dict:
        headers = {"X-API-KEY": self.api_key}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def obter_parceiro(self) -> dict:
        if self.perfil == "fabrica":
            return {}
        if not self.base_url or not self.api_key:
            return self._parceiro
        params = {}
        if self._parceiro.get("id") is not None:
            params["parceiro_id"] = self._parceiro["id"]
        try:
            resp = requests.get(
                f"{self.base_url}/api/v1/parceiro",
                headers=self._headers(),
                params=params,
                timeout=5,
            )
            if resp.status_code == 200:
                payload = resp.json()
                dados = (
                    payload.get("parceiro")
                    if isinstance(payload, dict) and isinstance(payload.get("parceiro"), dict)
                    else payload
                )
                if isinstance(dados, dict) and dados:
                    self._parceiro = {**self._parceiro, **dados}
        except Exception:
            pass
        return self._parceiro


def _resolve_candidate_path(candidates: list[str]) -> Path:
    base_dir = Path(__file__).resolve().parent
    search_roots = [base_dir, base_dir.parent, Path.cwd()]
    for rel in candidates:
        for root in search_roots:
            candidate = (root / rel).resolve()
            if candidate.exists() and candidate.is_file():
                return candidate
    return (base_dir / candidates[0]).resolve()


def _load_window_class(candidates: list[str], module_name: str, class_names: tuple[str, ...]):
    path = _resolve_candidate_path(candidates)
    if not path.exists():
        return None, path
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        return None, path
    module = importlib.util.module_from_spec(spec)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            category=RuntimeWarning,
            message=r".*Failed to disconnect.*",
        )
        spec.loader.exec_module(module)
    for cls_name in class_names:
        cls = getattr(module, cls_name, None)
        if cls is not None:
            return cls, path
    return None, path


def _load_main_window_class():
    return _load_window_class(MAIN_WINDOW_CANDIDATES, "dusono_principal_module", ("MainWindow",))


def _load_factory_window_class():
    return _load_window_class(
        FACTORY_WINDOW_CANDIDATES,
        "dusono_fabrica_module",
        ("AdminMainWindow", "AdminWindow", "FabricaWindow", "MainWindow"),
    )


def _build_main_window(
    main_cls,
    username: str,
    token: str,
    api_key: str,
    api_url: str,
    data: dict,
    perfil_solicitado: str = "logista",
):
    perfil = (
        data.get("perfil")
        if isinstance(data, dict) and data.get("perfil")
        else perfil_solicitado
    )
    papel = ""
    if isinstance(data, dict):
        papel = str(
            data.get("papel")
            or (data.get("usuario", {}) if isinstance(data.get("usuario"), dict) else {}).get("papel")
            or ""
        ).strip().lower()

    parceiro = data.get("parceiro") if (isinstance(data, dict) and perfil != "fabrica") else None
    cliente = data.get("cliente", "") if isinstance(data, dict) else ""
    usuario_info = data.get("usuario") if isinstance(data, dict) else None

    normalized_login_url = normalize_login_url(api_url)
    base_url = _sync_api_env_vars(normalized_login_url)

    api_client = DusonoApiClient(
        normalized_login_url,
        api_key=api_key,
        token=token,
        parceiro=parceiro,
        perfil=perfil,
        papel=papel,
    )

    kwargs = {
        "username": username,
        "token": token,
        "api_key": api_key,
        "api_url": normalized_login_url,
        "base_url": base_url,
        "api_base_url": base_url,
        "parceiro": parceiro,
        "parceiro_info": parceiro,
        "cliente": cliente,
        "perfil": perfil,
        "papel": papel,
        "usuario_fabrica": usuario_info,
        "api_client": api_client,
    }
    try:
        params = inspect.signature(main_cls.__init__).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if not has_var_kw:
            kwargs = {k: v for k, v in kwargs.items() if k in params}
    except (TypeError, ValueError):
        pass

    return main_cls(**kwargs)


def _create_eye_button(target_input: QLineEdit, parent=None) -> QPushButton:
    btn = QPushButton("👁", parent)
    btn.setCheckable(True)
    btn.setFixedWidth(40)
    btn.setToolTip("Mostrar / ocultar")
    btn.setCursor(QCursor(Qt.PointingHandCursor))
    btn.setStyleSheet(f"""
        QPushButton {{
            background-color: #F8FAFC;
            border: 1.5px solid {COLOR_BORDER};
            border-radius: 8px;
            font-size: 14px;
            color: {COLOR_TEXT};
            padding: 0;
        }}
        QPushButton:hover {{
            background-color: {COLOR_PRIMARY_LIGHT};
            border-color: {COLOR_PRIMARY};
        }}
        QPushButton:checked {{
            background-color: {COLOR_PRIMARY_LIGHT};
            border-color: {COLOR_PRIMARY};
            color: {COLOR_PRIMARY};
        }}
    """)

    def _toggle(checked: bool):
        target_input.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        btn.setToolTip("Ocultar" if checked else "Mostrar")

    btn.toggled.connect(_toggle)
    return btn


def _encerrar_aplicacao_desktop(local_server: QLocalServer | None = None):
    app = QApplication.instance()
    if app is not None:
        for prop_name in ("active_main_window", "active_login_window"):
            win = app.property(prop_name)
            app.setProperty(prop_name, None)
            if win is not None:
                try:
                    win.blockSignals(True)
                    if hasattr(win, "worker") and win.worker is not None and win.worker.isRunning():
                        win.worker.quit()
                        win.worker.wait(1500)
                    win.close()
                    win.deleteLater()
                except Exception:
                    pass
    if local_server is not None:
        try:
            local_server.close()
        except Exception:
            pass
    try:
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    except Exception:
        pass
    if app is not None:
        app.quit()


# --- EFEITO DE BRILHO VARREDURA (SHIMMER) NA LOGO ---
class ShimmerLogoLabel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap()
        self._shimmer_pos = -0.65
        self._shimmer_enabled = True

        self._anim = QPropertyAnimation(self, b"shimmerPos", self)
        self._anim.setDuration(2600)
        self._anim.setStartValue(-0.65)
        self._anim.setEndValue(1.65)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)
        self._anim.setLoopCount(-1)

    def set_pixmap(self, pixmap: QPixmap, width: int, height: int):
        self._pixmap = pixmap
        self.setFixedSize(width, height)
        self.update()

    def start_shimmer(self):
        self._shimmer_enabled = True
        if not self._pixmap.isNull() and self._anim.state() != QPropertyAnimation.Running:
            self._anim.start()

    def stop_shimmer(self):
        self._shimmer_enabled = False
        self._anim.stop()
        self.update()

    def get_shimmer_pos(self) -> float:
        return self._shimmer_pos

    def set_shimmer_pos(self, value: float):
        self._shimmer_pos = value
        self.update()

    shimmerPos = Property(float, get_shimmer_pos, set_shimmer_pos)

    def paintEvent(self, event):
        if self._pixmap.isNull():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        dpr = self._pixmap.devicePixelRatioF() or 1.0
        draw_w = self._pixmap.width() / dpr
        draw_h = self._pixmap.height() / dpr
        x = (self.width() - draw_w) / 2.0
        y = (self.height() - draw_h) / 2.0

        painter.drawPixmap(QPointF(x, y), self._pixmap)

        if not self._shimmer_enabled:
            painter.end()
            return

        mask_pixmap = QPixmap(self.size() * dpr)
        mask_pixmap.setDevicePixelRatio(dpr)
        mask_pixmap.fill(Qt.transparent)

        mask_painter = QPainter(mask_pixmap)
        mask_painter.setRenderHint(QPainter.Antialiasing)
        mask_painter.setRenderHint(QPainter.SmoothPixmapTransform)
        mask_painter.drawPixmap(QPointF(x, y), self._pixmap)

        mask_painter.setCompositionMode(QPainter.CompositionMode_SourceIn)

        band_width = max(60.0, draw_w * 0.35)
        center_x = x + (draw_w * self._shimmer_pos)

        grad = QLinearGradient(
            QPointF(center_x - band_width, y),
            QPointF(center_x + band_width, y + draw_h)
        )
        glow_color = QColor(COLOR_GLOW)
        glow_color.setAlphaF(0.0)
        grad.setColorAt(0.0, glow_color)

        highlight = QColor("#FFFFFF")
        highlight.setAlphaF(0.55)
        grad.setColorAt(0.5, highlight)

        grad.setColorAt(1.0, glow_color)

        mask_painter.fillRect(self.rect(), QBrush(grad))
        mask_painter.end()

        painter.setCompositionMode(QPainter.CompositionMode_Plus)
        painter.drawPixmap(0, 0, mask_pixmap)
        painter.end()


# --- THREAD PARA REQUISIÇÃO À API (EVITA TRAVAR A TELA) ---
class LoginWorker(QThread):
    finished = Signal(bool, str, dict)

    def __init__(self, username, password, api_key, api_url=DEFAULT_API_LOGIN_URL, perfil="logista"):
        super().__init__()
        self.username = (username or "").strip()
        self.password = password or ""
        self.api_key = (api_key or "").strip()
        self.api_url = normalize_login_url(api_url)
        self.perfil = "fabrica" if (perfil or "").strip().lower() == "fabrica" else "logista"

    def run(self):
        if not self.api_key:
            self.finished.emit(False, "API Key não informada.", {})
            return

        try:
            payload = {
                "usuario": self.username,
                "senha": self.password,
                "api_key": self.api_key,
                "perfil": self.perfil,
            }
            headers = {
                "Content-Type": "application/json",
                "X-API-KEY": self.api_key,
            }

            if "sua-api.com.br" not in self.api_url:
                response = requests.post(self.api_url, json=payload, headers=headers, timeout=10)
                if response.status_code == 200:
                    try:
                        body = response.json()
                    except ValueError:
                        body = {}
                    if isinstance(body, dict) and not body.get("perfil"):
                        body["perfil"] = self.perfil
                    self.finished.emit(True, body.get("message", "Login realizado com sucesso!"), body)
                    return
                try:
                    data_err = response.json()
                    msg = data_err.get("message") or data_err.get("detail") or "Credenciais inválidas."
                except ValueError:
                    msg = response.text.strip() or "Credenciais inválidas."
                self.finished.emit(False, f"[{response.status_code}] {msg}", {})
                return

            if (
                DEFAULT_LOGIN_EMAIL
                and self.username.lower() == DEFAULT_LOGIN_EMAIL.lower()
                and self.password == DEFAULT_LOGIN_PASSWORD
            ):
                self.finished.emit(
                    True,
                    "Login autorizado!",
                    {"token": "local_session_token", "perfil": self.perfil},
                )
            else:
                self.finished.emit(False, "Usuário ou senha inválidos.", {})

        except requests.exceptions.RequestException as e:
            self.finished.emit(False, f"Erro de conexão com a API:\n{str(e)}", {})


# --- FORMULÁRIO EM SUSPENSÃO (MODAL) PARA INFORMAR KEY E URL ---
class ApiKeyDialog(QDialog):
    def __init__(self, current_key="", current_url=DEFAULT_API_LOGIN_URL, perfil="logista", parent=None):
        super().__init__(parent)
        self.perfil = "fabrica" if (perfil or "").strip().lower() == "fabrica" else "logista"
        self.setWindowTitle(
            "Configurar API / Key — Fábrica" if self.perfil == "fabrica" else "Configurar API / Key"
        )
        self.setFixedSize(460, 305)
        self.setWindowFlags(
            Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
        )
        self.setModal(True)
        self.api_key = (current_key or "").strip()
        self.api_url = normalize_login_url(current_url)
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_WHITE};
                font-family: 'Segoe UI', Arial, sans-serif;
            }}
            QLabel#title {{
                color: {COLOR_PRIMARY};
                font-size: 16px;
                font-weight: bold;
            }}
            QLabel#desc {{
                color: {COLOR_TEXT_MUTED};
                font-size: 12px;
            }}
            QLabel#fieldLabel {{
                color: {COLOR_TEXT};
                font-size: 12px;
                font-weight: bold;
            }}
            QLineEdit {{
                background-color: #F8FAFC;
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 10px 12px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit:focus {{
                border: 1.5px solid {COLOR_PRIMARY};
                background-color: {COLOR_WHITE};
            }}
            QPushButton#btnSave {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 10px 20px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton#btnSave:hover {{
                background-color: {COLOR_PRIMARY_HOVER};
            }}
            QPushButton#btnCancel {{
                background-color: transparent;
                color: {COLOR_TEXT_MUTED};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 10px 16px;
                font-size: 13px;
            }}
            QPushButton#btnCancel:hover {{
                background-color: #F1F5F9;
                color: {COLOR_TEXT};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)

        lbl_title = QLabel("Conexão com a API (URL e Key)")
        lbl_title.setObjectName("title")

        desc_txt = (
            "Informe a URL base (ou /api/v1/login) e a chave de fábrica para este terminal."
            if self.perfil == "fabrica"
            else "Informe a URL da API (local ou Render) e a chave fornecida para este terminal."
        )
        lbl_desc = QLabel(desc_txt)
        lbl_desc.setObjectName("desc")
        lbl_desc.setWordWrap(True)

        lbl_url = QLabel("URL da API")
        lbl_url.setObjectName("fieldLabel")
        self.input_url = QLineEdit()
        self.input_url.setPlaceholderText("Ex: https://dupedidos.onrender.com ou http://127.0.0.1:8000")
        self.input_url.setText(self.api_url)

        lbl_key = QLabel("Chave de Acesso (API Key)")
        lbl_key.setObjectName("fieldLabel")
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.input_key = QLineEdit()
        self.input_key.setPlaceholderText(
            "Ex: ds_fab_..." if self.perfil == "fabrica" else "Ex: ds_live_98a7s9d87a9sd87a..."
        )
        self.input_key.setEchoMode(QLineEdit.Password)
        self.input_key.setText(self.api_key)
        self.btn_eye_key = _create_eye_button(self.input_key, self)
        key_row.addWidget(self.input_key)
        key_row.addWidget(self.btn_eye_key)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setObjectName("btnCancel")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("Salvar")
        btn_save.setObjectName("btnSave")
        btn_save.setCursor(QCursor(Qt.PointingHandCursor))
        btn_save.clicked.connect(self._save_config)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)

        layout.addWidget(lbl_title)
        layout.addWidget(lbl_desc)
        layout.addWidget(lbl_url)
        layout.addWidget(self.input_url)
        layout.addWidget(lbl_key)
        layout.addLayout(key_row)
        layout.addStretch()
        layout.addLayout(btn_layout)

    def _save_config(self):
        key = self.input_key.text().strip()
        raw_url = self.input_url.text().strip()
        if not raw_url:
            QMessageBox.warning(self, "Atenção", "A URL da API não pode ficar vazia.")
            return
        if not raw_url.startswith(("http://", "https://")):
            raw_url = f"https://{raw_url}"
        if not key:
            QMessageBox.warning(self, "Atenção", "A API Key não pode ficar vazia.")
            return
        self.api_url = normalize_login_url(raw_url)
        self.api_key = key
        self.accept()


# --- TELA PRINCIPAL DE LOGIN ---
class LoginWindow(QWidget):
    def __init__(self, initial_email: str = DEFAULT_LOGIN_EMAIL, initial_profile: str = "logista"):
        super().__init__()
        self.settings = QSettings("DuSono", "SistemaLogin")
        self.initial_email = initial_email
        norm_profile = (initial_profile or "logista").strip().lower()
        self.initial_profile = "fabrica" if norm_profile in ("fabrica", "fábrica") else "logista"
        self.api_key = ""
        self.api_url = DEFAULT_API_LOGIN_URL
        self.worker = None
        self.main_window = None
        self._login_succeeded = False
        self._logo_source = QPixmap()

        self.setWindowTitle("Du'sono - Acesso ao Sistema de Pedidos")
        self.setFixedSize(500, 640)

        self.setWindowFlags(
            Qt.Window | Qt.CustomizeWindowHint | Qt.WindowTitleHint |
            Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint
        )

        self._build_ui()
        self._load_config_for_profile()
        self._update_key_status()

    def _settings_key_name(self) -> str:
        return "api_key_fabrica" if self._current_profile() == "fabrica" else "api_key_logista"

    def _settings_url_name(self) -> str:
        return "api_url_fabrica" if self._current_profile() == "fabrica" else "api_url_logista"

    def _load_config_for_profile(self):
        key_name = self._settings_key_name()
        key_val = str(self.settings.value(key_name, "") or "").strip()
        if not key_val and self._current_profile() == "logista":
            key_val = str(self.settings.value("api_key", "") or "").strip()
        self.api_key = key_val

        url_name = self._settings_url_name()
        url_val = str(self.settings.value(url_name, "") or "").strip()
        if not url_val:
            url_val = str(self.settings.value("api_url", "") or "").strip()
        self.api_url = normalize_login_url(url_val or DEFAULT_API_LOGIN_URL)
        _sync_api_env_vars(self.api_url)

    def _save_config_for_profile(self, key: str, url: str):
        clean_key = (key or "").strip()
        clean_url = normalize_login_url(url)
        self.api_key = clean_key
        self.api_url = clean_url
        self.settings.setValue(self._settings_key_name(), clean_key)
        self.settings.setValue(self._settings_url_name(), clean_url)
        self.settings.setValue("api_url", clean_url)
        if self._current_profile() == "logista":
            self.settings.setValue("api_key", clean_key)
        _sync_api_env_vars(clean_url)

    def _resolve_logo_path(self) -> Path:
        path = Path(LOGO_PATH)
        if path.is_absolute():
            return path
        return Path(__file__).resolve().parent / path

    def set_logo_size(self, max_width: int, max_height: int):
        if self._logo_source.isNull():
            return
        dpr = self.devicePixelRatioF() or 1.0
        target_w = int(max_width * dpr)
        target_h = int(max_height * dpr)
        scaled = self._logo_source.scaled(
            target_w,
            target_h,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        self.lbl_logo.set_pixmap(scaled, max_width, max_height)

    def _build_ui(self):
        self.setStyleSheet(f"""
            QWidget#mainWindow {{
                background-color: {COLOR_BG};
                font-family: 'Segoe UI', Arial, sans-serif;
            }}
            QFrame#card {{
                background-color: {COLOR_WHITE};
                border-radius: 16px;
                border: 1px solid #E2E8F0;
            }}
            QLabel#subtitle {{
                color: {COLOR_TEXT_MUTED};
                font-size: 13px;
                font-weight: 500;
            }}
            QLabel#fieldLabel {{
                color: {COLOR_TEXT};
                font-size: 12px;
                font-weight: bold;
            }}
            QFrame#profileBox {{
                background-color: #F8FAFC;
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
            QRadioButton#radioProfile {{
                color: {COLOR_TEXT};
                font-size: 13px;
                font-weight: 600;
                spacing: 6px;
            }}
            QRadioButton#radioProfile::indicator {{
                width: 15px;
                height: 15px;
                border-radius: 8px;
                border: 1.5px solid {COLOR_BORDER};
                background-color: {COLOR_WHITE};
            }}
            QRadioButton#radioProfile::indicator:checked {{
                border: 4px solid {COLOR_PRIMARY};
                background-color: {COLOR_WHITE};
            }}
            QLineEdit {{
                background-color: #F8FAFC;
                border: 1.5px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 11px 14px;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QLineEdit:focus {{
                border: 1.5px solid {COLOR_PRIMARY};
                background-color: {COLOR_WHITE};
            }}
            QPushButton#btnLogin {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 12px;
                font-size: 14px;
                font-weight: bold;
                letter-spacing: 0.5px;
            }}
            QPushButton#btnLogin:hover {{
                background-color: {COLOR_PRIMARY_HOVER};
            }}
            QPushButton#btnLogin:disabled {{
                background-color: #94A3B8;
            }}
            QPushButton#btnKey {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #C5CAE9;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton#btnKey:hover {{
                background-color: #D1D9FF;
            }}
            QLabel#linkReset {{
                color: {COLOR_PRIMARY};
                font-size: 12px;
                font-weight: 600;
            }}
            QLabel#linkReset:hover {{
                text-decoration: underline;
            }}
            QLabel#statusLabel {{
                font-size: 12px;
                font-weight: 600;
            }}
        """)
        self.setObjectName("mainWindow")

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(28, 28, 28, 28)

        card = QFrame()
        card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(25)
        shadow.setXOffset(0)
        shadow.setYOffset(8)
        shadow.setColor(QColor(27, 35, 128, 30))
        card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(32, 32, 32, 28)
        card_layout.setSpacing(14)

        logo_container = QHBoxLayout()
        logo_container.addStretch()
        self.lbl_logo = ShimmerLogoLabel()

        logo_file = self._resolve_logo_path()
        self._logo_source = QPixmap(str(logo_file))
        if not self._logo_source.isNull():
            self.set_logo_size(LOGO_MAX_WIDTH, LOGO_MAX_HEIGHT)
            if LOGO_GLOW_ENABLED:
                self.lbl_logo.start_shimmer()
        else:
            fallback = QLabel("DU'SONO")
            fallback.setAlignment(Qt.AlignCenter)
            fallback.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 28px; font-weight: bold;")
            logo_container.addWidget(fallback)
            self.lbl_logo.hide()

        logo_container.addWidget(self.lbl_logo)
        logo_container.addStretch()

        lbl_subtitle = QLabel("\n\nFaça login para acessar o sistema")
        lbl_subtitle.setObjectName("subtitle")
        lbl_subtitle.setAlignment(Qt.AlignCenter)

        profile_box = QFrame()
        profile_box.setObjectName("profileBox")
        profile_layout = QHBoxLayout(profile_box)
        profile_layout.setContentsMargins(14, 8, 14, 8)
        profile_layout.setSpacing(24)

        self.radio_logista = QRadioButton("Lojista")
        self.radio_logista.setObjectName("radioProfile")
        self.radio_logista.setCursor(QCursor(Qt.PointingHandCursor))

        self.radio_fabrica = QRadioButton("Fábrica")
        self.radio_fabrica.setObjectName("radioProfile")
        self.radio_fabrica.setCursor(QCursor(Qt.PointingHandCursor))

        self.profile_group = QButtonGroup(self)
        self.profile_group.addButton(self.radio_logista)
        self.profile_group.addButton(self.radio_fabrica)

        if self.initial_profile == "fabrica":
            self.radio_fabrica.setChecked(True)
        else:
            self.radio_logista.setChecked(True)

        self.radio_logista.toggled.connect(self._on_profile_changed)
        self.radio_fabrica.toggled.connect(self._on_profile_changed)

        profile_layout.addStretch()
        profile_layout.addWidget(self.radio_logista)
        profile_layout.addWidget(self.radio_fabrica)
        profile_layout.addStretch()

        key_row = QHBoxLayout()
        self.lbl_key_status = QLabel()
        self.lbl_key_status.setObjectName("statusLabel")

        self.btn_key = QPushButton("🔑 Informar Key / URL")
        self.btn_key.setObjectName("btnKey")
        self.btn_key.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_key.clicked.connect(self.open_key_dialog)

        key_row.addWidget(self.lbl_key_status)
        key_row.addStretch()
        key_row.addWidget(self.btn_key)

        self.lbl_user = QLabel("Usuário / E-mail")
        self.lbl_user.setObjectName("fieldLabel")
        self.input_user = QLineEdit()
        self.input_user.setPlaceholderText("Digite seu usuário ou e-mail")
        if self.initial_email:
            self.input_user.setText(self.initial_email)

        lbl_pass = QLabel("Senha")
        lbl_pass.setObjectName("fieldLabel")
        pass_row = QHBoxLayout()
        pass_row.setSpacing(6)
        self.input_pass = QLineEdit()
        self.input_pass.setPlaceholderText("Digite sua senha")
        self.input_pass.setEchoMode(QLineEdit.Password)
        self.input_pass.returnPressed.connect(self.handle_login)
        self.btn_eye_pass = _create_eye_button(self.input_pass, self)
        pass_row.addWidget(self.input_pass)
        pass_row.addWidget(self.btn_eye_pass)

        reset_layout = QHBoxLayout()
        reset_layout.addStretch()
        self.lbl_reset = QLabel(
            f'<a href="{RESET_PASSWORD_URL}" style="color:{COLOR_PRIMARY}; text-decoration:none;">'
            f'Esqueceu ou deseja resetar a senha?</a>'
        )
        self.lbl_reset.setObjectName("linkReset")
        self.lbl_reset.setCursor(QCursor(Qt.PointingHandCursor))
        self.lbl_reset.setOpenExternalLinks(False)
        self.lbl_reset.linkActivated.connect(self.handle_reset_password)
        reset_layout.addWidget(self.lbl_reset)

        self.btn_login = QPushButton("ENTRAR")
        self.btn_login.setObjectName("btnLogin")
        self.btn_login.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_login.clicked.connect(self.handle_login)

        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setAlignment(Qt.AlignCenter)
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setStyleSheet(f"color: {COLOR_ERROR}; font-size: 12px;")

        card_layout.addLayout(logo_container)
        card_layout.addWidget(lbl_subtitle)
        card_layout.addWidget(profile_box)
        card_layout.addSpacing(4)
        card_layout.addLayout(key_row)
        card_layout.addSpacing(6)
        card_layout.addWidget(self.lbl_user)
        card_layout.addWidget(self.input_user)
        card_layout.addWidget(lbl_pass)
        card_layout.addLayout(pass_row)
        card_layout.addLayout(reset_layout)
        card_layout.addSpacing(8)
        card_layout.addWidget(self.btn_login)
        card_layout.addWidget(self.lbl_feedback)
        card_layout.addStretch()

        outer_layout.addWidget(card)
        self._apply_profile_labels()

    def _current_profile(self) -> str:
        return "fabrica" if self.radio_fabrica.isChecked() else "logista"

    def _apply_profile_labels(self):
        if self._current_profile() == "fabrica":
            self.lbl_user.setText("Usuário da Fábrica (conferente / gerente)")
            self.input_user.setPlaceholderText("Digite seu usuário interno da fábrica")
        else:
            self.lbl_user.setText("Usuário / E-mail")
            self.input_user.setPlaceholderText("Digite seu usuário ou e-mail")

    def _on_profile_changed(self):
        self.lbl_feedback.setText("")
        self._apply_profile_labels()
        self._load_config_for_profile()
        self._update_key_status()

    def _update_key_status(self):
        perfil_txt = "Fábrica" if self._current_profile() == "fabrica" else "Logista"
        host = self.api_url.replace("https://", "").replace("http://", "").split("/")[0]
        if self.api_key:
            self.lbl_key_status.setText(f"● {perfil_txt} OK · {host}")
            self.lbl_key_status.setStyleSheet("color: #16A34A; font-size: 12px; font-weight: bold;")
            self.btn_key.setText("Alterar Key / URL")
        else:
            self.lbl_key_status.setText(f"● Key pendente · {host}")
            self.lbl_key_status.setStyleSheet(f"color: {COLOR_ERROR}; font-size: 12px; font-weight: bold;")
            self.btn_key.setText("🔑 Informar Key / URL")

    def open_key_dialog(self):
        perfil = self._current_profile()
        dialog = ApiKeyDialog(
            current_key=self.api_key,
            current_url=self.api_url,
            perfil=perfil,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self._save_config_for_profile(dialog.api_key, dialog.api_url)
            self._update_key_status()
            self.lbl_feedback.setText("")

    def handle_reset_password(self):
        reply = QMessageBox.question(
            self,
            "Resetar Senha",
            "Deseja abrir a página de recuperação de senha no navegador?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            webbrowser.open(RESET_PASSWORD_URL)

    def handle_login(self):
        perfil = self._current_profile()
        if not self.api_key:
            self.open_key_dialog()
            if not self.api_key:
                return

        username = self.input_user.text().strip()
        password = self.input_pass.text().strip()

        if not username or not password:
            self.lbl_feedback.setText("Por favor, preencha usuário e senha.")
            return

        _sync_api_env_vars(self.api_url)
        self.lbl_feedback.setText("")
        self.btn_login.setEnabled(False)
        self.btn_login.setText("AUTENTICANDO...")

        if self.worker is not None and self.worker.isRunning():
            self.worker.quit()
            self.worker.wait(1500)

        self.worker = LoginWorker(
            username,
            password,
            self.api_key,
            api_url=self.api_url,
            perfil=perfil,
        )
        self.worker.finished.connect(self.on_login_finished)
        self.worker.start()

    def on_login_finished(self, success, message, data):
        self.btn_login.setEnabled(True)
        self.btn_login.setText("ENTRAR")

        if not success:
            self.lbl_feedback.setText(message)
            return

        perfil_solicitado = self._current_profile()
        payload = data if isinstance(data, dict) else {}
        perfil_retornado = (payload.get("perfil") or perfil_solicitado).strip().lower()

        if perfil_retornado == "fabrica":
            target_cls, target_path = _load_factory_window_class()
            if target_cls is None:
                target_cls, target_path = _load_main_window_class()
        else:
            target_cls, target_path = _load_main_window_class()

        if target_cls is None:
            QMessageBox.warning(
                self,
                "Tela principal não encontrada",
                f"Não foi possível carregar a janela em '{target_path}'."
            )
            return

        username = self.input_user.text().strip()
        token = payload.get("token", "")

        try:
            main_window = _build_main_window(
                main_cls=target_cls,
                username=username,
                token=token,
                api_key=self.api_key,
                api_url=self.api_url,
                data=payload,
                perfil_solicitado=perfil_retornado,
            )
        except Exception as exc:
            self.lbl_feedback.setText(f"Erro ao abrir painel:\n{exc}")
            return

        main_window.setAttribute(Qt.WA_DeleteOnClose, True)
        if hasattr(main_window, "logout_requested"):
            main_window.logout_requested.connect(
                lambda email=username, mw=main_window: self._on_logout(email, mw)
            )
        main_window.destroyed.connect(self._on_main_window_closed)

        app = QApplication.instance()
        if app is not None:
            old_main = app.property("active_main_window")
            if old_main is not None and old_main is not main_window:
                try:
                    old_main.destroyed.disconnect(self._on_main_window_closed)
                except Exception:
                    pass
                old_main.close()
            app.setProperty("active_main_window", main_window)
            app.setProperty("active_login_window", None)

        self.main_window = main_window
        self._login_succeeded = True
        self.input_pass.clear()
        main_window.show()
        self.close()

    def _on_logout(self, email: str, main_window=None):
        app = QApplication.instance()
        target = main_window or self.main_window
        self.main_window = None

        login_window = LoginWindow(initial_email=email, initial_profile=self._current_profile())
        login_window.setAttribute(Qt.WA_DeleteOnClose, True)

        if app is not None:
            app.setProperty("active_login_window", login_window)
            app.setProperty("active_main_window", None)

        login_window.show()
        login_window.raise_()
        login_window.activateWindow()

        if target is not None:
            try:
                target.destroyed.disconnect(self._on_main_window_closed)
            except Exception:
                pass
            target.close()
            target.deleteLater()

    def _on_main_window_closed(self):
        app = QApplication.instance()
        if app is None:
            return
        if app.property("active_login_window") is None and app.property("active_main_window") is None:
            app.quit()

    def closeEvent(self, event):
        self.lbl_logo.stop_shimmer()
        if self.worker is not None and self.worker.isRunning():
            self.worker.quit()
            self.worker.wait(1500)
        app = QApplication.instance()
        if not self._login_succeeded and app is not None and app.property("active_main_window") is None:
            app.setProperty("active_login_window", None)
            app.quit()
        super().closeEvent(event)


# --- FUNÇÃO PARA EVITAR DUPLA ABERTURA DO SISTEMA ---
def is_already_running(server_name: str) -> tuple[bool, QLocalServer | None]:
    socket = QLocalSocket()
    socket.connectToServer(server_name)
    if socket.waitForConnected(300):
        socket.disconnectFromServer()
        return True, None

    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)
    return False, server


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    force_start = "--force" in sys.argv
    local_server = None
    if not force_start:
        already_running, local_server = is_already_running(SINGLE_INSTANCE_KEY)
        if already_running:
            QMessageBox.warning(
                None,
                "Sistema já aberto",
                "O sistema Du'sono já está em execução neste computador."
            )
            sys.exit(0)

    def _cleanup_server():
        _encerrar_aplicacao_desktop(local_server)

    app.aboutToQuit.connect(_cleanup_server)

    window = LoginWindow()
    window.setAttribute(Qt.WA_DeleteOnClose, True)
    app.setProperty("active_login_window", window)
    window.show()
    rc = app.exec()

    _cleanup_server()
    sys.exit(rc)
