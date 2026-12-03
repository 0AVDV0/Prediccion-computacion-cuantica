#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
H2B2A7 / F5-B - Traza fuente y cotejo directo del OOF archivado con la dificultad
FINE/EXT. SIN entrenamiento, sin ejecutar el notebook, sin VAL/TEST, sin pickle.

Requisitos: Python 3.9+ y numpy. Los unicos objetos historicos abiertos en lectura
son notebook JSON, 2 NPY de dificultad y CSV E3 congelado. El archivo de pesos se
verifica solo por SHA y tamaño. Salidas JSON/TXT nuevos (modo 'x') en carpeta F5.
"""
from __future__ import annotations

import ast
import csv
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

HOME = Path.home()
RAIZ = HOME / 'OneDrive' / 'Escritorio' / 'Tesis4'
CONS = HOME / 'Tesis5_CONSOLIDACION'
SALIDA = HOME / 'Tesis5_DOCUMENTACION' / 'AUDITORIAS' / 'OOF_BWS' / 'F5_ORIGEN_DIFICULTAD'
NB = RAIZ / 'ModelosDataset2.ipynb'
FINE = RAIZ / 'FINE_ERROR_train_difficulty.npy'
EXT = RAIZ / 'EXT_WEIGHT_train_difficulty.npy'
WEIGHTS = RAIZ / 'EXT_WEIGHT_train_weights.npy'

SHA_NB = 'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
SHA_FINE_EXT = '44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564'
SHA_WEIGHT = 'd4b79177d23db03270dd480a5d94bd41a52c2fcf2d24c1a87a16388f7179b4c6'
SHA_E3_CSV = '9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88'
SHA_E3_HIST_F32 = 'd0158941b977d89f74dbb07b34827af16408b9e1ad64857f0625f3c18debb8ec'
SHA_E3_REPR_F32 = 'ad04c05bfb0ba9aa684da6a78a38719d0efff3d7e39afcdfeb3a1121b1616624'
SHA_CELDAS = {
    167: '496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef',
    168: 'caad1e89566de1b0f09b01d05fae83f5a64ec95282340406b1dc09791e6aafca',
    169: '8508fc84e8aad5f3ea4ecea7ebab58ebe9d453c29cffe8b638f62f5fbe7592fd',
    219: 'c8b2d721ac7493ee65e74f50b2a2dd25df2b4c09fb98514e21e0ac7eba79df26',
}
N = 7483
# Recortes de codigo fuente identificados en F5-A y auditorias previas B/C/D;
# indices del notebook en base cero, lineas de cada celda en base uno.
RANGOS = {
    167: [(1201, 1298), (5072, 5115)],
    168: [(2828, 2920), (4240, 4261)],
    169: [(774, 824), (2828, 2945), (4480, 4507)],
    219: [(2039, 2095), (2109, 2250)],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def check(path: Path, expected: str, label: str) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f'Falta {label}: {path}')
    actual = sha256(path)
    if actual != expected:
        raise RuntimeError(f'SHA256 no coincide para {label}: {path}\nEsperado {expected}\nObservado {actual}')
    return {'archivo': path.name, 'ruta_local': str(path), 'sha256': actual,
            'bytes': path.stat().st_size, 'coincide': True}


def source(cell: dict) -> str:
    v = cell.get('source', '')
    return ''.join(v) if isinstance(v, list) else str(v)


def get_call_name(call: ast.Call) -> str:
    v = call.func
    if isinstance(v, ast.Name):
        return v.id
    if isinstance(v, ast.Attribute):
        if isinstance(v.value, ast.Name):
            return v.value.id + '.' + v.attr
        return v.attr
    return '<llamada>'


def code_calls(src: str, keys: tuple[str, ...]) -> list[dict]:
    parsed = ast.parse(src)
    lines = src.splitlines()
    found = []
    for n in ast.walk(parsed):
        if not isinstance(n, ast.Call):
            continue
        name = get_call_name(n)
        if name not in keys:
            continue
        start, end = n.lineno, n.end_lineno or n.lineno
        s = '\n'.join(lines[start - 1:min(end, start + 42)])
        found.append({'llamada': name, 'linea_inicial': start,
                      'linea_final': end, 'fragmento': s})
    return sorted(found, key=lambda a: (a['linea_inicial'], a['llamada']))


def get_extract(nb: dict) -> tuple[list[dict], list[str]]:
    cells = nb.get('cells')
    if not isinstance(cells, list) or len(cells) != 430:
        raise RuntimeError('Estructura/numero de celdas distinto del cuaderno historico F5-A.')
    infos, textblocks = [], []
    for ix, expected in SHA_CELDAS.items():
        c = cells[ix]
        if c.get('cell_type') != 'code':
            raise RuntimeError(f'Celda {ix} no es codigo')
        s = source(c)
        observed = hashlib.sha256(s.encode('utf-8')).hexdigest()
        if observed != expected:
            raise RuntimeError(f'Huella de celda {ix} no coincide; detener.')
        calls = code_calls(s, ('oof_difficulty_BWS', 'fit_helstrom_BWS',
                              'score_helstrom_BWS', 'np.save'))
        # Exportar SOLO llamadas de OOF y guardados que se refieran directamente
        # a archivos FINE/EXT (nunca los cientos de guardados secundarios).
        calls = [x for x in calls if x['llamada'] != 'np.save' or any(
            nm in x['fragmento'] for nm in (
                'FINE_ERROR_train_difficulty.npy', 'EXT_WEIGHT_train_difficulty.npy'))]
        lns = s.splitlines()
        passages = []
        for lo, hi in RANGOS[ix]:
            hi = min(hi, len(lns))
            if lo > hi:
                continue
            textlines = [f'{num:05d}: {lns[num-1]}' for num in range(lo, hi+1)]
            passages.append({'linea_desde': lo, 'linea_hasta': hi,
                             'fragmento': '\n'.join(textlines)})
            textblocks.append(f'\n--- CELDA {ix} (ordinal {ix+1}), lineas {lo} a {hi} ---\n'
                              + '\n'.join(textlines))
        infos.append({'indice_celda_base_cero': ix, 'ordinal': ix+1,
                      'sha256_fuente': observed,
                      'total_lineas_fuente': len(lns),
                      'llamadas_relevantes': calls,
                      'segmentos_fuente': passages})
    return infos, textblocks


def get_csv_path() -> Path:
    options = [CONS / 'AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_FINAL_RESULTADO.csv',
               CONS / 'AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_DIRECTA.csv']
    for p in options:
        if p.is_file() and sha256(p) == SHA_E3_CSV:
            return p
    existent = [str(p) for p in options if p.is_file()]
    if existent:
        raise RuntimeError('Se hallaron CSV E3, pero ninguno coincide con SHA fijado.\n'
                           + '\n'.join(existent))
    raise FileNotFoundError('No encontre CSV E3 congelado en Tesis5_CONSOLIDACION.\n'
                            'Coloca una COPIA del CSV E3 original en esa carpeta, '
                            'con nombre AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_FINAL_RESULTADO.csv.\n'
                            'El script no ejecuta ni reconstruye modelos.')


def load_difficulty(path: Path) -> np.ndarray:
    x = np.load(path, allow_pickle=False, mmap_mode='r')
    if x.shape != (N,) or x.dtype.kind not in 'fi':
        raise RuntimeError(f'{path.name}: forma/tipo inesperados: {x.shape}, {x.dtype}')
    if not np.all(np.isfinite(x)):
        raise RuntimeError(f'{path.name}: contiene valores no finitos')
    return np.asarray(x, dtype=np.float64)


def read_e3(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    historical = np.full(N, np.nan, dtype=np.float64)
    replicated = np.full(N, np.nan, dtype=np.float64)
    folds = np.zeros(N, dtype=np.int64)
    seen = np.zeros(N, dtype=np.uint8)
    nrows = 0
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'indice_train_local', 'fold', 'score_historico',
                    'score_reproducido', 'error_absoluto'}
        if not required.issubset(reader.fieldnames or []):
            raise RuntimeError(f'CSV E3 carece de columnas: {sorted(required-set(reader.fieldnames or []))}')
        for row in reader:
            ix = int(row['indice_train_local'])
            fold = int(row['fold'])
            if ix < 0 or ix >= N or seen[ix]:
                raise RuntimeError(f'Indice de fila inexistente o duplicado: {ix}')
            if fold not in (1,2,3,4,5):
                raise RuntimeError(f'Fold E3 fuera de 1..5: {fold}')
            h, r, e = float(row['score_historico']), float(row['score_reproducido']), float(row['error_absoluto'])
            if not all(map(math.isfinite, (h, r, e))):
                raise RuntimeError(f'NaN/inf en indice {ix}')
            if abs(abs(h-r)-e) > 2e-12:
                raise RuntimeError(f'Incoherencia score/error en indice {ix}')
            seen[ix] = 1
            folds[ix] = fold
            historical[ix], replicated[ix] = h, r
            nrows += 1
    if nrows != N or not np.all(seen):
        raise RuntimeError('No se cubrieron exactamente las 7483 posiciones TRAIN')
    counts = {str(i): int(np.count_nonzero(folds == i)) for i in range(1,6)}
    return historical, replicated, {'n': nrows, 'folds': counts,
                                   'indices_duplicados': 0, 'indices_faltantes': 0}


def sha_float32(arr: np.ndarray) -> str:
    # Orden TRAIN local, float32 little-endian, byte order C
    return hashlib.sha256(np.asarray(arr, dtype='<f4').tobytes(order='C')).hexdigest()


def numeric_stats(a: np.ndarray, b: np.ndarray) -> dict:
    d = np.abs(a-b)
    return {'n': len(d), 'max_error_abs': float(np.max(d)),
            'mae': float(np.mean(d)), 'rmse': float(np.sqrt(np.mean(d*d))),
            'n_exactamente_iguales_float64': int(np.count_nonzero(a==b)),
            'n_dentro_1e_minus_7': int(np.count_nonzero(d<=1e-7)),
            'n_dentro_1e_minus_6': int(np.count_nonzero(d<=1e-6)),
            'max_error_tras_cast_a_float32': float(np.max(np.abs(a.astype(np.float32).astype(np.float64)-b.astype(np.float32).astype(np.float64))))}


def test_local():
    code = '''def f(X, y):\n    return oof_difficulty_BWS(X, y, folds=5, seed=1, r_plus=96, r_minus=64)\nnp.save("FINE_ERROR_train_difficulty.npy", difficulty_full_FINE)\n'''
    c = code_calls(code, ('oof_difficulty_BWS', 'np.save'))
    assert len(c) == 2 and c[0]['llamada']=='oof_difficulty_BWS'
    assert numeric_stats(np.array([0., 1.]), np.array([0., 1.]))['max_error_abs'] == 0
    print('SELF-TEST OK. No se abrieron fuentes historicas.')


def main():
    print('F5-B | LINEAJE ESTATICO Y COTEJO DIRECTO OOF/DIFFICULTY | SOLO LECTURA')
    if len(sys.argv) == 2 and sys.argv[1] == '--self-test':
        test_local()
        return
    if len(sys.argv) != 1:
        raise RuntimeError('Uso: python SCRIPT.py  (opcional --self-test)')

    files = {'notebook': check(NB, SHA_NB, 'notebook'),
             'fine_difficulty': check(FINE, SHA_FINE_EXT, 'FINE difficulty'),
             'ext_difficulty': check(EXT, SHA_FINE_EXT, 'EXT difficulty'),
             'ext_weights': check(WEIGHTS, SHA_WEIGHT, 'EXT weights')}
    e3path = get_csv_path()
    files['e3_csv'] = check(e3path, SHA_E3_CSV, 'CSV E3')
    with NB.open('r', encoding='utf-8') as f:
        nb = json.load(f)
    inspected, excerpts = get_extract(nb)
    fine = load_difficulty(FINE)
    ext = load_difficulty(EXT)
    e3h,e3r, fold_info = read_e3(e3path)
    if sha_float32(e3h) != SHA_E3_HIST_F32 or sha_float32(e3r) != SHA_E3_REPR_F32:
        raise RuntimeError('Hashes vectoriales de E3 no coinciden con el manifiesto E3 consolidado.')
    huellas = {
        'fine_float32_train_order': sha_float32(fine),
        'ext_float32_train_order': sha_float32(ext),
        'e3_historico_float32_train_order': sha_float32(e3h),
        'e3_reproducido_float32_train_order': sha_float32(e3r),
        'fine_float32_igual_e3_historico': sha_float32(fine) == sha_float32(e3h),
    }
    results = {
        'fine_vs_ext': numeric_stats(fine, ext),
        'fine_vs_e3_historico': numeric_stats(fine, e3h),
        'fine_vs_e3_reproducido': numeric_stats(fine, e3r),
        'e3_historico_vs_reproducido': numeric_stats(e3h, e3r),
        'cobertura_e3': fold_info,
    }
    # Umbrales fijados antes del cotejo: uno para las series historicas y el
    # mismo limite 1e-6 usado en el cierre E3 para la reproduccion numerica.
    passed = (
        results['fine_vs_ext']['max_error_abs'] == 0.0
        and results['fine_vs_e3_historico']['max_error_abs'] <= 1e-7
        and results['fine_vs_e3_reproducido']['max_error_abs'] <= 1e-6
    )
    report = {
        'tipo': 'H2B2A7_F5B_LINAJE_FUENTE_Y_COTEJO_DIFICULTAD_CON_E3',
        'fecha_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'modo': 'LECTURA_NB_JSON_NPY_NO_PICKLE_CSV_E3; SIN_EJECUTAR_NOTEBOOK_NI_ENTRENAR',
        'fuentes_sha256_fijadas': files,
        'celdas_lineaje': inspected,
        'comparaciones': results,
        'huellas_de_vectores_float32_orden_train': huellas,
        'umbrales_predefinidos': {'FINE_vs_EXT': 0.0, 'FINE_vs_E3_historico': 1e-7,
                                  'FINE_vs_E3_reproducido': 1e-6},
        'dictamen_numerico': 'CONCORDANCIA_OOF_DIFICULTAD_PASA' if passed else 'DISCREPANCIA_REQUIERE_INVESTIGACION',
        'no_certifica': [
            'Cronologia autentica del archivo creado en la ejecucion historica',
            'Identidad de datos y transformaciones upstream independientes del fold',
            'Validacion grouped-CV de la dificultad original',
            'Que usar la salida OOF como pesos del full TRAIN equivalga a generalizacion externa',
        ],
        'precaucion': 'OOF E3 emplea los mismos scores que la dificultad historica; verificar valor por fila fortalece procedencia numerica, no certifica origen temporal.',
    }
    lines = [
        'H2B2A7 | F5-B | TRAZABILIDAD ESTATICA Y COTEJO NUMERICO DE DIFICULTAD',
        'Solo lectura. No se ejecutaron celdas ni entrenaron modelos.',
        'Notebook historico y todas las entradas bajo verificacion SHA-256.',
        '', 'PROCEDENCIA DOCUMENTADA',
        'Celda 167: definicion de oof_difficulty_BWS y ajuste FIT-only en el cuerpo de la funcion.',
        'Celda 168: productor FINE full TRAIN y np.save de difficulty_full_FINE.',
        'Celda 169: reutilizacion opcional FINE / calculo alternativo EXT y np.save.',
        'Celda 219: recuperacion EXT -> FINE -> reconstruccion como ultimo recurso.',
        '', 'COMPARACIONES DE 7483 MUESTRAS TRAIN',
    ]
    for k,v in results.items():
        lines.append(f'{k}: {json.dumps(v,ensure_ascii=False)}')
    lines += ['', 'HUELLAS DE VECTORES float32 ORDEN TRAIN',
              json.dumps(huellas, ensure_ascii=False, indent=2),
              '', 'DICTAMEN NUMERICO:', report['dictamen_numerico'],
              '', 'LIMITES: ni la concordancia por fila ni el codigo autentican la cronologia,',
              'las fuentes upstream ni la independencia total del pipeline.',
              '', 'EXTRACTOS AUTENTICADOS DEL NOTEBOOK (indice de celda base cero, linea base uno)']
    lines.extend(excerpts)
    SALIDA.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    base = 'AUDITORIA_F5B_LINAJE_Y_COTEJO_DIFICULTAD_' + stamp
    jp = SALIDA / (base + '.json')
    tp = SALIDA / (base + '.txt')
    with jp.open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write('\n')
    with tp.open('x', encoding='utf-8') as f:
        f.write('\n'.join(lines)+'\n')
    print('DICTAMEN:', report['dictamen_numerico'])
    for k in ('fine_vs_ext','fine_vs_e3_historico','fine_vs_e3_reproducido'):
        print(f"{k}: max abs={results[k]['max_error_abs']:.12g}, n<=1e-6={results[k]['n_dentro_1e_minus_6']}/{N}")
    print('JSON:',jp,'SHA256:',sha256(jp))
    print('TXT: ',tp,'SHA256:',sha256(tp))
    print('NO PUBLICAR EN GIT AUN: entregar ambos informes para auditoria de cierre F5.')


if __name__ == '__main__':
    try:
        main()
    except Exception as ex:
        print('ERROR F5-B:',str(ex),file=sys.stderr)
        sys.exit(1)
