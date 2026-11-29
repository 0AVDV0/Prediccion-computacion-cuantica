#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 / F3-B: analisis de sensibilidad de normalizacion Phi3 FIT-only.

Lee fuentes fijadas por SHA y no ajusta modelos ni llama eigsh.
Aplica una transformacion ANALITICA de scores OOF ya calculados,
NO una reproduccion de los autovectores de Helstrom ni un entrenamiento FIT-only.

Para un modo con autovalor no nulo del operador FIT, la componente en
coordenadas nunca observadas en FIT es exactamente cero. Sean m la masa
cuadratica en esas coordenadas y s el score original, sin clipping activo.
Entonces, si solo se restringe HOLD sin renormalizar, s permanece igual.
Si ademas se renormaliza HOLD a norma 1 en las coordenadas FIT,
s_renorm = clip(0.5 + (s - 0.5)/(1-m), 1e-7, 1-1e-7), m < 1.

Limitaciones: autovectores numericos casi nulos, errores flotantes, y cualquier
cambio del protocolo NO se certifican sin prueba directa. La operacion no
estima el efecto causal de cambiar los folds ni la generalizacion externa.

ATENCION: pandas.read_pickle es inseguro para archivos no confiables. Solo
permitido con SHA pin y --confio-en-pickle-local.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import itertools
import json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

ELEMENTOS=("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
"Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
"Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra "
"Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
assert len(ELEMENTOS)==118
N=7483
EPS=1e-14
EXPECTED={
 'df':'42c0a2afc92c65b29a9f081bdff813362a8246f020e928bd634ed4a6599008f2',
 'splits':'1f9eb162adaf0d10301f5b6deb761a15ba5ef9fbb231080e38f0902c826812ed',
 'support':'f3b232dde3865498a0a17a6d3ab9a6d23399e5e60c7b3ad4082cdb6aad73c2c5',
 'cache':'4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3',
 'e3_csv':'9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88',
 'f1_json':'1748c27f503c884893c77844ffb29e2b4ea18d9958238b87d2df590311ccf4b9',
}
FILES={'df':'df_final.pkl','splits':'transfer_splits_A4_AQ4.npz',
       'support':'Phi3_support_triples.npy', 'cache':'HELSTROM512_COORDINATES_CACHE.npz'}
PINNED_SOURCE={
 'notebook':'da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd',
 'celda167':'496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef',
 'make_helstrom_operator_BWS':'c199ded40c8171867df5d5e82c7ce0e06dde3ad4b40074526eb21a97f1e063c1',
 'project_modes_BWS':'b2bdb0bd45152fad556d6d814c87f6be6f778f6fa772552b739ed9eadc589178',
 'sign_score_BWS':'b001c9a30dc57e360250b151b883284324684695385aecc29a3e55cbb14de6cb',
}


def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()


def pinned(root, kind, override=None):
 if override:
  paths=[Path(override).expanduser()]
 else:
  name=FILES[kind]
  paths=[]
  if kind=='df':paths.append(root/'Checkpoints'/'H2B_CHECKPOINT_20261006_132207'/'dataframes'/name)
  paths.append(root/name)
  paths=itertools.chain(paths,root.rglob(name))
 for p in paths:
  if p.is_file() and sha(p)==EXPECTED[kind]:return p
 raise FileNotFoundError(f'No se encontro {FILES[kind]} con SHA-256 original')


def triples(rows):
 out=set()
 for r in rows:
  active=np.flatnonzero(r>EPS)
  out.update(itertools.combinations_with_replacement(map(int,active),3))
 return out


def removed_mass(row,extra):
 active=np.flatnonzero(row>EPS)
 m=0.;count=0
 for a,b,c in itertools.combinations_with_replacement(map(int,active),3):
  if (a,b,c) in extra:
   mult=1 if a==b==c else (3 if a==b or b==c else 6)
   m+=mult*float(row[a])*float(row[b])*float(row[c]);count+=1
 return m,count


def score_renorm(original,m):
 score=np.asarray(original,dtype=np.float64)
 m=np.asarray(m,dtype=np.float64)
 if np.any(m< -1e-12) or np.any(m>=1-1e-12):
  raise ValueError('Masa excluida fuera de [0,1); no se puede renormalizar')
 return np.clip(0.5+(score-0.5)/(1-m),1e-7,1-1e-7)


def load_e3(path):
 folds=np.full(N,-1,dtype=np.int8)
 history=np.full(N,np.nan,dtype=np.float64)
 with path.open('r',encoding='utf-8-sig',newline='') as f:
  rd=csv.DictReader(f)
  for key in ('indice_train_local','fold','score_historico'):
   if key not in (rd.fieldnames or []):raise ValueError('CSV E3 no contiene '+key)
  for r in rd:
   i=int(r['indice_train_local']);fold=int(r['fold'])
   if not (0<=i<N and 1<=fold<=5 and folds[i]==-1):raise ValueError('Indice/fold invalido o duplicado')
   folds[i]=fold;history[i]=float(r['score_historico'])
 if np.any(folds==-1) or not np.isfinite(history).all():raise ValueError('E3 no cubre TRAIN')
 if [int(np.sum(folds==f)) for f in range(1,6)]!=[1497,1497,1497,1496,1496]:
  raise ValueError('Tamanos de folds no coinciden')
 return folds,history


def metrics(y,s,mask):
 from sklearn.metrics import accuracy_score,balanced_accuracy_score,roc_auc_score
 v=np.asarray(mask,dtype=bool)
 yt=y[v];st=s[v]
 z={'n':int(v.sum()),'afm':int(np.sum(yt==0)),'fm':int(np.sum(yt==1)),
    'accuracy':float(accuracy_score(yt,(st>=.5).astype(np.int8)))}
 if np.unique(yt).size==2:
  z['balanced_accuracy']=float(balanced_accuracy_score(yt,(st>=.5).astype(np.int8)))
  z['roc_auc']=float(roc_auc_score(yt,st))
 else:
  z['balanced_accuracy']=None;z['roc_auc']=None
 return z


def describe(x):
 v=np.asarray(x,dtype=np.float64)
 return {'n':int(len(v)),'min':float(np.min(v)),'media':float(np.mean(v)),
         'mediana':float(np.median(v)),'max':float(np.max(v)),'suma':float(np.sum(v))}


def check_f3a(path):
 a=json.loads(path.read_text(encoding='utf-8'))
 if a.get('fuentes_sha256',{}).get('notebook')!=PINNED_SOURCE['notebook'] or a.get('fuentes_sha256',{}).get('celda167')!=PINNED_SOURCE['celda167']:
  raise ValueError('F3A notebook/celda diferentes a los fijados')
 f={s['nombre']:s for s in a['funciones']}
 for k in ('make_helstrom_operator_BWS','project_modes_BWS','sign_score_BWS'):
  if k not in f or f[k]['fuente_sha256']!=PINNED_SOURCE[k]:raise ValueError('Funcion no coincidente '+k)
  if hashlib.sha256(f[k]['codigo_fuente_exactamente_extraido'].encode('utf-8')).hexdigest()!=PINNED_SOURCE[k]:
   raise ValueError('Texto de funcion no coincide con SHA '+k)
 # Control de firma historica (estos fragmentos exactos no sustituyen inspeccion semantica)
 text=f['sign_score_BWS']['codigo_fuente_exactamente_extraido']
 if 'P_plus' not in text or 'P_minus' not in text or 'np.clip' not in text:
  raise ValueError('F3A score sin estructura esperada')
 return True


def selftest():
 x=np.array([[1.,0.,0.],[.5,0.,.5]])
 allS=triples(x);fitS=triples(x[:1]);m,n=removed_mass(x[1],allS-fitS)
 assert n==3 and abs(m-.875)<1e-14, (n,m)
 assert abs(score_renorm(np.array([.6]),np.array([.25]))[0]-(.5+.1/.75))<1e-14
 assert score_renorm(np.array([.6,.4]),np.array([.25,.25])).tolist()[0]>.5
 assert score_renorm(np.array([.6,.4]),np.array([.25,.25])).tolist()[1]<.5
 # Null-block exact spectral property (small Hermitian example)
 phi0=np.array([1,0,0],dtype=np.complex128)
 phi1=np.array([0,1,0],dtype=np.complex128)
 Delta=.5*np.outer(phi1,phi1.conj())-.5*np.outer(phi0,phi0.conj())
 w,V=np.linalg.eigh(Delta)
 assert np.allclose(V[2,np.abs(w)>1e-10],0)
 print('SELF-TEST PASS F3-B | masa Phi3, autovectores no nulos y contrafactual analitico; sin eigsh')


def run(a):
 if not a.confio_en_pickle_local:raise ValueError('Se requiere --confio-en-pickle-local para tu df_final.pkl propio')
 root=Path(a.raiz).expanduser();out=Path(a.out).expanduser()
 if not root.is_dir() or not out.parent.is_dir():raise FileNotFoundError('Raiz o directorio de salida inexistente')
 if out.exists():raise FileExistsError('No se sobrescribe salida existente: '+str(out))
 if root.resolve()==out.parent.resolve() or root.resolve() in out.parent.resolve().parents:
  raise ValueError('La salida no puede guardarse dentro de la raiz historica')
 e3=Path(a.csv_e3).expanduser();f1=Path(a.f1_json).expanduser();f3a=Path(a.f3a_json).expanduser()
 for kind,path in [('e3_csv',e3),('f1_json',f1)]:
  if not path.is_file() or sha(path)!=EXPECTED[kind]:raise ValueError(f'SHA de {kind} no coincide')
 check_f3a(f3a)
 paths={k:pinned(root,k,getattr(a,k)) for k in ('df','splits','support','cache')}
 print('F3-B | Fuentes y funciones historicas verificadas. SIN eigsh ni entrenamiento.',flush=True)
 with np.load(paths['splits'],allow_pickle=False) as z:
  train=np.asarray(z['idx_train'],dtype=np.int64);val=np.asarray(z['idx_val'],dtype=np.int64)
 if (len(train),len(val))!=(7483,1069) or np.unique(train).size!=N or np.intersect1d(train,val).size:
  raise ValueError('Split original incompatible')
 import pandas as pd
 df=pd.read_pickle(paths['df'])
 if len(df)!=10691:raise ValueError('df de longitud inesperada')
 cols=[f'p_{e}' for e in ELEMENTOS if f'p_{e}' in df.columns]
 if len(cols)!=84:raise ValueError('Fracciones atomicas distintas a 84')
 if np.any(train<0) or np.any(train>=len(df)):
  raise ValueError('Indices TRAIN fuera del dataframe')
 x=df.iloc[train].loc[:,cols].to_numpy(dtype=np.float64)
 if not np.isfinite(x).all() or np.any(x < -1e-12):raise ValueError('Fracciones TRAIN invalidas')
 x=np.maximum(x,0.)
 row_sum=np.sum(x,axis=1)
 if np.any(row_sum<=0):raise ValueError('Filas TRAIN sin fracciones')
 X=x/row_sum[:,None]
 archive=np.load(paths['support'],allow_pickle=False)
 if archive.shape!=(8399,3):raise ValueError('Forma del soporte global inesperada')
 fullS=set(map(tuple,np.asarray(archive,dtype=int)))
 if len(fullS)!=8399 or fullS!=triples(X):raise ValueError('Soporte TRAIN no reproduce archivo historico')
 with np.load(paths['cache'],allow_pickle=False) as z:
  y=np.asarray(z['y_train'],dtype=np.int8)
 if len(y)!=N or np.sum(y)!=4339 or set(np.unique(y))!={0,1}:
  raise ValueError('Etiquetas TRAIN distintas a E3')
 folds,history=load_e3(e3)
 f1_report=json.loads(f1.read_text(encoding='utf-8'))
 f1_rows={s['fold']:s for s in f1_report['por_fold']}
 masses=np.zeros(N,dtype=np.float64)
 counts=np.zeros(N,dtype=np.int16)
 for f in range(1,6):
  hold=np.flatnonzero(folds==f);fit=np.flatnonzero(folds!=f)
  supp=triples(X[fit]);extra=fullS-supp
  if len(extra)!=f1_rows[f]['triples_globales_ausentes_en_fit']:
   raise ValueError('Numero de coordenadas fuera de FIT difiere de F1')
  for i in hold:
   masses[i],counts[i]=removed_mass(X[i],extra)
  fr=f1_rows[f]
  if (int(np.sum(counts[hold]>0))!=fr['hold_con_algun_triple_no_visto_en_fit']
      or not np.isclose(np.mean(masses[hold]),fr['masa_l2_en_triples_nuevos']['media'],atol=1e-11,rtol=0)):
   raise ValueError('Las masas o conteos no coinciden con el informe F1')
  print(f'F3-B | Fold {f} | fuera FIT={len(extra)} | HOLD afectados={np.sum(counts[hold]>0)} | max masa={np.max(masses[hold]):.8f}',flush=True)
 if np.any(masses>=1-1e-12):raise ValueError('Hay HOLD con masa FIT nula; renormalizacion indefinida')
 if history.min()<=1e-7 or history.max()>=1-1e-7:
  raise ValueError('Existen scores historicos recortados (clip): no invertir sin modelo')
 new=score_renorm(history,masses)
 pred_old=history>=.5;pred_new=new>=.5
 if np.any(pred_old!=pred_new):
  raise RuntimeError('Cambio de decision: contradice la invariancia teorica; revisar')
 affected=counts>0
 allmask=np.ones(N,dtype=bool)
 per=[]
 for f in range(1,6):
  mk=folds==f
  per.append({'fold':f,'n_hold':int(np.sum(mk)),
              'n_affected':int(np.sum(mk&affected)),
              'masa_extra':describe(masses[mk]),
              'max_abs_delta_score':float(np.max(np.abs(new[mk]-history[mk]))),
              'auc_original':metrics(y,history,mk)['roc_auc'],
              'auc_renorm_analitico':metrics(y,new,mk)['roc_auc']})
 report={
  'tipo':'H2B2A7_PHI3_F3B_CONTRAFACTUAL_ANALITICO_NORMALIZACION',
  'fecha_utc':datetime.now(timezone.utc).isoformat(),
  'alcance':'Solo TRAIN: puntuaciones historicas reescaladas analiticamente; NO modelo FIT-only reentrenado',
  'fuentes_sha256':{k:EXPECTED[k] for k in ('df','splits','support','cache','e3_csv','f1_json')},
  'f3a_json_sha256':sha(f3a),
  'script_sha256':sha(Path(__file__)),
  'hipotesis':['Modos retenidos tienen autovalores no nulos y soporte dentro de FIT',
              'Representacion FIT conserva exactamente las amplitudes de las coordenadas observadas',
              'Re-normalizacion de HOLD restringido a norma unidad sin otras transformaciones',
              'Scores originales no estaban recortados por clip',
              'No se recomputan eigsh ni autovectores numericos'],
  'formula_score_renorm':'clip(0.5 + (score_historico-0.5)/(1-masa_excluida), 1e-7, 1-1e-7)',
  'interpretacion_sin_renorm':'Score invariante por proyeccion sobre modos no nulos con soporte FIT',
  'por_fold':per,
  'global':{
   'n':N,'n_afectados':int(np.sum(affected)),
   'masses_all':describe(masses),'masses_affected':describe(masses[affected]),
   'scores_originales_minmax':[float(np.min(history)),float(np.max(history))],
   'delta_abs_score_renorm':describe(np.abs(new-history)),
   'num_scores_cambian_renorm':int(np.sum(new!=history)),
   'num_scores_recortados_renorm':int(np.sum((new<=1e-7)|(new>=1-1e-7))),
   'decisiones_iguales':int(np.sum(pred_old==pred_new)),
   'metricas_oof_original':metrics(y,history,allmask),
   'metricas_oof_renorm_analitico':metrics(y,new,allmask),
   'metricas_originales_afectados':metrics(y,history,affected),
   'metricas_renorm_analitico_afectados':metrics(y,new,affected),
   'metricas_originales_no_afectados':metrics(y,history,~affected),
   'metricas_renorm_analitico_no_afectados':metrics(y,new,~affected),
  },
  'dictamen':'ANALISIS_CONDICIONAL_DE_RENORMALIZACION_NO_ES_VALIDACION_FIT_ONLY',
  'limitaciones':['No prueba espectro numerico ni presencia de modos casi nulos en modelos historicos',
                  'No cambia el esquema de particiones ni corrige solapamiento composicional',
                  'No infiere sesgo causal ni sustituye reentrenamiento grouped split',
                  'No utiliza VAL/TEST, no crea un modelo alternativo'],
 }
 with out.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
 print('F3-B COMPLETADA | afectados=',report['global']['n_afectados'],
       '| decisiones iguales=',report['global']['decisiones_iguales'],flush=True)
 print('F3-B | AUC historico=',report['global']['metricas_oof_original']['roc_auc'],
       '| AUC contrafactual renorm=',report['global']['metricas_oof_renorm_analitico']['roc_auc'],flush=True)
 print('JSON:',out,flush=True)


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--self-test',action='store_true')
 p.add_argument('--raiz');p.add_argument('--csv-e3');p.add_argument('--f1-json');p.add_argument('--f3a-json');p.add_argument('--out')
 for k in FILES:p.add_argument('--'+k,help='Ruta opcional a archivo pinned '+FILES[k])
 p.add_argument('--confio-en-pickle-local',action='store_true')
 a=p.parse_args()
 if a.self_test:
  selftest();return
 if not all((a.raiz,a.csv_e3,a.f1_json,a.f3a_json,a.out)):
  p.error('Se requieren --raiz, --csv-e3, --f1-json, --f3a-json y --out')
 run(a)

if __name__=='__main__':main()
