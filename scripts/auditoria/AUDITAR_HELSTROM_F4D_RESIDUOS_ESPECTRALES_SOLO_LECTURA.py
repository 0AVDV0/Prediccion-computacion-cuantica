#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 — F4-D: residuos espectrales de los modos F4-B, SIN eigsh.

Audita Delta_f V - V diag(lambda) sobre Phi3 FIT-only y etiquetas FIT.
Verifica SHA-256 de F4-A, F4-C, de cada JSON/NPZ F4-B y del Phi3 original.
No reentrena, no ejecuta celdas del notebook, no lee VAL/TEST, no usa pickle.

Ejemplos:
  python AUDITAR_HELSTROM_F4D_RESIDUOS_ESPECTRALES_SOLO_LECTURA.py --self-test
  python AUDITAR_HELSTROM_F4D_RESIDUOS_ESPECTRALES_SOLO_LECTURA.py --base DIR --raiz ORIG --out F4D_MUESTRA.json
  python AUDITAR_HELSTROM_F4D_RESIDUOS_ESPECTRALES_SOLO_LECTURA.py --base DIR --raiz ORIG --all-modes --out F4D_800.json

Muestra inicial: 3 autovectores por signo en cada uno de 5 folds (30 modos).
Completo: 96+64 autovectores por fold (800 modos). Salidas no sobrescritas.
"""
from __future__ import annotations
import os
for key in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
    os.environ.setdefault(key, '4')
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

N=7483
D=8399
F=5
EXPECTED_F4A_JSON='1e4bd9a0c32c4ac61f3193a54e92978dab4ae1e1a23ba2ddd88f0c63605b5208'
EXPECTED_F4A_NPZ='9b0605027e0b535bb86825428ae851ad0cbfaaae2f0b6634845330be51fb8b12'
EXPECTED_F4C_JSON='3e0f0d92d1ff7c4c9b48aabddc3f0a4cab863e3a8a192473c78e1645ee0c1fc6'
EXPECTED_PHI='6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3'
EXPECTED_HOLD_HASHES={
    1:'862c1933ae8a6ce07713b2c0a06192fe8fbeaae070b7998740280f417a600c87',
    2:'68743088d8e555e2814bf494eb2e635b413d145a46882ba4b7cb208b0714e3e1',
    3:'fe37144bf5aa20208ca0c1899848649b903d9852c1c46d5a5b8576dbd7f3e17a',
    4:'8171dcafc77b31e10bacc3248d86b24b91826bbaefdd8b36dc9e385f3f0d008f',
    5:'80f9ac08e22c68a481f7ef5abfe6f497fcf5464406211cfb6c1f0a87a2aa8ee1',
}


def require(cond, message):
    if not cond:
        raise ValueError(message)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(4*1024*1024), b''):
            h.update(b)
    return h.hexdigest()


def indices_sha(idx):
    return hashlib.sha256(np.asarray(idx, dtype='<i8').tobytes()).hexdigest()


def load_json(path, expected_sha=None):
    require(path.is_file(), f'No existe: {path}')
    actual=sha(path)
    if expected_sha is not None:
        require(actual==expected_sha, f'SHA incorrecto: {path}: {actual}')
    return json.loads(path.read_text(encoding='utf-8')), actual


def select_indices(total, count):
    require(1 <= count <= total, 'Numero de modos por signo fuera de rango')
    return sorted(set(np.linspace(0, total-1, count, dtype=int).tolist()))


def apply_helstrom_blocks(X, indices, active, labels, V, block=96, verbose=False):
    """Replica Delta V de la celda 167, con weights=None, eta=0.5.

    Los elementos X son amplitudes (filas). El operador es:
      (0.5/N_FM) X_FM.T @ (X_FM.conj() @ V)
    - (0.5/N_AFM) X_AFM.T @ (X_AFM.conj() @ V).
    NO construir una matriz D x D; NO eigsh/fit. Acumular por clase.
    """
    indices=np.asarray(indices,dtype=np.int64)
    active=np.asarray(active,dtype=np.int64)
    labels=np.asarray(labels,dtype=np.int64)
    V=np.asarray(V,dtype=np.complex128)
    require(X.ndim==2 and V.ndim==2 and V.shape[0]==len(active), 'Dimensiones X/V invalidas')
    require(labels.shape==(len(indices),), 'Etiquetas FIT de tamaño incorrecto')
    require(np.all(np.isin(labels, [0,1])), 'Se requieren etiquetas 0/1')
    n0=int((labels==0).sum())
    n1=int((labels==1).sum())
    require(n0>0 and n1>0, 'Falta alguna clase en FIT')
    require(block>=1, 'Bloque debe ser >=1')
    fm=np.zeros((len(active),V.shape[1]),dtype=np.complex128)
    afm=np.zeros_like(fm)
    for start in range(0,len(indices),block):
        inds=indices[start:start+block]
        # Conserva dtype complex64 de Phi3, realizando productos en complex128.
        xb=np.asarray(X[inds],dtype=np.complex64)[:,active].astype(np.complex128,copy=False)
        yy=labels[start:start+len(inds)]
        for value, acc in ((1,fm),(0,afm)):
            part=xb[yy==value]
            if part.size:
                acc += part.T @ (part.conj() @ V)
        if verbose and (start//block + 1)%10==0:
            print(f'  FILAS FIT: {min(start+block,len(indices))}/{len(indices)}',flush=True)
    return (0.5/n1)*fm - (0.5/n0)*afm


def residual_report(V, values, DV, origins):
    V=np.asarray(V,dtype=np.complex128)
    values=np.asarray(values,dtype=np.float64)
    require(V.shape==DV.shape and V.shape[1]==len(values), 'Formas V/DV/lambda inconsistentes')
    R=DV-V*values[None,:]
    norm_v=np.linalg.norm(V,axis=0)
    norm_dv=np.linalg.norm(DV,axis=0)
    norm_res=np.linalg.norm(R,axis=0)
    rel=norm_res / np.maximum.reduce([norm_dv,np.abs(values)*norm_v,np.full_like(norm_dv,1e-14)])
    rq=np.sum(V.conj()*DV,axis=0)/np.sum(V.conj()*V,axis=0)
    rows=[]
    for i, (sector,original) in enumerate(origins):
        rows.append({'sector':sector,'indice_modo':original,'lambda_archivado':float(values[i]),
                     'norma_v':float(norm_v[i]), 'residuo_absoluto_l2':float(norm_res[i]),
                     'residuo_relativo_l2':float(rel[i]),
                     'rayleigh_real':float(rq[i].real), 'rayleigh_imag':float(rq[i].imag),
                     'delta_rayleigh_real':float(abs(rq[i].real-values[i]))})
    return rows


def locate_phi(root):
    # No explorar archivos externos a la carpeta historica fijada.
    path=root/'Phi3_train_exact.npy'
    require(path.is_file(),f'Falta Phi3 histórico en: {path}')
    require(sha(path)==EXPECTED_PHI,'Phi3 original con SHA distinto; no se utilizará')
    return path


def run(args):
    base=Path(args.base).expanduser().resolve()
    root=Path(args.raiz).expanduser().resolve()
    out=Path(args.out).expanduser().resolve()
    require(base.is_dir() and root.is_dir(), 'Las carpetas --base/--raiz deben existir')
    require(out.parent.is_dir() and not out.exists(), 'Carpeta de salida inexistente o informe ya existente')
    require(out!=root and root not in out.parents,'No escribir dentro de la raíz histórica')
    require(out.suffix.lower()=='.json','Usar --out con extension .json')
    a,_=load_json(base/'AUDITORIA_F4A_PARTICIONES_AGRUPADAS_RESULTADO.json',EXPECTED_F4A_JSON)
    c,c_sha=load_json(base/'AUDITORIA_F4C_CONSOLIDACION_AGRUPADA.json',EXPECTED_F4C_JSON)
    f4a_npz=base/'F4A_PARTICIONES_AGRUPADAS_SOLO_TRAIN.npz'
    require(f4a_npz.is_file() and sha(f4a_npz)==EXPECTED_F4A_NPZ,'NPZ F4-A SHA distinto')
    require(a.get('tipo')=='H2B2A7_F4A_PREFLIGHT_SPLITS_AGRUPADOS_SIN_ENTRENAMIENTO','Tipo F4-A inesperado')
    require(c.get('tipo')=='H2B2A7_F4C_CONSOLIDACION_OOF_AGRUPADO_FIT_ONLY','Tipo F4-C inesperado')
    phi=locate_phi(root)
    X=np.load(phi,mmap_mode='r',allow_pickle=False)
    require(X.shape==(N,D) and X.dtype==np.dtype('complex64'), 'Shape/dtype Phi3 incompatibles')

    report={'tipo':'H2B2A7_F4D_RESIDUOS_ESPECTRALES_AGRUPADOS',
            'fecha_utc':datetime.now(timezone.utc).isoformat(),
            'alcance':'Solo TRAIN FIT, sin eigsh, sin reentrenamiento, sin pickle, sin VAL/TEST',
            'modo':'TODOS_LOS_800' if args.all_modes else f'MUESTRA_{args.modos_por_signo}_POR_SIGNO_X_FOLD',
            'fuentes_sha256':{'f4a_json':EXPECTED_F4A_JSON,'f4a_npz':EXPECTED_F4A_NPZ,
                              'f4c_json':c_sha,'Phi3_train_exact.npy':EXPECTED_PHI},
            'formula':'Delta V = .5/nFM * XFM.T @ (conj(XFM) @ V) - .5/nAFM * XAFM.T @ (conj(XAFM) @ V)',
            'definicion_relativo':'||Delta v - lambda v|| / max(||Delta v||, |lambda| ||v||, 1e-14)',
            'umbral_diagnostico_relativo':args.umbral_relativo,
            'por_fold':[],
            'limitaciones':['El umbral es diagnostico, no una garantía universal de precisión espectral.',
                            'Verifica modos archivados contra el operador del FIT, no la cronología histórica.',
                            'No demuestra optimalidad global ni ausencia de sesgo por selección de representación.',
                            'No entrena ni evalúa un nuevo clasificador y no utiliza VAL/TEST.']}
    with np.load(f4a_npz,allow_pickle=False) as z:
        labels=np.asarray(z['label_por_train_local'],dtype=np.int64)
        group=np.asarray(z['group_id_por_train_local'],dtype=np.int64)
        require(labels.shape==(N,) and np.bincount(labels,minlength=2).tolist()==[3144,4339],'Labels F4-A inesperados')
        for f in range(1,F+1):
            fit=np.asarray(z[f'fold{f}_idx_fit_train_local'],dtype=np.int64)
            hold=np.asarray(z[f'fold{f}_idx_hold_train_local'],dtype=np.int64)
            require(np.unique(fit).size==len(fit) and len(fit)+len(hold)==N and
                    np.array_equal(np.sort(np.r_[fit,hold]),np.arange(N)),'FIT/HOLD invalidos')
            require(not np.intersect1d(group[fit],group[hold]).size, 'Composiciones FIT/HOLD compartidas')
            require(indices_sha(hold)==EXPECTED_HOLD_HASHES[f],f'Hold SHA equivocado: fold {f}')
            cf=c['por_fold'][f-1]
            require(cf['fold']==f and len(fit)==cf['n_fit'] and len(hold)==cf['n_hold'],f'F4-C fold {f} incongruente')
            pjson=base/f'AUDITORIA_F4B_PILOTO_FOLD{f}_RESULTADO.json'
            pnpz=base/f'AUDITORIA_F4B_PILOTO_FOLD{f}_MODOS.npz'
            jb,_=load_json(pjson,cf['sha256_json'])
            require(pnpz.is_file() and sha(pnpz)==cf['sha256_npz'],f'Fold {f}: SHA NPZ incorrecto')
            require(jb['protocolo']['fold']==f and jb['protocolo']['weights'] is None and
                    jb['protocolo']['r_plus']==96 and jb['protocolo']['r_minus']==64 and
                    jb['fase']=='PILOTO_EIGSH_NUEVO_FOLD_AGRUPADO','Protocolo F4B no coincide')
            with np.load(pnpz,allow_pickle=False) as modes:
                active=np.asarray(modes['active_coordinates'],dtype=np.int64)
                fit_npz=np.asarray(modes['idx_fit_train_local'],dtype=np.int64)
                hold_npz=np.asarray(modes['idx_hold_train_local'],dtype=np.int64)
                lp=np.asarray(modes['eigenvalues_plus'],dtype=np.float64)
                lm=np.asarray(modes['eigenvalues_minus'],dtype=np.float64)
                vp=np.asarray(modes['Vplus'],dtype=np.complex128)
                vm=np.asarray(modes['Vminus'],dtype=np.complex128)
            require(np.array_equal(fit,fit_npz) and np.array_equal(hold,hold_npz),f'Fold {f}: índices NPZ diferentes')
            require(np.array_equal(active,np.unique(active)) and active.size==jb['particion']['n_soporte_fit']
                    and np.all((active>=0)&(active<D)),f'Fold {f}: coordenadas activas incorrectas')
            mask=np.zeros(D,dtype=np.uint8);mask[active]=1
            require(hashlib.sha256(mask.tobytes()).hexdigest()==jb['particion']['mascara_fit_sha256_bool_u8'],f'Fold {f}: máscara no corresponde')
            # Verifica la mascara directamente desde Phi3 FIT, no solo el hash del NPZ.
            computed=np.zeros(D,dtype=bool)
            for st in range(0,len(fit),args.bloque):
                computed |= np.any(X[fit[st:st+args.bloque]]!=0,axis=0)
            require(np.array_equal(computed,mask.astype(bool)),f'Fold {f}: soporte FIT no coincide con Phi3')
            require(lp.shape==(96,) and lm.shape==(64,) and vp.shape==(len(active),96) and
                    vm.shape==(len(active),64),'Formas autovectores/autovalores inesperadas')
            require(np.all(np.isfinite(lp)) and np.all(np.isfinite(lm)) and
                    np.all(np.isfinite(vp)) and np.all(np.isfinite(vm)) and
                    np.all(lp>0) and np.all(lm<0),f'Fold {f}: autovalores o vectores incorrectos')
            pi=list(range(96)) if args.all_modes else select_indices(96,args.modos_por_signo)
            mi=list(range(64)) if args.all_modes else select_indices(64,args.modos_por_signo)
            VV=np.column_stack((vp[:,pi],vm[:,mi]))
            lambdas=np.r_[lp[pi],lm[mi]]
            origins=[('positivo',i) for i in pi]+[('negativo',i) for i in mi]
            print(f'F4-D | Fold {f}: FIT={len(fit)} | dimension={len(active)} | modos={len(origins)}',flush=True)
            DV=apply_helstrom_blocks(X,fit,active,labels[fit],VV,block=args.bloque,verbose=args.progreso)
            details=residual_report(VV,lambdas,DV,origins)
            max_rel=max(r['residuo_relativo_l2'] for r in details)
            max_abs=max(r['residuo_absoluto_l2'] for r in details)
            norms=np.linalg.norm(VV,axis=0)
            orth=float(np.max(np.abs(VV.conj().T@VV-np.eye(VV.shape[1]))))
            fold_report={'fold':f,'n_fit':len(fit),'n_hold':len(hold),
                         'n_coordenadas_activas':len(active), 'n_modos_analizados':len(origins),
                         'max_residuo_absoluto_l2':max_abs,'max_residuo_relativo_l2':max_rel,
                         'max_desviacion_norma_v':float(np.max(np.abs(norms-1))),
                         'max_defecto_ortogonalidad_seleccionados':orth,
                         'n_modos_sobre_umbral':int(sum(r['residuo_relativo_l2']>args.umbral_relativo for r in details)),
                         'modos':details,
                         'sha256_npz':cf['sha256_npz'],'sha256_json':cf['sha256_json']}
            report['por_fold'].append(fold_report)
            print(f'  Residuo max abs={max_abs:.3e} | rel={max_rel:.3e} | sobre umbral={fold_report["n_modos_sobre_umbral"]}',flush=True)
    report['global']={'folds_verificados':len(report['por_fold']),
                      'modos_analizados':sum(r['n_modos_analizados'] for r in report['por_fold']),
                      'max_residuo_absoluto_l2':max(r['max_residuo_absoluto_l2'] for r in report['por_fold']),
                      'max_residuo_relativo_l2':max(r['max_residuo_relativo_l2'] for r in report['por_fold']),
                      'n_modos_sobre_umbral':sum(r['n_modos_sobre_umbral'] for r in report['por_fold'])}
    report['dictamen']= ('RESIDUOS_SIN_ALERTAS_SEGUN_UMBRAL_DIAGNOSTICO' if report['global']['n_modos_sobre_umbral']==0
                        else 'RESIDUOS_CON_ALERTAS_REQUIEREN_INSPECCION')
    report['script_sha256']=sha(Path(__file__))
    with out.open('x',encoding='utf-8') as fd:
        json.dump(report,fd,indent=2,ensure_ascii=False,allow_nan=False)
    print('F4-D COMPLETADA | modos',report['global']['modos_analizados'],
          '| residuo max rel',report['global']['max_residuo_relativo_l2'],
          '| alertas',report['global']['n_modos_sobre_umbral'],flush=True)
    print('JSON:',out,flush=True)


def self_test():
    rng=np.random.default_rng(38004)
    x=(rng.normal(size=(14,8))+1j*rng.normal(size=(14,8))).astype(np.complex64)
    x=x/np.linalg.norm(x,axis=1,keepdims=True)
    x[:,7]=0
    y=np.array([0,1]*7)
    idx=np.arange(14,dtype=np.int64)
    active=np.arange(7,dtype=np.int64)
    w=rng.normal(size=(7,4))+1j*rng.normal(size=(7,4))
    # Comparación con definición densa (NO con eigsh).
    xf=x[:, :7].astype(np.complex128)
    dense=.5/7*(xf[y==1].T@xf[y==1].conj())-.5/7*(xf[y==0].T@xf[y==0].conj())
    got=apply_helstrom_blocks(x,idx,active,y,w,block=3)
    require(np.max(np.abs(got-dense@w))<3e-7,'Fallo self-test operador complejo')
    eigvals,eigvecs=np.linalg.eigh(dense.astype(np.complex128))
    r=residual_report(eigvecs,eigvals,dense@eigvecs, [('test',k) for k in range(7)])
    require(max(z['residuo_absoluto_l2'] for z in r)<1e-12,'Fallo residuo espectral synthetic')
    bad=rng.normal(size=(7,1))+1j*rng.normal(size=(7,1))
    wrong=residual_report(bad,np.array([0.6]),dense@bad,[('perturbado',0)])
    require(wrong[0]['residuo_relativo_l2']>1e-2,'Fallo deteccion autovector incorrecto')
    require(select_indices(96,3)==[0,47,95],'Selección positiva inesperada')
    require(select_indices(64,3)==[0,31,63],'Selección negativa inesperada')
    print('SELF-TEST PASS F4-D | operador complejo por bloques, residuales, modos falsos; sin eigsh ni entrenamientos',flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test',action='store_true')
    ap.add_argument('--base',help='C:\\Users\\...\\Tesis5_CONSOLIDACION')
    ap.add_argument('--raiz',help='Carpeta histórica Tesis4')
    ap.add_argument('--out',help='Archivo JSON nuevo fuera de Tesis4')
    ap.add_argument('--all-modes',action='store_true',help='Auditar los 800 modos; por defecto 30')
    ap.add_argument('--modos-por-signo',type=int,default=3,help='Con muestreo: 1 a 64 modos por signo')
    ap.add_argument('--bloque',type=int,default=96,help='Filas FIT por bloque')
    ap.add_argument('--umbral-relativo',type=float,default=1e-4,help='Umbral descriptivo de alerta')
    ap.add_argument('--progreso',action='store_true',help='Mostrar progreso cada 10 bloques')
    args=ap.parse_args()
    if args.self_test:
        self_test();return
    if not args.base or not args.raiz or not args.out:
        ap.error('--base, --raiz y --out son obligatorios')
    require(args.bloque>=16 and args.bloque<=512,'Usar --bloque entre 16 y 512')
    require(1<=args.modos_por_signo<=64,'Usar --modos-por-signo entre 1 y 64')
    require(np.isfinite(args.umbral_relativo) and 0<args.umbral_relativo<1,'Umbral relativo inválido')
    run(args)


if __name__=='__main__':
    main()
