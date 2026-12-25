import os
import re
from pathlib import Path
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt, QDate, QDateTime, QUrl, QMarginsF, QRectF
from PySide6.QtGui import (
    QCursor,
    QColor,
    QFont,
    QPen,
    QPainter,
    QPixmap,
    QPageLayout,
    QPageSize,
    QDesktopServices,
)
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QFrame,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QComboBox,
    QDateEdit,
    QCheckBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QDialog,
    QFormLayout,
    QTextEdit,
    QMessageBox,
    QFileDialog,
)

# --- CONFIGURAÇÕES DA MARCA ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#CBD5E1"

API_BASE_URL_DEFAULT = os.getenv("DUSONO_API_BASE_URL", "http://127.0.0.1:8000")
API_PEDIDOS_ENDPOINT_DEFAULT = os.getenv("DUSONO_API_PEDIDOS_ENDPOINT", "/api/v1/pedidos")

STATUS_EDITAVEIS = [
    "Criado",
    "Em análise",
    "Aprovado",
    "Em produção",
    "Faturado",
    "Em rota",
    "Cancelado",
]

STATUS_EXIGE_NFE = {"Faturado", "Em rota"}

_STATUS_NORMALIZADO = {
    "CRIADO": "Criado",
    "EM_ANALISE": "Em análise",
    "EM ANÁLISE": "Em análise",
    "APROVADO": "Aprovado",
    "EM_PRODUCAO": "Em produção",
    "EM PRODUÇÃO": "Em produção",
    "FATURADO": "Faturado",
    "EM_ROTA": "Em rota",
    "EM ROTA": "Em rota",
    "ENTREGUE": "Entregue",
    "CANCELADO": "Cancelado",
}


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _norm_status(valor) -> str:
    texto = str(valor or "Criado").strip()
    return _STATUS_NORMALIZADO.get(texto.upper(), texto or "Criado")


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


def _fmt_data_br(data_raw: str) -> str:
    if not data_raw:
        return "—"
    texto = str(data_raw).strip()[:10]
    dt = QDate.fromString(texto, "yyyy-MM-dd")
    if dt.isValid():
        return dt.toString("dd/MM/yyyy")
    dt = QDate.fromString(texto, "dd/MM/yyyy")
    return dt.toString("dd/MM/yyyy") if dt.isValid() else texto


def _fmt_dt_br(dt_raw: str) -> str:
    if not dt_raw:
        return "—"
    texto = str(dt_raw).strip()
    dt = QDateTime.fromString(texto, Qt.ISODate)
    if dt.isValid():
        return dt.toLocalTime().toString("dd/MM/yyyy HH:mm")
    return _fmt_data_br(texto)


def _extrair_lista(payload) -> list[dict]:
    if isinstance(payload, dict):
        brutos = payload.get("resultados") or payload.get("results") or []
    elif isinstance(payload, list):
        brutos = payload
    else:
        brutos = []
    return [x for x in brutos if isinstance(x, dict)]


class PedidoDetalheDialog(QDialog):
    """Modal de detalhes do pedido, itens (ItemPedido), status, NF-e, observação e impressão PDF."""

    def __init__(
        self,
        pedido: dict,
        api_context_getter,
        endpoint: str,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self._pedido = dict(pedido or {})
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._pode_editar = pode_editar
        self.alterado = False

        num = self._pedido.get("numero") or self._pedido.get("id") or "—"
        self.setWindowTitle(f"Pedido #{num} — Detalhes e Itens")
        self.resize(800, 620)
        self._build_ui()

    def _ctx(self) -> dict:
        ctx = self._api_context_getter() if callable(self._api_context_getter) else {}
        ctx = ctx or {}
        base_url = (ctx.get("base_url") or API_BASE_URL_DEFAULT).strip()
        if isinstance(ctx.get("headers"), dict) and ctx["headers"]:
            headers = dict(ctx["headers"])
        else:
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

    def _normalizar_itens(self) -> list[dict]:
        itens = self._pedido.get("itens") or self._pedido.get("items") or []
        if not isinstance(itens, list):
            return []
        lista = []
        for it in itens:
            if not isinstance(it, dict):
                continue
            prod = it.get("produto") if isinstance(it.get("produto"), dict) else {}
            sku = str(
                it.get("sku")
                or it.get("codigo")
                or prod.get("sku")
                or it.get("produto_id")
                or "—"
            )
            desc = str(it.get("descricao") or it.get("nome") or prod.get("nome") or "—")
            qtd = _to_float(it.get("quantidade"), 0.0)
            unit = _to_float(
                it.get("preco_congelado")
                or it.get("preco_unitario")
                or it.get("valor_unitario")
                or it.get("preco"),
                0.0,
            )
            if it.get("subtotal") is not None and it.get("subtotal") != "":
                sub = _to_float(it.get("subtotal"), qtd * unit)
            else:
                sub = qtd * unit
            if unit <= 0 and qtd > 0 and sub > 0:
                unit = sub / qtd
            lista.append(
                {
                    "sku": sku,
                    "desc": desc,
                    "qtd": it.get("quantidade", 0),
                    "unit": unit,
                    "sub": sub,
                }
            )
        return lista

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        p = self._pedido
        cab = QFrame()
        cab.setStyleSheet(
            "QFrame { background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; }"
        )
        grid = QFormLayout(cab)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setSpacing(6)

        grid.addRow("Número:", QLabel(f"<b>{p.get('numero') or p.get('id') or '—'}</b>"))
        grid.addRow("Loja:", QLabel(str(p.get("loja_nome") or "—")))
        grid.addRow("CNPJ Parceiro:", QLabel(str(p.get("parceiro_cnpj") or "—")))
        grid.addRow("Dia criação:", QLabel(_fmt_data_br(p.get("dia_criacao"))))
        grid.addRow("Criado em:", QLabel(_fmt_dt_br(p.get("criado_em"))))
        grid.addRow("Atualizado em:", QLabel(_fmt_dt_br(p.get("atualizado_em"))))
        grid.addRow("Total congelado:", QLabel(f"<b>{_fmt_brl(p.get('total_congelado', 0))}</b>"))
        layout.addWidget(cab)

        edit_box = QFrame()
        edit_box.setStyleSheet(
            f"QFrame {{ background-color: {COLOR_WHITE}; border: 1px solid #E2E8F0; border-radius: 10px; }}"
        )
        ef = QFormLayout(edit_box)
        ef.setContentsMargins(14, 12, 14, 12)

        self.combo_status = QComboBox()
        status_atual = _norm_status(p.get("status"))
        for st in STATUS_EDITAVEIS:
            self.combo_status.addItem(st, st)
        if status_atual not in STATUS_EDITAVEIS:
            self.combo_status.addItem(status_atual, status_atual)
        idx = self.combo_status.findData(status_atual)
        if idx != -1:
            self.combo_status.setCurrentIndex(idx)
        self.combo_status.setEnabled(self._pode_editar)
        self.combo_status.currentIndexChanged.connect(self._atualizar_visibilidade_nfe)

        self.lbl_chave_nf = QLabel("Chave da NF-e:")
        self.input_chave_nf = QLineEdit()
        self.input_chave_nf.setMaxLength(44)
        self.input_chave_nf.setPlaceholderText("Informe os 44 dígitos da chave de acesso da NF-e")
        self.input_chave_nf.setText(_somente_digitos(str(p.get("chave_nf") or "")))
        self.input_chave_nf.setReadOnly(not self._pode_editar)

        self.txt_obs = QTextEdit()
        self.txt_obs.setMaximumHeight(70)
        self.txt_obs.setPlainText(str(p.get("obs") or ""))
        self.txt_obs.setReadOnly(not self._pode_editar)

        ef.addRow("Status:", self.combo_status)
        ef.addRow(self.lbl_chave_nf, self.input_chave_nf)
        ef.addRow("Observação:", self.txt_obs)
        layout.addWidget(edit_box)

        self._atualizar_visibilidade_nfe()

        lbl_itens = QLabel("Itens do pedido")
        lbl_itens.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 13px;")
        layout.addWidget(lbl_itens)

        itens = self._normalizar_itens()
        self.tbl_itens = QTableWidget(len(itens), 5)
        self.tbl_itens.setHorizontalHeaderLabels(
            ["Produto / SKU", "Descrição", "Qtd.", "Unitário", "Subtotal"]
        )
        self.tbl_itens.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (0, 2, 3, 4):
            self.tbl_itens.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tbl_itens.setEditTriggers(QTableWidget.NoEditTriggers)

        for r, it in enumerate(itens):
            it_qtd = QTableWidgetItem(str(it["qtd"]))
            it_qtd.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_unit = QTableWidgetItem(_fmt_brl(it["unit"]))
            it_unit.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_sub = QTableWidgetItem(_fmt_brl(it["sub"]))
            it_sub.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

            self.tbl_itens.setItem(r, 0, QTableWidgetItem(it["sku"]))
            self.tbl_itens.setItem(r, 1, QTableWidgetItem(it["desc"]))
            self.tbl_itens.setItem(r, 2, it_qtd)
            self.tbl_itens.setItem(r, 3, it_unit)
            self.tbl_itens.setItem(r, 4, it_sub)

        layout.addWidget(self.tbl_itens, 1)

        btns = QHBoxLayout()
        btn_pdf = QPushButton("Imprimir pedido (PDF)")
        btn_pdf.setCursor(QCursor(Qt.PointingHandCursor))
        btn_pdf.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY_LIGHT};
                color: {COLOR_PRIMARY};
                border: 1px solid #C7D2FE;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: 700;
            }}
            QPushButton:hover {{ background-color: #D1D9FF; }}
        """
        )
        btn_pdf.clicked.connect(self._imprimir_pdf)
        btns.addWidget(btn_pdf)

        btns.addStretch()

        if self._pode_editar:
            btn_salvar = QPushButton("Guardar alterações")
            btn_salvar.setCursor(QCursor(Qt.PointingHandCursor))
            btn_salvar.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {COLOR_PRIMARY};
                    color: {COLOR_WHITE};
                    border: none;
                    border-radius: 8px;
                    padding: 8px 16px;
                    font-weight: 600;
                }}
                QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
            """
            )
            btn_salvar.clicked.connect(self._salvar)
            btns.addWidget(btn_salvar)

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(self.reject)
        btns.addWidget(btn_fechar)
        layout.addLayout(btns)

    def _atualizar_visibilidade_nfe(self):
        status_sel = _norm_status(self.combo_status.currentData())
        chave_existente = _somente_digitos(self.input_chave_nf.text())
        exige_nfe = status_sel in STATUS_EXIGE_NFE
        mostrar = exige_nfe or bool(chave_existente)
        self.lbl_chave_nf.setVisible(mostrar)
        self.input_chave_nf.setVisible(mostrar)
        if exige_nfe and self._pode_editar and not chave_existente:
            self.input_chave_nf.setFocus()

    def _salvar(self):
        pid = self._pedido.get("id")
        if pid is None:
            QMessageBox.warning(self, "Sem ID", "Pedido sem identificador para atualização.")
            return

        status_alvo = _norm_status(self.combo_status.currentData())
        chave_nf = _somente_digitos(self.input_chave_nf.text())
        self.input_chave_nf.setText(chave_nf)

        if status_alvo in STATUS_EXIGE_NFE and len(chave_nf) != 44:
            self._atualizar_visibilidade_nfe()
            QMessageBox.warning(
                self,
                "Chave da NF-e obrigatória",
                f"Informe a chave da NF-e com exatamente 44 dígitos para marcar o pedido como {status_alvo}.",
            )
            self.input_chave_nf.setFocus()
            return

        if chave_nf and len(chave_nf) != 44:
            QMessageBox.warning(
                self,
                "Chave da NF-e inválida",
                "A chave da NF-e deve conter exatamente 44 dígitos.",
            )
            self.input_chave_nf.setFocus()
            return

        payload = {
            "status": status_alvo,
            "obs": self.txt_obs.toPlainText().strip(),
        }
        if chave_nf or status_alvo in STATUS_EXIGE_NFE:
            payload["chave_nf"] = chave_nf

        cfg = self._ctx()
        url_item = f"{cfg['url'].rstrip('/')}/{pid}/"
        try:
            resp = requests.patch(url_item, headers=cfg["headers"], json=payload, timeout=6)
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao atualizar pedido: {exc}")
            return

        if resp.status_code in (200, 204):
            self.alterado = True
            self._pedido["status"] = status_alvo
            self._pedido["obs"] = payload["obs"]
            if "chave_nf" in payload:
                self._pedido["chave_nf"] = chave_nf
            QMessageBox.information(self, "Sucesso", "Pedido atualizado com sucesso.")
            self.accept()
            return

        QMessageBox.warning(self, "Erro ao atualizar", f"HTTP {resp.status_code}: {resp.text}")

    def _resolver_logo_pixmap(self) -> QPixmap | None:
        base_dir = Path(__file__).resolve().parent
        for rel in ("../img/logo_dusono.png", "img/logo_dusono.png", "../img/logo_dusono"):
            for root in (base_dir, base_dir.parent, Path.cwd()):
                cand = (root / rel).resolve()
                if cand.exists():
                    pm = QPixmap(str(cand))
                    if not pm.isNull():
                        return pm
        return None

    def _imprimir_pdf(self):
        num = str(self._pedido.get("numero") or self._pedido.get("id") or "pedido").replace("/", "-")
        caminho, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar PDF do Pedido",
            f"Pedido_{num}.pdf",
            "Arquivos PDF (*.pdf)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"

        try:
            printer = QPrinter(QPrinter.ScreenResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(caminho)
            page_layout = QPageLayout(
                QPageSize(QPageSize.A4),
                QPageLayout.Portrait,
                QMarginsF(10, 10, 10, 10),
                QPageLayout.Millimeter,
            )
            printer.setPageLayout(page_layout)

            painter = QPainter(printer)
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setRenderHint(QPainter.TextAntialiasing, True)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

            page_rect = printer.pageRect(QPrinter.DevicePixel)
            w = float(page_rect.width())
            h = float(page_rect.height())
            navy = QColor("#1B2380")
            slate = QColor("#1E293B")
            muted = QColor("#64748B")
            border = QColor("#CBD5E1")
            soft_bg = QColor("#F8FAFC")
            indigo_bg = QColor("#E8EAF6")

            p = self._pedido
            loja = str(p.get("loja_nome") or "—")
            cnpj = str(p.get("parceiro_cnpj") or "—")
            status = _norm_status(self.combo_status.currentData() or p.get("status"))
            chave_nf = _somente_digitos(self.input_chave_nf.text() or str(p.get("chave_nf") or ""))
            dia_criacao = _fmt_data_br(p.get("dia_criacao"))
            criado_em = _fmt_dt_br(p.get("criado_em"))
            atualizado_em = _fmt_dt_br(p.get("atualizado_em"))
            obs = (self.txt_obs.toPlainText().strip() or str(p.get("obs") or "")).strip()
            total_geral = _fmt_brl(p.get("total_congelado", 0))
            emitido_em = QDateTime.currentDateTime().toString("dd/MM/yyyy HH:mm")

            hdr_rect = QRectF(0, 0, w, 92)
            painter.setPen(Qt.NoPen)
            painter.setBrush(navy)
            painter.drawRoundedRect(hdr_rect, 8, 8)

            logo = self._resolver_logo_pixmap()
            if logo is not None:
                scaled = logo.scaledToHeight(56, Qt.SmoothTransformation)
                bg_logo = QRectF(
                    18,
                    (92 - scaled.height()) / 2 - 4,
                    scaled.width() + 14,
                    scaled.height() + 8,
                )
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawRoundedRect(bg_logo, 6, 6)
                painter.drawPixmap(int(bg_logo.left() + 7), int(bg_logo.top() + 4), scaled)
            else:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Segoe UI", 20, QFont.Bold))
                painter.drawText(QRectF(20, 18, 260, 34), Qt.AlignLeft, "Du'sono")
                painter.setFont(QFont("Segoe UI", 9))
                painter.drawText(QRectF(20, 54, 260, 20), Qt.AlignLeft, "COLCHÕES E ESTOFADOS")

            painter.setPen(QColor("#C7D2FE"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Bold))
            painter.drawText(QRectF(w - 280, 14, 262, 18), Qt.AlignRight, "ESPELHO DE PEDIDO")
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 16, QFont.Bold))
            painter.drawText(QRectF(w - 280, 34, 262, 28), Qt.AlignRight, f"#{num}")
            painter.setPen(QColor("#E2E8F0"))
            painter.setFont(QFont("Segoe UI", 8.5))
            painter.drawText(QRectF(w - 280, 64, 262, 18), Qt.AlignRight, f"Emitido em {emitido_em}")

            y = 108
            info_rect = QRectF(0, y, w, 114 if chave_nf else 96)
            painter.setBrush(soft_bg)
            painter.setPen(QPen(border, 1))
            painter.drawRoundedRect(info_rect, 8, 8)

            painter.setPen(muted)
            painter.setFont(QFont("Segoe UI", 8, QFont.Bold))
            painter.drawText(QRectF(16, y + 12, 340, 16), Qt.AlignLeft, "PARCEIRO / LOJA")
            painter.setPen(slate)
            painter.setFont(QFont("Segoe UI", 13, QFont.Bold))
            painter.drawText(QRectF(16, y + 30, 380, 24), Qt.AlignLeft, loja)
            painter.setPen(muted)
            painter.setFont(QFont("Segoe UI", 9.5))
            painter.drawText(QRectF(16, y + 58, 380, 22), Qt.AlignLeft, f"CNPJ: {cnpj}")
            if chave_nf:
                painter.setPen(navy)
                painter.setFont(QFont("Segoe UI", 8.5, QFont.Bold))
                painter.drawText(QRectF(16, y + 84, w - 260, 20), Qt.AlignLeft, f"NF-e: {chave_nf}")

            if status == "Cancelado":
                badge_bg, badge_fg = QColor("#FEE2E2"), QColor("#B91C1C")
            elif status in ("Faturado", "Em rota", "Entregue"):
                badge_bg, badge_fg = QColor("#DCFCE7"), QColor("#15803D")
            else:
                badge_bg, badge_fg = QColor("#FEF3C7"), QColor("#B45309")

            badge_rect = QRectF(w - 186, y + 12, 170, 24)
            painter.setPen(Qt.NoPen)
            painter.setBrush(badge_bg)
            painter.drawRoundedRect(badge_rect, 5, 5)
            painter.setPen(badge_fg)
            painter.setFont(QFont("Segoe UI", 8.5, QFont.Bold))
            painter.drawText(badge_rect, Qt.AlignCenter, f"STATUS: {status.upper()}")

            painter.setPen(slate)
            painter.setFont(QFont("Segoe UI", 8.5))
            painter.drawText(
                QRectF(w - 260, y + 43, 244, 16), Qt.AlignRight, f"Dia criação: {dia_criacao}"
            )
            painter.drawText(
                QRectF(w - 260, y + 60, 244, 16), Qt.AlignRight, f"Criado em: {criado_em}"
            )
            painter.drawText(
                QRectF(w - 260, y + 77, 244, 16), Qt.AlignRight, f"Atualizado em: {atualizado_em}"
            )

            y = 242 if chave_nf else 224
            painter.setPen(navy)
            painter.setFont(QFont("Segoe UI", 10, QFont.Bold))
            painter.drawText(QRectF(0, y, w, 20), Qt.AlignLeft, "ITENS DO PEDIDO")
            y += 24

            cols = [
                ("#", 0.06, Qt.AlignCenter),
                ("SKU", 0.14, Qt.AlignLeft),
                ("DESCRIÇÃO", 0.38, Qt.AlignLeft),
                ("QTD.", 0.10, Qt.AlignRight),
                ("UNITÁRIO", 0.16, Qt.AlignRight),
                ("SUBTOTAL", 0.16, Qt.AlignRight),
            ]
            row_h = 28.0
            x_cursor = 0.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(navy)
            painter.drawRect(QRectF(0, y, w, row_h))
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 8.5, QFont.Bold))
            for titulo, frac, align in cols:
                cw = w * frac
                painter.drawText(
                    QRectF(x_cursor + 6, y, cw - 12, row_h), align | Qt.AlignVCenter, titulo
                )
                x_cursor += cw
            y += row_h

            itens = self._normalizar_itens()
            painter.setFont(QFont("Segoe UI", 9))
            for idx, it in enumerate(itens, start=1):
                if y + row_h > h - 170:
                    printer.newPage()
                    y = 20
                bg = QColor("#FFFFFF") if idx % 2 else soft_bg
                painter.setPen(QPen(QColor("#E2E8F0"), 0.8))
                painter.setBrush(bg)
                painter.drawRect(QRectF(0, y, w, row_h))

                vals = [
                    str(idx),
                    it["sku"],
                    it["desc"],
                    str(it["qtd"]),
                    _fmt_brl(it["unit"]),
                    _fmt_brl(it["sub"]),
                ]
                x_cursor = 0.0
                for c_idx, (_, frac, align) in enumerate(cols):
                    cw = w * frac
                    painter.setPen(navy if c_idx == 5 else slate)
                    f = QFont("Segoe UI", 9, QFont.Bold if c_idx in (1, 5) else QFont.Normal)
                    painter.setFont(f)
                    painter.drawText(
                        QRectF(x_cursor + 6, y, cw - 12, row_h), align | Qt.AlignVCenter, vals[c_idx]
                    )
                    x_cursor += cw
                y += row_h

            y += 14
            tot_rect = QRectF(w * 0.56, y, w * 0.44, 62)
            painter.setPen(QPen(QColor("#C7D2FE"), 1.2))
            painter.setBrush(indigo_bg)
            painter.drawRoundedRect(tot_rect, 8, 8)
            painter.setPen(navy)
            painter.setFont(QFont("Segoe UI", 8.5, QFont.Bold))
            painter.drawText(
                QRectF(tot_rect.left() + 14, y + 8, tot_rect.width() - 28, 18),
                Qt.AlignRight,
                "TOTAL CONGELADO",
            )
            painter.setFont(QFont("Segoe UI", 15, QFont.Bold))
            painter.drawText(
                QRectF(tot_rect.left() + 14, y + 28, tot_rect.width() - 28, 28),
                Qt.AlignRight,
                total_geral,
            )

            y += 78
            obs_rect = QRectF(0, y, w, 64)
            painter.setPen(QPen(border, 1))
            painter.setBrush(soft_bg)
            painter.drawRoundedRect(obs_rect, 6, 6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(navy)
            painter.drawRect(QRectF(0, y, 5, 64))
            painter.setPen(navy)
            painter.setFont(QFont("Segoe UI", 8.5, QFont.Bold))
            painter.drawText(QRectF(16, y + 8, w - 32, 16), Qt.AlignLeft, "OBSERVAÇÕES")
            painter.setPen(slate)
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                QRectF(16, y + 26, w - 32, 32),
                Qt.AlignLeft | Qt.TextWordWrap,
                obs or "Sem observações registradas.",
            )

            y_sig = max(y + 105, h - 42)
            painter.setPen(QPen(QColor("#94A3B8"), 1))
            painter.drawLine(int(w * 0.04), int(y_sig), int(w * 0.46), int(y_sig))
            painter.drawLine(int(w * 0.54), int(y_sig), int(w * 0.96), int(y_sig))
            painter.setPen(muted)
            painter.setFont(QFont("Segoe UI", 8.5))
            painter.drawText(
                QRectF(w * 0.04, y_sig + 6, w * 0.42, 20),
                Qt.AlignCenter,
                "Du'sono Colchões e Estofados",
            )
            painter.drawText(
                QRectF(w * 0.54, y_sig + 6, w * 0.42, 20),
                Qt.AlignCenter,
                f"Conferência / Recebimento — {loja}",
            )

            painter.end()

            QDesktopServices.openUrl(QUrl.fromLocalFile(caminho))
            QMessageBox.information(
                self, "PDF gerado", f"Pedido exportado com sucesso:\n{caminho}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "Erro ao gerar PDF", f"Não foi possível gerar o PDF: {exc}")


class AdminPedidosPage(QFrame):
    """Tela administrativa de acompanhamento e gestão de pedidos."""

    def __init__(
        self,
        api_context_getter=None,
        endpoint: str = API_PEDIDOS_ENDPOINT_DEFAULT,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._pode_editar = pode_editar
        self._pedidos: list[dict] = []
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
        lbl_t = QLabel("Administração — Pedidos")
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_s = QLabel("Acompanhamento de pedidos, itens, status e total congelado.")
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_t)
        tit_box.addWidget(lbl_s)
        top.addLayout(tit_box)
        top.addStretch()

        self.btn_detalhes = QPushButton("Ver detalhes / Itens")
        self.btn_detalhes.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_detalhes.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_PRIMARY};
                color: {COLOR_WHITE};
                border: none;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
        """
        )
        self.btn_detalhes.clicked.connect(self._abrir_detalhes)

        self.btn_aprovar = QPushButton("Aprovar")
        self.btn_aprovar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_aprovar.setStyleSheet(
            """
            QPushButton {
                background-color: #ECFDF5;
                color: #15803D;
                border: 1px solid #BBF7D0;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #DCFCE7; }
        """
        )
        self.btn_aprovar.clicked.connect(lambda: self._alterar_status_rapido("Aprovado"))
        self.btn_aprovar.setVisible(self._pode_editar)

        self.btn_cancelar = QPushButton("Cancelar pedido")
        self.btn_cancelar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_cancelar.setStyleSheet(
            """
            QPushButton {
                background-color: #FEF2F2;
                color: #B91C1C;
                border: 1px solid #FECACA;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #FEE2E2; }
        """
        )
        self.btn_cancelar.clicked.connect(lambda: self._alterar_status_rapido("Cancelado"))
        self.btn_cancelar.setVisible(self._pode_editar)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(
            f"""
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
        """
        )
        btn_atualizar.clicked.connect(self.carregar_dados)

        top.addWidget(self.btn_detalhes)
        top.addWidget(self.btn_aprovar)
        top.addWidget(self.btn_cancelar)
        top.addWidget(btn_atualizar)
        layout.addLayout(top)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.lbl_kpi_qtd = self._make_kpi(kpi_row, "PEDIDOS", "0", "#F1F5F9", COLOR_PRIMARY)
        self.lbl_kpi_criados = self._make_kpi(kpi_row, "CRIADOS / ANÁLISE", "0", "#FFFBEB", "#B45309")
        self.lbl_kpi_aprov = self._make_kpi(
            kpi_row, "APROVADOS / FAT.", "0", "#ECFDF5", "#15803D"
        )
        self.lbl_kpi_total = self._make_kpi(
            kpi_row, "TOTAL CONGELADO", "R$ 0,00", COLOR_PRIMARY_LIGHT, COLOR_PRIMARY
        )
        layout.addLayout(kpi_row)

        f_row = QHBoxLayout()
        f_row.setSpacing(10)

        self.input_busca = QLineEdit()
        self.input_busca.setPlaceholderText("Pesquisar por número, CNPJ, loja ou obs...")
        self.input_busca.textChanged.connect(self._aplicar_filtro_local)
        f_row.addWidget(self.input_busca, 1)

        self.combo_status = QComboBox()
        self.combo_status.addItem("Todos os status", "")
        for st in STATUS_EDITAVEIS:
            self.combo_status.addItem(st, st)
        self.combo_status.currentIndexChanged.connect(self.carregar_dados)
        f_row.addWidget(self.combo_status)

        self.chk_data = QCheckBox("Filtrar dia:")
        self.chk_data.toggled.connect(self.carregar_dados)
        self.date_filtro = QDateEdit(QDate.currentDate())
        self.date_filtro.setCalendarPopup(True)
        self.date_filtro.setDisplayFormat("dd/MM/yyyy")
        self.date_filtro.dateChanged.connect(
            lambda _: self.carregar_dados() if self.chk_data.isChecked() else None
        )
        f_row.addWidget(self.chk_data)
        f_row.addWidget(self.date_filtro)

        self.lbl_status = QLabel(f"Endpoint: {self._endpoint}")
        self.lbl_status.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        f_row.addWidget(self.lbl_status)
        layout.addLayout(f_row)

        self.tabela = QTableWidget(0, 7)
        self.tabela.setHorizontalHeaderLabels(
            ["Número", "CNPJ Parceiro", "Loja", "Status", "Total congelado", "Dia criação", "Obs"]
        )
        for c in (0, 1, 3, 4, 5):
            self.tabela.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tabela.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self.tabela.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabela.setSelectionMode(QTableWidget.SingleSelection)
        self.tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.doubleClicked.connect(lambda _: self._abrir_detalhes())
        layout.addWidget(self.tabela, 1)

    def _make_kpi(self, parent_layout, titulo: str, valor: str, bg: str, fg: str) -> QLabel:
        card = QFrame()
        card.setStyleSheet(f"QFrame {{ background-color: {bg}; border-radius: 10px; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet("color: #64748B; font-size: 10px; font-weight: 700;")
        lbl_v = QLabel(valor)
        lbl_v.setStyleSheet(f"color: {fg}; font-size: 18px; font-weight: 800;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_v)
        parent_layout.addWidget(card, 1)
        return lbl_v

    def carregar_dados(self):
        cfg = self._ctx()
        params = {}
        st = self.combo_status.currentData()
        if st:
            params["status"] = st
        if self.chk_data.isChecked():
            params["dia_criacao"] = self.date_filtro.date().toString("yyyy-MM-dd")

        try:
            resp = requests.get(cfg["url"], headers=cfg["headers"], params=params, timeout=6)
            if resp.status_code != 200:
                self.lbl_status.setText(f"{self._endpoint} — HTTP {resp.status_code}")
                self._pedidos = []
                self._renderizar([])
                return
            self._pedidos = _extrair_lista(resp.json())
        except Exception as exc:
            self.lbl_status.setText(f"{self._endpoint} — Erro: {exc}")
            self._pedidos = []
            self._renderizar([])
            return

        self._aplicar_filtro_local()

    def _aplicar_filtro_local(self):
        termo = self.input_busca.text().strip().lower()
        if not termo:
            filtrados = self._pedidos
        else:
            filtrados = [
                p
                for p in self._pedidos
                if termo in str(p.get("numero", "")).lower()
                or termo in str(p.get("parceiro_cnpj", "")).lower()
                or termo in str(p.get("loja_nome", "")).lower()
                or termo in str(p.get("obs", "")).lower()
            ]
        self._renderizar(filtrados)

    def _renderizar(self, lista: list[dict]):
        self.tabela.setRowCount(len(lista))
        total_geral = 0.0
        criados = 0
        aprov_fat = 0

        for r, p in enumerate(lista):
            status = _norm_status(p.get("status"))
            total = _to_float(p.get("total_congelado"), 0.0)
            total_geral += total
            if status in ("Criado", "Em análise"):
                criados += 1
            elif status in ("Aprovado", "Faturado", "Em rota", "Entregue"):
                aprov_fat += 1

            it_num = QTableWidgetItem(str(p.get("numero") or p.get("id") or "—"))
            it_num.setData(Qt.UserRole, p)
            it_cnpj = QTableWidgetItem(str(p.get("parceiro_cnpj") or "—"))
            it_loja = QTableWidgetItem(str(p.get("loja_nome") or "—"))
            it_st = QTableWidgetItem(status)
            if status == "Cancelado":
                it_st.setForeground(QColor("#B91C1C"))
            elif status in ("Aprovado", "Faturado", "Em rota", "Entregue"):
                it_st.setForeground(QColor("#15803D"))
            else:
                it_st.setForeground(QColor("#B45309"))

            it_tot = QTableWidgetItem(_fmt_brl(total))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_dia = QTableWidgetItem(_fmt_data_br(p.get("dia_criacao")))
            it_obs = QTableWidgetItem(str(p.get("obs") or "—"))

            self.tabela.setItem(r, 0, it_num)
            self.tabela.setItem(r, 1, it_cnpj)
            self.tabela.setItem(r, 2, it_loja)
            self.tabela.setItem(r, 3, it_st)
            self.tabela.setItem(r, 4, it_tot)
            self.tabela.setItem(r, 5, it_dia)
            self.tabela.setItem(r, 6, it_obs)

        self.lbl_kpi_qtd.setText(str(len(lista)))
        self.lbl_kpi_criados.setText(str(criados))
        self.lbl_kpi_aprov.setText(str(aprov_fat))
        self.lbl_kpi_total.setText(_fmt_brl(total_geral))
        self.lbl_status.setText(f"{self._endpoint} — {len(lista)} pedido(s)")

    def _pedido_selecionado(self) -> dict | None:
        row = self.tabela.currentRow()
        if row < 0:
            QMessageBox.information(self, "Selecione um pedido", "Selecione um pedido na tabela.")
            return None
        it = self.tabela.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def _abrir_detalhes(self):
        p = self._pedido_selecionado()
        if not p:
            return
        dlg = PedidoDetalheDialog(
            p,
            self._api_context_getter,
            self._endpoint,
            pode_editar=self._pode_editar,
            parent=self,
        )
        dlg.exec()
        if dlg.alterado:
            self.carregar_dados()

    def _alterar_status_rapido(self, novo_status: str):
        if not self._pode_editar:
            return
        p = self._pedido_selecionado()
        if not p:
            return
        pid = p.get("id")
        if pid is None:
            QMessageBox.warning(self, "Sem ID", "Pedido sem identificador.")
            return

        status_alvo = _norm_status(novo_status)
        if status_alvo == "Cancelado":
            resp_q = QMessageBox.question(
                self,
                "Cancelar pedido",
                f"Deseja realmente cancelar o pedido {p.get('numero') or pid}?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if resp_q != QMessageBox.Yes:
                return

        cfg = self._ctx()
        url_item = f"{cfg['url'].rstrip('/')}/{pid}/"
        try:
            resp = requests.patch(
                url_item,
                headers=cfg["headers"],
                json={"status": status_alvo},
                timeout=6,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao alterar status: {exc}")
            return

        if resp.status_code in (200, 204):
            self.carregar_dados()
            return

        QMessageBox.warning(
            self, "Erro ao alterar status", f"HTTP {resp.status_code}: {resp.text}"
        )
