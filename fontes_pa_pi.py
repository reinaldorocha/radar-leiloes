"""Fontes PA/PI acrescentadas ao radar (fork do Reinaldo, 29/12/2026).

- Leilo (leilo.com.br): coletor de lotes de carro do pátio de Benevides/PA
  (a Leilo não tem pátio no Piauí), lendo o estado SSR da página pública,
  sem login. Lance, mínimo e despesas vêm da página do lote.
- Norte Leilões, Coliseum e Pacto: monitores de agenda/cabeçalho por
  enquanto. A Norte carrega os lotes via JavaScript e os arquivos dela
  respondem 403 ao robô — não forçar bloqueio; completar capturando a
  chamada pelo navegador. Coliseum/Pacto entram como coletor quando
  tiverem leilão com pátio no PA/PI (Pacto hoje está em São José dos
  Pinhais/PR; Coliseum sem leilão PA/PI na agenda em 29/12/2026).
- Érico Soares entra pela VIP (leiloeiro dos certames DETRAN-PI na VIP).
  Suzana Carvalho só tinha leilões passados e Dalton Leal não tem lotes
  legíveis — fora por enquanto.
"""
import html as _html
import json
import re
import time

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _texto(frag):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", frag, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", _html.unescape(t)).strip()


def _state(html_txt):
    """window.__INITIAL_STATE__ da Leilo (JS com undefined/new Date)."""
    i = html_txt.find("window.__INITIAL_STATE__=")
    if i < 0:
        return None
    i += len("window.__INITIAL_STATE__=")
    d = 0
    ins = esc = False
    for j in range(i, len(html_txt)):
        c = html_txt[j]
        if ins:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                ins = False
        else:
            if c == '"':
                ins = True
            elif c == "{":
                d += 1
            elif c == "}":
                d -= 1
                if d == 0:
                    break
    raw = html_txt[i:j + 1]
    raw = re.sub(r'new Date\(("[^"]*")\)', r"\1", raw)
    raw = re.sub(r"\bundefined\b", "null", raw)
    try:
        return json.loads(raw)
    except Exception:
        return None


def coletar_leilo(lote_base, cfg, ufs=("PA", "PI")):
    """Lotes de carro PA/PI da Leilo, no schema do robo.py."""
    paginas = cfg.get("leilo_paginas", 6)
    s = requests.Session()
    s.headers.update(UA)
    achados, vistos = [], set()
    for pg in range(1, paginas + 1):
        if pg > 1:
            time.sleep(2)
        url = "https://leilo.com.br/leilao/" + (f"?pagina={pg}" if pg > 1 else "")
        r = s.get(url, timeout=30)
        st = _state(r.text) if r.status_code == 200 else None
        if not st:
            raise RuntimeError(f"Leilo: página {pg} HTTP {r.status_code}")
        for l in (st.get("elastic") or {}).get("lotes") or []:
            loc = l.get("localizacao") or {}
            if loc.get("estado") not in ufs or l["id"] in vistos:
                continue
            if l.get("tipo") not in ("Carros", "Utilitarios"):
                continue
            if l.get("tipoDocumento") != "lote":
                continue
            vistos.add(l["id"])
            v = l.get("veiculo") or {}
            mercado = _num(v.get("valorMercado"))
            achados.append(lote_base(
                site="leilo", id=l["id"], url=f"https://leilo.com.br/lote/{l['id']}/",
                titulo=(l.get("nome") or "").title(),
                marca=(v.get("infocarMarca") or "").title(),
                modelo=(v.get("infocarModelo") or "").title(),
                ano_fab=v.get("anoFabricacao"), ano_mod=v.get("anoModelo"),
                km=v.get("km"), cor=v.get("cor") or "",
                condicao="a_classificar",
                condicao_txt=v.get("retomada") or "",
                status="aguardando", status_txt=l.get("situacao") or "",
                data_leilao=((l.get("leilao") or {}).get("data") or "")[:16].replace("T", " "),
                local=f"{(loc.get('cidade') or '').title()}/{loc.get('estado') or ''}",
                uf=loc.get("estado") or "",
                leilao=(l.get("leilao") or {}).get("nome") or "",
                comitente=(l.get("comitente") or {}).get("nome", ""),
                fotos=(l.get("fotosUrls") or [])[:8],
                # valor de mercado do site NÃO entra como FIPE (não confiável):
                # fica na descrição e a FIPE vem da tabela, como nos outros.
                descricao=(f"Lote {l.get('numero')}. Valor de mercado do site: "
                           f"R$ {mercado:,.0f} (conferir FIPE real).".replace(",", ".")
                           if mercado else f"Lote {l.get('numero')}.")))
    for l in achados:  # detalhe: lance atual/mínimo/despesas/comissão
        time.sleep(2)
        try:
            r = s.get(l["url"], timeout=30)
            st = _state(r.text) if r.status_code == 200 else None
        except Exception:
            st = None
        det = ((st or {}).get("elastic") or {}).get("lotePaginaAtualData") or {}
        val = det.get("valor") or {}
        if val:
            l["lance_inicial"] = _num(val.get("minimo"))
            l["lance"] = _num((val.get("lance") or {}).get("valor"))
            l["lance_tipo"] = "Lance atual" if l["lance"] else ""
            if det.get("situacao"):
                l["status_txt"] = det["situacao"]
            despesas = _num(val.get("totalDespesas"))
            l["_ext"] = {"taxas": {
                "pct": _num(val.get("comissaoPorcentagem")) or 5,
                "itens": [["Despesas do leilão", despesas]] if despesas else [],
                "origem": "site"}}
    print(f"[leilo] {len(achados)} lotes de carro PA/PI (Benevides/PA; sem pátio no PI)")
    return achados


def _monitor(nome, url, padroes):
    try:
        r = requests.get(url, headers=UA, timeout=30)
    except Exception as e:
        return f"[{nome}] não respondeu ({type(e).__name__})"
    if r.status_code != 200:
        return f"[{nome}] HTTP {r.status_code} — sem coletor de lotes ainda"
    t = _texto(r.text)
    achou = []
    for rotulo, rx in padroes:
        m = re.search(rx, t, re.I)
        if m:
            achou.append(f"{rotulo}: {m.group(0)[:90]}")
    return f"[{nome}] " + ("; ".join(achou) if achou else "sem leilão PA/PI na página")


def monitores_pa_pi():
    """Agenda/cabeçalho das fontes regionais sem coletor de lotes ainda."""
    return [
        _monitor("norte", "https://www.norteleiloes.com.br/",
                 [("próximo leilão", r"\d{2}/\d{2}/202\d[^\d]{0,12}\d{2}[:h]\d{2}")])
        + " — lotes só via navegador (Next.js, 403 ao robô)",
        _monitor("coliseum", "https://www.coliseumleiloes.com.br/site/agenda-leiloes.php",
                 [("agenda", r"(Caruaru|Belém|Benevides|Teresina|Santarém)[^|]{0,60}")]),
        _monitor("pacto", "https://pactoleiloes.com.br/",
                 [("pátio PA/PI", r"(Benevides|Belém|Teresina)")])
        + " — entra como coletor se voltar pátio PA/PI",
    ]
