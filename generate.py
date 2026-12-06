#!/usr/bin/env python3
"""Noticias Rock & Pop: genera piezas de audio listas para aire.

Cada pieza = presentación pregrabada + noticia (voz clonada sobre colchón) + cierre pregrabado.
Flujo: RSS -> Claude redacta -> ElevenLabs lee -> ffmpeg mezcla -> Google Drive.

Uso:
  python generate.py                 # corrida completa
  python generate.py --no-upload     # genera en out/ sin subir a Drive
  python generate.py --mix-only TEXTO.mp3 --out pieza.mp3   # solo mezcla (prueba)
"""
import argparse, datetime as dt, json, os, random, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).parent
ASSETS = ROOT / "assets"
OUT = ROOT / "out"
STATE = ROOT / "used.json"

# ---- Ajustes (se pueden cambiar por variables de entorno) -------------------
PIEZAS = int(os.getenv("RP_PIEZAS", "4"))            # piezas por corrida
MAX_CHARS = 500                                       # tope por noticia
HORAS_RECENCIA = int(os.getenv("RP_HORAS", "72"))
MODELO_CLAUDE = os.getenv("RP_MODELO", "claude-sonnet-5-5")
ELEVEN_MODEL = os.getenv("ELEVEN_MODEL", "eleven_multilingual_v2")
# Mezcla
BED_DB = float(os.getenv("RP_BED_DB", "-18"))         # colchón bajo la voz
BED_LEAD = 1.5                                        # seg. de colchón antes de la voz
BED_TAIL = 2.5                                        # seg. de colchón después (con fade)
LUFS = -16                                            # volumen final

EXCLUIR = re.compile(
    r"reggaet|trap\b|urban|bad bunny|rosal[ií]a|j balvin|karol g|daddy yankee|"
    r"hip.?hop|rapper|\brap\b", re.I)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd[:3]))}...: {r.stderr[-800:]}")
    return r


def duracion(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


# ---- 1. Noticias ------------------------------------------------------------
def leer_feeds():
    import feedparser
    limite = time.time() - HORAS_RECENCIA * 3600
    items = []
    for url in (ROOT / "feeds.txt").read_text().split():
        if url.startswith("#"):
            continue
        try:
            f = feedparser.parse(url)
        except Exception as e:  # un feed caído no frena la corrida
            log("feed falló", url, e)
            continue
        for e in f.entries:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if not t or time.mktime(t) < limite:
                continue
            titulo = e.get("title", "").strip()
            resumen = re.sub(r"<[^>]+>", " ", e.get("summary", ""))[:600]
            if EXCLUIR.search(titulo + " " + resumen):
                continue
            items.append({"titulo": titulo, "resumen": resumen.strip(),
                          "link": e.get("link", ""), "fuente": f.feed.get("title", url)})
    log(f"{len(items)} notas recientes")
    return items


def cargar_usadas():
    return set(json.loads(STATE.read_text())) if STATE.exists() else set()


def guardar_usadas(s):
    STATE.write_text(json.dumps(sorted(s)[-400:], indent=1))


def redactar(items, n):
    """Claude elige las n mejores y las redacta (<= MAX_CHARS, español neutro)."""
    import anthropic
    cli = anthropic.Anthropic()
    lista = "\n".join(f"[{i}] {x['titulo']} — {x['resumen'][:300]} ({x['fuente']})"
                      for i, x in enumerate(items))
    prompt = f"""Sos periodista de una FM de rock y pop. De la lista elegí las {n} noticias más
interesantes para el público (pop y rock en inglés; sin reguetón, trap ni música urbana; sin
repetir artista). Redactá cada una como texto de locución en español neutro (sin voseo),
tono ágil de radio FM, SIN emojis ni títulos, exactamente apto para leer en voz alta,
máximo {MAX_CHARS} caracteres. No inventes datos: usá solo lo que dice la nota.
Escribí los nombres de artistas y temas tal como se escriben, sin pronunciación figurada.
Respondé SOLO un JSON: [{{"idx": <número>, "texto": "<locución>"}}, ...]

{lista}"""
    r = cli.messages.create(model=MODELO_CLAUDE, max_tokens=2000,
                            messages=[{"role": "user", "content": prompt}])
    txt = r.content[0].text
    data = json.loads(txt[txt.index("["): txt.rindex("]") + 1])
    out = []
    for d in data[:n]:
        t = d["texto"].strip()
        if len(t) > MAX_CHARS:                      # recorte de seguridad en oración completa
            t = t[:MAX_CHARS].rsplit(".", 1)[0] + "."
        out.append({"texto": t, "fuente": items[d["idx"]]})
    return out


# ---- 2. Voz -----------------------------------------------------------------
def tts(texto, destino):
    import requests
    voice = os.environ["ELEVEN_VOICE_ID"]
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
        headers={"xi-api-key": os.environ["ELEVEN_API_KEY"]},
        params={"output_format": "mp3_44100_128"},
        json={"text": texto, "model_id": ELEVEN_MODEL,
              "voice_settings": {"stability": 0.5, "similarity_boost": 0.85,
                                 "style": 0.25, "use_speaker_boost": True}},
        timeout=120)
    r.raise_for_status()
    Path(destino).write_bytes(r.content)


# ---- 3. Mezcla --------------------------------------------------------------
def elegir(carpeta):
    f = sorted(p for p in (ASSETS / carpeta).iterdir()
               if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".flac"))
    if not f:
        raise SystemExit(f"Falta audio en assets/{carpeta}/")
    return random.choice(f)


def mezclar(voz, intro, outro, bed, destino, tmp):
    """intro + (voz sobre colchón) + outro, normalizado a LUFS."""
    dv = duracion(voz)
    total = BED_LEAD + dv + BED_TAIL
    noticia = Path(tmp) / "noticia.wav"
    # voz retrasada BED_LEAD seg.; colchón en loop recortado a 'total', con fade in/out
    run(["ffmpeg", "-y", "-i", str(voz), "-stream_loop", "-1", "-i", str(bed),
         "-filter_complex",
         f"[0:a]adelay={int(BED_LEAD*1000)}|{int(BED_LEAD*1000)},apad=whole_dur={total},"
         f"aresample=44100,pan=stereo|c0=c0|c1=c0[v];"
         f"[1:a]atrim=0:{total},asetpts=N/SR/TB,aresample=44100,volume={BED_DB}dB,"
         f"afade=t=in:d=0.8,afade=t=out:st={total-BED_TAIL}:d={BED_TAIL}[b];"
         f"[v][b]amix=inputs=2:duration=first:normalize=0[o]",
         "-map", "[o]", "-t", str(total), "-ar", "44100", "-ac", "2", str(noticia)])
    # concatenar intro + noticia + outro (todo a 44.1k estéreo)
    run(["ffmpeg", "-y", "-i", str(intro), "-i", str(noticia), "-i", str(outro),
         "-filter_complex",
         "[0:a]aresample=44100,aformat=channel_layouts=stereo[a0];"
         "[1:a]aresample=44100,aformat=channel_layouts=stereo[a1];"
         "[2:a]aresample=44100,aformat=channel_layouts=stereo[a2];"
         f"[a0][a1][a2]concat=n=3:v=0:a=1,loudnorm=I={LUFS}:TP=-1.5:LRA=9[o]",
         "-map", "[o]", "-ar", "44100", "-b:a", "192k", str(destino)])


# ---- 4. Drive ---------------------------------------------------------------
def subir_drive(archivo):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    info = json.loads(os.environ["GDRIVE_SA_JSON"])
    cred = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive"])
    drive = build("drive", "v3", credentials=cred, cache_discovery=False)
    meta = {"name": Path(archivo).name, "parents": [os.environ["GDRIVE_FOLDER_ID"]]}
    f = drive.files().create(body=meta, media_body=MediaFileUpload(str(archivo), mimetype="audio/mpeg"),
                             fields="id,name", supportsAllDrives=True).execute()
    log("subido a Drive:", f["name"], f["id"])


# ---- main -------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--mix-only", help="mp3/wav con la voz ya generada (prueba de mezcla)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)

    if a.mix_only:
        mezclar(a.mix_only, elegir("intro"), elegir("outro"), elegir("bed"),
                a.out or OUT / "prueba.mp3", tmp)
        return

    usadas = cargar_usadas()
    items = [x for x in leer_feeds() if x["link"] not in usadas]
    if len(items) < PIEZAS:
        raise SystemExit("Pocas notas nuevas; se omite la corrida.")
    notas = redactar(items, PIEZAS)
    hoy = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).strftime("%Y-%m-%d")
    guion = []
    for i, n in enumerate(notas, 1):
        voz = tmp / f"voz{i}.mp3"
        tts(n["texto"], voz)
        destino = OUT / f"RP_Noticia_{hoy}_{i:02d}.mp3"
        mezclar(voz, elegir("intro"), elegir("outro"), elegir("bed"), destino, tmp)
        guion.append(f"{destino.name}\n{n['texto']}\nFuente: {n['fuente']['link']}\n")
        usadas.add(n["fuente"]["link"])
        if not a.no_upload:
            subir_drive(destino)
    (OUT / f"RP_Guion_{hoy}.txt").write_text("\n".join(guion), encoding="utf-8")
    if not a.no_upload:
        subir_drive(OUT / f"RP_Guion_{hoy}.txt")
    guardar_usadas(usadas)


if __name__ == "__main__":
    main()
