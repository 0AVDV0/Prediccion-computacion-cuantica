#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 | F4-C: consolidación auditada de los 5 folds Helstrom agrupados.

No entrena, no ejecuta eigsh, no lee pickle, no cambia fuentes históricas.
Verifica SHA-256, particiones F4-A, scores/etiquetas de cada CSV,
consistencia con cada JSON y modos NPZ, y calcula métricas OOF globales.

Ejemplo:
  python CONSOLIDAR_HELSTROM_F4C_CINCO_FOLDS_AGRUPADOS_SOLO_LECTURA.py --self-test
  python CONSOLIDAR_HELSTROM_F4C_CINCO_FOLDS_AGRUPADOS_SOLO_LECTURA.py \
    --base "C:\\Users\\javie\\Tesis5_CONSOLIDACION" \
    --out-base "C:\\Users\\javie\\Tesis5_CONSOLIDACION\\AUDITORIA_F4C_CONSOLIDACION_AGRUPADA"

Salida: <out-base>.json y <out-base>.csv. Nunca sobrescribe archivos.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score, confusion_matrix

N, D, F = 7483, 8399, 5
EXPECTED_F4A_JSON = '1e4bd9a0c32c4ac61f3193a54e92978dab4ae1e1a23ba2ddd88f0c63605b5208'
EXPECTED_F4A_NPZ = '9b0605027e0b535bb86825428ae851ad0cbfaaae2f0b6634845330be51fb8b12'
EXPECTED_E3_CSV = '9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88'
EXPECTED_SCRIPT_F4B = '8977fcefe70990902d7ed40d14c90bb83a50225520c45cdcd99d6618344dfaf9'
EXPECTED_HOLD_HASHES = {
    1:'862c1933ae8a6ce07713b2c0a06192fe8fbeaae070b7998740280f417a600c87',
    2:'68743088d8e555e2814bf494eb2e635b413d145a46882ba4b7cb208b0714e3e1',
    3:'fe37144bf5aa20208ca0c1899848649b903d9852c1c46d5a5b8576dbd7f3e17a',
    4:'8171dcafc77b31e10bacc3248d86b24b91826bbaefdd8b36dc9e385f3f0d008f',
    5:'80f9ac08e22c68a481f7ef5abfe6f497fcf5464406211cfb6c1f0a87a2aa8ee1',
}
CSV_COLUMNS = ('indice_train_local', 'fold', 'etiqueta',
               'score_agrupado_fit_only_sin_renorm',
               'score_agrupado_fit_only_con_renorm_sensibilidad',
               'masa_fuera_soporte_fit')


def insist(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as file:
        for part in iter(lambda: file.read(2**20), b''):
            h.update(part)
    return h.hexdigest()


def hash_indices(v):
    return hashlib.sha256(np.asarray(v, dtype='<i8').tobytes()).hexdigest()


def metrics(y, s):
    y = np.asarray(y, dtype=np.int64)
    s = np.asarray(s, dtype=np.float64)
    pred = (s >= 0.5).astype(np.int64)
    matrix = confusion_matrix(y, pred, labels=[0,1])
    return dict(n=int(len(y)), afm=int(np.sum(y==0)), fm=int(np.sum(y==1)),
                accuracy=float(accuracy_score(y,pred)),
                balanced_accuracy=float(balanced_accuracy_score(y,pred)),
                roc_auc=float(roc_auc_score(y,s)),
                matriz_confusion_orden_real_0_1_pred_0_1=matrix.tolist(),
                aciertos=int(np.sum(y==pred)))


def compare_metrics(actual, reported, context):
    for field in ('n','afm','fm','accuracy','balanced_accuracy','roc_auc'):
        insist(field in reported, f'{context}: falta métrica {field}')
        a, b = actual[field], reported[field]
        insist(int(a)==int(b) if field in ('n','afm','fm') else abs(a-float(b))<=1e-12,
               f'{context}: métrica {field} difiere: {a} != {b}')


def load_f4a(base):
    j = base/'AUDITORIA_F4A_PARTICIONES_AGRUPADAS_RESULTADO.json'
    p = base/'F4A_PARTICIONES_AGRUPADAS_SOLO_TRAIN.npz'
    insist(j.exists() and p.exists(), 'Faltan artefactos F4-A JSON/NPZ')
    insist(sha256(j)==EXPECTED_F4A_JSON, 'F4-A JSON no coincide con SHA fijado')
    insist(sha256(p)==EXPECTED_F4A_NPZ, 'F4-A NPZ no coincide con SHA fijado')
    d = json.loads(j.read_text(encoding='utf-8'))
    insist(d['tipo']=='H2B2A7_F4A_PREFLIGHT_SPLITS_AGRUPADOS_SIN_ENTRENAMIENTO',
           'Tipo JSON F4-A inesperado')
    with np.load(p, allow_pickle=False) as z:
        y = np.asarray(z['label_por_train_local'], dtype=np.int64)
        groups = np.asarray(z['group_id_por_train_local'], dtype=np.int64)
        fits, holds = [], []
        for f in range(1,F+1):
            fit = np.asarray(z[f'fold{f}_idx_fit_train_local'], dtype=np.int64)
            hold = np.asarray(z[f'fold{f}_idx_hold_train_local'], dtype=np.int64)
            fits.append(fit); holds.append(hold)
    insist(y.shape==(N,) and groups.shape==(N,) and np.array_equal(np.bincount(y,minlength=2),[3144,4339]),
           'Etiquetas o grupos F4-A inesperados')
    seen = np.zeros(N, dtype=np.int64)
    for f,(fit,hold) in enumerate(zip(fits,holds),1):
        insist(len(fit)+len(hold)==N and np.array_equal(np.sort(np.r_[fit,hold]),np.arange(N)),
               f'Fold {f}: índices FIT/HOLD no complementarios')
        insist(not np.intersect1d(groups[fit],groups[hold]).size,
               f'Fold {f}: grupos FIT/HOLD solapados')
        insist(hash_indices(hold)==EXPECTED_HOLD_HASHES[f],
               f'Fold {f}: huella de índices HOLD incorrecta')
        rf=d['por_fold'][f-1]
        insist(rf['fold']==f and rf['fit']==len(fit) and rf['hold']==len(hold),
               f'Fold {f}: reporte F4-A incompatible')
        seen[hold]+=1
    insist(np.all(seen==1), 'Los HOLD no cubren TRAIN exactamente una vez')
    return d, y, groups, fits, holds


def load_e3(base, y):
    path=base/'AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_DIRECTA.csv'
    insist(path.is_file() and sha256(path)==EXPECTED_E3_CSV,
           'CSV histórico E3 faltante o SHA distinto del auditado')
    historical=np.full(N, np.nan, dtype=np.float64)
    reproduced=np.full(N, np.nan, dtype=np.float64)
    with path.open('r',encoding='utf-8-sig',newline='') as fh:
        reader=csv.DictReader(fh)
        insist({'indice_train_local','score_historico','score_reproducido'} <= set(reader.fieldnames or []),
               'Encabezados CSV E3 inesperados')
        for r in reader:
            i=int(r['indice_train_local'])
            insist(0<=i<N and np.isnan(historical[i]), 'CSV E3 tiene índices duplicados o fuera de rango')
            historical[i]=float(r['score_historico'])
            reproduced[i]=float(r['score_reproducido'])
    insist(np.all(np.isfinite(historical)) and np.all(np.isfinite(reproduced)),
           'CSV E3 incompleto/no finito')
    insist(np.max(np.abs(historical-reproduced))<=1e-6,
           'Discrepancia E3 histórica/reproducida demasiado grande')
    return historical, reproduced


def load_fold_csv(path, fold, hold, labels):
    cols = {c: [] for c in CSV_COLUMNS}
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        insist(set(reader.fieldnames or [])==set(CSV_COLUMNS),f'Fold {fold}: encabezados CSV inesperados')
        for r in reader:
            for col in CSV_COLUMNS:
                cols[col].append(r[col])
    i=np.asarray(cols['indice_train_local'],dtype=np.int64)
    fnums=np.asarray(cols['fold'],dtype=np.int64)
    lab=np.asarray(cols['etiqueta'],dtype=np.int64)
    sc=np.asarray(cols['score_agrupado_fit_only_sin_renorm'],dtype=np.float64)
    ren=np.asarray([float(x) if x.strip() else np.nan for x in cols['score_agrupado_fit_only_con_renorm_sensibilidad']],dtype=np.float64)
    mass=np.asarray(cols['masa_fuera_soporte_fit'],dtype=np.float64)
    insist(len(i)==len(hold) and np.array_equal(i,hold),
           f'Fold {fold}: índice CSV debe corresponder exactamente al orden HOLD F4-A')
    insist(np.all(fnums==fold) and np.array_equal(lab,labels[hold]),
           f'Fold {fold}: etiquetas/fold CSV no corresponden F4-A')
    insist(np.all(np.isfinite(sc)) and np.all((sc>=0.)&(sc<=1.)),
           f'Fold {fold}: score inválido')
    insist(np.all(np.isfinite(mass)) and np.all((mass>=-1e-6)&(mass<=1+1e-6)),
           f'Fold {fold}: masa fuera de soporte inválida')
    insist(np.all(np.isfinite(ren)) and np.all((ren>=0.)&(ren<=1.)),
           f'Fold {fold}: scores de sensibilidad incompletos')
    return i, sc, ren, mass


def audit_modes(path, fold, fit, hold, expected_dimension, expected_mask_hash, reported):
    with np.load(path, allow_pickle=False) as z:
        active=np.asarray(z['active_coordinates'],dtype=np.int64)
        ip=np.asarray(z['idx_fit_train_local'],dtype=np.int64)
        ih=np.asarray(z['idx_hold_train_local'],dtype=np.int64)
        ep=np.asarray(z['eigenvalues_plus'],dtype=np.float64)
        em=np.asarray(z['eigenvalues_minus'],dtype=np.float64)
        vp=np.asarray(z['Vplus'],dtype=np.complex128)
        vm=np.asarray(z['Vminus'],dtype=np.complex128)
    insist(np.array_equal(ip,fit) and np.array_equal(ih,hold),
           f'Fold {fold}: índices del modelo NPZ incompatibles')
    insist(active.shape==(expected_dimension,) and np.array_equal(active,np.unique(active))
           and np.all((active>=0)&(active<D)),f'Fold {fold}: coordenadas activas inválidas')
    mask=np.zeros(D,dtype=np.uint8); mask[active]=1
    insist(hashlib.sha256(mask.tobytes()).hexdigest()==expected_mask_hash,
           f'Fold {fold}: huella de máscara FIT incorrecta')
    insist(ep.shape==(96,) and em.shape==(64,) and vp.shape==(len(active),96)
           and vm.shape==(len(active),64),f'Fold {fold}: dimensiones de modos incorrectas')
    insist(np.all(np.isfinite(ep)) and np.all(np.isfinite(em)) and np.all(np.isfinite(vp))
           and np.all(np.isfinite(vm)),f'Fold {fold}: modos no finitos')
    insist(np.all(ep>0) and np.all(em<0),f'Fold {fold}: autovalores con signo incorrecto')
    insist(np.all(np.diff(ep)<=1e-12) and np.all(np.diff(em)>=-1e-12),
           f'Fold {fold}: autovalores desordenados')
    ortp=float(np.max(np.abs(vp.conj().T@vp-np.eye(96))))
    ortm=float(np.max(np.abs(vm.conj().T@vm-np.eye(64))))
    ortcross=float(np.max(np.abs(vp.conj().T@vm)))
    insist(max(ortp,ortm,ortcross)<1e-5,f'Fold {fold}: defectos de ortogonalidad grandes')
    insist(abs(ep[-1]-float(reported['autovalor_positivo_min']))<1e-9 and
           abs(em[-1]-float(reported['autovalor_negativo_max']))<1e-9,
           f'Fold {fold}: extremos espectrales difieren del JSON')
    insist(abs(ortp-float(reported['max_desviacion_ortogonalidad_Vplus']))<1e-9 and
           abs(ortm-float(reported['max_desviacion_ortogonalidad_Vminus']))<1e-9,
           f'Fold {fold}: ortogonalidad NPZ difiere JSON')
    return {'n_plus':96, 'n_minus':64, 'autovalor_positivo_min':float(ep[-1]),
            'autovalor_negativo_max':float(em[-1]),
            'n_autovalores_abs_menor_1e_minus_10':int(np.sum(np.abs(np.r_[ep,em])<1e-10)),
            'error_ortogonalidad_plus':ortp,'error_ortogonalidad_minus':ortm,
            'error_ortogonalidad_cruzada':ortcross}


def build(base, outbase):
    paths=[Path(str(outbase)+'.json'),Path(str(outbase)+'.csv')]
    insist(len(set(paths))==2 and not any(p.exists() for p in paths),
           'Salidas F4-C ya existen; el auditor no sobrescribe')
    insist(all(p.parent.is_dir() for p in paths), 'La carpeta de salida F4-C no existe')
    f4a,y,groups,fits,holds=load_f4a(base)
    hist,_=load_e3(base,y)
    report={'tipo':'H2B2A7_F4C_CONSOLIDACION_OOF_AGRUPADO_FIT_ONLY',
            'fecha_utc':datetime.now(timezone.utc).isoformat(),
            'alcance':'Consolida F4B folds 1..5 y compara E3 en los mismos índices; sin eigsh ni entrenamiento',
            'fuentes_sha256':{'f4a_json':EXPECTED_F4A_JSON,'f4a_npz':EXPECTED_F4A_NPZ,
                              'e3_csv':EXPECTED_E3_CSV,'script_f4b':EXPECTED_SCRIPT_F4B},
            'protocolo':{'n_folds':F,'n_train':N,'particion':'StratifiedGroupKFold agrupado por fracciones a 12 decimales',
                         'r_plus':96,'r_minus':64,'weights':None,'umbral':0.5,
                         'representacion':'Phi3 FIT-only sin renormalizar HOLD'},
            'por_fold':[]}
    new=np.full(N,np.nan,dtype=np.float64)
    ren=np.full(N,np.nan,dtype=np.float64)
    mass=np.full(N,np.nan,dtype=np.float64)
    fold_num=np.zeros(N,dtype=np.int64)
    for fold,(fit,hold) in enumerate(zip(fits,holds),1):
        jsonpath=base/f'AUDITORIA_F4B_PILOTO_FOLD{fold}_RESULTADO.json'
        csvpath=base/f'AUDITORIA_F4B_PILOTO_FOLD{fold}_SCORES.csv'
        modelpath=base/f'AUDITORIA_F4B_PILOTO_FOLD{fold}_MODOS.npz'
        preflight=base/f'AUDITORIA_F4B_PREFLIGHT_FOLD{fold}.json'
        for p in [jsonpath,csvpath,modelpath,preflight]:
            insist(p.is_file(),f'Falta el archivo requerido: {p}')
        d=json.loads(jsonpath.read_text(encoding='utf-8'))
        pre=json.loads(preflight.read_text(encoding='utf-8'))
        insist(d['fase']=='PILOTO_EIGSH_NUEVO_FOLD_AGRUPADO' and d['protocolo']['fold']==fold and
               d['script_sha256']==EXPECTED_SCRIPT_F4B and
               d['preflight_sha256']==sha256(preflight),
               f'Fold {fold}: no corresponde al preflight/script fijado')
        insist(pre['fase']=='PREFLIGHT_SIN_EIGSH_SIN_ENTRENAMIENTO' and
               pre['protocolo']['fold']==fold and
               pre['particion']['idx_hold_sha256_int64_le']==EXPECTED_HOLD_HASHES[fold] and
               d['particion']['idx_hold_sha256_int64_le']==EXPECTED_HOLD_HASHES[fold],
               f'Fold {fold}: partición/preflight incompatible')
        insist(d['protocolo']['r_plus']==96 and d['protocolo']['r_minus']==64 and
               d['protocolo']['weights'] is None and d['protocolo']['threshold']==0.5 and
               d['particion']['n_fit']==len(fit) and d['particion']['n_hold']==len(hold),
               f'Fold {fold}: protocolo diferente')
        insist(sha256(csvpath)==d['archivo_scores_csv_sha256'] and
               sha256(modelpath)==d['archivo_modelo_npz_sha256'],
               f'Fold {fold}: SHA de CSV o NPZ no coincide')
        indices,s,sren,m=load_fold_csv(csvpath,fold,hold,y)
        m_ref=d['normas']['masa_fuera_soporte_fit']
        insist(abs(m.mean()-float(m_ref['media']))<1e-9 and
               abs(m.max()-float(m_ref['max']))<1e-9 and
               int(np.sum(m>1e-8))==int(d['normas']['n_hold_masa_extra_gt_1e_minus_8']),
               f'Fold {fold}: masa CSV no coincide con JSON')
        met=metrics(y[hold],s)
        compare_metrics(met,d['evaluacion_agrupada_fit_only_sin_renormalizar'],f'fold {fold}')
        metren=metrics(y[hold],sren)
        compare_metrics(metren,d['sensibilidad_con_renormalizacion']['metricas'],f'fold {fold} renorm')
        insist(int(np.sum((s>=.5)!=(sren>=.5)))==
               d['sensibilidad_con_renormalizacion']['n_decisiones_distintas_sobre_renormalizables'],
               f'Fold {fold}: decisiones sensibilidad incompatibles')
        modes=audit_modes(modelpath,fold,fit,hold,d['particion']['n_soporte_fit'],
                          d['particion']['mascara_fit_sha256_bool_u8'],d['ajuste'])
        insist(not np.any(fold_num[hold]), f'Fold {fold}: índices HOLD ya escritos')
        new[hold]=s;ren[hold]=sren;mass[hold]=m;fold_num[hold]=fold
        report['por_fold'].append({'fold':fold,'n_fit':len(fit),'n_hold':len(hold),
                                  'metricas':met,'metricas_sensibilidad_renorm':metren,
                                  'modo':modes,'n_hold_masa_excluida':int(np.sum(m>1e-8)),
                                  'sha256_json':sha256(jsonpath),'sha256_csv':sha256(csvpath),
                                  'sha256_npz':sha256(modelpath),'sha256_preflight':sha256(preflight)})
        print(f'F4-C | Fold {fold} verificado | AUC={met["roc_auc"]:.9f} ACC={met["accuracy"]:.9f}',flush=True)
    insist(np.all(fold_num>=1) and np.all(np.isfinite(new)) and np.all(np.isfinite(ren)) and
           np.all(np.isfinite(mass)), 'No se completaron 7483 filas')
    mnew=metrics(y,new); mhist=metrics(y,hist); mren=metrics(y,ren)
    report['global']={'n':N,'indices_unicos':int(np.sum(fold_num>0)),
                      'n_masa_excluida_mayor_1e_minus_8':int(np.sum(mass>1e-8)),
                      'agrupado_fit_only_sin_renorm':mnew,
                      'historico_e3':mhist,
                      'agrupado_fit_only_con_renorm_sensibilidad':mren,
                      'deltas_agrupado_menos_historico':{
                          k:float(mnew[k]-mhist[k]) for k in ('accuracy','balanced_accuracy','roc_auc')},
                      'comparacion_individual_con_e3':{
                          'n_decisiones_distintas':int(np.sum((new>=.5)!=(hist>=.5))),
                          'mae_scores':float(np.mean(np.abs(new-hist))),
                          'max_error_score':float(np.max(np.abs(new-hist)))}}
    report['limites']=[
        'La diferencia entre E3 y F4-C no es efecto causal aislado: cambian tanto particiones como soporte',
        'El AUC global se calcula sobre las 7483 puntuaciones combinadas, no como promedio de AUC por fold',
        'Se agrupa por composicion redondeada a 12 decimales, no por familia/estructura cristalina',
        'Las matrices del modelo se verifican por SHA, signo y ortogonalidad; no se calculan residuales eigsh contra operador',
        'No se realizó validación independiente VAL/TEST ni se demuestra cronología histórica',
    ]
    report['dictamen']='F4C_OOF_AGRUPADO_RECALCULADO_DESDE_CSV_CON_INTEGRIDAD_F4A_F4B_E3'
    # Los resultados se generan solo tras superar todos los controles.
    with paths[1].open('x',newline='',encoding='utf-8') as fd:
        writer=csv.writer(fd)
        writer.writerow(['indice_train_local','fold_agrupado','etiqueta','grupo_composicional_id',
                         'score_f4c_agrupado_fit_only','score_historico_e3',
                         'score_f4c_renorm_sensibilidad','masa_fuera_soporte_fit',
                         'delta_score_f4c_menos_e3','prediccion_f4c','prediccion_historico_e3'])
        for i in range(N):
            writer.writerow([i,int(fold_num[i]),int(y[i]),int(groups[i]),
                             format(float(new[i]),'.17g'),format(float(hist[i]),'.17g'),
                             format(float(ren[i]),'.17g'),format(float(mass[i]),'.17g'),
                             format(float(new[i]-hist[i]),'.17g'),
                             int(new[i]>=.5),int(hist[i]>=.5)])
    report['csv_consolidado_sha256']=sha256(paths[1])
    report['script_consolidador_sha256']=sha256(Path(__file__))
    with paths[0].open('x',encoding='utf-8') as fd:
        json.dump(report,fd,indent=2,ensure_ascii=False,allow_nan=False)
    print('F4-C COMPLETADA | N=',N,'ACC=',mnew['accuracy'],'BAL=',mnew['balanced_accuracy'],
          'AUC=',mnew['roc_auc'],'| delta AUC vs E3=',mnew['roc_auc']-mhist['roc_auc'],flush=True)
    print('JSON:',paths[0], '\nCSV:',paths[1],flush=True)


def self_test():
    y=np.array([0,0,1,1],dtype=np.int64)
    s=np.array([.2,.6,.7,.8],dtype=np.float64)
    r=metrics(y,s)
    insist(r['n']==4 and r['aciertos']==3 and r['accuracy']==.75 and
           r['matriz_confusion_orden_real_0_1_pred_0_1']==[[1,1],[0,2]], 'Métricas sintéticas fallaron')
    insist(hash_indices([1,2])==hashlib.sha256(np.array([1,2],dtype='<i8').tobytes()).hexdigest(),
           'Test huellas de índices falló')
    print('SELF-TEST PASS F4-C | métricas, matriz de confusión y huellas; sin eigsh ni entrenamiento')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--base',type=Path)
    parser.add_argument('--out-base',type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test();return
    if args.base is None or args.out_base is None:
        parser.error('Debe proporcionar --base y --out-base')
    base=args.base.expanduser().resolve()
    outbase=args.out_base.expanduser().resolve()
    insist(base.is_dir(),f'Carpeta de fuentes inexistente: {base}')
    insist(not outbase.suffix,'--out-base no debe tener extensión (.json/.csv se añaden)')
    build(base,outbase)


if __name__=='__main__':
    main()
