import importlib.util
import math
import os
import random
import sys
from pathlib import Path
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, Signal, QTimer, QDateTime, QDate, QLocale, QPointF, QRectF
from PySide6.QtGui import QPixmap, QAction, QPainter, QFont, QColor, QPen, QPainterPath, QCursor, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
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
API_PARCEIROS_ENDPOINT = os.getenv("DUSONO_API_PARCEIROS_ENDPOINT", "/api/v1/parceiros")
API_VENDAS_ENDPOINT = os.getenv("DUSONO_API_VENDAS_ENDPOINT", "/api/v1/vendas-diarias")
API_PEDIDOS_ENDPOINT = os.getenv("DUSONO_API_PEDIDOS_ENDPOINT", "/api/v1/pedidos")
API_PRODUTOS_ENDPOINT = os.getenv("DUSONO_API_PRODUTOS_ENDPOINT", "/api/v1/produtos")
API_ESTOQUES_ENDPOINT = os.getenv("DUSONO_API_ESTOQUES_ENDPOINT", "/api/v1/estoques")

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


class ZZZZLoadingWidget(QWidget):
    """Indicador de carregamento compacto no estilo 'ZZzzzZZZZ'."""

    def __init__(self, texto: str = "Carregando", parent=None):
        super().__init__(parent)
        self._texto = texto
        self._time = 0.0
        self._rng = random.Random(108)
        self._particles: list[ZParticle] = []
        self._spawn_acc = 0.0

        self.setFixedHeight(32)
        self.setMinimumWidth(220)
        self.setVisible(False)

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._step)

        for i in range(6):
            self._particles.append(self._make_particle(progress=i / 6.0))

    def _make_particle(self, progress: float = 0.0) -> ZParticle:
        glyph = self._rng.choice(["ZZ", "zzz", "ZZZZ", "z", "Z"])
        size = 13 if glyph == "ZZZZ" else (11 if glyph in ("ZZ", "zzz") else 9)
        max_life = self._rng.uniform(1.1, 1.8)
        life = progress * max_life
        base_x = self._rng.uniform(122.0, 206.0)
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
        self.setVisible(True)
        if not self._timer.isActive():
            self._timer.start()
        self.update()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def parar(self):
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
        painter.drawText(QRectF(10, 0, 112, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, self._texto)

        for p in self._particles:
            t = p.life / p.max_life
            if t < 0.2:
                alpha = t / 0.2
            elif t > 0.75:
                alpha = max(0.0, (1.0 - t) / 0.25)
            else:
                alpha = 1.0

            wave_y = p.y + math.sin(self._time * 6.0 + p.phase) * 2.2
            x = min(rect.right() - 50.0, max(116.0, p.x + math.cos(self._time * 4.5 + p.phase) * p.amp))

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
    """Ativa cursor de espera, animação ZZzzzZZZZ e mensagem de status entre requisições."""

    def __init__(self, janela: QMainWindow | None, mensagem: str = "Carregando..."):
        self._janela = janela if isinstance(janela, AdminMainWindow) else None
        self._mensagem = mensagem
        self._cursor_aplicado = False

    def __enter__(self):
        app = QApplication.instance()
        if app is not None:
            app.setOverrideCursor(QCursor(Qt.WaitCursor))
            self._cursor_aplicado = True
        if self._janela is not None:
            self._janela.set_loading(True, self._mensagem)
        if app is not None:
            app.processEvents()
        return self

    def atualizar(self, mensagem: str):
        self._mensagem = mensagem
        if self._janela is not None:
            self._janela.set_loading(True, mensagem)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._janela is not None:
            self._janela.set_loading(False)
        if self._cursor_aplicado:
            app = QApplication.instance()
            if app is not None:
                app.restoreOverrideCursor()
                app.processEvents()


def _janela_admin_de(widget: QWidget | None) -> "AdminMainWindow | None":
    atual = widget
    while atual is not None:
        if isinstance(atual, AdminMainWindow):
            return atual
        atual = atual.parentWidget()
    return None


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


def _carregar_pagina_externa(modulo_nome: str, classe_nome: str, arquivos: list[str]):
    try:
        modulo = __import__(modulo_nome, fromlist=[classe_nome])
        classe = getattr(modulo, classe_nome, None)
        if classe is not None:
            return classe
    except ImportError:
        pass

    base_dir = Path(__file__).resolve().parent
    for nome_arquivo in arquivos:
        caminho = base_dir / nome_arquivo
        if caminho.exists():
            spec_name = f"{modulo_nome}_dyn"
            if spec_name in sys.modules:
                classe = getattr(sys.modules[spec_name], classe_nome, None)
                if classe is not None:
                    return classe
            spec = importlib.util.spec_from_file_location(spec_name, str(caminho))
            if spec and spec.loader:
                modulo = importlib.util.module_from_spec(spec)
                sys.modules[spec_name] = modulo
                spec.loader.exec_module(modulo)
                classe = getattr(modulo, classe_nome, None)
                if classe is not None:
                    return classe
    return None


AdminParceirosPage = _carregar_pagina_externa(
    "admin_parceiros",
    "AdminParceirosPage",
    ["admin_parceiros.pyw", "admin_parceiros.py"],
)
AdminVendasPageExterno = _carregar_pagina_externa(
    "admin_vendas",
    "AdminVendasPage",
    ["admin_vendas.pyw", "admin_vendas.py"],
)
AdminPedidosPageExterno = _carregar_pagina_externa(
    "admin_pedidos",
    "AdminPedidosPage",
    ["admin_pedidos.pyw", "admin_pedidos.py"],
)
AdminProdutosPageExterno = _carregar_pagina_externa(
    "admin_produtos",
    "AdminProdutosPage",
    ["admin_produtos.pyw", "admin_produtos.py"],
)
AdminEstoquesPageExterno = _carregar_pagina_externa(
    "admin_estoques",
    "AdminEstoquesPage",
    ["admin_estoques.pyw", "admin_estoques.py"],
)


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
    parceiro_nome = str(item.get("loja") or item.get("parceiro_nome") or "")
    if isinstance(item.get("parceiro"), dict):
        parceiro_id = item["parceiro"].get("id", parceiro_id)
        parceiro_nome = item["parceiro"].get("nome_fantasia") or item["parceiro"].get("nome") or parceiro_nome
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


class AdminBannerPage(QFrame):
    """Banner central administrativo com animação 'zzzZZZZ'."""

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
        self._timer.setInterval(16)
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
        dt = 0.016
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


class AdminInformarVendaDialog(QDialog):
    """Modal administrativo para informar venda diária de uma loja."""

    def __init__(self, parceiros: list[dict], parceiro_id_inicial=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Administração — Informar venda diária")
        self.setMinimumWidth(420)
        self._parceiros = parceiros
        self._parceiro_id_inicial = parceiro_id_inicial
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
            nome = p.get("nome_fantasia") or p.get("nome") or p.get("razao_social") or f"Loja #{pid}"
            self.combo_parceiro.addItem(f"{pid} — {nome}", pid)
        if self._parceiro_id_inicial is not None:
            idx = self.combo_parceiro.findData(self._parceiro_id_inicial)
            if idx != -1:
                self.combo_parceiro.setCurrentIndex(idx)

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


class AdminVendasFallbackPage(QFrame):
    """Fallback da tela de vendas diárias caso admin_vendas.pyw não exista."""

    def __init__(self, api_context_getter=None, pode_lancar: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._pode_lancar = pode_lancar
        self._parceiros: list[dict] = []
        self._registros: list[dict] = []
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
        lbl_titulo = QLabel("Administração — Vendas Diárias")
        lbl_titulo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_sub = QLabel("Consulta consolidada por loja, mês e ano diretamente da API.")
        lbl_sub.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_titulo)
        tit_box.addWidget(lbl_sub)
        header.addLayout(tit_box)
        header.addStretch()

        self.btn_novo = QPushButton("Informar venda diária")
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
        self.btn_novo.clicked.connect(self._abrir_dialog_venda)
        self.btn_novo.setVisible(self._pode_lancar)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(f"""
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
        btn_atualizar.clicked.connect(self.carregar_dados)

        header.addWidget(self.btn_novo)
        header.addWidget(btn_atualizar)
        layout.addLayout(header)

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

        filtro_row.addWidget(QLabel("Loja:"))
        self.combo_parceiro = QComboBox()
        self.combo_parceiro.addItem("Todas as lojas", None)
        self.combo_parceiro.currentIndexChanged.connect(self.carregar_vendas)
        filtro_row.addWidget(self.combo_parceiro, 1)

        filtro_row.addWidget(QLabel("Mês:"))
        self.combo_mes = QComboBox()
        for num, nome in MESES_PT:
            self.combo_mes.addItem(nome, num)
        idx_mes = self.combo_mes.findData(QDate.currentDate().month())
        if idx_mes != -1:
            self.combo_mes.setCurrentIndex(idx_mes)
        self.combo_mes.currentIndexChanged.connect(self.carregar_vendas)
        filtro_row.addWidget(self.combo_mes)

        filtro_row.addWidget(QLabel("Ano:"))
        self.combo_ano = QComboBox()
        ano_atual = QDate.currentDate().year()
        for ano in range(ano_atual + 1, ano_atual - 5, -1):
            self.combo_ano.addItem(str(ano), ano)
        idx_ano = self.combo_ano.findData(ano_atual)
        if idx_ano != -1:
            self.combo_ano.setCurrentIndex(idx_ano)
        self.combo_ano.currentIndexChanged.connect(self.carregar_vendas)
        filtro_row.addWidget(self.combo_ano)

        self.lbl_resumo = QLabel("Total: R$ 0,00 (0 lançamentos)")
        self.lbl_resumo.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 12px; font-weight: 700;")
        filtro_row.addWidget(self.lbl_resumo)
        layout.addWidget(filtro_box)

        self.tabela = QTableWidget(0, 5)
        self.tabela.setHorizontalHeaderLabels(["Data", "Loja / Parceiro", "Qtd. vendas", "Valor total", "Observação"])
        self.tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setMinimumHeight(320)
        layout.addWidget(self.tabela)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = _normalizar_base_url(ctx.get("base_url"))
        headers = {"Content-Type": "application/json"}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        return {"base_url": base_url, "headers": headers}

    def carregar_dados(self):
        escopo = _CarregandoEscopo(_janela_admin_de(self), "Carregando lojas")
        with escopo:
            self.lbl_resumo.setText("Carregando lojas...")
            self._carregar_parceiros()
            escopo.atualizar("Carregando vendas")
            self.lbl_resumo.setText("Carregando vendas diárias...")
            self.carregar_vendas(_gerenciar_escopo=False)

    def _carregar_parceiros(self, _gerenciar_escopo: bool = False):
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_PARCEIROS_ENDPOINT.lstrip("/"))
        atual_id = self.combo_parceiro.currentData()
        parceiros = []
        escopo = _CarregandoEscopo(_janela_admin_de(self), "Carregando lojas") if _gerenciar_escopo else None
        if escopo:
            escopo.__enter__()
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
        finally:
            if escopo:
                escopo.__exit__(None, None, None)

        self._parceiros = parceiros
        self.combo_parceiro.blockSignals(True)
        self.combo_parceiro.clear()
        self.combo_parceiro.addItem("Todas as lojas", None)
        for p in parceiros:
            pid = p.get("id")
            nome = p.get("nome_fantasia") or p.get("nome") or p.get("razao_social") or f"Loja #{pid}"
            self.combo_parceiro.addItem(f"{pid} — {nome}", pid)
        if atual_id is not None:
            idx = self.combo_parceiro.findData(atual_id)
            if idx != -1:
                self.combo_parceiro.setCurrentIndex(idx)
        self.combo_parceiro.blockSignals(False)

    def carregar_vendas(self, _gerenciar_escopo: bool = True):
        _limpar_cache_vendas_legado()
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/"))
        params = {}
        pid = self.combo_parceiro.currentData()
        mes = self.combo_mes.currentData()
        ano = self.combo_ano.currentData()
        if pid is not None:
            params["parceiro_id"] = pid
        if mes:
            params["mes"] = mes
        if ano:
            params["ano"] = ano

        erro = None
        registros = []
        escopo = _CarregandoEscopo(_janela_admin_de(self), "Carregando vendas") if _gerenciar_escopo else None
        if escopo:
            self.lbl_resumo.setText("Carregando vendas diárias...")
            escopo.__enter__()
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
        except Exception as exc:
            erro = str(exc)
        finally:
            if escopo:
                escopo.__exit__(None, None, None)

        self._registros = registros
        self.tabela.setRowCount(len(registros))
        total = 0.0
        for row, item in enumerate(registros):
            total += item["valor"]
            self.tabela.setItem(row, 0, QTableWidgetItem(item["data_formatada"]))
            self.tabela.setItem(row, 1, QTableWidgetItem(item["parceiro_nome"]))
            self.tabela.setItem(row, 2, QTableWidgetItem(str(item["quantidade"])))
            self.tabela.setItem(row, 3, QTableWidgetItem(formatar_moeda_brl(item["valor"])))
            self.tabela.setItem(row, 4, QTableWidgetItem(item["observacao"] or "—"))

        if erro:
            self.lbl_resumo.setText(f"API indisponível ({erro})")
        else:
            self.lbl_resumo.setText(f"Total: {formatar_moeda_brl(total)} ({len(registros)} lançamentos)")

    def _abrir_dialog_venda(self):
        if not self._pode_lancar:
            QMessageBox.information(self, "Permissão restrita", "Apenas gerentes podem lançar vendas.")
            return
        if not self._parceiros:
            self._carregar_parceiros(_gerenciar_escopo=True)
        parceiros_dlg = self._parceiros or [
            {"id": pid, "nome": f"Loja #{pid}"}
            for pid in sorted({r["parceiro_id"] for r in self._registros if r.get("parceiro_id") is not None})
        ]
        if not parceiros_dlg:
            QMessageBox.warning(self, "Sem lojas", "Não foi possível carregar parceiros da API.")
            return

        dialog = AdminInformarVendaDialog(parceiros_dlg, self.combo_parceiro.currentData(), self)
        if dialog.exec() != QDialog.Accepted:
            return

        payload = dialog.obter_dados()
        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_VENDAS_ENDPOINT.lstrip("/"))
        escopo = _CarregandoEscopo(_janela_admin_de(self), "Salvando venda")
        with escopo:
            self.lbl_resumo.setText("Salvando venda diária...")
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


class AdminModuloResumoPage(QFrame):
    """Tela administrativa genérica para consulta de endpoints REST (Pedidos, Produtos, Estoques e fallback)."""

    def __init__(self, titulo: str, endpoint: str, api_context_getter=None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._titulo = titulo
        self._endpoint = endpoint
        self._api_context_getter = api_context_getter
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        top = QHBoxLayout()
        lbl = QLabel(f"Administração — {self._titulo}")
        lbl.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        top.addWidget(lbl)
        top.addStretch()

        btn = QPushButton("Atualizar")
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.setStyleSheet(f"""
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
        btn.clicked.connect(self.carregar)
        top.addWidget(btn)
        layout.addLayout(top)

        self.lbl_status = QLabel(f"Endpoint: {self._endpoint}")
        self.lbl_status.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        layout.addWidget(self.lbl_status)

        self.tabela = QTableWidget(0, 1)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        layout.addWidget(self.tabela, 1)

    def carregar(self):
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = _normalizar_base_url(ctx.get("base_url"))
        headers = {}
        if ctx.get("api_key"):
            headers["X-API-KEY"] = str(ctx["api_key"]).strip()
        if ctx.get("token"):
            headers["Authorization"] = f"Bearer {str(ctx['token']).strip()}"
        url = urljoin(base_url.rstrip("/") + "/", self._endpoint.lstrip("/"))

        with _CarregandoEscopo(_janela_admin_de(self), f"Carregando {self._titulo.lower()}"):
            self.lbl_status.setText(f"{self._endpoint} — Carregando...")
            try:
                resp = requests.get(url, headers=headers, timeout=5)
                if resp.status_code != 200:
                    self.lbl_status.setText(f"{self._endpoint} — HTTP {resp.status_code}")
                    self.tabela.setRowCount(0)
                    return
                payload = resp.json()
                if isinstance(payload, dict):
                    itens = payload.get("resultados") or payload.get("results") or []
                elif isinstance(payload, list):
                    itens = payload
                else:
                    itens = []
            except Exception as exc:
                self.lbl_status.setText(f"{self._endpoint} — Erro: {exc}")
                self.tabela.setRowCount(0)
                return

        if not itens:
            self.lbl_status.setText(f"{self._endpoint} — 0 registros")
            self.tabela.setRowCount(0)
            return

        colunas = list(itens[0].keys())[:6] if isinstance(itens[0], dict) else ["valor"]
        self.tabela.setColumnCount(len(colunas))
        self.tabela.setHorizontalHeaderLabels(colunas)
        self.tabela.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tabela.setRowCount(len(itens))

        for r_idx, item in enumerate(itens):
            for c_idx, col in enumerate(colunas):
                val = item.get(col, "") if isinstance(item, dict) else item
                self.tabela.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))

        self.lbl_status.setText(f"{self._endpoint} — {len(itens)} registros")


class AdminMainWindow(QMainWindow):
    logout_requested = Signal()

    def __init__(
        self,
        username: str = "Admin",
        token: str = "",
        api_key: str = "",
        base_url: str = "",
        api_base_url: str = "",
        api_url: str = "",
        perfil: str = "fabrica",
        papel: str = "",
        usuario_fabrica: dict | None = None,
        api_client=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.username = username
        self.token = token
        self.api_key = api_key
        self.api_client = api_client

        url_origem = (
            getattr(api_client, "base_url", "")
            or base_url
            or api_base_url
            or api_url
            or os.getenv("DUSONO_API_URL")
            or os.getenv("DUSONO_API_BASE_URL")
            or API_BASE_URL
        )
        self.base_url = _normalizar_base_url(url_origem)
        os.environ["DUSONO_API_URL"] = self.base_url
        os.environ["DUSONO_API_BASE_URL"] = self.base_url

        self.perfil = (perfil or getattr(api_client, "perfil", "") or "fabrica").strip().lower()
        papel_resolvido = (
            papel
            or (usuario_fabrica or {}).get("papel")
            or getattr(api_client, "papel", "")
            or "gerente"
        )
        self.papel = str(papel_resolvido).strip().lower() or "gerente"
        self._is_gerente = self.papel in ("gerente", "admin")
        self._is_conferente = self.papel == "conferente"
        self._pode_pedidos = self._is_gerente or self._is_conferente
        self._pode_produtos = self._is_gerente or self._is_conferente
        self._pages: dict[str, QWidget] = {}
        self._navegando = False
        self._encerrando = False
        self._sair_definitivo = False
        self._loading_depth = 0

        titulo_papel = "Gerente" if self._is_gerente else ("Conferente" if self._is_conferente else self.papel.capitalize())
        self.setWindowTitle(f"Du'sono - Administração ({titulo_papel})")
        self.resize(1100, 700)
        self.setMinimumSize(840, 540)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)

        self._apply_styles()
        self._build_menu_bar()
        self._build_ui()
        self._atualizar_rodape()

        self._timer = QTimer(self)
        self._timer.setInterval(30_000)
        self._timer.timeout.connect(self._atualizar_rodape)
        self._timer.start()

    def set_loading(self, active: bool, mensagem: str = "Carregando"):
        if active:
            self._loading_depth += 1
            self.loading_footer.iniciar(mensagem)
            self.menuBar().setEnabled(False)
        else:
            self._loading_depth = max(0, self._loading_depth - 1)
            if self._loading_depth == 0:
                self.loading_footer.parar()
                self.menuBar().setEnabled(True)

    def _ctx(self) -> dict:
        base_url = _normalizar_base_url(
            getattr(self.api_client, "base_url", "")
            or self.base_url
            or os.getenv("DUSONO_API_URL")
            or os.getenv("DUSONO_API_BASE_URL")
        )
        self.base_url = base_url
        return {"base_url": base_url, "api_key": self.api_key, "token": self.token}

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {COLOR_BG}; font-family: 'Segoe UI', Arial, sans-serif; }}
            QMenuBar {{ background-color: {COLOR_PRIMARY}; color: {COLOR_WHITE}; padding: 4px 8px; font-size: 13px; font-weight: 600; }}
            QMenuBar::item:selected {{ background-color: {COLOR_PRIMARY_HOVER}; border-radius: 6px; }}
            QMenu {{ background-color: {COLOR_WHITE}; color: {COLOR_TEXT}; border: 1px solid {COLOR_BORDER}; border-radius: 8px; padding: 6px; }}
            QMenu::item {{ padding: 8px 18px; border-radius: 6px; }}
            QMenu::item:selected {{ background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; }}
            QFrame#card {{ background-color: {COLOR_WHITE}; border-radius: 14px; border: 1px solid #E2E8F0; }}
            QFrame#footer {{ background-color: {COLOR_WHITE}; border-radius: 10px; border: 1px solid #E2E8F0; }}
        """)

    def _build_menu_bar(self):
        mb = self.menuBar()

        act_home = QAction("Home", self)
        mb.addAction(act_home)

        menu_parceiros = mb.addMenu("Parceiros")
        act_parceiros = QAction("Gerir parceiros", self)
        menu_parceiros.addAction(act_parceiros)
        menu_parceiros.menuAction().setVisible(self._is_gerente)

        menu_vendas = mb.addMenu("Vendas diárias")
        act_vendas = QAction("Consultar / Informar vendas", self)
        menu_vendas.addAction(act_vendas)
        menu_vendas.menuAction().setVisible(self._is_gerente)

        menu_pedidos = mb.addMenu("Pedidos")
        act_pedidos = QAction("Acompanhar pedidos", self)
        menu_pedidos.addAction(act_pedidos)

        menu_produtos = mb.addMenu("Produtos")
        act_produtos = QAction("Catálogo", self)
        menu_produtos.addAction(act_produtos)
        menu_produtos.menuAction().setVisible(self._pode_produtos)

        menu_estoques = mb.addMenu("Estoques")
        act_estoques = QAction("Saldos por loja", self)
        menu_estoques.addAction(act_estoques)

        act_refresh = QAction("Refresh", self)
        act_refresh.setShortcut(QKeySequence("F5"))
        mb.addAction(act_refresh)

        mb.addSeparator()
        act_trocar = QAction("Trocar utilizador", self)
        mb.addAction(act_trocar)

        act_sair = QAction("Sair", self)
        mb.addAction(act_sair)

        act_home.triggered.connect(lambda: self._navigate("home"))
        act_parceiros.triggered.connect(lambda: self._navigate("parceiros"))
        act_vendas.triggered.connect(lambda: self._navigate("vendas"))
        act_pedidos.triggered.connect(lambda: self._navigate("pedidos"))
        act_produtos.triggered.connect(lambda: self._navigate("produtos"))
        act_estoques.triggered.connect(lambda: self._navigate("estoques"))
        act_refresh.triggered.connect(self._refresh_atual)
        act_trocar.triggered.connect(self._trocar_usuario)
        act_sair.triggered.connect(self._sair_aplicacao)

    def _build_ui(self):
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(14)

        header = QFrame()
        header.setObjectName("card")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(20, 10, 20, 10)
        h_lay.setSpacing(16)

        lbl_logo = QLabel()
        logo_path = resolve_first_existing(LOGO_CANDIDATES)
        pix = QPixmap(str(logo_path))
        if not pix.isNull():
            scaled = pix.scaled(170, 54, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lbl_logo.setPixmap(scaled)
            lbl_logo.setFixedSize(170, 54)

        papel_label = "Gerente" if self._is_gerente else ("Conferente" if self._is_conferente else self.papel.capitalize())
        lbl_admin = QLabel(f"<b>Painel Administrativo ({papel_label})</b> — Du'sono Colchões e Estofados")
        lbl_admin.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 15px;")

        h_lay.addWidget(lbl_logo)
        h_lay.addWidget(lbl_admin)
        h_lay.addStretch()

        self.stack = QStackedWidget()
        banner = AdminBannerPage(resolve_first_existing(CENTER_IMAGE_CANDIDATES), "Painel Administrativo")
        self._pages["home"] = banner
        self.stack.addWidget(banner)

        vendas_cls = AdminVendasPageExterno or AdminVendasFallbackPage
        page_vendas = vendas_cls(self._ctx, pode_lancar=self._is_gerente)
        self._pages["vendas"] = page_vendas

        if AdminParceirosPage is not None:
            page_parceiros = AdminParceirosPage(self._ctx, API_PARCEIROS_ENDPOINT)
            if hasattr(page_parceiros, "parceiros_atualizados"):
                if hasattr(page_vendas, "carregar_dados"):
                    page_parceiros.parceiros_atualizados.connect(page_vendas.carregar_dados)
                elif hasattr(page_vendas, "_carregar_parceiros"):
                    page_parceiros.parceiros_atualizados.connect(page_vendas._carregar_parceiros)
            self._pages["parceiros"] = page_parceiros
        else:
            self._pages["parceiros"] = AdminModuloResumoPage("Parceiros", API_PARCEIROS_ENDPOINT, self._ctx)

        if AdminPedidosPageExterno is not None:
            self._pages["pedidos"] = AdminPedidosPageExterno(
                self._ctx,
                API_PEDIDOS_ENDPOINT,
                pode_editar=self._pode_pedidos,
            )
        else:
            self._pages["pedidos"] = AdminModuloResumoPage("Pedidos", API_PEDIDOS_ENDPOINT, self._ctx)

        if AdminProdutosPageExterno is not None:
            self._pages["produtos"] = AdminProdutosPageExterno(
                self._ctx,
                API_PRODUTOS_ENDPOINT,
                pode_editar=self._pode_produtos,
            )
        else:
            self._pages["produtos"] = AdminModuloResumoPage("Produtos", API_PRODUTOS_ENDPOINT, self._ctx)

        if AdminEstoquesPageExterno is not None:
            self._pages["estoques"] = AdminEstoquesPageExterno(
                self._ctx,
                API_ESTOQUES_ENDPOINT,
                pode_editar=self._pode_pedidos,
            )
        else:
            self._pages["estoques"] = AdminModuloResumoPage("Estoques", API_ESTOQUES_ENDPOINT, self._ctx)

        for key, page in self._pages.items():
            if key != "home":
                self.stack.addWidget(page)

        footer = QFrame()
        footer.setObjectName("footer")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(18, 8, 18, 8)
        f_lay.setSpacing(12)
        self.lbl_saudacao = QLabel()
        self.lbl_saudacao.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px; font-weight: 600;")

        self.loading_footer = ZZZZLoadingWidget("Carregando", footer)

        self.lbl_data = QLabel()
        self.lbl_data.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        f_lay.addWidget(self.lbl_saudacao)
        f_lay.addStretch()
        f_lay.addWidget(self.loading_footer)
        f_lay.addWidget(self.lbl_data)

        layout.addWidget(header)
        layout.addWidget(self.stack, 1)
        layout.addWidget(footer)
        self.setCentralWidget(central)

    def _navigate(self, key: str):
        if self._navegando or self._encerrando:
            return
        if key in ("parceiros", "vendas") and not self._is_gerente:
            QMessageBox.information(self, "Acesso restrito", "Este módulo é exclusivo para gerentes.")
            return
        if key == "produtos" and not self._pode_produtos:
            QMessageBox.information(self, "Acesso restrito", "Este módulo não está disponível para o seu perfil.")
            return
        page = self._pages.get(key)
        if page is None:
            return

        ja_ativa = self.stack.currentWidget() is page
        self._navegando = True
        try:
            if not ja_ativa:
                self.stack.setCurrentWidget(page)
            with _CarregandoEscopo(self, f"Carregando {key}"):
                if hasattr(page, "carregar_dados"):
                    page.carregar_dados()
                elif hasattr(page, "carregar"):
                    page.carregar()
        finally:
            self._navegando = False

    def _refresh_atual(self):
        if self._encerrando or self._navegando:
            return
        page = self.stack.currentWidget()
        self._navegando = True
        try:
            with _CarregandoEscopo(self, "Atualizando"):
                if hasattr(page, "carregar_dados"):
                    page.carregar_dados()
                elif hasattr(page, "carregar"):
                    page.carregar()
                self._atualizar_rodape()
        finally:
            self._navegando = False

    def _atualizar_rodape(self):
        agora = QDateTime.currentDateTime()
        self.lbl_saudacao.setText(f"{saudacao_por_hora(agora.time().hour())}, {self.username}.")
        self.lbl_data.setText(formatar_data_pt(agora))

    def _confirmar_saida(self) -> bool:
        resposta = QMessageBox.question(
            self,
            "Confirmar saída",
            "Deseja sair?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return resposta == QMessageBox.Yes

    def _trocar_usuario(self):
        if self._encerrando:
            return
        self._encerrando = True
        self._parar_timers()
        self.logout_requested.emit()

    def _parar_timers(self):
        if hasattr(self, "loading_footer"):
            self.loading_footer.parar()
        if hasattr(self, "_timer") and self._timer.isActive():
            self._timer.stop()
        banner = self._pages.get("home")
        if hasattr(banner, "stop_animation"):
            banner.stop_animation()

    def _fechar_outras_janelas(self, app: QApplication):
        app.setProperty("active_main_window", None)
        app.setProperty("active_login_window", None)
        for w in list(app.topLevelWidgets()):
            if w is not self:
                w.close()

    def _sair_aplicacao(self):
        if self._sair_definitivo:
            return
        if not self._confirmar_saida():
            return
        self._sair_definitivo = True
        self._encerrando = True
        self._parar_timers()
        app = QApplication.instance()
        if app is not None:
            self._fechar_outras_janelas(app)
        self.close()
        if app is not None:
            app.quit()
        sys.exit(0)

    def closeEvent(self, event):
        if not self._encerrando and not self._sair_definitivo:
            if not self._confirmar_saida():
                event.ignore()
                return
            self._sair_definitivo = True
            self._encerrando = True
            self._parar_timers()
            app = QApplication.instance()
            if app is not None:
                self._fechar_outras_janelas(app)
                QTimer.singleShot(0, app.quit)
        else:
            self._parar_timers()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication.instance() or QApplication(sys.argv)
    existing = app.property("active_main_window")
    if isinstance(existing, AdminMainWindow) and existing.isVisible():
        existing.raise_()
        existing.activateWindow()
        sys.exit(app.exec())

    win = AdminMainWindow(
        username="Administrador",
        api_key=os.getenv("DUSONO_ADMIN_API_KEY", ""),
        base_url=API_BASE_URL,
        papel="gerente",
    )
    app.setProperty("active_main_window", win)
    app.aboutToQuit.connect(win._parar_timers)
    win.show()
    sys.exit(app.exec())
