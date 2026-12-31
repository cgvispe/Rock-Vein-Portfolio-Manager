"""Lo que se enseña de la compañía y de la estimación por supuestos, en los dos idiomas.

Los textos fijos van aquí, igual que en `report`; lo que escribió la IA sale de su traducción si ya
está hecha.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from . import agents, geology, outlook, sensitivity, supposition, venture
from .models import Analysis
from .report import EXPLORER, amount, day, number
from .report import percent as share_text

COMPANY: dict[str, dict[str, str]] = {
    "es": {
        "phase": "Fase {n} de 7 en la curva de Lassonde", "no_phase": "Fase sin determinar",
        "phase_why": "La curva es un esquema: cómo suele moverse la acción de una minera en cada "
                     "fase. No es su precio.",
        "concepto": "Concepto", "predescubrimiento": "Antes del descubrimiento",
        "descubrimiento": "Descubrimiento", "viabilidad": "Recursos, estudios y permisos",
        "desarrollo": "Financiación y obra", "arranque": "Arranque y producción",
        "agotamiento": "Agotamiento",
        "s0": "Concepto", "s1": "Búsqueda", "s2": "Hallazgo", "s3": "Estudios", "s4": "Obra",
        "s5": "Producción", "s6": "Cierre",
        "m0": "Solo hay terreno e ideas. Vale poco y casi todas se quedan aquí.",
        "m1": "Prepara o hace los primeros sondeos. El precio se mueve con la expectativa.",
        "m2": "Ha cortado mineral y sigue sondeando. Suele ser la mayor subida, y la más frágil: "
              "aún no se sabe cuánto hay.",
        "m3": "Se mide lo encontrado y se estudia si da dinero. Hay menos titulares y más gasto, y "
              "la acción suele caer.",
        "m4": "Ha decidido construir. Pesan la financiación, la dilución y los sobrecostes.",
        "m5": "Empieza a vender metal o ya lo hace. Pasa a valorarse por el dinero que genera.",
        "m6": "La mina se acaba. Pesan el cierre y lo que quede por explorar.",
        "road": "El camino hasta producir",
        "road_why": "Los nueve pasos habituales, con lo que la compañía ha publicado de cada uno. "
                    "Las fechas son suyas. Si no las da, no se ponen.",
        "road_silent": "No menciona {n} de los 9 pasos, así que no hay calendario completo hasta "
                       "producir.",
        "road_date": "Fecha que da para producir: {month}.",
        "road_context": "Para situarse: las minas que arrancaron entre 2020 y 2023 tardaron casi "
                        "18 años de media desde el descubrimiento, según S&P Global.",
        "step": "Paso", "when": "Cuándo", "said": "Qué dice la compañía", "source": "Documento",
        "sondeos": "Completar los sondeos", "recurso": "Primer cálculo de recursos",
        "preliminar": "Estudio económico preliminar", "previabilidad": "Estudio de previabilidad",
        "s_viabilidad": "Estudio de viabilidad", "permisos": "Permisos de la mina",
        "financiacion": "Dinero para la obra", "construccion": "Construcción",
        "produccion": "Primera producción",
        "hecho": "Hecho", "en marcha": "En marcha", "previsto": "Previsto",
        "no lo dice": "No lo dice", "undated": "sin fecha", "by": "antes de acabar {month}",
        "late": "El plazo ya ha pasado.",
        "order": "La fecha es anterior a la de un paso previo: no cuadra.",
        "owners": "De quién es y si se podría comprar",
        "no_owners": "Los documentos leídos no nombran a ningún accionista con su porcentaje, así "
                     "que no se puede saber si sería fácil de comprar.",
        "rest": "Sin identificar", "of_known": "identificado", "holder": "Accionista",
        "kind": "Clase", "stake": "Parte",
        "dirección": "Dirección", "minera": "Otra minera", "institución": "Fondo o gestora",
        "estado": "Estado", "otro": "Otro",
        "controlled": "No sin su mayor accionista", "hard": "Difícil sin acuerdo",
        "negotiable": "Posible, pero hay que convencer a la dirección",
        "open": "Nadie conocido podría frenarla", "excess": "Los porcentajes no cuadran",
        "controlled_why": "{name} tiene el {share}: decide si se vende.",
        "hard_why": "La dirección, otras mineras y los estados suman el {firm}. Con el {block} de "
                    "los votos se puede frenar una compra pactada.",
        "negotiable_why": "La dirección, otras mineras y los estados suman el {firm}. Por sí solos "
                          "no llegan al {block} que frena una compra pactada, pero se acercan si "
                          "votan pocos accionistas.",
        "open_why": "La dirección, otras mineras y los estados suman el {firm}, lejos del {block} "
                    "que frena una compra pactada.",
        "excess_why": "Suman el {known}: dos filas cuentan las mismas acciones, así que no se "
                      "dibuja ni se opina.",
        "rule": "El {block} es lo habitual donde cotiza en {currency}; depende de dónde esté "
                "constituida la compañía.",
        "partial": "Solo se conoce el dueño del {known}. En el resto puede haber otros accionistas "
                   "grandes.",
        "miner": "{name} ya está dentro: puede ser quien la compre y quitar las ganas a otros.",
        "mixed": "Unos porcentajes cuentan opciones y warrants y otros no: la suma es aproximada.",
        "shields": "Lo que complicaría una compra",
        "team": "Quién la dirige", "score": "Nota de la dirección", "of_ten": "de 10",
        "no_score": "Sin nota",
        "no_score_why": "Hay datos de {n} de 6 criterios y hacen falta 3.",
        "score_why": "Con datos de {n} de 6 criterios. Los que faltan no cuentan. Sale de lo que "
                     "publica la propia compañía, que suele hablar bien de sí misma.",
        "c_descubrimientos": "Han descubierto yacimientos",
        "c_minas": "Han construido minas o vendido compañías",
        "c_fase": "Su experiencia encaja con la fase",
        "c_acciones": "Se juegan su dinero",
        "c_financiacion": "Financian sin castigar al accionista",
        "c_plazos": "Cumplen los plazos",
        "own": "La dirección tiene el {own}.",
        "bien": "Bien", "regular": "Regular", "mal": "Mal", "no consta": "Sin datos",
        "gasto": "No se han mirado el calendario, los accionistas ni la dirección, para no pasar "
                 "del gasto máximo por análisis.",
        "respuesta": "No se pudieron leer el calendario, los accionistas ni la dirección.",
        "dropped": "Datos descartados porque su cita no está en el documento: {n}.",
    },
    "en": {
        "phase": "Phase {n} of 7 on the Lassonde curve", "no_phase": "Phase not determined",
        "phase_why": "The curve is a sketch of how a mining share usually moves in each phase. It "
                     "is not its price.",
        "concepto": "Concept", "predescubrimiento": "Before the discovery",
        "descubrimiento": "Discovery", "viabilidad": "Resources, studies and permits",
        "desarrollo": "Financing and construction", "arranque": "Start-up and production",
        "agotamiento": "Depletion",
        "s0": "Concept", "s1": "Search", "s2": "Discovery", "s3": "Studies", "s4": "Building",
        "s5": "Production", "s6": "Closure",
        "m0": "There is only land and ideas. It is worth little, and most never get further.",
        "m1": "It is preparing or drilling its first holes. The price moves on expectation.",
        "m2": "It has hit mineral and keeps drilling. This is usually the biggest rise and the "
              "most fragile: nobody knows yet how much there is.",
        "m3": "What was found is measured and studied for profit. There is less news and more "
              "spending, and the share usually falls.",
        "m4": "It has decided to build. Financing, dilution and overruns matter most.",
        "m5": "It is starting to sell metal or already does. It begins to be valued by the money "
              "it makes.",
        "m6": "The mine is running out. Closure and what is left to explore matter most.",
        "road": "The road to production",
        "road_why": "The nine usual steps, with what the company has published about each. The "
                    "dates are its own. Where it gives none, none is shown.",
        "road_silent": "It does not mention {n} of the 9 steps, so there is no full calendar to "
                       "production.",
        "road_date": "Date it gives for production: {month}.",
        "road_context": "For context: mines that started between 2020 and 2023 took almost 18 "
                        "years on average from discovery, according to S&P Global.",
        "step": "Step", "when": "When", "said": "What the company says", "source": "Document",
        "sondeos": "Finish drilling", "recurso": "First resource estimate",
        "preliminar": "Preliminary economic assessment", "previabilidad": "Pre-feasibility study",
        "s_viabilidad": "Feasibility study", "permisos": "Mine permits",
        "financiacion": "Money to build", "construccion": "Construction",
        "produccion": "First production",
        "hecho": "Done", "en marcha": "Under way", "previsto": "Planned",
        "no lo dice": "Not mentioned", "undated": "no date", "by": "by the end of {month}",
        "late": "The deadline has passed.",
        "order": "The date comes before that of an earlier step: it does not add up.",
        "owners": "Who owns it and whether it could be bought",
        "no_owners": "The documents read name no shareholder with a percentage, so there is no way "
                     "to tell whether it would be easy to buy.",
        "rest": "Not identified", "of_known": "identified", "holder": "Shareholder",
        "kind": "Type", "stake": "Share",
        "dirección": "Management", "minera": "Another miner", "institución": "Fund or manager",
        "estado": "State", "otro": "Other",
        "controlled": "Not without its largest holder", "hard": "Hard without a deal",
        "negotiable": "Possible, but management must be won over",
        "open": "No known holder could stop it", "excess": "The percentages do not add up",
        "controlled_why": "{name} holds {share}: it decides whether the company is sold.",
        "hard_why": "Management, other miners and states hold {firm}. With {block} of the votes an "
                    "agreed purchase can be stopped.",
        "negotiable_why": "Management, other miners and states hold {firm}. On their own they do "
                          "not reach the {block} that stops an agreed purchase, but they get close "
                          "if few shareholders vote.",
        "open_why": "Management, other miners and states hold {firm}, far from the {block} that "
                    "stops an agreed purchase.",
        "excess_why": "They add up to {known}: two rows count the same shares, so nothing is drawn "
                      "or concluded.",
        "rule": "{block} is usual for shares quoted in {currency}; it depends on where the company "
                "is incorporated.",
        "partial": "The owner is known for only {known}. There may be other large holders in the "
                   "rest.",
        "miner": "{name} is already in: it may be the buyer, and it may put others off.",
        "mixed": "Some percentages count options and warrants and others do not: the total is "
                 "approximate.",
        "shields": "What would complicate a purchase",
        "team": "Who runs it", "score": "Management rating", "of_ten": "out of 10",
        "no_score": "No rating",
        "no_score_why": "There is data on {n} of 6 criteria and 3 are needed.",
        "score_why": "Based on {n} of 6 criteria. Those without data do not count. It comes from "
                     "what the company itself publishes, which tends to be flattering.",
        "c_descubrimientos": "They have found deposits",
        "c_minas": "They have built mines or sold companies",
        "c_fase": "Their experience fits the phase",
        "c_acciones": "They have their own money in it",
        "c_financiacion": "They raise money without hurting holders",
        "c_plazos": "They meet deadlines",
        "own": "Management holds {own}.",
        "bien": "Good", "regular": "Fair", "mal": "Poor", "no consta": "No data",
        "gasto": "The calendar, shareholders and management were not looked at, to stay within the "
                 "maximum spend per analysis.",
        "respuesta": "The calendar, shareholders and management could not be read.",
        "dropped": "Items discarded because their quotation is not in the document: {n}.",
    },
}

IDEA: dict[str, dict[str, str]] = {
    "es": {
        "head": "Estimación por supuestos, no una valoración",
        "range": "{low} a {high}", "middle": "Caso base: {base}. Cotiza a {price}.",
        "supuesto_why": "No hay recursos publicados: el tamaño y la ley son supuestos nuestros. "
                        "Puede no haber nada.",
        "recursos_why": "Aplica a los recursos publicados una parte del precio del metal. Nadie "
                        "ha demostrado que se puedan extraer con beneficio.",
        "above": "Cotiza por encima de lo supuesto", "inside": "Cotiza dentro de lo supuesto",
        "below": "Cotiza por debajo de lo supuesto",
        "cheap_why": "No dice si está barata: con otros supuestos saldría otra cifra. Míralos más "
                     "abajo.",
        "title": "De dónde sale la estimación",
        "how_supuesto": "Se supone cuánto metal podría haber, se le pone entre el 0,5 % y el 1 % "
                        "del precio de hoy, que es lo que usan algunos peritos para un recurso "
                        "inferido, y se multiplica por la probabilidad de llegar a publicarlo. "
                        "Después se suma la caja y se resta lo que cuesta llegar.",
        "how_recursos": "Se valora cada recurso con una parte del precio de hoy, como hacen "
                        "algunos peritos: del 0,5 % al 1 % si es inferido y del 1 % al 2 % si es "
                        "medido o indicado. Después se suma la caja y se resta la deuda.",
        "assumption": "Supuesto", "prudente": "Prudente", "base": "Base", "favorable": "Favorable",
        "area": "Área con mineral, km²", "espesor": "Espesor real sumado, m",
        "densidad": "Densidad, t/m³", "continuidad": "Parte con mineral de esa ley",
        "tonnes": "Resultado: millones de toneladas", "ley": "Ley media, {unit}",
        "metal": "Resultado: {unit} de {metal}", "yardstick": "Parte del precio del metal",
        "probabilidad": "Probabilidad de publicarlo", "asset": "Valor del proyecto, M USD",
        "gasto": "Gasto hasta el primer recurso, M USD", "raised": "Acciones nuevas, M USD",
        "result": "Por acción, {currency}",
        "needed": "Para justificar el precio de hoy harían falta {n} {unit} de {metal}, ya "
                  "publicados como recurso inferido y pagados al 0,75 % del precio del metal.",
        "spot": "Precio usado: {price} USD, del {day}.",
        "rich": "La ley supuesta en el caso base supera la media de los tramos publicados "
                "({average}), que ya son los que la compañía eligió enseñar.",
        "left": "Hay recursos que no se han podido contar.",
        "unknown": "La deuda no consta y se ha contado como cero. Si la hay, resta.",
        "reasons": "Por qué estos supuestos", "bare": "Criterio nuestro, sin cifra que lo apoye",
        "none": "No hay estimación por supuestos.",
        "none_price": "Falta el precio de hoy de ese metal. Actualiza «Mercado» y vuelve a "
                      "analizar la compañía.",
        "none_left": "Hay recursos publicados que no se pudieron comprobar con sus cifras, y "
                     "suponer el tamaño los taparía.",
        "none_base": "No hay sondeos con leyes en los que apoyar un tamaño.",
    },
    "en": {
        "head": "Estimate from assumptions, not a valuation",
        "range": "{low} to {high}", "middle": "Base case: {base}. It trades at {price}.",
        "supuesto_why": "There are no published resources: the size and grade are our "
                        "assumptions. There may be nothing.",
        "recursos_why": "It applies a share of the metal price to the published resources. Nobody "
                        "has shown that they can be mined at a profit.",
        "above": "It trades above what is assumed", "inside": "It trades within what is assumed",
        "below": "It trades below what is assumed",
        "cheap_why": "It does not tell whether it is cheap: other assumptions would give another "
                     "figure. They are further down.",
        "title": "Where the estimate comes from",
        "how_supuesto": "We assume how much metal there could be, price it at 0.5% to 1% of "
                        "today's metal price, which some experts use for an inferred resource, and "
                        "multiply by the chance of ever publishing it. Then we add the cash and "
                        "subtract the cost of getting there.",
        "how_recursos": "Each resource is priced at a share of today's metal price, as some "
                        "experts do: 0.5% to 1% if inferred and 1% to 2% if measured or indicated. "
                        "Then the cash is added and the debt subtracted.",
        "assumption": "Assumption", "prudente": "Cautious", "base": "Base",
        "favorable": "Favourable",
        "area": "Area with mineral, km²", "espesor": "Combined true thickness, m",
        "densidad": "Density, t/m³", "continuidad": "Part with mineral of that grade",
        "tonnes": "Result: million tonnes", "ley": "Average grade, {unit}",
        "metal": "Result: {unit} of {metal}", "yardstick": "Share of the metal price",
        "probabilidad": "Chance of publishing it", "asset": "Project value, M USD",
        "gasto": "Spending to the first resource, M USD", "raised": "New shares, M USD",
        "result": "Per share, {currency}",
        "needed": "Today's price would need {n} {unit} of {metal}, already published as an "
                  "inferred resource and paid at 0.75% of the metal price.",
        "spot": "Price used: {price} USD, from {day}.",
        "rich": "The grade assumed in the base case is above the average of the published "
                "intervals ({average}), which are already the ones the company chose to show.",
        "left": "Some resources could not be counted.",
        "unknown": "The debt is not stated and has been counted as zero. If there is any, it "
                   "subtracts.",
        "reasons": "Why these assumptions", "bare": "Our judgement, with no figure behind it",
        "none": "There is no estimate from assumptions.",
        "none_price": "Today's price of that metal is missing. Update “Market” and analyse the "
                      "company again.",
        "none_left": "Some published resources could not be checked against their figures, and "
                     "assuming a size would hide them.",
        "none_base": "There are no holes with grades to support a size.",
    },
}

STUDY: dict[str, dict[str, str]] = {
    "es": {
        "title": "Qué dicen sus estudios económicos",
        "none": "Ninguno de los documentos leídos trae un estudio económico (PEA, previabilidad o "
                "viabilidad) con cifras que se puedan comprobar. Sin él, nadie ha publicado cuánto "
                "costaría la mina ni si daría dinero.",
        "preliminar": "Estudio económico preliminar (PEA)",
        "previabilidad": "Estudio de previabilidad (PFS)",
        "viabilidad": "Estudio de viabilidad (FS)",
        "w_preliminar": "Es el menos preciso de los tres: puede contar con recursos inferidos, que "
                        "quizá no existan, y su inversión es poco precisa.",
        "w_previabilidad": "Ya se apoya en recursos medidos e indicados, pero la ingeniería no "
                           "está cerrada.",
        "w_viabilidad": "Es el más detallado y el que suelen pedir los bancos. Aun así, la obra "
                        "puede costar más.",
        "company": "Las cifras son de la compañía, con sus precios y supuestos. Los datos sin "
                   "cita comprobada no se enseñan.",
        "silent": "No se ha encontrado: {names}.",
        "clash": "El análisis trató a la compañía como si no tuviera ningún estudio económico. "
                 "Comprueba si este sigue vigente.",
        "published": "Sensibilidades que publica", "case": "Caso", "npv": "Valor actual neto",
        "van_despues": "Valor actual neto, después de impuestos",
        "van_antes": "Valor actual neto, antes de impuestos",
        "tir_despues": "Rentabilidad anual (TIR), después de impuestos",
        "tir_antes": "Rentabilidad anual (TIR), antes de impuestos",
        "plazo": "Tiempo hasta recuperar la inversión", "descuento": "Rentabilidad exigida",
        "precio": "Precio del metal que usa", "inversion": "Inversión para construirla",
        "mantenimiento": "Inversión de mantenimiento, toda la vida",
        "aisc": "Coste todo incluido (AISC)", "coste": "Coste por unidad",
        "produccion": "Producción media al año", "total": "Producción total",
        "vida": "Vida de la mina", "toneladas": "Mineral tratado", "ley": "Ley media",
        "recuperacion": "Metal que se recupera",
    },
    "en": {
        "title": "What its economic studies say",
        "none": "None of the documents read contains an economic study (PEA, pre-feasibility or "
                "feasibility) with figures that can be verified. Without one, nobody has published "
                "what the mine would cost or whether it would make money.",
        "preliminar": "Preliminary economic assessment (PEA)",
        "previabilidad": "Pre-feasibility study (PFS)",
        "viabilidad": "Feasibility study (FS)",
        "w_preliminar": "It is the least precise of the three: it can count inferred resources, "
                        "which may not exist, and its capital cost is imprecise.",
        "w_previabilidad": "It already rests on measured and indicated resources, but the "
                           "engineering is not final.",
        "w_viabilidad": "It is the most detailed, and the one banks usually ask for. Even so, "
                        "building may cost more.",
        "company": "The figures are the company's, with its own prices and assumptions. Items "
                   "without a verified quotation are not shown.",
        "silent": "Not found: {names}.",
        "clash": "The analysis treated the company as if it had no economic study. Check whether "
                 "this one is still current.",
        "published": "Sensitivities it publishes", "case": "Case", "npv": "Net present value",
        "van_despues": "Net present value, after tax",
        "van_antes": "Net present value, before tax",
        "tir_despues": "Annual return (IRR), after tax",
        "tir_antes": "Annual return (IRR), before tax",
        "plazo": "Time to recover the investment", "descuento": "Discount rate",
        "precio": "Metal price used", "inversion": "Cost to build",
        "mantenimiento": "Sustaining capital, whole life",
        "aisc": "All-in sustaining cost (AISC)", "coste": "Cost per unit",
        "produccion": "Average yearly production", "total": "Total production",
        "vida": "Mine life", "toneladas": "Ore treated", "ley": "Average grade",
        "recuperacion": "Metal recovered",
    },
}
# Lo que no puede faltar para juzgar un estudio. Si no está, se dice.
_WANTED = ("van_despues", "tir_despues", "inversion", "aisc", "precio", "vida")

SENSE: dict[str, dict[str, str]] = {
    "es": {
        "title": "Valor por acción según las reservas y el AISC",
        "supuesto": "Si la mina llega a existir. No es una valoración: no hay reservas ni estudio "
                    "económico, y la mayoría de los proyectos así nunca se construyen.",
        "estudio": "Parte del caso base del informe. Con más o menos reservas, la mina dura más o "
                   "menos años con la misma planta.",
        "aisc": "El AISC es todo lo que cuesta producir {unit}: operación, regalías, mantenimiento "
                "y gastos generales.",
        "corner_supuesto": "Reservas, {unit}", "corner_estudio": "Metal que vende, {unit}",
        "column": "AISC, USD por {unit}", "one_oz": "onza", "one_lb": "libra", "one_": "unidad",
        "an_oz": "una onza", "an_lb": "una libra", "an_": "una unidad",
        "many_oz": "millones de onzas", "many_lb": "millones de libras",
        "many_": "millones de onzas o libras",
        "key_estudio": "En {currency}. En verde, por encima de la cotización de {price}; en rojo, "
                       "por debajo. La casilla central es el caso base.",
        "key_supuesto": "En {currency}; hoy cotiza a {price}. La casilla central es la mina que "
                        "supone el análisis. No compares la tabla con la cotización sin contar la "
                        "probabilidad.",
        "risked": "Contando una probabilidad del {chance} de que esa mina llegue a producir, la "
                  "casilla central se queda en {value} {currency}.",
        "after": "La obra costaría {capex} millones de USD, frente a los {market} que vale hoy la "
                 "compañía en bolsa. La tabla no cuenta las acciones nuevas. Si toda la obra se "
                 "pagara vendiendo acciones al precio de hoy, la casilla central sería {value} "
                 "{currency}.",
        "dilution": "No cuenta las acciones que haga falta emitir para pagar la obra.",
        "swing": "Precio del metal: {price} USD. Con un 20 % menos, la casilla central sería "
                 "{low}; con un 20 % más, {high}.",
        "assumed": "La mina supuesta",
        "held": "Metal en el suelo, {unit}", "convertible": "Parte que sería reserva",
        "recuperacion": "Parte que se recupera", "vida": "Años de producción",
        "inversion": "Obra, millones de USD", "espera": "Años hasta empezar la obra",
        "obra": "Años de obra", "impuesto": "Impuesto sobre el beneficio",
        "descuento": "Rentabilidad exigida", "probabilidad": "Probabilidad de que produzca",
        "scale": "Con más o menos reservas, la planta sería mayor o menor y la obra no cambiaría "
                 "en la misma proporción: el doble de planta cuesta un 52 % más.",
        "reasons": "Por qué estos supuestos", "bare": "Es criterio nuestro, sin una cifra detrás",
    },
    "en": {
        "title": "Value per share by reserves and AISC",
        "supuesto": "If the mine ever exists. This is not a valuation: there are no reserves and "
                    "no economic study, and most projects like this are never built.",
        "estudio": "It starts from the base case of the report. With more or less reserves, the "
                   "mine lasts more or fewer years with the same plant.",
        "aisc": "AISC is everything it costs to produce {unit}: operation, royalties, upkeep and "
                "overheads.",
        "corner_supuesto": "Reserves, {unit}", "corner_estudio": "Metal sold, {unit}",
        "column": "AISC, USD per {unit}", "one_oz": "ounce", "one_lb": "pound", "one_": "unit",
        "an_oz": "an ounce", "an_lb": "a pound", "an_": "a unit",
        "many_oz": "million ounces", "many_lb": "million pounds",
        "many_": "million ounces or pounds",
        "key_estudio": "In {currency}. Green is above the share price of {price}; red is below. "
                       "The middle cell is the base case.",
        "key_supuesto": "In {currency}; the share trades at {price} today. The middle cell is the "
                        "mine the analysis assumes. Do not compare the table with the share price "
                        "without counting the probability.",
        "risked": "Counting a {chance} chance that this mine ever produces, the middle cell falls "
                  "to {value} {currency}.",
        "after": "Building would cost {capex} million USD, against the {market} the company is "
                 "worth on the market today. The table does not count the new shares. If all of it "
                 "were paid by selling shares at today's price, the middle cell would be {value} "
                 "{currency}.",
        "dilution": "It does not count the shares that may have to be issued to pay for building.",
        "swing": "Metal price: {price} USD. With 20% less, the middle cell would be {low}; with "
                 "20% more, {high}.",
        "assumed": "The assumed mine",
        "held": "Metal in the ground, {unit}", "convertible": "Part that would become reserves",
        "recuperacion": "Part recovered", "vida": "Years of production",
        "inversion": "Building, million USD", "espera": "Years until building starts",
        "obra": "Years of building", "impuesto": "Tax on profit",
        "descuento": "Discount rate", "probabilidad": "Chance that it produces",
        "scale": "With more or less reserves the plant would be larger or smaller, and its cost "
                 "would not change in proportion: twice the plant costs 52% more.",
        "reasons": "Why these assumptions", "bare": "Our judgement, with no figure behind it",
    },
}

MONTHS_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
             "septiembre", "octubre", "noviembre", "diciembre")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December")


def month(text: str, language: str) -> str:
    year, n = text.split("-")
    return f"{MONTHS_ES[int(n) - 1]} de {year}" if language == "es" else (
        f"{MONTHS_EN[int(n) - 1]} {year}")


def _said(a: Analysis, key: str, language: str) -> dict[str, Any]:
    done = a.steps.get("traduccion") or {}
    return done[key] if done.get("idioma") == language and key in done else a.steps[key]


# --- La compañía -------------------------------------------------------------------------------

# Altura de la curva en cada punto. Las fases caen en los impares del centro de su franja.
_BAND, _HEIGHT = 80, 132
_CURVE = ((0, 118), (40, 114), (120, 100), (200, 58), (240, 26), (280, 58), (360, 100), (440, 50),
          (480, 32), (520, 46), (560, 78))
_DOTS = (1, 2, 3, 5, 6, 7, 9)


def _smooth(points: tuple[tuple[int, int], ...]) -> str:
    """Una curva que pasa por todos los puntos."""
    out = f"M{points[0][0]} {points[0][1]}"
    for i in range(len(points) - 1):
        a, b, c, d = points[max(i - 1, 0)], points[i], points[i + 1], points[min(
            i + 2, len(points) - 1)]
        out += (f"C{b[0] + (c[0] - a[0]) / 6:.1f} {b[1] + (c[1] - a[1]) / 6:.1f} "
                f"{c[0] - (d[0] - b[0]) / 6:.1f} {c[1] - (d[1] - b[1]) / 6:.1f} {c[0]} {c[1]}")
    return out


@dataclass
class Phase:
    n: int
    title: str
    name: str
    means: str
    detail: str
    figures: list[str]
    path: str
    dot: tuple[int, int]
    bands: list[tuple[int, str, bool]]


@dataclass
class Holder:
    name: str
    kind: str
    label: str
    share: str
    path: str
    source: int


@dataclass
class Study:
    """Un estudio económico: lo que publica, y lo que no se ha encontrado."""

    title: str
    project: str
    means: str
    source: int
    facts: list[tuple[str, str, str]]  # nombre, valor con su unidad y detalle
    cases: list[tuple[str, str]]
    silent: str


@dataclass
class View:
    """La sección de la compañía en un idioma."""

    t: dict[str, str]
    missing: str
    phase: Phase | None
    road: list[dict[str, Any]]
    road_notes: list[str]
    owners: outlook.Owners | None
    holders: list[Holder]
    known: str
    verdict: str
    verdict_why: str
    owner_notes: list[str]
    shields: list[dict[str, Any]]
    team: outlook.Team
    team_why: str
    merits: list[tuple[str, str, str, str, int]]  # clave de la nota, criterio, nota, detalle, doc.
    leaders: list[dict[str, Any]]
    dropped: str
    studies: list[Study] | None  # None en los análisis que no los buscaban
    study_notes: list[str]
    st: dict[str, str]  # los textos de los estudios


def _phase(answer: dict[str, Any], t: dict[str, str]) -> Phase | None:
    key = answer["fase"]["estado"]
    if key not in outlook.PHASES:
        return None
    i = outlook.PHASES.index(key)
    return Phase(
        i + 1, t["phase"].format(n=i + 1), t[key], t[f"m{i}"], answer["fase"]["detalle"],
        answer["fase"]["cifras"], _smooth(_CURVE), _CURVE[_DOTS[i]],
        [(n * _BAND, t[f"s{n}"], n == i) for n in range(7)])


def _published(text: str, language: str) -> str:
    """La cifra del documento con el formato del idioma y sus mismos decimales."""
    value = geology.number(text)
    if value is None:
        return text
    exact = Decimal(str(value)).normalize()
    return number(exact, max(-int(exact.as_tuple().exponent), 0), language)


def _study(x: dict[str, Any], t: dict[str, str], language: str) -> Study:
    def worth(d: dict[str, Any]) -> str:
        unit = d["unidad"].strip()
        gap = "" if unit == "%" and language == "en" else " "
        return f"{_published(d['valor'], language)}{gap}{unit}".strip()

    order, facts = list(t), [d for d in x["datos"] if d["concepto"] != "sensibilidad"]
    found = {d["concepto"] for d in x["datos"]}
    silent = [t[k][0].lower() + t[k][1:] for k in _WANTED if k not in found]
    title = t[x["tipo"]] + (f", {month(x['mes'], language)}" if x["mes"] else "")
    return Study(
        title, x["proyecto"], t[f"w_{x['tipo']}"], x["fuente"],
        [(t[d["concepto"]], worth(d), d["detalle"])
         for d in sorted(facts, key=lambda d: order.index(d["concepto"]))],
        [(d["detalle"], worth(d)) for d in x["datos"] if d["concepto"] == "sensibilidad"],
        t["silent"].format(names="; ".join(silent)) if silent else "")


def key_figures(x: dict[str, Any], language: str) -> list[list[str]]:
    """Lo principal de un estudio económico, en dos o tres palabras, para el mapa de proyectos."""
    study = _study(x, STUDY[language], language)
    names = [STUDY[language][k] for k in ("van_despues", "tir_despues", "inversion", "vida")]
    facts = [[name, value] for name, value, _ in study.facts if name in names]
    return [["", study.title], *facts] if facts else []


def company(a: Analysis, language: str) -> View | None:
    """None en una petrolera y en los análisis anteriores a esta sección."""
    if agents.COMPANY.key not in a.steps:
        return None
    t, answer = COMPANY[language], _said(a, "compania", language)
    today = a.created_at.date() if a.created_at else date.today()

    def pct(value: float) -> str:
        return share_text(value / 100, language)

    road, silent = [], 0
    for s in outlook.steps(answer, today):
        when = t[s.state]
        if s.state == "no lo dice":
            silent += 1
        elif s.month:
            said = month(s.month, language)
            when += ", " + (said if s.state == "hecho" else t["by"].format(month=said))
        elif s.state != "hecho":
            when += f", {t['undated']}"
        road.append({
            "name": t["s_viabilidad" if s.key == "viabilidad" else s.key], "state": s.state,
            "when": when, "detail": s.detail, "source": s.source,
            "warning": t[s.warning] if s.warning else ""})
    final = next((x["mes"] for x in answer["pasos"] if x["paso"] == "produccion"), "")
    notes = [t["road_date"].format(month=month(final, language))] if final else []
    if silent:
        notes.append(t["road_silent"].format(n=silent))
    if _phase(answer, t) and answer["fase"]["estado"] not in ("arranque", "agotamiento"):
        notes.append(t["road_context"])

    held, why, more, holders = outlook.owners(answer, a.currency), "", [], []
    if held:
        big = max(answer["accionistas"], key=lambda x: outlook.percent(x["porcentaje"]) or 0)
        words = {"firm": pct(held.firm), "block": pct(held.block), "known": pct(held.known),
                 "name": big["nombre"], "share": pct(outlook.percent(big["porcentaje"]) or 0),
                 "currency": a.currency}
        why = t[f"{held.verdict}_why"].format(**words)
        if held.verdict != "excess":
            if held.verdict != "controlled":
                more.append(t["rule"].format(**words))
            if held.known < 99.95:
                more.append(t["partial"].format(**words))
        if held.miner:
            more.append(t["miner"].format(name=held.miner))
        if held.mixed:
            more.append(t["mixed"])
        holders = [Holder(x.name or t["rest"], x.kind, t[x.kind] if x.kind else "—",
                          pct(x.share), x.path, x.source) for x in held.slices]
    people, st = outlook.team(answer), STUDY[language]
    rows = [_study(x, st, language) for x in answer["estudios"]] if "estudios" in answer else None
    stage = (a.steps.get("geologia") or {}).get("produccion") or {}
    return View(
        t, t[answer["fallo"]] if answer.get("fallo") else "", _phase(answer, t), road, notes, held,
        holders, pct(held.known) if held else "", t[held.verdict] if held else "", why, more,
        answer["defensas"], people,
        t["no_score_why" if people.score is None else "score_why"].format(n=people.judged),
        [(m.points, t[f"c_{m.key}"], t[m.points],
          t["own"].format(own=pct(m.own)) if m.own else m.detail, m.source)
         for m in people.merits],
        answer["directivos"],
        t["dropped"].format(n=answer["descartados"]) if answer.get("descartados") else "",
        rows, [st["company"], *([st["clash"]] if stage.get("estado") == "sin estudio" else [])]
        if rows else [], st)


# --- La estimación -----------------------------------------------------------------------------


@dataclass
class Idea:
    """La estimación por supuestos en un idioma. Con `cases` vacío solo hay un motivo."""

    t: dict[str, str]
    missing: str
    kind: str = ""
    range: str = ""
    middle: str = ""
    why: str = ""
    answer: str = ""  # la cotización frente al intervalo
    how: str = ""
    bar: tuple[int, int, int, int] = (0, 0, 0, 0)  # de 0 a 1000: bajo, base, alto y cotización
    rows: list[tuple[str, list[str], str]] | None = None  # nombre, tres valores y clase
    notes: list[str] | None = None
    reasons: list[dict[str, Any]] | None = None


def _missing(answer: dict[str, Any], f: venture.Funds, t: dict[str, str]) -> str:
    idea = answer["estimacion"]
    if f.left:
        return t["none_left"]
    wanted = set(f.ground or ()) or ({idea["metal"]} if idea["aplica"] == "sí" else set())
    return t["none_price"] if wanted else t["none_base"]


def idea(a: Analysis, language: str) -> Idea | None:
    """None si no toca: la compañía tiene mina o estudio, o el análisis es anterior."""
    f, raw = agents.funds(a), a.steps.get("caja") or {}
    if f is None or "estimacion" not in raw:
        return None
    t, e = IDEA[language], agents.guess(a)
    if e is None:
        return Idea(t, _missing(raw, f, t))
    names = EXPLORER[language]
    answer = raw["estimacion"]

    def money(value: Decimal) -> str:
        return number(value, 2, language)

    def row(name: str, values: list[Any], kind: str = "", decimals: int | None = None) -> tuple[
        str, list[str], str
    ]:
        return name, [amount(v, language) if decimals is None else number(v, decimals, language)
                      for v in values], kind

    def unit_of(metal: str) -> str:
        return names["oz" if metal in venture.PRECIOUS else "lb"]

    def size(value: Decimal) -> str:
        return number(value, 2 if value < 100 else 0, language)

    price = a.share_price
    low, base, high = e.low, e.base, e.high
    left, right = min(low, price, Decimal(0)), max(high, price)
    span = (right - left) or Decimal(1)
    marks = [int((v - left) / span * 1000) for v in (low, base, high, price)]
    rows: list[tuple[str, list[str], str]] = []
    if e.kind == "supuesto":
        def given(key: str) -> list[float]:
            return [answer[name][key] for name in supposition.CASES]

        rows += [row(t[k], given(k)) for k in ("area", "espesor", "densidad")]
        rows.append((t["continuidad"], [
            share_text(v / 100, language) for v in given("continuidad")], ""))
        rows.append(row(t["tonnes"], [c.tonnes for c in e.cases], "sum", 1))
        rows.append(row(t["ley"].format(unit=answer["medida"]), given("ley")))
        rows.append((t["metal"].format(unit=unit_of(e.metal), metal=names[e.metal]),
                     [size(c.metal or Decimal(0)) for c in e.cases], "sum"))
        rows.append((t["yardstick"], [
            f"{amount(v * 100, language)}{' ' if language == 'es' else ''}%"
            for v in supposition.YARDSTICK[supposition.INFERRED]], ""))
        rows.append((t["probabilidad"], [
            share_text(v / 100, language) for v in given("probabilidad")], ""))
    rows.append(row(t["asset"], [c.asset for c in e.cases], "sum", 1))
    if e.kind == "supuesto":
        rows.append(row(t["gasto"], given("gasto")))
        if any(c.raised for c in e.cases):
            rows.append(row(t["raised"], [c.raised for c in e.cases], "sum", 1))
    rows.append((t["result"].format(currency=a.currency), [money(c.per_share) for c in e.cases],
                 "total"))
    notes = []
    if e.needed is not None:
        notes.append(t["needed"].format(
            n=size(e.needed), unit=unit_of(e.metal), metal=names[e.metal]))
    if "rich" in e.warnings and e.drilled is not None:
        notes.append(t["rich"].format(
            average=f"{amount(round(e.drilled, 2), language)} {answer['medida']}"))
    if "left" in e.warnings:
        notes.append(t["left"])
    if venture.missing(raw["deuda"], debt=True):
        notes.append(t["unknown"])
    if e.price is not None:
        when = date.fromisoformat(raw["precios"][e.metal]["dia"])
        notes.append(t["spot"].format(price=number(e.price, 2, language), day=day(when, language)))
    return Idea(
        t, "", e.kind, t["range"].format(low=money(low), high=money(high)),
        t["middle"].format(base=money(base), price=money(price)), t[f"{e.kind}_why"],
        t["above" if price > high else "below" if price < low else "inside"], t[f"how_{e.kind}"],
        (marks[0], marks[1], marks[2], marks[3]), rows, notes,
        _said(a, "caja", language)["estimacion"]["motivos"] if e.kind == "supuesto" else [])


# --- El valor según las reservas y el AISC -----------------------------------------------------


@dataclass
class Sense:
    """La tabla de sensibilidad en un idioma."""

    t: dict[str, str]
    kind: str
    intro: list[str]
    corner: str
    column: str
    costs: list[str]
    rows: list[tuple[str, list[tuple[str, str]]]]  # reservas y, por casilla, valor y tono
    middle: int
    notes: list[str]
    assumed: list[tuple[str, str]]
    reasons: list[dict[str, Any]]
    risked: str  # vacío si la mina no es supuesta


def sense(a: Analysis, language: str) -> Sense | None:
    x = agents.sensitivities(a)
    if x is None:
        return None
    t, unit = SENSE[language], sensitivity.unit(x.metal)
    many = t[f"many_{unit}"]

    def money(value: Decimal) -> str:
        return number(value, 2, language)

    def size(value: Decimal) -> str:
        return number(value, 2 if value < 100 else 0, language)

    def pct(value: float) -> str:
        return share_text(value / 100, language)

    def tone(value: Decimal) -> str:
        """Sin color en la mina supuesta: el verde haría parecer barata una suposición."""
        if x.kind == "supuesto" or value == x.share_price:
            return ""
        return "up" if value > x.share_price else "down"

    words = {"currency": a.currency, "price": money(x.share_price)}
    notes, assumed, reasons = [t[f"key_{x.kind}"].format(**words)], [], []
    risked = ""
    if x.kind == "supuesto" and x.risked is not None and x.after is not None:
        mine, f = a.steps["caja"]["mina"], agents.funds(a)
        risked = t["risked"].format(
            chance=pct(mine["probabilidad"]), value=money(x.risked), **words)
        notes.append(t["after"].format(
            capex=amount(mine["inversion"], language), value=money(x.after),
            market=amount(f.market if f else Decimal(0), language), currency=a.currency))
        assumed = [(t["held"].format(unit=many), size(x.held or Decimal(0)))]
        for key in ("convertible", "recuperacion", "vida", "inversion", "espera", "obra",
                    "impuesto", "descuento", "probabilidad"):
            share = key in ("convertible", "recuperacion", "impuesto", "descuento", "probabilidad")
            assumed.append((t[key], pct(mine[key]) if share else amount(mine[key], language)))
        reasons = _said(a, "caja", language)["mina"]["motivos"]
    elif agents.scenario_inputs(a, "base").get("capex"):
        notes.append(t["dilution"])
    notes.append(t["swing"].format(
        price=amount(x.price, language), low=money(x.swing[0]), high=money(x.swing[1])))
    if x.kind == "supuesto":
        notes.append(t["scale"])
    return Sense(
        t, x.kind, [t[x.kind], t["aisc"].format(unit=t[f"an_{unit}"])],
        t[f"corner_{x.kind}"].format(unit=many), t["column"].format(unit=t[f"one_{unit}"]),
        [size(c) for c in x.costs],
        [(size(s), [(money(v), tone(v)) for v in row])
         for s, row in zip(x.sizes, x.rows, strict=True)],
        sensitivity.SIZES.index(Decimal(1)), notes, assumed, reasons, risked)
