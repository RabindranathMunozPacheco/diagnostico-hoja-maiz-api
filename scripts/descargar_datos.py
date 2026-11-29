"""Descarga del origen las 1,078 fotos de datos/maiz_parcela.csv, en la revisión fija del dataset.

Las fotos no van al repositorio (el dataset no declara licencia); lo que sí va es la tabla con la ruta y el sha256 de
cada una, así que cualquiera puede bajar exactamente las mismas fotos y comprobarlas. Quedan en la caché de Hugging
Face, que el pipeline de CI guarda entre ejecuciones. Las pruebas de datos (pruebas_datos/) comprueban el sha256.

Uso:
    python scripts/descargar_datos.py
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from huggingface_hub import hf_hub_download

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datos  # noqa: E402


def carpeta_fotos(descargar=True, hilos=16):
    """Carpeta local con las fotos (estructura del dataset). Sin descargar, solo usa lo que ya está en caché.

    Se baja foto por foto en paralelo: snapshot_download con 1,078 patrones compara cada patrón contra los 7,013
    archivos del dataset una y otra vez y tardaba unos 10 minutos aunque todo estuviera en caché.
    """
    rutas = sorted(datos.tabla()["ruta"])

    def bajar(ruta):
        return hf_hub_download(datos.REPO, ruta, repo_type=datos.TIPO, revision=datos.REVISION,
                               local_files_only=not descargar)

    with ThreadPoolExecutor(hilos) as grupo:
        archivos = list(grupo.map(bajar, rutas))
    primera = Path(archivos[0])
    return primera.parents[len(Path(rutas[0]).parts) - 1]     # raíz de la revisión: quita "train/Clase/foto.jpg"


if __name__ == "__main__":
    carpeta = carpeta_fotos()
    n = sum(1 for _ in carpeta.rglob("*.jpg"))
    print(f"Fotos en {carpeta}: {n} (revisión {datos.REVISION[:8]})")
