#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 F4-B: piloto Helstrom grouped-OOF con soporte Phi3 SOLO FIT.

Uso recomendado: --self-test, --preflight --fold 1, --run-fold --fold 1.

Lee TRAIN y notebook original fijados por SHA; NUNCA ejecuta celdas del notebook.
Los cuerpos de seis funciones Helstrom verificadas se compilan de manera aislada.

PRE-FLIGHT: ningun ajuste, ningun eigsh. Reconstruye una mascara de coordenadas
observadas en FIT leyendo SOLO las filas FIT del Phi3 original (que ya fue
reconstruido a tolerancia desde composicion en la auditoria Phi3 anterior).

RUN: un ajuste nuevo de Helstrom sobre las columnas activas de FIT, seguido de
score sobre HOLD restringido SIN renormalizar (protocolo principal). Reporta
ademas un control alternativo de renormalizacion SOLO a efectos de sensibilidad.

El nuevo protocolo NO prueba que la evaluacion OOF original estuviera sesgada.
La agrupacion garantiza separacion solo por composicion a 12 decimales, no por
familia quimica, estructura o fecha de adquisicion. NO accede a VAL/TEST.

NO sobrescribe artefactos existentes; guarda JSON, CSV y modos NPZ en rutas
separadas de la raiz historica. Un fold por ejecucion.
"""
from __future__ import annotations
import argparse
import ast
import builtins
import csv
from datetime import datetime, timezone
import gc
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import symtable
import sys
import time
import warnings

for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ.setdefault(key, '4')

import numpy as np
import scipy
import scipy.sparse as sp
from scipy.sparse.linalg import LinearOperator, eigsh, ArpackNoConvergence
from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score

N,D=7483,8399
SEED=1300042
RPLUS,RMINUS=96,64
EPS=1e-14
CHUNK=128
NOTEBOOK_SHA='da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd'
CELL167_SHA='496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef'
F4A_JSON_SHA='1e4bd9a0c32c4ac61f3193a54e92978dab4ae1e1a23ba2ddd88f0c63605b5208'
F4A_NPZ_SHA='9b0605027e0b535bb86825428ae851ad0cbfaaae2f0b6634845330be51fb8b12'
PINS={
    'Phi3_train_exact.npy':'6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3',
    'HELSTROM512_COORDINATES_CACHE.npz':'4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3',
    'Phi3_support_triples.npy':'f3b232dde3865498a0a17a6d3ab9a6d23399e5e60c7b3ad4082cdb6aad73c2c5',
}
FUNCS=('make_helstrom_operator_BWS','safe_eigsh_BWS','fit_helstrom_BWS',
       'project_modes_BWS','sign_score_BWS','score_helstrom_BWS')
EXPECTED_HOLD_SHA={
    1:'862c1933ae8a6ce07713b2c0a06192fe8fbeaae070b7998740280f417a600c87',
    2:'68743088d8e555e2814bf494eb2e635b413d145a46882ba4b7cb208b0714e3e1',
    3:'fe37144bf5aa20208ca0c1899848649b903d9852c1c46d5a5b8576dbd7f3e17a',
    4:'8171dcafc77b31e10bacc3248d86b24b91826bbaefdd8b36dc9e385f3f0d008f',
    5:'80f9ac08e22c68a481f7ef5abfe6f497fcf5464406211cfb6c1f0a87a2aa8ee1',
}


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024), b''):
            h.update(b)
    return h.hexdigest()


def indices_sha(idx):
    return hashlib.sha256(np.asarray(idx,dtype='<i8').tobytes()).hexdigest()


def locate(root,name):
    candidates=[root/name]
    if name=='Phi3_support_triples.npy':
        candidates+=list(root.rglob(name))
    for p in candidates:
        if p.is_file() and sha(p)==PINS[name]:
            return p
    raise FileNotFoundError(f'No se encontro {name} con SHA historico correcto: {PINS[name]}')


def is_output_outside_root(root, out):
    return out.resolve()!=root.resolve() and root.resolve() not in out.resolve().parents


def get_fold_indices(pjson,pnpz,fold):
    if sha(pjson)!=F4A_JSON_SHA or sha(pnpz)!=F4A_NPZ_SHA:
        raise ValueError('JSON/NPZ F4A no coinciden con los archivos revisados: abortado')
    report=json.loads(pjson.read_text(encoding='utf-8'))
    if report.get('tipo')!='H2B2A7_F4A_PREFLIGHT_SPLITS_AGRUPADOS_SIN_ENTRENAMIENTO':
        raise ValueError('Informe F4A inesperado')
    with np.load(pnpz,allow_pickle=False) as z:
        fit=np.asarray(z[f'fold{fold}_idx_fit_train_local'],dtype=np.int64)
        hold=np.asarray(z[f'fold{fold}_idx_hold_train_local'],dtype=np.int64)
        g=np.asarray(z['group_id_por_train_local'],dtype=np.int64)
        labels=np.asarray(z['label_por_train_local'],dtype=np.int64)
        orig=np.asarray(z['idx_train_global_original'],dtype=np.int64)
        # Revisar todos los folds, no solo el seleccionado.
        seen=np.zeros(N,dtype=np.int8)
        for f in range(1,6):
            a=np.asarray(z[f'fold{f}_idx_fit_train_local'],dtype=np.int64)
            b=np.asarray(z[f'fold{f}_idx_hold_train_local'],dtype=np.int64)
            if (a.size+b.size!=N or np.unique(a).size!=len(a) or np.unique(b).size!=len(b)
                or np.intersect1d(a,b).size or np.any((a<0)|(a>=N)) or np.any((b<0)|(b>=N))
                or np.intersect1d(g[a],g[b]).size or indices_sha(b)!=EXPECTED_HOLD_SHA[f]):
                raise ValueError(f'Integridad/agrupacion F4A fallo en fold {f}')
            r=report['por_fold'][f-1]
            if (r['fold']!=f or r['fit']!=len(a) or r['hold']!=len(b)
                or r['sha256_indices_hold_int64_le']!=EXPECTED_HOLD_SHA[f]):
                raise ValueError(f'Inconsistencia JSON/NPZ F4A fold {f}')
            seen[b]+=1
        if not np.all(seen==1): raise ValueError('Indices HOLD no cubren TRAIN exactamente una vez')
    if (len(labels)!=N or len(g)!=N or len(orig)!=N or np.unique(orig).size!=N
        or np.bincount(labels,minlength=2).tolist()!=[3144,4339]):
        raise ValueError('Etiquetas/identificadores inconsistentes en F4A')
    return report,fit,hold,g,labels


def source_notebook(notebook):
    if sha(notebook)!=NOTEBOOK_SHA: raise ValueError('Notebook historico no coincide con el SHA fijado')
    nb=json.loads(notebook.read_text(encoding='utf-8-sig'))
    cell=nb['cells'][167]
    src=cell['source']
    src=''.join(src) if isinstance(src,list) else str(src)
    if hashlib.sha256(src.encode('utf-8')).hexdigest()!=CELL167_SHA:
        raise ValueError('Celda 167 no coincide con el SHA fijado')
    return src


def extract_env(src):
    tree=ast.parse(src)
    defs={e.name:e for e in tree.body if isinstance(e,ast.FunctionDef)}
    missing=set(FUNCS)-set(defs)
    if missing: raise ValueError(f'Faltan funciones del notebook: {sorted(missing)}')
    selected=[defs[n] for n in FUNCS]
    for fn in selected:
        if fn.decorator_list or fn.returns is not None or getattr(fn,'type_params',[]):
            raise ValueError('Definicion original inesperada')
    constants={}
    for item in tree.body:
        if not isinstance(item,ast.Assign) or len(item.targets)!=1 or not isinstance(item.targets[0],ast.Name):
            continue
        name=item.targets[0].id
        if not name.isupper(): continue
        try: val=ast.literal_eval(item.value)
        except (ValueError,TypeError,SyntaxError,RecursionError): continue
        if type(val) in (int,float,str,bool) or val is None: constants[name]=val
    if constants.get('ETA_BWS')!=0.5 or constants.get('THRESHOLD_BWS')!=0.5:
        raise ValueError('Constantes historicas cambiaron')
    env={'__builtins__':builtins.__dict__, 'np':np,'scipy':scipy,'sp':sp,
         'gc':gc,'warnings':warnings,'LinearOperator':LinearOperator,'eigsh':eigsh,
         'ArpackNoConvergence':ArpackNoConvergence}
    env.update(constants)
    env.update({n:None for n in FUNCS})
    module=ast.fix_missing_locations(ast.Module(body=selected,type_ignores=[]))
    sym=symtable.symtable(ast.unparse(module),'<F4B_celda167>','exec')
    referenced=set()
    def visit(s):
        if s.get_type()!='module':
            for v in s.get_symbols():
                if v.is_referenced() and v.is_global():referenced.add(v.get_name())
        for child in s.get_children():visit(child)
    visit(sym)
    missing=referenced-set(env)-set(vars(builtins))
    if missing:raise RuntimeError(f'Simbolos de codigo original no resueltos: {sorted(missing)}')
    exec(compile(module,'<funciones_Helstrom_verificadas>','exec'),env)
    return env


def mask_and_masses(X,fit,hold):
    # En TRAIN, Phi3 tiene norma cuadratica ≈1 y coordenadas exactamente cero
    # cuando la correspondiente tripleta composicional esta ausente.
    mask=np.zeros(X.shape[1],dtype=bool)
    max_fit_norm_err=0.
    for start in range(0,len(fit),CHUNK):
        chunk=np.asarray(X[fit[start:start+CHUNK]],dtype=np.complex64)
        mask |= np.any(chunk != 0,axis=0)
        norms2=np.sum(np.abs(chunk)**2,axis=1,dtype=np.float64)
        max_fit_norm_err=max(max_fit_norm_err,float(np.max(np.abs(norms2-1))))
    if not 1<=int(mask.sum())<X.shape[1]:
        raise ValueError(f'Mascara FIT inusual: {mask.sum()}/{X.shape[1]}')
    if max_fit_norm_err>1e-4:
        raise ValueError(f'Phi3 FIT tiene norma inesperada (max desv. {max_fit_norm_err})')
    masses=np.empty(len(hold),dtype=np.float64)
    norms2_full=np.empty(len(hold),dtype=np.float64)
    for start in range(0,len(hold),CHUNK):
        chunk=np.asarray(X[hold[start:start+CHUNK]],dtype=np.complex64)
        n=np.sum(np.abs(chunk)**2,axis=1,dtype=np.float64)
        s=np.sum(np.abs(chunk[:,mask])**2,axis=1,dtype=np.float64)
        masses[start:start+len(chunk)]=n-s
        norms2_full[start:start+len(chunk)]=n
    if np.any(masses<-1e-5) or np.any(masses>1+1e-5):
        raise ValueError('Masas FIT-only fisicamente inconsistentes')
    masses=np.clip(masses,0.,1.)
    return mask,masses,norms2_full,max_fit_norm_err


def stats_of(x):
    x=np.asarray(x,dtype=np.float64)
    return {'n':int(len(x)), 'min':float(np.min(x)),'media':float(np.mean(x)),
            'mediana':float(np.median(x)), 'max':float(np.max(x)), 'suma':float(np.sum(x))}


def metrics(y,scores):
    pred=(np.asarray(scores)>=0.5).astype(int)
    return {'n':int(len(y)),'afm':int(np.sum(y==0)), 'fm':int(np.sum(y==1)),
            'accuracy':float(accuracy_score(y,pred)),
            'balanced_accuracy':float(balanced_accuracy_score(y,pred)),
            'roc_auc':float(roc_auc_score(y,scores))}


def available_ram():
    try:
        import psutil
    except ImportError as e:
        raise RuntimeError('Instala psutil en el entorno de calculo si falta') from e
    mem=psutil.virtual_memory()
    return {'total_gib':round(mem.total/2**30,2),'disponible_gib':round(mem.available/2**30,2)}


def common_inputs(args):
    root=Path(args.raiz).expanduser().resolve()
    f4a_json=Path(args.f4a_json).expanduser().resolve()
    f4a_npz=Path(args.f4a_npz).expanduser().resolve()
    notebook=Path(args.notebook).expanduser().resolve()
    if not root.is_dir(): raise FileNotFoundError(root)
    if not f4a_json.is_file() or not f4a_npz.is_file() or not notebook.is_file():
        raise FileNotFoundError('No se encontro F4A JSON/NPZ/notebook')
    report,fit,hold,groups,y=get_fold_indices(f4a_json,f4a_npz,args.fold)
    src=source_notebook(notebook)
    files={name:locate(root,name) for name in PINS}
    with np.load(files['HELSTROM512_COORDINATES_CACHE.npz'],allow_pickle=False) as z:
        y_cache=np.asarray(z['y_train'],dtype=np.int64).reshape(-1)
    if not np.array_equal(y_cache,y):raise ValueError('Etiquetas F4A distintas de cache historico')
    X=np.load(files['Phi3_train_exact.npy'],mmap_mode='r',allow_pickle=False)
    support=np.load(files['Phi3_support_triples.npy'],mmap_mode='r',allow_pickle=False)
    if X.shape!=(N,D) or X.dtype!=np.complex64 or support.shape!=(D,3):
        raise ValueError('Phi3 o soporte historico con dimensiones inesperadas')
    mask,masses,norms,max_err=mask_and_masses(X,fit,hold)
    if len(np.unique(groups[fit]))+len(np.unique(groups[hold]))!=len(np.unique(groups)):
        raise ValueError('Solapamiento de grupos de F4A')
    if len(np.unique(groups))!=6151:raise ValueError('No coinciden 6151 grupos composicionales')
    return root,fit,hold,y,X,mask,masses,norms,max_err,src


def basic_report(args,fit,hold,y,mask,masses,norms,max_err):
    return {'tipo':'H2B2A7_F4B_PILOTO_AGRUPADO_PHI3_FIT_ONLY',
            'fecha_utc':datetime.now(timezone.utc).isoformat(),
            'alcance':'SOLO TRAIN; nuevos folds agrupados; fuentes historicas leidas, no sobrescritas',
            'fuentes_sha256':{'f4a_json':F4A_JSON_SHA,'f4a_npz':F4A_NPZ_SHA,
                              'notebook':NOTEBOOK_SHA,'celda167':CELL167_SHA,**PINS},
            'script_sha256':sha(Path(__file__)),
            'protocolo':{'fold':args.fold,'seed_splits_f4a':SEED,'seed_ajuste':SEED+1000*args.fold,
                         'r_plus':RPLUS,'r_minus':RMINUS,'weights':None,'threshold':0.5,
                         'representacion_primaria':'FIT-only por eliminacion de columnas no observadas en FIT; HOLD no renormalizado',
                         'representacion_secundaria':'FIT-only HOLD renormalizado solo sensibilidad',
                         'criterio_columna_activa':'alguna amplitud diferente de cero en FIT'},
            'particion':{'n_fit':int(len(fit)),'n_hold':int(len(hold)),
                         'afm_fit':int(np.sum(y[fit]==0)),'fm_fit':int(np.sum(y[fit]==1)),
                         'afm_hold':int(np.sum(y[hold]==0)),'fm_hold':int(np.sum(y[hold]==1)),
                         'idx_hold_sha256_int64_le':indices_sha(hold),
                         'n_soporte_global':D,'n_soporte_fit':int(mask.sum()),
                         'n_columnas_extra_global':int(D-mask.sum()),
                         'mascara_fit_sha256_bool_u8':hashlib.sha256(mask.astype('u1').tobytes()).hexdigest()},
            'normas':{'max_desviacion_norma2_fit':max_err,
                      'max_desviacion_norma2_hold_global':float(np.max(np.abs(norms-1))),
                      'masa_fuera_soporte_fit':stats_of(masses),
                      'n_hold_masa_extra_gt_1e_minus_8':int(np.sum(masses>1e-8)),
                      'n_hold_sin_cobertura_fit':int(np.sum(norms-masses <= 1e-10))},
            'entorno':{'python':sys.version.split()[0],'numpy':np.__version__,
                       'scipy':scipy.__version__,'scikit_learn':importlib.metadata.version('scikit-learn'),
                       'plataforma':platform.platform(), 'memoria':available_ram()},
            'limitaciones':['No garantiza ausencia de duplicados estructurales ni proximidad entre compuestos distintos',
                            'Las amplitudes proceden de Phi3 historico, que ya fue auditado desde las fracciones',
                            'No autentica cronologia de experimentos pasados ni valida contra VAL/TEST',
                            'F4B no es una estimacion causal del sesgo OOF historico']}


def preflight(args):
    out=Path(args.out).expanduser().resolve()
    if out.exists():raise FileExistsError(f'Archivo ya existente: {out}')
    if not out.parent.is_dir():raise FileNotFoundError(out.parent)
    root,fit,hold,y,X,mask,masses,norms,max_err,src=common_inputs(args)
    if not is_output_outside_root(root,out): raise ValueError('Salida dentro de raiz historica: abortado')
    extract_env(src) # verifica funciones reales, sin eigsh
    rep=basic_report(args,fit,hold,y,mask,masses,norms,max_err)
    rep['fase']='PREFLIGHT_SIN_EIGSH_SIN_ENTRENAMIENTO'
    rep['dictamen']='APTO_ESTRUCTURALMENTE_PARA_PILOTO; REVISAR_RAM_Y_MASA_EXCLUIDA'
    with out.open('x',encoding='utf-8') as f: json.dump(rep,f,indent=2,ensure_ascii=False,allow_nan=False)
    print('F4-B PREFLIGHT PASS | fold',args.fold,'FIT',len(fit),'HOLD',len(hold),
          '| soporte FIT',int(mask.sum()),'/',D,'| HOLD con masa extra',int(np.sum(masses>1e-8)),flush=True)
    print('RAM libre:',rep['entorno']['memoria']['disponible_gib'],'GiB | JSON:',out,flush=True)


def block_read(X, indices,mask):
    data=np.empty((len(indices),int(mask.sum())),dtype=np.complex64)
    for start in range(0,len(indices),CHUNK):
        i=indices[start:start+CHUNK]
        data[start:start+len(i)]=np.asarray(X[i])[:,mask]
    return data


def run_fold(args):
    out=Path(args.out).expanduser().resolve()
    csvout=Path(args.out_csv).expanduser().resolve()
    modelout=Path(args.out_model).expanduser().resolve()
    paths=[out,csvout,modelout]
    if len(set(paths))!=3 or any(p.exists() for p in paths):
        raise FileExistsError('Salidas duplicadas o ya existentes; nada se sobrescribe')
    if any(not p.parent.is_dir() for p in paths):raise FileNotFoundError('Crear primero las carpetas de salida')
    root,fit,hold,y,X,mask,masses,norms,max_err,src=common_inputs(args)
    if any(not is_output_outside_root(root,p) for p in paths):
        raise ValueError('La salida debe estar fuera de la raiz historica')
    previous=Path(args.preflight_json).expanduser().resolve()
    if not previous.is_file(): raise FileNotFoundError('Ejecutar --preflight primero')
    prev=json.loads(previous.read_text(encoding='utf-8'))
    if (prev.get('fase')!='PREFLIGHT_SIN_EIGSH_SIN_ENTRENAMIENTO'
        or prev['protocolo']['fold']!=args.fold
        or prev['particion']['idx_hold_sha256_int64_le']!=indices_sha(hold)
        or prev['particion']['mascara_fit_sha256_bool_u8']!=hashlib.sha256(mask.astype('u1').tobytes()).hexdigest()):
        raise ValueError('El preflight no corresponde al presente fold/soporte')
    ram=available_ram()
    if ram['disponible_gib']<8.0:raise MemoryError('RAM disponible <8 GiB: cerrar aplicaciones y reintentar')
    env=extract_env(src)
    rep=basic_report(args,fit,hold,y,mask,masses,norms,max_err)
    rep['fase']='PILOTO_EIGSH_NUEVO_FOLD_AGRUPADO'
    rep['preflight_sha256']=sha(previous)
    rep['entorno']['memoria_antes_fit']=ram
    print('F4-B | Fold',args.fold,'| FIT',len(fit),'HOLD',len(hold),
          '| dimension FIT-only',mask.sum(),'| eigsh LA',RPLUS,'SA',RMINUS,flush=True)
    t0=time.perf_counter()
    X_fit=block_read(X,fit,mask)
    try:
        model=env['fit_helstrom_BWS'](X_fit,y[fit],r_plus=RPLUS,r_minus=RMINUS,
                                       weights=None,seed=SEED+1000*args.fold)
    finally:
        del X_fit
        gc.collect()
    t_fit=time.perf_counter()-t0
    eigenp=np.asarray(model['values_plus'],dtype=np.float64)
    eigenm=np.asarray(model['values_minus'],dtype=np.float64)
    vp=np.asarray(model['Vplus'],dtype=np.complex128)
    vm=np.asarray(model['Vminus'],dtype=np.complex128)
    score=np.empty(len(hold),dtype=np.float64)
    score_ren=np.full(len(hold),np.nan,dtype=np.float64)
    for start in range(0,len(hold),CHUNK):
        h=hold[start:start+CHUNK]
        sub=np.asarray(X[h])[:,mask]
        score[start:start+len(h)]=env['score_helstrom_BWS'](sub,model)
        n2=np.sum(np.abs(sub)**2,axis=1,dtype=np.float64)
        good=n2>1e-10
        if np.any(good):
            normalized=np.asarray(sub[good]/np.sqrt(n2[good])[:,None],dtype=np.complex64)
            seq=np.where(good)[0]+start
            score_ren[seq]=env['score_helstrom_BWS'](normalized,model)
    if not np.all(np.isfinite(score)): raise ValueError('Scores principales no finitos')
    rep['ajuste']={
        'tiempo_ajuste_s':round(t_fit,3), 'tiempo_total_s':round(time.perf_counter()-t0,3),
        'n_modos_positivos':int(len(eigenp)), 'n_modos_negativos':int(len(eigenm)),
        'autovalor_positivo_min':float(np.min(eigenp)),
        'autovalor_negativo_max':float(np.max(eigenm)),
        'n_positivos_con_autovalor_no_positivo':int(np.sum(eigenp<=0)),
        'n_negativos_con_autovalor_no_negativo':int(np.sum(eigenm>=0)),
        'n_modos_muy_cercanos_a_cero_abs_lt_1e_minus_10':int(np.sum(np.abs(np.r_[eigenp,eigenm])<1e-10)),
        'max_desviacion_ortogonalidad_Vplus':float(np.max(np.abs(vp.conj().T@vp-np.eye(vp.shape[1])))),
        'max_desviacion_ortogonalidad_Vminus':float(np.max(np.abs(vm.conj().T@vm-np.eye(vm.shape[1])))),
    }
    rep['evaluacion_agrupada_fit_only_sin_renormalizar']=metrics(y[hold],score)
    good=np.isfinite(score_ren)
    rep['sensibilidad_con_renormalizacion']={
        'n_con_norma_restringida_positiva':int(good.sum()),
        'n_no_renormalizables':int(np.sum(~good)),
        'n_decisiones_distintas_sobre_renormalizables':int(np.sum((score_ren[good]>=0.5)!=(score[good]>=0.5))),
        'max_delta_score_sobre_renormalizables':float(np.max(np.abs(score_ren[good]-score[good]))) if np.any(good) else None,
        'metricas': metrics(y[hold][good],score_ren[good]) if len(np.unique(y[hold][good]))==2 else None,
    }
    rep['dictamen']='PILOTO_F4B_PREDICCIONES_NUEVAS_AGRUPADAS; NO_COMPARACION_CAUSAL_CON_OOF_HISTORICO'
    # Guardar (hasta) 160 autovectores para diagnosticos sin repetir eigsh.
    with modelout.open('xb') as f:
        np.savez_compressed(f,active_coordinates=np.flatnonzero(mask).astype(np.int64),
                            eigenvalues_plus=eigenp,eigenvalues_minus=eigenm,
                            Vplus=vp,Vminus=vm,idx_fit_train_local=fit,idx_hold_train_local=hold)
    rep['archivo_modelo_npz_sha256']=sha(modelout)
    with csvout.open('x',newline='',encoding='utf-8') as f:
        writer=csv.writer(f)
        writer.writerow(['indice_train_local','fold','etiqueta','score_agrupado_fit_only_sin_renorm',
                         'score_agrupado_fit_only_con_renorm_sensibilidad','masa_fuera_soporte_fit'])
        for idx,s,sr,m in zip(hold,score,score_ren,masses):
            writer.writerow([int(idx),int(args.fold),int(y[idx]),format(float(s),'.17g'),
                             format(float(sr),'.17g') if np.isfinite(sr) else '',format(float(m),'.17g')])
    rep['archivo_scores_csv_sha256']=sha(csvout)
    with out.open('x',encoding='utf-8') as f:json.dump(rep,f,indent=2,ensure_ascii=False,allow_nan=False)
    print('F4-B PILOTO TERMINADO | fold',args.fold,'AUC grouped FIT-only:',
          rep['evaluacion_agrupada_fit_only_sin_renormalizar']['roc_auc'],
          '| accuracy:',rep['evaluacion_agrupada_fit_only_sin_renormalizar']['accuracy'],flush=True)
    print('JSON:',out,'\nCSV:',csvout,'\nMODOS:',modelout,flush=True)


def self_test():
    rng=np.random.default_rng(101)
    # Reutilizar un mismo soporte global, activado solo con filas FIT; HOLD aporta coordenadas nuevas.
    X=np.array([[1.,0.,0.,0.],[0.,1.,0.,0.],[1/np.sqrt(2),1/np.sqrt(2),0,0],
                [0.6,0.8,0,0],[0.2,0.8,0.5,np.sqrt(.07)]],dtype=np.complex64)
    fit=np.array([0,1,2,3]);hold=np.array([4]);
    mask,mass,full,e=mask_and_masses(X,fit,hold)
    assert mask.tolist()==[True,True,False,False]
    assert abs(float(mass[0])-0.32)<1e-6
    assert e<1e-5
    V=rng.normal(size=(2,1))
    assert block_read(X,fit,mask).shape==(4,2)
    assert abs(np.sum(np.abs(X[hold][:,mask])**2)-.68)<1e-6
    # Conservacion de decisiones si no se cambia signo del score centrado.
    s=.7;m=.3
    assert ((.5+(s-.5)/(1-m))>=.5)==(s>=.5)
    print('SELF-TEST PASS F4-B | indices, mascara FIT-only, masas, sin eigsh ni entrenamiento',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--self-test',action='store_true')
    g.add_argument('--preflight',action='store_true')
    g.add_argument('--run-fold',action='store_true')
    p.add_argument('--fold',type=int,choices=(1,2,3,4,5),default=1)
    p.add_argument('--raiz')
    p.add_argument('--notebook')
    p.add_argument('--f4a-json')
    p.add_argument('--f4a-npz')
    p.add_argument('--preflight-json')
    p.add_argument('--out')
    p.add_argument('--out-csv')
    p.add_argument('--out-model')
    args=p.parse_args()
    if args.self_test:
        self_test(); return
    for name in ('raiz','notebook','f4a_json','f4a_npz','out'):
        if not getattr(args,name):p.error('--'+name.replace('_','-')+' es obligatorio')
    if args.run_fold:
        for name in ('preflight_json','out_csv','out_model'):
            if not getattr(args,name):p.error('--'+name.replace('_','-')+' es obligatorio con --run-fold')
        run_fold(args)
    else:
        preflight(args)

if __name__=='__main__':main()
