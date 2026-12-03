#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 F5-D. Traza de fuente Phi3 previa a los folds OOF (estatica).

SOLO LECTURA de notebook JSON y opcional informe agregado F1.
No ejecuta codigo del notebook, no usa pickle, no abre NPY/NPZ como arreglos,
no inspecciona datasets ni VAL/TEST, no reentrena.
Produce JSON/TXT NUEVOS en Tesis5_DOCUMENTACION/AUDITORIAS/OOF_BWS/F5_ORIGEN_DIFICULTAD.
Una inspeccion de fuente no certifica la cronologia historica ni prueba fuga de etiquetas.
"""
from __future__ import annotations
import ast
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

HOME = Path.home()
NB = HOME / 'OneDrive' / 'Escritorio' / 'Tesis4' / 'ModelosDataset2.ipynb'
F1 = HOME / 'Tesis5_CONSOLIDACION' / 'AUDITORIA_PHI3_ETAPA_F1_SOPORTE_POR_FOLD_RESULTADO.json'
OUT = HOME / 'Tesis5_DOCUMENTACION' / 'AUDITORIAS' / 'OOF_BWS' / 'F5_ORIGEN_DIFICULTAD'
NB_SHA = 'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
C167_SHA = '496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef'

# Celdas que rodean el productor/consumidor Phi3 y el uso posterior de sus NPY.
FOCUS_CELLS = [164, 165, 166, 167, 168, 169, 219]
PATTERNS = {
    'phi3_train_def_uso': r'\b(?:Phi3_train|X3_train_BWS)\b',
    'soporte_phi3': r'(?i)(?:phi3_support|support_triples|support_3|triples|triple_support)',
    'archivos_phi3': r'(?:Phi3_train_exact\.npy|Phi3_support_triples\.npy)',
    'operaciones_soporte': r'(?i)(?:combinations_with_replacement|unique\(|nonzero\(|getnnz\(|support\s*=|triples\s*=)',
    'cv_local': r'(?:oof_difficulty_BWS|StratifiedKFold|X\s*\[\s*idx_fit\s*\]|X\s*\[\s*idx_hold\s*\])',
}
LIMITS = {'phi3_train_def_uso': 18, 'soporte_phi3': 24, 'archivos_phi3': 14,
          'operaciones_soporte': 18, 'cv_local': 9}


def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def source(cell: dict) -> str:
    x=cell.get('source', '')
    return ''.join(x) if isinstance(x, list) else str(x)


def excerpt(lines: list[str], a: int, b: int, maxlen: int = 58) -> str:
    a=max(1,a); b=min(len(lines),b,a+maxlen-1)
    return '\n'.join(f'{j:05d}: {lines[j-1]}' for j in range(a,b+1))


def scan_source(src: str, cell_idx: int) -> dict:
    lines=src.splitlines()
    out={'celda_base_cero': cell_idx,
         'sha256_fuente': hashlib.sha256(src.encode('utf-8')).hexdigest(),
         'lineas_fuente':len(lines), 'hallazgos':{}, 'asignaciones_relevantes':[],
         'funciones_relevantes':[], 'errores_de_analisis':[]}
    for category,reg in PATTERNS.items():
        pat=re.compile(reg)
        hits=[i for i,line in enumerate(lines,1) if pat.search(line)]
        out['hallazgos'][category]={
            'n_lineas':len(hits),
            'evidencias':[{'linea':i,'fuente':excerpt(lines,i-5,i+12,18)}
                          for i in hits[:LIMITS[category]]],
            'truncado':len(hits)>LIMITS[category]}
    try:
        tree=ast.parse(src)
    except SyntaxError as e:
        out['errores_de_analisis'].append(f'SyntaxError AST (inspeccion regex valida): {str(e)[:150]}')
        return out
    for n in ast.walk(tree):
        if isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign)):
            targets=n.targets if isinstance(n,ast.Assign) else [n.target]
            names=[]
            for target in targets:
                names.extend(z.id for z in ast.walk(target) if isinstance(z,ast.Name) and isinstance(z.ctx,ast.Store))
            interesting=[v for v in names if re.search(r'(?i)(phi3|triple|support|X3_train_BWS)',v)]
            if interesting and len(out['asignaciones_relevantes'])<55:
                a=n.lineno; b=getattr(n,'end_lineno',a) or a
                out['asignaciones_relevantes'].append({'variables':sorted(set(interesting)),
                  'lineas':[a,b], 'fuente':excerpt(lines,a,b,48), 'truncado':b-a+1>48})
        elif isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and re.search(r'(?i)(phi3|triple|support|3copy|3_copy)',n.name):
            out['funciones_relevantes'].append({'nombre':n.name,
                'lineas':[n.lineno, n.end_lineno], 'cabecera':excerpt(lines,n.lineno,n.lineno+8,9)})
    out['asignaciones_relevantes'].sort(key=lambda a:a['lineas'][0])
    out['funciones_relevantes'].sort(key=lambda a:a['lineas'][0])
    return out


def f1_summary(path:Path):
    if not path.is_file():
        return {'encontrado':False,'ruta':str(path),
                'nota':'Se conserva F1 como evidencia previa; no se crea ni calcula un sustituto.'}
    with path.open('r',encoding='utf-8') as f: j=json.load(f)
    folds=[]
    for f in j.get('por_fold',[]):
        folds.append({'fold':f.get('fold'),'fit':f.get('fit'),'hold':f.get('hold'),
          'soporte_fit':f.get('triples_soporte_fit'),
          'soporte_global':f.get('triples_soporte_global'),
          'triples_globales_ausentes_en_fit':f.get('triples_globales_ausentes_en_fit'),
          'hold_con_triple_nuevo':f.get('hold_con_algun_triple_no_visto_en_fit')})
    return {'encontrado':True,'ruta':str(path),'sha256':sha256_file(path),
      'tipo':j.get('tipo'), 'metodo':j.get('metodo'),
      'soporte_global':j.get('n_triples_soporte_global'),
      'soporte_archivado_como_conjunto':j.get('soporte_archivado_igual_al_recalculado_como_conjunto'),
      'lectura_etiquetas':j.get('lectura_de_etiquetas'),
      'lectura_val_test':j.get('lectura_de_val_test'),
      'por_fold':folds,
      'suma_hold_con_triple_nuevo':sum(f['hold_con_triple_nuevo'] or 0 for f in folds),
      'nota':'Informe F1 archivado, no nuevo calculo ni prueba causal de fuga de etiquetas.'}


def selftest():
    s='''Phi3_train = make(X_train)\nX3_train_BWS = sp.csr_matrix(Phi3_train)\ntriples = support_triples(X_train)\n'''
    result=scan_source(s, 0)
    assert result['hallazgos']['phi3_train_def_uso']['n_lineas']==2
    assert len(result['asignaciones_relevantes'])>=2
    assert 'triples' in result['asignaciones_relevantes'][-1]['variables']
    # Mismo campo usado al redactar el informe TXT: previene el KeyError F5-D original.
    assert isinstance(result['sha256_fuente'], str) and len(result['sha256_fuente']) == 64
    assert 'SHA fuente: ' + result['sha256_fuente']
    print('SELF-TEST OK: busqueda AST y esquema de SHA fuente para TXT.')


def main():
    if len(sys.argv)==2 and sys.argv[1]=='--self-test':return selftest()
    if len(sys.argv)!=1:raise SystemExit('Uso: python SCRIPT.py [--self-test]')
    print('H2B2A7 | F5-D | Origen de Phi3 y soporte global vs FIT | SOLO LECTURA')
    if not NB.is_file():raise FileNotFoundError(NB)
    observed=sha256_file(NB)
    if observed!=NB_SHA:raise RuntimeError(f'SHA del notebook difiere: {observed}. No continuar.')
    with NB.open('r',encoding='utf-8') as f: j=json.load(f)
    cells=j.get('cells',[])
    if len(cells)!=430:raise RuntimeError('Notebook de numero de celdas diferente del expediente')
    if hashlib.sha256(source(cells[167]).encode('utf-8')).hexdigest()!=C167_SHA:
        raise RuntimeError('Hash de celda 167 no coincide')
    records={}
    for i in FOCUS_CELLS:
        if cells[i].get('cell_type')!='code':
            records[str(i)]={'celda_base_cero':i,'omitida':'No es de codigo'}
        else:
            records[str(i)]=scan_source(source(cells[i]),i)
    f1=f1_summary(F1)
    payload={
      'tipo':'H2B2A7_F5D_PROVENIENCIA_PHI3_SOPORTE_UPSTREAM_INSPECCION_ESTATICA',
      'fecha_utc':dt.datetime.now(dt.timezone.utc).isoformat(),
      'modo':'SOLO_LECTURA_NOTEBOOK_Y_F1_AGREGADO; NO_CELDAS_NO_DATOS_NO_ENTRENAMIENTO_NO_VAL_TEST',
      'notebook':{'ruta':str(NB),'sha256':observed,'celdas_totales':len(cells)},
      'alcance_celdas_base_cero':FOCUS_CELLS,
      'inspeccion_de_codigo':records,
      'f1_informe_existente':f1,
      'advertencias':[
       'El soporte global TRAIN fue construido antes de la particion OOF interna, si el codigo examinado y F1 muestran ese flujo; esto es dependencia transductiva de caracteristicas, no automaticamente fuga de etiquetas.',
       'Los fragmentos de celdas son evidencia estatica: no prueban cronologia ni procedencia del kernel de ejecucion original.',
       'El FIT del operador Helstrom dentro de oof_difficulty_BWS esta aislado; la construccion previa de Phi3 requiere dictamen separado.',
       'El F1 presentado es un informe previo y no nuevo experimento. No se compara contra VAL/TEST.'
      ]}
    text=['H2B2A7 | F5-D | ORIGEN PHI3 Y SOPORTE GLOBAL/FIT | SOLO LECTURA','',
      f'Notebook: {NB}',f'SHA256: {observed}',
      'No se ejecutaron celdas. No se abrieron NPY/NPZ/pickle ni datos VAL/TEST.','',
      'CITAS EN CELDAS: indices desde cero, lineas numeradas desde uno.','']
    for k,record in records.items():
        text.append(f'===== CELDA {k} =====')
        if 'omitida' in record:
            text.append(record['omitida']);continue
        text+=['SHA fuente: '+record['sha256_fuente']]
        if record['errores_de_analisis']:
            text+=record['errores_de_analisis']
        for a in record['asignaciones_relevantes']:
            text.extend([f'ASIGNACION {a["variables"]} L{a["lineas"]}:',a['fuente'],''])
        for cat,x in record['hallazgos'].items():
            text.append(f'TERMINO {cat}: total={x["n_lineas"]} truncado={x["truncado"]}')
            for h in x['evidencias']:
                text.extend([f'  LINEA {h["linea"]}',h['fuente'],''])
        text.append('')
    text+=['','INFORME F1 PREVIO (si disponible):',json.dumps(f1,indent=2,ensure_ascii=False),
      '','DICTAMEN PROVISIONAL: examinar productor y consumidor Phi3, soporte global y comparacion F1; no inferir automaticamente fuga de etiquetas ni validez externa.']
    OUT.mkdir(parents=True,exist_ok=True)
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    json_path=OUT / f'AUDITORIA_F5D_ORIGEN_PHI3_SOPORTE_{stamp}.json'
    txt_path=OUT / f'AUDITORIA_F5D_ORIGEN_PHI3_SOPORTE_{stamp}.txt'
    with json_path.open('x',encoding='utf-8') as f:json.dump(payload,f,ensure_ascii=False,indent=2)
    with txt_path.open('x',encoding='utf-8') as f:f.write('\n'.join(text)+'\n')
    print('OK: fuentes originales intactas; F5-D registrado.')
    print('F1 previo encontrado:',f1.get('encontrado'))
    if f1.get('encontrado'):
        print('F1 soporte global:',f1['soporte_global'],' | HOLD con triple no visto en FIT:',f1['suma_hold_con_triple_nuevo'])
    print('JSON:',json_path)
    print('TXT:',txt_path)

if __name__=='__main__':
    main()
