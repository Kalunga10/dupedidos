import importlib.util
import json
import math
import os
import random
import sys
import time
from pathlib import Path
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal, QTimer, QDateTime, QDate, QLocale, QPointF, QRectF
from PySide6.QtGui import QPixmap, QAction, QPainter, QFont, QColor, QPen, QPainterPath, QCursor, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QFrame, QStackedWidget, QMessageBox, QPushButton, QScrollArea,
    QDialog, QDateEdit, QDoubleSpinBox, QSpinBox, QLineEdit, QComboBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QFormLayout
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

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
API_BASE_URL = (
    os.getenv("DUSONO_API_URL")
    or os.getenv("DUSONO_API_BASE_URL")
    or DEFAULT_API_BASE_URL
).strip()
API_PARCEIRO_ENDPOINT = os.getenv("DUSONO_API_PARCEIRO_ENDPOINT", "/api/v1/parceiro")
API_VENDAS_ENDPOINT = os.getenv("DUSONO_API_VENDAS_ENDPOINT", "/api/v1/vendas-diarias")

LOGO_CANDIDATES = [
    "../img/logo_dusono.png",
    "../img/logo_dusono",
    "img/logo_dusono.png",
]
CENTER_IMAGE_CANDIDATES = [
    "../img/logo_pedidos.jpeg",
    "../img/logo_pedidos.jpg",
    "../img/logo_pedidos",
    "img/logo_pedidos.jpeg",
]

MODULE_SPECS = {
    "produtos": (["produtos.pyw", "produtos.py"], "produtos_module", ("ProdutosPage",)),
    "criar_pedido": (["novo_pedido.pyw", "novo_pedido.py"], "novo_pedido_module", ("CriarPedidoPage", "NovoPedidoPage", "NovoPedidoWidget")),
    "acompanhar_pedidos": (["acompanhar_pedidos.pyw", "acompanhar_pedidos.py"], "acompanhar_pedidos_module", ("AcompanharPedidosPage",)),
    "inventario": (["inventario.pyw", "inventario.py"], "inventario_module", ("InventarioPage",)),
    "editar_perfil": (["perfil.pyw", "perfil.py"], "perfil_module", ("PerfilPage",)),
}

PARCEIRO_PADRAO = {
    "id": None,
    "razao_social": "Du'sono Colchões e Estofados",
    "nome_fantasia": "Du'sono Colchões e Estofados",
    "nome": "Du'sono Colchões e Estofados",
    "cnpj": "00.000.000/0001-00",
    "endereco": "Av. Principal, 123 — Centro",
    "telefone": "(62) 0000-0000",
    "whatsapp": "",
    "cidade": "Palmeiras de Goiás",
    "estado": "GO",
    "cep": "",
    "responsavel": "Responsável não informado",
    "email": "",
    "limite_credito": 0.00,
    "credito_usado": 0.00,
}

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


def _normalizar_base_url(url: str | None) -> str:
    texto = (url or "").strip()
    if not texto:
        texto = (
            os.getenv("DUSONO_API_URL")
            or os.getenv("DUSONO_API_BASE_URL")
            or API_BASE_URL
            or DEFAULT_API_BASE_URL
        ).strip()
    texto = texto.rstrip("/")
    for sufixo in ("/api/v1/login", "/api/v1"):
        if texto.endswith(sufixo):
            texto = texto[: -len(sufixo)].rstrip("/")
            break
    return texto or DEFAULT_API_BASE_URL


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


def _normalizar_parceiro(dados: dict | None) -> dict:
    base = {**PARCEIRO_PADRAO}
    if not isinstance(dados, dict) or not dados:
        return base

    merged = {**base, **dados}
    nome_exibicao = (
        dados.get("nome_fantasia")
        or dados.get("nome")
        or dados.get("razao_social")
        or base["nome"]
    )
    merged["nome"] = str(nome_exibicao).strip() or base["nome"]
    merged["razao_social"] = str(dados.get("razao_social") or merged["nome"]).strip()
    merged["nome_fantasia"] = str(dados.get("nome_fantasia") or merged["nome"]).strip()
    usado_raw = (
        dados.get("credito_usado")
        if "credito_usado" in dados
        else dados.get("limite_usado", dados.get("saldo_utilizado", 0.0))
    )
    merged["limite_credito"] = _to_float(dados.get("limite_credito"), 0.0)
    merged["credito_usado"] = _to_float(usado_raw, 0.0)
    return merged


def formatar_moeda_brl(valor: float) -> str:
    return f"R$ {_to_float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def saudacao_por_hora(hora: int) -> str:
    if 0 <= hora < 6:
        return "Boa madrugada"
    if 6 <= hora < 12:
        return "Bom dia"
    if 12 <= hora < 18:
        return "Boa tarde"
    return "Boa noite"


def formatar_data_pt(dt: QDateTime) -> str:
    locale = QLocale(QLocale.Portuguese, QLocale.Brazil)
    dia_semana = locale.dayName(dt.date().dayOfWeek(), QLocale.LongFormat).lower()
    dia = dt.date().day()
    mes = locale.monthName(dt.date().month(), QLocale.LongFormat).lower()
    ano = dt.date().year()
    return f"{dia_semana}, {dia} de {mes} de {ano}"


def resolve_first_existing(candidates: list[str]) -> Path:
    base_dir = Path(__file__).resolve().parent
    search_roots = [base_dir, base_dir.parent, Path.cwd()]

    for rel in candidates:
        p = Path(rel)
        if p.is_absolute() and p.exists():
            return p
        for root in search_roots:
            candidate = (root / p).resolve()
            if candidate.exists():
                return candidate
    return (base_dir / candidates[0]).resolve()


def _limpar_cache_vendas_legado() -> None:
    base_dir = Path(__file__).resolve().parent
    caminho = base_dir.parent / "dados" / "vendas_diarias.json"
    try:
        if caminho.exists():
            caminho.unlink()
    except Exception:
        pass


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
    if parceiro_id is None and isinstance(item.get("parceiro"), dict):
        parceiro_id = item["parceiro"].get("id")
    elif parceiro_id is None and isinstance(item.get("parceiro"), int):
        parceiro_id = item.get("parceiro")

    return {
        "id": item.get("id"),
        "parceiro_id": parceiro_id,
        "loja": str(item.get("loja") or ""),
        "data": data_iso,
        "data_formatada": data_fmt,
        "mes": mes,
        "ano": ano,
        "valor": round(_to_float(item.get("valor"), 0.0), 2),
        "quantidade": int(item.get("quantidade") or 0),
        "observacao": str(item.get("observacao") or "").strip(),
    }


_CLASS_CACHE: dict[str, type | None] = {}


def _load_module_widget(candidates: list[str], module_name: str, class_names: tuple[str, ...]):
    file_path = resolve_first_existing(candidates)
    cache_key = f"{file_path}:{','.join(class_names)}"
    if cache_key in _CLASS_CACHE:
        return _CLASS_CACHE[cache_key]

    if not file_path.exists():
        _CLASS_CACHE[cache_key] = None
        return None

    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        _CLASS_CACHE[cache_key] = None
        return None

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    for attr_name in class_names:
        cls = getattr(module, attr_name, None)
        if isinstance(cls, type) and issubclass(cls, QWidget):
            _CLASS_CACHE[cache_key] = cls
            return cls

    _CLASS_CACHE[cache_key] = None
    return None


class ZParticle:
    def __init__(self, glyph: str, x: float, y: float, speed: float, size: int,
                 phase: float, amp: float, rotation: float, life: float, max_life: float):
        self.glyph = glyph
        self.x = x
        self.y = y
        self.speed = speed
        self.size = size
        self.phase = phase
        self.amp = amp
        self.rotation = rotation
        self.life = life
        self.max_life = max_life


class ZZLoadingWidget(QWidget):
    """Indicador de carregamento compacto no estilo 'ZZzzzZZZZ'."""

    def __init__(self, texto: str = "Carregando", parent=None):
        super().__init__(parent)
        self._texto = texto
        self._time = 0.0
        self._active = False
        self._rng = random.Random(108)
        self._particles: list[ZParticle] = []
        self._spawn_acc = 0.0

        self.setFixedHeight(32)
        self.setMinimumWidth(215)
        self.setVisible(False)

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._step)

        for i in range(6):
            self._particles.append(self._make_particle(progress=i / 6.0))

    def _make_particle(self, progress: float = 0.0) -> ZParticle:
        glyph = self._rng.choice(["ZZ", "z", "zzz", "Z", "ZZZZ"])
        size = 13 if glyph == "ZZZZ" else (11 if glyph in ("ZZ", "zzz") else 9)
        max_life = self._rng.uniform(1.1, 1.8)
        life = progress * max_life
        base_x = self._rng.uniform(118.0, 200.0)
        y = 26.0 - life * 13.0
        return ZParticle(
            glyph=glyph,
            x=base_x,
            y=y,
            speed=self._rng.uniform(11.0, 17.0),
            size=size,
            phase=self._rng.uniform(0.0, math.tau),
            amp=self._rng.uniform(2.5, 6.0),
            rotation=self._rng.uniform(-14.0, 12.0),
            life=life,
            max_life=max_life,
        )

    def iniciar(self, texto: str = "Carregando"):
        self._texto = texto
        self._active = True
        self.setVisible(True)
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def parar(self):
        self._active = False
        if self._timer.isActive():
            self._timer.stop()
        self.setVisible(False)

    def _step(self):
        dt = 0.024
        self._time += dt
        self._spawn_acc += dt

        if self._spawn_acc >= 0.24 and len(self._particles) < 10:
            self._spawn_acc = 0.0
            self._particles.append(self._make_particle(progress=0.0))

        vivos = []
        for p in self._particles:
            p.life += dt
            p.y -= p.speed * dt
            p.x += dt * 7.5
            if p.life < p.max_life:
                vivos.append(p)
        self._particles = vivos
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 9.0, 9.0)
        painter.fillPath(path, QColor(COLOR_PRIMARY_LIGHT))
        painter.setPen(QPen(QColor("#C7D2FE"), 1.0))
        painter.drawPath(path)

        font_lbl = QFont("Segoe UI", 9, QFont.Bold)
        painter.setFont(font_lbl)
        painter.setPen(QColor(COLOR_PRIMARY))
        painter.drawText(QRectF(10, 0, 108, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, self._texto)

        for p in self._particles:
            t = p.life / p.max_life
            if t < 0.2:
                alpha = t / 0.2
            elif t > 0.75:
                alpha = max(0.0, (1.0 - t) / 0.25)
            else:
                alpha = 1.0

            wave_y = p.y + math.sin(self._time * 6.0 + p.phase) * 2.2
            x = min(rect.right() - 48.0, max(112.0, p.x + math.cos(self._time * 4.5 + p.phase) * p.amp))

            font_z = QFont("Segoe UI", p.size, QFont.Bold)
            painter.save()
            painter.translate(QPointF(x, wave_y))
            painter.rotate(p.rotation + math.sin(self._time * 5.0 + p.phase) * 6.0)
            painter.setFont(font_z)

            glow = QColor(COLOR_WHITE)
            glow.setAlphaF(alpha * 0.85)
            painter.setPen(QPen(glow, 2.5))
            painter.drawText(QPointF(0, 0), p.glyph)

            fg = QColor(COLOR_PRIMARY)
            fg.setAlphaF(alpha * 0.95)
            painter.setPen(fg)
            painter.drawText(QPointF(0, 0), p.glyph)
            painter.restore()

        painter.end()


class _CarregandoEscopo:
    """Ativa cursor de espera e animação ZZzzzZZZZ durante operações de rede/navegação."""

    def __init__(self, janela: "MainWindow | None", mensagem: str = "Carregando"):
        self._janela = janela if isinstance(janela, MainWindow) else None
        self._mensagem = mensagem
        self._cursor = False

    def __enter__(self):
        app = QApplication.instance()
        if app is not None:
            app.setOverrideCursor(QCursor(Qt.WaitCursor))
            self._cursor = True
        if self._janela is not None:
            self._janela.set_loading(True, self._mensagem)
        return self

    def atualizar(self, mensagem: str):
        self._mensagem = mensagem
        if self._janela is not None:
            self._janela.set_loading(True, mensagem)

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._janela is not None:
            self._janela.set_loading(False)
        if self._cursor:
            app = QApplication.instance()
            if app is not None:
                app.restoreOverrideCursor()


class HomeBannerPage(QFrame):
    """Banner central com animação 'zzzZZZZ'."""

    def __init__(self, image_path: Path, fallback_text: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._image_path = image_path
        self._original_pixmap = QPixmap(str(image_path))
        self._fallback_text = fallback_text
        self._rect_img: QRectF | None = None
        self._particles: list[ZParticle] = []
        self._spawn_acc = 0.0
        self._time = 0.0
        self._rng = random.Random(42)

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._step_animation)
        self._timer.start()

        for i in range(6):
            p = self._make_particle(initial_progress=i / 6.0)
            if p:
                self._particles.append(p)

    def stop_animation(self):
        if hasattr(self, "_timer") and self._timer.isActive():
            self._timer.stop()

    def _make_particle(self, initial_progress: float = 0.0) -> ZParticle | None:
        if self._rect_img is None or self._rect_img.width() <= 0:
            return None

        origin_x = self._rect_img.center().x() + self._rng.uniform(-0.08, 0.06) * self._rect_img.width()
        origin_y = self._rect_img.top() + self._rect_img.height() * 0.62

        glyph = self._rng.choice(["z", "z", "Z", "Z", "ZZ"])
        size = 26 if glyph == "ZZ" else (22 if glyph == "Z" else 16)
        max_life = self._rng.uniform(2.8, 4.4)
        life = initial_progress * max_life
        speed = self._rng.uniform(26.0, 44.0)
        phase = self._rng.uniform(0.0, math.tau)
        amp = self._rng.uniform(10.0, 24.0)
        rotation = self._rng.uniform(-14.0, 12.0)

        y = origin_y - speed * life
        return ZParticle(glyph, origin_x, y, speed, size, phase, amp, rotation, life, max_life)

    def _step_animation(self):
        dt = 0.024
        self._time += dt
        self._spawn_acc += dt

        if self._spawn_acc >= 0.55 and len(self._particles) < 14:
            self._spawn_acc = 0.0
            p = self._make_particle(initial_progress=0.0)
            if p:
                self._particles.append(p)

        alive = []
        for p in self._particles:
            p.life += dt
            p.y -= p.speed * dt
            if p.life < p.max_life:
                alive.append(p)
        self._particles = alive

        if not self._original_pixmap.isNull():
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        if self._original_pixmap.isNull():
            painter.setPen(QColor(COLOR_TEXT_MUTED))
            painter.drawText(self.rect(), Qt.AlignCenter, f"{self._fallback_text}\n({self._image_path})")
            painter.end()
            return

        clip_rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        clip_path = QPainterPath()
        clip_path.addRoundedRect(clip_rect, 13.0, 13.0)
        painter.setClipPath(clip_path)
        painter.fillRect(clip_rect, QColor("#F3F6FA"))

        pad = 10.0
        avail = clip_rect.adjusted(pad, pad, -pad, -pad)
        scaled = self._original_pixmap.scaled(avail.size().toSize(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        x = avail.left() + (avail.width() - scaled.width()) / 2.0
        y = avail.top() + (avail.height() - scaled.height()) / 2.0
        self._rect_img = QRectF(x, y, scaled.width(), scaled.height())
        painter.drawPixmap(QPointF(x, y), scaled)

        for p in self._particles:
            t = p.life / p.max_life
            alpha = (t / 0.18) if t < 0.18 else (max(0.0, (1.0 - t) / 0.28) if t > 0.72 else 1.0)
            wave_x = p.x + math.sin(self._time * 2.2 + p.phase) * p.amp + (t * 28.0)
            scale = 0.85 + 0.35 * t

            font = QFont("Segoe UI", max(10, int(p.size * scale)))
            font.setBold(True)
            font.setLetterSpacing(QFont.AbsoluteSpacing, 1.5 if len(p.glyph) > 1 else 0.0)

            painter.save()
            painter.translate(QPointF(wave_x, p.y))
            painter.rotate(p.rotation + math.sin(self._time * 1.6 + p.phase) * 5.0)
            painter.setFont(font)

            glow = QColor(COLOR_PRIMARY_LIGHT)
            glow.setAlphaF(alpha * 0.65)
            painter.setPen(QPen(glow, 4))
            painter.drawText(QPointF(0, 0), p.glyph)

            fg = QColor(COLOR_PRIMARY)
            fg.setAlphaF(alpha * 0.92)
            painter.setPen(fg)
            painter.drawText(QPointF(0, 0), p.glyph)
            painter.restore()

        painter.end()


class InformarVendaDialog(QDialog):
    """Modal para informar vendas diárias."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Informar vendas diárias")
        self.setMinimumWidth(400)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)

        self.date_edit = QDateEdit(QDate.currentDate())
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
        self.obs_input.setPlaceholderText("Ex.: fechamento caixa, venda à vista...")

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
        if self.valor_spin.value() <= 0:
            data_str = self.date_edit.date().toString("dd/MM/yyyy")
            alvo = "hoje" if self.date_edit.date() == QDate.currentDate() else data_str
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
            "data": data.toString("yyyy-MM-dd"),
            "data_formatada": data.toString("dd/MM/yyyy"),
            "mes": data.month(),
            "ano": data.year(),
            "valor": round(float(self.valor_spin.value()), 2),
            "quantidade": int(self.qtd_spin.value()),
            "observacao": self.obs_input.text().strip(),
        }


class VendasInformativoPage(QFrame):
    """Página interna para Vendas > Informativo (exclusivo via API)."""

    atualizar_solicitado = Signal()
    abrir_novo_pedido_solicitado = Signal()
    abrir_acompanhar_solicitado = Signal()
    venda_diaria_registrada = Signal(dict)

    def __init__(self, api_context_getter=None, http_session: requests.Session | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._http = http_session or requests.Session()
        self._parceiro_atual = dict(PARCEIRO_PADRAO)
        self._registros: list[dict] = []
        self._historico_carregado = False
        _limpar_cache_vendas_legado()
        self._build_ui()

    def _build_ui(self):
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        header = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_titulo = QLabel("Vendas — Informativo")
        lbl_titulo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_sub = QLabel("Resumo operacional da loja, lançamento diário e histórico direto da API.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_titulo)
        tit_box.addWidget(lbl_sub)
        header.addLayout(tit_box)
        header.addStretch()

        self.loading_vendas = ZZLoadingWidget("Carregando vendas", self)
        header.addWidget(self.loading_vendas)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
        """)
        btn_atualizar.clicked.connect(self._on_atualizar)
        header.addWidget(btn_atualizar)
        layout.addLayout(header)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.kpi_limite = self._criar_kpi("LIMITE DE CRÉDITO", "R$ 0,00")
        self.kpi_usado = self._criar_kpi("CRÉDITO COMPROMETIDO", "R$ 0,00")
        self.kpi_disponivel = self._criar_kpi("DISPONÍVEL PARA VENDA", "R$ 0,00")
        self.kpi_utilizacao = self._criar_kpi("OCUPAÇÃO DO LIMITE", "0%")
        for idx, (card, _) in enumerate([self.kpi_limite, self.kpi_usado, self.kpi_disponivel, self.kpi_utilizacao]):
            grid.addWidget(card, 0, idx)
        layout.addLayout(grid)

        acoes = QHBoxLayout()
        acoes.setSpacing(10)

        btn_informar_venda = QPushButton("Informar vendas diárias")
        btn_informar_venda.setCursor(QCursor(Qt.PointingHandCursor))
        btn_informar_venda.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 10px 16px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
        """)
        btn_informar_venda.clicked.connect(self._abrir_dialog_venda_diaria)

        btn_historico = QPushButton("Consultar histórico de vendas")
        btn_historico.setCursor(QCursor(Qt.PointingHandCursor))
        btn_historico.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #C7D2FE;
                border-radius: 8px;
                padding: 10px 16px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #D1D9FF; }}
        """)
        btn_historico.clicked.connect(self._alternar_ou_consultar_historico)

        btn_novo = QPushButton("Criar pedido")
        btn_novo.setCursor(QCursor(Qt.PointingHandCursor))
        btn_novo.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 10px 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #F8FAFC; }}
        """)
        btn_novo.clicked.connect(self.abrir_novo_pedido_solicitado.emit)

        btn_ver = QPushButton("Meus pedidos")
        btn_ver.setCursor(QCursor(Qt.PointingHandCursor))
        btn_ver.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 10px 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: #F8FAFC; }}
        """)
        btn_ver.clicked.connect(self.abrir_acompanhar_solicitado.emit)

        acoes.addWidget(btn_informar_venda)
        acoes.addWidget(btn_historico)
        acoes.addWidget(btn_novo)
        acoes.addWidget(btn_ver)
        acoes.addStretch()
        layout.addLayout(acoes)

        self.historico_box = QFrame()
        self.historico_box.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }
        """)
        hist_layout = QVBoxLayout(self.historico_box)
        hist_layout.setContentsMargins(18, 16, 18, 16)
        hist_layout.setSpacing(12)

        filtro_row = QHBoxLayout()
        lbl_hist = QLabel("Histórico de vendas diárias")
        lbl_hist.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 15px; font-weight: 700;")
        filtro_row.addWidget(lbl_hist)
        filtro_row.addStretch()

        filtro_row.addWidget(QLabel("Mês:"))
        self.combo_mes = QComboBox()
        for num, nome in MESES_PT:
            self.combo_mes.addItem(nome, num)
        idx_mes = self.combo_mes.findData(QDate.currentDate().month())
        if idx_mes != -1:
            self.combo_mes.setCurrentIndex(idx_mes)
        self.combo_mes.currentIndexChanged.connect(self._on_filtro_alterado)
        filtro_row.addWidget(self.combo_mes)

        filtro_row.addWidget(QLabel("Ano:"))
        self.combo_ano = QComboBox()
        ano_atual = QDate.currentDate().year()
        for ano in range(ano_atual + 1, ano_atual - 5, -1):
            self.combo_ano.addItem(str(ano), ano)
        idx_ano = self.combo_ano.findData(ano_atual)
        if idx_ano != -1:
            self.combo_ano.setCurrentIndex(idx_ano)
        self.combo_ano.currentIndexChanged.connect(self._on_filtro_alterado)
        filtro_row.addWidget(self.combo_ano)

        self.lbl_total_periodo = QLabel("Total no filtro: R$ 0,00 (0 lançamentos)")
        self.lbl_total_periodo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 12px; font-weight: 700;")
        filtro_row.addWidget(self.lbl_total_periodo)
        hist_layout.addLayout(filtro_row)

        self.tabela_vendas = QTableWidget(0, 4)
        self.tabela_vendas.setHorizontalHeaderLabels(["Data", "Qtd. vendas", "Valor total", "Observação"])
        self.tabela_vendas.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela_vendas.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tabela_vendas.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela_vendas.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tabela_vendas.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela_vendas.setAlternatingRowColors(True)
        self.tabela_vendas.setMinimumHeight(210)
        hist_layout.addWidget(self.tabela_vendas)

        layout.addWidget(self.historico_box)

        painel_info = QFrame()
        painel_info.setStyleSheet("""
            QFrame {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }
        """)
        info_layout = QVBoxLayout(painel_info)
        info_layout.setContentsMargins(18, 14, 18, 14)
        info_layout.setSpacing(6)

        lbl_det_tit = QLabel("Orientações e dados da conta")
        lbl_det_tit.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 14px; font-weight: 700;")
        self.lbl_loja = QLabel("Loja: —")
        self.lbl_cnpj = QLabel("CNPJ: —")
        self.lbl_regra = QLabel(
            "• O crédito disponível considera o limite ativo do parceiro menos os pedidos em aberto/faturados.\n"
            "• Sem cache local: consulta e grava exclusivamente na API. Permite apenas um lançamento diário por loja/data."
        )
        self.lbl_regra.setWordWrap(True)
        for lbl in (self.lbl_loja, self.lbl_cnpj, self.lbl_regra):
            lbl.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px;")

        info_layout.addWidget(lbl_det_tit)
        info_layout.addWidget(self.lbl_loja)
        info_layout.addWidget(self.lbl_cnpj)
        info_layout.addWidget(self.lbl_regra)
        layout.addWidget(painel_info)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _criar_kpi(self, titulo: str, valor: str):
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {COLOR_WHITE};
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
        """)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lbl = QLabel(titulo)
        lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-weight: 700;")
        val = QLabel(valor)
        val.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 18px; font-weight: 700;")
        lay.addWidget(lbl)
        lay.addWidget(val)
        return card, val

    def _on_atualizar(self):
        self.atualizar_solicitado.emit()
        self.carregar_historico(forcar=True)

    def _on_filtro_alterado(self):
        self.carregar_historico(forcar=True)

    def _headers_api(self) -> dict | None:
        if not callable(self._api_context_getter):
            return None
        ctx = self._api_context_getter() or {}
        base_url = _normalizar_base_url(ctx.get("base_url"))
        if not base_url or not API_VENDAS_ENDPOINT:
            return None
        headers = {"Content-Type": "application/json"}
        api_key = (ctx.get("api_key") or "").strip()
        token = (ctx.get("token") or "").strip()
        if api_key:
            headers["X-API-KEY"] = api_key
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return {
            "url": urljoin(base_url.rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/")),
            "headers": headers,
        }

    def _ja_existe_venda_no_dia(self, data_iso: str, parceiro_id) -> bool:
        for reg in self._registros:
            norm = _normalizar_registro_venda(reg)
            if norm["data"] == data_iso and norm["parceiro_id"] == parceiro_id:
                return True
        return False

    def _buscar_vendas_api(self, mes: int | None = None, ano: int | None = None) -> tuple[list[dict], str | None]:
        cfg = self._headers_api()
        if not cfg:
            return [], "API não configurada."
        params = {}
        parceiro_id = self._parceiro_atual.get("id")
        if parceiro_id is not None:
            params["parceiro_id"] = parceiro_id
        if mes:
            params["mes"] = mes
        if ano:
            params["ano"] = ano
        self.loading_vendas.iniciar("Buscando vendas")
        try:
            resp = self._http.get(cfg["url"], headers=cfg["headers"], params=params, timeout=5.0)
            if resp.status_code != 200:
                return [], f"HTTP {resp.status_code}"
            payload = resp.json()
            if isinstance(payload, dict):
                brutos = payload.get("resultados") or payload.get("results") or []
            elif isinstance(payload, list):
                brutos = payload
            else:
                brutos = []
            return [_normalizar_registro_venda(item) for item in brutos if isinstance(item, dict)], None
        except Exception as exc:
            return [], str(exc)
        finally:
            self.loading_vendas.parar()

    def _enviar_venda_api(self, registro: dict) -> tuple[bool, str]:
        cfg = self._headers_api()
        if not cfg:
            return False, "API não configurada."
        self.loading_vendas.iniciar("Enviando venda")
        try:
            resp = self._http.post(cfg["url"], headers=cfg["headers"], json=registro, timeout=6.0)
            if resp.status_code in (200, 201):
                try:
                    data = resp.json()
                    if isinstance(data, dict):
                        registro.update(_normalizar_registro_venda({**registro, **data}))
                except Exception:
                    pass
                return True, ""
            if resp.status_code == 409:
                return False, "duplicada"
            try:
                detalhe = str(resp.json().get("detail") or "")
            except Exception:
                detalhe = resp.text or ""
            if any(k in detalhe.lower() for k in ("já existe", "duplicate", "unique")):
                return False, "duplicada"
            return False, detalhe or f"HTTP {resp.status_code}"
        except Exception as exc:
            return False, str(exc)
        finally:
            self.loading_vendas.parar()

    def _abrir_dialog_venda_diaria(self):
        parceiro_id = self._parceiro_atual.get("id")
        if parceiro_id is None:
            QMessageBox.warning(
                self,
                "Parceiro não identificado",
                "Não foi possível identificar a loja/parceiro para registrar a venda na API.",
            )
            return

        dialog = InformarVendaDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return

        registro = _normalizar_registro_venda({
            **dialog.obter_dados(),
            "parceiro_id": parceiro_id,
            "loja": self._parceiro_atual.get("nome", ""),
        })

        remotos, erro = self._buscar_vendas_api(mes=registro["mes"], ano=registro["ano"])
        if erro is None:
            self._registros = remotos

        if self._ja_existe_venda_no_dia(registro["data"], parceiro_id):
            QMessageBox.warning(
                self,
                "Lançamento duplicado",
                f"Já existe uma venda diária registrada para {registro['data_formatada']}.",
            )
            return

        ok_api, motivo = self._enviar_venda_api(registro)
        if motivo == "duplicada":
            QMessageBox.warning(
                self,
                "Lançamento duplicado",
                f"O servidor recusou o lançamento: já existe venda registrada para {registro['data_formatada']}.",
            )
            self.carregar_historico(forcar=True)
            return

        if not ok_api:
            QMessageBox.warning(
                self,
                "Falha ao cadastrar na API",
                f"Não foi possível registrar a venda no servidor ({motivo}).",
            )
            return

        ano_reg = registro["ano"]
        if self.combo_ano.findData(ano_reg) == -1:
            self.combo_ano.insertItem(0, str(ano_reg), ano_reg)

        self.combo_ano.blockSignals(True)
        self.combo_mes.blockSignals(True)
        idx_ano = self.combo_ano.findData(ano_reg)
        if idx_ano != -1:
            self.combo_ano.setCurrentIndex(idx_ano)
        idx_mes = self.combo_mes.findData(registro["mes"])
        if idx_mes != -1:
            self.combo_mes.setCurrentIndex(idx_mes)
        self.combo_ano.blockSignals(False)
        self.combo_mes.blockSignals(False)

        self.historico_box.setVisible(True)
        self.carregar_historico(forcar=True)
        self.venda_diaria_registrada.emit(registro)
        QMessageBox.information(
            self,
            "Venda registrada",
            f"Venda de {formatar_moeda_brl(registro['valor'])} registrada para {registro['data_formatada']}.",
        )

    def _alternar_ou_consultar_historico(self):
        self.carregar_historico(forcar=True)
        self.historico_box.setVisible(True)

    def carregar_historico(self, forcar: bool = False):
        if self._historico_carregado and not forcar:
            return
        _limpar_cache_vendas_legado()
        mes_atual = self.combo_mes.currentData() if hasattr(self, "combo_mes") else None
        ano_atual_filtro = self.combo_ano.currentData() if hasattr(self, "combo_ano") else None

        remotos, erro = self._buscar_vendas_api(mes=mes_atual or None, ano=ano_atual_filtro or None)
        self._registros = remotos if erro is None else []
        self._historico_carregado = erro is None
        self._renderizar_historico(erro_api=erro)

    def _renderizar_historico(self, erro_api: str | None = None):
        mes_filtro = self.combo_mes.currentData()
        ano_filtro = self.combo_ano.currentData()
        parceiro_id = self._parceiro_atual.get("id")

        filtrados = [
            _normalizar_registro_venda(r)
            for r in self._registros
            if (parceiro_id is None or _normalizar_registro_venda(r)["parceiro_id"] in (None, parceiro_id))
            and (not mes_filtro or _normalizar_registro_venda(r)["mes"] == mes_filtro)
            and (not ano_filtro or _normalizar_registro_venda(r)["ano"] == ano_filtro)
        ]
        filtrados.sort(key=lambda item: str(item.get("data", "")), reverse=True)

        self.tabela_vendas.setUpdatesEnabled(False)
        self.tabela_vendas.setRowCount(len(filtrados))
        total_valor = 0.0
        for row, item in enumerate(filtrados):
            valor = _to_float(item.get("valor"), 0.0)
            total_valor += valor
            self.tabela_vendas.setItem(row, 0, QTableWidgetItem(item.get("data_formatada") or str(item.get("data", ""))))
            self.tabela_vendas.setItem(row, 1, QTableWidgetItem(str(item.get("quantidade", 0))))
            self.tabela_vendas.setItem(row, 2, QTableWidgetItem(formatar_moeda_brl(valor)))
            self.tabela_vendas.setItem(row, 3, QTableWidgetItem(str(item.get("observacao", "") or "—")))
        self.tabela_vendas.setUpdatesEnabled(True)

        if erro_api:
            self.lbl_total_periodo.setText(f"API indisponível ({erro_api})")
        else:
            self.lbl_total_periodo.setText(
                f"Total no filtro: {formatar_moeda_brl(total_valor)} ({len(filtrados)} lançamentos)"
            )

    def atualizar_dados(self, parceiro: dict):
        self._parceiro_atual = dict(parceiro or {})
        limite = _to_float(parceiro.get("limite_credito"), 0.0)
        usado = _to_float(parceiro.get("credito_usado"), 0.0)
        disponivel = max(0.0, limite - usado) if limite > 0 else 0.0
        pct = (usado / limite * 100.0) if limite > 0 else 0.0

        self.kpi_limite[1].setText(formatar_moeda_brl(limite))
        self.kpi_usado[1].setText(formatar_moeda_brl(usado))
        self.kpi_disponivel[1].setText(formatar_moeda_brl(disponivel))
        self.kpi_utilizacao[1].setText(f"{pct:.1f}%" if limite > 0 else "—")

        cidade_uf = f"{parceiro.get('cidade', '')} - {parceiro.get('estado', '')}".strip(" -")
        self.lbl_loja.setText(f"Loja: {parceiro.get('nome', '—')} ({cidade_uf or '—'})")
        self.lbl_cnpj.setText(f"CNPJ: {parceiro.get('cnpj', '—')}")


class ClickableLogoLabel(QLabel):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setToolTip("Voltar para a tela inicial (Home)")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    logout_requested = Signal()
    page_requested = Signal(str)
    pedido_criado = Signal(dict)

    def __init__(
        self,
        username: str = "Utilizador",
        token: str = "",
        api_key: str = "",
        parceiro: dict | None = None,
        cliente: str = "",
        parceiro_info: dict | None = None,
        api_client=None,
        base_url: str = "",
        api_base_url: str = "",
        api_url: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.username = username
        self.token = token
        self.api_key = api_key
        self.cliente = cliente
        self.api_client = api_client
        self._http = requests.Session()
        self._ultimo_sync_parceiro = 0.0

        url_origem = (
            getattr(api_client, "base_url", "")
            or base_url
            or api_base_url
            or api_url
            or os.getenv("DUSONO_API_URL")
            or os.getenv("DUSONO_API_BASE_URL")
            or API_BASE_URL
        )
        self.api_base_url = _normalizar_base_url(url_origem)
        os.environ["DUSONO_API_URL"] = self.api_base_url
        os.environ["DUSONO_API_BASE_URL"] = self.api_base_url

        dados_iniciais = parceiro if isinstance(parceiro, dict) else parceiro_info
        self.parceiro_info = _normalizar_parceiro(dados_iniciais)
        self._pages: dict[str, QWidget] = {}
        self._navegando = False
        self._encerrando = False
        self._sair_definitivo = False
        self._loading_depth = 0

        self.setWindowTitle("Du'sono - Sistema de Pedidos Para Fábrica")
        self.resize(1040, 680)
        self.setMinimumSize(800, 520)
        self.setWindowFlags(Qt.Window)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)

        self._apply_styles()
        self._build_menu_bar()
        self._build_ui()
        self._atualizar_rodape()
        self.pedido_criado.connect(lambda _p: self._carregar_parceiro_api(forcar=True))

        # Watchdog de segurança para destravar o rodapé/menu se algum módulo não encerrar o loading
        self._loading_watchdog = QTimer(self)
        self._loading_watchdog.setSingleShot(True)
        self._loading_watchdog.setInterval(12_000)
        self._loading_watchdog.timeout.connect(self.reset_loading)

        QTimer.singleShot(80, lambda: self._carregar_parceiro_api(forcar=True))

        self._timer_rodape = QTimer(self)
        self._timer_rodape.setInterval(30_000)
        self._timer_rodape.timeout.connect(self._atualizar_rodape)
        self._timer_rodape.start()

    def reset_loading(self):
        self._loading_depth = 0
        if hasattr(self, "_loading_watchdog") and self._loading_watchdog.isActive():
            self._loading_watchdog.stop()
        if hasattr(self, "loading_footer"):
            self.loading_footer.parar()
        self.menuBar().setEnabled(True)

    def set_loading(self, active: bool, mensagem: str = "Carregando"):
        if not hasattr(self, "loading_footer"):
            return
        if active:
            self._loading_depth += 1
            self.loading_footer.iniciar(mensagem)
            self.menuBar().setEnabled(False)
            if hasattr(self, "_loading_watchdog"):
                self._loading_watchdog.start()
        else:
            self._loading_depth = max(0, self._loading_depth - 1)
            if self._loading_depth == 0:
                if hasattr(self, "_loading_watchdog") and self._loading_watchdog.isActive():
                    self._loading_watchdog.stop()
                self.loading_footer.parar()
                self.menuBar().setEnabled(True)

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {COLOR_BG}; font-family: 'Segoe UI', Arial, sans-serif; }}
            QMenuBar {{ background-color: {COLOR_PRIMARY}; color: {COLOR_WHITE}; padding: 4px 8px; font-size: 13px; font-weight: 600; }}
            QMenuBar::item:selected {{ background-color: {COLOR_PRIMARY_HOVER}; border-radius: 6px; }}
            QMenu {{ background-color: {COLOR_WHITE}; color: {COLOR_TEXT}; border: 1px solid {COLOR_BORDER}; border-radius: 8px; padding: 6px; }}
            QMenu::item {{ padding: 8px 18px; border-radius: 6px; }}
            QMenu::item:selected {{ background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; }}
            QFrame#card {{ background-color: {COLOR_WHITE}; border-radius: 14px; border: 1px solid #E2E8F0; }}
            QFrame#parceiroBox {{ background-color: {COLOR_PRIMARY_LIGHT}; border: 1px solid #C7D2FE; border-radius: 10px; }}
            QFrame#footer {{ background-color: {COLOR_WHITE}; border-radius: 10px; border: 1px solid #E2E8F0; }}
        """)

    def _build_menu_bar(self):
        menu_bar = self.menuBar()

        act_home = QAction("Home", self)
        menu_bar.addAction(act_home)

        menu_produtos = menu_bar.addMenu("Produtos")
        act_listar_produtos = QAction("Catálogo de produtos", self)
        menu_produtos.addAction(act_listar_produtos)

        menu_pedidos = menu_bar.addMenu("Pedidos")
        act_criar = QAction("Criar pedidos", self)
        act_acompanhar = QAction("Meus pedidos", self)
        menu_pedidos.addActions([act_criar, act_acompanhar])

        menu_vendas = menu_bar.addMenu("Vendas")
        act_informativo = QAction("Informativo", self)
        menu_vendas.addAction(act_informativo)

        menu_estoques = menu_bar.addMenu("Estoques")
        act_inventario = QAction("Inventário", self)
        menu_estoques.addAction(act_inventario)

        menu_perfil = menu_bar.addMenu("Perfil")
        act_editar_perfil = QAction("Editar perfil", self)
        menu_perfil.addAction(act_editar_perfil)

        act_refresh = QAction("Refresh", self)
        act_refresh.setShortcut(QKeySequence("F5"))
        act_refresh.setToolTip("Sincronizar dados sem deslogar (F5)")
        menu_bar.addAction(act_refresh)

        menu_bar.addSeparator()
        act_sair = QAction("Sair", self)
        menu_bar.addAction(act_sair)

        act_home.triggered.connect(lambda: self._navigate("home"))
        act_listar_produtos.triggered.connect(lambda: self._navigate("produtos"))
        act_criar.triggered.connect(lambda: self._navigate("criar_pedido"))
        act_acompanhar.triggered.connect(lambda: self._navigate("acompanhar_pedidos"))
        act_informativo.triggered.connect(lambda: self._navigate("vendas_informativo"))
        act_inventario.triggered.connect(lambda: self._navigate("inventario"))
        act_editar_perfil.triggered.connect(lambda: self._navigate("editar_perfil"))
        act_refresh.triggered.connect(self.reiniciar_sessao_sem_deslogar)
        act_sair.triggered.connect(self._encerrar_sistema)

    def _build_parceiro_box(self) -> QFrame:
        box = QFrame()
        box.setObjectName("parceiroBox")
        grid = QGridLayout(box)
        grid.setContentsMargins(14, 8, 14, 8)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(2)

        def campo(label: str, valor: str, cor_valor: str = COLOR_PRIMARY) -> QLabel:
            lbl = QLabel(f"<span style='color:{COLOR_TEXT_MUTED};'>{label}:</span> <b>{valor}</b>")
            lbl.setStyleSheet(f"color: {cor_valor}; font-size: 11px;")
            return lbl

        limite = _to_float(self.parceiro_info.get("limite_credito"), 0.0)
        usado = _to_float(self.parceiro_info.get("credito_usado"), 0.0)
        disponivel = max(0.0, limite - usado) if limite > 0 else 0.0
        pct = (usado / limite * 100.0) if limite > 0 else 0.0
        cor_usado = "#DC2626" if (limite > 0 and usado >= limite) else COLOR_PRIMARY
        texto_usado = f"{formatar_moeda_brl(usado)} ({pct:.0f}%)" if limite > 0 else formatar_moeda_brl(usado)

        grid.addWidget(campo("Loja", self.parceiro_info["nome"]), 0, 0)
        grid.addWidget(campo("CNPJ", self.parceiro_info["cnpj"]), 0, 1)
        grid.addWidget(campo("Telefone", self.parceiro_info["telefone"]), 0, 2)
        grid.addWidget(campo("Limite de crédito", formatar_moeda_brl(limite)), 0, 3)

        grid.addWidget(campo("Endereço", self.parceiro_info["endereco"]), 1, 0)
        grid.addWidget(campo("Cidade/UF", f"{self.parceiro_info['cidade']} - {self.parceiro_info['estado']}"), 1, 1)
        grid.addWidget(campo("Responsável", self.parceiro_info["responsavel"]), 1, 2)
        grid.addWidget(campo("Crédito usado", texto_usado, cor_usado), 1, 3)

        if limite > 0:
            cor_disp = "#166534" if disponivel > 0 else "#DC2626"
            grid.addWidget(campo("Disponível", formatar_moeda_brl(disponivel), cor_disp), 0, 4)
        return box

    def set_parceiro_info(self, info: dict):
        self.parceiro_info = _normalizar_parceiro({**self.parceiro_info, **(info or {})})
        if hasattr(self, "_header_layout") and hasattr(self, "_parceiro_box"):
            self._header_layout.removeWidget(self._parceiro_box)
            self._parceiro_box.deleteLater()
            self._parceiro_box = self._build_parceiro_box()
            self._header_layout.insertWidget(2, self._parceiro_box, 1)
        if hasattr(self, "vendas_informativo_page"):
            self.vendas_informativo_page.atualizar_dados(self.parceiro_info)

    def set_credito(self, limite_credito: float, credito_usado: float):
        self.set_parceiro_info({
            **self.parceiro_info,
            "limite_credito": _to_float(limite_credito),
            "credito_usado": _to_float(credito_usado),
        })

    def _obter_contexto_api(self) -> dict:
        base_url = _normalizar_base_url(
            getattr(self.api_client, "base_url", "")
            or getattr(self, "api_base_url", "")
            or os.getenv("DUSONO_API_URL")
            or os.getenv("DUSONO_API_BASE_URL")
            or API_BASE_URL
        )
        self.api_base_url = base_url
        return {"base_url": base_url, "api_key": self.api_key, "token": self.token}

    def _carregar_parceiro_api(self, forcar: bool = False):
        agora = time.monotonic()
        if not forcar and (agora - self._ultimo_sync_parceiro) < 15.0:
            return

        if self.api_client is not None and hasattr(self.api_client, "obter_parceiro"):
            try:
                dados = self.api_client.obter_parceiro()
                if isinstance(dados, dict) and dados:
                    self._ultimo_sync_parceiro = agora
                    self.set_parceiro_info(dados)
                    return
            except Exception:
                pass

        if not self.api_key or not API_PARCEIRO_ENDPOINT:
            return

        cfg = self._obter_contexto_api()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_PARCEIRO_ENDPOINT.lstrip("/"))
        headers = {"X-API-KEY": self.api_key}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        params = {}
        if self.parceiro_info.get("id") is not None:
            params["parceiro_id"] = self.parceiro_info["id"]
        elif self.username:
            params["usuario"] = self.username

        try:
            resp = self._http.get(url, headers=headers, params=params, timeout=3.5)
            if resp.status_code != 200:
                return
            payload = json.loads(resp.text)
            dados = payload.get("parceiro") if isinstance(payload, dict) and isinstance(payload.get("parceiro"), dict) else payload
            if isinstance(dados, dict) and dados:
                self._ultimo_sync_parceiro = time.monotonic()
                self.set_parceiro_info(dados)
        except Exception:
            pass

    def _on_api_key_alterada(self, nova_key: str):
        limpa = (nova_key or "").strip()
        if not limpa:
            return
        self.api_key = limpa
        if self.api_client is not None and hasattr(self.api_client, "api_key"):
            try:
                self.api_client.api_key = limpa
            except Exception:
                pass

    def reiniciar_sessao_sem_deslogar(self):
        """Sincroniza dados da API sem destruir/reimportar todos os módulos."""
        if self._encerrando or self._navegando:
            return
        self._navegando = True
        try:
            with _CarregandoEscopo(self, "Sincronizando") as escopo:
                self._carregar_parceiro_api(forcar=True)
                self._atualizar_rodape()

                for chave in ("produtos", "inventario", "acompanhar_pedidos"):
                    widget = self._pages.get(chave)
                    if widget is not None and hasattr(widget, "carregar_da_api"):
                        escopo.atualizar(f"Sincronizando {chave}")
                        try:
                            widget.carregar_da_api(silencioso=True)
                        except Exception:
                            pass

                if hasattr(self, "vendas_informativo_page"):
                    self.vendas_informativo_page.atualizar_dados(self.parceiro_info)
                    if self.stack.currentWidget() is self.vendas_informativo_page:
                        self.vendas_informativo_page.carregar_historico(forcar=True)

            self.stack.setCurrentWidget(self.placeholder_page)
            self.page_requested.emit("home")
        finally:
            self.reset_loading()
            self._navegando = False

    def _build_ui(self):
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(14)

        header = QFrame()
        header.setObjectName("card")
        self._header_layout = QHBoxLayout(header)
        self._header_layout.setContentsMargins(20, 10, 20, 10)
        self._header_layout.setSpacing(16)

        lbl_logo = ClickableLogoLabel()
        lbl_logo.clicked.connect(lambda: self._navigate("home"))
        logo_path = resolve_first_existing(LOGO_CANDIDATES)
        pix = QPixmap(str(logo_path))
        if not pix.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            scaled = pix.scaled(int(170 * dpr), int(54 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            lbl_logo.setPixmap(scaled)
            lbl_logo.setFixedSize(170, 54)

        self._parceiro_box = self._build_parceiro_box()
        self._header_layout.addWidget(lbl_logo)
        self._header_layout.addSpacing(4)
        self._header_layout.addWidget(self._parceiro_box, 1)

        self.stack = QStackedWidget()
        center_path = resolve_first_existing(CENTER_IMAGE_CANDIDATES)
        self.placeholder_page = HomeBannerPage(center_path, "Selecione uma opção no menu superior.")
        self._pages["home"] = self.placeholder_page
        self.stack.addWidget(self.placeholder_page)

        self.vendas_informativo_page = VendasInformativoPage(
            api_context_getter=self._obter_contexto_api,
            http_session=self._http,
        )
        self.vendas_informativo_page.atualizar_solicitado.connect(lambda: self._carregar_parceiro_api(forcar=True))
        self.vendas_informativo_page.abrir_novo_pedido_solicitado.connect(lambda: self._navigate("criar_pedido"))
        self.vendas_informativo_page.abrir_acompanhar_solicitado.connect(lambda: self._navigate("acompanhar_pedidos"))
        self.vendas_informativo_page.atualizar_dados(self.parceiro_info)
        self.register_page("vendas_informativo", self.vendas_informativo_page)

        footer = QFrame()
        footer.setObjectName("footer")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(18, 8, 18, 8)
        footer_layout.setSpacing(12)

        self.lbl_saudacao = QLabel()
        self.lbl_saudacao.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px; font-weight: 600;")

        self.loading_footer = ZZLoadingWidget("Carregando", footer)

        self.lbl_data = QLabel()
        self.lbl_data.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")

        footer_layout.addWidget(self.lbl_saudacao)
        footer_layout.addStretch()
        footer_layout.addWidget(self.loading_footer)
        footer_layout.addWidget(self.lbl_data)

        layout.addWidget(header)
        layout.addWidget(self.stack, 1)
        layout.addWidget(footer)
        self.setCentralWidget(central)

    def _instanciar_modulo(self, cls, **kwargs):
        try:
            return cls(**kwargs)
        except TypeError:
            try:
                return cls(api_client=kwargs.get("api_client"))
            except TypeError:
                return cls()

    def _carregar_modulo_lazy(self, key: str) -> QWidget | None:
        if key in self._pages:
            return self._pages[key]

        spec = MODULE_SPECS.get(key)
        if not spec:
            return None

        candidates, mod_name, class_names = spec
        cls = _load_module_widget(candidates, mod_name, class_names)
        if cls is None:
            return None

        cfg = self._obter_contexto_api()
        if self.api_client is not None and hasattr(self.api_client, "base_url") and not getattr(self.api_client, "base_url", ""):
            try:
                self.api_client.base_url = cfg["base_url"]
            except Exception:
                pass

        if key == "produtos":
            page = self._instanciar_modulo(cls, api_client=self.api_client, auto_carregar=False)
        elif key == "criar_pedido":
            page = self._instanciar_modulo(
                cls,
                loja_info=self.parceiro_info,
                parceiro_info=self.parceiro_info,
                api_client=self.api_client,
            )
            if hasattr(page, "pedido_criado"):
                page.pedido_criado.connect(self.pedido_criado.emit)
        elif key == "acompanhar_pedidos":
            page = self._instanciar_modulo(cls, api_client=self.api_client)
            if hasattr(page, "adicionar_pedido"):
                self.pedido_criado.connect(page.adicionar_pedido)
        elif key == "inventario":
            page = self._instanciar_modulo(cls, api_client=self.api_client)
            if hasattr(page, "acerto_concluido"):
                page.acerto_concluido.connect(lambda _r: self._carregar_parceiro_api(forcar=True))
        elif key == "editar_perfil":
            page = self._instanciar_modulo(
                cls,
                username=self.username,
                parceiro_info=self.parceiro_info,
                api_client=self.api_client,
            )
            if hasattr(page, "api_key_alterada"):
                page.api_key_alterada.connect(self._on_api_key_alterada)
        else:
            page = self._instanciar_modulo(cls, api_client=self.api_client)

        self.register_page(key, page)
        return page

    def register_page(self, key: str, widget: QWidget):
        self._pages[key] = widget
        if self.stack.indexOf(widget) == -1:
            self.stack.addWidget(widget)

    def _navigate(self, key: str):
        if self._navegando or self._encerrando:
            return
        self._navegando = True
        try:
            with _CarregandoEscopo(self, f"Abrindo {key.replace('_', ' ')}") as escopo:
                widget = self._carregar_modulo_lazy(key)
                if widget is not None:
                    if self.stack.currentWidget() is not widget:
                        self.stack.setCurrentWidget(widget)
                    if key in ("home", "criar_pedido", "acompanhar_pedidos", "vendas_informativo"):
                        escopo.atualizar("Sincronizando loja")
                        self._carregar_parceiro_api(forcar=False)
                    if key == "vendas_informativo" and hasattr(widget, "atualizar_dados"):
                        widget.atualizar_dados(self.parceiro_info)
                        widget.carregar_historico(forcar=False)
                    if key == "produtos" and self.api_client is not None and hasattr(widget, "carregar_da_api"):
                        if not getattr(widget, "_carregado_inicial", False):
                            escopo.atualizar("Carregando produtos")
                            try:
                                widget.carregar_da_api(silencioso=True)
                            finally:
                                setattr(widget, "_carregado_inicial", True)
                    elif key == "inventario" and self.api_client is not None and hasattr(widget, "carregar_da_api"):
                        if not getattr(widget, "_carregado_inicial", False):
                            escopo.atualizar("Carregando inventário")
                            try:
                                widget.carregar_da_api(silencioso=True)
                            finally:
                                setattr(widget, "_carregado_inicial", True)
                elif key in MODULE_SPECS:
                    caminho = resolve_first_existing(MODULE_SPECS[key][0])
                    QMessageBox.warning(self, "Arquivo não encontrado", f"Não foi possível localizar '{caminho}'.")

            self.page_requested.emit(key)
        finally:
            self.reset_loading()
            self._navegando = False

    def _atualizar_rodape(self):
        agora = QDateTime.currentDateTime()
        saudacao = saudacao_por_hora(agora.time().hour())
        responsavel = (self.parceiro_info.get("responsavel") or "").strip() or self.username
        self.lbl_saudacao.setText(f"{saudacao}, {responsavel}.")
        self.lbl_data.setText(formatar_data_pt(agora))

    def _parar_timers(self):
        if hasattr(self, "_loading_watchdog") and self._loading_watchdog.isActive():
            self._loading_watchdog.stop()
        if hasattr(self, "loading_footer"):
            self.loading_footer.parar()
        if hasattr(self, "_timer_rodape") and self._timer_rodape.isActive():
            self._timer_rodape.stop()
        if hasattr(self, "placeholder_page") and hasattr(self.placeholder_page, "stop_animation"):
            self.placeholder_page.stop_animation()

    def _limpar_sessao(self):
        self._parar_timers()

        if self.api_client is not None:
            for attr in ("token", "api_key", "_token", "_api_key"):
                if hasattr(self.api_client, attr):
                    try:
                        setattr(self.api_client, attr, "")
                    except Exception:
                        pass
            if hasattr(self.api_client, "_parceiro"):
                self.api_client._parceiro = {}

        try:
            self._http.close()
        except Exception:
            pass

        self.token = ""
        self.api_key = ""
        self.api_client = None
        self.parceiro_info = {**PARCEIRO_PADRAO}

    def _confirmar_saida(self) -> bool:
        resposta = QMessageBox.question(
            self,
            "Confirmar saída",
            "Deseja realmente fechar e deslogar do sistema?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return resposta == QMessageBox.Yes

    def _fechar_outras_janelas(self, app: QApplication):
        app.setProperty("active_main_window", None)
        app.setProperty("active_login_window", None)
        for w in list(app.topLevelWidgets()):
            if w is not self:
                w.close()

    def _encerrar_sistema(self):
        if self._encerrando or self._sair_definitivo:
            return
        if not self._confirmar_saida():
            return

        self._sair_definitivo = True
        self._encerrando = True
        self._limpar_sessao()
        app = QApplication.instance()
        if app is not None:
            self._fechar_outras_janelas(app)
        super().close()
        if app is not None:
            app.quit()

    def closeEvent(self, event):
        if not self._encerrando and not self._sair_definitivo:
            if not self._confirmar_saida():
                event.ignore()
                return
            self._sair_definitivo = True
            self._encerrando = True
            self._limpar_sessao()
            app = QApplication.instance()
            if app is not None:
                self._fechar_outras_janelas(app)
                QTimer.singleShot(0, app.quit)
        else:
            self._parar_timers()
        super().closeEvent(event)

    def _logout(self):
        if self._encerrando:
            return
        self._encerrando = True
        self._sair_definitivo = True
        self._limpar_sessao()
        self.logout_requested.emit()
        self.close()


if __name__ == "__main__":
    app = QApplication.instance() or QApplication(sys.argv)

    home_path = Path(__file__).resolve().parent.parent / "home.pyw"
    if not home_path.exists():
        home_path = Path(__file__).resolve().parent / "home.pyw"

    QMessageBox.warning(
        None,
        "Acesso bloqueado",
        "Abra o sistema pelo home.pyw e faça login para acessar o painel principal.",
    )

    if home_path.exists():
        spec = importlib.util.spec_from_file_location("dusono_home_entry", str(home_path))
        if spec and spec.loader:
            home_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(home_mod)
            login_cls = getattr(home_mod, "LoginWindow", None)
            if login_cls is not None:
                login_win = login_cls()
                login_win.show()
                sys.exit(app.exec())

    sys.exit(1)
