#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 | Etapa F3-A: auditoria ESTATICA de la formula Helstrom.

No importa/ejecuta funciones del notebook historico; no carga NPY, no usa eigsh,
no entrena, no calcula predicciones ni altera los artefactos originales.
Valida por SHA-256 el notebook y su celda 167, extrae via AST exclusivamente
las definiciones seleccionadas y su encadenamiento, para revision posterior.

Ejemplo:
  python AUDITAR_HELSTROM_ETAPA_F3A_FORMULA_Y_SOPORTE_SOLO_LECTURA.py --self-test
  python -u AUDITAR_HELSTROM_ETAPA_F3A_FORMULA_Y_SOPORTE_SOLO_LECTURA.py \
      --notebook "C:\\Users\\javie\\OneDrive\\Escritorio\\Tesis4\\ModelosDataset2.ipynb" \
      --out "C:\\Users\\javie\\Tesis5_CONSOLIDACION\\AUDITORIA_HELSTROM_ETAPA_F3A_FORMULA_Y_SOPORTE_RESULTADO.json"
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

NOTEBOOK_SHA256 = "da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd"
CELL167_SHA256 = "496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef"
CELL_INDEX = 167
FUNCTIONS = (
    "make_helstrom_operator_BWS",
    "safe_eigsh_BWS",
    "fit_helstrom_BWS",
    "project_modes_BWS",
    "sign_score_BWS",
    "score_helstrom_BWS",
    "oof_difficulty_BWS",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_cell_source(nb: dict, index: int) -> str:
    cells = nb.get("cells")
    if not isinstance(cells, list) or len(cells) <= index:
        raise ValueError(f"Notebook incompleto: falta celda indice {index}")
    cell = cells[index]
    if cell.get("cell_type") != "code":
        raise ValueError("La celda 167 no es de codigo")
    src = cell.get("source", "")
    if isinstance(src, list) and all(isinstance(x, str) for x in src):
        return "".join(src)
    if isinstance(src, str):
        return src
    raise ValueError("Formato inesperado de fuente de celda 167")


def dotted_name(node: ast.AST):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else None
    return None


def assigned_literal_constants(tree: ast.Module) -> dict:
    result = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if not (name.startswith(("ETA_", "THRESHOLD_", "EPS_", "DIFF_", "SEED_"))):
                continue
            try:
                value = ast.literal_eval(node.value)
            except (TypeError, ValueError, SyntaxError, RecursionError):
                continue
            if value is None or type(value) in (int, float, bool, str):
                result[name] = {"valor_literal": value, "linea": node.lineno}
    return result


def extract_analysis(src: str) -> dict:
    tree = ast.parse(src, filename="<celda167_estatica>")
    definitions: dict[str, list[ast.FunctionDef]] = {}
    for item in tree.body:
        if isinstance(item, ast.FunctionDef):
            definitions.setdefault(item.name, []).append(item)
    missing = [name for name in FUNCTIONS if name not in definitions]
    if missing:
        raise ValueError(f"Funciones esperadas ausentes de celda 167: {missing}")
    duplicated = [name for name in FUNCTIONS if len(definitions[name]) != 1]
    if duplicated:
        raise ValueError(f"Definiciones duplicadas inesperadas: {duplicated}")

    sections = []
    for name in FUNCTIONS:
        fn = definitions[name][0]
        source_code = ast.get_source_segment(src, fn)
        if source_code is None:
            raise ValueError(f"No pudo extraerse la fuente de {name}")
        calls = sorted({x for node in ast.walk(fn) if isinstance(node, ast.Call)
                        if (x := dotted_name(node.func)) is not None})
        # El listado de llamadas ayuda a detectar operaciones de proyeccion/normalizacion,
        # pero NO pretende certificar matematicamente el efecto del soporte.
        normalization_candidates = sorted({call for call in calls
                                           if any(term in call.lower() for term in
                                                  ("norm", "sqrt", "divide", "clip", "sum", "dot", "einsum"))})
        # Posiciones de divisiones y producto matricial en el codigo fuente original.
        ops = []
        for node in ast.walk(fn):
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.MatMult)):
                fragment = ast.get_source_segment(src, node)
                ops.append({"tipo": "division" if isinstance(node.op, ast.Div) else "producto_matricial",
                            "linea": node.lineno,
                            "expresion": (fragment[:320] if fragment else None)})
        sections.append({
            "nombre": name,
            "linea_1_basada": fn.lineno,
            "ultima_linea_1_basada": fn.end_lineno,
            "fuente_sha256": hashlib.sha256(source_code.encode("utf-8")).hexdigest(),
            "codigo_fuente_exactamente_extraido": source_code,
            "llamadas_detectadas": calls,
            "posibles_operaciones_de_normalizacion": normalization_candidates,
            "operaciones_division_y_producto_matricial": sorted(ops, key=lambda x: x["linea"]),
        })

    by_name = {x["nombre"]: x for x in sections}
    if "project_modes_BWS" not in by_name["score_helstrom_BWS"]["llamadas_detectadas"]:
        raise ValueError("score_helstrom_BWS no invoca project_modes_BWS; revisar fuente")
    if "sign_score_BWS" not in by_name["score_helstrom_BWS"]["llamadas_detectadas"]:
        raise ValueError("score_helstrom_BWS no invoca sign_score_BWS; revisar fuente")
    if "make_helstrom_operator_BWS" not in by_name["fit_helstrom_BWS"]["llamadas_detectadas"]:
        raise ValueError("fit_helstrom_BWS no invoca make_helstrom_operator_BWS")
    if "safe_eigsh_BWS" not in by_name["fit_helstrom_BWS"]["llamadas_detectadas"]:
        raise ValueError("fit_helstrom_BWS no invoca safe_eigsh_BWS")

    return {"funciones": sections, "constantes_historicas_literales": assigned_literal_constants(tree)}


def self_test():
    source = '''ETA_BWS = 0.5\nTHRESHOLD_BWS=0.5\n\ndef make_helstrom_operator_BWS(X,y):\n return X\n\ndef safe_eigsh_BWS(H):\n return H\n\ndef fit_helstrom_BWS(X,y):\n H=make_helstrom_operator_BWS(X,y)\n return safe_eigsh_BWS(H)\n\ndef project_modes_BWS(X,model):\n return X @ model\n\ndef sign_score_BWS(Cp,Cm):\n return Cp/(Cp+Cm)\n\ndef score_helstrom_BWS(X,model):\n Cp,Cm=project_modes_BWS(X,model)\n return sign_score_BWS(Cp,Cm)\n\ndef oof_difficulty_BWS(X,y):\n return score_helstrom_BWS(X,y)\n'''
    audit = extract_analysis(source)
    assert len(audit["funciones"]) == len(FUNCTIONS)
    assert audit["constantes_historicas_literales"]["THRESHOLD_BWS"]["valor_literal"] == 0.5
    fn = next(x for x in audit["funciones"] if x["nombre"] == "sign_score_BWS")
    assert fn["operaciones_division_y_producto_matricial"][0]["tipo"] == "division"
    assert "np.linalg.norm" not in fn["posibles_operaciones_de_normalizacion"]
    try:
        extract_analysis(source.replace("sign_score_BWS", "sign_score_OTHER"))
    except ValueError:
        pass
    else:
        raise AssertionError("No se rechazo funcion ausente")
    print("SELF-TEST PASS F3-A | AST, funciones, encadenamiento; sin eigsh ni entrenamientos")


def audit(notebook: Path, out: Path):
    if not notebook.is_file():
        raise FileNotFoundError(f"Notebook no encontrado: {notebook}")
    if out.suffix.lower() != ".json":
        raise ValueError("El archivo de salida debe terminar en .json")
    if out.resolve() == notebook.resolve():
        raise ValueError("Salida no puede ser notebook historico")
    if out.exists():
        raise FileExistsError(f"Salida existente: {out}. No se sobrescribe.")
    if notebook.parent.resolve() == out.resolve().parent or notebook.parent.resolve() in out.resolve().parents:
        raise ValueError("La salida debe quedar FUERA de Tesis4")
    print("F3-A | Comprobando SHA-256 del notebook historico...", flush=True)
    notebook_hash = sha256_file(notebook)
    if notebook_hash != NOTEBOOK_SHA256:
        raise ValueError(f"SHA notebook distinto: {notebook_hash}. No se analiza fuente no fijada.")
    nb = json.loads(notebook.read_text(encoding="utf-8-sig"))
    src = extract_cell_source(nb, CELL_INDEX)
    src_hash = hashlib.sha256(src.encode("utf-8")).hexdigest()
    if src_hash != CELL167_SHA256:
        raise ValueError(f"SHA celda 167 distinto: {src_hash}. Abortado.")
    print("F3-A | Fuente fijada por SHA. Analizando AST, SIN ejecutar funciones...", flush=True)
    evidence = extract_analysis(src)
    result = {
        "tipo": "H2B2A7_PHI3_ETAPA_F3A_HELSTROM_CODIGO_ESTATICO",
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "alcance": "Solo lectura: SHA notebook y celda167, AST y fuente de 7 funciones; no se ejecuta codigo historico, no hay eigsh ni entrenamientos, no NPY ni VAL/TEST.",
        "fuentes_sha256": {"notebook": notebook_hash, "celda167": src_hash, "script_auditor": sha256_file(Path(__file__))},
        "celda_indice_0": CELL_INDEX,
        "n_lineas_celda": len(src.splitlines()),
        "observaciones": [
            "La extraccion AST no demuestra por si sola el efecto cuantitativo del soporte global sobre las puntuaciones.",
            "Revisar primero project_modes_BWS y sign_score_BWS para identificar divisiones, normalizaciones y cualquier dependencia de la norma total de HOLD.",
            "Una coordenada no observada en FIT es ortogonal al rango no nulo del operador Helstrom ideal construido solo con FIT; analizar autovalores casi cero y cualquier normalizacion posterior.",
            "F2 detecto composiciones repetidas entre FIT y HOLD. Ello es una cuestion distinta de la sensibilidad al soporte F1 y requiere validacion agrupada para inferencias inductivas.",
        ],
        "dictamen": "FUENTE_F3A_EXTRAIDA_Y_AUDITADA_ESTATICAMENTE; PENDIENTE_CONCLUSION_MATEMATICA_F3B",
        **evidence,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("F3-A COMPLETADA | Funciones=", len(evidence["funciones"]), "| notebook y celda SHA coinciden", flush=True)
    print("JSON:", out, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--notebook", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not args.notebook or not args.out:
        parser.error("Debe indicar --notebook y --out (o --self-test)")
    audit(args.notebook, args.out)


if __name__ == "__main__":
    main()
