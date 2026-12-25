import math
import os
import re
from urllib.parse import urljoin
import requests
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

# --- IDENTIDADE VISUAL DU'SONO ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_BG_SOFT = "#F1F5F9"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#E2E8F0"
COLOR_GREEN = "#00A650"
COLOR_AMBER = "#B45309"
COLOR_RED = "#B91C1C"

API_BASE_URL_DEFAULT = os.getenv("DUSONO_API_BASE_URL", "http://127.0.0.1:8000")
API_ESTOQUES_ENDPOINT_DEFAULT = os.getenv("DUSONO_API_ESTOQUES_ENDPOINT", "/api/v1/estoques")
API_PARCEIROS_ENDPOINT_DEFAULT = os.getenv("DUSONO_API_PARCEIROS_ENDPOINT", "/api/v1/parceiros")

CARDS_POR_PAGINA = 12
COLUNAS_GRID = 3


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _formatar_cnpj(cnpj: str) -> str:
    d = _somente_digitos(cnpj)
    if len(d) != 14:
        return cnpj or "—"
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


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


def _periodo_padrao() -> str:
    from datetime import datetime

    agora = datetime.now()
    return f"{agora.month:02d}/{agora.year:04d}"


def _resumir_acerto(cnpj: str, nome_loja: str, dados: dict) -> dict:
    itens = dados.get("itens") if isinstance(dados.get("itens"), list) else []
    itens_validos = [i for i in itens if isinstance(i, dict)]

    total_pedido = sum(int(i.get("qtd_pedida") or 0) for i in itens_validos)
    total_contado = sum(int(i.get("qtd_contada") or 0) for i in itens_validos)
    total_vendido = sum(int(i.get("qtd_vendida") or 0) for i in itens_validos)

    if total_vendido == 0 and itens_validos:
        total_vendido = sum(
            max(0, int(i.get("qtd_pedida") or 0) - int(i.get("qtd_contada") or 0))
            for i in itens_validos
        )

    saldo_estoque = total_contado if total_contado > 0 else max(0, total_pedido - total_vendido)
    valor_acerto = _to_float(dados.get("total_acerto"), 0.0)
    if valor_acerto == 0.0 and itens_validos:
        valor_acerto = sum(
            _to_float(i.get("valor_acerto"), _to_float(i.get("preco_acerto")) * max(0, int(i.get("qtd_vendida") or 0)))
            for i in itens_validos
        )

    status_txt = str(dados.get("status") or "Aberto").strip()
    uso_credito = valor_acerto > 0.0 or total_vendido > 0

    return {
        "cnpj": _somente_digitos(cnpj),
        "cnpj_fmt": _formatar_cnpj(cnpj),
        "nome_loja": nome_loja or f"Parceiro {_formatar_cnpj(cnpj)}",
        "periodo": str(dados.get("periodo") or _periodo_padrao()),
        "status": status_txt,
        "falta_fechar": status_txt.lower() != "fechado",
        "fechado_em": dados.get("fechado_em"),
        "total_acerto": round(valor_acerto, 2),
        "uso_credito": uso_credito,
        "total_pedido": total_pedido,
        "total_contado": total_contado,
        "total_vendido": total_vendido,
        "saldo_estoque": saldo_estoque,
        "itens": itens_validos,
    }


class AcertoDetalheDialog(QDialog):
    """Modal com os itens do acerto de estoque e ação de fechamento."""

    def __init__(
        self,
        resumo: dict,
        api_context_getter,
        endpoint_base: str,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self._resumo = resumo
        self._api_context_getter = api_context_getter
        self._endpoint_base = endpoint_base.rstrip("/")
        self._pode_editar = pode_editar
        self.alterado = False

        self.setWindowTitle(f"Acerto de Estoque — {resumo['nome_loja']} ({resumo['periodo']})")
        self.resize(780, 480)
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
        return {"base_url": base_url, "headers": headers}

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        top = QHBoxLayout()
        info = QVBoxLayout()
        lbl_t = QLabel(self._resumo["nome_loja"])
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 17px; font-weight: 800;")
        lbl_s = QLabel(
            f"CNPJ: {self._resumo['cnpj_fmt']}  •  Período: {self._resumo['periodo']}  •  "
            f"Status: {self._resumo['status']}"
        )
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")
        info.addWidget(lbl_t)
        info.addWidget(lbl_s)
        top.addLayout(info)
        top.addStretch()

        lbl_val = QLabel(_fmt_brl(self._resumo["total_acerto"]))
        lbl_val.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 18px; font-weight: 800;")
        top.addWidget(lbl_val)
        lay.addLayout(top)

        itens = self._resumo["itens"]
        tabela = QTableWidget(len(itens), 6)
        tabela.setHorizontalHeaderLabels(
            ["Código", "Descrição", "Pedido", "Contado", "Vendido", "Valor acerto"]
        )
        tabela.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for col in (2, 3, 4, 5):
            tabela.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        tabela.setAlternatingRowColors(True)

        for r, it in enumerate(itens):
            tabela.setItem(r, 0, QTableWidgetItem(str(it.get("codigo") or "")))
            tabela.setItem(r, 1, QTableWidgetItem(str(it.get("descricao") or "")))
            tabela.setItem(r, 2, QTableWidgetItem(str(it.get("qtd_pedida") or 0)))
            tabela.setItem(r, 3, QTableWidgetItem(str(it.get("qtd_contada") or 0)))
            tabela.setItem(r, 4, QTableWidgetItem(str(it.get("qtd_vendida") or 0)))
            tabela.setItem(r, 5, QTableWidgetItem(_fmt_brl(it.get("valor_acerto", 0))))
        lay.addWidget(tabela, 1)

        btns = QHBoxLayout()
        btns.addStretch()

        if self._pode_editar and self._resumo["falta_fechar"]:
            btn_fechar_acerto = QPushButton("Fechar acerto e virar saldo")
            btn_fechar_acerto.setCursor(QCursor(Qt.PointingHandCursor))
            btn_fechar_acerto.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {COLOR_PRIMARY};
                    color: {COLOR_WHITE};
                    border: none;
                    border-radius: 8px;
                    padding: 8px 16px;
                    font-weight: 700;
                }}
                QPushButton:hover {{ background-color: {COLOR_PRIMARY_HOVER}; }}
                """
            )
            btn_fechar_acerto.clicked.connect(self._fechar_acerto)
            btns.addWidget(btn_fechar_acerto)

        btn_ok = QPushButton("Fechar")
        btn_ok.clicked.connect(self.reject)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)

    def _fechar_acerto(self):
        resp_q = QMessageBox.question(
            self,
            "Confirmar fechamento",
            f"Fechar o acerto de {self._resumo['nome_loja']} ({self._resumo['periodo']}) "
            "e virar o saldo para o próximo mês?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp_q != QMessageBox.Yes:
            return

        cfg = self._ctx()
        url = urljoin(cfg["base_url"].rstrip("/") + "/", f"{self._endpoint_base.lstrip('/')}/acerto/fechar/")
        payload = {
            "cnpj": self._resumo["cnpj"],
            "periodo": self._resumo["periodo"],
        }
        try:
            resp = requests.post(url, headers=cfg["headers"], json=payload, timeout=10)
        except Exception as exc:
            QMessageBox.warning(self, "Falha na API", f"Erro ao fechar acerto: {exc}")
            return

        if resp.status_code in (200, 201):
            self.alterado = True
            QMessageBox.information(self, "Acerto fechado", "Acerto fechado e saldo virado com sucesso.")
            self.accept()
            return

        QMessageBox.warning(self, "Erro ao fechar", f"HTTP {resp.status_code}: {resp.text}")


class EstoqueCard(QFrame):
    """Card resumo de estoque, uso de crédito e fechamento mensal por parceiro."""

    def __init__(self, resumo: dict, on_click, parent=None):
        super().__init__(parent)
        self._resumo = resumo
        self._on_click = on_click
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setObjectName("estoqueCard")
        self.setMinimumHeight(185)
        self.setStyleSheet(
            f"""
            QFrame#estoqueCard {{
                background-color: {COLOR_WHITE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 12px;
            }}
            QFrame#estoqueCard:hover {{
                border: 1.5px solid {COLOR_PRIMARY};
                background-color: #FAFBFF;
            }}
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        # Linha 1: Nome + badge de fechamento
        top = QHBoxLayout()
        lbl_nome = QLabel(resumo["nome_loja"])
        lbl_nome.setWordWrap(True)
        lbl_nome.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 14px; font-weight: 800; border: none;")

        if resumo["falta_fechar"]:
            badge_txt = "FALTA FECHAR"
            badge_css = (
                "background-color: #FEF3C7; color: #B45309; font-size: 10px; "
                "font-weight: 800; padding: 3px 8px; border-radius: 5px; border: none;"
            )
        else:
            badge_txt = "FECHADO"
            badge_css = (
                "background-color: #DCFCE7; color: #15803D; font-size: 10px; "
                "font-weight: 800; padding: 3px 8px; border-radius: 5px; border: none;"
            )
        lbl_badge = QLabel(badge_txt)
        lbl_badge.setStyleSheet(badge_css)
        top.addWidget(lbl_nome, 1)
        top.addWidget(lbl_badge)
        lay.addLayout(top)

        lbl_cnpj = QLabel(f"CNPJ: {resumo['cnpj_fmt']}  •  Período: {resumo['periodo']}")
        lbl_cnpj.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; border: none;")
        lay.addWidget(lbl_cnpj)

        # Métricas principais
        mid = QHBoxLayout()
        mid.setSpacing(12)

        est_box = QVBoxLayout()
        lbl_est_t = QLabel("Saldo estoque")
        lbl_est_t.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 10px; border: none;")
        cor_est = COLOR_GREEN if resumo["saldo_estoque"] > 0 else COLOR_RED
        lbl_est_v = QLabel(str(resumo["saldo_estoque"]))
        lbl_est_v.setStyleSheet(f"color: {cor_est}; font-size: 18px; font-weight: 800; border: none;")
        est_box.addWidget(lbl_est_t)
        est_box.addWidget(lbl_est_v)

        cred_box = QVBoxLayout()
        lbl_cred_t = QLabel("Uso de crédito / acerto")
        lbl_cred_t.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 10px; border: none;")
        lbl_cred_v = QLabel(_fmt_brl(resumo["total_acerto"]))
        lbl_cred_v.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 18px; font-weight: 800; border: none;")
        cred_box.addWidget(lbl_cred_t)
        cred_box.addWidget(lbl_cred_v)

        mid.addLayout(est_box)
        mid.addStretch()
        mid.addLayout(cred_box)
        lay.addLayout(mid)

        lay.addStretch()

        # Rodapé
        foot = QHBoxLayout()
        uso_txt = "Crédito em uso" if resumo["uso_credito"] else "Sem uso de crédito"
        uso_cor = COLOR_PRIMARY if resumo["uso_credito"] else COLOR_TEXT_MUTED
        lbl_uso = QLabel(uso_txt)
        lbl_uso.setStyleSheet(f"color: {uso_cor}; font-size: 11px; font-weight: 700; border: none;")

        lbl_itens = QLabel(f"{len(resumo['itens'])} item(ns)  •  Vendidos: {resumo['total_vendido']}")
        lbl_itens.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; border: none;")

        foot.addWidget(lbl_uso)
        foot.addStretch()
        foot.addWidget(lbl_itens)
        lay.addLayout(foot)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self._on_click):
            self._on_click(self._resumo)
        super().mousePressEvent(event)


class AdminEstoquesPage(QFrame):
    """Tela administrativa de estoques em cards com filtros de estoque, crédito e fechamento."""

    def __init__(
        self,
        api_context_getter=None,
        endpoint: str = API_ESTOQUES_ENDPOINT_DEFAULT,
        pode_editar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self._api_context_getter = api_context_getter
        self._endpoint = endpoint
        self._pode_editar = pode_editar
        self._registros: list[dict] = []
        self._filtrados: list[dict] = []
        self._pagina_atual = 1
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
        return {"base_url": base_url, "headers": headers}

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)

        top = QHBoxLayout()
        tit = QVBoxLayout()
        lbl_t = QLabel("Administração — Estoques & Acertos")
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_s = QLabel("Cards por parceiro com filtros de saldo, uso de crédito e fechamento do mês.")
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit.addWidget(lbl_t)
        tit.addWidget(lbl_s)
        top.addLayout(tit)
        top.addStretch()

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLOR_WHITE};
                color: {COLOR_PRIMARY};
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
            """
        )
        btn_atualizar.clicked.connect(self.carregar_dados)
        top.addWidget(btn_atualizar)
        lay.addLayout(top)

        # Barra de filtros
        f_row = QHBoxLayout()
        f_row.setSpacing(10)

        self.input_periodo = QLineEdit(_periodo_padrao())
        self.input_periodo.setPlaceholderText("MM/AAAA")
        self.input_periodo.setFixedWidth(95)
        self.input_periodo.returnPressed.connect(self.carregar_dados)
        f_row.addWidget(QLabel("Período:"))
        f_row.addWidget(self.input_periodo)

        self.combo_fechamento = QComboBox()
        self.combo_fechamento.addItem("Fechamento: todos", "todos")
        self.combo_fechamento.addItem("Falta fechar no mês", "falta_fechar")
        self.combo_fechamento.addItem("Fechados", "fechado")
        self.combo_fechamento.currentIndexChanged.connect(self._aplicar_filtros_reset)
        f_row.addWidget(self.combo_fechamento)

        self.combo_estoque = QComboBox()
        self.combo_estoque.addItem("Estoque: todos", "todos")
        self.combo_estoque.addItem("Com saldo em estoque", "com_saldo")
        self.combo_estoque.addItem("Sem saldo / zerado", "sem_saldo")
        self.combo_estoque.currentIndexChanged.connect(self._aplicar_filtros_reset)
        f_row.addWidget(self.combo_estoque)

        self.combo_credito = QComboBox()
        self.combo_credito.addItem("Crédito: todos", "todos")
        self.combo_credito.addItem("Com uso de crédito", "com_credito")
        self.combo_credito.addItem("Sem uso de crédito", "sem_credito")
        self.combo_credito.currentIndexChanged.connect(self._aplicar_filtros_reset)
        f_row.addWidget(self.combo_credito)

        self.input_busca = QLineEdit()
        self.input_busca.setPlaceholderText("Buscar loja, CNPJ ou SKU...")
        self.input_busca.textChanged.connect(self._aplicar_filtros_reset)
        f_row.addWidget(self.input_busca, 1)

        self.lbl_resumo = QLabel("0 loja(s)")
        self.lbl_resumo.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-weight: 600;")
        f_row.addWidget(self.lbl_resumo)
        lay.addLayout(f_row)

        # Grid rolável de cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: transparent; }")

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 2, 4)
        self.grid_layout.setSpacing(14)
        self.scroll.setWidget(self.grid_container)
        lay.addWidget(self.scroll, 1)

        # Paginação
        pag = QHBoxLayout()
        self.btn_ant = QPushButton("← Anterior")
        self.btn_ant.clicked.connect(self._pagina_anterior)
        self.lbl_pag = QLabel("Página 1 de 1")
        self.lbl_pag.setStyleSheet(f"color: {COLOR_PRIMARY}; font-weight: 700; font-size: 12px;")
        self.btn_prox = QPushButton("Próxima →")
        self.btn_prox.clicked.connect(self._proxima_pagina)

        pag.addStretch()
        pag.addWidget(self.btn_ant)
        pag.addWidget(self.lbl_pag)
        pag.addWidget(self.btn_prox)
        pag.addStretch()
        lay.addLayout(pag)

    def _buscar_parceiros(self, cfg: dict) -> list[dict]:
        url = urljoin(cfg["base_url"].rstrip("/") + "/", API_PARCEIROS_ENDPOINT_DEFAULT.lstrip("/"))
        try:
            resp = requests.get(url, headers=cfg["headers"], timeout=6)
            if resp.status_code != 200:
                return []
            payload = resp.json()
            if isinstance(payload, dict):
                brutos = payload.get("resultados") or payload.get("results") or payload.get("parceiros") or []
            elif isinstance(payload, list):
                brutos = payload
            else:
                brutos = []
            return [p for p in brutos if isinstance(p, dict)]
        except Exception:
            return []

    def carregar_dados(self):
        cfg = self._ctx()
        periodo = (self.input_periodo.text() or "").strip() or _periodo_padrao()
        parceiros = self._buscar_parceiros(cfg)

        alvos: list[tuple[str, str]] = []
        vistos = set()
        for p in parceiros:
            cnpj = _somente_digitos(p.get("cnpj") or "")
            if len(cnpj) == 14 and cnpj not in vistos:
                vistos.add(cnpj)
                nome = (
                    p.get("nome_fantasia")
                    or p.get("nome")
                    or p.get("razao_social")
                    or f"Parceiro {_formatar_cnpj(cnpj)}"
                )
                alvos.append((cnpj, str(nome)))

        base_endpoint = self._endpoint.rstrip("/")
        url_acerto = urljoin(cfg["base_url"].rstrip("/") + "/", f"{base_endpoint.lstrip('/')}/acerto/")

        registros = []
        if alvos:
            for cnpj, nome in alvos:
                try:
                    resp = requests.get(
                        url_acerto,
                        headers=cfg["headers"],
                        params={"cnpj": cnpj, "periodo": periodo},
                        timeout=6,
                    )
                    if resp.status_code == 200 and isinstance(resp.json(), dict):
                        registros.append(_resumir_acerto(cnpj, nome, resp.json()))
                except Exception:
                    continue
        else:
            # Fallback para sessão de parceiro único sem lista de parceiros
            try:
                resp = requests.get(
                    url_acerto,
                    headers=cfg["headers"],
                    params={"periodo": periodo},
                    timeout=6,
                )
                if resp.status_code == 200 and isinstance(resp.json(), dict):
                    dados = resp.json()
                    cnpj_sessao = _somente_digitos(dados.get("parceiro_cnpj") or "")
                    registros.append(_resumir_acerto(cnpj_sessao, "Loja da sessão", dados))
            except Exception:
                pass

        self._registros = registros
        self._aplicar_filtros_reset()

    def _aplicar_filtros_reset(self):
        self._pagina_atual = 1
        self._aplicar_filtros()

    def _aplicar_filtros(self):
        fech_sel = self.combo_fechamento.currentData() or "todos"
        est_sel = self.combo_estoque.currentData() or "todos"
        cred_sel = self.combo_credito.currentData() or "todos"
        termo = self.input_busca.text().strip().lower()

        filtrados = []
        for r in self._registros:
            if fech_sel == "falta_fechar" and not r["falta_fechar"]:
                continue
            if fech_sel == "fechado" and r["falta_fechar"]:
                continue

            if est_sel == "com_saldo" and r["saldo_estoque"] <= 0:
                continue
            if est_sel == "sem_saldo" and r["saldo_estoque"] > 0:
                continue

            if cred_sel == "com_credito" and not r["uso_credito"]:
                continue
            if cred_sel == "sem_credito" and r["uso_credito"]:
                continue

            if termo:
                itens_txt = " ".join(
                    f"{i.get('codigo', '')} {i.get('descricao', '')}" for i in r["itens"]
                )
                alvo = f"{r['nome_loja']} {r['cnpj']} {r['cnpj_fmt']} {itens_txt}".lower()
                if termo not in alvo:
                    continue

            filtrados.append(r)

        self._filtrados = filtrados
        self._renderizar_pagina()

    def _limpar_grid(self):
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _renderizar_pagina(self):
        self._limpar_grid()
        total = len(self._filtrados)
        total_paginas = max(1, math.ceil(total / CARDS_POR_PAGINA))
        self._pagina_atual = max(1, min(self._pagina_atual, total_paginas))

        ini = (self._pagina_atual - 1) * CARDS_POR_PAGINA
        pagina = self._filtrados[ini : ini + CARDS_POR_PAGINA]

        if not pagina:
            lbl = QLabel("Nenhum acerto/estoque encontrado com os filtros atuais.")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 14px; padding: 36px;")
            self.grid_layout.addWidget(lbl, 0, 0, 1, COLUNAS_GRID)
        else:
            for idx, resumo in enumerate(pagina):
                card = EstoqueCard(resumo, on_click=self._abrir_detalhe)
                self.grid_layout.addWidget(card, idx // COLUNAS_GRID, idx % COLUNAS_GRID)
            for c in range(COLUNAS_GRID):
                self.grid_layout.setColumnStretch(c, 1)

        faltam = sum(1 for r in self._filtrados if r["falta_fechar"])
        self.lbl_resumo.setText(f"{total} loja(s) • Falta fechar: {faltam}")
        self.lbl_pag.setText(f"Página {self._pagina_atual} de {total_paginas}")
        self.btn_ant.setEnabled(self._pagina_atual > 1)
        self.btn_prox.setEnabled(self._pagina_atual < total_paginas)
        self.scroll.verticalScrollBar().setValue(0)

    def _pagina_anterior(self):
        if self._pagina_atual > 1:
            self._pagina_atual -= 1
            self._renderizar_pagina()

    def _proxima_pagina(self):
        total_paginas = max(1, math.ceil(len(self._filtrados) / CARDS_POR_PAGINA))
        if self._pagina_atual < total_paginas:
            self._pagina_atual += 1
            self._renderizar_pagina()

    def _abrir_detalhe(self, resumo: dict):
        dlg = AcertoDetalheDialog(
            resumo=resumo,
            api_context_getter=self._api_context_getter,
            endpoint_base=self._endpoint,
            pode_editar=self._pode_editar,
            parent=self,
        )
        dlg.exec()
        if dlg.alterado:
            self.carregar_dados()
