#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 F4-A: preflight reproducible de folds agrupados por composicion.

No entrena, no calcula Phi3, no ejecuta eigsh, no toca VAL/TEST.
Genera JSON + NPZ nuevos (exclusive-create, nunca sobrescribe).
La particion es para EVALUAR GENERALIZACION A COMPOSICIONES NO VISTAS,
no es sustitucion retrospectiva de las metricas OOF originales.

ADVERTENCIA: pandas.read_pickle es inseguro para ficheros no confiables.
Se autoriza SOLO para el df_final.pkl local fijado por SHA-256.
"""
from __future__ import annotations
import argparse, hashlib, itertools, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

N=7483
SEED=1300042
ELEMENTS=("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
          "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
          "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra "
          "Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
assert len(ELEMENTS)==118
PINS={
 'df':'42c0a2afc92c65b29a9f081bdff813362a8246f020e928bd634ed4a6599008f2',
 'splits':'1f9eb162adaf0d10301f5b6deb761a15ba5ef9fbb231080e38f0902c826812ed',
 'cache':'4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3',
 'f2':'ee14bfd993396fbc90ba342e8d862267afd4aad650be525f594f0a2f85eeb4da',
 'f3b':'0e9079ab02f1e5b793673680df9e9fbf28d140f1068f27fb2b7e3a3d9982dbed',
}
FILES={'df':'df_final.pkl','splits':'transfer_splits_A4_AQ4.npz','cache':'HELSTROM512_COORDINATES_CACHE.npz'}

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as fh:
  for block in iter(lambda:fh.read(4*1024*1024),b''):h.update(block)
 return h.hexdigest()

def locate(root,kind,override=None):
 if override:
  candidates=[Path(override).expanduser()]
 else:
  candidates=[]
  if kind=='df':candidates.append(root/'Checkpoints'/'H2B_CHECKPOINT_20261006_132207'/'dataframes'/'df_final.pkl')
  candidates.append(root/FILES[kind]);candidates=itertools.chain(candidates,root.rglob(FILES[kind]))
 for p in candidates:
  if p.is_file() and sha(p)==PINS[kind]: return p
 raise FileNotFoundError(f'No aparece {kind} con SHA-256 correcto; indique --{kind} si cambia de ruta')

def grouping(X, decimals=12):
 q=np.round(np.asarray(X,dtype=np.float64),decimals).astype('<f8',copy=True)
 q[q==0]=0.0
 _, inv, cnt=np.unique(q,axis=0,return_inverse=True,return_counts=True)
 return inv.astype(np.int64),cnt.astype(np.int64)

def group_stats(group_ids,y):
 c=np.bincount(group_ids); rep=np.flatnonzero(c>1)
 mixed=sum(len(np.unique(y[group_ids==g]))>1 for g in np.unique(group_ids))
 mixed_rows=sum(int(c[g]) for g in np.unique(group_ids) if len(np.unique(y[group_ids==g]))>1)
 return {'grupos':int(len(c)),'grupos_repetidos':int(len(rep)),'filas_grupos_repetidos':int(c[rep].sum()),
         'max_grupo':int(c.max()),'grupos_etiquetas_discordantes':int(mixed),
         'filas_grupos_etiquetas_discordantes':int(mixed_rows)}

def folds_grouped(y,g,seed=SEED):
 from sklearn.model_selection import StratifiedGroupKFold
 sgkf=StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=seed)
 result=[]; seen=np.zeros(len(y),dtype=np.int8)
 for j,(fit,hold) in enumerate(sgkf.split(np.zeros((len(y),1),dtype=np.uint8),y,groups=g),1):
  fit=np.asarray(fit,dtype=np.int64);hold=np.asarray(hold,dtype=np.int64)
  assert not np.intersect1d(fit,hold).size
  assert len(fit)+len(hold)==len(y)
  assert not set(g[fit]).intersection(set(g[hold]))
  seen[hold]+=1
  result.append((j,fit,hold))
 assert np.all(seen==1), 'No hay cobertura exacta del TRAIN'
 return result

def selftest():
 # Grupo 0 mixto (AFM/FM), grupo 1 repetido, los demas individuales.
 x=np.array([[0.10 + 0.03*i,0.90 - 0.03*i,0.0,0.0] for i in range(13)], dtype=np.float64)
 x[1]=x[0];x[3]=x[2]
 y=np.array([0,1,0,0,0,1,1,0,1,0,1,0,1],dtype=np.int64)
 g,c=grouping(x,12)
 assert len(c)==11 and max(c)==2
 assert g[0]==g[1] and g[2]==g[3]
 st=group_stats(g,y)
 assert st['grupos_repetidos']==2 and st['grupos_etiquetas_discordantes']==1
 # Un unico fold puede ser porcion arbitraria; verifica aislamiento de grupos sin modelo.
 f=folds_grouped(y,g)
 assert sum(len(hold) for _,_,hold in f)==13
 print('SELF-TEST PASS F4-A | grouping 12d, SGKF, cero solapamiento, cobertura total; sin eigsh ni entrenamientos')

def main(a):
 if not a.confio_en_pickle_local:
  raise ValueError('Use --confio-en-pickle-local exclusivamente para su df_final.pkl local validado por SHA')
 root=Path(a.raiz).expanduser();out=Path(a.out).expanduser();outnpz=Path(a.out_npz).expanduser()
 if not root.is_dir() or not out.parent.is_dir() or not outnpz.parent.is_dir():
  raise FileNotFoundError('Raiz o directorio de salida inexistente')
 if out==outnpz or out.exists() or outnpz.exists():
  raise FileExistsError('F4-A nunca sobrescribe archivos existentes')
 if root.resolve() in out.resolve().parents or root.resolve() in outnpz.resolve().parents:
  raise ValueError('Guarde las salidas fuera de la raiz historica')
 f2=Path(a.f2_json).expanduser();f3b=Path(a.f3b_json).expanduser()
 for k,p in [('f2',f2),('f3b',f3b)]:
  if not p.is_file() or sha(p)!=PINS[k]: raise ValueError(f'{k}: no coincide SHA-256 historico')
 f2r=json.loads(f2.read_text(encoding='utf-8'))
 if f2r['global']['n_train']!=N:raise ValueError('F2 no corresponde a TRAIN')
 paths={k:locate(root,k,getattr(a,k)) for k in ('df','splits','cache')}
 with np.load(paths['splits'],allow_pickle=False) as z:
  original_train=np.asarray(z['idx_train'],dtype=np.int64)
  original_val=np.asarray(z['idx_val'],dtype=np.int64)
 if len(original_train)!=N or len(original_val)!=1069 or len(np.unique(original_train))!=N or np.intersect1d(original_train,original_val).size:
  raise ValueError('Split TRAIN/VAL historico incompatible')
 with np.load(paths['cache'],allow_pickle=False) as z:
  y=np.asarray(z['y_train'],dtype=np.int64)
 if len(y)!=N or set(np.unique(y))!={0,1} or int(np.sum(y))!=4339:raise ValueError('Etiquetas incorrectas')
 import pandas as pd
 df=pd.read_pickle(paths['df'])
 cols=[f'p_{e}' for e in ELEMENTS if f'p_{e}' in df.columns]
 if len(df)!=10691 or len(cols)!=84: raise ValueError('Dataframe distinto al historico')
 x=df.iloc[original_train].loc[:,cols].to_numpy(dtype=np.float64)
 if not np.isfinite(x).all() or np.any(x < -1e-12):raise ValueError('Composiciones invalidas')
 x=np.maximum(x,0);tot=x.sum(axis=1)
 if np.any(tot<=0):raise ValueError('Composiciones sin masa')
 x=x/tot[:,None]
 g,c=grouping(x,12)
 stats=group_stats(g,y)
 reference=f2r['global']
 cross={
  'grupos':'n_composiciones_unicas_12d',
  'grupos_repetidos':'n_grupos_12d_repetidos',
  'filas_grupos_repetidos':'n_muestras_en_grupos_12d_repetidos',
  'max_grupo':'tamano_max_grupo_12d',
  'grupos_etiquetas_discordantes':'n_grupos_12d_con_etiquetas_discordantes',
  'filas_grupos_etiquetas_discordantes':'n_muestras_en_grupos_12d_con_etiquetas_discordantes',
 }
 for local,prior in cross.items():
  if stats[local]!=reference[prior]:raise ValueError(f'Grupos F4 no reproducen F2: {local} {stats[local]} vs {reference[prior]}')
 result=folds_grouped(y,g,SEED)
 details=[]; arrays={'idx_train_global_original':original_train,'group_id_por_train_local':g,
                     'label_por_train_local':y}
 for f,fit,hold in result:
  arrays[f'fold{f}_idx_fit_train_local']=fit
  arrays[f'fold{f}_idx_hold_train_local']=hold
  fm=int(y[hold].sum());afm=int(len(hold)-fm)
  details.append({'fold':f,'fit':int(len(fit)),'hold':int(len(hold)),
                  'afm_hold':afm,'fm_hold':fm,'fraccion_fm_hold':float(fm/len(hold)),
                  'grupos_fit':int(len(np.unique(g[fit]))),'grupos_hold':int(len(np.unique(g[hold]))),
                  'grupos_compartidos_fit_hold':0,
                  'sha256_indices_hold_int64_le':hashlib.sha256(hold.astype('<i8').tobytes()).hexdigest()})
 report={'tipo':'H2B2A7_F4A_PREFLIGHT_SPLITS_AGRUPADOS_SIN_ENTRENAMIENTO',
         'fecha_utc':datetime.now(timezone.utc).isoformat(),
         'alcance':'SOLO TRAIN; nuevos folds agrupados por composicion; no hay score nuevo ni ajuste',
         'metodo':'StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=1300042), grupos=fracciones atomicas normalizadas redondeadas a 12 decimales',
         'fuentes_sha256':{k:PINS[k] for k in ('df','splits','cache','f2','f3b')},
         'script_sha256':sha(Path(__file__)), 'seed':SEED,
         'original_train_n':N,'labels':{'afm':int(np.sum(y==0)),'fm':int(np.sum(y==1))},
         'grupos':stats,'por_fold':details,
         'invariantes':{'composiciones_compartidas_FIT_HOLD':0,'duplicados_HOLD':0,
                       'faltantes_HOLD':0,'solo_train':True,'sin_reentrenamiento':True},
         'criterio_decision':'INSPECCIONAR balance FM/AFM y tamanos por fold ANTES de autorizar entrenamiento Helstrom; no hay metrica agrupada aun',
         'limitaciones':['Agrupar misma composicion no prueba identidad estructural de registros',
                         'SGKF puede producir diferencias de balance y tamano entre folds',
                         'La prueba numerica sobre novel-composition requiere nuevos ajustes y representacion FIT-only',
                         'No sustituye OOF original ni demuestra fuga causal']}
 with out.open('x',encoding='utf-8') as fh:json.dump(report,fh,ensure_ascii=False,indent=2)
 with outnpz.open('xb') as fh:np.savez_compressed(fh,**arrays)
 print('F4-A COMPLETADA | n TRAIN=',N,'| grupos=',stats['grupos'],'| solapamiento FIT/HOLD por grupo = 0',flush=True)
 for rec in details:
  print(f"Fold {rec['fold']}: HOLD={rec['hold']} AFM={rec['afm_hold']} FM={rec['fm_hold']} fraccion FM={rec['fraccion_fm_hold']:.4f}",flush=True)
 print('JSON:',out,'\nNPZ:',outnpz)

def cli():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--self-test',action='store_true')
 ap.add_argument('--raiz')
 ap.add_argument('--df');ap.add_argument('--splits');ap.add_argument('--cache')
 ap.add_argument('--f2-json');ap.add_argument('--f3b-json')
 ap.add_argument('--out');ap.add_argument('--out-npz')
 ap.add_argument('--confio-en-pickle-local',action='store_true')
 a=ap.parse_args()
 if a.self_test: selftest();return
 for f in ('raiz','f2_json','f3b_json','out','out_npz'):
  if not getattr(a,f):ap.error('Falta --'+f.replace('_','-'))
 main(a)
if __name__=='__main__':
 try:cli()
 except Exception as exc:
  print('F4-A ERROR:',type(exc).__name__,str(exc),file=sys.stderr)
  raise
