# Noticias Rock & Pop (cada 2 días)

Cada corrida genera 4 piezas (cambiable con RP_PIEZAS): presentación pregrabada + noticia con tu voz clonada sobre colchón + cierre pregrabado. Las sube a una carpeta de Drive junto con un .txt con los guiones y fuentes.

## Puesta en marcha
1. Subí este proyecto a un repo de GitHub (privado).
2. Poné tus audios en assets/intro, assets/outro y assets/bed.
3. En Settings > Secrets > Actions cargá:
   - ANTHROPIC_API_KEY
   - ELEVEN_API_KEY y ELEVEN_VOICE_ID (el ID de tu voz clonada)
   - GDRIVE_SA_JSON: JSON de una cuenta de servicio de Google Cloud con la API de Drive activada
   - GDRIVE_FOLDER_ID: ID de la carpeta de Drive, compartida como Editor con el mail de esa cuenta de servicio
4. Actions > Noticias Rock & Pop > Run workflow para la primera prueba.

## Notas
- Cron "*/2" corre en los días impares del mes; al pasar de mes puede haber 1 día de diferencia (31 -> 1).
- Colchón: -18 dB bajo la voz (RP_BED_DB), 1,5 s de entrada y 2,5 s de salida con fade. Volumen final -16 LUFS.
- feeds.txt: verificá que cada feed responda. used.json evita repetir notas.
- Prueba local sin APIs: python generate.py --mix-only voz.mp3 --out prueba.mp3
