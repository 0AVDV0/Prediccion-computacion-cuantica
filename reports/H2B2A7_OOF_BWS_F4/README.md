# H2B2A7 — Evidencias E3–F4-D (corte posterior a `02d9618`)

Este directorio publica **informes agregados**. Las fuentes históricas (`df_final.pkl`, Phi3 NPY, cachés y notebook), scores individuales OOF (CSV) y matrices/modos espectrales NPZ **no se redistribuyen**.

- E3: reproducción OOF histórica de cinco folds a tolerancia `1e-6`.
- F1/F2/F3: soporte Phi3, composiciones repetidas y contrafactual de normalización.
- F4-A/F4-C: particiones agrupadas y resultados OOF FIT-only combinados.
- F4-D: residuos de los 800 modos correspondientes a los cinco ajustes F4-B.
- `MANIFIESTO_SHA256.csv`: identidad de cada archivo de reportes y scripts incluido en este corte; comprobar antes de publicación.

Documento principal: [`10_OOF_BWS_REPRODUCCION_Y_VALIDACION_AGRUPADA_20261129.md`](../../docs/investigacion/10_OOF_BWS_REPRODUCCION_Y_VALIDACION_AGRUPADA_20261129.md).

**Nota sobre reproducibilidad:** scripts de solo lectura y reproducción requieren fuentes locales históricas fijadas por SHA y no incluidas aquí. Un script que reproduce un modelo OOF histórico realiza ajustes numéricos cuando se ejecuta; los scripts F4-C/F4-D solo consolidan/verifican modelos previamente ajustados. La publicación de estos scripts no implica que ya hayan sido ejecutados por terceros.

**Límite científico:** el operador BWS ponderado Helstrom512 (320+192 modos) documentado en el corte 09 **no** es el conjunto de cinco operadores no ponderados F4-B (5×160 modos).
