# H2B2A7 — Reproducción OOF BWS y validación agrupada por composición (E3–F4-D)

> **Corte documental:** 29 de noviembre de 2026.  
> **Repositorio:** `0AVDV0/Prediccion-computacion-cuantica`.  
> **Rama:** `feature/h2b2a7-documentacion-cientifica`.  
> **Base remota verificada antes de preparar este corte:** [`02d9618971b42815f5bbffdd4a424eb0186f05db`](https://github.com/0AVDV0/Prediccion-computacion-cuantica/commit/02d9618971b42815f5bbffdd4a424eb0186f05db).  
> **Naturaleza:** reconstrucción retrospectiva del OOF histórico, diagnósticos composicionales, **nuevos ajustes** en validación agrupada dentro de TRAIN y verificación posterior de residuos. **No es validación externa ni prueba de ejecución QPU**.  
> **Condición editorial:** borrador preparado para revisión humana, no afirma que este corte ya se haya publicado ni fusionado en Git.

## 1. Continuidad con los documentos 07–09

Este informe **no sustituye** la [trazabilidad Phi3 y Helstrom512](08_PHI3_HELSTROM512_BWS_TRAZABILIDAD_20261122.md) ni la [auditoría de 512 modos BWS ponderados y pesos Smooth-L2-K10](09_BWS_512_MODOS_Y_PESOS_AUDITORIA_20261122.md). El documento 09 verificó el operador ponderado entrenado sobre TRAIN completo, sus **320+192 = 512 pares propios** y la identidad algebraica de los pesos archivados.

En contraste, las etapas E3–F4-D se concentran en la referencia **OOF no ponderada**, con **96 modos positivos y 64 negativos por fold**. F4-B entrena cinco operadores nuevos (uno por fold) sobre soportes Phi3 construidos solo desde sus respectivos FIT. Sus **5×160 = 800 modos** no pertenecen a la misma base que los 512 modos ponderados.

**No trasladar indebidamente la conclusión sobre los pesos:** reproducir scores OOF históricos a tolerancia no demuestra por sí solo que `FINE_ERROR_train_difficulty.npy` o `EXT_WEIGHT_train_difficulty.npy` fueron originalmente generados desde aquellos mismos scores en un pipeline aislado por fold. El origen temporal, la regla de dificultad y la independencia upstream siguen requiriendo auditoría específica.

## 2. Fuentes y reglas de preservación

- Conjunto examinado: **TRAIN = 7.483** materiales (**AFM = 3.144**, **FM = 4.339**). VAL/TEST no se utilizaron en la evaluación F4.
- Representación histórica: `Phi3_train_exact.npy`, dimensión `(7483, 8399)` en `complex64`; SHA-256 `6c2f514200cb806705663bfee928c438fa21ce83c57aadc949e17fcf0bde7af3`.
- Cuaderno histórico: `ModelosDataset2.ipynb`; SHA-256 `da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd`; celda 167 SHA-256 `496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef`.
- Particiones históricas E3: `StratifiedKFold(n_splits=5, shuffle=True, random_state=1300042)`.
- Particiones nuevas F4: `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=1300042)`, con identificador composicional por **84 fracciones atómicas normalizadas y redondeadas a 12 decimales**.
- Ajuste Helstrom: `eta = 0,5`; sin pesos (`weights=None`); `r_plus=96`, `r_minus=64`; decisión de FM con `score >= 0,5`.
- Los originales históricos, particiones binarias, vectores de predicciones fila a fila y modos `NPZ` se conservan **fuera del repositorio**. Los informes agregados y scripts incluidos en este paquete son copias fieles cuya identidad se consigna en `MANIFIESTO_SHA256.csv`.

## 3. Etapa E3 — reproducción numérica del OOF original

Se reconstruyeron mediante cinco ajustes los scores históricos sobre **7.483/7.483** posiciones HOLD. La diferencia máxima por score frente al archivo histórico fue **`1.19209289551e-07`**, con error absoluto medio **`9.61814894645e-09`**; las **7.483 decisiones** coincidieron.

Las métricas históricas recuperadas son `accuracy = 0,798342910597354`, `balanced_accuracy = 0,7943576207155998` y `ROC-AUC = 0,8857203102578132`.

**Lectura permitida:** reproducción numérica retrospectiva de los artefactos identificados. **No** prueba cronología, independencia completa del cálculo upstream, ni validez inductiva del soporte Phi3 construido con TRAIN global.

Evidencia: [`AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_FINAL_RESULTADO.json`](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_FINAL_RESULTADO.json).

## 4. Etapas F1–F3 — auditoría del soporte y del solapamiento composicional

### F1: soporte Phi3 en cada fold histórico

En los folds aleatorios, parte del soporte de 8.399 triples procede de composiciones presentes en HOLD pero ausentes en FIT. Es un diagnóstico de representación (no un entrenamiento alternativo) y **no implica automáticamente fuga de etiquetas**.

### F2: composiciones repetidas

Se identificaron **6.151** composiciones únicas, **740** grupos repetidos que contienen **2.072** filas y **54** grupos con etiquetas FM/AFM discordantes (190 filas). En el OOF histórico, **1.872/7.483 (25,02 %) HOLD** tenían una composición ya presente en FIT.

| Segmento OOF histórico | Filas | Accuracy | ROC-AUC |
|---|---:|---:|---:|
| Composición vista en FIT | 1.872 | 0,830128 | 0,912796 |
| Composición no vista | 5.611 | 0,787738 | 0,876148 |

Son comparaciones observacionales: las clases y familias químicas pueden diferir entre segmentos. La coincidencia composicional no prueba identidad estructural ni cuantifica un sesgo causal.

### F3: renormalización contrafactual

El control analítico F3-B identificó **1.486** HOLD con masa fuera del soporte FIT correspondiente al fold histórico. Bajo la hipótesis de conservar el score centrado y renormalizarlo por la masa retenida, no cambió ninguna decisión, y el AUC calculado pasó de `0,885720` a `0,886057`. **No constituye un ajuste grouped-CV ni modifica el modelo original**.

Evidencias: [F1](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_PHI3_ETAPA_F1_SOPORTE_POR_FOLD_RESULTADO.json), [F2](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_PHI3_ETAPA_F2_SOLAPAMIENTO_COMPOSICIONAL_Y_METRICAS_RESULTADO.json), [F3-A](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_HELSTROM_ETAPA_F3A_FORMULA_Y_SOPORTE_RESULTADO.json) y [F3-B](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_HELSTROM_ETAPA_F3B_CONTRAFACTUAL_RENORMALIZACION_RESULTADO.json).

## 5. Etapas F4-A a F4-C — validación agrupada con soporte FIT-only

F4-A generó cinco folds agrupados que cubren TRAIN exactamente una vez como HOLD. La intersección de composiciones entre FIT y HOLD es **cero** según las 84 fracciones normalizadas redondeadas a 12 decimales; esto no prohíbe similitud estructural o familiar entre composiciones distintas.

En F4-B se reconstruyó, en cada fold, la máscara de columnas Phi3 no nulas usando **solo las filas FIT**: tamaños `7799`, `7774`, `7813`, `7710` y `7698`. Se ajustaron **cinco operadores Helstrom nuevos** sin pesos; las amplitudes HOLD se restringieron a esas columnas y **no se renormalizaron en el protocolo principal**. El experimento preserva los 160 autovectores por fold en artefactos binarios locales.

| Fold | HOLD | Accuracy | Balanced accuracy | ROC-AUC |
|---|---:|---:|---:|---:|
| 1 | 1497 | 0.787575 | 0.782019 | 0.867717 |
| 2 | 1496 | 0.815508 | 0.812463 | 0.889987 |
| 3 | 1498 | 0.775701 | 0.771987 | 0.861007 |
| 4 | 1496 | 0.791444 | 0.783293 | 0.878095 |
| 5 | 1496 | 0.794118 | 0.791172 | 0.876294 |


**OOF consolidado:** **7.483** scores agrupados sin duplicados ni faltantes; `accuracy = 0.792863824669250`, `balanced_accuracy = 0.788187657713606` y `ROC-AUC = 0.874603681797204`. El AUC se obtuvo de las **7.483 puntuaciones combinadas**, no como media aritmética de cinco AUC.

| Métrica | E3 histórico aleatorio | F4-C agrupado FIT-only | Diferencia F4-C − E3 |
|---|---:|---:|---:|
| Accuracy | 0.798343 | 0.792864 | -0.005479 |
| Balanced accuracy | 0.794358 | 0.788188 | -0.006170 |
| ROC-AUC | 0.885720 | 0.874604 | -0.011117 |

La matriz de confusión agrupada (filas reales AFM/FM; columnas predichas AFM/FM) es `[[2386, 758], [792, 3547]]`, con **5.933** aciertos. En ambos protocolos difieren **271 decisiones**. El conjunto HOLD tiene **1.718** muestras con masa fuera del soporte FIT. Renormalizar HOLD solo como sensibilidad dio un AUC combinado `0,8750627115920637` y mantuvo las mismas decisiones.

**Límite central:** la diferencia de `−0,011117` en AUC es descriptiva; **no** aísla el efecto causal de duplicados composicionales, dado que se modifican los splits, los FIT concretos y el soporte. Tampoco representa un test externo confirmado.

Evidencias: [F4-A](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_F4A_PARTICIONES_AGRUPADAS_RESULTADO.json) y [F4-C](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_F4C_CONSOLIDACION_AGRUPADA.json).

## 6. Etapa F4-D — residuos espectrales exhaustivos de los cinco operadores

Para cada fold y modo archivado se evaluó, sin repetir `eigsh`:

$$
\Delta_f v_k \simeq \lambda_k v_k,\qquad
r_k = \|\Delta_f v_k-\lambda_k v_k\|_2,\qquad
r_{\mathrm{rel},k}=\frac{r_k}{\max(\|\Delta_f v_k\|_2,\,|\lambda_k|\,\|v_k\|_2,\,10^{-14})}.
$$

Con `eta=0,5`, clases FM/AFM y `weights=None`, la acción matricial reconstruida es:

$$
\Delta_f V = \frac{0.5}{N_{\rm FM}}X_{\rm FM}^T(\overline{X_{\rm FM}}V)
            -\frac{0.5}{N_{\rm AFM}}X_{\rm AFM}^T(\overline{X_{\rm AFM}}V).
$$

| Fold | Modos | Residuo relativo máximo | Modos sobre `1e-4` |
|---|---:|---:|---:|
| 1 | 160 | `3.262456543e-08` | 0 |
| 2 | 160 | `2.324890109e-06` | 0 |
| 3 | 160 | `1.545677365e-06` | 0 |
| 4 | 160 | `6.957182383e-07` | 0 |
| 5 | 160 | `1.250232594e-06` | 0 |


**Total: 800/800** modos auditados, **0** sobre el umbral diagnóstico `1e-4`; mayor residuo relativo `2.3248901091e-06` y absoluto `1.89789156503e-09`. Los resultados son consistentes con las cinco bases de 160 modos guardadas.

La norma, los residuos y la ortogonalidad respaldan consistencia de pares propios, **no** demuestran que los pares almacenados sean los 96/64 *extremos globales* de cada espectro, ni independencia de datos upstream o calidad prospectiva.

Evidencia: [auditoría F4-D de 800 modos](../../reports/H2B2A7_OOF_BWS_F4/AUDITORIA_F4D_RESIDUOS_800_MODOS_RESULTADO.json).

## 7. Dictamen, límites y trabajos abiertos

| Afirmación | Estado admisible | Reserva |
|---|---|---|
| E3 reproduce el OOF histórico numéricamente | **RESPALDADA**, a tolerancia `1e-6` | No certifica fecha ni todo el pipeline previo |
| F2 demuestra duplicación de composiciones entre FIT/HOLD históricos | **RESPALDADA**, bajo redondeo a 12 decimales | No equivale a identidad estructural |
| F4-C elimina coincidencias composicionales FIT/HOLD | **RESPALDADA**, en el criterio definido | No separa familias químicas ni prueba validación externa |
| F4-C obtiene AUC OOF agrupado de 0,874604 | **RESPALDADA** para TRAIN, bajo protocolo nuevo | No inferencia causal sobre fuga ni resultado prospectivo |
| F4-D verifica residuos de 800 modos | **RESPALDADA**, bajo tolerancia `1e-4` | No certifica extremalidad espectral global |
| Dificultad Smooth-L2-K10 originada de OOF independiente y con cronología probada | **NO CERTIFICADA** | Requiere rastrear creador, índices y fuente de `difficulty` |
| Ventaja cuántica, QPU y validez externa confirmatoria | **NO EVALUADAS** por E3–F4-D | Exigen protocolos distintos |

**Trabajo posterior recomendado:** (1) incorporar en la matriz de evidencia del proyecto nuevas entradas diferenciando E3/F2/F4-C/F4-D; (2) auditar por separado la creación histórica de las dificultades Smooth-L2-K10; (3) diseñar, antes de usar VAL/TEST, un protocolo con todas las decisiones y transformaciones supervisadas fijadas dentro de FIT; (4) añadir incertidumbre estadística agrupada de la diferencia E3 vs. F4-C sin atribución causal automática.

## 8. Reproducción y política de publicación

- Reportes de este corte: [`reports/H2B2A7_OOF_BWS_F4/`](../../reports/H2B2A7_OOF_BWS_F4/README.md). Scripts: [`scripts/auditoria/`](../../scripts/auditoria/).
- El manifiesto `MANIFIESTO_SHA256.csv` proporciona SHA-256 de cada reporte y script publicable. Los originales de TRAIN y los artefactos grandes permanecen en el expediente local y solo se identifican mediante huellas.
- Los informes de F4-B por fold, CSV individuales, modelos NPZ y CSV fila a fila consolidado **no se incluyen en este paquete público**. F4-C conserva en su JSON los hashes de los artefactos de referencia.
- La reproducibilidad completa de los cálculos depende de archivos históricos identificados por SHA que **no son redistribuidos** por GitHub. Ningún script de este paquete crea archivos históricos faltantes automáticamente.
