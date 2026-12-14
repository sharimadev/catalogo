#!/usr/bin/env python3
"""Copia imágenes a /imagen y sincroniza el campo 'imagen' de productos.json.

Cada archivo de origen debe llamarse como el SKU (ej. GRA-001.jpg).
Se copia a imagen/<id>.<ext> y se actualiza el producto.

Uso:
  python tools/procesar_imagenes.py CARPETA_ORIGEN [--simular]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXTENSIONES = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".svg"}


def cargar(ruta: Path) -> list[dict]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if not isinstance(datos, list):
        sys.exit("productos.json debe ser un arreglo.")
    return datos


def guardar(ruta: Path, datos: list[dict]) -> None:
    shutil.copy2(ruta, ruta.with_suffix(".json.bak"))
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporal.replace(ruta)


def listar_imagenes(origen: Path) -> list[Path]:
    return [p for p in sorted(origen.iterdir())
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in EXTENSIONES]


def sincronizar(origen: Path, destino: Path, productos: list[dict], simular: bool) -> tuple[int, list[str]]:
    por_sku = {str(p.get("sku", "")).lower(): p for p in productos}
    sin_producto, copiadas = [], 0
    for imagen in listar_imagenes(origen):
        producto = por_sku.get(imagen.stem.lower())
        if producto is None:
            sin_producto.append(imagen.name)
            continue
        nombre = f"{producto['id']}{imagen.suffix.lower()}"
        if not simular:
            destino.mkdir(exist_ok=True)
            shutil.copy2(imagen, destino / nombre)
            producto["imagen"] = f"{destino.name}/{nombre}"
        copiadas += 1
        print(f"{imagen.name} -> {destino.name}/{nombre}")
    return copiadas, sin_producto


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("origen", type=Path)
    parser.add_argument("--json", type=Path, default=RAIZ / "productos.json")
    parser.add_argument("--destino", type=Path, default=RAIZ / "imagen")
    parser.add_argument("--simular", action="store_true", help="No escribe nada.")
    args = parser.parse_args()

    if not args.origen.is_dir():
        sys.exit("La carpeta de origen no existe.")
    productos = cargar(args.json)
    copiadas, sin_producto = sincronizar(args.origen, args.destino, productos, args.simular)
    if not args.simular and copiadas:
        guardar(args.json, productos)
    print(f"\nProcesadas: {copiadas}. Sin producto (SKU no encontrado): {len(sin_producto)}")
    for nombre in sin_producto:
        print(f"  - {nombre}")


if __name__ == "__main__":
    main()
