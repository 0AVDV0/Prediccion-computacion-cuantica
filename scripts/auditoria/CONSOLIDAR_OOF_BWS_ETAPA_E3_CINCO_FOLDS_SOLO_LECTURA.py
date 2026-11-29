#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 Etapa E3: consolidación de 5 informes OOF sin reentrenar.

Fuente: cinco JSON E1/E2 existentes + informes C y D. Lectura exclusivamente.
Opcional --raiz: compara cada valor histórico incrustado contra NPY real,
verifica SHA de TRAIN, reconstruye pesos y métricas con y_train; no usa eigsh.
Salidas JSON/CSV en --out-base, fuera de Tesis4, modo exclusivo (sin overwrite).
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
from io import StringIO
import hashlib
import json
import math
from pathlib import Path
import struct

N=7483
SPLIT_SEED=1300042
BOOK_SHA='da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
CELL_SHA='496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef'
SCRIPT_E2_SHA='5b527dfeabdd4a21dcdce0fbbf48245eb542aebe27df855e4377a27acee71f7f'
FILE_SHA={
 'AUDITORIA_OOF_E1_PILOTO_FOLD1_RESULTADO.json':'3dc901c2db225ff68b0b6f79bb051e18dad8e30e9ac9ca340a6eea3c0b547eec',
 'AUDITORIA_OOF_E2_FOLD2_RESULTADO.json':'4751e91adbd45b26384718e6e48059e5799665568c3cca87252a8b65244e503e',
 'AUDITORIA_OOF_E2_FOLD3_RESULTADO.json':'4fcd685d36afade03d09fe57280fe77484564b6e548faeb2d6ec20f074109911',
 'AUDITORIA_OOF_E2_FOLD4_RESULTADO.json':'67d50d5e7f5b5a52a6a08b7b35e67f21b62815a2934a23ff296d3ea214027fd4',
 'AUDITORIA_OOF_E2_FOLD5_RESULTADO.json':'8775b2c20e23d05d80791e3db1d1e87ada24732522f5ca42b5212fd87cfe717b',
 'AUDITORIA_OOF_ETAPA_C_EJECUCION_Y_FOLDS_RESULTADO.json':'459fd76996cdd5b6d8e993d3769d9d64faaba770fcdbfa03fa4540aa9e5c70b8',
 'AUDITORIA_OOF_ETAPA_D_CONCORDANCIA_RESULTADO.json':'09a3a3bdbbf126913934e66d2ff7f5b6826c6fe85fc6345fbef36e257739a580',
}
INPUT_SHA={
 'Phi3_train_exact.npy':'6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3',
 'FINE_ERROR_train_difficulty.npy':'44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564',
 'EXT_WEIGHT_train_difficulty.npy':'44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564',
 'EXT_WEIGHT_train_weights.npy':'d4b79177d23db03270dd480a5d94bd41a52c2fcf2d24c1a87a16388f7179b4c6',
 'HELSTROM512_COORDINATES_CACHE.npz':'4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3',
}

def sha_file(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''): h.update(b)
 return h.hexdigest()

def require(c,msg):
 if not c: raise ValueError(msg)

def read_pinned(folder,name):
 path=folder/name
 require(path.is_file(),f'Falta evidencia obligatoria: {path}')
 h=sha_file(path)
 require(h==FILE_SHA[name],f'SHA modificado de {name}: actual {h} esperado {FILE_SHA[name]}')
 return json.loads(path.read_text(encoding='utf-8-sig'))

def stats(err):
 n=len(err)
 return {'n':n,'max_error_absoluto':max(err),
         'mae':math.fsum(err)/n,
         'rmse':math.sqrt(math.fsum(t*t for t in err)/n),
         'exactos':sum(e==0 for e in err),
         'a_tol_1e_minus_6':sum(e<=1e-6 for e in err),
         'a_tol_1e_minus_7':sum(e<=1e-7 for e in err)}

def original_inputs(root,rows_sorted,reported_metrics):
 import numpy as np
 from scipy.special import expit
 from sklearn.metrics import accuracy_score,balanced_accuracy_score,roc_auc_score
 for name,expect in INPUT_SHA.items():
  f=root/name
  require(f.is_file(),f'No existe archivo historico TRAIN: {f}')
  actual=sha_file(f)
  require(actual==expect,f'Fallo SHA del archivo historico {name}: {actual}')
 fine=np.load(root/'FINE_ERROR_train_difficulty.npy',mmap_mode='r',allow_pickle=False)
 ext=np.load(root/'EXT_WEIGHT_train_difficulty.npy',mmap_mode='r',allow_pickle=False)
 weights=np.load(root/'EXT_WEIGHT_train_weights.npy',mmap_mode='r',allow_pickle=False)
 with np.load(root/'HELSTROM512_COORDINATES_CACHE.npz',allow_pickle=False) as z:
  require('y_train' in z.files,'y_train no presente en NPZ')
  y=np.asarray(z['y_train']).reshape(-1)
 require(fine.shape==(N,) and ext.shape==(N,) and weights.shape==(N,), 'Formas de entrada inesperadas')
 require(y.shape==(N,) and set(np.unique(y).tolist())=={0,1},'Etiquetas TRAIN inválidas')
 require(int(np.sum(y==1))==4339 and int(np.sum(y==0))==3144,'Conteo clases incorrecto')
 historico=np.array([r['score_historico'] for r in rows_sorted],dtype=np.float64)
 reproducido=np.array([r['score_reproducido'] for r in rows_sorted],dtype=np.float64)
 require(np.array_equal(historico,np.asarray(fine)), 'Historicos en los JSON NO coinciden exactamente por fila con el archivo FINE NPY')
 require(np.array_equal(np.asarray(fine),np.asarray(ext)),'Dificultades FINE y EXT difieren')
 w_ref=1.0+2.0*expit(-10.0*(2.0*y-1.0)*(np.asarray(ext)-.5))
 w_rec=1.0+2.0*expit(-10.0*(2.0*y-1.0)*(reproducido-.5))
 def metrics(scores):
  pred=(scores>=.5).astype(np.int8)
  return {'accuracy':float(accuracy_score(y,pred)),
          'balanced_accuracy':float(balanced_accuracy_score(y,pred)),
          'roc_auc':float(roc_auc_score(y,scores))}
 mh, mr=metrics(historico),metrics(reproducido)
 expected=reported_metrics['metricas_reconstruidas_fine']
 require(all(abs(mh[k]-expected[alias])<1e-13 for k,alias in
             [('accuracy','acc'),('balanced_accuracy','bal'),('roc_auc','auc')]),
         'Las metricas históricas no concuerdan con etapa D')
 return {
  'validacion_directa_con_NPY':True,'todos_sha256_train_correctos':True,
  'historicos_JSON_iguales_elemento_a_elemento_a_FINE_NPY':True,
  'fine_ext_iguales_valor_a_valor':True,
  'metricas_historico':mh,'metricas_reproducido':mr,
  'delta_metricas_repro_menos_historico':{k:mr[k]-mh[k] for k in mh},
  'error_max_pesos_formula_sobre_dificultad_historica':float(np.max(np.abs(w_ref-weights))),
  'error_max_pesos_formula_sobre_dificultad_reproducida':float(np.max(np.abs(w_rec-weights))),
  'mae_pesos_formula_sobre_dificultad_reproducida':float(np.mean(np.abs(w_rec-weights)))
 }

def consolidate(folder,root=None):
 c=read_pinned(folder,'AUDITORIA_OOF_ETAPA_C_EJECUCION_Y_FOLDS_RESULTADO.json')
 d=read_pinned(folder,'AUDITORIA_OOF_ETAPA_D_CONCORDANCIA_RESULTADO.json')
 expected=c['splits_candidatos_reconstruidos']['FINE_FULL_5FOLD']
 require(expected['n_hold_exactamente_una_vez']==N and expected['cobertura_disjunta_completa'], 'Etapa C sin cobertura')
 require(d['numerico_train']['n_train']==N,'Etapa D sin n_train esperado')
 detail=[]; accumulated=[]; seen=set(); source_sha=None
 for fold in range(1,6):
  name='AUDITORIA_OOF_E1_PILOTO_FOLD1_RESULTADO.json' if fold==1 else f'AUDITORIA_OOF_E2_FOLD{fold}_RESULTADO.json'
  a=read_pinned(folder,name)
  conf,part,comp=a['configuracion'],a['particion'],a['comparacion']; lines=a['por_fila_train_local']
  require(conf['fold']==fold and conf['folds_totales']==5,'Fold incorrecto')
  require(conf['seed_splits']==SPLIT_SEED and conf['seed_ajuste']==SPLIT_SEED+1000*fold,'Semillas distintas')
  require(conf['r_plus']==96 and conf['r_minus']==64 and conf['weights'] is None,'Operador no coincide')
  require(a['fuente']['notebook_sha256']==BOOK_SHA and a['fuente']['celda167_sha256']==CELL_SHA,'Notebook o codigo inconsistente')
  if fold>1: require(a['fuente']['script_sha256']==SCRIPT_E2_SHA,'Script E2 cambió')
  require(len(lines)==part['n_hold']==comp['n_scores']==expected['folds'][fold-1]['n_hold'],'Tamaño HOLD no coincide')
  require(part['n_fit']+part['n_hold']==N and part['interseccion']==0,'Interseccion FIT/HOLD')
  require(part['afm_hold']==expected['folds'][fold-1]['afm_hold'] and part['fm_hold']==expected['folds'][fold-1]['fm_hold'],'Conteos de clase')
  require(part['fm_hold']+part['afm_hold']==part['n_hold'],'Etiquetas HOLD incompletas')
  indices=[r['indice'] for r in lines]
  require(all(type(i) is int and 0<=i<N for i in indices),'Indices TRAIN invalidos')
  require(all(j>i for i,j in zip(indices,indices[1:])),'Indices HOLD no ordenados o repetidos')
  idxhash=hashlib.sha256(b''.join(struct.pack('<q',i) for i in indices)).hexdigest()
  require(idxhash==conf['idx_hold_sha256_int64_le']==expected['folds'][fold-1]['sha256_indices_hold_int64_le'],f'SHA HOLD fold {fold} distinto')
  require(not set(indices)&seen,f'Indices HOLD duplicados entre folds al agregar {fold}')
  seen.update(indices)
  errors=[];pred_equal=0
  for r in lines:
   h,s,e=(r['score_historico'],r['score_reproducido'],r['error_absoluto'])
   require(all(type(v) in (int,float) and math.isfinite(v) for v in (h,s,e)),'Score no finito')
   require(0<=h<=1 and 0<=s<=1,'Score fuera de [0,1]')
   true_diff=abs(s-h)
   require(e==true_diff,'Error por fila no coincide exactamente')
   errors.append(true_diff);pred_equal+=(s>=0.5)==(h>=0.5)
   accumulated.append({'indice_train_local':r['indice'],'fold':fold,'score_reproducido':s,'score_historico':h,'error_absoluto':true_diff})
  v=stats(errors)
  require(math.isclose(v['mae'],comp['error_medio_absoluto'],rel_tol=1e-12,abs_tol=1e-16),'MAE reportado no coincide')
  require(math.isclose(v['rmse'],comp['rmse'],rel_tol=1e-12,abs_tol=1e-16),'RMSE reportado no coincide')
  require(v['max_error_absoluto']==comp['max_error_absoluto'],'Max error reportado no coincide')
  require(v['a_tol_1e_minus_6']==comp['errores_a_tolerancias']['1e-06'] and v['a_tol_1e_minus_7']==comp['errores_a_tolerancias']['1e-07'],'Tolerancias reportadas incorrectas')
  require(pred_equal==comp['prediccion_label_coincide_con_archivo'],'Concordancia decisiones incorrecta')
  v.update({'fold':fold,'n_fit':part['n_fit'],'n_hold':part['n_hold'],'predicciones_coincidentes':pred_equal,'segundos':a['tiempo_ejecucion_s'],
            'afm_hold':part['afm_hold'],'fm_hold':part['fm_hold'],
            'sha256_indice_hold':idxhash,'sha256_informe':FILE_SHA[name]})
  detail.append(v)
 require(len(accumulated)==N and len(seen)==N and seen==set(range(N)), 'Falta cobertura 7.483 o hay indices duplicados')
 require(sum(v['fm_hold'] for v in detail)==4339 and sum(v['afm_hold'] for v in detail)==3144, 'Suma de clases no coincide')
 accumulated.sort(key=lambda v:v['indice_train_local'])
 err=[r['error_absoluto'] for r in accumulated]
 measures=stats(err)
 counts=Counter(err)
 measures.update({'n_folds':5,'n_indices_unicos':len(seen),'n_faltantes':0,'n_duplicados':0,
                  'coincidencia_decisiones':sum((r['score_historico']>=.5)==(r['score_reproducido']>=.5) for r in accumulated),
                  'tiempo_ejecucion_total_s':sum(x['segundos'] for x in detail),
                  'distribucion_error_absoluto':[{'error':e,'n':n} for e,n in sorted(counts.items())],
                  'hash_vector_historico_IEEE754_float32_orden_train':hashlib.sha256(b''.join(struct.pack('<f',r['score_historico']) for r in accumulated)).hexdigest(),
                  'hash_vector_reproducido_IEEE754_float32_orden_train':hashlib.sha256(b''.join(struct.pack('<f',r['score_reproducido']) for r in accumulated)).hexdigest()})
 require(measures['max_error_absoluto']<1e-6 and measures['coincidencia_decisiones']==N,'Falló reproducibilidad numérica')
 report={'tipo':'H2B2A7_ETAPA_E3_CONSOLIDACION_5FOLDS',
         'fecha_utc':datetime.now(timezone.utc).isoformat(),
         'fuentes_sha256':FILE_SHA,'sha256_notebook_pinned':BOOK_SHA,'sha256_celda167_pinned':CELL_SHA,
         'protocolo':{'n_folds':5,'n_train':N,'seed_particion':SPLIT_SEED,'semillas_fit':[SPLIT_SEED+1000*i for i in range(1,6)],'r_plus':96,'r_minus':64,'weights':None,'threshold':0.5},
         'por_fold':detail,'global':measures,
         'concordancia_con_ETAPA_D_documental':{'FINE_EXT_reutilizacion_reportada':d['numerico_train']['fine_ext_igual_byte_a_byte'],
           'error_maximo_pesos_documental':d['numerico_train']['peso_smooth_l2_k10_error_maximo'],
           'metricas_historicas_documentales':d['numerico_train']['metricas_reconstruidas_fine']},
         'validacion_npy_directa':'NO REALIZADA; pasar --raiz para verificar directamente los NPY y etiquetas',
         'limitaciones':['La concordancia actual por fila reproduce outputs numericos, no autentica fecha/cronologia historica.',
                         'El ajuste del soporte Phi3 con TRAIN completo puede implicar evaluacion transductiva; OOF supervisado no garantiza inductividad total.',
                         'Las cinco comparaciones contra el vector historico no constituyen validacion externa VAL/TEST ni prueba de ausencia de toda fuga.',
                         'Los scores historicos de los JSON provienen de los archivos historicos fijados por SHA durante E1/E2; sin --raiz no hay una segunda lectura actual del NPY.'],
         'dictamen':'OOF_TRAIN_5_FOLDS_REPRODUCIDO_NUMERICAMENTE_A_TOLERANCIA_1E-6; NO_AUTENTICA_FECHA'}
 if root is not None:
  direct=original_inputs(root,accumulated,d['numerico_train'])
  report['validacion_npy_directa']=direct
 return report,accumulated

def outputs(report,rows,base):
 # CSV se prepara primero en RAM, para registrar su SHA en JSON.
 sio=StringIO(newline='')
 writer=csv.DictWriter(sio,fieldnames=['indice_train_local','fold','score_reproducido','score_historico','error_absoluto'],lineterminator='\n')
 writer.writeheader();writer.writerows(rows)
 csv_blob=sio.getvalue().encode('utf-8-sig')
 report['csv_orden_train_sha256']=hashlib.sha256(csv_blob).hexdigest()
 json_blob=(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
 pathj=base.with_suffix('.json');pathc=base.with_suffix('.csv')
 for p in (pathj,pathc):
  require(not p.exists(),f'La salida existe y NO se sobrescribe: {p}')
 base.parent.mkdir(parents=True,exist_ok=True)
 with pathc.open('xb') as f:f.write(csv_blob)
 with pathj.open('xb') as f:f.write(json_blob)
 return pathj,pathc

def self_test():
 rows=[{'error_absoluto':0,'score_historico':0.5,'score_reproducido':0.5},
       {'error_absoluto':0.25,'score_historico':0.5,'score_reproducido':0.75}]
 assert stats([r['error_absoluto'] for r in rows])['mae']==0.125
 assert hashlib.sha256(struct.pack('<q',0)+struct.pack('<q',1)).hexdigest()!=hashlib.sha256(bytes(16)).hexdigest()
 assert FILE_SHA['AUDITORIA_OOF_E2_FOLD5_RESULTADO.json'].startswith('8775b2c')
 print('SELF-TEST PASS E3 | agregados, SHA, sin ejecucion de eigsh ni entrenamientos')

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--self-test',action='store_true')
 ap.add_argument('--informes',help='Carpeta con 5 JSON y etapas C y D')
 ap.add_argument('--raiz',help='Opcional: Tesis4 con NPY/NPZ originales, SOLO LECTURA')
 ap.add_argument('--out-base',help='Ruta sin extension para crear JSON + CSV (no sobrescribe)')
 args=ap.parse_args()
 if args.self_test: self_test();return
 if not args.informes or not args.out_base:ap.error('Se requieren --informes y --out-base')
 folder=Path(args.informes).resolve();root=Path(args.raiz).resolve() if args.raiz else None
 out=Path(args.out_base).resolve()
 require(folder.is_dir(),'No existe carpeta de informes')
 if root:require(root.is_dir(),'No existe carpeta Tesis4')
 require(root is None or (out.parent!=root and root not in out.parents),'NO escribir en Tesis4')
 require(out.suffix=='','--out-base debe omitirse extension .json/.csv')
 report,rows=consolidate(folder,root)
 pjson,pcsv=outputs(report,rows,out)
 g=report['global']
 print('E3 COMPLETADA | Indices TRAIN=',g['n_indices_unicos'],'| max error=',g['max_error_absoluto'],'| MAE=',g['mae'])
 print('Decisiones iguales=',g['coincidencia_decisiones'],'| cobertura disjunta completa=',g['n_faltantes']==0)
 print('Histórico NPY directo:',isinstance(report['validacion_npy_directa'],dict))
 print('JSON:',pjson,'\nCSV:',pcsv)
if __name__=='__main__':main()
