#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H2B2A7 | Etapa F2: solapamiento composicional FIT/HOLD y metricas OOF.

SOLO lectura de artefactos TRAIN originales, por SHA-256 fijado.
No vuelve a entrenar, no llama eigsh, no usa VAL/TEST, no modifica Phi3.
LEE etiquetas y scores historicos SOLO para caracterizar subgrupos OOF.

Las coincidencias de fracciones atomicas (12 decimales) NO demuestran
identidad de registros cristalograficos y NO prueban por si mismas sesgo causal.

IMPORTANTE: pandas.read_pickle ejecuta deserializacion potencialmente insegura.
Autorizarlo solamente para df_final.pkl propio, validado con SHA-256.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ELEMENTS = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
"Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
"Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra "
"Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og").split()
assert len(ELEMENTS) == 118

EXPECTED_SHA = {
    "df": "42c0a2afc92c65b29a9f081bdff813362a8246f020e928bd634ed4a6599008f2",
    "splits": "1f9eb162adaf0d10301f5b6deb761a15ba5ef9fbb231080e38f0902c826812ed",
    "cache": "4a2ebcd6f1fc19663c68ae202eb9caca4a3d607a17dc410e2efaf5f7898f27d3",
    "e3_csv": "9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88",
    "f1_json": "1748c27f503c884893c77844ffb29e2b4ea18d9958238b87d2df590311ccf4b9",
}
FILES = {
    "df": "df_final.pkl",
    "splits": "transfer_splits_A4_AQ4.npz",
    "cache": "HELSTROM512_COORDINATES_CACHE.npz",
}
EXPECTED_N = 7483


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pinned_file(root, kind, manual=None):
    if manual:
        file = Path(manual).expanduser()
        if not file.is_file() or sha256(file) != EXPECTED_SHA[kind]:
            raise ValueError(f"{kind}: archivo inexistente o SHA-256 incorrecto: {file}")
        return file
    name = FILES[kind]
    candidates = []
    if kind == "df":
        candidates.append(root / "Checkpoints" / "H2B_CHECKPOINT_20261006_132207" / "dataframes" / name)
    candidates.append(root / name)
    for candidate in itertools.chain(candidates, root.rglob(name)):
        if candidate.is_file() and sha256(candidate) == EXPECTED_SHA[kind]:
            return candidate
    raise FileNotFoundError(f"No se encontro {name} con hash esperado; use --{kind}")


def load_e3(path):
    fold = np.zeros(EXPECTED_N, dtype=np.int8)
    scores = np.full(EXPECTED_N, np.nan, dtype=np.float64)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        needed = {"indice_train_local", "fold", "score_historico"}
        if not needed.issubset(set(rd.fieldnames or [])):
            raise ValueError(f"CSV E3 sin columnas {sorted(needed)}")
        for row in rd:
            i = int(row["indice_train_local"])
            f = int(row["fold"])
            if not (0 <= i < EXPECTED_N and 1 <= f <= 5) or fold[i] != 0:
                raise ValueError("Indice/fold fuera de rango o duplicado en CSV E3")
            fold[i] = f
            scores[i] = float(row["score_historico"])
    if np.any(fold == 0) or not np.isfinite(scores).all():
        raise ValueError("CSV E3 incompleto/no finito")
    for f, n in enumerate((1497, 1497, 1497, 1496, 1496), 1):
        if int(np.sum(fold == f)) != n:
            raise ValueError(f"Tamano HOLD incorrecto fold {f}")
    return fold, scores


def make_groups(X, decimals=12):
    # Las llaves de bytes se comparan exactamente despues del redondeo declarado.
    groups = defaultdict(list)
    for i, row in enumerate(X):
        fixed = np.round(row, decimals).astype("<f8", copy=True)
        fixed[fixed == 0.0] = 0.0  # unifica signo de cero
        groups[fixed.tobytes()].append(i)
    return list(groups.values())


def analyze_groups(groups, fold, y):
    n = len(fold)
    seen_in_fit = np.zeros(n, dtype=bool)
    seen_opposite_label_in_fit = np.zeros(n, dtype=bool)
    group_size = np.zeros(n, dtype=np.int32)
    crossing = 0
    group_with_conflicting_labels = 0
    samples_in_conflicting_groups = 0
    group_size_hist = Counter()
    for members in groups:
        size = len(members)
        group_size_hist[size] += 1
        group_size[members] = size
        fold_counts = Counter(int(fold[i]) for i in members)
        label_counts = Counter(int(y[i]) for i in members)
        if len(fold_counts) > 1:
            crossing += 1
        if len(label_counts) > 1:
            group_with_conflicting_labels += 1
            samples_in_conflicting_groups += size
        # Una repeticion en el mismo HOLD no cuenta como observada en FIT.
        for i in members:
            if len(fold_counts) > 1:
                seen_in_fit[i] = True
                seen_opposite_label_in_fit[i] = any(
                    fold[j] != fold[i] and y[j] != y[i]
                    for j in members
                )
    return {
        "seen_in_fit": seen_in_fit,
        "seen_opposite_label_in_fit": seen_opposite_label_in_fit,
        "group_size": group_size,
        "n_unique_compositions": len(groups),
        "n_groups_cross_folds": crossing,
        "n_groups_label_disagreement": group_with_conflicting_labels,
        "n_samples_in_label_disagreement_groups": samples_in_conflicting_groups,
        "n_groups_with_duplicates": sum(k for s, k in group_size_hist.items() if s > 1),
        "n_rows_with_duplicates": sum(s * k for s, k in group_size_hist.items() if s > 1),
        "max_group_size": int(max(group_size_hist)),
        "group_size_distribution": {str(s): int(k) for s, k in sorted(group_size_hist.items())},
    }


def metrics(y, scores, subset, weights=None):
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score
    idx = np.flatnonzero(subset)
    if not len(idx):
        return {"n": 0, "accuracy": None, "balanced_accuracy": None, "roc_auc": None}
    target, prob = y[idx], scores[idx]
    w = None if weights is None else weights[idx]
    pred = (prob >= 0.5).astype(int)
    m = {
        "n": int(len(idx)),
        "afm": int(np.sum(target == 0)),
        "fm": int(np.sum(target == 1)),
        "accuracy": float(accuracy_score(target, pred, sample_weight=w)),
        "balanced_accuracy": None,
        "roc_auc": None,
    }
    if np.unique(target).size == 2:
        m["balanced_accuracy"] = float(balanced_accuracy_score(target, pred, sample_weight=w))
        m["roc_auc"] = float(roc_auc_score(target, prob, sample_weight=w))
    return m


def self_test():
    # Grupos A(0,1) cruzan folds e iguales; B(2,3) mismo fold,
    # C(4,5) cruzan folds y discrepan en etiqueta; D(6) unico.
    X = np.array([[.6,.4],[.6,.4],[.3,.7],[.3,.7],
                  [.2,.8],[.2,.8],[1,0]], dtype=float)
    fold = np.array([1,2,1,1,3,4,5], dtype=np.int8)
    y = np.array([0,0,1,1,0,1,0], dtype=np.int8)
    groups = make_groups(X, 12)
    ans = analyze_groups(groups, fold, y)
    assert ans["n_unique_compositions"] == 4
    assert ans["n_groups_cross_folds"] == 2
    assert ans["seen_in_fit"].tolist() == [True, True, False, False, True, True, False]
    assert ans["seen_opposite_label_in_fit"].tolist() == [False, False, False, False, True, True, False]
    assert ans["n_groups_label_disagreement"] == 1
    assert ans["max_group_size"] == 2
    print("SELF-TEST PASS F2 | cruces por composicion, etiquetas, folds; sin eigsh ni entrenamientos")


def run(args):
    if not args.confio_en_pickle_local:
        raise ValueError("Se requiere --confio-en-pickle-local para df_final.pkl propio")
    root = Path(args.raiz).expanduser()
    output = Path(args.out).expanduser()
    e3 = Path(args.csv_e3).expanduser()
    f1 = Path(args.f1_json).expanduser()
    if not root.is_dir() or not output.parent.is_dir():
        raise FileNotFoundError("Raiz o carpeta de salida inexistentes")
    if output.exists():
        raise FileExistsError(f"No se sobrescribe: {output}")
    if output.resolve() == root.resolve() or root.resolve() in output.resolve().parents:
        raise ValueError("La salida debe guardarse fuera de la raiz historica")
    for kind, file in (("e3_csv", e3), ("f1_json", f1)):
        if not file.is_file() or sha256(file) != EXPECTED_SHA[kind]:
            raise ValueError(f"{kind}: ruta inexistente o SHA-256 diferente del fijado")
    paths = {name: pinned_file(root, name, getattr(args, name))
             for name in ("df", "splits", "cache")}
    print("F2 | Hashes de DF, splits, cache, E3 y F1 verificados. SOLO TRAIN.", flush=True)
    fold, scores = load_e3(e3)
    with f1.open(encoding="utf-8") as fh:
        f1_report = json.load(fh)
    if f1_report["n_triples_soporte_global"] != 8399 or len(f1_report["por_fold"]) != 5:
        raise ValueError("Informe F1 inesperado")
    with np.load(paths["splits"], allow_pickle=False) as z:
        idx_train = np.asarray(z["idx_train"], dtype=np.int64)
        idx_val = np.asarray(z["idx_val"], dtype=np.int64)
    if len(idx_train) != EXPECTED_N or len(idx_val) != 1069 or np.unique(idx_train).size != EXPECTED_N:
        raise ValueError("Split TRAIN invalido")
    if np.intersect1d(idx_train, idx_val).size:
        raise ValueError("TRAIN y VAL se intersecan")
    with np.load(paths["cache"], allow_pickle=False) as z:
        y = np.asarray(z["y_train"], dtype=np.int64)
    if len(y) != EXPECTED_N or set(np.unique(y)) != {0, 1}:
        raise ValueError("Etiquetas TRAIN invalidas")
    if int(np.sum(y)) != 4339:
        raise ValueError("Distribucion de etiquetas difiere de etapa E")

    import pandas as pd
    df = pd.read_pickle(paths["df"])
    if len(df) != 10691:
        raise ValueError("DataFrame de origen con numero de filas inesperado")
    cols = [f"p_{e}" for e in ELEMENTS if f"p_{e}" in df.columns]
    if len(cols) != 84:
        raise ValueError("No se encontraron 84 fracciones composicionales")
    x = df[cols].to_numpy(dtype=np.float64)
    if not np.isfinite(x).all() or np.any(x < -1e-12):
        raise ValueError("Composiciones no finitas o negativas")
    x = np.maximum(x, 0)
    totals = x.sum(axis=1)
    if np.any(totals <= 0):
        raise ValueError("Composiciones sin masa")
    x = x / totals[:, None]
    X = x[idx_train]
    # Asegura que la identidad entre particiones de F1 y F2 es recuperable.
    g12 = analyze_groups(make_groups(X, 12), fold, y)
    g10 = analyze_groups(make_groups(X, 10), fold, y)
    groups_exact = analyze_groups(make_groups(X, 16), fold, y)
    f1folds = {r["fold"]: r for r in f1_report["por_fold"]}
    per_fold = []
    for f in range(1, 6):
        mask = fold == f
        got12 = int(np.sum(g12["seen_in_fit"] & mask))
        got10 = int(np.sum(g10["seen_in_fit"] & mask))
        if got12 != f1folds[f]["n_hold_composicion_vista_en_fit_decimales_12"]:
            raise ValueError(f"Fold {f}: composiciones 12d no coinciden con F1")
        if got10 != f1folds[f]["n_hold_composicion_vista_en_fit_decimales_10"]:
            raise ValueError(f"Fold {f}: composiciones 10d no coinciden con F1")
        per_fold.append({
            "fold": f,
            "n_hold": int(np.sum(mask)),
            "n_hold_composicion_vista_fit_12d": got12,
            "n_hold_vista_fit_y_etiqueta_opuesta": int(np.sum(mask & g12["seen_opposite_label_in_fit"])),
            "metricas_hold_total": metrics(y, scores, mask),
            "metricas_hold_vista_fit": metrics(y, scores, mask & g12["seen_in_fit"]),
            "metricas_hold_no_vista_fit": metrics(y, scores, mask & ~g12["seen_in_fit"]),
        })
        print(f"F2 | Fold {f}: visto FIT {got12} / {int(np.sum(mask))}; "
              f"conflictos etiqueta {per_fold[-1]['n_hold_vista_fit_y_etiqueta_opuesta']}", flush=True)
    if int(np.sum(g12["seen_in_fit"])) != 1872:
        raise ValueError("El total 12d difiere de F1: 1872")
    group_weights = 1 / np.asarray(g12["group_size"], dtype=float)
    allmask = np.ones(EXPECTED_N, dtype=bool)
    full_metrics = metrics(y, scores, allmask)
    if not (abs(full_metrics["accuracy"] - .798342910597354) < 1e-13
            and abs(full_metrics["balanced_accuracy"] - .7943576207155998) < 1e-13
            and abs(full_metrics["roc_auc"] - .8857203102578132) < 1e-13):
        raise ValueError("Las metricas globales OOF no coinciden con E3")
    summary = {
        "n_train": EXPECTED_N,
        "n_composiciones_unicas_12d": g12["n_unique_compositions"],
        "n_grupos_12d_repetidos": g12["n_groups_with_duplicates"],
        "n_muestras_en_grupos_12d_repetidos": g12["n_rows_with_duplicates"],
        "tamano_max_grupo_12d": g12["max_group_size"],
        "n_grupos_12d_distribuidos_en_varios_folds": g12["n_groups_cross_folds"],
        "n_muestras_hold_con_composicion_vista_en_fit_12d": int(np.sum(g12["seen_in_fit"])),
        "fraccion_hold_composicion_vista_en_fit_12d": float(np.mean(g12["seen_in_fit"])),
        "n_muestras_hold_con_composicion_vista_y_etiqueta_opuesta": int(np.sum(g12["seen_opposite_label_in_fit"])),
        "n_grupos_12d_con_etiquetas_discordantes": g12["n_groups_label_disagreement"],
        "n_muestras_en_grupos_12d_con_etiquetas_discordantes": g12["n_samples_in_label_disagreement_groups"],
        "n_hold_con_composicion_vista_en_fit_10d": int(np.sum(g10["seen_in_fit"])),
        "n_hold_con_composicion_vista_en_fit_16d": int(np.sum(groups_exact["seen_in_fit"])),
        "metricas_historicas_todas": full_metrics,
        "metricas_hold_composicion_vista_en_fit": metrics(y, scores, g12["seen_in_fit"]),
        "metricas_hold_composicion_no_vista_en_fit": metrics(y, scores, ~g12["seen_in_fit"]),
        "metricas_ponderadas_inverso_tamano_grupo_composicional": metrics(y, scores, allmask, group_weights),
    }
    report = {
        "tipo": "H2B2A7_PHI3_ETAPA_F2_SOLAPAMIENTO_COMPOSICIONAL_Y_METRICAS",
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "alcance": "Solo TRAIN; descriptivo OOF; lee etiquetas y scores historicos; no modelos ni eigsh",
        "fuentes_sha256": EXPECTED_SHA,
        "script_sha256": sha256(Path(__file__)),
        "criterio_coincidencia": "Fracciones atomicas normalizadas, redondeadas a 12 decimales; se comparan tambien 10 y 16 decimales",
        "n_composiciones": 84,
        "por_fold": per_fold,
        "global": summary,
        "dictamen": "DESCRIPTIVO_DE_COMPOSICIONES_REPETIDAS; NO_DEMUESTRA_FUGA_ETIQUETAS_NI_SESGO_CAUSAL",
        "limitaciones": [
            "Coincidencia composicional NO equivale a registro experimental o estructura cristalina identicos.",
            "Las clases FM/AFM pueden ser distintas para una misma composicion; se cuenta discordancia.",
            "La comparacion de metricas de vistos/no vistos es observacional y no aisla causalmente el efecto de repeticion.",
            "No es validacion con particion agrupada ni reentrenamiento con soporte FIT-only.",
            "No se usan filas VAL/TEST ni se modifica ningun modelo o archivo historico.",
        ],
    }
    with output.open("x", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False, allow_nan=False)
    print("F2 COMPLETADA | muestras vistas en FIT:", summary["n_muestras_hold_con_composicion_vista_en_fit_12d"], flush=True)
    print("F2 | JSON:", output, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--raiz")
    p.add_argument("--csv-e3")
    p.add_argument("--f1-json")
    p.add_argument("--out")
    p.add_argument("--df", help="Ruta explicita al df_final.pkl")
    p.add_argument("--splits", help="Ruta explicita al transfer_splits_A4_AQ4.npz")
    p.add_argument("--cache", help="Ruta explicita al HELSTROM512_COORDINATES_CACHE.npz")
    p.add_argument("--confio-en-pickle-local", action="store_true")
    a = p.parse_args()
    if a.self_test:
        self_test()
        return
    if not (a.raiz and a.csv_e3 and a.f1_json and a.out):
        p.error("Se requieren --raiz, --csv-e3, --f1-json y --out")
    run(a)


if __name__ == "__main__":
    main()
