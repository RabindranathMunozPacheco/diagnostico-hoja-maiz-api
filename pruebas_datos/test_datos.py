"""Pruebas automatizadas de los datos: el CI las corre antes de evaluar o desplegar un modelo.

Revisan lo que, si se rompe, invalida cualquier métrica sin que el código truene:
    1. Esquema de la tabla de fotos (pandera): columnas, tipos, ids y sha256 únicos, clases válidas y que la clase
       corresponda a la etiqueta original del dataset.
    2. Particiones: las 221 fotos de prueba y las 40 del golden set existen, no comparten grupo de fotos parecidas
       con el entrenamiento (sin fuga) y conservan la proporción de clases.
    3. Integridad: cada foto descargada del origen, en la revisión fija, coincide con su sha256 y es RGB de 224x224.
    4. Distribución: brillo, contraste, nitidez y verdor de las fotos de entrenamiento siguen siendo los de la línea
       base de la versión 1 (PSI menor a 0.1 en las cuatro).

Uso:
    python scripts/descargar_datos.py          # una vez (en el CI se guarda en caché)
    python -m pytest pruebas_datos -v
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest
from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))
import datos  # noqa: E402
from app.calidad import VARIABLES, calidad, proporciones_por_bin  # noqa: E402
from descargar_datos import carpeta_fotos  # noqa: E402

ETIQUETA_A_CLASE = {"GreyLeafSpot": "Mancha gris", "CommonRust": "Roya común",
                    "NoFoliarSymptoms": "Sana", "CornLeafBlight": "Tizón"}
MIN_POR_CLASE = 100           # menos fotos que esto en una clase y las métricas por clase ya no dicen mucho
TOLERANCIA_PROPORCION = 0.05  # la prueba puede alejarse a lo más 5 puntos de la proporción de cada clase
PSI_MAXIMO = 0.1              # por debajo de 0.1 se considera "sin cambio" (0.1-0.2 vigilar, > 0.2 drift)

ESQUEMA = pa.DataFrameSchema(
    {
        "id": pa.Column(str, pa.Check.str_matches(r"^m\d{4}$"), unique=True),
        "ruta": pa.Column(str, pa.Check.str_matches(r"^train/[A-Za-z]+/.+\.jpg$"), unique=True),
        "archivo": pa.Column(str),
        "sha256": pa.Column(str, pa.Check.str_matches(r"^[0-9a-f]{64}$"), unique=True),
        "etiqueta_original": pa.Column(str, pa.Check.isin(list(ETIQUETA_A_CLASE))),
        "clase": pa.Column(str, pa.Check.isin(datos.CLASES)),
        "sesion": pa.Column(str),
        "grupo": pa.Column(int, pa.Check.ge(0)),
        "modo_original": pa.Column(str, pa.Check.eq("RGB")),
        "tamano_original": pa.Column(str, pa.Check.eq("(224, 224)")),
    },
    checks=[pa.Check(lambda df: df["etiqueta_original"].map(ETIQUETA_A_CLASE) == df["clase"],
                     error="la clase no corresponde a la etiqueta original del dataset")],
    strict=True,              # una columna nueva o renombrada también es un cambio que hay que revisar
)


@pytest.fixture(scope="module")
def tabla():
    return datos.tabla()


@pytest.fixture(scope="module")
def prueba_json():
    return json.loads((RAIZ / "pruebas" / "prueba_act5.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def golden_json():
    return json.loads((RAIZ / "monitoreo" / "golden_set.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fotos():
    """Carpeta con las fotos ya descargadas por scripts/descargar_datos.py (no descarga nada aquí)."""
    try:
        return carpeta_fotos(descargar=False)
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"Faltan las fotos en la caché; corre antes scripts/descargar_datos.py ({e})")


# 1. Esquema ---------------------------------------------------------------------------------------------------

def test_esquema_de_la_tabla():
    crudo = pd.read_csv(datos.TABLA, encoding="utf-8", dtype={"sesion": str})
    ESQUEMA.validate(crudo, lazy=True)          # lazy: junta todos los errores en vez de parar en el primero


def test_cada_clase_tiene_suficientes_fotos(tabla):
    conteo = tabla["clase"].value_counts()
    assert set(conteo.index) == set(datos.CLASES)
    assert conteo.min() >= MIN_POR_CLASE, conteo.to_dict()


# 2. Particiones -----------------------------------------------------------------------------------------------

def test_fotos_de_prueba_coinciden_con_la_tabla(tabla, prueba_json):
    assert prueba_json["revision"] == datos.REVISION
    t = tabla.set_index("id")
    assert len(prueba_json["fotos"]) == 221
    for f in prueba_json["fotos"]:
        fila = t.loc[f["id"]]
        assert (fila["ruta"], fila["sha256"], fila["clase"]) == (f["ruta"], f["sha256"], f["clase"]), f["id"]


def test_sin_fuga_entre_entrenamiento_y_prueba(tabla):
    grupos_prueba = set(tabla.loc[tabla["parte"] == "prueba", "grupo"])
    grupos_entrenamiento = set(tabla.loc[tabla["parte"] == "entrenamiento", "grupo"])
    compartidos = grupos_prueba & grupos_entrenamiento
    assert not compartidos, f"{len(compartidos)} grupos de fotos parecidas están en las dos partes"


def test_prueba_conserva_la_proporcion_de_clases(tabla):
    total = tabla["clase"].value_counts(normalize=True)
    prueba = tabla.loc[tabla["parte"] == "prueba", "clase"].value_counts(normalize=True)
    diferencia = (prueba - total).abs()
    assert diferencia.max() <= TOLERANCIA_PROPORCION, diferencia.round(3).to_dict()


def test_golden_set_sale_de_la_prueba_y_esta_balanceado(tabla, golden_json):
    assert golden_json["revision"] == datos.REVISION
    t = tabla.set_index("id")
    ids = [f["id"] for f in golden_json["fotos"]]
    assert len(ids) == len(set(ids)) == 40
    assert (t.loc[ids, "parte"] == "prueba").all(), "el golden set solo puede tener fotos que ningún modelo vio"
    assert t.loc[ids, "clase"].value_counts().to_dict() == {c: 10 for c in datos.CLASES}
    for f in golden_json["fotos"]:
        assert t.loc[f["id"], "sha256"] == f["sha256"], f["id"]


# 3. Integridad ------------------------------------------------------------------------------------------------

def test_fotos_coinciden_con_su_sha256_y_formato(tabla, fotos):
    malas, formato = [], []
    for _, fila in tabla.iterrows():
        archivo = fotos / fila["ruta"]
        if not archivo.exists() or hashlib.sha256(archivo.read_bytes()).hexdigest() != fila["sha256"]:
            malas.append(fila["id"])
            continue
        with Image.open(archivo) as im:
            if im.mode != "RGB" or im.size != (224, 224):
                formato.append(fila["id"])
    assert not malas, f"{len(malas)} fotos faltan o no coinciden con su sha256: {malas[:10]}"
    assert not formato, f"{len(formato)} fotos no son RGB de 224x224: {formato[:10]}"


# 4. Distribución ----------------------------------------------------------------------------------------------

def psi(esperadas, observadas, epsilon=1e-4):
    q = np.clip(np.asarray(esperadas, dtype=float), epsilon, None)
    p = np.clip(np.asarray(observadas, dtype=float), epsilon, None)
    return float(np.sum((p - q) * np.log(p / q)))


def test_distribucion_igual_a_la_linea_base(tabla, fotos):
    base = json.loads((RAIZ / "modelo" / "versiones" / "1" / "linea_base.json").read_text(encoding="utf-8"))
    entrenamiento = tabla[tabla["parte"] == "entrenamiento"]
    valores = {v: [] for v in VARIABLES}
    for ruta in entrenamiento["ruta"]:
        with Image.open(fotos / ruta) as im:
            c = calidad(im.convert("RGB"))
        for v in VARIABLES:
            valores[v].append(c[v])
    resultado = {v: psi(base["variables"][v]["proporciones"], proporciones_por_bin(valores[v], v)) for v in VARIABLES}
    print("PSI contra la línea base de la versión 1:", {v: round(x, 4) for v, x in resultado.items()})
    assert max(resultado.values()) < PSI_MAXIMO, resultado
