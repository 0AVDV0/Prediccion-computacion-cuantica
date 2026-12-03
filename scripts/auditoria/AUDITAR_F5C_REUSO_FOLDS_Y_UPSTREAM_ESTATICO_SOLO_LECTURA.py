#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7/F5-C. Auditoria estatica del aislamiento OOF, reuse y Phi3 upstream.

No ejecuta el notebook, no entrena, no lee NPY/NPZ/pickle ni VAL/TEST.
Lee SOLO el notebook JSON historico bajo SHA256; escribe nuevos JSON y TXT en
Tesis5_DOCUMENTACION/AUDITORIAS/OOF_BWS/F5_ORIGEN_DIFICULTAD.
La inspeccion estatica no certifica la ruta historica de ejecucion ni fold safety global.
"""
from __future__ import annotations
import ast
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path.home()
NB = ROOT / 'OneDrive' / 'Escritorio' / 'Tesis4' / 'ModelosDataset2.ipynb'
OUT = ROOT / 'Tesis5_DOCUMENTACION' / 'AUDITORIAS' / 'OOF_BWS' / 'F5_ORIGEN_DIFICULTAD'
SHA_NB = 'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
SHA_CELL = {
    167: '496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef',
    168: 'caad1e89566de1b0f09b01d05fae83f5a64ec95282340406b1dc09791e6aafca',
    169: '8508fc84e8aad5f3ea4ecea7ebab58ebe9d453c29cffe8b638f62f5fbe7592fd',
    219: 'c8b2d721ac7493ee65e74f50b2a2dd25df2b4c09fb98514e21e0ac7eba79df26',
}

TRACK = (
    'X3_train_BWS', 'y_train_BWS', 'Phi3_train_exact.npy',
    'Phi3_support_triples.npy', 'transfer_splits_A4_AQ4.npz',
    'SEED_BWS', 'SEED_FINE', 'SEED_EXT',
    'DIFF_RPLUS_CONFIRM_BWS', 'DIFF_RMINUS_CONFIRM_BWS',
    'DIFF_RPLUS_CONFIRM_FINE', 'DIFF_RMINUS_CONFIRM_FINE',
    'DIFF_RPLUS_EXT', 'DIFF_RMINUS_EXT', 'DIFF_FOLDS_EXT',
    'CAN_REUSE_FULL_FINE_EXT', 'CAN_REUSE_FINE_DIFFICULTY_EXT',
    'difficulty_full_FINE', 'difficulty_full_EXT',
)
# Enumerar busqueda acotada para no emitir miles de lineas del cuaderno.
UPSTREAM_TERMS = (
    'X3_train_BWS =', 'y_train_BWS =', 'Phi3_train_exact.npy',
    'Phi3_support_triples.npy', 'transfer_splits_A4_AQ4.npz',
    'np.load(', 'StratifiedKFold(', 'CAN_REUSE_FULL_FINE_EXT =',
    'CAN_REUSE_FINE_DIFFICULTY_EXT =',
)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def source(cell: dict) -> str:
    s = cell.get('source', '')
    return ''.join(s) if isinstance(s, list) else str(s)


def snippet(lines: list[str], a: int, b: int, max_lines: int=65) -> str:
    a = max(a, 1)
    b = min(b, len(lines), a + max_lines - 1)
    return '\n'.join(f'{ix:05d}: {lines[ix-1]}' for ix in range(a, b+1))


def tracked_assignments(code: str, ix: int) -> list[dict]:
    tree = ast.parse(code)
    lines = code.splitlines()
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            continue
        targets = n.targets if isinstance(n, ast.Assign) else [n.target]
        targetnames = set()
        for t in targets:
            targetnames.update(x.id for x in ast.walk(t) if isinstance(x, ast.Name))
        relevant = sorted(targetnames.intersection(TRACK))
        if not relevant:
            continue
        a, b = n.lineno, n.end_lineno or n.lineno
        out.append({'celda_base_cero': ix, 'variables': relevant,
                    'lineas': [a, b], 'extracto':snippet(lines, a, b, 50),
                    'truncado': (b - a + 1) > 50})
    return sorted(out, key=lambda x:x['lineas'][0])


def source_segments(code: str, terms: tuple[str,...], per_term: int=8) -> dict:
    lines = code.splitlines()
    out={}
    for term in terms:
        # Para terminos con =, buscar asignaciones completas en una sola linea.
        ids=[i for i,s in enumerate(lines) if term in s]
        if not ids:
            continue
        arr=[]
        for i in ids[:per_term]:
            arr.append({'linea':i+1,'extracto':snippet(lines, i-3, i+12, 16)})
        out[term]={'coincidencias_total':len(ids),'extractos':arr}
    return out


def call_name(n:ast.Call)->str:
    if isinstance(n.func, ast.Name): return n.func.id
    if isinstance(n.func, ast.Attribute): return n.func.attr
    return ''


def oof_function_check(code: str) -> dict:
    t=ast.parse(code)
    fs=[n for n in t.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=='oof_difficulty_BWS']
    if len(fs)!=1: raise RuntimeError('Esperaba una definicion univoca de oof_difficulty_BWS en celda 167.')
    f=fs[0]
    lines=code.splitlines()
    calls=[n for n in ast.walk(f) if isinstance(n,ast.Call)]
    splitters=[n for n in calls if call_name(n)=='StratifiedKFold']
    fits=[n for n in calls if call_name(n)=='fit_helstrom_BWS']
    scorings=[n for n in calls if call_name(n)=='score_helstrom_BWS']
    if len(splitters)!=1 or len(fits)!=1 or len(scorings)!=1:
        raise RuntimeError('Patron OOF distinto del auditado; no extrapolar.')
    fit=fits[0];score=scorings[0]
    vals=[ast.unparse(arg) for arg in fit.args]
    keys={kw.arg:ast.unparse(kw.value) for kw in fit.keywords}
    sargs=[ast.unparse(arg) for arg in score.args]
    splitter_keys={kw.arg:ast.unparse(kw.value) for kw in splitters[0].keywords}
    # Evidencia directa en el cuerpo de la funcion, no sobre dependencias externas.
    has_fit_features= any('X[idx_fit]' in z.replace(' ','') for z in vals)
    has_fit_labels= any('y[idx_fit]' in z.replace(' ','') for z in vals)
    has_hold_features= any('X[idx_hold]' in z.replace(' ','') for z in sargs)
    has_no_weights=keys.get('weights')=='None'
    return {'celda':167,'lineas_funcion':[f.lineno, f.end_lineno],
            'splitter':splitter_keys, 'argumentos_fit':vals,
            'kwargs_fit':keys, 'argumentos_score':sargs,
            'fit_recibe_X_idx_fit':has_fit_features,
            'fit_recibe_y_idx_fit':has_fit_labels,
            'score_recibe_X_idx_hold':has_hold_features,
            'weights_none_en_funcion':has_no_weights,
            'codigo_definicion':snippet(lines,f.lineno,min(f.end_lineno,f.lineno+98),100),
            'dictamen_local':('CODIGO_USA_FIT_Y_HOLD_DENTRO_FUNCION'
                             if all((has_fit_features,has_fit_labels,has_hold_features,has_no_weights))
                             else 'REVISAR_MANUALMENTE_PATRON_OOF')}


def reuse_guards(code: str)->list[dict]:
    t=ast.parse(code); lines=code.splitlines(); result=[]
    for node in ast.walk(t):
        if not isinstance(node, ast.Assign):continue
        tg=[x.id for q in node.targets for x in ast.walk(q) if isinstance(x,ast.Name)]
        if not any(x in ('CAN_REUSE_FULL_FINE_EXT','CAN_REUSE_FINE_DIFFICULTY_EXT') for x in tg):continue
        ast_expr=ast.unparse(node.value)
        result.append({'variable':next(x for x in tg if x.startswith('CAN_REUSE_')),
                       'lineas':[node.lineno,node.end_lineno],
                       'expresion_ast':ast_expr,
                       'fuente':snippet(lines,node.lineno,node.end_lineno,65),
                       'compara_orden_de_filas':bool(re.search(r'array_equal|indice|indices|hash|sha256',ast_expr,re.I)),
                       'verifica_configuracion':bool(re.search(r'SEED|RPLUS|RMINUS|FOLDS|CONFIG',ast_expr,re.I))})
    return sorted(result,key=lambda x:x['lineas'][0])


def selftest():
    x='''def oof_difficulty_BWS(X,y,folds,r_plus,r_minus,seed):\n    splitter=StratifiedKFold(n_splits=folds,shuffle=True,random_state=seed)\n    for idx_fit,idx_hold in splitter.split(X,y):\n        model=fit_helstrom_BWS(X[idx_fit],y[idx_fit],r_plus=r_plus,r_minus=r_minus,weights=None)\n        z=score_helstrom_BWS(X[idx_hold],model)\n    return z\n'''
    v=oof_function_check(x)
    assert v['dictamen_local']=='CODIGO_USA_FIT_Y_HOLD_DENTRO_FUNCION'
    assert 'Phi3_train_exact.npy' in source_segments('x="Phi3_train_exact.npy"',('Phi3_train_exact.npy',))
    print('SELF-TEST OK: AST local y busqueda; no se abrieron fuentes historicas.')


def main():
    if len(sys.argv)==2 and sys.argv[1]=='--self-test':return selftest()
    if len(sys.argv)!=1:raise SystemExit('Uso: python SCRIPT.py [--self-test]')
    print('F5-C | AUDITORIA ESTATICA FOLDS / REUTILIZACION / UPSTREAM | SOLO LECTURA')
    if not NB.is_file():raise FileNotFoundError(NB)
    observed=digest(NB)
    if observed!=SHA_NB:raise RuntimeError('Notebook con SHA diferente; detenida la auditoria. Esperado '+SHA_NB+' observado '+observed)
    with NB.open('r',encoding='utf-8') as fp: nb=json.load(fp)
    cells=nb.get('cells',[])
    if len(cells)!=430:raise RuntimeError('Numero de celdas inesperado; detener')
    codes={}
    for ix,hash_expected in SHA_CELL.items():
        if cells[ix].get('cell_type')!='code':raise RuntimeError(f'La celda {ix} no es codigo')
        src=source(cells[ix]); h=hashlib.sha256(src.encode('utf-8')).hexdigest()
        if h!=hash_expected:raise RuntimeError(f'La celda {ix} tiene SHA inesperado')
        codes[ix]=src
    fcheck=oof_function_check(codes[167])
    reuse=reuse_guards(codes[169])
    assignments=[]
    for ix,src in codes.items():
        assignments.extend(tracked_assignments(src,ix))
    # Otras celdas se exploran por referencia o definicion de Phi3 sin evaluar su contenido.
    global_hits=[]
    for ix,c in enumerate(cells):
        if c.get('cell_type')!='code':continue
        s=source(c); lines=s.splitlines()
        matches=[(k, [j+1 for j,l in enumerate(lines) if k in l])
                 for k in ('Phi3_train_exact.npy', 'Phi3_support_triples.npy',
                           'transfer_splits_A4_AQ4.npz')]
        matches=[{'termino':k,'total':len(h),'primeras_lineas':h[:8]} for k,h in matches if h]
        if matches:global_hits.append({'celda':ix,'referencias':matches})
    scanned={str(ix):source_segments(codes[ix],UPSTREAM_TERMS,per_term=5) for ix in sorted(codes)}
    risks=[
        {'id':'R1','alcance':'Riesgo de reutilizacion EXT',
         'detalle':'El codigo de CAN_REUSE_FULL_FINE_EXT comprueba existencia en globals y longitud, pero la inspeccion no identifica validacion de SHA, orden, seed ni hiperparametros. La identidad numerica F5-B de los archivos archivados es un control posterior.'},
        {'id':'R2','alcance':'Soporte y transformaciones Phi3 upstream',
         'detalle':'Separar la preparacion previa de X3_train_BWS de la particion OOF. El uso de X[idx_fit]/X[idx_hold] no comprueba que el soporte o transformaciones se ajustaran solo dentro de FIT. F1-F4 muestran el impacto de imponer FIT-only.'},
        {'id':'R3','alcance':'Composiciones repetidas',
         'detalle':'StratifiedKFold usa la etiqueta y no garantiza aislamiento por composicion entre FIT y HOLD. F2 ya detecto solapamiento composicional; F4 implemento un protocolo separado agrupado.'},
        {'id':'R4','alcance':'Cronologia original',
         'detalle':'Ni codigo, ni igualdad de hashes, ni F5-B permiten identificar cual rama de ejecucion dio lugar originalmente a los bytes guardados.'},
    ]
    payload={'tipo':'H2B2A7_F5C_AUDITORIA_ESTATICA_FOLDS_REUSO_UPSTREAM',
             'fecha_utc':dt.datetime.now(dt.timezone.utc).isoformat(),
             'modo':'SOLO_LECTURA_NOTEBOOK_JSON; NO_REENTRENA; NO_VAL_TEST',
             'notebook':{'archivo':NB.name,'sha256':observed,'numero_celdas':len(cells)},
             'sha_celdas':{str(k):v for k,v in SHA_CELL.items()},
             'codigo_funcion_oof':fcheck,'guardas_de_reutilizacion':reuse,
             'asignaciones_relevantes':assignments,
             'referencias_de_representacion_por_celda':global_hits,
             'fragmentos_busqueda_prioritaria':scanned,
             'riesgos_y_limites':risks,
             'conclusion':'Patron interno OOF verificado solo en la fuente; independencia global de la preparacion Phi3 y cronologia historica NO CERTIFICADAS.'}
    lines=['H2B2A7 | F5-C | AUDITORIA ESTATICA: FOLDS, REUSO Y UPSTREAM','',
           f'Notebook SHA256 {observed}',
           f'Patron interno OOF: {fcheck["dictamen_local"]}',
           'No se ejecutaron celdas. No se abrieron NPY, NPZ, pickle, VAL ni TEST.','',
           'GUARDAS DE REUTILIZACION EXT:']
    for g in reuse:
        lines+=['',f' - {g["variable"]} (lineas {g["lineas"]})',g['fuente'],
                f' - Comprueba hashes/indices: {g["compara_orden_de_filas"]}',
                f' - Comprueba seeds/rangos: {g["verifica_configuracion"]}']
    lines+=['','ASIGNACIONES CLAVE (CITAR NUMERO DE CELDA + LINEA):']
    for a in assignments:
        if any(v in ('X3_train_BWS','y_train_BWS','SEED_BWS','SEED_FINE','SEED_EXT',
                     'DIFF_RPLUS_CONFIRM_FINE','DIFF_RMINUS_CONFIRM_FINE',
                     'DIFF_RPLUS_EXT','DIFF_RMINUS_EXT','DIFF_FOLDS_EXT') for v in a['variables']):
            lines+=['',f'Celda {a["celda_base_cero"]}, vars {a["variables"]}, lineas {a["lineas"]}',a['extracto']]
    lines+=['','FUENTES DE PHI3 LOCALIZADAS (CELDA + LINEA):']
    for z in global_hits:
        lines.append(f'Celda {z["celda"]}: {z["referencias"]}')
    lines+=['','RIESGOS QUE CONTINUAN ABIERTOS:']
    for r in risks:lines.append(f'{r["id"]} {r["alcance"]}: {r["detalle"]}')
    lines+=['','DICTAMEN: '+payload['conclusion']]
    OUT.mkdir(parents=True,exist_ok=True)
    suffix=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    pathj=OUT/f'AUDITORIA_F5C_FOLDS_REUSO_UPSTREAM_{suffix}.json'
    patht=OUT/f'AUDITORIA_F5C_FOLDS_REUSO_UPSTREAM_{suffix}.txt'
    with pathj.open('x',encoding='utf-8') as fp:json.dump(payload,fp,indent=2,ensure_ascii=False)
    with patht.open('x',encoding='utf-8') as fp:fp.write('\n'.join(lines)+'\n')
    print('OK: extraccion estatica completada. No hay dictamen de ausencia de fuga upstream.')
    print('JSON:',pathj)
    print('TXT:',patht)

if __name__=='__main__':
    main()
