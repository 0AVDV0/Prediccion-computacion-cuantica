# H2B2A7 — Auditoría F5 de procedencia OOF, dificultades Smooth-L2-K10 y origen de Phi3

> **Corte científico:** 3 de diciembre de 2026. **Estado:** dictamen retrospectivo respaldado por F5-A, F5-B, F5-C y F5-D; preparado para revisión y publicación, **no equivale por sí mismo a un commit de GitHub**.  
> **Rama prevista:** `feature/h2b2a7-documentacion-cientifica`. **Documento previo:** [10 — OOF E3–F4-D](10_OOF_BWS_REPRODUCCION_Y_VALIDACION_AGRUPADA_20261129.md).  
> **Restricciones:** no se ejecutaron celdas del notebook histórico, no se reentrenó en F5, no se abrieron las particiones VAL/TEST ni se alteraron fuentes. F5-B leyó vectores `.npy` TRAIN fijados por SHA-256; F5-D leyó estáticamente el notebook y el resumen agregado F1.

## 1. Pregunta científica y objeto de prueba

Determinar qué relación real existe entre `FINE_ERROR_train_difficulty.npy`, `EXT_WEIGHT_train_difficulty.npy`, las predicciones OOF reproducidas en E3, los pesos Smooth-L2-K10 y el soporte de la representación composicional Phi3. Separar estrictamente:

1. **Identidad de artefactos y vectores** (SHA-256 y comparación por fila).
2. **Ajuste OOF supervisado** (qué índices FIT/HOLD entran en cada ajuste).
3. **Inductividad del pipeline completo** (qué información de HOLD contribuye a construir características antes del ajuste).
4. **Origen temporal/histórico** (qué ejecución concreta creó los bytes archivados).

La respuesta es distinta para cada cuestión; una coincidencia numérica no prueba cronología ni ausencia global de dependencias de HOLD.

## 2. Identidad de fuentes

| Fuente | Huella SHA-256 |
|---|---|
| `ModelosDataset2.ipynb`, 430 celdas | `da4c720fa3af1ce13d88184a703aa214cc7d243961e56e12617af9631532a9fd` |
| Celda **166** (base cero), reconstrucción Phi3 | `a8f92ce134d5a05c1eef5bdfe20d8dabb9976fdca3d789f28124ed7519bd14ef` |
| Celda **167** (base cero), OOF Helstrom | `496fcbaf2ce141d5d446afc7923d4416a378889263ff2c7647c43af3d14a41ef` |
| Celda **168** (base cero), FINE | `caad1e89566de1b0f09b01d05fae83f5a64ec95282340406b1dc09791e6aafca` |
| Celda **169** (base cero), EXT | `8508fc84e8aad5f3ea4ecea7ebab58ebe9d453c29cffe8b638f62f5fbe7592fd` |
| `FINE_ERROR_train_difficulty.npy` | `44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564` |
| `EXT_WEIGHT_train_difficulty.npy` | `44eb2a22e83d0d42ca64978ee9d9ec601973dca499f98b824fbf0590db157564` |
| `EXT_WEIGHT_train_weights.npy` | `d4b79177d23db03270dd480a5d94bd41a52c2fcf2d24c1a87a16388f7179b4c6` |
| `AUDITORIA_OOF_ETAPA_E3_CONSOLIDACION_FINAL_RESULTADO.csv` | `9ea5cde08f1493612265ad9a1ad6a02e40d41e58ad5437e901a83635ff933b88` |
| Informe agregado F1 | `1748c27f503c884893c77844ffb29e2b4ea18d9958238b87d2df590311ccf4b9` |

Las rutas absolutas del expediente personal se omiten intencionalmente de la versión publicable. Los JSON originales F5-A–D conservados localmente contienen los fragmentos fuente auténticos y sus hashes. Sus SHA-256 figuran en `F5_RESUMEN_PUBLICO_AGREGADO_20261203.json`.

## 3. F5-A — identificación estática de productores y consumidores

En el notebook se localizaron **11 celdas candidatas**. La cadena más directamente pertinente es:

- **Celda 167**: define `oof_difficulty_BWS` y genera puntuaciones OOF con ajuste Helstrom no ponderado.
- **Celda 168**: llama a `oof_difficulty_BWS(X3_train_BWS, y_train_BWS, folds=5, r_plus=96, r_minus=64, seed=42+1300000)` y guarda `difficulty_full_FINE` en `FINE_ERROR_train_difficulty.npy`.
- **Celda 169**: puede reutilizar `difficulty_full_FINE` o recalcular `difficulty_full_EXT` con otra semilla, y guarda `EXT_WEIGHT_train_difficulty.npy`.
- **Celda 219**: busca la dificultad EXT, si falta busca FINE, y dispone de una ruta alternativa para reconstruirla; cuando existen pesos finales guardados puede cargarlos directamente.

Este mapa documental demuestra rutas programadas, no cuál fue efectivamente seguida en la sesión histórica.

## 4. F5-B — cotejo numérico completo, fila por fila

Se analizaron **7.483 posiciones TRAIN** (sin ausencias ni índices OOF duplicados).

| Comparación | Error máximo | Observación |
|---|---:|---|
| FINE frente a EXT | `0.0` | 7.483/7.483 idénticas en `float64` |
| FINE frente al score histórico E3 | `0.0` | 7.483/7.483 idénticas |
| FINE frente a la reproducción independiente E3 | `1.1920928955078125e-07` | 7.483/7.483 en tolerancia `1e-6`; 5.950 exactamente iguales |

El error medio FINE vs. E3 reproducido fue `9.618148946449844e-09`, RMS `2.2902043570680123e-08`. Por tanto, el **vector histórico de puntuaciones OOF E3 coincide exactamente con las dificultades archivadas**; su reproducción independiente tiene error de redondeo compatible. El hash del vector convertido a `float32`, orden TRAIN, coincide para FINE, EXT y E3 histórico: `d0158941b977d89f74dbb07b34827af16408b9e1ad64857f0625f3c18debb8ec`.

**Matiz esencial:** el campo denominado `difficulty` almacena una puntuación de pertenencia a FM, no un error por muestra directamente. El margen firmado depende de la etiqueta verdadera.

## 5. Transformación a pesos Smooth-L2-K10

Para `y_n ∈ {0,1}` (convención AFM=0, FM=1), puntuación OOF `d_n` y pendiente 10:

$$m_n=(2y_n-1)(d_n-0.5),\qquad w_n=1+2\sigma(-10m_n).$$

Cuando la predicción es coherente con la clase y el margen es grande, el peso se acerca a 1; cuando es errónea o incierta, aumenta hacia 3. La auditoría anterior de 512 modos había reproducido los **7.483 pesos** con error máximo `4.440892098500626e-16`. **F5 agrega el enlace concreto entre el vector de dificultad guardado y los scores OOF históricos**, no una nueva verificación espectral del operador BWS512 ponderado.

**Separación física:** los 512 modos ponderados del ajuste TRAIN completo (`r+=320`, `r-=192`) **no** son los 800 modos (`5×(96+64)`) del análisis agrupado FIT-only F4-D.

## 6. F5-C — aislamiento supervisado local y guardas de reutilización

**Celda 167, líneas 1201–1298:**

```python
model = fit_helstrom_BWS(X[idx_fit], y[idx_fit], r_plus=r_plus,
                         r_minus=r_minus, weights=None,
                         seed=seed + 1000 * fold)
score_oof[idx_hold] = score_helstrom_BWS(X[idx_hold], model)
```

Con `StratifiedKFold(n_splits=5, shuffle=True, random_state=1300042)` el código implementa partición del ajuste supervisado por FIT y puntuación en HOLD. E3 corroboró la reproducción numérica del protocolo.

**Riesgo histórico de reutilización:** `CAN_REUSE_FULL_FINE_EXT` en la celda 169, líneas 2851–2865, comprueba únicamente que existe `difficulty_full_FINE` en `globals()` y que su longitud coincide con `len(y_train_BWS)`. No comprueba SHA-256, etiquetas, orden de filas, semilla ni hiperparámetros. La guarda de caché `CAN_REUSE_FINE_DIFFICULTY_EXT` comprueba existencia, tipo diccionario y claves de folds; **tampoco valida explícitamente semillas, parámetros o índices**. Un indicador automático F5-C `verifica_configuracion: true` debe leerse como **falso para identidad completa de configuración**, no como certificación de compatibilidad.

La coincidencia exacta F5-B verifica los archivos archivados, pero no vuelve robusta esa condición de reutilización ante ejecuciones diferentes.

## 7. F5-D — origen del soporte de Phi3 y dependencia transductiva

La **celda 166** contiene la secuencia:

```python
support3_PHI3 = discover_symmetric_support_PHI3(
    X_train_comp_PHI3, degree=3
)
support3_index_PHI3 = {combo: j for j, combo in enumerate(support3_PHI3)}
Phi3_train_rebuilt_PHI3, coverage_train_PHI3 = build_phi3_memmap_PHI3(
    X_train_comp_PHI3, TRAIN_FILE_PHI3, support3_index_PHI3
)
Phi3_train = Phi3_train_rebuilt_PHI3
```

Posiciones exactas de la celda 166 (base cero): construcción `support3_PHI3` **1252–1257**, índice `1361–1369`, construcción de Phi3 **1638–1645**, asignación `Phi3_train` **1829**. La **celda 167, líneas 410–415**, convierte después `Phi3_train` a `X3_train_BWS` dispersa, usada por los folds OOF.

El soporte del archivo histórico tiene **8.399 coordenadas**, identificadas a partir del TRAIN completo, **antes** de repartir muestras en FIT/HOLD para las puntuaciones E3. Es una dependencia *transductiva de características* respecto a HOLD en el OOF interno. El código de construcción mostrado utiliza fracciones composicionales, sin demostrar que en esa función se usen etiquetas HOLD.

El informe previo F1, leído por F5-D sin repetir cómputos, cuantifica la distancia entre el soporte global de TRAIN y el soporte que se obtendría solo de FIT:

| Fold OOF histórico | FIT | HOLD | Triples del soporte FIT | Triples globales ausentes de FIT | HOLD con triple no visto en FIT |
|---|---:|---:|---:|---:|---:|
| 1 | 5986 | 1497 | 7779 | 620 | 292 |
| 2 | 5986 | 1497 | 7831 | 568 | 291 |
| 3 | 5986 | 1497 | 7876 | 523 | 282 |
| 4 | 5987 | 1496 | 7749 | 650 | 304 |
| 5 | 5987 | 1496 | 7716 | 683 | 317 |

**Total afectado: 1.486/7.483 = 19,8583 %**. Es un diagnóstico estructural reproducido a partir del informe F1 existente, no 1.486 etiquetas filtradas, ni 1.486 decisiones incorrectas, ni un cálculo causal de sesgo.

La celda 166 también contiene un constructor separado de `Phi3_val` usando el índice de soporte construido sobre TRAIN. Ello **no convierte por sí solo** la auditoría F5-D en una evaluación VAL: F5-D no leyó ni evaluó datos VAL. Tampoco autentica todo el proceso previo de recuperación y selección de matrices composicionales desde `globals()`.

### Precisión algebraica sobre el soporte global

Para modos discriminantes no nulos construidos a partir de FIT, las columnas ausentes de FIT no contribuyen directamente a esos modos bajo las hipótesis matemáticas indicadas en F3-B. Si HOLD conserva su vector sin renormalización adicional, introducir coordenadas adicionales de soporte global no implica por sí solo un cambio en las proyecciones sobre esos modos. Si, en cambio, se descartan coordenadas no vistas y luego se renormaliza HOLD, pueden cambiar las puntuaciones. La sensibilidad analítica anterior F3-B encontró 1.486 scores modificados y **ninguna decisión cambiada** en ese contrafactual; AUC de `0.8857203102578132` a `0.8860567757254606`, pero **no** fue una validación grouped FIT-only ni una demostración de neutralidad de todo el pipeline.

Por tanto, **la etiqueta «transductivo» describe la dependencia en la construcción de características**; no es sinónimo automático de fuga supervisada, inflación de métricas o invalidación de las identidades espectrales.

## 8. Alcance estadístico adicional y comparación con F4

F2 había hallado **1.872/7.483 (25,0167 %) muestras HOLD** cuya composición redondeada a 12 decimales también aparecía en el FIT del fold histórico; la coincidencia composicional no prueba identidad de estructura cristalina. La puntuación E3 (AUC `0.8857203102578132`) y F4-C agrupado FIT-only (AUC `0.8746036817972036`) difieren aproximadamente `−0.011117`.

**Prohibido atribuir toda la diferencia a una fuga causal:** cambian simultáneamente la agrupación, los subconjuntos FIT, los soportes y los operadores ajustados. Además, **F4-C es OOF no ponderado**, no un entrenamiento agrupado íntegro del clasificador final de 512 modos ponderados con selección posterior Givens.

No se ha hecho evaluación VAL/TEST ni prueba de generalización química externa en F5.

## 9. Dictamen consolidado F5-A–F5-D

| Afirmación | Dictamen admisible |
|---|---|
| Archivo FINE = archivo EXT = scores E3 históricos sobre 7.483 muestras | **RESPALDADO EXACTAMENTE** por F5-B |
| E3 reproducido coincide con ambas dificultades a `1e-6` | **RESPALDADO NUMÉRICAMENTE** |
| La función OOF ajusta el operador con FIT y puntúa HOLD | **RESPALDADO EN FUENTE** y consistente con reproducción E3 |
| Los pesos Smooth-L2-K10 se calculan desde estos scores OOF y etiquetas TRAIN | **RESPALDADO NUMÉRICAMENTE** junto a la auditoría de 512 modos publicada previamente |
| Soporte Phi3 definido previamente con TRAIN global | **RESPALDADO EN FUENTE**, confirmado estructuralmente por F1 |
| Todo el pipeline OOF original es estrictamente inductivo por fold | **NO RESPALDADO**; soporte previo definido con TRAIN global |
| Existe fuga directa de etiquetas HOLD por la función de soporte | **NO DEMOSTRADA** |
| La dependencia transductiva causa una inflación determinada de la AUC | **NO DEMOSTRADA** |
| EXT realmente reutilizó FINE en la ejecución histórica particular | **NO CERTIFICADO**; la igualdad exacta es compatible, no autentica la rama ejecutada |
| Fecha y cronología auténtica de generación de los `.npy` | **NO CERTIFICADA** |
| Ausencia total de supervisión upstream, selección retrospectiva y generalización externa | **NO CERTIFICADA** |

**Conclusión defendible en tesis:** «Las 7.483 dificultades de Smooth-L2-K10 son idénticas a las puntuaciones OOF históricas del clasificador Helstrom no ponderado, reproducidas independientemente con error máximo 1,192×10⁻⁷. El ajuste del operador por fold utiliza únicamente FIT; sin embargo, el soporte Phi3 se determinó sobre TRAIN completo antes de la partición OOF, y la reutilización de cachés no verifica todas las invariantes. Por ello se acredita el origen numérico OOF de los pesos, pero no un procedimiento histórico completamente inductivo ni una validación externa».

## 10. Publicación, dependencias abiertas y siguientes pruebas

El corte se debe publicar como **complemento** de los documentos 08–10, no sustituyéndolos ni reescribiendo conclusiones históricas. Se recomiendan nuevas filas `E40–E44` en la matriz: (a) igualdad FINE–EXT–E3; (b) función FIT/HOLD OOF; (c) guardas de reutilización insuficientes; (d) generación de soporte Phi3 a partir de TRAIN completo; (e) límites inferenciales y cronología no probada.

Antes de afirmar seguridad completa del pipeline, queda por auditar la recuperación de las fracciones composicionales fuente y la identidad fila a fila de etiquetas/orden bajo las ramas históricas. Para inferir diferencias de AUC, definir bootstrap pareado por grupos composicionales; después, si se requiere confirmación, predefinir el protocolo externo sin consultar su resultado para seleccionar configuración.

**Política:** preservar el notebook original, archivos `.npy`, CSV OOF individual y reportes F5 crudos **solo localmente**. Publicar únicamente este documento, el resumen agregado (sin rutas personales), los scripts de auditoría revisados y el manifiesto SHA-256. No subir en GitHub los informes originales F5-A–D sin sanear rutas personales y fragmentos innecesarios. El paquete generado no realiza `git add`, `commit`, `push` ni modificaciones remotas.
