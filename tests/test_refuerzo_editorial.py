"""Pruebas de ampliación editorial y territorial de La Gaceta Negra."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import actualizar as g


class TestRefuerzo(unittest.TestCase):
    def test_timos_y_suplantaciones(self):
        self.assertEqual(g.category("Detenido por una estafa mediante smishing bancario", "AUTO"), "TRUE CRIME")
        temas = g.topics_of("Detenido por una estafa de smishing bancario", "TRUE CRIME")
        self.assertIn("Estafas y fraudes", temas)
        self.assertIn("Timos y suplantaciones", temas)
        self.assertIn("Ciberdelincuencia", temas)

    def test_criminologia_y_forense(self):
        self.assertEqual(g.category("Publican una investigación criminológica sobre reincidencia", "AUTO"), "CRIME SCENE")
        temas = g.topics_of("La investigación criminológica analiza reincidencia y victimología", "CRIME SCENE")
        self.assertIn("Criminología", temas)
        self.assertIn("Criminalística", temas)
        self.assertIsNone(g.category("Un estudio de ADN sobre algas y hámster", "CRIME SCENE"))

    def test_literatura_en_ingles_sin_resenas_rutinarias(self):
        self.assertTrue(g.es_noticia_negrocriminal("The Dagger Awards 2026 shortlist announced"))
        self.assertTrue(g.es_noticia_negrocriminal("New crime novel by a celebrated author"))
        self.assertFalse(g.es_noticia_negrocriminal("Review: a mystery novel from last year"))
        self.assertFalse(g.es_noticia_negrocriminal("Ten books to read this winter"))

    def test_pais_de_suceso_no_del_periodico(self):
        self.assertEqual(g.pais_del_hecho("Detienen a tres personas en Londres"), "REINO UNIDO")
        self.assertEqual(g.pais_del_hecho("La policía investiga un fraude en México"), "MÉXICO")
        self.assertIsNone(g.pais_del_hecho("Operación policial entre China y Rusia"))
        self.assertIsNone(g.pais_del_hecho("Investigan un delito", {"pais_fuente": "RUSIA"}))
        self.assertEqual(g.pais_del_hecho("Investigan una estafa", {"pais_fuente": "ESTADOS UNIDOS", "ambito_nacional": True}), "ESTADOS UNIDOS")

    def test_fuentes_validas(self):
        cfg = json.loads((Path(__file__).resolve().parents[1] / "config/fuentes.json").read_text(encoding="utf-8"))
        self.assertEqual(len({x["url"] for x in cfg}), len(cfg))
        self.assertTrue(all(x.get("idioma") in ("es", "en") for x in cfg if x.get("activo")))
        self.assertFalse(any(x.get("tipo_fuente") == "editorial" and x.get("activo") for x in cfg))
        self.assertTrue(any(x["nombre"].startswith("NIST") and x.get("tematica_verificada") for x in cfg))
        self.assertTrue(any(x["nombre"].startswith("FTC") and x.get("solo_timos") for x in cfg))


    def test_feed_oficial_comparte_seguimientos_sin_mezclar_asuntos(self):
        from datetime import datetime, timezone
        from email.utils import format_datetime
        feed={"nombre":"Departamento de Justicia EE. UU. — Expedientes",
              "categoria":"AUTO","region":"ESTADOS UNIDOS","idioma":"es",
              "solo_expedientes":["extremismo-nihilista-violento","caso-epstein"]}
        cfg=[{"id":"caso-epstein","detector":"epstein","activo":True},
             {"id":"extremismo-nihilista-violento","tipo":"tematico","detector":"nve","activo":True}]
        def story(title):
            return {"title":title,"url":"https://example.org/documento",
                    "date":format_datetime(datetime.now(timezone.utc)),
                    "summary":"","outlet":""}
        self.assertIn("caso-epstein",g.make_story(story("Epstein files published by Justice Department"),feed,cfg)["expedientes"])
        self.assertIsNone(g.make_story(story("El Departamento de Justicia publica un informe meteorológico"),feed,cfg))

    def test_timo_no_es_ultimo_intimo_centimos(self):
        for title in (
            "La gasolina ahorra varios céntimos por litro",
            "En el último acto electoral hubo un discurso",
            "La pareja comparte un momento íntimo",
            "Malograr lo legítimo por abuso institucional",
        ):
            with self.subTest(title=title):
                self.assertIsNone(g.category(title, "AUTO"))
        self.assertEqual(g.category("Detenido por un timo bancario", "AUTO"), "TRUE CRIME")
        self.assertIn("Timos y suplantaciones", g.topics_of("Detenido por un timo bancario", "TRUE CRIME"))

    def test_portada_diversidad_sin_borrar_hemeroteca(self):
        from datetime import datetime, timezone, timedelta
        stamp=datetime.now(timezone.utc)
        base=stamp.replace(hour=12,minute=0,second=0,microsecond=0)
        stories=[]
        for medium in ("Infobae — RSS","El Debate — Portada","BBC News","20minutos"):
            for i in range(8):
                stories.append({"id":medium+str(i),"medio_titular":medium,
                                "fecha":(base-timedelta(minutes=i)).isoformat()})
        from operator import itemgetter
        stories.sort(key=itemgetter("fecha"),reverse=True)
        final=g.seleccionar_portada(stories, stamp-timedelta(days=2), max_medio_dia=3,
                                    ventana_equilibrio=10,max_medio_ventana=3)
        self.assertEqual(len(stories), 32)
        self.assertEqual(len(final), 12)
        self.assertEqual(len(set(x["medio_titular"] for x in final[:10])),4)
        from collections import Counter
        self.assertLessEqual(max(Counter(x["medio_titular"] for x in final[:10]).values()),3)


    def test_ventana_extendida_solo_especializadas(self):
        from datetime import datetime, timezone, timedelta
        from email.utils import format_datetime
        from unittest.mock import patch
        dt=datetime.now(timezone.utc)-timedelta(days=43)
        def item(title):
            return {"title":title,"url":"https://example.org/actualidad-negra","date":format_datetime(dt),
                    "summary":"","outlet":""}
        with patch.object(g,"titulo_para_publicar",return_value=("Premios de novela negra","revision_editorial")):
            specialized={"nombre":"Festival Noir","categoria":"FICCIÓN NEGROCRIMINAL",
                         "region":"ESPAÑA","idioma":"es","solo_noticias_genero":True}
            self.assertIsNotNone(g.make_story(item("Festival de novela negra anuncia finalistas"),specialized,[]))
            general={"nombre":"Diario genérico","categoria":"AUTO","region":"ESPAÑA","idioma":"es"}
            self.assertIsNone(g.make_story(item("Detenido por asesinato en Madrid"),general,[]))
        self.assertEqual(g.DAYS_ACCEPT_FEED,15)
        self.assertGreaterEqual(g.DAYS_ACCEPT_SPECIALIZED,60)


    def test_retencion_true_crime_750_y_expedientes(self):
        from datetime import datetime, timezone, timedelta
        base = datetime(2026, 12, 27, tzinfo=timezone.utc)
        ordinary = [{"id": f"t-{i:04d}", "fecha": (base - timedelta(hours=i)).isoformat(),
                     "categoria": "TRUE CRIME", "expedientes": []} for i in range(780)]
        fiction = [{"id": f"fiction-{i}", "fecha": (base-timedelta(days=1000+i)).isoformat(),
                    "categoria": "FICCIÓN NEGROCRIMINAL", "expedientes": []} for i in range(7)]
        forensic = [{"id": f"forensic-{i}", "fecha": (base-timedelta(days=1500+i)).isoformat(),
                     "categoria": "CRIME SCENE", "expedientes": []} for i in range(8)]
        protected = [{"id": "epstein-1996", "fecha": "1996-09-01T00:00:00+00:00",
                      "categoria": "TRUE CRIME", "expedientes": ["caso-epstein"]},
                     {"id": "manual-protected", "fecha": "2010-01-01T00:00:00+00:00",
                      "categoria": "TRUE CRIME", "expedientes": [], "conservar": True}]
        before = ordinary + protected + fiction + forensic
        after, removed = g.limitar_true_crime(before, 750)
        self.assertEqual(removed, 30)
        self.assertEqual(len([s for s in after if s["categoria"] == "TRUE CRIME"
                               and not s.get("expedientes") and s.get("conservar") is not True]), 750)
        self.assertEqual(len([s for s in after if s["categoria"] == "CRIME SCENE"]), 8)
        self.assertEqual(len([s for s in after if s["categoria"] == "FICCIÓN NEGROCRIMINAL"]), 7)
        self.assertIn("epstein-1996", {s["id"] for s in after})
        self.assertIn("manual-protected", {s["id"] for s in after})
        self.assertNotIn("t-0779", {s["id"] for s in after})
        again, removed_again = g.limitar_true_crime(after, 750)
        self.assertEqual(removed_again, 0)
        self.assertEqual(len(again), len(after))
        self.assertEqual(len(before), 797) # el listado original permanece intacto

    def test_politica_retencion_configurada(self):
        cfg = json.loads((Path(__file__).resolve().parents[1] /
                          "config/retencion.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["max_true_crime_ordinarias"], 750)
        self.assertTrue(cfg["expedientes_siempre_protegidos"])
        self.assertTrue(cfg["conservar_marcados_manualmente"])
        self.assertFalse(cfg["limitar_crime_scene"])
        self.assertFalse(cfg["limitar_ficcion_negrocriminal"])


    def test_descartar_falsos_crime_scene_y_publicidad(self):
        for titulo in (
            "Unas monedas galas y restos humanos en un santuario de hace 2000 años",
            "Hallan restos humanos del surfista atacado por un tiburón",
            "UPCOMING WEBINAR: forensic mobile tools",
            "Belkasoft lanza DVR X para vídeo forense",
            "El actor de Harry Potter, como narcotraficante",
            "Al menos nueve muertos en una estampida antes del concierto",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(g.category(titulo, "AUTO"))
        self.assertEqual(g.category("Las huellas dactilares forenses permiten identificar un homicida", "AUTO"), "CRIME SCENE")
        self.assertEqual(g.category("Finaliza el rodaje de la película sobre el asesinato de Miguel Ángel Blanco", "AUTO"),
                         "FICCIÓN NEGROCRIMINAL")
        self.assertTrue(g.es_pieza_formativa_o_promocional("https://x.com/webinars/curso", "Investigación forense"))

    def test_localizacion_conservadora_y_paises_latam(self):
        self.assertEqual(g.pais_del_hecho("Detenidos por un fraude en Caracas, Venezuela"), "VENEZUELA")
        self.assertEqual(g.region_del_hecho("Detenidos por fraude en Caracas, Venezuela"), "MUNDO")
        self.assertEqual(g.pais_del_hecho("Asesinato en Montevideo, Uruguay"), "URUGUAY")
        self.assertEqual(g.pais_del_hecho("Policía investiga un homicidio en Valencia, Venezuela"), "VENEZUELA")
        self.assertIsNone(g.pais_del_hecho("Operación en Perú, Colombia y Ecuador"))
        self.assertIsNone(g.pais_del_hecho("Operación policial", {"pais_fuente":"RUSIA"}))
        self.assertEqual(g.region_del_hecho("Homicidio en Londres, Reino Unido"), "EUROPA")

    def test_fusion_automaticas_preserva_fuentes_y_expedientes(self):
        a={"id":"uno","fecha":"2026-12-22T13:00:00+00:00","actualizado":"2026-12-22T13:00:00+00:00",
           "categoria":"TRUE CRIME","region":"ESPAÑA","pais":"ESPAÑA","medio_titular":"Diario A",
           "titular":"Red.es sufre un ciberataque y no hay filtración de datos personales",
           "titular_original":"Red.es sufre un ciberataque y no hay filtración de datos personales",
           "temas":["Ciberdelincuencia"],"expedientes":[],
           "fuentes":[{"medio":"Diario A","url":"https://a.org/1","fecha":"2026-12-22T13:00:00+00:00"}]}
        b={**a,"id":"dos","medio_titular":"Diario B",
           "titular_original":"Red.es sufre un ciberataque pero niega filtración de datos personales",
           "titular":"Red.es sufre un ciberataque pero niega filtración de datos personales",
           "fuentes":[{"medio":"Diario B","url":"https://b.org/2","fecha":"2026-12-22T13:30:00+00:00"}]}
        cleaned, count=g.consolidar_repetidas([a,b])
        self.assertEqual(count,1)
        self.assertEqual(len(cleaned),1)
        self.assertEqual(len(cleaned[0]["fuentes"]),2)
        b_manual={**b,"origen":"hemeroteca_manual"}
        cleaned, count=g.consolidar_repetidas([a,b_manual])
        self.assertEqual(count,0)
        self.assertEqual(len(cleaned),2)

    def test_filtrar_presentaciones_rutinarias(self):
        self.assertFalse(g.es_noticia_ficcion_de_actualidad("Presentación de una novela negra en la biblioteca"))
        self.assertTrue(g.es_noticia_ficcion_de_actualidad("Premio de novela negra: finalistas anunciados"))


    def test_miniserie_criminal_y_boletin_en_vivo(self):
        self.assertEqual(g.category(
            "Netflix confirma estreno de nueva miniserie sobre el asesino",
            "AUTO"), "FICCIÓN NEGROCRIMINAL")
        self.assertIsNone(g.category(
            "EN VIVO | Seguridad, crimen y narcotráfico en México hoy 27 diciembre",
            "AUTO"))
        self.assertIsNone(g.category(
            "Guía para proteger a mayores de posibles fraudes", "AUTO"))

    def test_crime_scene_visible_un_ano_sin_alterar_true_crime(self):
        from datetime import timedelta
        base = g.NOW
        def noticia(ident, cat, dias):
            fecha = (base - timedelta(days=dias)).isoformat()
            return {"id":ident,"titular":ident,"categoria":cat,"fecha":fecha,
                    "medio_titular":"Fuente " + ident,"fuentes":[{"medio":"Fuente " + ident,"url":"https://example.org/" + ident}]}
        ejemplos = [
            noticia("forense-octubre", "CRIME SCENE", 66),
            noticia("forense-antiguo", "CRIME SCENE", 355),
            noticia("forense-caducado", "CRIME SCENE", 390),
            noticia("suceso-octubre", "TRUE CRIME", 66),
            noticia("suceso-actual", "TRUE CRIME", 5),
            noticia("ficcion-antigua", "FICCIÓN NEGROCRIMINAL", 66),
        ]
        salida = g.seleccionar_portada(ejemplos, base - timedelta(days=60))
        ids = {x["id"] for x in salida}
        self.assertIn("forense-octubre", ids)
        self.assertIn("forense-antiguo", ids)
        self.assertIn("suceso-actual", ids)
        self.assertNotIn("forense-caducado", ids)
        self.assertNotIn("suceso-octubre", ids)
        self.assertNotIn("ficcion-antigua", ids)
        self.assertEqual(len(ejemplos), 6)

    def test_detector_epstein(self):
        from detectar_epstein import coincide
        self.assertTrue(coincide("Jeffrey Epstein files released by US Justice Department"))
        self.assertTrue(coincide("Ghislaine Maxwell appeal rejected by federal court"))
        self.assertTrue(coincide("Virginia Giuffre lawsuit in sex trafficking case"))
        self.assertFalse(coincide("Scientists study Epstein-Barr virus in children"))
        self.assertFalse(coincide("Jeffrey Epstein-inspired thriller novel"))
        self.assertFalse(coincide("Prince Andrew attends charity event"))
        from datetime import datetime, timezone
        from email.utils import format_datetime
        cfg=[{"id":"caso-epstein","tipo":"caso","detector":"epstein","activo":True}]
        self.assertIn("caso-epstein", g.cases_of("Epstein files published by Justice Department",cfg))
        self.assertEqual(g.cases_of("Epstein-Barr virus discovery",cfg),[])
        item={"title":"Epstein files published by Justice Department",
              "url":"https://example.org/epstein-files",
              "date":format_datetime(datetime.now(timezone.utc)),
              "summary":"","outlet":""}
        feed={"nombre":"Fuente de prueba","categoria":"AUTO","region":"MUNDO","idioma":"es","solo_expediente":"caso-epstein"}
        noticia=g.make_story(item,feed,cfg)
        self.assertIsNotNone(noticia)
        self.assertEqual(noticia["categoria"],"TRUE CRIME")
        self.assertEqual(noticia["expedientes"],["caso-epstein"])

    def test_exclusiones_persistentes(self):
        cfg=json.loads((Path(__file__).resolve().parents[1]/"config/noticias_excluidas.json").read_text(encoding="utf-8"))
        ids={x["id"] for x in cfg["noticias"]}
        self.assertIn("cd85adcfa73e12b2", ids)
        self.assertIn("e41f91d600397179", ids)


if __name__ == "__main__":
    unittest.main()
