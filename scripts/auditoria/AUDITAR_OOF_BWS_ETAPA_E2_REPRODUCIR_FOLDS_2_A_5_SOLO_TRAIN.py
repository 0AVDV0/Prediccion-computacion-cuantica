#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 — E2: reproducir numericamente de modo AISLADO folds 2, 3, 4 o 5 de dificultad FINE.

Regla central: fuente del notebook identificada por SHA; solo se compilan definiciones
seleccionadas de funciones originales; NO se ejecuta ninguna celda completa.
Entradas historicas: lectura solamente, TRAIN. Salida JSON nueva; nunca sobrescribe.
El argumento --preflight NO llama fit/eigsh; --run-fold SI ejecuta 2 eigsh costosos.
Un solo fold por invocacion; no se reejecuta el fold 1; cierre posterior separado.
"""
from __future__ import annotations
import argparse
import ast
import builtins
import gc
import hashlib
import importlib.metadata
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import platform
import sys
import symtable
import time
import warnings

# Respetar configuracion existente del usuario; reducir exceso de hilos cuando no hay ajuste.
for var in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
    os.environ.setdefault(var, '4')

import numpy as np
import scipy
import scipy.sparse as sp
from scipy.sparse.linalg import LinearOperator, eigsh, ArpackNoConvergence
from sklearn.model_selection import StratifiedKFold

NOTEBOOK_SHA = 'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
CELL167_SHA = '496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef'
SOURCE_HASHES = {
    'Phi3_train_exact.npy': '6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3',
    'FINE_ERROR_train_difficulty.npy': '44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564',
    'HELSTROM512_COORDINATES_CACHE.npz': '4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3',
}
N, D, SEED, FOLDS, RPLUS, RMINUS = 7483, 8399, 1300042, 5, 96, 64
EXPECTED_HOLD_SHA256 = {
    2: 'a5f9575f2ad44a85aa560bae6c3952e52c05ff1bb64d5bb33b5245c3281306f9',
    3: '0f1f19f39b0e4e15bbca0154596927fdb2b7f7db3d351dd68ca9e05ae2986fbb',
    4: '9f5110e582215bd01e10db8ff5d9152c5b07e7abd6b9d50bc2f81d88cf9dcaea',
    5: '4b81c7e1c3b46a75ce24ff82fc5d8b26ac27966ff667b25eb8862df177486812',
}
REQUIRED = ('make_helstrom_operator_BWS', 'safe_eigsh_BWS', 'fit_helstrom_BWS',
            'project_modes_BWS', 'sign_score_BWS', 'score_helstrom_BWS')


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def cell_source(cell: dict) -> str:
    s = cell.get('source', '')
    return ''.join(s) if isinstance(s, list) else str(s)


def read_notebook_pinned(path: Path):
    if hash_file(path) != NOTEBOOK_SHA:
        raise ValueError('SHA del notebook historico no coincide: abortando')
    nb = json.loads(path.read_text(encoding='utf-8-sig'))
    if len(nb.get('cells', [])) <= 168:
        raise ValueError('Notebook incompleto: faltan celdas 167/168')
    src = cell_source(nb['cells'][167])
    if hashlib.sha256(src.encode('utf-8')).hexdigest() != CELL167_SHA:
        raise ValueError('SHA del codigo de celda 167 no coincide: abortando')
    return src


def extract_functions_and_constants(source: str):
    """Extrae SOLO funciones de la celda verificada y constantes literales simples.

    No ejecuta ninguna asignacion, importacion, grafica o celda del notebook.
    """
    tree = ast.parse(source)
    defs = {item.name: item for item in tree.body if isinstance(item, ast.FunctionDef)}
    missing = sorted(set(REQUIRED) - set(defs))
    if missing:
        raise ValueError(f'Faltan funciones: {missing}')
    selected = []
    for name in REQUIRED:
        fn = defs[name]
        if fn.decorator_list or fn.returns is not None or getattr(fn, 'type_params', []):
            raise ValueError(f'Funcion inesperadamente decorada/anotada: {name}')
        selected.append(fn)
    constants = {}
    for item in tree.body:
        if not isinstance(item, ast.Assign) or len(item.targets) != 1:
            continue
        target = item.targets[0]
        if not isinstance(target, ast.Name):
            continue
        name = target.id
        if not name.isupper() or name.startswith('_'):
            continue
        try:
            val = ast.literal_eval(item.value)
        except (ValueError, TypeError, SyntaxError, RecursionError):
            continue
        if type(val) in (int, float, str, bool) or val is None:
            constants[name] = val
    return selected, constants


def unresolved_symbols(selected, env):
    """Use Python's lexical scope table, including nested functions/except names.

    A naive AST Load/Store walk incorrectly flags local nested `matvec`
    and exception-local `error` as undefined globals. This scanner never
    executes notebook code, and still detects genuinely missing globals.
    """
    module = ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[]))
    table = symtable.symtable(ast.unparse(module), '<BWS_celda167_pinned>', 'exec')
    referenced_globals = set()

    def visit(scope):
        if scope.get_type() != 'module':
            for symbol in scope.get_symbols():
                if symbol.is_referenced() and symbol.is_global():
                    referenced_globals.add(symbol.get_name())
        for child in scope.get_children():
            visit(child)

    visit(table)
    return sorted(referenced_globals - set(env) - set(vars(builtins)))


def isolated_env(source: str, *, compile_only=True):
    selected, constants = extract_functions_and_constants(source)
    env = {
        '__builtins__': builtins.__dict__,
        'np': np, 'scipy': scipy, 'sp': sp, 'gc': gc, 'warnings': warnings,
        'LinearOperator': LinearOperator, 'eigsh': eigsh,
        'ArpackNoConvergence': ArpackNoConvergence, 'StratifiedKFold': StratifiedKFold,
    }
    env.update(constants)
    env.update({name: None for name in REQUIRED})
    missing = unresolved_symbols(selected, env)
    if missing:
        raise RuntimeError('Simbolos globales no resueltos: ' + ', '.join(missing) +
                           '. No se ejecuta el fold; compartir este mensaje para ajustar el aislamiento.')
    if compile_only:
        # Solo definiciones de las seis funciones; sus cuerpos NO se ejecutan al compilar.
        module = ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[]))
        exec(compile(module, '<funciones_BWS_de_celda_167_pinned>', 'exec'), env)
    return env, constants


def get_y(cache_path: Path):
    with np.load(cache_path, allow_pickle=False) as a:
        if 'y_train' not in a.files:
            raise ValueError('No existe y_train en el cache verificado')
        y = np.asarray(a['y_train']).reshape(-1)
    if len(y) != N or not np.isin(y, [0, 1]).all():
        raise ValueError('Las etiquetas TRAIN son invalidas')
    return y.astype(np.int8, copy=False)


def splits_for_y(y):
    splits = list(StratifiedKFold(n_splits=FOLDS, shuffle=True,
                                  random_state=SEED).split(np.zeros(len(y)), y))
    coverage = np.zeros(len(y), dtype=np.int8)
    for f, (fit, hold) in enumerate(splits, start=1):
        if np.intersect1d(fit, hold).size:
            raise ValueError(f'Interseccion FIT/HOLD en fold {f}')
        coverage[hold] += 1
    if not np.all(coverage == 1):
        raise ValueError('Cobertura OOF incorrecta')
    return splits


def hash_int64(indices):
    return hashlib.sha256(np.asarray(indices, dtype='<i8').tobytes()).hexdigest()


def inspect_inputs(root: Path, notebook: Path, fold: int, verify_hashes=True):
    if not root.is_dir():
        raise FileNotFoundError(root)
    for name, expected in SOURCE_HASHES.items():
        p = root / name
        if not p.is_file():
            raise FileNotFoundError(f'Falta archivo TRAIN: {p}')
        if verify_hashes and hash_file(p) != expected:
            raise ValueError(f'SHA distinto en {name}: ABORTADO')
    src = read_notebook_pinned(notebook)
    env, constants = isolated_env(src)
    if constants.get('THRESHOLD_BWS') != 0.5:
        raise ValueError('El umbral historico no es 0.5')
    X = np.load(root / 'Phi3_train_exact.npy', mmap_mode='r', allow_pickle=False)
    h = np.load(root / 'FINE_ERROR_train_difficulty.npy', mmap_mode='r', allow_pickle=False)
    if X.shape != (N, D) or X.dtype != np.complex64:
        raise ValueError(f'Phi3 TRAIN inesperado: {X.shape} {X.dtype}')
    if h.shape != (N,) or h.dtype != np.float64:
        raise ValueError(f'Dificultad TRAIN inesperada: {h.shape} {h.dtype}')
    y = get_y(root / 'HELSTROM512_COORDINATES_CACHE.npz')
    splits = splits_for_y(y)
    if fold not in EXPECTED_HOLD_SHA256:
        raise ValueError('Solo se admiten folds 2, 3, 4 y 5')
    fit, hold = splits[fold - 1]
    # Huella de indices reconstruidos en etapa C; coordenadas TRAIN base cero.
    if hash_int64(hold) != EXPECTED_HOLD_SHA256[fold]:
        raise ValueError(f'Indice HOLD fold {fold} no coincide con etapa C: abortando')
    return X, h, y, fit, hold, env, constants


def memory_check():
    try:
        import psutil
    except ImportError as exc:
        raise RuntimeError('Se requiere psutil para controlar RAM disponible (pip install psutil)') from exc
    vm = psutil.virtual_memory()
    free_gib = vm.available / (1024 ** 3)
    if free_gib < 8.0:
        raise MemoryError(f'RAM disponible {free_gib:.2f} GiB <8 GiB; cerrar programas y reintentar')
    return {'total_gib': round(vm.total / (1024 ** 3), 2),
            'disponible_antes_gib': round(free_gib, 2)}


def audit(args):
    notebook, root, out = Path(args.notebook), Path(args.raiz), Path(args.out)
    if out.exists():
        raise FileExistsError(f'La salida ya existe; no se sobrescribe: {out}')
    if out.suffix.lower() != '.json':
        raise ValueError('Salida E2 debe ser .json')
    if out.resolve() == notebook.resolve():
        raise ValueError('No utilizar notebook como archivo de salida')
    if root.resolve() == out.resolve().parent or root.resolve() in out.resolve().parents:
        raise ValueError('La salida debe estar FUERA de la carpeta historica Tesis4')
    print(f'E2 | Fold {args.fold} | Validando hashes y funciones historicas; SOLO TRAIN...', flush=True)
    X, hist, y, fit, hold, env, constants = inspect_inputs(root, notebook, args.fold)
    ram = memory_check()
    result = {
        'tipo': 'H2B2A7_OOF_E2_REPRODUCCION_NUMERICA_FOLD',
        'fecha_utc': datetime.now(timezone.utc).isoformat(),
        'alcance': 'Solo TRAIN; reproduccion nueva de un fold 2-5; no autentica cronologia historica',
        'fuente': {'script_sha256': hash_file(Path(__file__)), 'notebook_sha256': NOTEBOOK_SHA, 'celda167_sha256': CELL167_SHA,
                   'artefactos_sha256': SOURCE_HASHES},
        'configuracion': {'fold': args.fold, 'folds_totales': FOLDS, 'seed_splits': SEED,
                          'seed_ajuste': SEED + 1000 * args.fold, 'r_plus': RPLUS,
                          'r_minus': RMINUS, 'weights': None,
                          'idx_hold_sha256_int64_le': hash_int64(hold)},
        'particion': {'n_fit': int(len(fit)), 'n_hold': int(len(hold)),
                      'interseccion': int(np.intersect1d(fit, hold).size),
                      'afm_hold': int(np.sum(y[hold] == 0)),
                      'fm_hold': int(np.sum(y[hold] == 1))},
        'entorno': {'python': sys.version.split()[0], 'numpy': np.__version__,
                   'scipy': scipy.__version__, 'scikit_learn': importlib.metadata.version('scikit-learn'),
                   'plataforma': platform.platform(), 'ram': ram},
    }
    if args.preflight:
        result['veredicto'] = 'PREFLIGHT_E2_APTO; SIN FIT NI EIGSH'
        result['constantes_bws_literales'] = {k: v for k, v in constants.items() if 'BWS' in k}
        print('E2 PREFLIGHT | FOLD=', args.fold, '| FIT=', len(fit), '| HOLD=', len(hold),
              '| RAM libre=', ram['disponible_antes_gib'], 'GiB', flush=True)
    else:
        print(f'E2 | Ajustando Helstrom ORIGINAL sin pesos: fold={args.fold}, 96+64 modos.', flush=True)
        print('Indices FIT=', len(fit), 'HOLD=', len(hold),
              '| RAM libre inicial=', ram['disponible_antes_gib'], 'GiB', flush=True)
        t0 = time.perf_counter()
        # Fancy indexing crea copia PRIVADA en RAM. El fichero Phi3 es memmap SOLO LECTURA.
        X_fit = X[fit]
        y_fit = y[fit]
        try:
            model = env['fit_helstrom_BWS'](X_fit, y_fit, r_plus=RPLUS,
                                             r_minus=RMINUS, weights=None,
                                             seed=SEED + 1000 * args.fold)
        finally:
            del X_fit
            gc.collect()
        print(f'E2 | Fold {args.fold} | Ajuste terminado; puntuando HOLD...', flush=True)
        # Asegurar copia de la matriz HOLD para no modificar datos originales.
        X_hold = X[hold]
        try:
            scores = np.asarray(env['score_helstrom_BWS'](X_hold, model), dtype=np.float64).reshape(-1)
        finally:
            del X_hold, model
            gc.collect()
        elapsed = time.perf_counter() - t0
        if len(scores) != len(hold) or not np.all(np.isfinite(scores)):
            raise ValueError('Scores no finitos o longitud incorrecta')
        original = np.asarray(hist[hold], dtype=np.float64)
        diff = np.abs(scores - original)
        result['comparacion'] = {
            'n_scores': int(len(scores)),
            'max_error_absoluto': float(diff.max()),
            'error_medio_absoluto': float(diff.mean()),
            'rmse': float(np.sqrt(np.mean(diff ** 2))),
            'mediana_abs': float(np.median(diff)),
            'errores_a_tolerancias': {str(t): int(np.count_nonzero(diff <= t))
                                       for t in (1e-2, 1e-3, 1e-4, 1e-5, 1e-6, 1e-7)},
            'prediccion_label_coincide_con_archivo': int(np.sum((scores >= 0.5) == (original >= 0.5))),
            'minimo_score_nuevo': float(scores.min()),
            'maximo_score_nuevo': float(scores.max()),
        }
        result['tiempo_ejecucion_s'] = round(elapsed, 3)
        # Guardar 1497 comparaciones por fila para auditoria: NO se publica automaticamente en Git.
        result['por_fila_train_local'] = [
            {'indice': int(i), 'score_reproducido': float(s),
             'score_historico': float(h), 'error_absoluto': float(e)}
            for i, s, h, e in zip(hold, scores, original, diff)
        ]
        result['veredicto'] = 'E2_FOLD_REPRODUCIDO; COMPARAR_ERRORES_POR_FILA'
        print(f'E2 | Fold {args.fold} | max_error=', result['comparacion']['max_error_absoluto'],
              'MAE=', result['comparacion']['error_medio_absoluto'], flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')
    print('E2 | Informe nuevo:', out, '| veredicto:', result['veredicto'], flush=True)


def self_test():
    source = '''THRESHOLD_BWS=0.5\nETA_BWS=0.5\ndef make_helstrom_operator_BWS(X,y):\n return (X, y)\ndef safe_eigsh_BWS(X):\n return X\ndef fit_helstrom_BWS(X,y):\n return np.asarray(X)\ndef project_modes_BWS(X, model):\n return X\ndef sign_score_BWS(X, Y):\n return X\ndef score_helstrom_BWS(X, model):\n return model\n'''
    env, const = isolated_env(source)
    assert const['THRESHOLD_BWS'] == .5
    assert env['fit_helstrom_BWS']([1, 2], [0, 1]).shape == (2,)
    y = np.array([0, 1]*23 + [0,1], dtype=np.int8)
    splits = splits_for_y(y)
    assert len(splits) == 5 and all(len(np.intersect1d(t,h)) == 0 for t,h in splits)
    assert sum(map(lambda x: len(x[1]), splits)) == len(y)
    assert hash_int64([0,1]) == hashlib.sha256(np.array([0,1], dtype='<i8').tobytes()).hexdigest()
    # Tests regression for nested local function name and exception-as binding.
    nested = ("THRESHOLD_BWS=0.5\n"
              "def make_helstrom_operator_BWS(X,y):\n"
              " def matvec(v):\n  return np.asarray(v)\n"
              " try:\n  raise RuntimeError('prueba')\n"
              " except RuntimeError as error:\n  assert str(error) == 'prueba'\n"
              " return matvec(X)\n"
              "def safe_eigsh_BWS(X):\n return X\n"
              "def fit_helstrom_BWS(X,y):\n return np.asarray(X)\n"
              "def project_modes_BWS(X, model):\n return X\n"
              "def sign_score_BWS(X, Y):\n return X\n"
              "def score_helstrom_BWS(X, model):\n return model\n")
    env2, _ = isolated_env(nested)
    assert np.array_equal(env2['make_helstrom_operator_BWS']([1, 2], [0, 1]), [1, 2])
    # Missing real globals are still rejected.
    broken = nested.replace('return matvec(X)', 'return nonexistent_global_for_test(X)')
    try:
        isolated_env(broken)
    except RuntimeError as exc:
        assert 'nonexistent_global_for_test' in str(exc)
    else:
        raise AssertionError('No detecto simbolo global realmente no resuelto')
    assert set(EXPECTED_HOLD_SHA256) == {2, 3, 4, 5}
    assert all(len(v) == 64 for v in EXPECTED_HOLD_SHA256.values())
    print('SELF-TEST PASS E2 | scopes matvec/error, folds 2-5, hash; sin eigsh', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--self-test', action='store_true')
    group.add_argument('--preflight', action='store_true')
    group.add_argument('--run-fold', action='store_true')
    parser.add_argument('--fold', type=int, choices=(2,3,4,5))
    parser.add_argument('--notebook')
    parser.add_argument('--raiz')
    parser.add_argument('--out')
    args = parser.parse_args()
    if args.self_test:
        self_test(); return
    if args.fold is None:
        parser.error('Indique --fold 2, 3, 4 o 5')
    if not (args.notebook and args.raiz and args.out):
        parser.error('Se requieren --notebook --raiz --out')
    audit(args)


if __name__ == '__main__':
    main()
