"""Lo que enseña el informe de un análisis: textos fijos en dos idiomas y dibujos.

Aquí no se llama a la IA. Las posiciones de los gráficos se calculan para que la plantilla solo
las escriba: la política de seguridad de la página no admite estilos en línea.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from . import agents, assays, brief, geology, prospects, valuation, venture
from .contrast import Contrast
from .market import Spot
from .models import Analysis

MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)
METALS_EN = {
    "Oro": "Gold", "Plata": "Silver", "Cobre": "Copper", "Zinc": "Zinc", "Plomo": "Lead",
    "Hierro": "Iron", "Níquel": "Nickel", "Uranio": "Uranium", "Litio": "Lithium",
    "Cobalto": "Cobalt", "Molibdeno": "Molybdenum", "Tierras raras": "Rare earths",
    "Metales raros": "Rare metals", "Platino y paladio": "Platinum and palladium",
    "Antimonio": "Antimony", "Wolframio": "Tungsten", "Carbón": "Coal",
    "Titanio y circonio": "Titanium and zirconium", "Otros metales": "Other metals",
    "Fertilizantes": "Fertilisers", "Grafeno": "Graphene",
    "Petróleo": "Oil", "Gas natural": "Natural gas",
}

TEXTS: dict[str, dict[str, str]] = {
    "es": {
        "analysis": "Análisis del", "worth": "Lo que vale frente a lo que cuesta",
        "price": "Precio de la acción", "base_value": "Valor en el caso base",
        "prudente": "Prudente", "base": "Base", "favorable": "Favorable",
        "price_mark": "Precio:", "use": "Qué hacer con esto:",
        "no_value": "No hay valoración",
        "no_value_why": "El programa no puede calcular los tres escenarios con estos supuestos, "
                        "así que no se da ninguna conclusión sobre el precio.",
        "dinero": "¿Genera dinero?", "pagos": "¿Puede pagar lo que debe?",
        "duracion": "¿Cuánto durará?", "barata": "¿Está barata?",
        "pro": "A favor", "con": "En contra", "projects": "Qué tiene y qué está contado",
        "project": "Proyecto", "status": "Situación", "documents": "Lo que dicen los documentos",
        "counted": "¿En el valor?", "sí": "Sí", "en parte": "En parte", "no": "No",
        "dates": "Próximas fechas", "missing": "Lo que falta por saber",
        "risks": "Riesgos, por prioridad", "risk": "Riesgo", "chance": "Probabilidad",
        "impact": "Impacto", "signal": "Señal de alarma",
        "alta": "Alta", "media": "Media", "baja": "Baja", "alto": "Alto", "medio": "Medio",
        "bajo": "Bajo",
        "hecho": "Dato", "estimación": "Estimación", "opinión": "Opinión", "calc": "Cálculo",
        "unbacked": "Sin cifra que lo respalde", "doubt": "Sin comprobar:",
        "hecho_why": "está en un documento de la compañía.",
        "estimación_why": "la calcula la IA a partir de esos datos.",
        "opinión_why": "es un juicio de la IA.",
        "calc_why": "lo hace el programa con los supuestos del análisis.",
        "disclaimer": "Es una ayuda para decidir, no una recomendación.",
        "own": "Este análisis usa supuestos o instrucciones que fijó quien lo pidió. Los números "
        "están en el informe completo.",
        "sources": "Fuentes:", "app_detail": "El detalle, los supuestos y las citas están en la "
                                             "aplicación.",
        "invented": "Ejemplo inventado: ni la compañía, ni sus cifras, ni sus documentos son "
                    "reales.",
        "untranslated": "textos se han dejado en el idioma original porque su traducción "
                        "cambiaba una cifra.",
        "old": "El valor se ha recalculado después de escribir estos textos.",
        "metal": "Precio del metal", "unit": "USD por unidad",
        "cheap": "Sí, en el caso base", "near": "Cerca de su valor", "dear": "No, en el caso base",
        "dearest": "No, ni en el favorable", "no_answer": "Sin respuesta",
        "cheap_why": "El caso base vale un {gap} % más que el precio.",
        "near_why": "El caso base se aparta un {gap} % del precio.",
        "dear_why": "El caso base vale un {gap} % menos que el precio.",
        "dearest_why": "El precio supera el valor de los tres escenarios.",
        "negative_why": "En el caso base, las deudas y los gastos superan lo que vale el negocio.",
        "no_answer_why": "No hay valoración con la que comparar el precio.",
        "value_short": "Valor base", "price_short": "Precio",
        "implied": "Para igualar el precio, el metal tendría que estar a {p} USD",
        "implied_none": "Ningún precio razonable del metal iguala el precio de la acción",
        "with": "Con estos supuestos vale", "per_share": "por acción.",
        "checks": "Lo que pone a prueba este valor",
        "checks_why": "Nada de esto está sumado al valor de arriba.",
        "check": "Contraste", "each": "Por acción", "means": "Qué significa",
        "market": "Con el precio de hoy",
        "market_why": "{name} a {p} {unit}, en vez de {used}. {when}, {source}.",
        "daily": "Precio del {day}", "monthly": "Media del mes de {day}",
        "published": "Frente a lo que publica la compañía",
        "published_why": "Publica {theirs} millones de USD{taxes}. Con su precio y su rentabilidad "
                         "exigida, nuestras cuentas dan {same}; con los nuestros, {ours}.",
        "before_tax": " antes de impuestos",
        "far": "Nos alejamos un {gap} %: mira el motivo antes de fiarte del valor.",
        "low_rate": "Con la rentabilidad habitual en oro y plata",
        "low_rate_why": "Exigiendo un {low} % al año, como muchos estudios de estos metales, en "
                        "vez de un {used} %. La bolsa suele pagarlos más caros.",
        "start": "Cuando empiece a producir",
        "start_why": "El proyecto valdría {then} millones de USD ese día, frente a {today} hoy, si "
                     "se cumplen los supuestos.",
        "back": "La inversión se recuperaría en {back} años de producción.",
        "no_back": "La inversión no se recupera.",
        "aside": "Sin contar: {name}",
        "aside_why": "Valdría {worth} millones de USD si sale bien, con un {chance} % de "
                     "probabilidad.",
        "plan": "Si cumple su plan entero",
        "plan_why": "En {years} años ganaría {flow} millones de USD al año y se pagarían {times} "
                    "veces. Con un {chance} % de probabilidad, y el caso base si falla, vale "
                    "{weighted}. No resta {closure} por acción de abandono que quedaría por pagar.",
        "multiple": "Por múltiplos",
        "multiple_why": "Hoy se paga {paid} veces el flujo del próximo año, con la deuda.",
        "multiple_peers": "Las compañías parecidas, según los documentos, {times} veces.",
        "prices": "Los precios de cada año en el caso base", "year": "Año", "onwards": "y después",
        "oil": "Petróleo, USD por barril", "gas_usd": "Gas, USD por mil pies cúbicos",
        "gas_eur": "Gas, €/MWh",
        "gas_table": "Valor por acción según el precio del gas",
        "gas_table_why": "El mismo precio todos los años, sin mover el petróleo.",
        "gas_now": "El gas europeo está a {p} €/MWh. {when}, {source}.",
    },
    "en": {
        "analysis": "Analysis of", "worth": "What it is worth against what it costs",
        "price": "Share price", "base_value": "Value in the base case",
        "prudente": "Cautious", "base": "Base", "favorable": "Favourable",
        "price_mark": "Price:", "use": "What to do with this:",
        "no_value": "There is no valuation",
        "no_value_why": "The program cannot calculate the three scenarios on these assumptions, "
                        "so no conclusion is drawn about the price.",
        "dinero": "Does it make money?", "pagos": "Can it pay what it owes?",
        "duracion": "How long will it last?", "barata": "Is it cheap?",
        "pro": "In favour", "con": "Against", "projects": "What it owns and what is counted",
        "project": "Project", "status": "Status", "documents": "What the documents say",
        "counted": "In the value?", "sí": "Yes", "en parte": "Partly", "no": "No",
        "dates": "Dates ahead", "missing": "What we still do not know",
        "risks": "Risks, by priority", "risk": "Risk", "chance": "Likelihood",
        "impact": "Impact", "signal": "Warning sign",
        "alta": "High", "media": "Medium", "baja": "Low", "alto": "High", "medio": "Medium",
        "bajo": "Low",
        "hecho": "Fact", "estimación": "Estimate", "opinión": "Opinion", "calc": "Calculation",
        "unbacked": "No figure to support it", "doubt": "Not verified:",
        "hecho_why": "appears in a company document.",
        "estimación_why": "is worked out by the AI from those facts.",
        "opinión_why": "is a judgement by the AI.",
        "calc_why": "is done by the program with the assumptions of the analysis.",
        "disclaimer": "This is an aid to a decision, not a recommendation.",
        "own": "This analysis uses assumptions or instructions set by the person who asked for "
        "it. The figures are in the full report.",
        "sources": "Sources:", "app_detail": "The detail, assumptions and quotations are in the "
                                             "application.",
        "invented": "Made-up example: the company, its figures and its documents are not real.",
        "untranslated": "texts were left in the original language because their translation "
                        "changed a figure.",
        "old": "The value has been recalculated since these texts were written.",
        "metal": "Metal price", "unit": "USD per unit",
        "cheap": "Yes, in the base case", "near": "Close to its value",
        "dear": "No, in the base case", "dearest": "No, not even at best",
        "no_answer": "No answer",
        "cheap_why": "The base case is worth {gap}% more than the price.",
        "near_why": "The base case is {gap}% away from the price.",
        "dear_why": "The base case is worth {gap}% less than the price.",
        "dearest_why": "The price is above the value in all three scenarios.",
        "negative_why": "In the base case, debts and overheads exceed what the business is worth.",
        "no_answer_why": "There is no valuation to compare the price with.",
        "value_short": "Base value", "price_short": "Price",
        "implied": "To match the price, the metal would have to be at {p} USD",
        "implied_none": "No reasonable metal price matches the share price",
        "with": "On these assumptions it is worth", "per_share": "per share.",
        "checks": "What puts this value to the test",
        "checks_why": "None of this is added to the value above.",
        "check": "Check", "each": "Per share", "means": "What it means",
        "market": "At today's price",
        "market_why": "{name} at {p} {unit}, instead of {used}. {when}, {source}.",
        "daily": "Price on {day}", "monthly": "Average for the month of {day}",
        "published": "Against what the company publishes",
        "published_why": "It publishes {theirs} million USD{taxes}. At its price and required "
                         "return, our calculation gives {same}; at ours, {ours}.",
        "before_tax": " before tax",
        "far": "We are {gap}% away: check the reason before relying on the value.",
        "low_rate": "At the usual return for gold and silver",
        "low_rate_why": "Requiring {low}% a year, as many studies of these metals do, instead of "
                        "{used}%. The market usually pays more for them.",
        "start": "When it starts producing",
        "start_why": "The project would be worth {then} million USD that day, against {today} "
                     "today, if the assumptions hold.",
        "back": "The investment would be recovered in {back} years of production.",
        "no_back": "The investment is not recovered.",
        "aside": "Not counted: {name}",
        "aside_why": "It would be worth {worth} million USD if it works, with a {chance}% chance.",
        "plan": "If it delivers its whole plan",
        "plan_why": "In {years} years it would make {flow} million USD a year, valued at {times} "
                    "times. With a {chance}% chance, and the base case otherwise, it is worth "
                    "{weighted}. It leaves out {closure} per share of closure still to be paid.",
        "multiple": "By multiples",
        "multiple_why": "The price is {paid} times next year's cash flow, debt included.",
        "multiple_peers": "Similar companies, according to the documents, {times} times.",
        "prices": "Prices by year in the base case", "year": "Year", "onwards": "and after",
        "oil": "Oil, USD per barrel", "gas_usd": "Gas, USD per thousand cubic feet",
        "gas_eur": "Gas, €/MWh",
        "gas_table": "Value per share by gas price",
        "gas_table_why": "The same price every year, with oil unchanged.",
        "gas_now": "European gas is at {p} €/MWh. {when}, {source}.",
    },
}


# En una petrolera, el precio es el de su mezcla de petróleo y gas.
OIL_TEXTS: dict[str, dict[str, str]] = {
    "es": {
        "metal": "Precio por barril equivalente",
        "implied": "Para igualar el precio, el barril equivalente tendría que estar a {p} USD",
        "implied_none": "Ningún precio razonable del petróleo y el gas iguala el de la acción",
        "projects": "Qué activos tiene y qué está contado", "project": "Activo",
    },
    "en": {
        "metal": "Price per barrel of oil equivalent",
        "implied": "To match the price, a barrel of oil equivalent would have to be at {p} USD",
        "implied_none": "No reasonable oil and gas price matches the share price",
        "projects": "What assets it owns and what is counted", "project": "Asset",
    },
}


GEOLOGY: dict[str, dict[str, str]] = {
    "es": {
        "title": "Sondeos y geología", "deposit": "Qué yacimiento parece",
        "fits": "Lo que encaja", "clashes": "Lo que no encaja",
        "unproven": "Lo que falta por probar",
        "key_hole": "El sondeo que más cambiaría la opinión",
        "model": "De los {n} yacimientos de este tipo que reunió el USGS, la mitad supera {mt} "
                 "y {grades}.",
        "model_mean": "De los {n} yacimientos de este tipo que reunió el USGS, la mitad supera "
                      "{mt}. Su ley media es {grades}.",
        "millions": "los {n} millones de toneladas", "tonnes": "las {n} toneladas",
        "model_old": " Son datos de 1986, muchos de minas antiguas: hoy se explotan leyes más "
                     "bajas y tamaños mayores.",
        "model_name": "Comparado con: {name}.", "and": " y ",
        "shape": "Cómo suele ser", "look": "Qué comprobar",
        "card_usgs": "La forma sale del USGS, SIR 2010-5070-Q, tabla {part}. Es lo habitual en su "
                     "clase, no lo que hay en este proyecto.",
        "card_source": "La forma sale de Ridley, «Ore Deposit Geology», 2013, apartado {part}. Es "
                       "lo habitual en su clase, no lo que hay en este proyecto.",
        "worth": "Valor del metal en la roca",
        "worth_why": "Media de los tramos: {metals}, a precios de {day}. Sin descontar lo que se "
                     "pierde al tratarlo",
        "worth_left": ". Sin contar {metals}", "worth_unit": "USD/t",
        "equal": "Todo pasado a {metal}",
        "equal_why": "Equivalente calculado con esos precios, sin pérdidas",
        "pays": "Ley que paga los costes",
        "pays_why": "{metal}, con {costs} USD/t de coste y un {recovery} % recuperado. La superan "
                    "tramos con el {over} % de los metros",
        "pays_other": "{metal}, con {costs} USD/t de coste y un {recovery} % recuperado",
        "checks": "Controles de los ensayos", "checks_why": "Se mencionan: {names}",
        "blancos": "blancos", "patrones": "patrones", "duplicados": "duplicados",
        "laboratorio": "laboratorio", "recuperación": "recuperación del testigo",
        "magnets": "Tierras raras para imanes",
        "magnets_why": "Parte del total que es neodimio, praseodimio, disprosio y terbio",
        "lithium": "Litio como carbonato", "lithium_why": "La misma ley, en carbonato de litio",
        "about": "unos {width}",
        "likely_why": "Los anchos con «unos» los calcula el programa con la inclinación publicada "
                      "de la zona. Son aproximados.",
        "converted": "La ley de {metals} se ha pasado a su óxido, que es como se vende.",
        "summed": "El total de tierras raras es la suma de los óxidos publicados; puede faltar "
                  "alguno.",
        "holes": "Pozos con resultados", "holes_why": "De {n} nombrados en los documentos",
        "average": "Ley media de los tramos",
        "average_why": "{metal}. Sin {best}, el mejor pozo: {rest}",
        "average_one": "{metal}. Todos los tramos son del mismo pozo",
        "length": "Longitud habitual", "length_why": "Medida a lo largo del pozo",
        "width": "Con ancho real publicado", "width_why": "Tramos principales",
        "spacing": "Separación entre pozos", "spacing_why": "Distancia mediana al más cercano",
        "warnings": "Qué mirar antes de fiarse de los titulares",
        "mismatch":
            "Las cifras de {pozo} no cuadran: los tramos ricos entre {a} y {b} m llevan más "
                    "metal que el tramo que los contiene. Puede ser una errata.",
        "smeared":
            "{pozo}: {largo} m a {ley} vive de sus {rico} m más ricos. El resto da {resto}.",
        "one_hole":
            "{pozo} aporta el {parte} % del metal cortado. Falta que otros pozos lo confirmen.",
        "narrow": "El ancho real de {n} tramos es menor del 70 % de la longitud publicada.",
        "no_width": "En lo leído no se dice el ancho real. La zona puede ser más estrecha que los "
                    "tramos publicados.",
        "equivalent": "Solo se publica {metal}, que mezcla metales con los precios que eligió la "
                      "compañía.",
        "eq_high":
            "En {n} tramos, el {metal} que publica la compañía supera en un {parte} % al que sale "
                   "con los precios de hoy, aunque aquí no se descuenta ninguna pérdida. Usa "
                   "precios más altos o cuenta algún metal que no da por separado.",
        "few_controls": "En lo leído no se mencionan estos controles de los ensayos: {faltan}.",
        "below": "La ley media de los tramos, {ley}, no llega a la que paga los costes, {corte}.",
        "gaps":
            "Faltan {n} números en la serie de pozos ({pozos}). Puede que estén pendientes, sin "
                "resultado o en otro documento.",
        "no_controls": "En lo leído no se explica cómo se controlaron los ensayos.",
        "no_place":
            "En lo leído no están las coordenadas y la inclinación de los pozos, así que no se "
                    "pueden dibujar.",
        "section": "Corte vertical, rumbo {angle}°",
        "section_why":
            "{n} pozos a {reach} m o menos del corte. Los dos ejes tienen la misma escala.",
        "plan": "Planta", "plan_why": "Vista desde arriba, con el norte hacia arriba.",
        "straight": "Se dibujan rectos, sin las desviaciones medidas en el pozo.",
        "low": "Por debajo de la ley media", "mid": "Hasta el doble", "high": "Más del doble",
        "trace": "Sin tramo publicado",
        "table": "Los tramos", "hole": "Pozo", "span": "De, a (m)", "metres": "Metros",
        "grade": "Ley", "true": "Ancho real (m)", "rest": "Ley del resto", "source": "Documento",
        "inner": "dentro", "all_runs": "Ver los {n} tramos comprobados",
        "best_runs": "Los tramos con más metal",
        "rest_why": "«Ley del resto» es la que queda en el tramo si se quita su parte rica.",
        "others": "También hay tramos de {metals}, que no entran en la ley media.",
        "discarded": "{n} filas se han descartado porque no se pudieron comprobar.",
        "none": "En los documentos leídos no hay resultados de sondeos.",
        "gasto": "No se leyó la tabla de sondeos para no pasar del gasto máximo por análisis.",
        "respuesta": "No se pudo leer la tabla de sondeos.",
        "apart": "Esta sección no cambia el valor por acción.",
    },
    "en": {
        "title": "Drilling and geology", "deposit": "What deposit it looks like",
        "fits": "What fits", "clashes": "What does not fit", "unproven": "What is still unproven",
        "key_hole": "The hole that would most change the view",
        "model": "Of the {n} deposits of this type compiled by the USGS, half exceed {mt} "
                 "and {grades}.",
        "model_mean": "Of the {n} deposits of this type compiled by the USGS, half exceed {mt}. "
                      "Their average grade is {grades}.",
        "millions": "{n} million tonnes", "tonnes": "{n} tonnes",
        "model_old": " These are 1986 figures, many from old mines: lower grades and larger "
                     "deposits are mined today.",
        "model_name": "Compared with: {name}.", "and": " and ",
        "shape": "What they are usually like", "look": "What to check",
        "card_usgs": "The shape comes from the USGS, SIR 2010-5070-Q, table {part}. It is what is "
                     "usual for its class, not what this project has.",
        "card_source": "The shape comes from Ridley, “Ore Deposit Geology”, 2013, section {part}. "
                       "It is what is usual for its class, not what this project has.",
        "worth": "Metal value in the rock",
        "worth_why": "Average of the intervals: {metals}, at prices from {day}. Processing losses "
                     "are not deducted",
        "worth_left": ". Not counting {metals}", "worth_unit": "USD/t",
        "equal": "All converted to {metal}",
        "equal_why": "Equivalent worked out at those prices, with no losses",
        "pays": "Grade that covers costs",
        "pays_why": "{metal}, with costs of {costs} USD/t and {recovery}% recovered. Intervals "
                    "with {over}% of the metres exceed it",
        "pays_other": "{metal}, with costs of {costs} USD/t and {recovery}% recovered",
        "checks": "Assay controls", "checks_why": "Mentioned: {names}",
        "blancos": "blanks", "patrones": "standards", "duplicados": "duplicates",
        "laboratorio": "laboratory", "recuperación": "core recovery",
        "magnets": "Magnet rare earths",
        "magnets_why": "Share of the total that is neodymium, praseodymium, dysprosium and terbium",
        "lithium": "Lithium as carbonate", "lithium_why": "The same grade, as lithium carbonate",
        "about": "about {width}",
        "likely_why": "Widths marked “about” are worked out from the published dip of the zone. "
                      "They are approximate.",
        "converted": "The grade of {metals} has been converted to its oxide, which is how it is "
                     "sold.",
        "summed": "Total rare earths is the sum of the published oxides; some may be missing.",
        "holes": "Holes with results", "holes_why": "Of {n} named in the documents",
        "average": "Average grade of intervals",
        "average_why": "{metal}. Without {best}, the best hole: {rest}",
        "average_one": "{metal}. Every interval is from the same hole",
        "length": "Typical length", "length_why": "Measured along the hole",
        "width": "With published true width", "width_why": "Main intervals",
        "spacing": "Hole spacing", "spacing_why": "Median distance to the nearest hole",
        "warnings": "What to check before trusting the headlines",
        "mismatch":
            "The figures for {pozo} do not add up: the rich intervals between {a} and {b} m "
                    "carry more metal than the interval that contains them. It may be a misprint.",
        "smeared":
            "{pozo}: {largo} m at {ley} depends on its richest {rico} m. The rest runs {resto}.",
        "one_hole":
            "{pozo} accounts for {parte}% of the metal intersected. Other holes have yet to "
                    "confirm it.",
        "narrow": "The true width of {n} intervals is less than 70% of the published length.",
        "no_width": "The documents read do not give true widths. The zone may be narrower than the "
                    "published intervals.",
        "equivalent": "Only {metal} is published, which blends metals at prices chosen by the "
                      "company.",
        "eq_high":
            "In {n} intervals, the {metal} published by the company is {parte}% above the one "
                   "obtained at today's prices, even though no losses are deducted here. It uses "
                   "higher prices or counts a metal it does not report separately.",
        "few_controls": "The documents read do not mention these assay controls: {faltan}.",
        "below":
            "The average grade of the intervals, {ley}, falls short of the one that covers costs, "
                 "{corte}.",
        "gaps":
            "{n} numbers are missing from the hole series ({pozos}). They may be pending, barren "
                "or in another document.",
        "no_controls": "The documents read do not explain how the assays were checked.",
        "no_place":
            "The documents read do not give hole coordinates and dips, so the holes cannot be "
                    "drawn.",
        "section": "Vertical section, bearing {angle}°",
        "section_why": "{n} holes within {reach} m of the section. Both axes use the same scale.",
        "plan": "Plan", "plan_why": "Seen from above, with north at the top.",
        "straight": "Holes are drawn straight, without measured deviations.",
        "low": "Below the average grade", "mid": "Up to twice", "high": "More than twice",
        "trace": "No published interval",
        "table": "The intervals", "hole": "Hole", "span": "From, to (m)", "metres": "Metres",
        "grade": "Grade", "true": "True width (m)", "rest": "Grade of the rest",
        "source": "Document",
        "inner": "within", "all_runs": "See the {n} verified intervals",
        "best_runs": "The intervals with most metal",
        "rest_why": "“Grade of the rest” is what remains in the interval without its rich part.",
        "others": "There are also intervals for {metals}, which are not part of the average grade.",
        "discarded": "{n} rows were discarded because they could not be verified.",
        "none": "The documents read contain no drilling results.",
        "gasto": "The drilling table was not read, to stay within the maximum spend per analysis.",
        "respuesta": "The drilling table could not be read.",
        "apart": "This section does not change the value per share.",
    },
}


PROSPECTS: dict[str, dict[str, str]] = {
    "es": {
        "title": "Prospecciones", "sea": "En el mar", "land": "En tierra",
        "por perforar": "Por perforar", "perforándose": "Perforándose",
        "con hidrocarburos": "Perforada, con hidrocarburos", "seco": "Perforada, seca",
        "done": "Perforada",
        "size": "Tamaño si acierta", "size_mean": "De media. El caso central es {middle}",
        "size_guess": "De media. El caso central rondaría {middle}, según nuestra estimación",
        "size_middle": "Caso central", "size_estimate": "Caso central, estimado con los extremos",
        "size_net": "Solo la parte de la compañía",
        "chance": "Probabilidad de encontrarlo", "chance_why": "Según los documentos",
        "joint": "De encontrarlo y desarrollarlo", "joint_why": "{found} por {built}",
        "risked": "Tamaño por su probabilidad",
        "risked_why": "{own} para la compañía, con el {share}",
        "risked_net": "Es la parte de la compañía", "risked_all": "De todos los socios",
        "share": "Parte de la compañía", "share_why": "Del bloque o de la prospección",
        "water": "Profundidad del mar", "depth": "Profundidad del objetivo",
        "depth_why": "Según los documentos",
        "low": "Bajo", "middle": "Central", "mean": "Media", "high": "Alto",
        "chart": "El tamaño, del caso bajo al alto",
        "chart_why": "Hay un 90 % de probabilidad de superar el caso bajo y un 10 % de superar el "
                     "alto, si hay hidrocarburos.",
        "supports": "Lo que lo apoya", "weakens": "Lo que lo debilita",
        "unproven": "Lo que falta por probar", "key": "Lo que más cambiaría la opinión",
        "warnings": "Qué mirar antes de fiarse de los titulares",
        "conflict": "Los documentos dan varias cifras de {dato}: {valores}. Aquí se usa la más "
                    "reciente.",
        "bajo": "tamaño en el caso bajo", "central": "tamaño en el caso central",
        "media": "tamaño medio", "alto": "tamaño en el caso alto",
        "exito": "la probabilidad de encontrarlo",
        "desarrollo": "la probabilidad de desarrollarlo",
        "participacion": "la parte de la compañía",
        "mean_only": "Se publica la media, pero no el caso central, que rondaría {central}: un "
                     "{parte} % menos.",
        "shape": "La media publicada, {media}, no casa con los extremos, que darían unos "
                 "{calculada}. Conviene saber cómo se calculó.",
        "mismatch": "Los tamaños no van de menor a mayor. Puede ser una errata.",
        "wide": "El caso alto es {veces} veces el bajo: se sabe muy poco del tamaño.",
        "own": "El tamaño lo ha calculado la propia compañía, no un evaluador independiente.",
        "no_author": "En lo leído no se dice quién calculó el tamaño.",
        "no_size": "En lo leído no se dice cuánto espera encontrar.",
        "no_chance": "En lo leído no hay probabilidad de acierto, así que el tamaño no se puede "
                     "ponderar.",
        "no_development": "Solo se publica la probabilidad de encontrarlo. Falta la de "
                          "desarrollarlo, que baja el resultado.",
        "slipped": "El pozo se ha retrasado {meses} meses: de {antes} a {ahora}.",
        "logs_only": "{pozo}: solo hay registros del interior del pozo. En lo leído no consta que "
                     "se haya probado cuánto fluye.",
        "instant": "{pozo}: se publica un caudal, pero no cuánto duró. No equivale a una "
                   "producción.",
        "no_share": "En lo leído no se dice qué parte es de la compañía.",
        "results": "Lo que han dado los pozos", "well": "Pozo", "layer": "Capa",
        "result": "Resultado", "how": "Cómo se midió", "source": "Documento",
        "pay": "{value} m con hidrocarburos", "registros": "Registros del pozo",
        "instantáneo": "Un instante", "prueba": "Prueba", "producción": "Producción",
        "no consta": "No consta", "hours": "{n} horas",
        "try": "Mueve lo que decide el resultado", "found": "Probabilidad de encontrarlo",
        "built": "Si lo encuentra, de desarrollarlo", "against": "Tamaño frente al publicado",
        "all_partners": "de todos los socios", "own_part": "para la compañía",
        "end": "de acabar en un desarrollo", "as_said": "Como se publica",
        "norway": "Con el error histórico noruego",
        "norway_why": "Entre 2007 y 2016, las compañías exageraron el tamaño de sus hallazgos en "
                      "Noruega: 2,1 veces en gas y 1,4 en petróleo, según la Dirección noruega de "
                      "recursos marinos. Es un aviso, no un pronóstico para otra cuenca.",
        "assumed": "Como no se publica la probabilidad de desarrollarlo, el mando empieza en el "
                   "100 %.",
        "every": "Ver los {n} datos comprobados", "what": "Dato", "value": "Valor",
        "more": "Ver otras {n} prospecciones", "more_paper": "Hay otras {n} en la aplicación.",
        "plan": "fecha prevista del pozo", "agua": "profundidad del mar",
        "profundidad": "profundidad del objetivo", "net": "parte de la compañía",
        "gross": "todos los socios",
        "metres": "Los metros se miden a lo largo del pozo: no son el espesor real.",
        "discarded": "{n} datos se han descartado porque no se pudieron comprobar.",
        "none": "En los documentos leídos no hay prospecciones con cifras.",
        "gasto": "No se leyeron las prospecciones para no pasar del gasto máximo por análisis.",
        "respuesta": "No se pudieron leer las prospecciones.",
        "apart": "Esta sección no cambia el valor por acción.",
    },
    "en": {
        "title": "Exploration prospects", "sea": "Offshore", "land": "Onshore",
        "por perforar": "Not drilled yet", "perforándose": "Being drilled",
        "con hidrocarburos": "Drilled, hydrocarbons found", "seco": "Drilled, dry",
        "done": "Drilled",
        "size": "Size if successful", "size_mean": "On average. The central case is {middle}",
        "size_guess": "On average. The central case would be about {middle}, by our estimate",
        "size_middle": "Central case", "size_estimate": "Central case, estimated from the range",
        "size_net": "Company share only",
        "chance": "Chance of finding it", "chance_why": "According to the documents",
        "joint": "Of finding and developing it", "joint_why": "{found} times {built}",
        "risked": "Size times its chance",
        "risked_why": "{own} for the company, with {share}",
        "risked_net": "This is the company share", "risked_all": "For all partners",
        "share": "Company share", "share_why": "Of the block or prospect",
        "water": "Water depth", "depth": "Target depth", "depth_why": "According to the documents",
        "low": "Low", "middle": "Central", "mean": "Mean", "high": "High",
        "chart": "Size, from the low to the high case",
        "chart_why": "There is a 90% chance of exceeding the low case and 10% of exceeding the "
                     "high one, if hydrocarbons are present.",
        "supports": "What supports it", "weakens": "What weakens it",
        "unproven": "What is still unproven", "key": "What would most change the view",
        "warnings": "What to check before trusting the headlines",
        "conflict": "The documents give several figures for {dato}: {valores}. The most recent is "
                    "used here.",
        "bajo": "the low-case size", "central": "the central-case size", "media": "the mean size",
        "alto": "the high-case size", "exito": "the chance of finding it",
        "desarrollo": "the chance of developing it", "participacion": "the company share",
        "mean_only": "The mean is published but not the central case, which would be about "
                     "{central}: {parte}% less.",
        "shape": "The published mean, {media}, does not match the range, which would give about "
                 "{calculada}. It is worth knowing how it was calculated.",
        "mismatch": "The sizes do not go from low to high. It may be a misprint.",
        "wide": "The high case is {veces} times the low one: very little is known about the size.",
        "own": "The size was calculated by the company itself, not by an independent evaluator.",
        "no_author": "The documents read do not say who calculated the size.",
        "no_size": "The documents read do not say how much it expects to find.",
        "no_chance": "The documents read give no chance of success, so the size cannot be "
                     "weighted.",
        "no_development": "Only the chance of finding it is published. The chance of developing it "
                          "is missing, and it lowers the result.",
        "slipped": "The well has slipped {meses} months: from {antes} to {ahora}.",
        "logs_only": "{pozo}: there are only logs from inside the well. The documents read do not "
                     "show that it was tested to see how much flows.",
        "instant": "{pozo}: a flow rate is published, but not how long it lasted. It is not the "
                   "same as production.",
        "no_share": "The documents read do not say what share belongs to the company.",
        "results": "What the wells delivered", "well": "Well", "layer": "Layer",
        "result": "Result", "how": "How it was measured", "source": "Document",
        "pay": "{value} m with hydrocarbons", "registros": "Well logs",
        "instantáneo": "An instant", "prueba": "Test", "producción": "Production",
        "no consta": "Not stated", "hours": "{n} hours",
        "try": "Move what decides the result", "found": "Chance of finding it",
        "built": "If found, of developing it", "against": "Size against the published one",
        "all_partners": "for all partners", "own_part": "for the company",
        "end": "of ending in a development", "as_said": "As published",
        "norway": "With the historical Norwegian error",
        "norway_why": "Between 2007 and 2016, companies overstated the size of their discoveries "
                      "in Norway: 2.1 times for gas and 1.4 for oil, according to the Norwegian "
                      "Offshore Directorate. It is a warning, not a forecast for another basin.",
        "assumed": "As the chance of developing it is not published, the slider starts at 100%.",
        "every": "See the {n} verified figures", "what": "Figure", "value": "Value",
        "more": "See {n} more prospects", "more_paper": "There are {n} more in the application.",
        "plan": "planned drilling date", "agua": "water depth", "profundidad": "target depth",
        "net": "company share", "gross": "all partners",
        "metres": "Metres are measured along the well: they are not the true thickness.",
        "discarded": "{n} figures were discarded because they could not be verified.",
        "none": "The documents read contain no prospects with figures.",
        "gasto": "Prospects were not read, to stay within the maximum spend per analysis.",
        "respuesta": "The prospects could not be read.",
        "apart": "This section does not change the value per share.",
    },
}


FUNDS: dict[str, dict[str, str]] = {
    "es": {
        "title": "El dinero que tiene y el que le falta",
        "lead": "Aún no produce ni tiene reservas aprobadas, así que no hay flujos con los que "
                "calcular un valor por acción. Esto es lo que sí se puede contar.",
        "basis": "Por qué se considera que no produce:",
        "net": "Caja menos deuda", "net_why": "Caja de {cash} y deuda de {debt}",
        "months": "Lo que dura la caja", "months_value": "{n} meses",
        "months_why": "Solo con los gastos fijos, sin pozos ni otros pagos",
        "lack": "Le falta para dos años", "lack_why": "Si llega también lo que no es seguro: {all}",
        "lack_same": "Contando lo que ya tiene firmado",
        "dilution": "Dilución si lo pide al mercado",
        "dilution_why": "Con acciones nuevas al precio de hoy",
        "paid": "Lo que se paga por las prospecciones",
        "paid_why": "Valor en bolsa de {market}, menos la caja neta",
        "barrel": "Por barril ponderado",
        "barrel_why": "Repartido entre {n} millones de barriles equivalentes, ya multiplicados por "
                      "su probabilidad",
        "warnings": "Qué significa",
        "short": "Con lo que tiene seguro no llega a dos años. Tendrá que ampliar capital, vender "
                 "parte de lo que tiene o retrasar pozos.",
        "enough": "Con lo que tiene seguro cubre los dos próximos años, si no hay sobrecostes.",
        "unknown": "No se sabe si la caja llega a dos años: hay gastos que la compañía no publica.",
        "at_least": "Al menos {n}", "not_known": "No se sabe",
        "lack_unknown": "Faltan gastos por publicar: están marcados más abajo",
        "net_unknown": "Caja de {cash}. La deuda no consta: no se ha restado nada",
        "not_stated": "No consta",
        "depends": "{hoped} dependen de permisos u otras condiciones. Si no llegan, le faltan "
                   "{sure}.",
        "below": "En bolsa vale menos que su caja neta: el mercado no paga nada por las "
                 "prospecciones o espera que la caja se gaste.",
        "barrel_note": "El precio por barril ponderado sirve para comparar con otras compañías "
                       "parecidas. No dice cuánto vale un barril sin encontrar.",
        "unbacked": "Importes que no citan ninguna cifra de los documentos: {n}. Son una "
                    "estimación o no constan.",
        "item": "Concepto", "amount": "Millones de USD", "from": "De dónde sale",
        "cash": "Caja", "debt": "Deuda", "yearly": "Gastos fijos de un año", "pays": "Debe pagar",
        "gets": "Cobrará, ya firmado", "hopes": "Cobrará si se cumple una condición",
        "no_value": "Todavía no hay valor por acción",
        "no_value_why": "Aún no produce ni tiene reservas aprobadas. Cualquier cifra sería "
                        "inventada. Más abajo están la caja y las prospecciones.",
        "no_answer_why": "Depende de si encuentra algo. Mira qué se paga por las prospecciones y "
                         "cuánto dura la caja.",
        "duracion": "¿Cuánto le dura la caja?",
    },
    "en": {
        "title": "The money it has and the money it lacks",
        "lead": "It does not produce yet and has no approved reserves, so there are no cash flows "
                "from which to calculate a value per share. This is what can be counted.",
        "basis": "Why it is treated as not producing:",
        "net": "Cash minus debt", "net_why": "Cash of {cash} and debt of {debt}",
        "months": "How long the cash lasts", "months_value": "{n} months",
        "months_why": "With fixed costs only, without wells or other payments",
        "lack": "Shortfall over two years",
        "lack_why": "If the uncertain money also arrives: {all}",
        "lack_same": "Counting what is already signed",
        "dilution": "Dilution if it asks the market",
        "dilution_why": "With new shares at today's price",
        "paid": "What is being paid for the prospects",
        "paid_why": "Market value of {market}, minus net cash",
        "barrel": "Per weighted barrel",
        "barrel_why": "Spread over {n} million barrels equivalent, already multiplied by their "
                      "chance",
        "warnings": "What it means",
        "short": "What it has for certain does not last two years. It will have to issue shares, "
                 "sell part of what it owns or delay wells.",
        "enough": "What it has for certain covers the next two years, if there are no overruns.",
        "unknown": "There is no way to tell whether the cash lasts two years: the company does not "
                   "publish some of its costs.",
        "at_least": "At least {n}", "not_known": "Not known",
        "lack_unknown": "Some costs are not published: they are marked below",
        "net_unknown": "Cash of {cash}. The debt is not stated: nothing was subtracted",
        "not_stated": "Not stated",
        "depends": "{hoped} depend on permits or other conditions. If they do not arrive, it is "
                   "short of {sure}.",
        "below": "Its market value is below its net cash: the market pays nothing for the "
                 "prospects or expects the cash to be spent.",
        "barrel_note": "The price per weighted barrel is for comparing with similar companies. It "
                       "does not say what an undiscovered barrel is worth.",
        "unbacked": "Amounts that do not cite any figure in the documents: {n}. They are an "
                    "estimate or are not stated.",
        "item": "Item", "amount": "Million USD", "from": "Where it comes from",
        "cash": "Cash", "debt": "Debt", "yearly": "Fixed costs in a year", "pays": "Must pay",
        "gets": "Will receive, already signed", "hopes": "Will receive if a condition is met",
        "no_value": "There is no value per share yet",
        "no_value_why": "It does not produce yet and has no approved reserves. Any figure would be "
                        "made up. Its cash and prospects are further down.",
        "no_answer_why": "It depends on whether it finds anything. Look at what is being paid for "
                         "the prospects and how long the cash lasts.",
        "duracion": "How long will the cash last?",
    },
}


# Lo que cambia en una minera que solo explora.
EXPLORER: dict[str, dict[str, str]] = {
    "es": {
        "lead": "No tiene una mina ni un estudio económico, así que no hay flujos con los que "
                "calcular un valor por acción. Esto es lo que sí se puede contar.",
        "basis": "Por qué se considera que solo explora:",
        "months_why": "Solo con los gastos fijos, sin sondeos ni otros pagos",
        "paid": "Lo que se paga por los proyectos",
        "short": "Con lo que tiene seguro no llega a dos años. Tendrá que ampliar capital, vender "
                 "parte de lo que tiene o retrasar sondeos.",
        "below": "En bolsa vale menos que su caja neta: el mercado no paga nada por los proyectos "
                 "o espera que la caja se gaste.",
        "no_value_why": "No tiene mina ni estudio económico con los que calcularlo. Más "
                        "abajo están la caja, los recursos y los sondeos.",
        "no_answer_why": "Depende de si lo que ha encontrado se puede extraer con beneficio. Mira "
                         "qué se paga por los proyectos y cuánto dura la caja.",
        "ounce": "Por onza en el suelo", "pound": "Por libra en el suelo",
        "ground_why": "Repartido entre {n} {unit} de {metal}; el {share} son recursos inferidos, "
                      "los menos seguros",
        "ground_note": "El precio por onza o libra en el suelo sirve para comparar con compañías "
                       "parecidas. No descuenta lo que se pierde al tratar el mineral ni lo que "
                       "cuesta construir la mina.",
        "many": "Los recursos son de varios metales, así que no se reparte entre ellos lo que paga "
                "el mercado.",
        "none": "No hay recursos publicados: se paga por los sondeos y el terreno.",
        "left": "Recursos sin contar: {n}. Sus toneladas o su ley no coinciden con las cifras "
                "comprobadas, o son de un metal que el programa no convierte.",
        "resources": "Recursos en el suelo", "resource": "Recurso", "tonnes": "Millones de t",
        "grade": "Ley", "own": "Su parte", "held": "Le tocan",
        "medidos e indicados": "Medidos e indicados", "inferidos": "Inferidos",
        "unchecked": "Sin comprobar", "oz": "millones de onzas", "lb": "millones de libras",
        "oro": "oro", "plata": "plata", "platino": "platino", "paladio": "paladio",
        "cobre": "cobre", "zinc": "zinc", "plomo": "plomo", "niquel": "níquel",
        "estano": "estaño", "otro": "otro metal",
    },
    "en": {
        "lead": "It has no mine and no economic study, so there are no cash flows from which to "
                "calculate a value per share. This is what can be counted.",
        "basis": "Why it is treated as an explorer only:",
        "months_why": "With fixed costs only, without drilling or other payments",
        "paid": "What is being paid for the projects",
        "short": "What it has for certain does not last two years. It will have to issue shares, "
                 "sell part of what it owns or delay drilling.",
        "below": "Its market value is below its net cash: the market pays nothing for the projects "
                 "or expects the cash to be spent.",
        "no_value_why": "It has no mine and no economic study to calculate it from. Its "
                        "cash, resources and drilling are further down.",
        "no_answer_why": "It depends on whether what it has found can be mined at a profit. Look "
                         "at what is being paid for the projects and how long the cash lasts.",
        "ounce": "Per ounce in the ground", "pound": "Per pound in the ground",
        "ground_why": "Spread over {n} {unit} of {metal}; {share} are inferred resources, the "
                      "least certain",
        "ground_note": "The price per ounce or pound in the ground is for comparing with similar "
                       "companies. It does not deduct what is lost in processing or the cost of "
                       "building the mine.",
        "many": "The resources are of several metals, so what the market pays is not split among "
                "them.",
        "none": "There are no published resources: the price is for the drilling and the land.",
        "left": "Resources not counted: {n}. Their tonnes or grade do not match the checked "
                "figures, or they are of a metal the program does not convert.",
        "resources": "Resources in the ground", "resource": "Resource", "tonnes": "Million t",
        "grade": "Grade", "own": "Its share", "held": "Attributable",
        "medidos e indicados": "Measured and indicated", "inferidos": "Inferred",
        "unchecked": "Not verified", "oz": "million ounces", "lb": "million pounds",
        "oro": "gold", "plata": "silver", "platino": "platinum", "paladio": "palladium",
        "cobre": "copper", "zinc": "zinc", "plomo": "lead", "niquel": "nickel",
        "estano": "tin", "otro": "another metal",
    },
}


def fund_texts(language: str, oil: bool) -> dict[str, str]:
    return FUNDS[language] if oil else {**FUNDS[language], **EXPLORER[language]}


def texts(language: str, oil: bool = False, idle: bool = False) -> dict[str, str]:
    out = {**TEXTS[language], **OIL_TEXTS[language]} if oil else TEXTS[language]
    if idle:
        out = {**out, **{k: fund_texts(language, oil)[k] for k in (
            "no_value", "no_value_why", "no_answer_why", "duracion")}}
    return out


def number(value: Decimal | float | None, decimals: int = 2, language: str = "es") -> str:
    if value is None:
        return "—"
    text = f"{value:,.{decimals}f}"
    if not text.strip("-0.,"):
        text = text.lstrip("-")  # sin «−0,00»
    if language == "es":
        text = text.translate(str.maketrans(",.", ".,"))
    return text.replace("-", "−")


def amount(value: Decimal | float, language: str = "es") -> str:
    """Con los decimales que hagan falta: 4.208, pero 33,9 y 4,35."""
    size = abs(float(value))
    decimals = 0 if size >= 1000 or size.is_integer() else 1 if size >= 10 else 2
    return number(value, decimals, language)


def day(value: date | datetime, language: str = "es") -> str:
    if language == "en":
        return f"{value.day} {MONTHS[value.month - 1]} {value.year}"
    return f"{value:%d/%m/%Y}"


def metal(name: str, language: str) -> str:
    return METALS_EN.get(name, name) if language == "en" else name


SPOTS_EN = {
    "Estaño": "Tin", "Platino": "Platinum", "Petróleo Brent": "Brent crude",
    "Gas en Europa": "European gas", "Gas en EE. UU.": "US gas",
    "USD por onza": "USD per ounce", "USD por libra": "USD per pound",
    "Banco Mundial": "World Bank",
    "Banco Nacional de Polonia y Banco Central Europeo":
        "National Bank of Poland and European Central Bank",
}


def _english(text: str, language: str) -> str:
    return SPOTS_EN.get(text, METALS_EN.get(text, text)) if language == "en" else text


@dataclass(frozen=True)
class Line:
    """Un contraste, ya escrito."""

    name: str
    value: str
    text: str
    warning: str = ""
    reason: str = ""  # lo escribió un agente, en el idioma del análisis
    figures: tuple[str, ...] = ()


def _when(spot: Spot, t: dict[str, str], language: str) -> str:
    date_text = day(spot.day, language)
    if not spot.daily:
        date_text = date_text.split("/", 1)[-1] if language == "es" else date_text.split(" ", 1)[1]
    return t["daily" if spot.daily else "monthly"].format(day=date_text)


def gas_now(c: Contrast, t: dict[str, str], language: str) -> str:
    if c.gas_spot is None:
        return ""
    spot, euros = c.gas_spot
    return t["gas_now"].format(
        p=number(euros, 0, language), when=_when(spot, t, language),
        source=_english(spot.source, language),
    )


def lines(c: Contrast, t: dict[str, str], language: str) -> list[Line]:
    def n(value: Decimal, decimals: int = 0) -> str:
        return number(value, decimals, language)

    out = []
    if m := c.market:
        out.append(Line(t["market"], n(m.per_share, 2), t["market_why"].format(
            name=_english(m.spot.name, language), p=amount(m.spot.price, language),
            unit=_english(m.spot.unit, language), used=amount(m.used, language),
            when=_when(m.spot, t, language), source=_english(m.spot.source, language),
        )))
    if p := c.published:
        out.append(Line(
            t["published"], "", t["published_why"].format(
                theirs=n(p.theirs), taxes="" if p.taxed else t["before_tax"], same=n(p.same),
                ours=n(p.ours),
            ), t["far"].format(gap=n(abs(p.gap) * 100)) if p.far else "", p.reason,
            tuple(p.figures),
        ))
    if w := c.low_rate:
        out.append(Line(t["low_rate"], n(w.per_share, 2), t["low_rate_why"].format(
            low=amount(w.rate, language), used=amount(w.used, language))))
    if s := c.start:
        text = t["start_why"].format(then=n(s.then), today=n(s.today))
        back = t["no_back"] if s.back is None else t["back"].format(back=n(s.back, 1))
        out.append(Line(t["start"], "", f"{text} {back}"))
    for a in c.asides:
        out.append(Line(
            t["aside"].format(name=a.name), n(a.per_share, 2),
            t["aside_why"].format(worth=n(a.worth), chance=n(a.chance)), "", a.reason,
            tuple(a.figures),
        ))
    if q := c.plan:
        out.append(Line(t["plan"], n(q.plan.per_share, 2), t["plan_why"].format(
            years=q.plan.years, flow=n(q.plan.flow), times=n(q.times, 1), chance=n(q.chance),
            weighted=n(q.weighted, 2), closure=n(q.plan.closure, 2),
        ), "", q.reason, tuple(q.figures)))
    if x := c.multiple:
        text = t["multiple_why"].format(paid=n(x.paid, 1))
        if x.times is not None:
            text += " " + t["multiple_peers"].format(times=n(x.times, 1))
        out.append(Line(
            t["multiple"], "" if x.per_share is None else n(x.per_share, 2), text, "", x.reason,
            tuple(x.figures),
        ))
    return out


# --- Precio frente a valor ---------------------------------------------------------------------


@dataclass
class Rung:
    key: str
    value: Decimal
    left: int  # de 0 a 1000
    width: int


@dataclass
class Worth:
    """Los tres escenarios frente al precio, y la respuesta a si está barata."""

    base: Decimal
    price: Decimal
    rungs: list[Rung]
    zero: int
    mark: int
    tone: str
    answer: str
    why: str
    gap: Decimal


def worth(a: Analysis) -> Worth | None:
    """None si falta algún escenario: entonces no se dice nada del precio."""
    found: dict[str, Decimal] = {}
    for name in agents.SCENARIOS:
        try:
            found[name] = valuation.value(
                valuation.read(agents.scenario_inputs(a, name))
            ).per_share
        except valuation.ValuationError:
            return None
    price, base = a.share_price, found["base"]
    low = min(Decimal(0), *found.values())
    span = max(price, *found.values()) * Decimal("1.08") - low

    def at(value: Decimal) -> int:
        return int((value - low) / span * 1000)

    rungs = [
        Rung(k, v, min(at(v), at(Decimal(0))), max(abs(at(v) - at(Decimal(0))), 6))
        for k, v in found.items()
    ]
    gap = base / price - 1
    if price > max(found.values()):
        tone, answer, why = "mal", "dearest", "dearest_why"
    elif base <= 0:
        tone, answer, why = "mal", "dear", "negative_why"
    elif gap >= Decimal("0.2"):
        tone, answer, why = "bien", "cheap", "cheap_why"
    elif gap <= Decimal("-0.2"):
        tone, answer, why = "mal", "dear", "dear_why"
    else:
        tone, answer, why = "atención", "near", "near_why"
    return Worth(base, price, rungs, at(Decimal(0)), at(price), tone, answer, why, abs(gap) * 100)


# --- Valor según el precio del metal -----------------------------------------------------------


@dataclass
class Tick:
    at: float
    value: Decimal


@dataclass
class Curve:
    width: int
    height: int
    left: int
    path: str
    xs: list[Tick]
    ys: list[Tick]
    share: float  # altura del precio de la acción
    dot: tuple[float, float]
    price: Decimal
    value: Decimal
    implied: Decimal | None
    share_price: Decimal


LEFT, RIGHT, TOP, BOTTOM = 52, 14, 22, 28


def _steps(low: Decimal, high: Decimal, count: int) -> list[Decimal]:
    """Valores redondos entre dos límites."""
    raw = (high - low) / count
    power = Decimal(1).scaleb(raw.adjusted())
    step = next(s * power for s in map(Decimal, ("1", "2", "2.5", "5", "10")) if s * power >= raw)
    first = -(-low // step) if low > 0 else -(abs(low) // step)
    out, value = [], first * step
    while value <= high:
        if value >= low:
            out.append(value)
        value += step
    return out


def bounds(proposed: valuation.Inputs | valuation.Oil) -> tuple[Decimal, Decimal]:
    """Precios del metal que enseña el gráfico. Dependen de lo propuesto, no de lo que se mueva."""
    low, high = proposed.price * Decimal("0.6"), proposed.price * Decimal("1.6")
    implied = valuation.implied_price(proposed)
    if implied and implied <= proposed.price * Decimal("2.5"):
        low, high = min(low, implied * Decimal("0.9")), max(high, implied * Decimal("1.1"))
    return low, high


def curve(
    x: valuation.Inputs | valuation.Oil, limits: tuple[Decimal, Decimal], width: int = 900,
    height: int = 250,
) -> Curve:
    low, high = limits
    points = [
        (p, valuation.value(valuation.at(x, p)).per_share)
        for p in (low + (high - low) * i / 24 for i in range(25))
    ]
    value = valuation.value(x).per_share
    seen = [v for _, v in points] + [x.share_price, value, Decimal(0)]
    bottom, top = min(seen), max(seen)
    room = (top - bottom) * Decimal("0.06") or Decimal(1)
    bottom, top = bottom - (room if bottom < 0 else 0), top + room

    def at_x(v: Decimal) -> float:
        return round(LEFT + float((v - low) / (high - low)) * (width - LEFT - RIGHT), 1)

    def at_y(v: Decimal) -> float:
        return round(TOP + float((top - v) / (top - bottom)) * (height - TOP - BOTTOM), 1)

    return Curve(
        width, height, LEFT, "M" + "L".join(f"{at_x(p)} {at_y(v)}" for p, v in points),
        [Tick(at_x(v), v) for v in _steps(low, high, 3 if width < 520 else 6)],
        [Tick(at_y(v), v) for v in _steps(bottom, top, 5)],
        at_y(x.share_price), (at_x(min(max(x.price, low), high)), at_y(value)), x.price, value,
        valuation.implied_price(x), x.share_price,
    )


# --- Sondeos y geología ------------------------------------------------------------------------


@dataclass
class Row:
    """Un tramo de la tabla, ya escrito."""

    id: str
    hole: str
    inner: bool
    span: str
    metres: str
    grade: str
    width: str
    rest: str
    worth: str
    source: int


@dataclass
class Rocks:
    """La sección de geología en un idioma. Con `study` a None solo hay opinión, o un aviso."""

    t: dict[str, str]
    study: geology.Study | None
    deposit: dict[str, Any] | None
    model: str
    card: tuple[str, str, str] | None  # cómo suele ser, qué comprobar y de dónde sale
    facts: list[tuple[str, str, str]]
    notices: list[Line]
    rows: list[Row]
    best: list[Row]
    remarks: list[str]
    missing: str


def rocks(a: Analysis, language: str) -> Rocks | None:
    """None en una petrolera y en los análisis anteriores a esta sección."""
    table = a.steps.get("sondeos")
    done = a.steps.get("traduccion") or {}
    deposit = (a.steps.get("geologia") or {}).get("yacimiento")
    if done.get("idioma") == language and "yacimiento" in done:
        deposit = done["yacimiento"]
    if table is None or "geologia" not in a.steps:
        return None
    t, s = GEOLOGY[language], geology.study(table)

    def n(value: float, decimals: int | None = None) -> str:
        return amount(value, language) if decimals is None else number(value, decimals, language)

    def long(value: float) -> str:
        return number(value, 0 if value >= 100 or value == int(value) else 1, language)

    remarks = [t["apart"]]
    if table["bloqueados"]:
        remarks.append(t["discarded"].format(n=len(table["bloqueados"])))
    missing = t[table["fallo"]] if table.get("fallo") else "" if s else t["none"]
    if s is None:
        return Rocks(t, None, deposit, _model(deposit, t, language), _card(deposit, t, language),
                     [], [], [], [], remarks, missing)

    def grade(value: float) -> str:
        return f"{n(value, 0 if value >= 100 else 1 if value >= 10 else 2)} {s.unit}"

    facts = [
        (t["holes"], str(s.hit), t["holes_why"].format(n=s.drilled)),
        (t["average"], grade(s.average), t["average_one"].format(metal=s.metal)
         if s.without_best is None else t["average_why"].format(
             metal=s.metal, best=s.best, rest=grade(s.without_best))),
        (t["length"], f"{long(s.length)} m", t["length_why"]),
        (t["width"], f"{s.widths} / {len(s.main)}", t["width_why"]),
        (t["checks"], f"{len(s.controls[0])} / {len(assays.CONTROLS)}",
         t["checks_why"].format(names=", ".join(t[x] for x in s.controls[0]) or "—")),
    ]
    if s.spacing:
        facts.append((t["spacing"], f"{long(s.spacing)} m", t["spacing_why"]))
    if s.value is not None:
        why = t["worth_why"].format(
            metals=", ".join(s.priced), day=day(date.fromisoformat(s.dated), language))
        if s.unpriced:
            why += t["worth_left"].format(metals=", ".join(s.unpriced))
        facts.append((t["worth"], f"{long(s.value)} {t['worth_unit']}", why))
    if s.equivalent is not None:
        facts.append((t["equal"].format(metal=s.metal), grade(s.equivalent), t["equal_why"]))
    if s.magnets is not None:
        facts.append((t["magnets"], f"{n(s.magnets * 100, 0)} %" if language == "es"
                      else f"{n(s.magnets * 100, 0)}%", t["magnets_why"]))
    if s.metal == "Li2O":
        facts.append((t["lithium"], grade(s.average * assays.LITHIUM * assays.CARBONATE),
                      t["lithium_why"]))
    notices = []
    if cut := geology.cutoff((a.steps["geologia"] or {}).get("corte"), table, s):
        limit = f"{n(cut.grade, 2)} {cut.unit}"
        facts.append((t["pays"], limit, t["pays_other" if cut.over is None else "pays_why"].format(
            metal=cut.metal, costs=long(cut.costs), recovery=n(cut.recovery, 0),
            over=n((cut.over or 0) * 100, 0))))
        if cut.below:
            notices.append(Line("below", "", t["below"].format(
                ley=grade(s.equivalent or s.average), corte=limit), figures=cut.figures))
    for w in s.warnings:
        values = {k: ", ".join(t[x] for x in v) if isinstance(v, list)
                  else v if isinstance(v, str | int) else grade(v) if k in ("ley", "resto")
                  else n(v, 0) if k == "parte" else long(v) for k, v in w.values.items()}
        notices.append(Line(w.key, "", t[w.key].format(**values), figures=w.figures))

    def span(x: geology.Run) -> str:
        """Con decimales si al redondear dejarían de cuadrar con la longitud."""
        exact = x.length < 10 and (x.start != int(x.start) or x.end != int(x.end))
        return " – ".join(number(v, 2, language) if exact else long(v) for v in (x.start, x.end))

    def rows(runs: list[geology.Run], inner: bool = False, short: bool = False) -> list[Row]:
        out = []
        for x in runs:
            out.append(Row(
                x.id, x.hole, inner, span(x), long(x.length),
                grade(x.grade), long(x.width) if x.width is not None
                else "—" if x.likely is None else t["about"].format(width=long(x.likely)),
                "" if x.rest is None else grade(max(x.rest, 0)),
                "" if x.value is None else long(x.value), x.source,
            ))
            if not short:
                out += rows(sorted(x.inner, key=lambda y: y.start), True)
            elif x.inner:  # en el PDF, solo su parte más rica
                out += rows([max(x.inner, key=lambda y: y.content)], True, True)[:1]
        return out

    every = rows(s.main)
    if s.others:
        remarks.append(t["others"].format(metals=", ".join(s.others)))
    if s.converted:
        remarks.append(t["converted"].format(metals=", ".join(s.converted)))
    if s.summed:
        remarks.append(t["summed"])
    if any(x.width is None and x.likely is not None for x in s.runs):
        remarks.append(t["likely_why"])
    return Rocks(
        t, s, deposit, _model(deposit, t, language), _card(deposit, t, language), facts,
        notices, every, rows(s.main[:8], short=True), remarks, missing,
    )


def _model(deposit: dict[str, Any] | None, t: dict[str, str], language: str) -> str:
    """Lo habitual en yacimientos de esa clase, según el USGS."""
    model = geology.models().get(deposit["modelo"]) if deposit else None
    if model is None:
        return ""
    if "mt" not in model:  # de su clase no hay cifras comprobadas
        return t["model_name"].format(name=model[language])
    grades = t["and"].join(
        f"{amount(values[1], language)} {name.split()[1]} {name.split()[0]}"
        for name, values in model["leyes"].items()
    )
    size = model["mt"][1]
    said = t["tonnes" if size < 0.1 else "millions"].format(
        n=amount(size * (1e6 if size < 0.1 else 1), language))
    return t["model_name"].format(name=model[language]) + " " + t[
        "model_mean" if model.get("ley_media") else "model"].format(
        n=model["n"], mt=said, grades=grades) + (t["model_old"] if model.get("antiguo") else "")


def _card(
    deposit: dict[str, Any] | None, t: dict[str, str], language: str,
) -> tuple[str, str, str] | None:
    """Lo que se espera de esa clase de yacimiento, sin mirar este proyecto."""
    model = geology.models().get(deposit["modelo"]) if deposit else None
    if model is None:
        return None
    card = geology.cards()[model["ficha"]]
    source = t["card_usgs" if card.get("libro") == "usgs" else "card_source"]
    return (card[language]["forma"], card[language]["mirar"],
            source.format(part=card["apartado"]))


# --- Prospecciones de petróleo y gas -----------------------------------------------------------


@dataclass
class Try:
    """Los mandos: con qué empiezan y lo que no se mueve."""

    size: float
    unit: str
    share: float | None  # de 0 a 1; None si no se sabe
    net: bool
    found: int
    built: int
    assumed: bool
    norway: int  # el tamaño, en tanto por ciento, con el error histórico


@dataclass
class Lead:
    """Una prospección, ya escrita."""

    name: str
    tags: list[str]
    view: dict[str, Any] | None
    facts: list[tuple[str, str, str]]
    chart: prospects.Chart | None
    marks: list[tuple[str, str, float, int]]  # nombre, valor y lugar en el dibujo
    notices: list[Line]
    results: list[tuple[str, str, str, str, str, int]]
    trial: Try | None


@dataclass
class Leads:
    """La sección de prospecciones en un idioma."""

    t: dict[str, str]
    leads: list[Lead]
    rows: list[tuple[str, str, str, str, int, str]]
    remarks: list[str]
    missing: str


def leads(a: Analysis, language: str) -> Leads | None:
    """None en una minera y en los análisis anteriores a esta sección."""
    table = a.steps.get("prospectos")
    if table is None or "geologia" not in a.steps:
        return None
    t, done = PROSPECTS[language], a.steps.get("traduccion") or {}
    views = (a.steps.get("geologia") or {}).get("prospecciones") or []
    if done.get("idioma") == language and "prospecciones" in done:
        views = done["prospecciones"]
    said = {geology.plain(v["prospecto"]): v for v in views}
    cases = prospects.study(table)
    remarks = [t["apart"]]
    if any(not x.flow for c in cases for x in c.findings):
        remarks.append(t["metres"])
    if table["bloqueados"]:
        remarks.append(t["discarded"].format(n=len(table["bloqueados"])))
    missing = t[table["fallo"]] if table.get("fallo") else "" if cases else t["none"]
    sources = {x["id"]: x["fuente"] for x in prospects.rows(table)}
    return Leads(
        t, [_lead(c, said.get(geology.plain(c.name)), sources, t, language) for c in cases],
        [_datum(x, t, language) for x in prospects.rows(table)], remarks, missing,
    )


def percent(value: float, language: str) -> str:
    text = amount(round(value * 100, 2), language)
    return f"{text} %" if language == "es" else f"{text}%"


def _month(text: str) -> str:
    return f"{text[5:]}/{text[:4]}"


def _lead(
    c: prospects.Case, view: dict[str, Any] | None, sources: dict[str, int], t: dict[str, str],
    language: str,
) -> Lead:
    def size(value: float) -> str:
        # Tres cifras: el tamaño de algo sin perforar no se conoce mejor.
        return f"{amount(float(f'{value:.3g}'), language)} {c.unit}"

    def exact(value: float) -> str:
        return f"{amount(value, language)} {c.unit}"

    place = {"mar": t["sea"], "tierra": t["land"]}.get(c.place, "")
    state = t["done"] if c.drilled and c.state not in ("con hidrocarburos", "seco") else (
        t[c.state] if c.state in t and c.state != "no consta" else "")
    facts = []
    middle = c.sizes["central"].value if "central" in c.sizes else c.middle
    net = f". {t['size_net']}" if c.net else ""
    if "media" in c.sizes:
        why = "" if middle is None else t["size_mean"].format(middle=exact(middle)) \
            if "central" in c.sizes else t["size_guess"].format(middle=size(middle))
        facts.append((t["size"], exact(c.sizes["media"].value), (why or t["mean"]) + net))
    elif middle is not None:
        known = "central" in c.sizes
        facts.append((t["size"], exact(middle) if known else size(middle),
                      t["size_middle" if known else "size_estimate"] + net))
    found, built, share = (c.chance(k) for k in prospects.CHANCES)
    if found is not None:
        facts.append((t["chance"], percent(found, language), t["chance_why"]))
    if c.joint is not None and found is not None and built is not None:
        facts.append((t["joint"], percent(c.joint, language), t["joint_why"].format(
            found=percent(found, language), built=percent(built, language))))
    if c.risked is not None:
        own = c.own(c.risked)
        facts.append((t["risked"], size(c.risked), t["risked_net"] if c.net else t["risked_all"]
                      if own is None or share is None else t["risked_why"].format(
                          own=size(own), share=percent(share, language))))
    elif share is not None:
        facts.append((t["share"], percent(share, language), t["share_why"]))
    for key, name in (("agua", "water"), ("profundidad", "depth")):
        if key in c.depths:
            facts.append((t[name], f"{number(c.depths[key].value, 0, language)} m",
                          t["depth_why"]))

    notices = []
    for w in c.warnings:
        values: dict[str, Any] = dict(w.values)
        if w.key == "conflict":
            write = exact if values["dato"] in prospects.SIZES else (
                lambda v: percent(v, language))
            values = {"dato": t[values["dato"]],
                      "valores": ", ".join(write(v) for v in values["valores"])}
        elif w.key == "slipped":
            values |= {k: _month(values[k]) for k in ("antes", "ahora")}
        else:
            values = {k: v if isinstance(v, str) else size(v) if k in (
                "central", "media", "calculada") else number(v, 0, language)
                for k, v in values.items()}
        notices.append(Line(w.key, "", t[w.key].format(**values), figures=w.figures))

    marks = []
    if c.chart and middle is not None:
        marks = [(t["low"], exact(c.sizes["bajo"].value), c.chart.low, 1),
                 (t["middle"], exact(middle) if "central" in c.sizes else f"≈ {size(middle)}",
                  c.chart.middle, 2),
                 (t["high"], exact(c.sizes["alto"].value), c.chart.high, 1)]
        if c.chart.mean is not None:
            marks.append((t["mean"], exact(c.sizes["media"].value), c.chart.mean, 0))
    results = []
    for x in c.findings:
        value = f"{amount(x.value, language)} {x.unit}" if x.flow else t["pay"].format(
            value=number(x.value, 0, language))
        how = t[x.kind]
        if x.hours is not None:
            how += f", {t['hours'].format(n=amount(x.hours, language))}"
        results.append((x.id, x.well, x.layer or "—", value, how, sources[x.id]))
    trial = None
    if c.risked is not None and c.size and found is not None:
        trial = Try(c.size, c.unit, share, c.net, round(found * 100),
                    100 if built is None else round(built * 100), built is None,
                    round(100 / c.error))
    return Lead(c.name, [x for x in (place, state, c.block) if x], view, facts, c.chart, marks,
                notices, results, trial)


def _datum(
    x: dict[str, Any], t: dict[str, str], language: str,
) -> tuple[str, str, str, str, int, str]:
    """Un dato tal como lo da el documento: identificador, de quién, qué, cuánto, dónde y cita."""
    if "mes" in x:
        return x["id"], x["prospecto"], t["plan"], _month(x["mes"]), x["fuente"], x["cita"]
    if "pozo" in x:
        kind = t["result"].lower() + (f", {x['capa']}" if x["capa"].strip() else "")
        return x["id"], x["pozo"], kind, f"{x['valor']} {x['unidad']}", x["fuente"], x["cita"]
    unit = "" if x["unidad"] == "fracción" else x["unidad"]
    base = {"bruto": t["gross"], "neto": t["net"]}.get(x["base"], "") \
        if x["dato"] in prospects.SIZES else ""
    return (x["id"], x["prospecto"], t[x["dato"]] + (f" ({base})" if base else ""),
            f"{x['valor']} {unit}".strip(), x["fuente"], x["cita"])


# --- La caja de quien aún no produce -----------------------------------------------------------


@dataclass
class Money:
    """La sección de la caja en un idioma."""

    t: dict[str, str]
    stage: dict[str, Any]
    facts: list[tuple[str, str, str]]
    notices: list[str]
    rows: list[tuple[str, str, str, str, list[str]]]  # clase, nombre, importe, origen y cifras
    # Nombre y metal, clase, toneladas, ley, parte, lo que le toca (o el aviso), detalle y cifras
    resources: list[tuple[str, str, str, str, str, str, str, list[str]]]


def money(a: Analysis, language: str) -> Money | None:
    """None si la compañía produce, o si el análisis no llegó a la caja."""
    f = agents.funds(a)
    if f is None:
        return None
    t, done = fund_texts(language, agents.is_oil(a.steps)), a.steps.get("traduccion") or {}
    said = done if done.get("idioma") == language and "caja" in done else {
        "caja": a.steps["caja"], "produccion": a.steps["geologia"]["produccion"]}
    answer = said["caja"]

    def usd(value: Decimal) -> str:
        return f"{number(value, 1 if abs(value) < 100 else 0, language)} M USD"

    sure, hoped = f.lacks(False), f.lacks(True)
    no_debt = venture.missing(answer["deuda"], debt=True)
    facts = [(t["net"], usd(f.net), t["net_why"].format(
        cash=usd(f.cash), debt=usd(f.debt)) if not no_debt else t["net_unknown"].format(
        cash=usd(f.cash)))]
    if f.months is not None:
        facts.append((t["months"], t["months_value"].format(n=f.months), t["months_why"]))
    facts.append((
        t["lack"],
        (t["at_least"].format(n=usd(sure)) if sure else t["not_known"]) if f.unknown else usd(sure),
        t["lack_unknown"] if f.unknown else t["lack_why"].format(all=usd(hoped)) if sure != hoped
        else t["lack_same"]))
    if sure:
        facts.append((t["dilution"], percent(round(float(f.dilution(sure)), 2), language),
                      t["dilution_why"]))
    if f.paid > 0:
        facts.append((t["paid"], usd(f.paid), t["paid_why"].format(market=usd(f.market))))
    if f.per_barrel is not None and f.weighted:
        facts.append((t["barrel"], f"{number(f.per_barrel, 2, language)} USD",
                      t["barrel_why"].format(n=amount(round(f.weighted, 1), language))))
    if f.per_unit is not None and f.ground:
        metal, each = f.per_unit
        ounces, held = metal in venture.PRECIOUS, f.ground[metal]
        facts.append((
            t["ounce" if ounces else "pound"],
            f"{number(each, 2 if each >= 1 else 3, language)} USD",
            t["ground_why"].format(
                n=number(held.total, 2 if held.total < 100 else 0, language),
                unit=t["oz" if ounces else "lb"], metal=t[metal],
                share=percent(round(float(held.share), 2), language))))
    notices = [t["short" if sure else "unknown" if f.unknown else "enough"]]
    if f.hoped and sure:
        notices.append(t["depends"].format(hoped=usd(f.hoped), sure=usd(sure)))
    if f.paid <= 0:
        notices.append(t["below"])
    if f.per_barrel is not None:
        notices.append(t["barrel_note"])
    if f.per_unit is not None:
        notices.append(t["ground_note"])
    if f.ground is not None and len(f.ground) > 1:
        notices.append(t["many"])
    if f.ground is not None and not answer["recursos"]:
        notices.append(t["none"])
    if f.left:
        notices.append(t["left"].format(n=f.left))
    items = [(t["cash"], "", answer["caja"]), (t["debt"], "", answer["deuda"]),
             (t["yearly"], "", answer["gasto_anual"]),
             *((t["pays"], x["nombre"], x) for x in answer["compromisos"]),
             *((t["gets" if x["seguro"] == "sí" else "hopes"], x["nombre"], x)
               for x in answer["ingresos"])]
    if bare := sum(not x["cifras"] for _, _, x in items):
        notices.append(t["unbacked"].format(n=bare))
    return Money(t, said["produccion"], facts, notices, [
        (kind, name, t["not_stated"] if venture.missing(x, debt=x is answer["deuda"])
         else number(x["valor"], 1, language), x["detalle"], x["cifras"])
        for kind, name, x in items], [
        (f"{x['nombre']}, {t[x['metal']]}", t[x["clase"]], amount(x["toneladas"], language),
         f"{amount(x['ley'], language)} {x['medida']}",
         percent(x["participacion"] / 100, language), _attributable(x, t, language),
         x["detalle"], x["cifras"])
        for x in answer.get("recursos", [])])


def _attributable(x: dict[str, Any], t: dict[str, str], language: str) -> str:
    held = venture.contained(x) if x.get("comprobado") else None
    if held is None:
        return t["unchecked"] if not x.get("comprobado") else "—"
    unit = t["oz" if x["metal"] in venture.PRECIOUS else "lb"]
    return f"{number(held, 2 if held < 100 else 0, language)} {unit}"


# --- Todo junto --------------------------------------------------------------------------------


@dataclass
class Report:
    a: Analysis
    language: str
    t: dict[str, str]
    p: dict[str, Any]
    worth: Worth | None
    curve: Curve | None
    limits: tuple[Decimal, Decimal] | None
    outdated: bool
    rocks: Rocks | None = None
    leads: Leads | None = None
    money: Money | None = None
    company: Any = None
    idea: Any = None
    sense: Any = None


def inputs(a: Analysis, scenario: str = "base") -> valuation.Inputs | valuation.Oil | None:
    try:
        return valuation.read(agents.scenario_inputs(a, scenario))
    except valuation.ValuationError:
        return None


def build(
    a: Analysis, language: str | None = None, width: int = 900, bare: bool = False
) -> Report | None:
    """El informe en un idioma. None si no hay portada escrita en él, salvo con `bare`."""
    language = language or a.language
    if language == a.language:
        front = a.steps.get("portada")
    else:
        done = a.steps.get("traduccion") or {}
        front = done.get("portada") if done.get("idioma") == language else None
    if front is None:
        if not bare:
            return None
        front = {}
    from . import report_company  # usa este módulo

    price = worth(a)
    x = inputs(a) if price else None
    limits = bounds(x) if x else None
    return Report(
        a, language, texts(language, agents.is_oil(a.steps), "caja" in a.steps), front, price,
        curve(x, limits, width) if x and limits else None, limits, brief.stale(a),
        rocks(a, language), leads(a, language), money(a, language),
        report_company.company(a, language), report_company.idea(a, language),
        report_company.sense(a, language),
    )
