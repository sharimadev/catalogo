#!/usr/bin/env python3
"""Genera index.html (productos en el HTML inicial + JSON-LD), robots.txt y sitemap.xml.

Uso:
  python tools/generar_sitio.py [--dominio https://midominio.com]

Fuente: tools/index.template.html + tools/sitio.json + productos.json.
Ejecutar cada vez que cambie productos.json o el dominio. No edites index.html a mano.
"""
import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TOOLS = RAIZ / "tools"
POR_PAGINA = 24
DOMINIO_VALIDO = re.compile(r"^https://[a-z0-9.-]+(:\d+)?(/[\w./-]*)?$", re.I)
RUTA_IMAGEN = re.compile(r"^imagen/[\w.-]+$")
IMAGEN_VACIA = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 4 3'%3E"
                "%3Crect width='4' height='3' fill='%23888' fill-opacity='.15'/%3E%3C/svg%3E")


def e(texto) -> str:
    return html.escape(str(texto), quote=True)


def formato_cop(valor: float) -> str:
    if float(valor).is_integer():
        texto = f"{valor:,.0f}".replace(",", ".")
    else:
        texto = f"{valor:,.2f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"$\u00a0{texto}"


def es_oferta(p: dict) -> bool:
    oferta = p.get("precio_oferta")
    return oferta is not None and 0 < oferta < p["precio"]


def tarjeta_html(p: dict) -> str:
    disponible = bool(p.get("disponible"))
    ruta = p.get("imagen") or ""
    src = ruta if RUTA_IMAGEN.match(ruta) else IMAGEN_VACIA
    insignia = ""
    if es_oferta(p):
        descuento = round((1 - p["precio_oferta"] / p["precio"]) * 100)
        insignia = f'<span class="insignia">-{descuento}%</span>'
        precios = (f'<span class="precio-oferta">{e(formato_cop(p["precio_oferta"]))}</span>'
                   f'<s class="precio-tachado">{e(formato_cop(p["precio"]))}</s>')
    else:
        precios = f'<span class="precio">{e(formato_cop(p["precio"]))}</span>'
    estado = "" if disponible else '<p class="estado">No disponible</p>'
    return (
        f'<article class="{"tarjeta" if disponible else "tarjeta agotado"}">'
        f'<img class="tarjeta-img" src="{e(src)}" alt="{e(p["nombre"])}" loading="lazy" decoding="async" width="240" height="180">'
        f'{insignia}<div class="tarjeta-cuerpo">'
        f'<p class="tarjeta-cat">{e(p["categoria"])}</p><h3 class="tarjeta-nombre">{e(p["nombre"])}</h3>'
        f'<p class="tarjeta-unidad">{e(p.get("unidad", ""))}</p><p class="precios">{precios}</p>{estado}</div></article>'
    )


def producto_ld(p: dict, posicion: int, dominio: str) -> dict:
    item = {
        "@type": "Product", "name": p["nombre"], "sku": str(p.get("sku", "")), "category": p["categoria"],
        "offers": {
            "@type": "Offer", "url": f"{dominio}/", "priceCurrency": "COP",
            "price": p["precio_oferta"] if es_oferta(p) else p["precio"],
            "availability": "https://schema.org/InStock" if p.get("disponible") else "https://schema.org/OutOfStock",
        },
    }
    if RUTA_IMAGEN.match(p.get("imagen") or ""):
        item["image"] = f"{dominio}/{p['imagen']}"
    return {"@type": "ListItem", "position": posicion, "item": item}


def json_ld(config: dict, productos: list[dict], dominio: str) -> str:
    descripcion = (f"Almacén y taller en {config['localidad']}, {config['region']}. "
                   "Catálogo de productos, precios y ofertas.")
    grafo = [
        {
            "@type": "LocalBusiness", "@id": f"{dominio}/#negocio", "name": "Sharima", "description": descripcion,
            "url": f"{dominio}/", "logo": f"{dominio}/assets/logo-512.png", "image": f"{dominio}/assets/og-image.png",
            "address": {"@type": "PostalAddress", "addressLocality": config["localidad"],
                        "addressRegion": config["region"], "addressCountry": config["pais"]},
        },
        {"@type": "ItemList", "name": "Productos",
         "itemListElement": [producto_ld(p, i, dominio) for i, p in enumerate(productos[:POR_PAGINA], 1)]},
    ]
    texto = json.dumps({"@context": "https://schema.org", "@graph": grafo}, ensure_ascii=False)
    return texto.replace("</", "<\\/")


def leer_json(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dominio", help="URL pública, ej. https://sharima.com (se guarda en tools/sitio.json)")
    args = parser.parse_args()

    ruta_config = TOOLS / "sitio.json"
    config = leer_json(ruta_config)
    if args.dominio:
        config["dominio"] = args.dominio.rstrip("/")
        ruta_config.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    dominio = config["dominio"].rstrip("/")
    if not DOMINIO_VALIDO.match(dominio):
        sys.exit("Dominio inválido. Usa https://tudominio.com")

    ruta_productos = RAIZ / "productos.json"
    productos = [p for p in leer_json(ruta_productos) if {"nombre", "categoria", "precio"} <= p.keys()]

    sustitutos = {
        "DOMINIO": e(dominio), "LOCALIDAD": e(config["localidad"]), "REGION": e(config["region"]),
        "CONTEO": str(len(productos)),
        "PRODUCTOS_HTML": "".join(tarjeta_html(p) for p in productos[:POR_PAGINA]),
        "JSON_LD": json_ld(config, productos, dominio),
    }
    plantilla = (TOOLS / "index.template.html").read_text(encoding="utf-8")
    for clave, valor in sustitutos.items():
        plantilla = plantilla.replace("{{" + clave + "}}", valor)
    (RAIZ / "index.html").write_text(plantilla, encoding="utf-8")

    modificado = date.fromtimestamp(ruta_productos.stat().st_mtime).isoformat()
    (RAIZ / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {dominio}/sitemap.xml\n", encoding="utf-8")
    (RAIZ / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{e(dominio)}/</loc><lastmod>{modificado}</lastmod></url>\n"
        "</urlset>\n", encoding="utf-8")

    print(f"OK: index.html ({min(len(productos), POR_PAGINA)} de {len(productos)} productos en HTML), robots.txt, sitemap.xml")
    if "TU-DOMINIO" in dominio:
        print("AVISO: dominio de ejemplo. Ejecuta: python tools/generar_sitio.py --dominio https://tudominio.com")


if __name__ == "__main__":
    main()
