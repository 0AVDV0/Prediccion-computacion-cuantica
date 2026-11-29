#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 | F1: diagnostico de soporte Phi3 FIT-only frente a TRAIN-completo.

Solamente analiza fracciones composicionales y asignacion ya archivada de folds.
NO lee etiquetas, NO ejecuta eigsh, NO entrena, NO crea/reemplaza matrices Phi3.
No publica composiciones, indices de muestras ni predicciones individuales.

Proposito: cuantificar hasta que punto el soporte global de 8399 triples
incluye triples que no se habrian descubierto con FIT de cada fold.
NO se puede inferir de esto directamente la magnitud de sesgo de las metricas.

ATENCION: pandas.read_pickle es potencialmente inseguro para archivos no confiables.
Se permite solo tras verificar SHA-256 y suministrar --confio-en-pickle-local.
"""
from __future__ import annotations
import argparse, csv, hashlib, itertools, json, math
from pathlib import Path
from datetime import datetime, timezone
import numpy as np

PERIODICA = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
"Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
"Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra "
"Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
assert len(PERIODICA) == 118
SHA = {
 'df': '42c0a2afc92c65b29a9f081bdff813362a8246f020e928bd634ed4a6599008f2',
 'splits': '1f9eb162adaf0d10301f5b6deb761a15ba5ef9fbb231080e38f0902c826812ed',
 'support': 'f3b232dde3865498a0a17a6d3ab9a6d23399e5e60c7b3ad4082cdb6aad73c2c5',
 'e3_csv': '9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88',
}
FILES = {'df':'df_final.pkl','splits':'transfer_splits_A4_AQ4.npz','support':'Phi3_support_triples.npy'}
EPS = 1e-14


def file_hash(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''): h.update(b)
 return h.hexdigest()


def find_pinned(root, kind, manual=None):
 if manual:
  p=Path(manual).expanduser()
  if not p.is_file(): raise FileNotFoundError(p)
  if file_hash(p)!=SHA[kind]: raise ValueError(f'SHA no coincide ({kind}): {p}')
  return p
 name=FILES[kind]
 candidates=[]
 if kind=='df': candidates.append(root/'Checkpoints'/'H2B_CHECKPOINT_20261006_132207'/'dataframes'/name)
 candidates.append(root/name)
 seen=set()
 for p in itertools.chain(candidates, root.rglob(name)):
  if p in seen:continue
  seen.add(p)
  if p.is_file() and file_hash(p)==SHA[kind]:return p
 raise FileNotFoundError(f'No se encontro {name} con el SHA historico esperado. Usar --{kind}.')


def triples_in_rows(x):
 s=set()
 for row in x:
  active=np.flatnonzero(row>EPS)
  for t in itertools.combinations_with_replacement(map(int,active),3):s.add(t)
 return s


def multiplicity(t):
 a,b,c=t
 return 1 if a==b==c else (3 if a==b or b==c else 6)


def mass_of_extra_triples(x_hold, global_support, fit_support):
 """Evalua masa l2 de amplitudes en triples conocidos solo por HOLD."""
 extra=global_support-fit_support
 masses=[]; n_triples=[]
 for row in x_hold:
  active=np.flatnonzero(row>EPS)
  total=0.; count=0
  for t in itertools.combinations_with_replacement(map(int,active),3):
   if t in extra:
    a,b,c=t
    total+=multiplicity(t)*float(row[a])*float(row[b])*float(row[c]);count+=1
  masses.append(total);n_triples.append(count)
 return np.array(masses,dtype=np.float64),np.array(n_triples,dtype=np.int64)


def composition_keys(x, decimals=10):
 return [np.round(row,decimals).astype('<f8',copy=False).tobytes() for row in x]


def describe(values):
 a=np.asarray(values,dtype=float)
 return {'min':float(np.min(a)), 'media':float(np.mean(a)),
         'mediana':float(np.median(a)), 'max':float(np.max(a)), 'suma':float(np.sum(a))}


def read_assignments(p):
 assign=np.full(7483,-1,dtype=np.int8)
 with p.open('r',encoding='utf-8-sig',newline='') as f:
  rd=csv.DictReader(f)
  if not {'indice_train_local','fold'}.issubset(rd.fieldnames or []):
   raise ValueError('El CSV E3 no contiene indice_train_local y fold')
  for row in rd:
   i=int(row['indice_train_local']);fold=int(row['fold'])
   if not (0<=i<7483 and 1<=fold<=5):raise ValueError('Indice/fold fuera de rango')
   if assign[i]!=-1:raise ValueError('Indices repetidos en el CSV E3')
   assign[i]=fold
 if np.any(assign==-1):raise ValueError('El CSV E3 no cubre 7483 posiciones')
 expected=[1497,1497,1497,1496,1496]
 for f,n in enumerate(expected,start=1):
  if np.sum(assign==f)!=n:raise ValueError(f'Tamano HOLD distinto para fold {f}')
 return assign


def test():
 x=np.array([[.5,.5,0.],[0.,0.,1.],[.25,.75,0.]],dtype=float)
 s=triples_in_rows(x)
 fit=triples_in_rows(x[:1])
 assert (2,2,2) in s and (2,2,2) not in fit
 masses,n=mass_of_extra_triples(x[1:2],s,fit)
 assert n.tolist()==[1] and np.isclose(masses[0],1.)
 p=np.array([[.5,.5],[.2,.8]])
 alltriples=triples_in_rows(p)
 assert len(alltriples)==4
 m,_=mass_of_extra_triples(p,alltriples,set())
 np.testing.assert_allclose(m,[1.,1.],atol=1e-12)
 assert len(composition_keys(p,10))==2
 print('SELF-TEST PASS F1 | soporte FIT vs TRAIN y masa excluida; sin modelos ni eigsh')


def run(a):
 if not a.confio_en_pickle_local:
  raise ValueError('La lectura del DataFrame exige --confio-en-pickle-local (solo pickle propio y confiable)')
 root=Path(a.raiz).expanduser()
 out=Path(a.out).expanduser()
 if out.exists():raise FileExistsError(f'No se sobrescribe: {out}')
 if not root.is_dir() or not out.parent.is_dir():raise FileNotFoundError('Raiz o carpeta de salida inexistente')
 if root.resolve()==out.resolve().parent or root.resolve() in out.resolve().parents:
  raise ValueError('El informe debe guardarse fuera de la carpeta historica')
 paths={k:find_pinned(root,k,getattr(a,k)) for k in ('df','splits','support')}
 csv_e3=Path(a.csv_e3).expanduser()
 if not csv_e3.is_file() or file_hash(csv_e3)!=SHA['e3_csv']:
  raise ValueError('El CSV E3 es inexistente o su SHA-256 difiere del certificado')
 print('F1 | Hashes de DF, splits, soporte y CSV E3 verificados. SOLO LECTURA.',flush=True)
 import pandas as pd
 df=pd.read_pickle(paths['df'])
 if len(df)!=10691:raise ValueError('El DataFrame no tiene 10691 filas')
 cols=[f'p_{e}' for e in PERIODICA if f'p_{e}' in df.columns]
 if len(cols)!=84:raise ValueError(f'Esperadas 84 fracciones atomicas; obtenidas {len(cols)}')
 x=df.loc[:,cols].to_numpy(dtype=np.float64)
 if not np.isfinite(x).all() or (x<-1e-12).any():raise ValueError('Fracciones no finitas/negativas')
 x=np.maximum(x,0)
 sums=x.sum(axis=1)
 if (sums<=0).any():raise ValueError('Filas sin composicion')
 x=x/sums[:,None]
 with np.load(paths['splits'],allow_pickle=False) as z:
  idx_train=np.asarray(z['idx_train'],dtype=np.int64)
  idx_val=np.asarray(z['idx_val'],dtype=np.int64)
 if len(idx_train)!=7483 or len(idx_val)!=1069 or np.unique(idx_train).size!=7483 or np.intersect1d(idx_train,idx_val).size:
  raise ValueError('Indices TRAIN/VAL no son los esperados')
 if (idx_train<0).any() or (idx_train>=len(df)).any():raise ValueError('Indices TRAIN invalidos')
 X=x[idx_train]
 archive=np.load(paths['support'],allow_pickle=False)
 if archive.shape!=(8399,3) or np.any(archive<0) or np.any(archive>=84):
  raise ValueError('Soporte historico no coincide en dimensiones/indices')
 archive_set=set(map(tuple,np.asarray(archive,dtype=int)))
 global_support=triples_in_rows(X)
 if archive_set!=global_support:
  raise ValueError(f'El soporte archivado no coincide con TRAIN: archivo={len(archive_set)}, regenerado={len(global_support)}; abortando')
 print('F1 | Soporte global reconstruido: 8399 triples. Comparando 5 folds...',flush=True)
 fold_id=read_assignments(csv_e3)
 folds=[]
 for f in range(1,6):
  hold=np.flatnonzero(fold_id==f);fit=np.flatnonzero(fold_id!=f)
  Xfit,Xhold=X[fit],X[hold]
  supp_fit=triples_in_rows(Xfit)
  if not supp_fit.issubset(global_support):raise RuntimeError('Inconsistencia de soporte')
  extra=global_support-supp_fit
  masses,counts=mass_of_extra_triples(Xhold,global_support,supp_fit)
  if (masses < -1e-12).any() or (masses > 1+1e-9).any():raise RuntimeError('Masa no fisica')
  # Cruce de composiciones: prueba descriptiva, no identifica duplicados exactos por compuesto.
  seen10=set(composition_keys(Xfit,10));seen12=set(composition_keys(Xfit,12))
  hold10=composition_keys(Xhold,10);hold12=composition_keys(Xhold,12)
  overlap10=sum(k in seen10 for k in hold10)
  overlap12=sum(k in seen12 for k in hold12)
  rec={
   'fold':f,'fit':len(fit),'hold':len(hold),
   'triples_soporte_fit':len(supp_fit),
   'triples_soporte_global':len(global_support),
   'triples_globales_ausentes_en_fit':len(extra),
   'hold_con_algun_triple_no_visto_en_fit':int(np.sum(counts>0)),
   'hold_sin_triples_nuevos':int(np.sum(counts==0)),
   'fraccion_hold_con_triples_nuevos':float(np.mean(counts>0)),
   'masa_l2_en_triples_nuevos':describe(masses),
   'n_triples_nuevos_activos_por_hold':describe(counts),
   'n_hold_composicion_vista_en_fit_decimales_10':overlap10,
   'n_hold_composicion_vista_en_fit_decimales_12':overlap12,
  }
  folds.append(rec)
  print(f"F1 | Fold {f}: soporte FIT={len(supp_fit)}, extra={len(extra)}, "
        f"HOLD afectados={int(np.sum(counts>0))}/{len(hold)}, "
        f"masa extra max={np.max(masses):.6g}, cruce comp(10d)={overlap10}",flush=True)
 report={
  'tipo':'H2B2A7_PHI3_F1_INDUCTIVIDAD_SOPORTE_SOLO_LECTURA',
  'fecha_utc':datetime.now(timezone.utc).isoformat(),
  'metodo':'Comparacion soporte global TRAIN vs soporte reconstruido SOLO FIT por fold; sin etiquetas ni modelos',
  'fuentes_sha256':SHA,
  'criterio_presencia':EPS,
  'shape_train':[7483,84],
  'n_triples_soporte_global':len(global_support),
  'soporte_archivado_igual_al_recalculado_como_conjunto':True,
  'lectura_de_etiquetas':False,
  'lectura_de_val_test':False,
  'ajuste_o_prediccion_de_modelo':False,
  'por_fold':folds,
  'dictamen':('DIAGNOSTICO_ESTRUCTURAL_NO_ESTIMA_SESGO_DE_METRICAS; '
             'EL SOPORTE GLOBAL INCLUYE INFORMACION_DE_COMPOSICIONES_HOLD '
             'SI HAY TRIPLES AUSENTES_EN_FIT'),
  'limitaciones':[
   'El soporte reconstruido por FIT es un diagnostico contrafactual de representacion; no es un reentrenamiento OOF.',
   'El criterio de soporte se evalua por composicion de elementos, no por informacion estructural cristalografica.',
   'Cruces composicionales redondeados no demuestran que los registros completos sean identicos.',
   'No demuestra por si solo fuga de etiquetas ni cuantifica el sesgo de accuracy/AUC.',
   'No verifica la cronologia original ni realiza validacion VAL/TEST.',
  ],
 }
 with out.open('x',encoding='utf-8') as fo:json.dump(report,fo,ensure_ascii=False,indent=2)
 print(f'F1 COMPLETADA | JSON: {out}',flush=True)


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--self-test',action='store_true')
 p.add_argument('--raiz',type=str)
 p.add_argument('--csv-e3',type=str)
 p.add_argument('--out',type=str)
 p.add_argument('--df',type=str,help='Ruta opcional al df_final.pkl historico con SHA pinneado')
 p.add_argument('--splits',type=str,help='Ruta opcional al npz historico con SHA pinneado')
 p.add_argument('--support',type=str,help='Ruta opcional al soporte historico con SHA pinneado')
 p.add_argument('--confio-en-pickle-local',dest='confio_en_pickle_local',action='store_true')
 a=p.parse_args()
 if a.self_test:test();return
 if not a.raiz or not a.csv_e3 or not a.out:p.error('Se requieren --raiz, --csv-e3 y --out')
 run(a)

if __name__=='__main__':main()
