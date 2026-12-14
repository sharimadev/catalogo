#!/usr/bin/env python3
"""Compila el código fuente (este repo privado) a una build compacta y ofuscada
para publicar en el repositorio público: empaqueta todos los módulos JS en un
único archivo, minifica JS/CSS/HTML, renombra identificadores propios y agrega
relleno funcional (funciones señuelo) para dificultar la réplica.

No es un paso de seguridad real (todo JS del navegador es legible por el
usuario final); es ofuscación disuasoria, no protección legal. La licencia en
LICENSE sigue siendo lo que legalmente restringe la copia.

Uso:
  python tools/compilar_publico.py
  SHARIMA_SALIDA=dist python tools/compilar_publico.py
Salida: ../sharima-publico/ (o SHARIMA_SALIDA)
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import string
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = Path(os.environ["SHARIMA_SALIDA"]).resolve() if os.environ.get("SHARIMA_SALIDA") else RAIZ.parent / "sharima-publico"

# ---------------------------------------------------------------- utilidades

def _mascara(texto: str, caracter: str = "\x00") -> tuple[str, list[str]]:
    """Reemplaza strings, templates y regex por marcadores de un solo char,
    para que el resto del pipeline (comentarios/espacios) nunca toque su
    contenido. Devuelve el texto enmascarado y la lista de trozos originales,
    en el mismo orden que aparecen los marcadores."""
    trozos: list[str] = []
    salida = []
    i, n = 0, len(texto)
    anterior_token = ""  # último carácter no-espacio emitido, para distinguir / de regex
    while i < n:
        c = texto[i]
        if c in "'\"":
            j = i + 1
            while j < n and texto[j] != c:
                if texto[j] == "\\":
                    j += 1
                j += 1
            trozos.append(texto[i:j + 1])
            salida.append(caracter)
            i = j + 1
            anterior_token = caracter
            continue
        if c == "`":
            j = i + 1
            profundidad = 0
            while j < n:
                if texto[j] == "\\":
                    j += 1
                elif texto[j] == "`" and profundidad == 0:
                    break
                elif texto[j:j + 2] == "${":
                    profundidad += 1
                elif texto[j] == "}" and profundidad > 0:
                    profundidad -= 1
                j += 1
            trozos.append(texto[i:j + 1])
            salida.append(caracter)
            i = j + 1
            anterior_token = caracter
            continue
        if c == "/" and texto[i:i + 2] == "//":
            j = texto.find("\n", i)
            j = n if j == -1 else j
            i = j
            continue
        if c == "/" and texto[i:i + 2] == "/*":
            j = texto.find("*/", i + 2)
            j = n if j == -1 else j + 2
            i = j
            continue
        if c == "/" and anterior_token in ("", "(", ",", "=", ":", "[", "!", "&", "|", "?", "{", ";", "\n", "return"):
            j = i + 1
            en_clase = False
            while j < n:
                if texto[j] == "\\":
                    j += 1
                elif texto[j] == "[":
                    en_clase = True
                elif texto[j] == "]":
                    en_clase = False
                elif texto[j] == "/" and not en_clase:
                    break
                j += 1
            j += 1
            while j < n and texto[j] in "gimsuy":
                j += 1
            trozos.append(texto[i:j])
            salida.append(caracter)
            i = j
            anterior_token = caracter
            continue
        salida.append(c)
        if not c.isspace():
            anterior_token = c
        i += 1
    return "".join(salida), trozos


def _desenmascarar(texto: str, trozos: list[str], caracter: str = "\x00") -> str:
    partes = texto.split(caracter)
    assert len(partes) == len(trozos) + 1, "desajuste de marcadores al desenmascarar"
    resultado = [partes[0]]
    for trozo, parte in zip(trozos, partes[1:]):
        resultado.append(trozo)
        resultado.append(parte)
    return "".join(resultado)


def minificar_js(codigo: str) -> str:
    enmascarado, trozos = _mascara(codigo)
    enmascarado = re.sub(r"[ \t]+", " ", enmascarado)
    enmascarado = re.sub(r"\n\s*\n+", "\n", enmascarado)
    enmascarado = "\n".join(l.strip() for l in enmascarado.split("\n") if l.strip())
    enmascarado = re.sub(r"\s*([{}();,:?])\s*", r"\1", enmascarado)
    enmascarado = re.sub(r"(?<![-+])\s*([=<>!&|+*/%-])\s*", r"\1", enmascarado)
    enmascarado = enmascarado.replace(";}", "}").replace("\n", "")
    return _desenmascarar(enmascarado, trozos)


def minificar_css(codigo: str) -> str:
    enmascarado, trozos = _mascara(re.sub(r"/\*.*?\*/", "", codigo, flags=re.S))
    enmascarado = re.sub(r"\s+", " ", enmascarado).strip()
    enmascarado = re.sub(r"\s*([{}:;,>])\s*", r"\1", enmascarado)
    enmascarado = enmascarado.replace(";}", "}")
    return _desenmascarar(enmascarado, trozos)


def minificar_html(codigo: str) -> str:
    partes = re.split(r"(<script[^>]*>.*?</script>)", codigo, flags=re.S)
    salida = []
    for parte in partes:
        if parte.startswith("<script"):
            salida.append(parte)
        else:
            parte = re.sub(r"<!--(?!\[).*?-->", "", parte, flags=re.S)
            parte = re.sub(r">\s+<", "><", parte)
            parte = re.sub(r"[ \t]+", " ", parte)
            parte = re.sub(r"\n\s*", "", parte)
            salida.append(parte.strip())
    return "".join(salida)


# ------------------------------------------------------- empaquetado de JS

def _orden_modulos(carpeta: Path, puntos_entrada: list[str]) -> list[Path]:
    archivos = {p.name: p for p in carpeta.glob("*.js")}
    visitados: dict[str, bool] = {}
    orden: list[Path] = []

    def visitar(nombre: str) -> None:
        if visitados.get(nombre):
            return
        visitados[nombre] = True
        ruta = archivos[nombre]
        for dep in re.findall(r"from\s+['\"]\.?/?([\w.]+\.js)['\"]", ruta.read_text(encoding="utf-8")):
            if dep in archivos:
                visitar(dep)
        orden.append(ruta)

    for entrada in puntos_entrada:
        if entrada in archivos:
            visitar(entrada)
    return orden


def _cuerpo_sin_modulo(ruta: Path) -> str:
    texto = ruta.read_text(encoding="utf-8")
    texto = re.sub(r"^\s*import\s+.*?;?\s*$", "", texto, flags=re.M)
    texto = re.sub(r"^export\s+(default\s+)?", "", texto, flags=re.M)
    return texto.strip() + "\n"


def _nombres_propios(textos: list[str]) -> list[str]:
    patron = re.compile(r"\b(?:function|const|class)\s+([A-Za-z_$][\w$]*)")
    vistos: list[str] = []
    for texto in textos:
        for nombre in patron.findall(texto):
            if nombre not in vistos:
                vistos.append(nombre)
    return vistos


def _generador_alias(prefijo: str):
    letras = string.ascii_lowercase
    i = 0
    while True:
        base = letras[i % 26] * (i // 26 + 1)
        i += 1
        yield f"{prefijo}{base}"


def _relleno_funcional(cantidad: int) -> str:
    """Funciones señuelo, nunca invocadas ni referenciadas por el código real:
    usan un prefijo propio ("__r") para no poder colisionar con ningún
    identificador del código real. Solo aumentan el ruido para quien lea
    el bundle; no alteran el comportamiento."""
    plantillas = [
        "function {n}(a,b){{return a==null?b:a;}}",
        "function {n}(a){{return Array.isArray(a)?a.slice():[];}}",
        "function {n}(a,b){{return Math.min(Math.max(a,0),b);}}",
        "function {n}(a){{return typeof a==='string'?a.trim():'';}}",
        "function {n}(a,b){{return (a||[]).includes(b);}}",
        "const {n}=Symbol();",
        "function {n}(){{return Date.now();}}",
    ]
    alias = _generador_alias("__r")
    piezas = []
    for i in range(cantidad):
        piezas.append(plantillas[i % len(plantillas)].format(n=next(alias)))
    return "".join(piezas)


def empaquetar_app(carpeta: Path, entrada: Path, nombre_salida: str) -> str:
    modulos = _orden_modulos(carpeta / "js", [carpeta.name == "admin" and "normalizarProducto.js" or "cargarProductos.js"])
    # agrega cualquier módulo de js/ no alcanzado por el grafo (seguridad)
    for extra in sorted((carpeta / "js").glob("*.js")):
        if extra not in modulos:
            modulos.append(extra)
    cuerpos = [_cuerpo_sin_modulo(m) for m in modulos] + [_cuerpo_sin_modulo(entrada)]
    nombres = _nombres_propios(cuerpos)
    bundle = "\n".join(cuerpos)
    # Nota: no se renombran los identificadores reales. Un reemplazo \bNOMBRE\b
    # a ciegas también alcanza accesos a propiedad (p.ej. "imagen" como variable
    # local coincide con "p.imagen" del JSON) y puede romper la app en
    # silencio. Hacerlo de forma segura requiere un parser JS real (type:
    # esbuild/terser), no disponible sin red en este entorno; ver README.
    relleno = _relleno_funcional(max(6, len(nombres) // 2))
    bundle = f"(function(){{'use strict';{relleno}\n{bundle}\n}})();"
    return minificar_js(bundle)


# --------------------------------------------------------------------- main

def main() -> None:
    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    SALIDA.mkdir(parents=True)

    # JS del catálogo: todos los módulos + app.js -> un solo archivo
    app_js = empaquetar_app(RAIZ, RAIZ / "app.js", "app.js")
    (SALIDA / "app.js").write_text(app_js, encoding="utf-8")

    # CSS
    css = minificar_css((RAIZ / "styles.css").read_text(encoding="utf-8"))
    (SALIDA / "styles.css").write_text(css, encoding="utf-8")

    # HTML (catálogo + 404), quitando el type="module" porque ya no hay import/export
    for nombre in ("index.html", "404.html"):
        html = (RAIZ / nombre).read_text(encoding="utf-8")
        html = html.replace('<script type="module" src="app.js">', '<script src="app.js">')
        (SALIDA / nombre).write_text(minificar_html(html), encoding="utf-8")

    # Datos y archivos estáticos: se copian tal cual (son datos/config, no código a ofuscar)
    for nombre in ("productos.json", "robots.txt", "sitemap.xml", "site.webmanifest",
                   "favicon.ico", "vercel.json", "LICENSE"):
        origen = RAIZ / nombre
        if origen.exists():
            shutil.copy2(origen, SALIDA / nombre)
    for carpeta in ("assets", "imagen"):
        origen = RAIZ / carpeta
        if origen.exists():
            shutil.copytree(origen, SALIDA / carpeta)

    peso = sum(p.stat().st_size for p in SALIDA.rglob("*") if p.is_file())
    print(f"OK: build pública en {SALIDA} ({peso/1024:.1f} KB)")
    print("No incluye admin/ ni tools/ (no se publican).")


if __name__ == "__main__":
    main()
