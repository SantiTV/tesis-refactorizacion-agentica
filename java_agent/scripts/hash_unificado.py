"""
Algoritmo único de hash de código aplicado para cat 1, 2, 3 y 4.

Regla (la misma para todas las categorías):
  1. Código aplicado de una corrida = mapa {ruta relativa a src/: contenido}.
     - Base: todos los .java de <carpeta>\\src.
     - Si la corrida NO está aprobada y existe <carpeta>\\rejected\\src, sus .java
       sustituyen a los de la base con la misma ruta relativa. Las rutas que solo
       existen en la base se conservan.
  2. Se toman todos los ficheros del mapa cuya ruta empieza por src/main/, en orden
     alfabético de ruta.
  3. Cada fichero se normaliza con normalizar_java (quita comentarios // y /* */,
     y todos los espacios fuera de literales; no toca el contenido de los literales).
  4. Hash = SHA-256 (UTF-8) de la concatenación de "<ruta>\\n<texto normalizado>"
     separados por "\\n==\\n". La ruta forma parte del hash, así que dos ficheros
     con el mismo contenido en rutas distintas no se confunden.

Salida: hash completo (64 caracteres). Para tablas se usan los 12 primeros.

Este módulo sustituye las reglas distintas que había en cat4_hash_soluciones.py
(lista fija de 3 ficheros, sin ruta en el hash) y en cat123_v3_soluciones.py
(solo rejected\\ si existía, sin overlay). Ambos scripts antiguos se dejan sin cambios.
"""

import hashlib
import pathlib

def normalizar_java(texto: str) -> str:
    """Quita comentarios y espacios, respetando literales de cadena y de carácter."""
    salida = []
    i = 0
    n = len(texto)
    while i < n:
        c = texto[i]
        siguiente = texto[i + 1] if i + 1 < n else ""

        # Comentario de línea
        if c == "/" and siguiente == "/":
            while i < n and texto[i] not in "\r\n":
                i += 1
            continue

        # Comentario de bloque
        if c == "/" and siguiente == "*":
            fin = texto.find("*/", i + 2)
            i = n if fin == -1 else fin + 2
            continue

        # Literal de cadena o de carácter: se copia tal cual, con sus escapes
        if c in ('"', "'"):
            cierre = c
            salida.append(c)
            i += 1
            while i < n:
                d = texto[i]
                salida.append(d)
                i += 1
                if d == "\\" and i < n:
                    salida.append(texto[i])
                    i += 1
                    continue
                if d == cierre:
                    break
            continue

        # Espacios en blanco fuera de literales
        if c.isspace():
            i += 1
            continue

        salida.append(c)
        i += 1

    return "".join(salida)



def mapa_codigo(carpeta: pathlib.Path, estado: str) -> dict[str, pathlib.Path]:
    """Mapa {ruta relativa a src/: ruta del fichero} aplicando la regla de overlay."""
    base = carpeta / "src"
    mapa = {}
    if base.exists():
        for p in base.rglob("*.java"):
            mapa[p.relative_to(base).as_posix()] = p
    rej = carpeta / "rejected" / "src"
    if estado != "approved" and rej.exists():
        for p in rej.rglob("*.java"):
            mapa[p.relative_to(rej).as_posix()] = p
    return mapa


def hash_codigo(carpeta: pathlib.Path, estado: str) -> str | None:
    """SHA-256 del código aplicado, o None si la corrida no tiene código."""
    mapa = mapa_codigo(carpeta, estado)
    rutas = sorted(r for r in mapa if r.startswith("main/"))
    if not rutas:
        return None
    partes = []
    for r in rutas:
        texto = mapa[r].read_text(encoding="utf-8", errors="replace")
        partes.append("src/" + r + "\n" + normalizar_java(texto))
    return hashlib.sha256("\n==\n".join(partes).encode("utf-8")).hexdigest()


if __name__ == "__main__":
    print(__doc__)
