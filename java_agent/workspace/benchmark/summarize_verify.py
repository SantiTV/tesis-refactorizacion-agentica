"""Resume salidas de `verify` (o metrics.json): veredicto, deltas y razones.
Uso: python summarize_verify.py archivo1.json [archivo2.json ...]
"""
import json
import os
import sys


def load(path):
    if not os.path.exists(path):
        raise ValueError("el archivo no existe")
    text = open(path, encoding="utf-8-sig", errors="replace").read()
    if not text.strip():
        raise ValueError("archivo vacio: el comando verify fallo (mira el error que salio en pantalla)")
    start = text.find("{")
    if start < 0:
        raise ValueError("no contiene JSON")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    return data


def main():
    for path in sys.argv[1:]:
        print("=" * 72)
        print(os.path.basename(path))
        try:
            data = load(path)
        except Exception as exc:
            print(f"  [ERROR] {exc}")
            continue
        v = data.get("verification", data)
        print(f"  approved={v.get('approved')}  compile={v.get('compile_success')}  "
              f"tests={v.get('tests_success')}  sonar={v.get('sonar_success')}")
        metrics = v.get("metrics") or {}
        for name, m in metrics.items():
            if isinstance(m, dict):
                print(f"  {name:26} {m.get('before'):>8g} -> {m.get('after'):>8g}   delta {m.get('delta'):+g}")
        for reason in v.get("reasons", []):
            print(f"  RAZON: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
