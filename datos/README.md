# datos

`maiz_parcela.csv` es la tabla de las 1,078 fotos de parcela que se usan desde la Actividad 5: id, ruta dentro del
dataset, sha256, etiqueta original, clase, sesión de captura y grupo de fotos parecidas. Es una copia de
`actividad5/Actividad5/datos/datos_limp/maiz_parcela.csv`, ahora dentro del repositorio para que el pipeline de CI no
dependa de carpetas de mi computadora.

Solo son metadatos: las fotos no se suben porque el dataset (`muAtarist/maize_foliar_diseases`) no declara licencia.
`scripts/descargar_datos.py` las baja del origen en la revisión fija `448bec6c` y las pruebas de `pruebas_datos/`
comprueban el sha256 de cada una, así que cualquiera puede reconstruir exactamente los mismos datos.
