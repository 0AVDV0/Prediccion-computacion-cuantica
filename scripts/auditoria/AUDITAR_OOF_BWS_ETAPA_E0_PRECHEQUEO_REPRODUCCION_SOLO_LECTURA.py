#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 - Etapa E0: condiciones previas a reproduccion OOF.

Inspecciona el notebook y los artefactos TRAIN sin ejecutarlo ni ajustar modelos.
NO hace fit/eigsh, NO lee VAL/TEST ni pickle, NO modifica archivos originales.
La salida nueva se crea exclusivamente si no existe.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import importlib.metadata
import json
import platform
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

SHA = {
    "notebook": "da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd",
    "Phi3_train_exact.npy": "6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3",
    "FINE_ERROR_train_difficulty.npy": "44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564",
    "EXT_WEIGHT_train_difficulty.npy": "44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564",
    "HELSTROM512_COORDINATES_CACHE.npz": "4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3",
}
CELL167 = "496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef"
N = 7483
D = 8399
SEED = 1300042
MODE_PLUS, MODE_MINUS = 96, 64
FUNCS = ["make_helstrom_operator_BWS", "safe_eigsh_BWS", "fit_helstrom_BWS",
         "project_modes_BWS", "sign_score_BWS", "score_helstrom_BWS", "oof_difficulty_BWS"]


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while True:
            b = f.read(4*1024*1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def cell_text(cell):
    s = cell.get('source', '')
    return ''.join(s) if isinstance(s, list) else str(s)


def parse_static_assignments(src, key):
    """Only enumerate AST assignments: never evaluate source."""
    tree = ast.parse(src)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == key for t in targets):
                value = node.value
                try:
                    literal = ast.literal_eval(value)
                    if not isinstance(literal, (str, int, float, bool, type(None))):
                        literal = "NO_LITERAL_SIMPLE"
                except (ValueError, TypeError, SyntaxError, RecursionError):
                    literal = "NO_LITERAL_SIMPLE"
                found.append({"linea": node.lineno, "literal": literal,
                              "expresion": (ast.get_source_segment(src, value) or '')[:200]})
    return found


def defs_and_calls(src):
    tree = ast.parse(src)
    functions = {f.name: f for f in tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
    rows = []
    for name in FUNCS:
        if name not in functions:
            rows.append({"nombre": name, "definida": False})
            continue
        node = functions[name]
        direct_calls = sorted({a.func.id for a in ast.walk(node) if isinstance(a, ast.Call) and isinstance(a.func, ast.Name)})
        rows.append({"nombre": name, "definida": True, "linea": node.lineno,
                     "hasta": node.end_lineno,
                     "llamadas_locales_en_celda": [c for c in direct_calls if c in functions],
                     "llamadas_externas_o_builtins": [c for c in direct_calls if c not in functions]})
    return rows


def version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "NO_INSTALADO"


def inspect_numpy(root, name, expected, expected_shape=None, npz_keys=None):
    p = root / name
    if not p.is_file():
        return {"archivo": name, "existe": False, "problema": "ARCHIVO_AUSENTE"}
    h = sha256(p)
    item = {"archivo": name, "existe": True, "bytes": p.stat().st_size,
            "sha256": h, "coincide_sha_fijado": (h == expected)}
    if h != expected:
        item["problema"] = "HASH_DIFERENTE: NO_USAR_EN_REPRODUCCION"
        return item
    if p.suffix == '.npz':
        with np.load(p, allow_pickle=False) as archive:
            item['claves'] = sorted(archive.files)
            if npz_keys:
                item['claves_esperadas'] = [k for k in npz_keys if k in archive.files]
                if 'y_train' in archive.files:
                    y = np.asarray(archive['y_train']).reshape(-1)
                    item['y_train_n'] = int(len(y))
                    item['y_train_n_afm'] = int(np.sum(y == 0))
                    item['y_train_n_fm'] = int(np.sum(y == 1))
                    item['y_train_valida'] = bool(len(y) == N and np.isin(y, [0, 1]).all())
    elif p.suffix == '.npy':
        v = np.load(p, mmap_mode='r', allow_pickle=False)
        item['shape'] = list(v.shape)
        item['dtype'] = str(v.dtype)
        item['shape_esperada'] = list(expected_shape) if expected_shape else None
        item['shape_valida'] = bool(tuple(v.shape) == tuple(expected_shape)) if expected_shape else True
        if len(v) and name.endswith('difficulty.npy'):
            item['rango_muestral'] = [float(np.min(v)), float(np.max(v))]
    return item


def audit(args):
    notebook, root, out = Path(args.notebook), Path(args.raiz), Path(args.out)
    if out.exists():
        raise FileExistsError(f"La salida ya existe; se protege la evidencia: {out}")
    if not notebook.is_file():
        raise FileNotFoundError(f"Notebook no encontrado: {notebook}")
    h = sha256(notebook)
    if h != SHA['notebook']:
        raise ValueError(f"Notebook SHA diferente. Se cancela: {h}")
    nb = json.loads(notebook.read_text(encoding='utf-8-sig'))
    cells = nb.get('cells', [])
    if len(cells) <= 169:
        raise ValueError('Faltan celdas necesarias')
    src167 = cell_text(cells[167])
    h167 = hashlib.sha256(src167.encode('utf-8')).hexdigest()
    if h167 != CELL167:
        raise ValueError('Código de celda 167 no coincide con SHA previo')
    funcs = defs_and_calls(src167)
    missing = [x['nombre'] for x in funcs if not x['definida']]
    threshold = []
    other_patterns = []
    for i, cell in enumerate(cells):
        if cell.get('cell_type') != 'code':
            continue
        s = cell_text(cell)
        if 'THRESHOLD_BWS' in s:
            try:
                matches = parse_static_assignments(s, 'THRESHOLD_BWS')
                threshold.extend([{'celda_0': i, **m} for m in matches])
            except SyntaxError as err:
                other_patterns.append({'celda_0': i, 'error_ast': str(err)[:200]})
    arts = [
        inspect_numpy(root, 'Phi3_train_exact.npy', SHA['Phi3_train_exact.npy'], (N,D)),
        inspect_numpy(root, 'FINE_ERROR_train_difficulty.npy', SHA['FINE_ERROR_train_difficulty.npy'], (N,)),
        inspect_numpy(root, 'EXT_WEIGHT_train_difficulty.npy', SHA['EXT_WEIGHT_train_difficulty.npy'], (N,)),
        inspect_numpy(root, 'HELSTROM512_COORDINATES_CACHE.npz', SHA['HELSTROM512_COORDINATES_CACHE.npz'], npz_keys=['y_train']),
    ]
    try:
        import psutil
        mem = {'ram_total_gib': round(psutil.virtual_memory().total / (1024**3),2),
               'ram_disponible_gib': round(psutil.virtual_memory().available / (1024**3),2)}
    except ImportError:
        mem = {'ram': 'psutil no instalado (opcional)'}
    flags = {
        'notebook_pinned': True,
        'funciones_clave_completas': not missing,
        'artefactos_train_pinned': all(a.get('existe') and a.get('coincide_sha_fijado') for a in arts),
        'formas_train_validas': all(a.get('shape_valida', True) for a in arts),
        'etiquetas_train_validas': arts[-1].get('y_train_valida', False),
        'threshold_historico_0_5_literal_encontrado': any(x['literal'] == 0.5 for x in threshold),
    }
    report = {
        'tipo': 'H2B2A7_ETAPA_E0_PRECHEQUEO_REPRODUCCION_OOF_SOLO_LECTURA',
        'fecha_utc': datetime.now(timezone.utc).isoformat(),
        'alcance': 'Solo TRAIN; código fuente estatico; NPY mmap y SHA; no fit/eigsh/no VAL/TEST/no pickle',
        'notebook': {'sha256': h, 'celdas': len(cells), 'sha256_celda167': h167,
                     'contador_ejecucion_celda167': cells[167].get('execution_count')},
        'protocolo_objetivo': {'folds': 5, 'seed': SEED, 'r_plus': MODE_PLUS, 'r_minus': MODE_MINUS,
                               'comparar_por_fila': 'FINE_ERROR_train_difficulty.npy'},
        'funciones_requeridas': funcs,
        'faltantes_funciones': missing,
        'declaraciones_threshold_BWS': threshold,
        'problemas_ast_otros': other_patterns,
        'artefactos_train': arts,
        'entorno': {'python': sys.version.split()[0], 'plataforma': platform.platform(),
                   'numpy': np.__version__, 'scipy': version('scipy'),
                   'scikit_learn': version('scikit-learn'), 'psutil': version('psutil'), **mem},
        'controles': flags,
        'veredicto': 'PRECHEQUEO_DOCUMENTAL; NO SE REPRODUJERON SCORES OOF NI MODELOS',
        'advertencias': [
          'Se requiere estudiar definiciones originales antes de aislar su ejecucion: no ejecutar celdas completas ni utilizar el operador BWS final ponderado para los folds.',
          'Este informe no autentica ejecucion historica, seeds por fold, criterios de convergencia o versiones originales.',
          'Phi3_train_exact fue construido con soporte descubierto globalmente en TRAIN; la OOF es potencialmente transductiva en covariables.',
          'Si alguna bandera de integridad es falsa, no iniciar reejecucion numerica.',
        ],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('ETAPA E0 COMPLETADA | NO se ejecutaron modelos')
    print('Funciones faltantes:', missing)
    print('Controles:', flags)
    print('Versiones:', {k: report['entorno'][k] for k in ['python','numpy','scipy','scikit_learn']})
    print('Salida:', out)


def self_test():
    src = "THRESHOLD_BWS=0.5\ndef oof_difficulty_BWS(X,y):\n    return helper(X)\ndef helper(X):\n    return X\n"
    assert parse_static_assignments(src, 'THRESHOLD_BWS')[0]['literal'] == 0.5
    assert parse_static_assignments('THRESHOLD_BWS = value', 'THRESHOLD_BWS')[0]['literal'] == 'NO_LITERAL_SIMPLE'
    assert len(defs_and_calls(src)) == len(FUNCS)
    with tempfile.TemporaryDirectory() as t:
        f=Path(t)/'a'
        f.write_bytes(b'abc')
        assert sha256(f) == hashlib.sha256(b'abc').hexdigest()
    print('SELF-TEST PASS | AST, SHA, umbral, funciones; sin ejecucion del notebook')


def main():
    pa=argparse.ArgumentParser(description=__doc__)
    pa.add_argument('--self-test',action='store_true')
    pa.add_argument('--notebook')
    pa.add_argument('--raiz')
    pa.add_argument('--out')
    a=pa.parse_args()
    if a.self_test:
        self_test()
        return
    if not all((a.notebook,a.raiz,a.out)):
        pa.error('Se requieren --notebook --raiz --out')
    audit(a)

if __name__=='__main__':
    main()
