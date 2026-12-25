from __future__ import annotations

import hashlib
import html
import json
import math
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

from PySide6.QtCore import QMarginsF, Qt, Signal, QStringListModel
from PySide6.QtGui import QColor, QCursor, QPageLayout, QPageSize, QPixmap, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox,
    QPushButton, QFrame, QScrollArea, QCompleter, QGridLayout, QDialog,
    QDialogButtonBox, QMessageBox, QFileDialog
)

# --- PALETA ALINHADA AO admin_produtos.pyw / principal.pyw ---
COLOR_PRIMARY = "#1B2380"
COLOR_PRIMARY_HOVER = "#141A63"
COLOR_PRIMARY_LIGHT = "#E8EAF6"
COLOR_BG_SOFT = "#F1F5F9"
COLOR_TEXT = "#1E293B"
COLOR_TEXT_MUTED = "#64748B"
COLOR_BG = "#F4F6FA"
COLOR_WHITE = "#FFFFFF"
COLOR_BORDER = "#E2E8F0"
COLOR_GREEN = "#00A650"

API_BASE_URL_PADRAO = "http://127.0.0.1:8000"
CACHE_IMAGENS_DIR = Path(__file__).resolve().parent / ".cache_imagens_produtos"

COLUNAS_GRID = 5
LINHAS_POR_PAGINA = 4
ITENS_POR_PAGINA = COLUNAS_GRID * LINHAS_POR_PAGINA  # 20 produtos por página

_PIXMAP_CACHE: dict[tuple[str, int, int], QPixmap] = {}
_FALHA_IMAGENS: set[str] = set()


def _parse_preco(item: dict) -> float:
    bruto = item.get("preco") if item.get("preco") is not None else item.get("preco_unitario", 0.0)
    if isinstance(bruto, (int, float)):
        return float(bruto)
    texto = str(bruto).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _normalizar_termo_busca_api(termo: str) -> str:
    texto = (termo or "").strip()
    if " - " in texto:
        codigo, nome = texto.split(" - ", 1)
        codigo = codigo.strip()
        return codigo or nome.strip()
    return texto


def _normalizar_categoria(valor: str | None) -> str:
    limpo = str(valor or "").strip().upper()
    if limpo in ("BROZE", "BRONZE"):
        return "BRONZE"
    if limpo in ("OURO", "PRATA"):
        return limpo
    return "PRATA"


def _normalizar_tipo_nome(valor: str | None) -> str:
    return " ".join(str(valor or "").strip().split())


def _cor_linha_pdf(categoria: str) -> str:
    cat = _normalizar_categoria(categoria)
    if cat == "OURO":
        return "#FFFF00"
    if cat == "PRATA":
        return "#CBD5E1"
    if cat == "BRONZE":
        return "#D9A066"
    return "#FFFFFF"


def _resolver_logo_path() -> Path | None:
    base_dir = Path(__file__).resolve().parent
    candidatos = (
        "../img/logo_dusono.png",
        "../img/logo_dusono.jpg",
        "../img/logo_dusono.jpeg",
        "img/logo_dusono.png",
        "img/logo_dusono.jpg",
    )
    for rel in candidatos:
        for root in (base_dir, base_dir.parent, Path.cwd()):
            cand = (root / rel).resolve()
            if cand.exists():
                return cand
    return None


def _resolver_placeholder_pixmap() -> QPixmap | None:
    base_dir = Path(__file__).resolve().parent
    candidatos = (
        "../img/sem_imagem.png",
        "../img/sem_imagem.jpg",
        "../img/sem_imagem.jpeg",
        "img/sem_imagem.png",
        "img/sem_imagem.jpg",
        "img/sem_imagem.jpeg",
    )
    for rel in candidatos:
        for root in (base_dir, base_dir.parent, Path.cwd()):
            cand = (root / rel).resolve()
            if cand.exists():
                pm = QPixmap(str(cand))
                if not pm.isNull():
                    return pm
    return None


def _fmt_num_brl(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _gerar_html_relatorio_produtos(produtos: list[dict], filtro_resumo: str = "") -> str:
    logo_path = _resolver_logo_path()
    if logo_path is not None:
        logo_html = f'<img src="{logo_path.as_uri()}" height="54" />'
    else:
        logo_html = (
            f'<div style="font-size:24px;font-weight:900;color:{COLOR_PRIMARY};">'
            "Du'sono<br/><span style=\"font-size:9px;font-weight:600;color:#475569;\">"
            "COLCHÕES E ESTOFADOS</span></div>"
        )

    data_emissao = datetime.now().strftime("%d/%m/%Y %H:%M")

    ordem_cat = {"OURO": 0, "PRATA": 1, "BRONZE": 2}
    ordenados = sorted(
        produtos,
        key=lambda p: (
            _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome")).upper(),
            ordem_cat.get(_normalizar_categoria(p.get("categoria")), 9),
            str(p.get("descricao") or p.get("nome") or "").upper(),
            str(p.get("codigo") or "").upper(),
        ),
    )

    grupos: list[tuple[str, list[dict]]] = []
    mapa_grupos: dict[str, list[dict]] = {}
    for p in ordenados:
        tipo_rotulo = _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome")) or "SEM TIPO"
        chave = tipo_rotulo.upper()
        if chave not in mapa_grupos:
            mapa_grupos[chave] = []
            grupos.append((tipo_rotulo.upper(), mapa_grupos[chave]))
        mapa_grupos[chave].append(p)

    grupos_html = []
    for tipo_titulo, itens in grupos:
        linhas_tipo = []
        for p in itens:
            codigo = html.escape(str(p.get("codigo") or ""))
            linha = _normalizar_categoria(p.get("categoria"))
            cor_linha = _cor_linha_pdf(linha)
            nome = html.escape(str(p.get("descricao") or p.get("nome") or ""))
            medida = html.escape(str(p.get("medida") or p.get("detalhes") or "—"))
            consignado = _parse_preco(p)
            varejo = round(consignado * 1.5, 2)

            linhas_tipo.append(
                f"""
                <tr>
                    <td width="11%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:9px;">{codigo}</td>
                    <td width="10%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:9px; font-weight:700; background-color:{cor_linha};">{linha}</td>
                    <td width="34%" style="border:1px solid #000000; padding:3.5px 6px; text-align:left; font-size:9px;">{nome}</td>
                    <td width="21%" style="border:1px solid #000000; padding:3.5px 5px; text-align:center; font-size:8.5px;">{medida}</td>
                    <td width="12%" style="border:1px solid #000000; padding:3.5px 6px; text-align:right; font-size:9px;">{_fmt_num_brl(consignado)}</td>
                    <td width="12%" style="border:1px solid #000000; padding:3.5px 6px; text-align:right; font-size:9px; font-weight:700;">{_fmt_num_brl(varejo)}</td>
                </tr>
                """
            )

        grupos_html.append(
            f"""
            <table width="100%" cellspacing="0" cellpadding="2" style="border-collapse:collapse; border:1.5px solid #000000; margin-bottom:10px;">
                <thead>
                    <tr>
                        <td colspan="6" style="border:1px solid #000000; background-color:#E2E8F0; color:#B91C1C; font-weight:800; font-size:9.5px; padding:4px 6px; text-transform:uppercase;">
                            {html.escape(tipo_titulo)}
                        </td>
                    </tr>
                    <tr style="background-color:#F1F5F9; font-weight:800; font-size:9px;">
                        <th width="11%" style="border:1px solid #000000; padding:4px; text-align:center;">CODIGO</th>
                        <th width="10%" style="border:1px solid #000000; padding:4px; text-align:center;">LINHA</th>
                        <th width="34%" style="border:1px solid #000000; padding:4px 6px; text-align:center;">DESCRICAO</th>
                        <th width="21%" style="border:1px solid #000000; padding:4px; text-align:center;">MEDIDA</th>
                        <th width="12%" style="border:1px solid #000000; padding:4px 5px; text-align:center;">CONSIGNADO</th>
                        <th width="12%" style="border:1px solid #000000; padding:4px 5px; text-align:center; background-color:#FFFF00;">VAREJO</th>
                    </tr>
                </thead>
                <tbody>
                    {"".join(linhas_tipo)}
                </tbody>
            </table>
            """
        )

    sub_filtro = f" | Filtro: {html.escape(filtro_resumo)}" if filtro_resumo else ""

    return f"""
    <html>
    <head><meta charset="utf-8" /></head>
    <body style="font-family: Arial, Helvetica, sans-serif; color:#000000; margin:0; padding:0;">
        <table width="100%" cellspacing="0" cellpadding="5" style="border-collapse:collapse; border:1.5px solid #000000; margin-bottom:8px;">
            <tr>
                <td width="30%" valign="middle" style="padding:8px 10px; border-right:1px solid #000000;">{logo_html}</td>
                <td width="70%" valign="middle" style="padding:8px 10px; font-size:10px;">
                    <div style="color:#B91C1C; font-weight:800; font-size:11px; margin-bottom:4px;">
                        TABELA GERAL DE PRODUTOS — DU'SONO
                    </div>
                    <div style="font-weight:700; color:#000000; font-size:9.5px;">
                        TRABALHAR NA CONDIÇÃO À VISTA / PARCELAMENTO EM ATÉ 5X
                    </div>
                    <div style="color:#475569; font-size:8.5px; margin-top:4px;">
                        Emitido em: {data_emissao} | Total: {len(ordenados)} produto(s){sub_filtro}
                    </div>
                </td>
            </tr>
        </table>
        {"".join(grupos_html)}
    </body>
    </html>
    """


class ApiProdutosClient:
    """Cliente HTTP para /api/v1/produtos do backend Django."""

    def __init__(
        self,
        base_url: str = API_BASE_URL_PADRAO,
        api_key: str = "",
        token: str = "",
        timeout: int = 8,
    ):
        self.base_url = (base_url or API_BASE_URL_PADRAO).rstrip("/")
        self.api_key = (api_key or "").strip()
        self.token = (token or "").strip()
        self.timeout = timeout

    def listar_produtos(
        self,
        q: str = "",
        categoria: str = "",
        tipo: str = "",
        ordem: str = "",
        incluir_inativos: bool = False,
    ) -> list[dict]:
        params = []
        termo_api = _normalizar_termo_busca_api(q)
        if termo_api:
            params.append(f"q={quote(termo_api)}")
        if tipo:
            params.append(f"tipo={quote(tipo.strip())}")
        if incluir_inativos:
            params.append("todos=1")

        url = f"{self.base_url}/api/v1/produtos"
        if params:
            url = f"{url}?{'&'.join(params)}"

        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        req = Request(url, headers=headers, method="GET")
        with urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        itens = payload.get("produtos", payload if isinstance(payload, list) else [])
        resultado = [self._anexar_url_absoluta(item) for item in itens if isinstance(item, dict)]

        if categoria:
            cat_norm = _normalizar_categoria(categoria)
            resultado = [
                p for p in resultado
                if _normalizar_categoria(p.get("categoria")) == cat_norm
            ]

        if tipo:
            tipo_lower = tipo.strip().lower()
            resultado = [
                p for p in resultado
                if _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome")).lower() == tipo_lower
            ]

        if ordem == "Menor preço":
            resultado.sort(key=_parse_preco)
        elif ordem == "Maior preço":
            resultado.sort(key=_parse_preco, reverse=True)
        elif ordem == "Nome (A–Z)":
            resultado.sort(key=lambda x: str(x.get("nome") or x.get("descricao") or "").lower())

        return resultado

    def _anexar_url_absoluta(self, item: dict) -> dict:
        copia = dict(item)
        img_ref = str(copia.get("imagem_url") or copia.get("imagem") or "").strip()
        if img_ref and not img_ref.startswith(("http://", "https://")):
            copia["imagem_url"] = urljoin(f"{self.base_url}/", img_ref.lstrip("/"))
        return copia


def formatar_moeda_brl(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def resolver_imagem_produto(origem: str) -> Path | None:
    if not origem:
        return None
    texto = origem.strip()
    if texto in _FALHA_IMAGENS:
        return None

    if texto.startswith(("http://", "https://")):
        CACHE_IMAGENS_DIR.mkdir(parents=True, exist_ok=True)
        ext = Path(texto.split("?", 1)[0]).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            ext = ".img"
        nome_cache = hashlib.sha256(texto.encode("utf-8")).hexdigest()[:24] + ext
        destino = CACHE_IMAGENS_DIR / nome_cache
        if destino.exists() and destino.stat().st_size > 0:
            return destino
        try:
            req = Request(texto, headers={"User-Agent": "DuSonoDesktop/1.0"})
            with urlopen(req, timeout=2.5) as resp:
                dados = resp.read()
            if dados:
                destino.write_bytes(dados)
                return destino
        except Exception:
            _FALHA_IMAGENS.add(texto)
            return None
        _FALHA_IMAGENS.add(texto)
        return None

    caminho_direto = Path(texto)
    if caminho_direto.is_absolute() and caminho_direto.exists():
        return caminho_direto

    base_dir = Path(__file__).resolve().parent
    candidatos = [
        base_dir.parent / "img" / "produtos" / texto,
        base_dir.parent / "img" / texto,
        Path.cwd() / "img" / "produtos" / texto,
    ]
    for p in candidatos:
        if p.exists():
            return p
    return None


def _obter_pixmap_cacheado(origem: str, largura: int, altura: int) -> QPixmap:
    chave = ((origem or "").strip(), largura, altura)
    cached = _PIXMAP_CACHE.get(chave)
    if cached is not None and not cached.isNull():
        return cached

    if origem:
        img_path = resolver_imagem_produto(origem)
        if img_path:
            pix = QPixmap(str(img_path))
            if not pix.isNull():
                escalado = pix.scaled(largura, altura, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                _PIXMAP_CACHE[chave] = escalado
                return escalado

    chave_ph = ("__PLACEHOLDER__", largura, altura)
    ph_cached = _PIXMAP_CACHE.get(chave_ph)
    if ph_cached is not None and not ph_cached.isNull():
        return ph_cached

    ph = _resolver_placeholder_pixmap()
    if ph is not None:
        escalado = ph.scaled(largura, altura, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        _PIXMAP_CACHE[chave_ph] = escalado
        return escalado

    vazio = QPixmap(largura, altura)
    vazio.fill(QColor(COLOR_BG_SOFT))
    _PIXMAP_CACHE[chave_ph] = vazio
    return vazio


class DetalheProdutoDialog(QDialog):
    """Modal rápido estilo ficha técnica."""

    def __init__(self, produto: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{produto['codigo']} — {produto['descricao']}")
        self.resize(540, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        lbl_img = QLabel()
        lbl_img.setAlignment(Qt.AlignCenter)
        lbl_img.setFixedHeight(150)
        origem_img = produto.get("imagem_url") or produto.get("imagem", "")
        lbl_img.setPixmap(_obter_pixmap_cacheado(origem_img, 280, 145))
        layout.addWidget(lbl_img)

        tipo_txt = _normalizar_tipo_nome(produto.get("tipo") or produto.get("tipo_nome"))
        meta_parts = [_normalizar_categoria(produto.get("categoria")).capitalize()]
        if tipo_txt:
            meta_parts.append(tipo_txt)
        meta_parts.append(produto.get("estoque_texto", "Sob consulta"))
        lbl_cat = QLabel("  •  ".join(meta_parts))
        lbl_cat.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-weight: 700;")

        lbl_titulo = QLabel(produto["descricao"])
        lbl_titulo.setWordWrap(True)
        lbl_titulo.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 18px; font-weight: 800;")

        lbl_preco = QLabel(formatar_moeda_brl(float(produto.get("preco", 0.0))))
        lbl_preco.setStyleSheet(
            f"background-color: {COLOR_PRIMARY_LIGHT}; color: {COLOR_PRIMARY}; "
            f"padding: 10px 14px; border-radius: 8px; font-size: 20px; font-weight: 800;"
        )

        lbl_det = QLabel(produto.get("detalhes", "Sem detalhes adicionais."))
        lbl_det.setWordWrap(True)
        lbl_det.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 13px;")

        autor = (produto.get("atualizado_por") or "").strip()
        lbl_autor = QLabel(f"Última alteração: {autor}" if autor else "Última alteração: não informada")
        lbl_autor.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px;")

        layout.addWidget(lbl_cat)
        layout.addWidget(lbl_titulo)
        layout.addWidget(lbl_preco)
        layout.addWidget(lbl_det)
        layout.addWidget(lbl_autor)
        layout.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Fechar")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ProdutoCard(QFrame):
    """Card visual alinhado ao admin_produtos.pyw (290px, clique abre detalhes)."""

    detalhes_clicked = Signal(dict)

    def __init__(self, produto: dict, parent=None):
        super().__init__(parent)
        self.produto = produto
        self.setObjectName("produtoCard")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(290)
        self._build_ui()

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        img_box = QLabel()
        img_box.setFixedHeight(145)
        img_box.setAlignment(Qt.AlignCenter)
        img_box.setStyleSheet(f"background-color: {COLOR_BG_SOFT}; border-radius: 6px; border: none;")
        origem_img = self.produto.get("imagem_url") or self.produto.get("imagem", "")
        img_box.setPixmap(_obter_pixmap_cacheado(origem_img, 160, 138))
        lay.addWidget(img_box)

        row_meta = QHBoxLayout()
        row_meta.setSpacing(4)
        lbl_sku = QLabel(str(self.produto.get("codigo") or "—"))
        lbl_sku.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 10px; font-weight: 700; border: none;")

        ativo = bool(self.produto.get("ativo", True))
        lbl_status = QLabel("ATIVO" if ativo else "INATIVO")
        if ativo:
            lbl_status.setStyleSheet(
                "background-color: #DCFCE7; color: #15803D; font-size: 9px; "
                "font-weight: 800; padding: 2px 6px; border-radius: 4px; border: none;"
            )
        else:
            lbl_status.setStyleSheet(
                "background-color: #FEE2E2; color: #B91C1C; font-size: 9px; "
                "font-weight: 800; padding: 2px 6px; border-radius: 4px; border: none;"
            )
        row_meta.addWidget(lbl_sku)
        row_meta.addStretch()
        row_meta.addWidget(lbl_status)
        lay.addLayout(row_meta)

        lbl_preco = QLabel(formatar_moeda_brl(float(self.produto.get("preco", 0.0))))
        lbl_preco.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 17px; font-weight: 800; border: none;")
        lay.addWidget(lbl_preco)

        lbl_nome = QLabel(str(self.produto.get("descricao") or "Sem nome"))
        lbl_nome.setWordWrap(True)
        lbl_nome.setMaximumHeight(34)
        lbl_nome.setStyleSheet(f"color: {COLOR_TEXT}; font-size: 12px; font-weight: 500; border: none;")
        lay.addWidget(lbl_nome)

        lay.addStretch()

        row_foot = QHBoxLayout()
        estoque = int(self.produto.get("estoque_qtd") or 0)
        cor_est = COLOR_GREEN if estoque > 0 else "#B91C1C"
        txt_est = f"Estoque: {estoque}" if estoque > 0 else "Sem estoque"
        lbl_est = QLabel(txt_est)
        lbl_est.setStyleSheet(f"color: {cor_est}; font-size: 11px; font-weight: 700; border: none;")

        tipo_txt = _normalizar_tipo_nome(self.produto.get("tipo") or self.produto.get("tipo_nome"))
        cat = _normalizar_categoria(self.produto.get("categoria")).capitalize()
        lbl_cat = QLabel(f"{tipo_txt} • {cat}" if tipo_txt else cat)
        lbl_cat.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 10px; border: none;")

        row_foot.addWidget(lbl_est)
        row_foot.addStretch()
        row_foot.addWidget(lbl_cat)
        lay.addLayout(row_foot)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.detalhes_clicked.emit(self.produto)
        super().mousePressEvent(event)


class ProdutosPage(QFrame):
    """Vitrine de produtos (5x4 = 20 por página) alinhada visualmente ao admin_produtos.pyw."""

    catalogo_atualizado = Signal(list)

    def __init__(
        self,
        catalogo: list[dict] | None = None,
        api_client=None,
        api_base_url: str = API_BASE_URL_PADRAO,
        api_key: str = "",
        token: str = "",
        auto_carregar: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self.api_client = api_client or ApiProdutosClient(
            base_url=api_base_url,
            api_key=api_key,
            token=token,
        )
        self._usando_fallback_api = False
        self._catalogo: list[dict] = [self._normalizar_produto(p) for p in (catalogo or [])]
        self._filtrados: list[dict] = list(self._catalogo)
        self._cards: list[ProdutoCard] = []
        self._pagina_atual: int = 1

        self._apply_styles()
        self._build_ui()
        self._atualizar_completer()
        self._aplicar_filtros()

        if self.api_client is not None and auto_carregar:
            self.carregar_da_api(silencioso=True)

    def configurar_api(self, base_url: str, api_key: str, token: str = "", auto_carregar: bool = True):
        self.api_client = ApiProdutosClient(base_url=base_url, api_key=api_key, token=token)
        if auto_carregar:
            self.carregar_da_api(silencioso=True)

    def set_api_client(self, api_client, auto_carregar: bool = True):
        self.api_client = api_client
        if self.api_client is not None and auto_carregar:
            self.carregar_da_api(silencioso=True)

    def carregar_da_api(self, api_client=None, silencioso: bool = False) -> bool:
        cliente = api_client or self.api_client
        if cliente is None:
            return False

        try:
            if hasattr(cliente, "listar_produtos"):
                itens = cliente.listar_produtos()
            else:
                base_url = getattr(cliente, "base_url", API_BASE_URL_PADRAO)
                api_key = getattr(cliente, "api_key", "") or getattr(cliente, "x_api_key", "") or ""
                token = getattr(cliente, "token", "") or ""
                http_client = ApiProdutosClient(base_url=base_url, api_key=api_key, token=token)
                itens = http_client.listar_produtos()
        except Exception as exc:
            self._usando_fallback_api = True
            self._atualizar_rotulo_resultados()
            if not silencioso:
                QMessageBox.warning(
                    self,
                    "API de Produtos",
                    f"Não foi possível carregar os produtos do banco via API.\n\nDetalhe: {exc}",
                )
            return False

        normalizados = [self._normalizar_produto(item) for item in (itens or []) if isinstance(item, dict)]
        self._usando_fallback_api = False
        self.set_catalogo(normalizados)
        self.catalogo_atualizado.emit(list(self._catalogo))
        return True

    @staticmethod
    def _normalizar_produto(item: dict) -> dict:
        estoque_raw = None
        for chave in ("estoque", "estoque_qtd", "quantidade", "qtd", "saldo", "estoque_atual", "disponivel"):
            if chave in item and item.get(chave) is not None:
                estoque_raw = item.get(chave)
                break

        try:
            estoque_qtd = max(0, int(float(estoque_raw))) if estoque_raw is not None else 0
            estoque_texto = f"Estoque: {estoque_qtd} un." if estoque_qtd > 0 else "Sem estoque"
        except (TypeError, ValueError):
            texto_est = str(estoque_raw or "").strip()
            estoque_qtd = 1 if texto_est.lower() == "pronta entrega" else 0
            estoque_texto = texto_est or "Sob consulta"

        imagem_url = str(item.get("imagem_url") or "").strip()
        imagem_local = str(item.get("imagem") or "").strip()
        if not imagem_url and imagem_local.startswith(("http://", "https://")):
            imagem_url = imagem_local

        tipo_nome = _normalizar_tipo_nome(item.get("tipo") or item.get("tipo_nome"))
        categoria = _normalizar_categoria(item.get("categoria"))

        return {
            "id": item.get("id"),
            "codigo": str(item.get("codigo") or item.get("sku") or "").strip().upper(),
            "descricao": str(item.get("nome") or item.get("descricao") or "Produto sem descrição").strip(),
            "tipo": tipo_nome,
            "tipo_nome": tipo_nome,
            "categoria": categoria,
            "ativo": bool(item.get("ativo", True)),
            "preco": _parse_preco(item),
            "estoque_qtd": estoque_qtd,
            "estoque_texto": estoque_texto,
            "imagem": imagem_local,
            "imagem_url": imagem_url,
            "detalhes": str(
                item.get("descricao")
                if item.get("nome")
                else item.get("detalhes") or item.get("observacoes") or ""
            ).strip(),
            "atualizado_por": str(item.get("atualizado_por") or "").strip(),
        }

    def set_catalogo(self, catalogo: list[dict] | None):
        self._catalogo = [self._normalizar_produto(p) for p in (catalogo or []) if isinstance(p, dict)]
        self._pagina_atual = 1
        self._repopular_tipos()
        self._repopular_categorias()
        self._atualizar_completer()
        self._aplicar_filtros()

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QFrame#card {{ background-color: {COLOR_WHITE}; border-radius: 14px; border: 1px solid {COLOR_BORDER}; }}
            QFrame#produtoCard {{
                background-color: {COLOR_WHITE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
            QFrame#produtoCard:hover {{
                border: 1.5px solid {COLOR_PRIMARY};
                background-color: #FAFBFF;
            }}
            QLineEdit#buscaInput {{
                background-color: {COLOR_WHITE}; border: 1px solid #CBD5E1;
                border-radius: 8px; padding: 7px 12px; font-size: 12px; color: {COLOR_TEXT};
            }}
            QLineEdit#buscaInput:focus {{ border-color: {COLOR_PRIMARY}; }}
            QComboBox {{
                background-color: {COLOR_WHITE}; border: 1px solid #CBD5E1;
                border-radius: 8px; padding: 7px 12px; font-size: 12px; color: {COLOR_TEXT};
            }}
            QPushButton#btnOutline {{
                background-color: {COLOR_WHITE}; color: {COLOR_PRIMARY};
                border: 1px solid {COLOR_PRIMARY}; border-radius: 8px;
                padding: 8px 14px; font-size: 12px; font-weight: 700;
            }}
            QPushButton#btnOutline:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
            QPushButton#btnNeutral {{
                background-color: {COLOR_WHITE}; color: {COLOR_PRIMARY};
                border: 1px solid #CBD5E1; border-radius: 8px;
                padding: 8px 14px; font-size: 12px; font-weight: 600;
            }}
            QPushButton#btnNeutral:hover {{ background-color: {COLOR_PRIMARY_LIGHT}; }}
            QPushButton#btnNeutral:disabled {{
                background-color: #F1F5F9; color: #94A3B8; border-color: #E2E8F0;
            }}
        """)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        tit_box = QVBoxLayout()
        lbl_t = QLabel("Produtos")
        lbl_t.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 20px; font-weight: 700;")
        lbl_s = QLabel("Catálogo visual (5×4 = até 20 produtos por página). Clique no card para ver detalhes.")
        lbl_s.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px;")
        tit_box.addWidget(lbl_t)
        tit_box.addWidget(lbl_s)
        top.addLayout(tit_box)
        top.addStretch()

        btn_imprimir_pdf = QPushButton("Impressão (PDF)")
        btn_imprimir_pdf.setObjectName("btnOutline")
        btn_imprimir_pdf.setCursor(QCursor(Qt.PointingHandCursor))
        btn_imprimir_pdf.clicked.connect(self._exportar_pdf)

        btn_atualizar = QPushButton("Atualizar")
        btn_atualizar.setObjectName("btnNeutral")
        btn_atualizar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_atualizar.clicked.connect(lambda: self.carregar_da_api(silencioso=False))

        btn_limpar = QPushButton("Limpar")
        btn_limpar.setObjectName("btnNeutral")
        btn_limpar.setCursor(QCursor(Qt.PointingHandCursor))
        btn_limpar.clicked.connect(self._limpar_filtros)

        top.addWidget(btn_imprimir_pdf)
        top.addWidget(btn_atualizar)
        top.addWidget(btn_limpar)
        root.addLayout(top)

        f_row = QHBoxLayout()
        f_row.setSpacing(10)

        self.txt_busca = QLineEdit()
        self.txt_busca.setObjectName("buscaInput")
        self.txt_busca.setPlaceholderText("Buscar por código/SKU, nome, tipo ou categoria...")
        self.txt_busca.setClearButtonEnabled(True)

        self.completer = QCompleter(self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setMaxVisibleItems(8)
        self.completer.activated.connect(self._on_sugestao_selecionada)
        self.txt_busca.setCompleter(self.completer)
        self.txt_busca.textChanged.connect(self._aplicar_filtros)

        self.cmb_tipo = QComboBox()
        self.cmb_tipo.setFixedWidth(185)
        self._repopular_tipos()
        self.cmb_tipo.currentIndexChanged.connect(self._aplicar_filtros)

        self.cmb_categoria = QComboBox()
        self.cmb_categoria.setFixedWidth(165)
        self._repopular_categorias()
        self.cmb_categoria.currentTextChanged.connect(self._aplicar_filtros)

        self.cmb_ordem = QComboBox()
        self.cmb_ordem.setFixedWidth(165)
        self.cmb_ordem.addItems(["Relevância", "Menor preço", "Maior preço", "Nome (A–Z)"])
        self.cmb_ordem.currentTextChanged.connect(self._aplicar_filtros)

        self.lbl_resultados = QLabel()
        self.lbl_resultados.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px;")

        f_row.addWidget(self.txt_busca, 1)
        f_row.addWidget(self.cmb_tipo)
        f_row.addWidget(self.cmb_categoria)
        f_row.addWidget(self.cmb_ordem)
        f_row.addWidget(self.lbl_resultados)
        root.addLayout(f_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: transparent; }")

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 2, 4)
        self.grid_layout.setSpacing(14)
        self.scroll.setWidget(self.grid_container)
        root.addWidget(self.scroll, 1)

        pag_row = QHBoxLayout()
        pag_row.setSpacing(10)

        self.btn_pagina_anterior = QPushButton("← Anterior")
        self.btn_pagina_anterior.setObjectName("btnNeutral")
        self.btn_pagina_anterior.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_pagina_anterior.clicked.connect(self._ir_pagina_anterior)

        self.lbl_paginacao = QLabel("Página 1 de 1")
        self.lbl_paginacao.setAlignment(Qt.AlignCenter)
        self.lbl_paginacao.setStyleSheet(f"color: {COLOR_PRIMARY}; font-size: 12px; font-weight: 700;")

        self.btn_pagina_proxima = QPushButton("Próxima →")
        self.btn_pagina_proxima.setObjectName("btnNeutral")
        self.btn_pagina_proxima.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_pagina_proxima.clicked.connect(self._ir_pagina_proxima)

        pag_row.addStretch()
        pag_row.addWidget(self.btn_pagina_anterior)
        pag_row.addWidget(self.lbl_paginacao)
        pag_row.addWidget(self.btn_pagina_proxima)
        pag_row.addStretch()
        root.addLayout(pag_row)

    def _exportar_pdf(self):
        lista = self._filtrados if self._filtrados else self._catalogo
        if not lista:
            QMessageBox.information(self, "Sem produtos", "Não há produtos carregados para gerar o PDF.")
            return

        nome_padrao = f"tabela_geral_produtos_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        caminho, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar Relatório Geral de Produtos (PDF)",
            nome_padrao,
            "Arquivos PDF (*.pdf)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"

        partes_filtro = []
        tipo_sel = _normalizar_tipo_nome(self.cmb_tipo.currentData())
        if tipo_sel:
            partes_filtro.append(f"Tipo {tipo_sel}")
        cat_sel = self.cmb_categoria.currentText()
        if cat_sel and cat_sel != "Todas":
            partes_filtro.append(f"Linha {cat_sel}")
        termo = self.txt_busca.text().strip()
        if termo:
            partes_filtro.append(f'Busca "{termo}"')

        html_doc = _gerar_html_relatorio_produtos(lista, " • ".join(partes_filtro))

        try:
            printer = QPrinter(QPrinter.ScreenResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(caminho)
            printer.setPageOrientation(QPageLayout.Portrait)
            printer.setPageSize(QPageSize(QPageSize.A4))
            printer.setPageMargins(QMarginsF(8, 8, 8, 8), QPageLayout.Millimeter)

            doc = QTextDocument()
            doc.setPageSize(printer.pageRect(QPrinter.Point).size())
            doc.setHtml(html_doc)
            doc.print_(printer)
        except Exception as exc:
            QMessageBox.warning(self, "Erro ao gerar PDF", f"Não foi possível exportar o PDF: {exc}")
            return

        QMessageBox.information(
            self,
            "PDF gerado",
            f"Relatório geral de produtos salvo com sucesso em:\n{caminho}",
        )

    def _total_paginas(self) -> int:
        if not self._filtrados:
            return 1
        return max(1, math.ceil(len(self._filtrados) / ITENS_POR_PAGINA))

    def _ir_pagina_anterior(self):
        if self._pagina_atual > 1:
            self._pagina_atual -= 1
            self._renderizar_grade()
            self.scroll.verticalScrollBar().setValue(0)

    def _ir_pagina_proxima(self):
        if self._pagina_atual < self._total_paginas():
            self._pagina_atual += 1
            self._renderizar_grade()
            self.scroll.verticalScrollBar().setValue(0)

    def _atualizar_controles_paginacao(self):
        total = self._total_paginas()
        self._pagina_atual = max(1, min(self._pagina_atual, total))
        self.lbl_paginacao.setText(f"Página {self._pagina_atual} de {total}")
        self.btn_pagina_anterior.setEnabled(self._pagina_atual > 1)
        self.btn_pagina_proxima.setEnabled(self._pagina_atual < total)

    def _repopular_tipos(self):
        atual = _normalizar_tipo_nome(self.cmb_tipo.currentData()) if hasattr(self, "cmb_tipo") else ""
        tipos = sorted(
            {
                _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome"))
                for p in self._catalogo
                if _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome"))
            },
            key=lambda s: s.upper(),
        )
        self.cmb_tipo.blockSignals(True)
        self.cmb_tipo.clear()
        self.cmb_tipo.addItem("Todos os tipos", "")
        for nome in tipos:
            self.cmb_tipo.addItem(nome, nome)
        if atual:
            idx = self.cmb_tipo.findData(atual)
            if idx >= 0:
                self.cmb_tipo.setCurrentIndex(idx)
        self.cmb_tipo.blockSignals(False)

    def _repopular_categorias(self):
        atual = self.cmb_categoria.currentText() if hasattr(self, "cmb_categoria") else "Todas"
        categorias = sorted({_normalizar_categoria(p.get("categoria")).capitalize() for p in self._catalogo})
        self.cmb_categoria.blockSignals(True)
        self.cmb_categoria.clear()
        self.cmb_categoria.addItem("Todas")
        self.cmb_categoria.addItems(categorias)
        idx = self.cmb_categoria.findText(atual)
        self.cmb_categoria.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_categoria.blockSignals(False)

    def _atualizar_completer(self):
        sugestoes = [f"{p['codigo']} - {p['descricao']}" for p in self._catalogo]
        self.completer.setModel(QStringListModel(sugestoes, self.completer))

    def _on_sugestao_selecionada(self, texto: str):
        codigo = texto.split(" - ", 1)[0].strip()
        self.txt_busca.setText(codigo)
        self._aplicar_filtros()

    def _limpar_filtros(self):
        self.txt_busca.blockSignals(True)
        self.cmb_tipo.blockSignals(True)
        self.cmb_categoria.blockSignals(True)
        self.cmb_ordem.blockSignals(True)

        self.txt_busca.clear()
        self.cmb_tipo.setCurrentIndex(0)
        self.cmb_categoria.setCurrentIndex(0)
        self.cmb_ordem.setCurrentIndex(0)

        self.txt_busca.blockSignals(False)
        self.cmb_tipo.blockSignals(False)
        self.cmb_categoria.blockSignals(False)
        self.cmb_ordem.blockSignals(False)
        self._aplicar_filtros()

    def _aplicar_filtros(self):
        termo = self.txt_busca.text().strip().lower().replace(" - ", " ")
        tokens = [t for t in termo.split() if t]
        tipo_sel = _normalizar_tipo_nome(self.cmb_tipo.currentData()).lower()
        cat = self.cmb_categoria.currentText()
        ordem = self.cmb_ordem.currentText()

        itens = []
        for p in self._catalogo:
            tipo_prod = _normalizar_tipo_nome(p.get("tipo") or p.get("tipo_nome"))
            cat_prod = _normalizar_categoria(p.get("categoria")).capitalize()
            if tipo_sel and tipo_prod.lower() != tipo_sel:
                continue
            if cat != "Todas" and cat_prod != cat:
                continue
            if tokens:
                alvo = f"{p.get('codigo', '')} {p.get('descricao', '')} {tipo_prod} {cat_prod}".lower()
                if not all(tok in alvo for tok in tokens):
                    continue
            itens.append(p)

        if ordem == "Menor preço":
            itens.sort(key=lambda x: float(x.get("preco", 0.0)))
        elif ordem == "Maior preço":
            itens.sort(key=lambda x: float(x.get("preco", 0.0)), reverse=True)
        elif ordem == "Nome (A–Z)":
            itens.sort(key=lambda x: str(x.get("descricao", "")).lower())

        self._filtrados = itens
        self._pagina_atual = 1
        self._renderizar_grade()

    def _atualizar_rotulo_resultados(self):
        qtd = len(self._filtrados)
        sufixo = " (falha ao consultar API)" if self._usando_fallback_api else ""
        if qtd > 0:
            inicio = (self._pagina_atual - 1) * ITENS_POR_PAGINA + 1
            fim = min(self._pagina_atual * ITENS_POR_PAGINA, qtd)
            self.lbl_resultados.setText(f"{qtd} produto(s) — {inicio}–{fim}{sufixo}")
        else:
            self.lbl_resultados.setText(f"0 produto(s){sufixo}")

    def _renderizar_grade(self):
        self.grid_container.setUpdatesEnabled(False)
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()

        self._atualizar_controles_paginacao()

        if not self._filtrados:
            msg = (
                "Não foi possível consultar o banco via API. Verifique o servidor e clique em Atualizar."
                if self._usando_fallback_api
                else "Nenhum produto encontrado para o filtro informado."
            )
            vazio = QLabel(msg)
            vazio.setAlignment(Qt.AlignCenter)
            vazio.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px; padding: 32px;")
            self.grid_layout.addWidget(vazio, 0, 0, 1, COLUNAS_GRID)
            self._atualizar_rotulo_resultados()
            self.grid_container.setUpdatesEnabled(True)
            return

        inicio = (self._pagina_atual - 1) * ITENS_POR_PAGINA
        pagina_itens = self._filtrados[inicio:inicio + ITENS_POR_PAGINA]

        for col in range(COLUNAS_GRID):
            self.grid_layout.setColumnStretch(col, 1)

        for idx, produto in enumerate(pagina_itens):
            row = idx // COLUNAS_GRID
            col = idx % COLUNAS_GRID
            card = ProdutoCard(produto)
            card.detalhes_clicked.connect(self._abrir_detalhes)
            self.grid_layout.addWidget(card, row, col)
            self._cards.append(card)

        self._atualizar_rotulo_resultados()
        self.grid_container.setUpdatesEnabled(True)

    def _abrir_detalhes(self, produto: dict):
        dialog = DetalheProdutoDialog(produto, self)
        dialog.exec()
