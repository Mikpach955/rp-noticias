"""Reglas de locución compartidas (noticias y efemérides de Rock & Pop).

Dos piezas:
  REGLAS_PROMPT -> texto que se pega en el prompt de Claude para que REDACTE bien.
  para_voz(txt) -> limpia el texto justo antes de mandarlo a ElevenLabs.

Por qué existe: la voz clonada tiene acento rioplatense. Lee la "ll" y la "y" como "sh"
(llegó -> "shegó", ya -> "sha"), y "millones" sale "miyones" o "mishones". Como no se
puede cambiar el acento de la voz, se actúa sobre el texto: (1) Claude evita esas
palabras cuando hay sinónimo natural y escribe en español neutro, tal como se habla
en Paraguay; (2) lo que no se pueda evitar se retoca antes de leerlo.
"""
import os
import re

REGLAS_PROMPT = """\
ESTILO DE LOCUCIÓN (muy importante: lo lee una voz sintética con acento rioplatense):
1. Español neutro, como se habla en Paraguay. Nada de voseo ni de modismos rioplatenses
   (vos, tenés, sabés, che, pibe, laburo, guita, dale, etc.). Preferí la tercera persona o
   el impersonal, que es lo más natural en radio.
2. La voz lee mal la "ll" y la "y" sonora: las convierte en "sh". Siempre que exista un
   sinónimo natural, evitá palabras con "ll" o con "y" sonora (y no con "y" conjunción).
   Ejemplos de cambios: llegó -> arribó, alcanzó, se presentó; llamó -> convocó, nombró;
   llevó -> trasladó, condujo; lleva -> porta, acumula; estrella -> astro, figura;
   ayer -> el día anterior, la víspera; ya -> (omitilo o reformulá); mayoría -> gran parte;
   calle -> avenida, vía; ella/aquella -> la artista, la cantante; allí -> en ese lugar;
   hoyo, playa, mayo, apoyo, proyecto -> buscá otra palabra si queda natural.
   Si no hay sinónimo natural, dejá la palabra: es mejor sonar natural que forzar.
   Es una regla de estilo, no una prohibición absoluta.
3. Cifras, años y montos siempre en letras, nunca en dígitos ni abreviados:
   "trece millones de dólares", no "13 millones" ni "13 M"; "mil novecientos ochenta y tres".
   Los montos en millones se escriben completos ("trece millones de dólares"); el sistema
   los retoca después para que la voz los lea bien.
4. Siglas leídas letra por letra con la letra escrita ("ar i em") solo si te lo piden;
   nombres de artistas y canciones se escriben tal cual, sin pronunciación figurada.
"""

# Palabras españolas de uso frecuente con "ll" que NO se pueden evitar con sinónimo
# (sobre todo montos). Se escriben con "li" para que la voz diga una "l" + "i" (suena
# muy cerca de la ll paraguaya) en vez de "sh". SOLO palabras españolas listadas acá:
# nunca se toca "ll" en general porque rompería nombres como Metallica, Rolling Stones
# o Billie Eilish.
# Para apagarlo: variable de entorno RP_LLEISMO=0
LL_ES = [
    (r"\bmill(?=ón\b|ones\b|onari)", "mili"),   # millón, millones, millonario(s)
    (r"\bbill(?=ón\b|ones\b)", "bili"),         # billón, billones
    (r"\btrill(?=ón\b|ones\b)", "trili"),       # trillón, trillones
]


def _num_a_letras(m):
    from num2words import num2words
    s = m.group(0)
    s_limpio = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", s)  # 1.000.000 -> 1000000
    siguiente = m.string[m.end(): m.end() + 2]
    delante_de_palabra = bool(re.match(r"\s[A-Za-zÁÉÍÓÚáéíóúñÑ]", siguiente))
    try:
        if "," in s_limpio:
            ent, dec = s_limpio.split(",", 1)
            return f"{num2words(int(ent), lang='es')} coma " + " ".join(
                num2words(int(d), lang="es") for d in dec)
        t = num2words(int(s_limpio), lang="es")
    except Exception:
        return s
    if delante_de_palabra:  # veintiuno millones -> veintiún millones / uno -> un
        t = re.sub(r"uno$", "ún" if t.endswith("veintiuno") else "un", t)
    return t


def para_voz(texto):
    """Retoca el texto justo antes de mandarlo a ElevenLabs (el guion guarda el original)."""
    t = texto
    # dígitos que se hayan colado -> letras ("13" -> "trece")
    try:
        t = re.sub(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?", _num_a_letras, t)
    except ImportError:
        pass  # sin num2words queda como vino; el prompt ya pide letras
    if os.getenv("RP_LLEISMO", "1") != "0":
        for patron, reemplazo in LL_ES:
            t = re.sub(patron, reemplazo, t, flags=re.I)
    return t


if __name__ == "__main__":
    for ej in ["Thriller recaudó 13 millones de dólares en 1983.",
               "Metallica y Rolling Stones superaron los 1.200 millones de streams.",
               "Billie Eilish vendió 21 millones; el billón es otra cosa.",
               "El álbum de 1 millón de copias."]:
        print(ej, "\n  ->", para_voz(ej))
