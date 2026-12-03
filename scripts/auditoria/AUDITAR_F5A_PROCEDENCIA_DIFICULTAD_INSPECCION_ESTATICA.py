#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
H2B2A7 / F5-A. Inspeccion estatica y SOLO LECTURA del origen de dificultades BWS.

Entradas historicas: se abren en modo lectura; NO se ejecutan notebooks,
NO se deserializan NPY/PKL, NO se entrena ni se utiliza VAL/TEST.
Salidas: 2 archivos nuevos (JSON y TXT) en Tesis5_DOCUMENTACION, sin sobrescritura.

Python 3.9+; solo biblioteca estandar.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

USUARIO = Path.home()
ORIGEN = USUARIO / 'OneDrive' / 'Escritorio' / 'Tesis4'
NOTEBOOK = ORIGEN / 'ModelosDataset2.ipynb'
CONSOLIDACION = USUARIO / 'Tesis5_CONSOLIDACION'
SALIDA = USUARIO / 'Tesis5_DOCUMENTACION' / 'AUDITORIAS' / 'OOF_BWS' / 'F5_ORIGEN_DIFICULTAD'
HASH_NOTEBOOK_ESPERADO = 'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
HASH_DIFICULTAD_ESPERADO = '44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564'
HASH_PESOS_ESPERADO = 'd4b79177d23db03270dd480a5d94bd41a52c2fcf2d24c1a87a16388f7179b4c6'
ARCHIVOS_OBJETIVO = {
    'FINE_ERROR_train_difficulty.npy': HASH_DIFICULTAD_ESPERADO,
    'EXT_WEIGHT_train_difficulty.npy': HASH_DIFICULTAD_ESPERADO,
    'EXT_WEIGHT_train_weights.npy': HASH_PESOS_ESPERADO,
}
PATRON_DIRECTO = re.compile(r'FINE_ERROR|EXT_WEIGHT|train_difficulty|smooth.{0,12}l2.{0,12}k10', re.I)
PATRON_FUERTE = re.compile(r'difficulty|dificult|oof|out.of.fold|StratifiedKFold|fold|np\.save|savez|weights', re.I)
PATRON_ESCRITURA = re.compile(r'(np\.save\s*\(|np\.savez|\.tofile\s*\(|\.dump\s*\()', re.I)
PATRON_FOLD = re.compile(r'\boof\b|out.of.fold|\bfold\b|StratifiedKFold|GroupKFold', re.I)
PATRON_DIFICULTAD = re.compile(r'difficulty|dificult|FINE_ERROR|EXT_WEIGHT', re.I)
EXCLUIR_DIRS = {'.git', '.venv', 'venv', '__pycache__', 'node_modules',
                 '.ipynb_checkpoints', 'site-packages', 'dist', 'build'}


def sha256(archivo: Path) -> str:
    h = hashlib.sha256()
    with archivo.open('rb') as f:
        for parte in iter(lambda: f.read(1024 * 1024), b''):
            h.update(parte)
    return h.hexdigest()


def fuente(celda: dict) -> str:
    texto = celda.get('source', '')
    return ''.join(texto) if isinstance(texto, list) else str(texto)


def inspeccionar_celdas(celdas: list) -> list:
    resultado = []
    for i, celda in enumerate(celdas):
        if celda.get('cell_type') != 'code':
            continue
        src = fuente(celda)
        directo = bool(PATRON_DIRECTO.search(src))
        probable = bool(PATRON_DIFICULTAD.search(src) and
                        (PATRON_ESCRITURA.search(src) or PATRON_FOLD.search(src)))
        if not (directo or probable):
            continue
        lineas = src.splitlines()
        indices = [j for j, l in enumerate(lineas) if PATRON_DIRECTO.search(l)]
        indices += [j for j, l in enumerate(lineas)
                    if PATRON_DIFICULTAD.search(l) and
                    (PATRON_ESCRITURA.search(l) or PATRON_FOLD.search(l))]
        if not indices:
            indices = [j for j, l in enumerate(lineas) if PATRON_DIFICULTAD.search(l)]
        indices = sorted(set(indices))
        fragmentos = []
        for j in indices[:35]:
            contexto = []
            for k in range(max(0, j - 2), min(len(lineas), j + 3)):
                contexto.append({'linea': k + 1, 'texto': lineas[k][:360]})
            fragmentos.append({'linea_coincidente': j + 1, 'contexto': contexto})
        resultado.append({
            'indice_celda_base_cero': i,
            'numero_celda_base_uno': i + 1,
            'id_celda': celda.get('id'),
            'sha256_fuente_celda': hashlib.sha256(src.encode('utf-8')).hexdigest(),
            'clase': 'referencia_directa' if directo else 'productora_o_folds_posible',
            'total_lineas_fuente': len(lineas),
            'lineas_coincidentes': len(indices),
            'fragmentos': fragmentos,
        })
    return resultado


def localizar_archivos(raices: list[Path]) -> list:
    encontrados = []
    visitados = set()
    for raiz in raices:
        if not raiz.is_dir():
            continue
        for carpeta, dirs, files in os.walk(raiz, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUIR_DIRS)
            for nombre in sorted(files):
                if nombre not in ARCHIVOS_OBJETIVO:
                    continue
                ruta = Path(carpeta) / nombre
                if str(ruta).lower() in visitados:
                    continue
                visitados.add(str(ruta).lower())
                entrada = {'archivo': nombre,
                           'ruta_local': str(ruta),
                           'sha256_esperado': ARCHIVOS_OBJETIVO[nombre]}
                try:
                    entrada['tamano_bytes'] = ruta.stat().st_size
                    entrada['sha256_observado'] = sha256(ruta)
                    entrada['sha256_coincide'] = (
                        entrada['sha256_observado'] == entrada['sha256_esperado'])
                except (OSError, PermissionError) as ex:
                    entrada['error_lectura'] = f'{type(ex).__name__}: {ex}'
                encontrados.append(entrada)
    return encontrados


def construir_txt(reporte: dict) -> str:
    l = [
        'H2B2A7 | F5-A | EXTRACCION ESTATICA DE PROCEDENCIA DE DIFICULTADES',
        'No se ejecuto ninguna celda. No se abrio ningun NPY como arreglo.',
        f"Notebook: {reporte['notebook']['ruta']}",
        f"SHA-256: {reporte['notebook']['sha256_observado']}",
        f"Celdas totales: {reporte['notebook']['celdas_totales']}",
        f"Celdas de codigo: {reporte['notebook']['celdas_codigo']}",
        f"Celdas candidatas: {len(reporte['celdas_candidatas'])}",
        '', 'ARCHIVOS DE DIFICULTAD Y PESOS (SOLO IDENTIFICACION Y SHA)',
    ]
    if not reporte['archivos_encontrados']:
        l.append('No se localizaron los tres nombres exactos en las dos raices examinadas.')
    for f in reporte['archivos_encontrados']:
        l.append(f"- {f['archivo']}: SHA coincide={f.get('sha256_coincide')}, ruta={f['ruta_local']}")
    l += ['', 'CELDAS CANDIDATAS (indice base cero / ordinal base uno)', '']
    for item in reporte['celdas_candidatas']:
        l.append(f"=== CELDA {item['indice_celda_base_cero']} / {item['numero_celda_base_uno']} "
                 f"| {item['clase']} | SHA fuente {item['sha256_fuente_celda']} ===")
        lineas_vistas = set()
        for frag in item['fragmentos']:
            for x in frag['contexto']:
                if x['linea'] in lineas_vistas:
                    continue
                lineas_vistas.add(x['linea'])
                l.append(f"  {x['linea']:4d}: {x['texto']}")
        l.append('')
    l += [
        'DICTAMEN PROVISIONAL:',
        'Coincidencia de nombre, codigo fuente o huella NO prueba que la dificultad se',
        'produjo historicamente mediante predicciones OOF aisladas por fold.',
        'Siguiente: cotejar productor exacto, indices FIT/HOLD, fuentes supervisadas,',
        'semillas, conservacion del orden de filas y correspondencia dificultad/score.',
    ]
    return '\n'.join(l) + '\n'


def main():
    print('F5-A | Auditoria estatica de origen de dificultad BWS | SOLO LECTURA')
    if not NOTEBOOK.is_file():
        raise RuntimeError('No se encontro el notebook esperado: ' + str(NOTEBOOK))
    hash_real = sha256(NOTEBOOK)
    print('Notebook SHA256:', hash_real)
    if hash_real != HASH_NOTEBOOK_ESPERADO:
        raise RuntimeError('El SHA-256 del notebook NO coincide con el documentado en el corte 10. '
                           'No continuamos para evitar mezclar versiones historicas. '
                           'Esperado: ' + HASH_NOTEBOOK_ESPERADO)
    with NOTEBOOK.open('r', encoding='utf-8') as f:
        nb = json.load(f)
    celdas = nb.get('cells')
    if not isinstance(celdas, list):
        raise RuntimeError('El notebook no contiene una lista de celdas valida.')
    candidatas = inspeccionar_celdas(celdas)
    print('Celdas candidatas:', len(candidatas))
    archivos = localizar_archivos([ORIGEN, CONSOLIDACION])
    print('Archivos historicos coincidentes por nombre encontrados:', len(archivos))
    reporte = {
        'tipo': 'H2B2A7_F5A_INSPECCION_ESTATICA_ORIGEN_DIFICULTAD',
        'fecha_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'modo': 'SOLO_LECTURA_FUENTES_HISTORICAS',
        'notebook': {
            'ruta': str(NOTEBOOK), 'sha256_esperado': HASH_NOTEBOOK_ESPERADO,
            'sha256_observado': hash_real,
            'celdas_totales': len(celdas),
            'celdas_codigo': sum(c.get('cell_type') == 'code' for c in celdas),
        },
        'archivos_encontrados': archivos,
        'celdas_candidatas': candidatas,
        'alcance': 'Busqueda estatica de referencias/posibles productores; sin ejecutar codigo ni reconstruir OOF.',
        'no_certifica': ['cronologia original', 'origen OOF de difficulty',
                        'independencia completa FIT/HOLD', 'ausencia de fuga upstream'],
    }
    SALIDA.mkdir(parents=True, exist_ok=True)
    sello = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    base = 'AUDITORIA_F5A_ORIGEN_DIFICULTAD_' + sello
    ruta_json = SALIDA / (base + '.json')
    ruta_txt = SALIDA / (base + '.txt')
    datos = json.dumps(reporte, ensure_ascii=False, indent=2) + '\n'
    with ruta_json.open('x', encoding='utf-8') as out:
        out.write(datos)
    with ruta_txt.open('x', encoding='utf-8') as out:
        out.write(construir_txt(reporte))
    print('OK: informes creados sin sobrescribir archivos previos.')
    print('JSON:', ruta_json)
    print('TXT: ', ruta_txt)
    print('SHA256 JSON:', sha256(ruta_json))
    print('SHA256 TXT: ', sha256(ruta_txt))
    print('RESULTADO: origen OOF todavia NO certificado; se requiere analisis causal de las celdas.')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f'ERROR F5-A: {e}', file=sys.stderr)
        sys.exit(1)
