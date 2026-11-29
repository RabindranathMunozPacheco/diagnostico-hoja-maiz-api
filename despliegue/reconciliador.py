"""Reconciliador GitOps (modelo pull): hace que la API del laboratorio corra lo que dice la rama main en GitHub.

Cada ciclo:
    1. Lee el commit de main con `git ls-remote` (no usa la API de GitHub, que limita a 60 consultas por hora).
    2. Compara con el commit de la imagen que está corriendo (etiqueta org.opencontainers.image.revision).
    3. Si son distintos, baja la imagen sha-<commit> de GHCR. Esa imagen solo existe si el CI pasó completo (pruebas
       de código, de datos y compuerta del modelo); si todavía no está, espera. Lo que no pasa el pipeline nunca llega.
    4. La despliega con docker compose y la verifica: salud, versión del modelo igual al champion del registro de ese
       commit, y un diagnóstico de prueba con una foto del golden set.
    5. Si la verificación falla, regresa a la imagen anterior (rollback local) y no vuelve a intentar ese commit.
Si alguien cambia el contenedor a mano, el siguiente ciclo lo regresa a lo que dice Git (reconciliación continua).

¿Por qué pull y no que GitHub Actions despliegue? El runner de GitHub no alcanza mi laboratorio (no tiene IP
pública) y, aunque la tuviera, habría que darle a GitHub credenciales de producción. Así el laboratorio solo
necesita leer de GitHub, que es público.

Cada evento queda en despliegue/bitacora/despliegues.jsonl.

Uso:
    python despliegue/reconciliador.py                 # ciclo continuo cada 30 s
    python despliegue/reconciliador.py --una-vez       # un solo ciclo (para pruebas)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
REPO = os.environ.get("REPO_GITOPS", "RabindranathMunozPacheco/diagnostico-hoja-maiz-api")
RAMA = os.environ.get("RAMA_GITOPS", "main")
IMAGEN = os.environ.get("IMAGEN_GITOPS", "ghcr.io/rabindranathmunozpacheco/diagnostico-hoja-maiz-api")
CONTENEDOR = "diagnostico-hoja-maiz"
API = os.environ.get("URL_API", "http://localhost:8000")
COMPOSE = ["compose", "-p", "monitoreo-maiz", "-f", str(RAIZ / "monitoreo" / "docker-compose.yml"),
           "-f", str(RAIZ / "despliegue" / "docker-compose.gitops.yml")]
BITACORA = RAIZ / "despliegue" / "bitacora" / "despliegues.jsonl"
DOCKER = shutil.which("docker") or r"C:\Users\rabin\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe"


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def anotar(evento, **datos):
    registro = {"fecha": ahora(), "evento": evento, **datos}
    BITACORA.parent.mkdir(parents=True, exist_ok=True)
    with BITACORA.open("a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    print(f"[{registro['fecha']}] {evento}: " + ", ".join(f"{k}={v}" for k, v in datos.items()), flush=True)


def docker(*args, env=None, check=True):
    r = subprocess.run([DOCKER, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, **(env or {})})
    if check and r.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:3])}…: {r.stderr.strip()[-300:]}")
    return r


def commit_deseado():
    r = subprocess.run(["git", "ls-remote", f"https://github.com/{REPO}.git", f"refs/heads/{RAMA}"],
                       capture_output=True, text=True, timeout=30)
    return r.stdout.split()[0] if r.returncode == 0 and r.stdout else None


def commit_actual():
    r = docker("inspect", "-f", '{{ index .Config.Labels "org.opencontainers.image.revision" }}|{{ .Config.Image }}',
               CONTENEDOR, check=False)
    if r.returncode != 0:
        return None, None
    revision, imagen = r.stdout.strip().split("|", 1)
    return (revision or None), imagen


def champion_del_commit(sha):
    url = f"https://raw.githubusercontent.com/{REPO}/{sha}/modelo/registro.json"
    with urllib.request.urlopen(url, timeout=20) as r:
        return str(json.load(r)["alias"]["champion"])


def obtener(ruta, timeout=5):
    with urllib.request.urlopen(f"{API}{ruta}", timeout=timeout) as r:
        return json.load(r)


def diagnostico_de_prueba():
    """Manda una foto del golden set (si está en la caché local) o una imagen verde; solo revisa que responda 200."""
    golden = RAIZ / "monitoreo" / "datos_locales" / "golden"
    fotos = sorted(golden.rglob("*.png")) + sorted(golden.rglob("*.jpg")) if golden.exists() else []
    if fotos:
        contenido, nombre, tipo = fotos[0].read_bytes(), fotos[0].name, "image/png" if fotos[0].suffix == ".png" else "image/jpeg"
    else:
        import io
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (224, 224), (60, 130, 50)).save(b, "JPEG")
        contenido, nombre, tipo = b.getvalue(), "verde.jpg", "image/jpeg"
    limite = "----reconciliador"
    cuerpo = (f"--{limite}\r\nContent-Disposition: form-data; name=\"foto\"; filename=\"{nombre}\"\r\n"
              f"Content-Type: {tipo}\r\n\r\n").encode() + contenido + f"\r\n--{limite}--\r\n".encode()
    pedido = urllib.request.Request(f"{API}/api/diagnostico", data=cuerpo, method="POST",
                                    headers={"Content-Type": f"multipart/form-data; boundary={limite}",
                                             "User-Agent": "reconciliador-gitops"})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return r.status, json.load(r)


def verificar(sha, espera=120):
    """Salud + versión del modelo esperada + diagnóstico de prueba. Devuelve (ok, detalle)."""
    esperado = champion_del_commit(sha)
    limite = time.time() + espera
    ultimo = "sin respuesta"
    while time.time() < limite:
        try:
            obtener("/api/salud")
            modelo = obtener("/api/modelo")
            version = str(modelo.get("version_en_servicio"))
            if version != esperado:
                return False, f"sirve el modelo v{version} y el registro del commit dice v{esperado}"
            estado, respuesta = diagnostico_de_prueba()
            return estado == 200, f"modelo v{version}; diagnóstico de prueba {estado} ({respuesta.get('diagnostico')})"
        except Exception as e:  # noqa: BLE001  (todavía arrancando)
            ultimo = str(e)[:120]
            time.sleep(3)
    return False, f"no respondió en {espera} s ({ultimo})"


def desplegar(imagen):
    docker(*COMPOSE, "up", "-d", "--no-deps", "api", env={"IMAGEN_API": imagen})


def ciclo(fallidos):
    deseado = commit_deseado()
    if not deseado:
        anotar("sin-acceso-a-git", detalle="no se pudo leer la rama; se conserva lo que corre")
        return
    actual, imagen_actual = commit_actual()
    if actual == deseado:
        return "sincronizado"
    if deseado in fallidos:
        return "commit-fallido"
    imagen = f"{IMAGEN}:sha-{deseado[:7]}"
    if docker("pull", "-q", imagen, check=False).returncode != 0:
        anotar("esperando-imagen", commit=deseado[:7],
               detalle="el CI no ha terminado o no pasó; producción se queda en " + (actual or "nada")[:7])
        return
    inicio = time.time()
    anotar("desplegando", de=(actual or "-")[:7], a=deseado[:7], imagen=imagen)
    desplegar(imagen)
    ok, detalle = verificar(deseado)
    if ok:
        anotar("desplegado", commit=deseado[:7], segundos=round(time.time() - inicio, 1), detalle=detalle)
        return
    fallidos.add(deseado)
    anotar("verificacion-fallida", commit=deseado[:7], detalle=detalle)
    if imagen_actual and actual:
        desplegar(imagen_actual)
        ok_prev, detalle_prev = verificar(actual)
        anotar("rollback-local", a=actual[:7], ok=ok_prev, detalle=detalle_prev)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--una-vez", action="store_true")
    parser.add_argument("--intervalo", type=int, default=30)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    fallidos = set()
    anotar("inicio", repo=REPO, rama=RAMA, imagen=IMAGEN, intervalo=args.intervalo)
    estado_previo = None
    while True:
        try:
            estado = ciclo(fallidos)
            if estado and estado != estado_previo:
                actual, _ = commit_actual()
                anotar(estado, commit=(actual or "-")[:7])
            estado_previo = estado
        except Exception as e:  # noqa: BLE001
            anotar("error", detalle=str(e)[:300])
        if args.una_vez:
            break
        time.sleep(args.intervalo)


if __name__ == "__main__":
    main()
