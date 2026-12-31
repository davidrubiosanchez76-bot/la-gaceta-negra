#!/usr/bin/env python3
"""La Gaceta Negra: agrega titulares RSS sin reescribir noticias.

Sin dependencias externas. La agrupación de acontecimientos es heurística y conservadora:
combina URLs iguales y titulares muy parecidos en ventanas de 72 horas.
Los títulos originales se conservan internamente para no distorsionar filtros y duplicados.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from titulares import reescribir_titular
from traducir import titulo_para_publicar, es_ingles
from temas_expedientes import coincide as es_extremismo_nihilista
from detectar_epstein import coincide as es_caso_epstein

ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc
NOW = datetime.now(UTC)
HEADER = {"User-Agent": "LaGacetaNegra/0.1 (+BalasyEstrellas RSS reader)"}
LIMIT_BYTES = 3_000_000
DAYS_KEEP_FRONTPAGE = 60
DAYS_KEEP_CRIME_SCENE = 365  # las noticias forenses tienen mayor vigencia documental
DAYS_ACCEPT_FEED = 15
DAYS_ACCEPT_SPECIALIZED = 90  # investigación y ficción publican con menor frecuencia
DEFAULT_MAX_TRUE_CRIME_ORDINARY = 750

STOP = set("a al ante bajo con contra de del desde durante e el en entre es esta este estos estas la las le les lo los o para por que se sin sobre su sus un una uno unos unas y ya hoy ayer tras nuevo nueva nuevos nuevas caso crimen investigacion investigan detenido detenida presunto presunta ultima ultimas noticia noticias".split())
TOPICS = {
    "Violencia en la pareja": ("violencia machista", "violencia de genero", "feminicid", "expareja",
        "exnovia", "exnovio", "exesposa", "exmarido", "su pareja", "su novia", "su novio",
        "su marido", "su mujer", "su esposa", "domestic violence", "boyfriend", "girlfriend",
        "husband", "wife", "ex-girlfriend", "ex-boyfriend", "estranged husband"),
    "Agresiones sexuales": ("agresion sexual", "abuso sexual", "violaci", "violador",
        "delitos sexuales", "sexual assault", "rape", "rapist", "sexual abuse"),
    "Narcotráfico": ("narcotraf", "cocaina", "heroina", "fentanilo", "cartel de la droga",
        "cartel mexicano", "droga incautada", "trafico de drogas", "drug trafficking",
        "drug cartel", "cannabis incautad"),
    "Crimen organizado": ("crimen organizado", "mafia", "organizacion criminal", "banda criminal",
        "sicario", "trata de personas", "mobster", "organized crime", "human trafficking"),
    "Terrorismo y extremismo": ("terrorism", "terrorismo", "terrorista", "atentado",
        "extremismo", "yihad", "jihad", "atentados de eta"),
    "Homicidios y asesinatos": ("asesinat", "homicid", "asesino", "asesina", "murder", "killed",
        "killing", "slain", "stabbing", "stabb", "mato a", "matar a", "muerte violenta",
        "tiroteo mortal", "shot dead", "muere tirotead", "cadaver"),
    "Violencia familiar": ("parricid", "infanticid", "matricid", "filicid", "mata a su madre",
        "mata a su padre", "mata a su hijo", "mato a su madre", "mato a su padre",
        "mato a sus hijos", "child abuse", "baby killed", "daughter killed"),
    "Desapariciones": ("desaparicion", "desaparecid", "missing person", "missing girl",
        "missing woman", "persona desaparecida"),
    "Robos y atracos": ("robo", "robos", "atraco", "hurto", "allanamiento", "burglary",
        "robbery", "theft", "stolen", "asaltan"),
    "Estafas y fraudes": ("estafa", "fraude", "fraud", "scam", "smishing", "phishing", "suplantacion bancaria", "blanqueo", "lavado de dinero",
        "money laundering", "falsificac", "delito economico"),
    "Timos y suplantaciones": ("phishing", "smishing", "vishing", "falso empleado del banco", "haciendose pasar por", "suplantacion de identidad", "fake bank", "bank impersonation", "romance scam", "investment scam"),
    "Corrupción": ("malversacion", "cohecho", "soborno", "prevaricacion", "comisiones ilegales",
        "corrupcion", "bribery", "embezzl"),
    "Ciberdelincuencia": ("ciberataque", "hacke", "ransomware", "smishing", "vishing", "phishing", "ciberdelincuencia",
        "cibercrimen", "cyberattack", "hacking", "hackers", "ciberdelito"),
    "Juicios": ("tribunal", "juicio", "sentencia", "juzgado", "fiscalia", "fiscal",
        "veredicto", "condenad", "condenan", "condena", "declara culpable", "acusan",
        "procesad", "imputad", "charged", "convicted", "sentenced", "pleads guilty",
        "court", "trial", "prosecutor"),
    "Investigación policial": ("policia", "guardia civil", "mossos", "fbi", "investiga",
        "detenid", "detienen", "arrested", "detectives", "police", "cops", "sheriff",
        "sospechos", "buscan al"),
}

CRIME_SCENE = ("criminologia", "investigacion criminologica", "estudio criminologico", "victimologia", "forensic research", "criminology research", "forensic toxicology", "trace evidence", "forensic anthropology", "forensic pathology", "ciencia forense", "forense", "tecnica forense", "medicina forense", "criminalistica", "antropologia forense", "balistica", "huellas dactilares", "genetica forense", "identificacion genetica", "prueba pericial", "forensic", "dna evidence", "forensic dna", "forensic science", "fingerprint analysis", "forensic genealogy", "digital forensics", "crime scene analysis", "evidence testing", "forensic investigation", "forensic technology", "pericia forense", "pericial informatica")
LITERARY = ("novela negra", "novela policiaca", "literatura criminal", "literatura negra", "ficcion criminal", "thriller policiac", "premio edgar", "premio hammett", "festival de novela negra", "novela de misterio", "novela policial", "cine negro", "ficcion noir", "crime fiction", "noir fiction", "mystery novel", "thriller novel", "detective novel", "crime novel", "mystery fiction", "novela negra", "novel·la negra", "novel·la policíaca")
CRIME = ("estafa", "smishing", "phishing", "suplantacion bancaria", "ciberestafa", "fraude bancario", "extorsion", "scam", "romance scam", "asesinat", "asesino", "asesina", "homicid", "crimen", "criminal", "detenid", "detien", "blanqueo", "corrupcion", "malversacion", "cohecho", "etarra", "ciberataque", "secuestro", "narcotraf", "violencia machista", "violencia de genero", "feminicidio", "robo con violencia", "atraco", "sicario", "estafa millonaria", "policia investiga", "presunto asesino", "procesad", "condena por", "asesino en serie", "terrorismo", "trata de personas", "murder", "homicide", "killed", "killing", "slain", "stabbed", "stabbing", "arrested", "rape", "rapist", "sexual assault", "kidnapped", "kidnapping", "fraud", "shooting", "shot dead", "found dead", "missing girl", "missing woman", "missing person", "convicted", "sentenced to prison", "sentenced for", "pleads guilty", "pleaded guilty", "charged with murder", "criminal trial", "death penalty", "crime scene", "assassinat", "assassinat", "homicidi", "detingut", "detinguda", "detenen", "segrest", "narcotrafic", "violencia masclista", "feminicidi", "crim organitzat", "assassi", "robatori violent", "arson", "murdered", "throat slit")
EXCLUDE = ("accidente de trafico", "colision entre", "incendio forestal", "terremoto", "atropello accidental", "fenomeno meteorologico", "gta vi", "video game", "glider crash", "crashes into", "road accident", "car crash", "plane crash", "helicopter crash", "helicopter accident", "forensic focus digest", "registration opens for", "virtual summit", "climate summit")
FUENTES_EXCLUIDAS = {"3CatInfo", "La Vanguardia — Barcelona"}


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != body:
        path.write_text(body, encoding="utf-8")


def normalize(s):
    s = unicodedata.normalize("NFKD", html.unescape(re.sub(r"<[^>]*>", " ", s or "")))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", s).strip()


def tokens(s):
    return set(t for t in re.findall(r"[a-z0-9]{3,}", normalize(s)) if t not in STOP)


def clean_url(url):
    url = html.unescape((url or "").strip())
    u = urllib.parse.urlsplit(url)
    if u.hostname in {"www.google.com", "google.com"} and u.path == "/url":
        qs = urllib.parse.parse_qs(u.query)
        url = (qs.get("url") or qs.get("q") or [url])[0]
        u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return ""
    tracking = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "output")
    query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(u.query) if not k.lower().startswith(tracking)], doseq=True)
    return urllib.parse.urlunsplit((u.scheme, u.netloc.lower(), u.path.rstrip("/") or "/", query, ""))


def date_parse(raw):
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
    except (ValueError, TypeError, IndexError):
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def child_text(elem, local_name):
    for child in elem:
        if child.tag.split("}")[-1] == local_name:
            return "".join(child.itertext()).strip()
    return ""


def rss_items(raw):
    root = ET.fromstring(raw)
    found = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        title = child_text(item, "title")
        url = child_text(item, "link")
        if not url:
            for link in item:
                if link.tag.split("}")[-1] == "link" and link.get("rel", "alternate") in ("alternate", ""):
                    url = link.get("href", "")
                    if url:
                        break
        date = child_text(item, "pubDate") or child_text(item, "published") or child_text(item, "updated") or child_text(item, "date")
        summary = child_text(item, "description") or child_text(item, "summary")
        outlet = child_text(item, "source")
        found.append({"title": title, "url": url, "date": date, "summary": summary, "outlet": outlet})
    return found


def desaparicion_de_persona(s):
    """Exigir un contexto humano real; no una especie extinguida o una catástrofe."""
    if not re.search(r"\bdesaparec\w*|\bdesaparicion\w*|\bdesaparecid\w*", s):
        return False
    desastres = ("incendio", "terremoto", "inundacion", "naufragio", "catastrofe",
                 "derrumbe", "avion siniestrado", "desastre natural", "huracan")
    if any(palabra in s for palabra in desastres):
        return False
    personas = ("mujer", "hombre", "persona", "menor", "nino", "nina", "joven",
                "chica", "chico", "adolescente", "anciana", "anciano", "turista",
                "estudiante", "familia", "policia", "guardia civil", "mossos",
                "buscan a", "busqueda de", "desaparecida", "desaparecido")
    return any(palabra in s for palabra in personas)


def adn_forense(s):
    """La biología molecular general no es investigación criminal."""
    if not re.search(r"\badn\b", s):
        return False
    contexto = ("forens", "criminal", "polici", "investiga", "homicid", "asesinat",
                "asesino", "prueba", "delito", "sospechos", "cadaver", "victima",
                "escena del crimen", "identificacion humana", "identificacion de")
    return any(p in s for p in contexto)



def veto_titular_machista(titulo):
    """Veto editorial literal de «machista» y sus plurales en los titulares."""
    return "machista" in normalize(titulo)


def es_debate_politico(titulo):
    """Eliminar cobertura de campaña, confrontación y opinión sin hecho delictivo.

    Un proceso penal real no queda excluido por mencionar a un político.
    Analizar el foco del titular: la reacción a un crimen no es el crimen.
    """
    s = normalize(titulo)
    # Excepciones por actos concretos de investigación, proceso o condena.
    # "asesinato" o "violencia machista" a secas no bastan: pueden ser
    # sólo asuntos citados en un debate político.
    proceso = re.search(
        r"\b(detiene|detienen|detenido|detenida|detencion|arrestad|"
        r"investigan|investiga|investigado|investigada|imputad|"
        r"procesad|condenad|condenan|sentencia|sentenciad|"
        r"juzga|juzgan|juzgado|tribunal|fiscalia|fiscal|"
        r"causa judicial|querella|policia detiene|guardia civil detiene|"
        r"registros policiales)\b", s)
    enfoque_electoral = re.search(
        r"\b(campana|precampana|electoral|elecciones|candidatos|"
        r"debate|debatian|debatieron|pide el voto|pidio el voto|"
        r"actos de campana|cierre de campana|pregunta de colau|"
        r"pregunta a colau|suspende sus actos|suspende todos sus actos|"
        r"promesas electorales|programa electoral|mitin|sondeos)\b", s)
    declaracion_partidista = re.search(
        r"\b(abascal|feijoo|sanchez|ayuso|almeida|colau|"
        r"pp|vox|bildu|psoe|izquierda|derecha|gobierno|"
        r"concejala|consejero|diputado|ministro|presidenta|presidente|parlamento|politicos|partido)\b", s)
    controversia = re.search(
        r"\b(zasca|ofensiva|arremete|critica|critican|carga|cargar|"
        r"cargan|reprocha|recrimina|denuncia una persecucion|"
        r"menciona en el debate|replica|responde|pregunta|"
        r"pol[eé]mica|brilla|reivindica|rechaza|promete|"
        r"propone|propuso|anuncia|programas|medidas|alegato|discurso|"
        r"reaccion|negacionismo|pone de ejemplo|"
        r"piden el voto|pide el voto)\b", s)
    # Si el propio titular describe una causa penal, prevalece el hecho.
    if proceso:
        return False
    # La mera mención de una víctima en una disputa electoral no justifica
    # una tarjeta de True Crime; los hechos concretos se publican aparte.
    if enfoque_electoral:
        return True
    if declaracion_partidista and controversia:
        return True
    if "negacionismo de la violencia machista" in s:
        return True
    return False

def titular_complejo_lawcrime(titulo):
    """Evitar calcos automáticos de titulares sensacionalistas y sintácticamente largos."""
    s = titulo.strip().lower()
    return (len(s) > 125 or "—" in s or s.count(",") >= 2 or
            any(x in s for x in (": cops", ": police", ": da", "before ", "after ",
                                 " then ", " who ", " while ", " allegedly ")))


def es_publicidad_o_sucesos_ajenos(s):
    """Descarta falsos positivos sin penalizar investigaciones delictivas reales."""
    if re.search(r"\b(?:estampida|avalanchas? humanas|accidente de tiburon|atacado por un tiburon|"
                 r"excavaciones arqueologicas|santuario de hace|monedas galas|"
                 r"webinar|masterclass|upcoming webinar|registro para seminario|"
                 r"evento patrocinado)\b", s):
        return True
    if re.search(r"\b(?:lanza|lanzamiento|launches|releases|announces)\b", s) and (
            "software forense" in s or "forensic software" in s
            or "dvr x" in s or "belkasoft" in s):
        return True
    if re.search(r"\b(?:actor|actriz|pelicula|serie)\b", s) and (
            "como narcotraficante" in s or "si fuera narcotraficante" in s):
        return True
    return False


def es_pieza_formativa_o_promocional(url, titulo):
    path = (urllib.parse.urlsplit(url).path or "").lower()
    s = normalize(titulo)
    return (any(word in path for word in ("/webinars/", "/events/", "/eventos/",
              "/training/", "/sponsored/", "/product-launch/"))
            or bool(re.search(r"\b(?:upcoming webinar|webinar|inscripcion|inscripciones|"
                              r"register now|masterclass|curso online)\b", s)))


def es_noticia_ficcion_de_actualidad(titulo):
    s = normalize(titulo)
    if re.search(r"^presentacion\b|^rese[nn]a\b|^review\b", s):
        return bool(re.search(r"\b(?:festival|premio|award|finalistas|ganadores|"
                              r"adaptacion|estreno)\b", s))
    return es_noticia_negrocriminal(titulo)


def category(text, src):
    s = normalize(text)
    if veto_titular_machista(text):
        return None
    if es_debate_politico(text):
        return None
    if any(w in s for w in EXCLUDE):
        return None
    # Prehistoria y genética general no implican violencia criminal.
    prehistoria = ("neandertal", "neanderthal", "homo sapiens", "planimal")
    delito_antiguo = ("homicid", "asesinat", "asesino", "muerte violenta", "forense",
                     "herida mortal", "crimen", "violencia intencional")
    if any(p in s for p in prehistoria) and not any(p in s for p in delito_antiguo):
        return None
    # Los accidentes, la arqueología y la publicidad no son criminalística.
    if es_publicidad_o_sucesos_ajenos(s):
        return None
    if re.search(r"^(?:en vivo\s*[|:]\s*seguridad, crimen y narcotrafico|guia para proteger|como evitar caer|consejos para proteger)\b", s):
        return None
    if src == "FICCIÓN NEGROCRIMINAL":
        return src
    # Un estreno o rodaje de ficción criminal no es una noticia del delito real.
    if re.search(r"\b(?:pelicula|serie|miniserie|ficcion|filme)\b", s) and (
            re.search(r"\b(?:rodaje|estren[oa]|adaptaci[oó]n|tr[aá]iler|producci[oó]n)\b", s)
            and any(k in s for k in ("asesinat", "asesino", "homicid", "secuestro", "crimen", "polici",
                                     "thriller", "noir", "negra"))):
        return "FICCIÓN NEGROCRIMINAL"
    if any(w in s for w in CRIME_SCENE) or adn_forense(s):
        return "CRIME SCENE"
    # Las fuentes especializadas tampoco eximen de demostrar un tema forense.
    if src == "CRIME SCENE":
        return None
    if any(w in s for w in LITERARY):
        return "FICCIÓN NEGROCRIMINAL"
    if any(w in s for w in CRIME) or re.search(r"\btimos?\b", s) or desaparicion_de_persona(s):
        return "TRUE CRIME"
    return None


def topics_of(text, cat):
    s = normalize(text)
    if cat == "FICCIÓN NEGROCRIMINAL":
        found = []
        if any(x in s for x in ("festival", "semana negra", "getafe negro", "congreso negro")):
            found.append("Festivales")
        if any(x in s for x in ("premio", "certamen", "concurso", "galardon", "finalista", "award", "dagger", "shortlist", "winner")):
            found.append("Premios y concursos")
        if any(x in s for x in ("publica", "novedad", "nueva novela", "presentacion",
                                 "lanzamiento", "reedicion", "editorial")):
            found.append("Novedades editoriales")
        if any(x in s for x in ("adaptacion", "serie", "pelicula", "cine", "film adaptation", "screen adaptation", "tv adaptation", "crime drama series")):
            found.append("Adaptaciones y pantallas")
        return list(dict.fromkeys(found + ["Ficción negrocriminal"]))
    if cat == "CRIME SCENE":
        found = []
        if any(x in s for x in ("adn", "genetica", "dna", "genetic")):
            found.append("ADN y genética forense")
        if "balistic" in s or "ballistic" in s:
            found.append("Balística")
        if any(x in s for x in ("criminologia", "criminology", "victimologia", "victimology", "reincidencia", "recidivism")):
            found.append("Criminología")
        if any(x in s for x in ("toxicologia", "toxicology")):
            found.append("Toxicología forense")
        if any(x in s for x in ("digital", "informatic", "ciber", "cyber", "device", "smartphone")):
            found.append("Informática forense")
        if any(x in s for x in ("patologia", "pathology", "autopsia", "autopsy")):
            found.append("Patología forense")
        return list(dict.fromkeys(found + ["Criminalística"]))
    if cat != "TRUE CRIME":
        return []
    found = [key for key, words in TOPICS.items() if any(word in s for word in words)]
    # «timo» es palabra independiente: nunca parte de «último», «íntimo» o «céntimos».
    if re.search(r"\btimos?\b", s):
        found.extend(["Estafas y fraudes", "Timos y suplantaciones"])
    found = list(dict.fromkeys(found))
    if not found:
        found = ["Actualidad criminal"]
    return found


def cases_of(text, config, summary=""):
    s = " " + normalize(text) + " "
    results = []
    for item in config:
        if item.get("activo") is False:
            continue
        if item.get("detector") == "epstein":
            if es_caso_epstein(text, summary):
                results.append(item["id"])
        elif item.get("tipo") == "tematico":
            if item.get("detector") == "nve" and es_extremismo_nihilista(text, summary):
                results.append(item["id"])
        elif any(" " + normalize(alias) + " " in s for alias in item.get("alias", [])):
            results.append(item["id"])
    return results


def location_marker(title):
    # Salvaguarda básica contra operaciones parecidas en lugares diferentes.
    # No pretende ser un reconocedor geográfico completo.
    match = re.search(r"\ben\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñü-]{3,})", title)
    return normalize(match.group(1)) if match else ""


def same_event(a, b):
    # Mismo acontecimiento solo si hay indicios fuertes y fecha próxima.
    if a["categoria"] != b["categoria"]:
        return False
    for x in a["fuentes"]:
        if any(x["url"] == y["url"] for y in b["fuentes"]):
            return True
    regions = {story_region(a), story_region(b)}
    if len(regions) > 1 and "MUNDO" not in regions:
        return False
    if abs((date_parse(a["fecha"]) - date_parse(b["fecha"])).total_seconds()) > 72 * 3600:
        return False
    title_a, title_b = a.get("titular_original", a["titular"]), b.get("titular_original", b["titular"])
    loc_a, loc_b = location_marker(title_a), location_marker(title_b)
    if loc_a and loc_b and loc_a != loc_b:
        return False
    left, right = tokens(title_a), tokens(title_b)
    if min(len(left), len(right)) < 4:
        return False
    common = len(left & right)
    jaccard = common / len(left | right)
    coverage = common / min(len(left), len(right))
    text_sim = SequenceMatcher(None, normalize(title_a), normalize(title_b)).ratio()
    # Mantener umbral exigente: dos notas de un mismo caso pueden ser hechos distintos.
    return (common >= 4 and (jaccard >= .68 or (coverage >= .80 and text_sim >= .66))) or (
        common >= 5 and jaccard >= .58 and coverage >= .72 and text_sim >= .46)



# Ámbito del SUCESO, no país de la redacción. La falta de datos se refleja
# como MUNDO, salvo RSS específicamente regionales/nacionales.
GEOGRAFIA = [
    ("ESTADOS UNIDOS", ("estados unidos", "eeuu", "ee.uu", "united states", "usa", "u.s.", "california", "texas", "florida", "massachusetts", "connecticut", "new york", "nueva york", "washington dc", "los angeles", "chicago", "boston", "arizona", "kentucky", "idaho", "ohio", "minnesota", "tennessee", "georgia usa", "new jersey", "pennsylvania")),
    ("ESPAÑA", ("espana", "spain", "madrid", "valencia", "sevilla", "seville", "andalucia", "galicia", "murcia", "bilbao", "zaragoza", "malaga", "alicante", "canarias", "burgos", "castilla", "granada", "asturias", "navarra", "cadiz", "baleares", "pamplona", "vitoria", "policia nacional", "guardia civil", "barcelona", "badalona", "terrassa", "sabadell", "hospitalet", "girona", "gerona", "lleida", "lerida", "tarragona", "mataro", "granollers", "manresa", "catalunya", "cataluna", "catalonia", "mossos", "baix llobregat", "maresme", "barcelones", "valles", "llivia", "vic", "figueres", "puigcerda", "olot", "blanes", "reus", "sitges", "eivissa", "ibiza", "mallorca", "parla", "guadalajara")),
    ("EUROPA", ("reino unido", "united kingdom", "britain", "british", "england", "scotland", "london", "france", "francia", "french", "paris", "italia", "italy", "rome", "roma", "germany", "alemania", "berlin", "polonia", "poland", "portugal", "lisbon", "lisboa", "bruselas", "brussels", "belgica", "belgium", "ukraine", "ucrania", "russia", "rusia", "suiza", "switzerland", "netherlands", "paises bajos", "noruega", "norway", "denmark", "sweden", "suecia", "dinamarca", "ireland", "irlanda", "austria", "grecia", "greece", "hungria", "hungary", "prague", "praga")),
]


def region_of(text, fallback="MUNDO"):
    text = " " + normalize(text) + " "
    for label, names in GEOGRAFIA:
        if any(re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", text) for n in names):
            return label
    return "ESPAÑA" if fallback == "CATALUÑA" else (fallback if fallback in ("ESPAÑA", "EUROPA", "ESTADOS UNIDOS", "MUNDO") else "MUNDO")


def story_region(story):
    return story.get("region", "MUNDO")


# País de los hechos, no nacionalidad del medio. MUNDO permanece si hay duda.
MARCADORES_PAIS = {
    "ESPAÑA": ("espana", "spain", "madrid", "barcelona", "sevilla", "valencia", "malaga", "mossos", "guardia civil"),
    "ESTADOS UNIDOS": ("estados unidos", "eeuu", "united states", "california", "new york", "florida", "texas", "washington dc"),
    "MÉXICO": ("mexico", "mexican", "ciudad de mexico", "cdmx"),
    "ARGENTINA": ("argentina", "buenos aires"),
    "COLOMBIA": ("colombia", "bogota", "medellin"),
    "PERÚ": ("peru", "lima peru"),
    "RUSIA": ("rusia", "russian", "moscu", "moscow"),
    "CHINA": ("china", "chinese", "pekin", "beijing", "shanghai"),
    "FRANCIA": ("francia", "france", "paris", "marsella", "marseille"),
    "ITALIA": ("italia", "italy", "roma", "milan", "napoles", "napoli"),
    "ALEMANIA": ("alemania", "germany", "berlin", "hamburgo"),
    "REINO UNIDO": ("reino unido", "united kingdom", "britain", "londres", "london", "england", "scotland"),
    "BRASIL": ("brasil", "brazil", "rio de janeiro", "sao paulo", "brasilia"),
    "CHILE": ("chile", "santiago de chile", "valparaiso"),
    "VENEZUELA": ("venezuela", "caracas", "maracaibo"),
    "NICARAGUA": ("nicaragua", "managua"),
    "CUBA": ("cuba", "la habana", "havana"),
    "HONDURAS": ("honduras", "tegucigalpa", "san pedro sula"),
    "GUATEMALA": ("guatemala",),
    "EL SALVADOR": ("el salvador", "san salvador"),
    "URUGUAY": ("uruguay", "montevideo"),
    "ECUADOR": ("ecuador", "quito", "guayaquil"),
    "PARAGUAY": ("paraguay", "asuncion"),
    "BOLIVIA": ("bolivia", "la paz bolivia", "santa cruz bolivia"),
    "COSTA RICA": ("costa rica", "san jose costa rica"),
    "PANAMÁ": ("panama",),
    "REPÚBLICA DOMINICANA": ("republica dominicana", "santo domingo"),
    "CANADÁ": ("canada", "canadian", "toronto", "vancouver", "montreal"),
    "AUSTRALIA": ("australia", "australian", "sydney", "melbourne", "canberra"),
    "INDIA": ("india", "nueva delhi", "new delhi", "mumbai"),
    "JAPÓN": ("japon", "japan", "tokio", "tokyo", "osaka"),
}


def pais_del_hecho(titulo, feed=None):
    s = " " + normalize(titulo) + " "
    # Los nombres explícitos de países prevalecen sobre ciudades homónimas
    # (Valencia, España / Valencia, Venezuela; Guadalajara, España/México).
    prefijos = {
        "ESPAÑA": ("espana", "spain"), "ESTADOS UNIDOS": ("estados unidos", "eeuu", "united states", "usa"),
        "MÉXICO": ("mexico",), "ARGENTINA": ("argentina",), "COLOMBIA": ("colombia",),
        "PERÚ": ("peru",), "RUSIA": ("rusia", "russia"), "CHINA": ("china",),
        "FRANCIA": ("francia", "france"), "ITALIA": ("italia", "italy"),
        "ALEMANIA": ("alemania", "germany"), "REINO UNIDO": ("reino unido", "united kingdom", "britain"),
    }
    for country in MARCADORES_PAIS:
        prefijos.setdefault(country, (normalize(country),))
    explicitos = [pais for pais, nombres in prefijos.items()
                  if any(re.search(r"(?<![a-z])" + re.escape(normalize(nombre)) + r"(?![a-z])", s)
                         for nombre in nombres)]
    if len(explicitos) == 1:
        return explicitos[0]
    if len(explicitos) > 1:
        return None
    posibles = [pais for pais, nombres in MARCADORES_PAIS.items()
                if any(re.search(r"(?<![a-z])" + re.escape(normalize(nombre)) + r"(?![a-z])", s)
                       for nombre in nombres)]
    if len(posibles) == 1:
        return posibles[0]
    if len(posibles) > 1:
        return None  # Noticias internacionales o de localización ambigua.
    if feed and feed.get("ambito_nacional") and feed.get("pais_fuente"):
        return feed["pais_fuente"]
    return None


def region_del_hecho(titulo, feed=None):
    pais = pais_del_hecho(titulo, feed)
    if pais == "ESPAÑA":
        return "ESPAÑA"
    if pais == "ESTADOS UNIDOS":
        return "ESTADOS UNIDOS"
    if pais in ("RUSIA", "FRANCIA", "ITALIA", "ALEMANIA", "REINO UNIDO"):
        return "EUROPA"
    if pais:
        return "MUNDO"
    return region_of(titulo, (feed or {}).get("region", "MUNDO"))


PREFERENCIAS_ACCESO = {"habitualmente_abierto": 0, "acceso_variable": 1,
                       "suscripcion_frecuente": 2}
ACCESO_EXPLICITO = {"abierto": 0, "libre": 0, "variable": 1,
                   "restringido": 2, "suscripcion": 2}


def prioridad_fuente(fuente, politica):
    """Preferencia orientativa, no garantía de acceso al artículo."""
    declarado = fuente.get("acceso")
    if declarado in ACCESO_EXPLICITO:
        return ACCESO_EXPLICITO[declarado]
    host = (urllib.parse.urlsplit(fuente.get("url") or "").hostname or "").lower()
    for clase, valor in PREFERENCIAS_ACCESO.items():
        if any(host == d or host.endswith("." + d) for d in politica.get(clase, [])):
            return valor
    return 1


def ordenar_fuentes(noticia, politica):
    """La primera fuente es el enlace principal de Blogger."""
    noticia["fuentes"] = sorted(noticia.get("fuentes", []), key=lambda f: (
        prioridad_fuente(f, politica),
        int(es_ingles(f.get("medio", ""))),
    ))
    if noticia.get("origen") != "hemeroteca_manual" and noticia["fuentes"]:
        noticia["medio_titular"] = noticia["fuentes"][0].get("medio") or noticia.get("medio_titular")



SEÑALES_ACTUALIDAD_NEGRA = (
    r"\bpremios?\b", r"\bganad(?:or|ora|ores|oras)\b",
    r"\bgalardonad[oa]s?\b", r"\bfina?listas?\b",
    r"\bgana\b", r"\bgan[oó]\b", r"\bfallec(?:e|i[oó]|imiento)\b",
    r"\bfestival(?:es)?\b", r"\bcertamen(?:es)?\b",
    r"\bconcursos?\b", r"\bconvocatori(?:a|as)\b",
    r"\bcongresos?\b", r"\bjornadas?\b", r"\bferia del libro\b",
    r"\bpresentaci[oó]n\b", r"\bpresent(?:a|an|ar[aá])\b",
    r"\bpublicaci[oó]n\b", r"\bpublica(?:n|r[aá])?\b",
    r"\bnovedades? editoriales?\b", r"\bnueva novela\b",
    r"\bnueva serie\b", r"\bnuevo libro\b",
    r"\blanzamiento\b", r"\breedici[oó]n\b",
    r"\badaptaci[oó]n\b", r"\bse estrena\b", r"\bestreno\b",
    r"\binaugura(?:n|ci[oó]n)?\b", r"\babr(?:e|en)\b.{0,30}\binscrip",
    r"\bprogramaci[oó]n\b", r"\bcartagena negra\b",
    r"\bgetafe negro\b", r"\bsemana negra\b",
    r"\b(?:award|awards|winner|winners|shortlist|shortlisted|longlist)\b",
    r"\b(?:dagger|edgar) awards?\b",
    r"\bnew (?:crime|mystery|detective|noir) (?:novel|book|series)\b",
    r"\b(?:crime|mystery|noir) (?:festival|prize|awards)\b",
    r"\b(?:film|screen|tv) adaptation\b",
    r"\b(?:crime|mystery|thriller|noir) (?:writer|author|book|novel|series) wins?\b",
    r"\b(?:crime|mystery) (?:writers?|authors?) (?:association|awards)\b",
)
SEÑALES_NO_ACTUALIDAD = (
    r"^rese[ñn]a\b", r"^cr[ií]tica(?: literaria)?\b",
    r"^opini[oó]n\b", r"^mis lecturas\b",
    r"^review\b", r"^book review\b", r"^the best \d+\b",
)

def es_noticia_negrocriminal(titulo):
    """Las fuentes literarias incorporan novedades y eventos, no todas sus reseñas."""
    t = normalize(titulo)
    if any(re.search(p, t) for p in SEÑALES_NO_ACTUALIDAD):
        return False
    return any(re.search(p, t) for p in SEÑALES_ACTUALIDAD_NEGRA)


def make_story(item, feed, config, correcciones=None, excluidas=None):
    title = html.unescape(re.sub(r"<[^>]+>", "", item["title"])).strip()
    url = clean_url(item["url"])
    date = date_parse(item["date"])
    if not title or not url or not date:
        return None
    plazo = DAYS_ACCEPT_SPECIALIZED if feed.get("categoria") in ("CRIME SCENE", "FICCIÓN NEGROCRIMINAL") else DAYS_ACCEPT_FEED
    if not (NOW - timedelta(days=plazo) <= date <= NOW + timedelta(hours=8)):
        return None
    if feed.get("solo_noticias_genero") and not es_noticia_ficcion_de_actualidad(title):
        return None
    if es_pieza_formativa_o_promocional(url, title):
        return None
    if feed.get("categoria", "AUTO") == "AUTO" and any(part in urllib.parse.urlsplit(url).path.lower() for part in ("/opinion/", "/podcast/", "/bc/")):
        return None  # Opiniones y debates no constituyen por sí solos una noticia criminal.
    full_text = title + " " + re.sub(r"<[^>]*>", " ", item["summary"])
    if feed.get("solo_timos") and not any(x in normalize(full_text) for x in ("scam", "fraud", "impostor", "deceptive", "phishing", "estafa", "timo", "suplantacion", "identity theft")):
        return None
    es_nve = es_extremismo_nihilista(title, item["summary"])
    # Los RSS oficiales pueden seguir varios expedientes sin duplicar su feed.
    objetivos = list(feed.get("solo_expedientes") or [])
    if feed.get("solo_expediente"):
        objetivos.append(feed["solo_expediente"])
    if objetivos and not set(objetivos).intersection(cases_of(title, config, summary=item["summary"])):
        return None
    sid = hashlib.sha1((normalize(title) + "|" + date.strftime("%Y-%m-%d")).encode()).hexdigest()[:16]
    if sid in (excluidas or set()):
        return None
    cat = category(title, feed.get("categoria", "AUTO"))
    # Un asunto judicial o una nueva publicación documental del caso no siempre
    # contiene las palabras genéricas CRIME. Evitar los titulares ajenos al caso.
    es_epstein = es_caso_epstein(title, item["summary"])
    if not cat and es_epstein:
        cat = "TRUE CRIME"
    # RSS oficial monográfico: el resumen puede aclarar un titular científico genérico.
    if not cat and feed.get("tematica_verificada") and feed.get("categoria") == "CRIME SCENE":
        cat = category(full_text, "CRIME SCENE")
    if not cat and es_nve:
        cat = "TRUE CRIME"
    if not cat:
        return None
    dt = date.isoformat(timespec="seconds")
    idioma = 'en' if es_ingles(feed['nombre'], feed.get('idioma','')) else 'es'
    editorial, metodo = titulo_para_publicar(title, cat, idioma)
    if sid in (correcciones or {}):
        editorial, metodo = correcciones[sid], "revision_editorial"
    if veto_titular_machista(editorial):
        return None
    if feed["nombre"].startswith("Law & Crime") and metodo == "traduccion_automatica" and titular_complejo_lawcrime(title):
        # Si no existe corrección editorial, no publicar traducciones ininteligibles.
        return None
    if idioma == "en" and metodo == "original":
        # No incorporar titulares en inglés sin una traducción revisable al español.
        print(f"TRADUCCION PENDIENTE: {title[:130]}", file=sys.stderr)
        return None
    return {
        "id": sid, "medio_titular": item.get("outlet") or feed["nombre"],
        "titular": editorial[:260], "titular_original": title[:260], "metodo_titular": metodo, "fecha": dt, "actualizado": dt,
        "categoria": cat, "region": region_del_hecho(title, feed),
        "pais": pais_del_hecho(title, feed),
        "temas": list(dict.fromkeys(topics_of(title, cat) + (["Extremismo nihilista violento"] if es_nve else []))),
        "expedientes": cases_of(title, config, summary=item["summary"]),
        "etiquetas_de_deteccion": ["nve"] if es_nve else [],
        "fuentes": [{"medio": item.get("outlet") or (urllib.parse.urlsplit(url).hostname.removeprefix("www.") if "Google Alerts" in feed["nombre"] else feed["nombre"]), "url": url, "fecha": dt}],
    }


def consolidar_repetidas(stories):
    """Agrupa cobertura del mismo hecho publicada por medios distintos.

    Solo fichas RSS automáticas; conserva los documentos manuales, expedientes,
    fuentes alternativas y metadatos. Requiere el cotejo conservador same_event.
    """
    ordenadas = sorted(stories, key=lambda n: (n["fecha"], n["id"]), reverse=True)
    por_dia = {}
    resultado = []
    fusionadas = 0
    for noticia in ordenadas:
        fecha = date_parse(noticia.get("fecha"))
        candidatos = []
        if fecha:
            for delta in (-2, -1, 0, 1, 2):
                k = (fecha + timedelta(days=delta)).strftime("%Y-%m-%d")
                candidatos.extend(por_dia.get(k, []))
        target = None
        if noticia.get("origen") != "hemeroteca_manual":
            for anterior in candidatos:
                if anterior.get("origen") == "hemeroteca_manual":
                    continue
                if same_event(anterior, noticia):
                    target = anterior
                    break
        if target is None:
            resultado.append(noticia)
            if fecha:
                por_dia.setdefault(fecha.strftime("%Y-%m-%d"), []).append(noticia)
            continue
        urls = {x.get("url") for x in target.get("fuentes", [])}
        for f in noticia.get("fuentes", []):
            if f.get("url") not in urls:
                target["fuentes"].append(f)
                urls.add(f.get("url"))
        target["temas"] = sorted(set(target.get("temas", [])) | set(noticia.get("temas", [])))
        target["expedientes"] = sorted(set(target.get("expedientes", [])) | set(noticia.get("expedientes", [])))
        target["actualizado"] = max(target.get("actualizado", target["fecha"]),
                                    noticia.get("actualizado", noticia["fecha"]))
        if not target.get("pais") and noticia.get("pais"):
            target["pais"] = noticia["pais"]
        if noticia.get("conservar") is True:
            target["conservar"] = True
        fusionadas += 1
    return resultado, fusionadas


def merge_into(stories, new):
    for old in stories:
        if old.get("id") == new.get("id") or same_event(old, new):
            urls = {x["url"] for x in old["fuentes"]}
            for source in new["fuentes"]:
                if source["url"] not in urls:
                    old["fuentes"].append(source)
            old["temas"] = sorted(set(old["temas"]) | set(new["temas"]))
            old["expedientes"] = sorted(set(old["expedientes"]) | set(new["expedientes"]))
            old["actualizado"] = max(old["actualizado"], new["actualizado"])
            if old.get("region") == "MUNDO" and new.get("region") not in ("MUNDO", None):
                old["region"] = new["region"]
            # El titular de origen no cambia al reordenar enlaces de lectura.
            return False
    stories.append(new)
    return True


def fetch(url):
    req = urllib.request.Request(url, headers=HEADER)
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = resp.read(LIMIT_BYTES + 1)
        if len(data) > LIMIT_BYTES:
            raise ValueError("RSS demasiado grande")
        return data


def limitar_true_crime(stories, max_ordinarias=DEFAULT_MAX_TRUE_CRIME_ORDINARY):
    """Tope únicamente para True Crime SIN expediente ni protección manual.

    No se retira ninguna noticia de Crime Scene/Ficción.
    Las vinculadas a cualquier expediente y las marcadas conservar=true
    están protegidas; la antigüedad no implica perder su protección.
    """
    if not isinstance(max_ordinarias, int) or isinstance(max_ordinarias, bool) or max_ordinarias < 0:
        raise ValueError("El límite de True Crime debe ser un entero no negativo")
    ordinary = [n for n in stories
                if n.get("categoria") == "TRUE CRIME"
                and not n.get("expedientes")
                and n.get("conservar") is not True]
    if len(ordinary) <= max_ordinarias:
        return stories, 0
    # Preferimos fecha real de publicación, no fecha del último refresco RSS.
    newest = sorted(ordinary, key=lambda n: (n["fecha"], n["id"]), reverse=True)
    to_remove = {n["id"] for n in newest[max_ordinarias:]}
    kept = [n for n in stories if n["id"] not in to_remove]
    return kept, len(to_remove)


def seleccionar_portada(stories, cutoff, max_medio_dia=3, ventana_equilibrio=20, max_medio_ventana=3):
    """Diversidad editorial solo en portada; la hemeroteca conserva todas las fichas.

    El máximo por medio y fecha de publicación evita ocho titulares seguidos de
    una misma cabecera. Durante las primeras tarjetas intercalamos medios sin
    modificar las fechas reales, ni asignar cuotas por orientación política.
    """
    del_dia = {}
    visibles = []
    for noticia in stories:
        limite = (NOW - timedelta(days=DAYS_KEEP_CRIME_SCENE)
                  if noticia.get("categoria") == "CRIME SCENE" else cutoff)
        if date_parse(noticia["fecha"]) < limite:
            continue
        medio = noticia.get("medio_titular") or (noticia.get("fuentes") or [{}])[0].get("medio", "")
        clave = (medio, noticia["fecha"][:10])
        if del_dia.get(clave, 0) >= max_medio_dia:
            continue
        del_dia[clave] = del_dia.get(clave, 0) + 1
        visibles.append(noticia)
    inicial, cola, ventana = [], [], {}
    for noticia in visibles:
        medio = noticia.get("medio_titular") or (noticia.get("fuentes") or [{}])[0].get("medio", "")
        if len(inicial) < ventana_equilibrio and ventana.get(medio, 0) < max_medio_ventana:
            inicial.append(noticia)
            ventana[medio] = ventana.get(medio, 0) + 1
        else:
            cola.append(noticia)
    # Si hay pocos medios distintos, completar la ventana con el resto.
    if len(inicial) < ventana_equilibrio:
        cuantos = ventana_equilibrio - len(inicial)
        inicial.extend(cola[:cuantos])
        cola = cola[cuantos:]
    return inicial + cola


def main():
    feeds = read_json(ROOT / "config/fuentes.json", [])
    watch = read_json(ROOT / "config/expedientes.json", [])
    correcciones = read_json(ROOT / "config/titulares_revisados.json", {})
    excluidas = {x["id"] for x in read_json(ROOT / "config/noticias_excluidas.json", {}).get("noticias", [])}
    politica_acceso = read_json(ROOT / "config/acceso_medios.json", {})
    folder = ROOT / "archivo"
    stories = []
    def review_old(old):
        if (old.get("id") in excluidas or
                veto_titular_machista(old.get("titular", "")) or
                veto_titular_machista(old.get("titular_original", ""))):
            return None
        # Eliminar de portada y archivo todas las fuentes excluidas, también en fichas agrupadas.
        old["fuentes"] = [f for f in old.get("fuentes", []) if f.get("medio") not in FUENTES_EXCLUIDAS]
        if not old["fuentes"]:
            return None
        if old.get("region") == "CATALUÑA":
            old["region"] = "ESPAÑA"
        # Conservar intactos los titulares de hemeroteca seleccionados y verificados.
        # Su fecha, fuente, categoría y texto ya fueron comprobados editorialmente.
        if old.get("origen") == "hemeroteca_manual":
            old.setdefault("pais", pais_del_hecho(old.get("titular_original") or old.get("titular", "")))
            return old
        # A partir de 0.2, una palabra en el resumen de otro tema no basta.
        # Revalidar incluso las entradas ya publicadas para retirar falsos positivos.
        source = old.setdefault("medio_titular", (old.get("fuentes") or [{}])[0].get("medio", ""))
        origin = next((f for f in feeds if f["nombre"] == source), {})
        hint = origin.get("categoria", "AUTO")
        if hint == "AUTO" and source.startswith("Revista Calibre"):
            hint = "FICCIÓN NEGROCRIMINAL"
        if hint == "AUTO" and source.startswith("ScienceDaily"):
            hint = "CRIME SCENE"
        original = old.get("titular_original") or old.get("titular", "")
        es_nve = ("nve" in old.get("etiquetas_de_deteccion", [])) or es_extremismo_nihilista(original)
        cat = category(original, hint)
        if not cat and (es_nve or es_caso_epstein(original)):
            cat = "TRUE CRIME"
        if not cat:
            return None
        if (source.startswith("Law & Crime") and old.get("id") not in correcciones
                and titular_complejo_lawcrime(original)):
            return None
        old["categoria"] = cat
        old["titular_original"] = original[:260]
        idioma = "en" if es_ingles(source, origin.get("idioma","")) else "es"
        if old.get("id") in correcciones:
            old["titular"], old["metodo_titular"] = correcciones[old["id"]], "revision_editorial"
        else:
            candidato, metodo = titulo_para_publicar(original, cat, idioma)
            # Si falla temporalmente el motor, no destruir una traducción previa válida.
            if not (idioma == "en" and metodo == "original"
                    and old.get("metodo_titular") in ("traduccion_automatica", "regla", "revision_editorial")
                    and old.get("titular") and old["titular"] != original):
                old["titular"], old["metodo_titular"] = candidato, metodo
        old["region"] = region_del_hecho(original, origin)
        old["pais"] = pais_del_hecho(original, origin)
        old["temas"] = list(dict.fromkeys(topics_of(original, cat) + (["Extremismo nihilista violento"] if es_nve else [])))
        old["expedientes"] = sorted(set(cases_of(original, watch) + (["extremismo-nihilista-violento"] if es_nve and any(c.get("id") == "extremismo-nihilista-violento" and c.get("activo", True) for c in watch) else [])))
        old["etiquetas_de_deteccion"] = ["nve"] if es_nve else []
        return old

    for month_file in sorted(folder.glob("????-??.json")):
        for raw in read_json(month_file, {}).get("noticias", []):
            old = review_old(raw)
            if old:
                stories.append(old)
    # Compatible con una instalación nueva que aún no tenga archivos históricos.
    for raw in read_json(ROOT / "data/noticias.json", {}).get("noticias", []):
        old = review_old(raw)
        if old and not any(x["id"] == old["id"] for x in stories):
            stories.append(old)
    # Dos RSS pueden contener exactamente la misma noticia pero regiones distintas;
    # unificar por ID antes de recopilar, sin borrar sus fuentes ni su hemeroteca.
    unicas, por_id = [], {}
    for noticia in stories:
        anterior = por_id.get(noticia["id"])
        if anterior is None:
            por_id[noticia["id"]] = noticia
            unicas.append(noticia)
        else:
            urls = {f["url"] for f in anterior.get("fuentes", [])}
            for fuente in noticia.get("fuentes", []):
                if fuente["url"] not in urls:
                    anterior["fuentes"].append(fuente)
                    urls.add(fuente["url"])
            anterior["temas"] = sorted(set(anterior.get("temas", [])) | set(noticia.get("temas", [])))
            anterior["expedientes"] = sorted(set(anterior.get("expedientes", [])) | set(noticia.get("expedientes", [])))
            anterior["actualizado"] = max(anterior.get("actualizado", anterior["fecha"]), noticia.get("actualizado", noticia["fecha"]))
            if anterior.get("region") == "MUNDO" and noticia.get("region") not in ("MUNDO", None):
                anterior["region"] = noticia["region"]
    stories = unicas
    success = found = new_count = 0
    for f in feeds:
        if not f.get("activo", True):
            continue
        if f.get("tipo_fuente") == "editorial":
            continue  # Los catálogos editoriales no son noticia automática.
        if politica_acceso.get("bloquear_fuentes_con_suscripcion_frecuente") and prioridad_fuente({"url": f["url"]}, politica_acceso) == 2:
            print(f"OMITIDO POR SUSCRIPCION: {f['nombre']}")
            continue
        try:
            items = rss_items(fetch(f["url"]))
            success += 1
            count = 0
            for article in items:
                story = make_story(article, f, watch, correcciones, excluidas)
                if story:
                    found += 1
                    if merge_into(stories, story):
                        new_count += 1
                    count += 1
            print(f"OK {f['nombre']}: {len(items)} entradas, {count} pertinentes")
        except Exception as exc:
            print(f"AVISO {f['nombre']}: {type(exc).__name__}: {exc}", file=sys.stderr)
    if success == 0:
        print("ERROR: ninguna fuente respondió. Se mantienen intactos los JSON.", file=sys.stderr)
        sys.exit(1)
    stories, fusionadas = consolidar_repetidas(stories)
    print(f"DEDUPLICACION: {fusionadas} fichas automaticas agrupadas con sus fuentes")
    retencion = read_json(ROOT / "config/retencion.json", {})
    max_ordinary = retencion.get("max_true_crime_ordinarias", DEFAULT_MAX_TRUE_CRIME_ORDINARY)
    before_retention = len(stories)
    stories, removed = limitar_true_crime(stories, max_ordinary)
    protected = sum(n.get("categoria") == "TRUE CRIME" and
                    (bool(n.get("expedientes")) or n.get("conservar") is True) for n in stories)
    print(f"RETENCION: maximo {max_ordinary} True Crime ordinarias; "
          f"{removed} retiradas de {before_retention}; "
          f"{protected} True Crime protegidas; "
          f"{sum(n.get('categoria') != 'TRUE CRIME' for n in stories)} noticias de otras secciones intactas")
    for noticia in stories:
        ordenar_fuentes(noticia, politica_acceso)
    stories.sort(key=lambda s: (s["fecha"], s["id"]), reverse=True)
    cutoff = NOW - timedelta(days=DAYS_KEEP_FRONTPAGE)
    current = seleccionar_portada(stories, cutoff)
    now_str = NOW.isoformat(timespec="seconds")
    current_doc = {"actualizado": now_str, "total": len(current), "noticias": current}
    # Evitar commits inútiles cuando no aparecen noticias nuevas.
    previous = read_json(ROOT / "data/noticias.json", {})
    if previous.get("noticias", []) != current or previous.get("total") != len(current):
        write_json(ROOT / "data/noticias.json", current_doc)
    months = {}
    for story in stories:
        month = story["fecha"][:7]
        months.setdefault(month, []).append(story)
    manifest = []
    for month, items in sorted(months.items(), reverse=True):
        path = folder / (month + ".json")
        month_doc = {"mes": month, "total": len(items), "noticias": items}
        if read_json(path, None) != month_doc:
            write_json(path, month_doc)
        manifest.append({"mes": month, "total": len(items), "expedientes": sorted({c for s in items for c in s["expedientes"]}), "temas": sorted({t for s in items for t in s["temas"]}), "regiones": sorted({story_region(s) for s in items}), "paises": sorted({s["pais"] for s in items if s.get("pais")})})
    # Retirar archivos mensuales vacíos; si no, el siguiente proceso volvería
    # a importar las noticias purgadas desde el archivo persistente.
    for old_month in folder.glob("????-??.json"):
        if old_month.stem not in months:
            old_month.unlink()
    manifest_doc = {"meses": manifest}
    if read_json(folder / "indice.json", None) != manifest_doc:
        write_json(folder / "indice.json", manifest_doc)
    print(f"FINAL: {success} RSS accesibles; {found} artículos pertinentes; {new_count} nuevas fichas; {len(stories)} noticias archivadas")


if __name__ == "__main__":
    main()
