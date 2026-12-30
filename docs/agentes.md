# Análisis de compañías con agentes

Revisado el 27 de diciembre de 2026. Precios y condiciones cambian: compruébalos en los enlaces.

## Qué es

Un agente, aquí, es una petición a un modelo de IA con un solo encargo y sin herramientas: recibe
texto y devuelve texto. No navega, no abre archivos, no ve la cartera y no puede hacer nada más. Antes de
ellos, otro modelo busca los documentos: es el único que lee webs, y solo las oficiales.

Son siete, y el orden lo lleva el programa. Se reparten el trabajo porque quien hace un análisis
no debe ser quien lo aprueba.

```mermaid
flowchart TD
    U["Tú: eliges la compañía y confirmas"] --> F["0. Documentación: busca y lee la web oficial y la SEC"]
    F -->|solo fragmentos citados| D["1. Datos: saca las cifras con su cita"]
    D --> P1{"El programa busca cada cita en el documento"}
    P1 -->|no aparece| B["Cifra descartada, a la vista"]
    P1 -->|aparece| S["Sondeos o Prospecciones: copia la tabla, solo si la compañía la publica"]
    S --> E["2. Geología · 3. Finanzas · 4. Riesgos"]
    E --> K["Compañía: fase, calendario, accionistas y dirección, solo en mineras"]
    K --> V["5. Valoración: propone tres escenarios"]
    V --> P2{"El programa hace las cuentas"}
    P2 --> C["6. Contrario: intenta tumbar el análisis"]
    C --> A["7. Auditor: comprueba lo que dicen todos"]
    A --> W["Portada: un minuto de lectura para un inversor"]
    W --> R["Resultado: cambias los supuestos y decides tú"]
```

| Agente | Qué ve | Qué entrega |
|---|---|---|
| Datos | Los documentos | Cifras con fecha y cita literal, y lo que falta |
| Geología, Finanzas, Riesgos | Documentos y cifras comprobadas, no el trabajo de los otros dos | Conclusión y afirmaciones marcadas como hecho, estimación u opinión |
| Valoración | Lo anterior | Supuestos de tres escenarios y su motivo |
| Caja, en lugar de Valoración si no hay nada que valorar | Lo anterior | Dinero que tiene, debe pagar y espera cobrar |
| Contrario | Lo anterior y las cuentas | Los argumentos más fuertes en contra y a favor |
| Auditor | Todo | Problemas encontrados y veredicto |

Al terminar, un encargo más escribe la portada del informe (ver más abajo).

Aparte de este equipo hay un encargo suelto: leer una nota de prensa de «Seguimiento» (`cartera/notes.py`).
Es una sola petición, con el mismo límite de gasto, y también se comprueban sus citas.
El [asistente de ayuda](asistente.md) es otro: explica un análisis ya hecho, sin cambiarlo.

## Pedir, guardar y actualizar

En «Análisis» se escribe el nombre o el símbolo y se elige de la lista, que está en el propio equipo. También se
llega desde la ficha de una compañía o desde «Ideas». Solo se pide el precio de la acción, ya relleno si está
en cartera o si lo da EODHD. Pegar documentos es opcional. Todos los análisis se guardan hasta que se borran.

### Compañías fuera del catálogo

La aplicación descarga la lista de valores de TSXV, CSE, TSX, ASX, Londres y Estados Unidos desde
[OpenFIGI](https://www.openfigi.com/api/documentation), sin clave, y la guarda en la base de datos
(`cartera/symbols.py`). La primera vez tarda una media hora, porque sin clave admite cinco peticiones por
minuto. Si se corta, sigue donde estaba, y se renueva cada mes. No va en el repositorio: sus condiciones
declaran libres los identificadores, pero no mencionan nombres ni símbolos, así que cada instalación
descarga la suya. No distingue mineras de otras compañías ni trae la web oficial: sale de
`cartera/data/webs.json` si consta ahí y, si no, se escribe la primera vez.

### Precio de la acción

Si la compañía no tiene un precio guardado, el último cierre sale de [EODHD](https://eodhd.com/)
(`cartera/quotes.py`). Se crea una clave gratuita en su web y se escribe en «Ajustes», en «EODHD».

El plan gratuito da 20 consultas al día y es solo para uso personal: si la aplicación se distribuye, cada
persona necesita su clave o hace falta un contrato comercial. No cubre la CSE. Londres cotiza en peniques y
se convierte a libras. El precio se puede corregir antes de enviar.

La misma consulta trae un año de cierres y volumen. Con ellos el programa calcula, sin IA, entre qué precios ha
cerrado, cuánto ha cambiado, la tendencia y el dinero negociado al día, que dice si costaría vender. Se guarda con el
análisis, se enseña en «La acción en el último año» y lo reciben todos los agentes menos el de datos, con la orden
de no usarlo para valorar. Al actualizar un análisis se pide otra vez.

- Los análisis tienen cinco de las 20 consultas; las otras 15 son de la
  [vuelta al catálogo](screener.md#precio-y-dinero-negociado). Si se acaban, el precio se escribe a mano.
- Una compañía con precio ya guardado, como las de la cartera, no se consulta, así que no lleva este resumen.
- Usa cierres ajustados por agrupaciones de acciones y dividendos. El volumen es solo el de esa bolsa.
- Con sesiones que faltan no calcula la tendencia, y con menos de once meses no da máximo ni mínimo.
- Las condiciones de EODHD [no mencionan la IA](https://eodhd.com/financial-apis/terms-conditions). A los agentes
  les llega el resumen, no los precios diarios. Conviene confirmarlo con ellos antes de distribuir la aplicación.
- Sus [skills para Claude](https://github.com/EodHistoricalData/eodhd-claude-skills) no se usan: son para un chat, piden
  la clave en la conversación y uno de ellos, la lista de valores.

### Cómo se reúne la información

Lo aprobó el responsable el 27/12/2026. Solo funciona con Claude; con otro proveedor hay que pegar los documentos.

1. Claude Sonnet busca hasta 10 documentos: estudio económico, recursos, cuentas, presentación y noticias del
   último año. Solo puede entrar en la web de la compañía, que sale del catálogo, y en la SEC. El programa
   comprueba además cada dirección. Muchas webs guardan sus PDF en el alojamiento de su proveedor, con otro
   dominio: se aceptan los de la lista `FILES` de `cartera/gather.py`, solo si la web oficial los enlaza o
   redirige a ellos, y nunca se busca ahí. Si la compañía no está en el catálogo y no parece minera ni petrolera, se para
   antes de leer y lo dice, porque los agentes y las cuentas están hechos para esos dos negocios.
2. Lee cada documento por separado, también los PDF. A los agentes solo les llegan los fragmentos que la API de Claude
   **extrae del original**, con su página ([citas](https://platform.claude.com/docs/en/build-with-claude/citations)).
   Lo que Sonnet resume se descarta. La misma respuesta trae el documento entero: se guarda en `source_copies`
   (`cartera/sources.py`) para consultarlo desde «Documentos leídos», sin otra conexión ni más coste. Un PDF llega
   completo; de una web llega el texto, hasta el máximo que se lee. No se guarda copia si pasa de 40 MB.
3. Los siete agentes trabajan solo con esos fragmentos. Después se ve qué se leyó, qué no se pudo leer y qué no
   se encontró. Si no se pudo leer nada, se para sin gastar en los agentes, enseña el motivo de cada documento
   y permite repetir la búsqueda, con su coste.

La lectura la hacen los servidores de Anthropic: la web de la compañía no ve tu equipo. SEDAR+, SEDI, ASX y la
bolsa de Londres quedan fuera porque no admiten programas. Un documento escaneado, o alojado fuera de esa lista, no
se puede leer así. Una web podría esconder órdenes para la IA: quien la lee no tiene acceso a nada tuyo y no
puede salir de esos dominios, y los agentes no tienen herramientas.

El modelo de búsqueda se cambia con `AI_SEARCH_MODEL`, `AI_SEARCH_PRICE_INPUT` y `AI_SEARCH_PRICE_OUTPUT`. Con
`AI_SEARCH_MODEL=no` se apaga.

### Cómo se actualiza

Actualizar parte de un análisis terminado y crea otro; el anterior no cambia:

1. Se busca lo publicado desde el anterior. Si no hay nada, se para sin gastar en los agentes. Se envían solo
   los documentos nuevos y las cifras ya comprobadas de los antiguos, no su texto.
2. El agente de datos añade cifras y dice cuáles sustituyen a otras. El programa comprueba las citas. Una
   cifra nueva que no se comprueba no sustituye a nada.
3. Geología, Finanzas y Riesgos se repiten si el agente de datos lo pide, o si se apoyaban en una cifra
   sustituida. Lo segundo lo decide el programa. Los demás informes se heredan, con su fecha a la vista.
4. Valoración, contrario y auditor se repiten siempre.
5. El programa calcula qué parte del cambio de valor se debe a cada supuesto y enseña el motivo.

**Para que no dé la razón al anterior:** quien repite un trabajo no ve lo que concluyó, el valorador ve los
supuestos anteriores pero no el valor que daban, y al contrario y al auditor no se les enseña su veredicto. Un
supuesto cambiado sin motivo se marca como «Sin explicar».

**Cuándo conviene rehacerlo entero.** La pantalla avisa antes de enviar si las novedades parecen un estudio, un
recurso o una fusión; si ya van tres actualizaciones seguidas; si el último completo tiene más de seis meses; o
si hay casi tanto texto nuevo como antiguo. El agente de datos también puede avisar, y entonces todo se para
antes de gastar en los demás. Al terminar, avisa si cambió un tercio de las cifras, si el valor se movió más de
un 30 % o si el auditor rechaza el resultado. Seguir o rehacer lo decide la persona.

## Sondeos y geología

Solo en mineras. Si los documentos traen resultados de sondeos, antes del geólogo hay un encargo más: copiar la
tabla de pozos, tramos y notas sobre los ensayos, cada fila con su cita. Lo demás lo hace `cartera/geology.py`,
sin IA:

1. **Comprueba cada fila.** La cita debe estar en el documento y contener todos los números; la longitud, coincidir
   con el principio y el final; y el pozo, ser el que nombra la fila o el último nombrado antes de ella. El resto se
   descarta y se cuenta. No puede comprobar que la compañía copiara bien sus propios ensayos, ni que el metal de una
   columna sea el que dice su cabecera.
2. **Quita la parte rica de cada tramo** y calcula la ley del resto. Avisa si es menos de la mitad de la del titular
   y si la parte rica no llega a la mitad de la longitud. Si los tramos interiores llevan más metal que el que los
   contiene, avisa de una errata.
3. **Mira de qué depende todo:** la ley media sin el mejor pozo, los números que faltan en la serie, la separación
   entre pozos, y si se publica el ancho real. De los controles de los ensayos cuenta cuáles se mencionan: blancos,
   patrones, duplicados, laboratorio y recuperación del testigo.
4. **Dibuja** la planta y el corte vertical de la línea de pozos que corta más metal, con la misma escala en los dos
   ejes. Los pozos van rectos. Sin coordenadas o inclinación, o con longitud y latitud, no se dibujan.

Las cuentas son del metal con más tramos. Un equivalente, como CuEq, solo se usa si no hay otra cosa: mezcla metales
con los precios que eligió la compañía.

`cartera/assays.py` añade, también sin IA:

- **Óxidos.** El litio, el wolframio, el uranio, el vanadio, el niobio, el tántalo y las tierras raras se pasan al
  óxido con el que se venden, con las masas atómicas. Si el documento ya da el óxido de ese tramo, manda el documento.
  El total de tierras raras solo se suma si están las cuatro principales, y se dice que es una suma.
- **Valor del metal en la roca y equivalente**, con los precios guardados el día del análisis. Solo hay precio de oro,
  plata, platino, cobre, níquel y estaño: los demás se nombran como «sin contar». No se descuenta lo que se pierde al
  tratarlo. Donde todos los metales tienen precio, se compara con el equivalente que publica la compañía.
- **Ley que paga los costes.** El geólogo copia costes por tonelada tratada, recuperación y regalía; el programa
  comprueba que cada número esté en una cifra citada y hace la cuenta. Si falta alguno, no se calcula.
- **Ancho real**, si no se publica pero sí la inclinación de una única zona. La dirección se lee con ocho puntos
  cardinales, así que es aproximado y se marca con «unos».

El geólogo recibe la tabla y las cuentas, dice qué yacimiento parece, qué encaja y qué no, qué falta por probar y qué
sondeo cambiaría más su opinión. Lo compara con `cartera/data/yacimientos.json`, medianas de informes del USGS, de
dominio público, y con `cartera/data/fichas_geologia.json`: cómo suele ser cada clase y qué comprobar, con palabras
nuestras. La forma sigue el libro de John Ridley «Ore Deposit Geology» (Cambridge, 2013), y se cita el apartado. Las
medianas de epitermales, skarn, vetas, oro orogénico, zinc en sedimentos y laterita salen de las figuras del Boletín
1693 del USGS, de 1986: el informe avisa de que muchas son de minas antiguas. No hay medianas de óxidos de hierro con
cobre y oro, níquel magmático ni pegmatitas.

La sección **no cambia el valor por acción**. Si no queda margen en el gasto máximo para los demás agentes, se
prescinde de la tabla y se dice. Al actualizar, los sondeos nuevos se suman a los anteriores y el geólogo repite su
trabajo. Los análisis anteriores a esta función no la tienen: hay que rehacerlos.

## Prospecciones de petróleo y gas

Solo en petroleras. Si los documentos traen prospecciones o pozos exploratorios con cifras, antes del ingeniero de
yacimientos hay un encargo más: copiar cada dato con su cita. Lo demás lo hace `cartera/prospects.py`, sin IA:

1. **Comprueba cada dato.** La cita debe estar en el documento y contener el número, la unidad debe servir para ese
   dato, y la prospección debe ser la que nombra la cita o la última nombrada antes. La parte de la compañía y la
   profundidad del mar pueden referirse al bloque. No puede comprobar que un número sea el caso bajo y no el alto, ni
   si es de todos los socios: eso lo lee el modelo. Se puede cotejar en «Ver los datos comprobados».
2. **Busca el caso central.** Si solo se publican los extremos, usa la raíz de su producto, que es lo que da un
   reparto lognormal. Avisa si la media publicada se aparta más de un 20 % de la que saldría de ese reparto.
3. **Pondera** el tamaño por la probabilidad de encontrarlo y, si se publica, por la de desarrollarlo. No inventa
   ninguna de las dos. No mezcla las cifras de todos los socios con la parte de la compañía.
4. **Separa lo demostrado de lo prometido:** registros sin prueba, caudales sin duración, fechas que se retrasan,
   cifras que cambian y tamaños calculados por la propia compañía.

Los mandos de la pantalla solo multiplican. El botón del error histórico divide el tamaño entre 2,1 en gas y 1,4 en
petróleo: lo que las compañías exageraron, de media, sus hallazgos en Noruega entre 2007 y 2016
([Sodir, Resource Report 2018](https://sodir.no/en/whats-new/publications/reports/resource-report/resource-report-2018/chapter-7)).

Una prospección perforada no se pondera. La sección **no cambia el valor por acción**. El margen de gasto y las
actualizaciones funcionan como en los sondeos. Si la valoración falla, esta sección se enseña igual.

## Petroleras que aún no producen

El ingeniero de yacimientos dice si la compañía produce, si tiene reservas aprobadas que todavía no extrae, o si no
tiene ni lo uno ni lo otro. En los dos primeros casos se valora como siempre; con reservas en desarrollo, los primeros
años van a cero. En el tercero, y solo si no hay dudas, **no se calcula un valor por acción**: sin flujos sería
inventado, y sumar las prospecciones ponderadas lo haría parecer una cifra sólida.

Un importe a cero se enseña como «No consta», y si es un gasto, la aplicación dice que no sabe si la caja llega.

En lugar del valorador trabaja «Caja» (`VENTURE`): reúne la caja, la deuda, los gastos fijos, lo que debe pagar en dos
años y lo que espera cobrar, y separa lo firmado de lo que depende de una condición. `cartera/venture.py` calcula, sin
IA, cuánto dura la caja, cuánto falta con lo seguro y con todo, la dilución si lo pide al mercado al precio de hoy, y
lo que el mercado paga por las prospecciones: el valor en bolsa menos la caja neta. Lo divide entre los barriles
ponderados que le tocan a la compañía, solo para comparar. Si falta la parte de la compañía en alguna prospección, no
lo divide.

El contrario, el auditor y la portada trabajan igual, con orden de no decir si está cara o barata. Los importes sin
cifra que los respalde se cuentan y se avisa. Que la compañía no produce lo decide un modelo: la pantalla enseña en
qué se apoya. Si empieza a producir, la siguiente actualización ya la valora.

## Mineras que solo exploran

Funciona igual, con una estimación por supuestos añadida. El geólogo dice si la compañía produce, si algún proyecto tiene un estudio económico publicado, o si no
tiene ni lo uno ni lo otro. Solo en el último caso, y sin dudas, «Caja» (`EXPLORER`) sustituye al valorador. Un cálculo
de recursos no es un estudio: dice cuánto metal hay, no si sacarlo da dinero.

Además de la caja, copia los recursos vigentes. El programa comprueba que las toneladas y la ley aparecen en las cifras
que cita, calcula el metal que toca a la compañía y divide entre él lo que paga el mercado. La comparación mira las
cifras, no la escala: no detecta un error de miles por millones. No divide si hay recursos de varios metales, porque
repartir el precio entre ellos sería inventarlo, ni si alguno queda sin comprobar. El precio por onza o libra en el
suelo no descuenta la recuperación ni la obra: sirve para comparar, no para valorar.

### La estimación por supuestos

El responsable la pidió el 28/12/2026: sin recursos publicados, el informe no decía nada del valor. Se enseña en un recuadro
aparte, siempre como intervalo y con el nombre «Estimación por supuestos, no una valoración». La calcula
`cartera/supposition.py`, sin IA:

1. «Caja» propone tres escenarios: área con mineral, espesor real, densidad, parte que de verdad tendría mineral, ley,
   probabilidad de llegar a publicar un recurso así y gasto hasta entonces. Cada supuesto lleva su motivo, y el que no
   se apoya en una cifra sale marcado.
2. El programa calcula el metal y lo valora entre el 0,5 % y el 1 % del precio de hoy. Es la regla que usan para un
   recurso inferido [SRK](https://smedg.org.au/wp-content/uploads/2020/07/SRK_Valuation%20of%20Mineral%20Assets.pdf) y
   [Lion Selection](https://announcements.asx.com.au/asxpdf/20200804/pdf/44l59vshs1nrls.pdf). Es una regla de
   comparación, no una ley: el mercado paga a veces mucho más y a veces nada.
3. Lo multiplica por la probabilidad, suma la caja, resta el gasto y, si no llega, supone acciones nuevas al precio de hoy.
4. Dice cuánto metal haría falta para justificar la cotización, y avisa si la ley supuesta supera la de los tramos.

Con recursos publicados y comprobados se usan esos, sin suponer el tamaño: del 0,5 % al 1 % los inferidos y del 1 % al
2 % los medidos e indicados. Si hay recursos que no se pueden comprobar, o falta el precio del metal en «Mercado», no
hay estimación y se dice por qué. El precio del metal se guarda con el análisis, así que la cifra no cambia sola.

### El valor según las reservas y el AISC

El responsable la pidió el 28/12/2026. `cartera/sensitivity.py` hace una tabla de cinco por cinco: reservas de la mitad a una
vez y media, y AISC de un 20 % menos a un 20 % más. El AISC cuenta operación, regalías, mantenimiento y gastos generales.

- **Con mina o estudio económico** parte del caso base. La planta no cambia: con más reservas, la mina dura más años.
  Sirve también para los análisis ya hechos, sin repetirlos.
- **Si solo explora**, «Caja» supone una mina: qué parte del metal sería reserva, recuperación, años, AISC, obra, plazos,
  impuesto y probabilidad de que llegue a producir. El metal es el de los recursos comprobados o el del caso base de la
  estimación. La planta se haría del tamaño del yacimiento, y su coste sube con el tamaño elevado a 0,6, una regla
  habitual de los presupuestos de obra.

La tabla de la mina supuesta dice cuánto valdría la acción **si la mina llega a existir**. Por eso no lleva colores y
encima va la cifra que cuenta la probabilidad. También dice cuánto quedaría si toda la obra se pagara con acciones
nuevas al precio de hoy.

## La compañía: estudios, fase, calendario, accionistas y dirección

Solo en mineras. Un encargo más, `COMPANY`, copia de los documentos lo que dicen de estas cinco cosas. `cartera/outlook.py`
comprueba cada cita, descarta lo que no la tiene y hace lo demás sin IA. Añade unos 0,3 USD por análisis. Si no queda
margen de gasto, se prescinde de él y se dice.

- **Estudios económicos.** El último de cada proyecto (PEA, PFS o FS): valor actual neto, rentabilidad, inversión, AISC,
  producción, vida, ley, precio del metal y las sensibilidades que publica. Cada cifra necesita su cita. Dice qué dato
  básico no se ha encontrado, y si no hay ningún estudio, también.
- **Fase en la curva de Lassonde**, en la cabecera. La propone el agente y no puede contradecir al geólogo: sin
  estudio económico, por ejemplo, no puede estar en obra.
- **Calendario.** Siempre salen los nueve pasos hasta producir. Una fecha solo se enseña si la cita nombra ese año. Los
  pasos que la compañía calla dicen «No lo dice». Se avisa de los plazos vencidos y de los que no cuadran.
- **Accionistas.** Lo que no está publicado sale como «Sin identificar». Para saber si se podría comprar, suma lo que
  tienen la dirección, otras mineras y los estados y lo compara con lo que frena una compra pactada: un tercio en
  dólares canadienses, porque allí se suelen exigir [dos tercios de los votos](https://www.osler.com/en/insights/reports/canadian-public-company-mergers-and-acquisitions/acquisition-structures/),
  un cuarto en Australia y el Reino Unido, y la mitad en el resto. Depende de dónde esté constituida la compañía. Si los
  porcentajes suman más de 100, no se dibuja.
- **Nota de la dirección**, de 0 a 10, con seis criterios: descubrimientos, minas construidas o vendidas, experiencia
  para la fase, acciones propias (bien desde el 10 %, regular desde el 3 %), financiación y plazos. Los que no tienen
  datos no cuentan, y con menos de tres no hay nota. Los umbrales son un criterio nuestro. Los documentos son de la
  propia compañía, que habla bien de sí misma.

Un análisis anterior se puede ampliar desde su página con lo ya leído. Entonces no se buscaban accionistas ni
directivos, así que para tenerlos lo normal es rehacerlo entero.

## Petroleras

Una compañía de petróleo y gas pasa por los mismos siete papeles, con otros encargos (`OIL_ROLES`) y
otras cuentas (`valuation.Oil`). Se reconoce por la línea `SECTOR` de la búsqueda o, si no la hay, por
las palabras de sus documentos. Se guarda en `steps["negocio"]` y lo heredan sus actualizaciones. Las
del catálogo son siempre mineras.

El valorador no escribe la producción de toda la vida, como en una mina. Escribe un plan de unos años
(producción e inversión), las reservas y un declive. El programa hace el resto:

1. Sigue el plan. Si extrae más que las reservas, devuelve los supuestos al valorador.
2. Después no se perfora más y la producción cae cada año lo que diga el declive.
3. La parte fija del coste se reparte entre menos barriles, pero también se van cerrando pozos y
   plantas: con la cuarta parte de la producción queda la mitad del coste fijo. Es un criterio, no un
   dato. Se para cuando un barril cuesta más de lo que deja, o cuando se acaban las reservas. La
   pantalla dice cuántas quedan sin extraer.
4. Una parte del abandono se paga mientras produce y el resto, al final. Todo resta impuesto.
   Impuestos, deuda, gastos generales y valor por acción se calculan como en una mina.
5. Las coberturas se valoran con el mismo precio que el resto. La pérdida que aparece en las cuentas
   de la compañía se calculó con el precio de otro día, y restarla mezclaría dos precios.

Cada precio lleva un valor por año, y el último vale para todos los siguientes. Si el gas se cobra a
precio europeo, la pantalla lo enseña también en €/MWh, con el valor por acción a varios precios.

El precio que se mueve en el gráfico es el del barril equivalente, con la mezcla de petróleo y gas de la
compañía a largo plazo: seis mil pies cúbicos de gas cuentan como un barril. Los dos precios suben y
bajan a la vez, y los primeros años, en la misma proporción. Las coberturas no se mueven.

Lo que no hace: no suma al valor los pozos que aún no son reservas, no conoce los impuestos
extraordinarios si el valorador no los pone. El declive a largo plazo es lo que más mueve el valor y casi nunca se publica.

## Reglas comunes de las cuentas

Las tres primeras las calcula `cartera/valuation.py`; las demás son encargos al valorador.

- **Todo va en dinero de hoy.** Lo que queda por deducir de impuestos pierde un 2 % al año, porque
  Hacienda no lo actualiza con la inflación.
- **Opciones y warrants.** Si se cuentan sus acciones, se suma también lo que pagarán al ejercerlos. Ese
  dinero no se da por disponible para construir la mina.
- **Dinero para arrancar.** Una mina nueva adelanta unos meses de costes antes de cobrar, y los recupera
  al cerrar. También aumenta lo que hay que financiar.
- **El riesgo se cuenta una vez.** Los tres escenarios exigen la misma rentabilidad, sin inflación, y
  cambian los supuestos.
- **Las coberturas de una mina** se suman si ganan y se restan si pierden, con el precio del escenario.
- **Los futuros** solo sirven para comparar. En una petrolera, el precio parte del informe de reservas o de
  varios analistas.

Un análisis guardado antes de estas reglas aplica la primera al abrirlo. Las demás necesitan repetir la
valoración.

## Lo que pone a prueba el valor

El caso base cuenta lo que ya está demostrado. Eso es prudente, pero puede quedarse corto, y el error no
se vería. Por eso `cartera/contrast.py` calcula aparte, sin sumar nada al valor:

- **Con el precio de hoy.** En una mina, el valor con el último precio del metal que tiene guardado
  «Mercado». Son medias mensuales, salvo el oro.
- **Frente a lo que publica la compañía.** Repite las cuentas con el precio, la rentabilidad exigida y los
  impuestos del estudio o del informe de reservas. Si aun así se apartan más de un 20 %, avisa y enseña
  el motivo que da el valorador. El contrario también lo ve y tiene que explicarlo.
- **Con la rentabilidad habitual en oro y plata.** Muchos estudios de estos metales exigen un 5 %. Sale
  solo si el caso base exige más.
- **Cuando empiece a producir**, en una mina por construir: el valor del proyecto ese día y los años de
  producción que tarda en recuperar la inversión.
- **Lo que no se ha contado.** Otros proyectos o recursos, con su valor y la probabilidad de que salgan.
- **El plan de la compañía**, en petroleras: qué valdría la acción si lo cumple entero, por múltiplo, y
  ponderado con el caso base. No resta intereses ni el abandono que quedaría pendiente, y lo dice.
- **Por múltiplos.** Las veces que se paga hoy el flujo del próximo año y, si los documentos lo dan, lo
  que valdría con el múltiplo de compañías parecidas.

La probabilidad y el múltiplo son criterio del valorador, no datos. El cierre de una mina o de un pozo
resta impuesto: lo que no cubre el último año recupera el de los tres anteriores. En algunos países no se
permite.

## Los capítulos, el semáforo y las notas

El responsable los pidió el 29/12/2026: la página era una sola columna muy larga, con los avisos por delante de la conclusión.
Ahora hay seis capítulos (`remarks.PARTS`) y se enseña uno, el de `?parte=`. Los demás van ocultos en la misma página
y los abre `analisis.js`; sin JavaScript, los enlaces funcionan igual. Actualizar, exportar, otra IA e historial se
abren desde la cabecera.

El semáforo lo calcula `cartera/chapters.py` al dibujar la página, con reglas fijas sobre lo que ya está guardado, así
que vale también para los análisis antiguos y no gasta:

| Capítulo | Verde | Ámbar | Rojo |
|---|---|---|---|
| Resumen | La tesis resiste | Resiste con condiciones | No resiste |
| Valoración | Base un 20 % o más sobre el precio | Entre medias | Un 20 % o más por debajo, o precio por encima de los tres escenarios |
| La compañía | Dirección, 7 o más | De 4 a 6 | Menos de 4 |
| Geología | Más a favor que en contra y confianza no baja | El resto | Dos o más en contra y nada a favor |
| Finanzas y riesgos | Genera dinero y puede pagar | La peor de las dos respuestas, o un riesgo alto y probable | La peor de las dos |
| Comprobaciones | Aprobado | Con salvedades | Rechazado |

Gris es que falta el dato. Sin valor por acción, la valoración compara el precio con el intervalo de la estimación por
supuestos. Sin portada, las finanzas se deciden como la geología. No hay una nota global: sumar los seis colores daría
el mismo peso a cosas que no lo tienen.

Las notas (`cartera/remarks.py`, tabla `study_notes`) van aparte de `Analysis.steps`, que es lo que se envía a la IA y
lo que se traduce. Pasan al análisis que sale de actualizar, rehacer o repetir, con su fecha; no a una segunda
opinión. Compartir o vender análisis queda para más adelante: cada nota guarda ya su autor.

## La portada, el PDF y el inglés

La portada es lo primero que se lee: conclusión, valor frente al precio, cuatro preguntas, lo mejor, lo peor,
proyectos, fechas y lo que falta. En pantalla se reparte entre los capítulos; en el PDF va seguida. La escribe la IA en
`cartera/brief.py`, con una sola petición que resume lo ya hecho y no recibe los documentos.

- El valor, el gráfico y la respuesta a «¿Está barata?» los pone el programa. Si las cuentas fallan, no se
  enseña ningún valor.
- Una cifra que no está en el análisis sale marcada, y un hecho sin respaldo también. El programa comprueba que
  la cifra existe, no que la frase la interprete bien.
- Si el proveedor rechaza una petición, la pantalla dice por qué con textos propios: sin saldo, límite de gasto de la
  cuenta, tamaño, formato o modelo. Anthropic contesta lo mismo, un error 400, a varias de ellas. Si no
  reconoce el motivo, enseña lo que dice el proveedor, salvo que repita la clave o algo de lo enviado. Si rechaza el
  formato por grande, se pide otra vez con el formato escrito en el texto, y la respuesta se comprueba igual.
- Si la portada falla o pasaría del gasto máximo, el análisis se termina igual y se puede pedir desde su página,
  con el coste en el botón. Los análisis anteriores a esta función la piden así.
- Mover los mandos del gráfico no envía nada a la IA ni cuesta dinero: calcula la propia aplicación.

«Exportar en PDF» abre una versión en blanco y la guarda el navegador, sin programas nuevos. Se elige entre dos:

- **Resumen**: la portada y las tablas principales. Necesita la portada.
- **Informe completo**: todo lo que enseña la pantalla, desplegado: supuestos y cuentas de los tres escenarios,
  cada especialista, la revisión, los cambios desde el análisis anterior, las cifras con su documento y, en un
  anexo, todos los tramos de los sondeos. Sale también sin portada. La plantilla es `informe_completo.html`, y lo
  que comparte con la pantalla está en `_detalle.html`: una sección nueva hay que ponerla en las dos.

Los dos salen en el idioma del análisis, gratis, o en el otro. La traducción la hace la IA una sola vez, con el
coste a la vista, y se guarda. La del completo no repite los textos ya traducidos, va por tandas y guarda cada
una, así que un fallo a medias no pierde lo pagado. No traduce las citas ni las cifras copiadas de un documento. El programa compara las cifras de cada texto: si alguna cambia, lo pide otra vez y, si vuelve
a fallar, deja ese texto en su idioma. Los títulos de los documentos no se traducen.

El idioma de los análisis nuevos se elige en «Ajustes», aparte del de las pantallas: [idioma.md](idioma.md).

## Los ajustes de cada persona

No se entrena ningún modelo. Cada persona guarda sus criterios en «Tus ajustes de análisis» (`/ajustes/analisis`,
`cartera/criteria.py`, y lo que lee la IA, en `cartera/guidance.py`) y se aplican a los análisis que pida desde entonces. Hay dos clases:

| Ajuste | Quién lo aplica | Qué alcanza |
|---|---|---|
| Rentabilidad exigida, precio de seis metales y diferencia entre escenarios | El programa, después de que conteste la IA | Las cuentas de los tres escenarios |
| Prudencia e instrucciones escritas | La IA | Geología, Finanzas, Riesgos, Valoración y Caja |

- Datos, Sondeos, Prospecciones y Compañía no reciben nada: copian con su cita. El contrario y el auditor solo ven los
  números, con el encargo de criticarlos si no se sostienen. Las citas, las cuentas y la forma de la respuesta se
  comprueban igual que siempre, digan lo que digan las instrucciones.
- Las instrucciones van en el encargo de cada agente y no en la parte común con los documentos, que así se
  sigue leyendo de la caché.
- Lo vacío lo propone la IA. En una compañía que solo explora se pone la rentabilidad, pero no el precio, que es el
  de mercado. El precio del petróleo depende del descuento de cada compañía: se deja para las instrucciones.
- Los ajustes se copian en `steps["criterios"]` al enviar. Un análisis que se para sigue con los mismos, y cada uno enseña
  los suyos. Si un informe se heredó de otro análisis con otra prudencia u otras instrucciones, se avisa.
- Con otros ajustes, el caso base se recalcula gratis, y se puede repetir solo desde la valoración.
- El PDF completo lleva los números, pero no el texto de las instrucciones, porque suele compartirse.

## Qué garantiza el programa y qué no

- Una cifra solo se usa si su cita está, letra por letra, en el documento. Las demás se enseñan aparte.
- Un hecho que no se apoya en ninguna cifra comprobada sale marcado.
- La valoración la calcula `cartera/valuation.py`, sin IA. Cambiar un supuesto no cuesta nada.
- Antes de pasar al contrario, el programa prueba las cuentas de los tres escenarios. Si no salen, o no van de
  menor a mayor, se las devuelve al valorador hasta dos veces. Si sigue mal, el análisis se para ahí.
- Con una mina en producción no hay obra ni inversión inicial: los flujos empiezan ya, la deuda se resta entera y
  no se calcula ampliación de capital. Los demás proyectos entran como un importe aparte, «Otros proyectos».
- Todos los agentes usan la misma cotización y el mismo cambio, los de la aplicación.
- Si una corrección del programa cambia las cuentas de un análisis hecho, la pantalla lo avisa y permite repetir
  solo los últimos agentes. Ver las cuentas nuevas es gratis.
- Cada paso se guarda. Si algo falla, «Continuar» no repite lo terminado.
- **No** garantiza que el agente interprete bien una cifra real, ni que los supuestos sean
  acertados. Tampoco que los documentos digan la verdad. Es un análisis para decidir, no una recomendación.

## Cómo se enlaza una cuenta de IA

De inicio está **apagado**. Se enciende con una clave de API o con un modelo instalado en el
ordenador. No depende de Claude.

### Claude, paso a paso

Es la primera opción, elegida por el responsable. La cuenta de Claude con la que chateas no se enlaza
directamente: la aplicación necesita una clave de API de Claude Console, que se factura aparte. La misma
persona y el mismo correo sirven para las dos.

1. **Crea la organización de API.** Entra en <https://platform.claude.com> con el mismo correo que en claude.ai.
2. **Reclama el crédito mensual, si tu plan lo tiene.** En claude.ai, abre «Settings» > «Billing» > «API credits» >
   «Link organization», elige esa organización y acepta. En un plan Team se hace en «Organization settings» >
   «Billing», y solo puede el propietario. No hace falta tarjeta.

   | Plan | Crédito para la API al mes |
   |---|---|
   | Max | 100 USD |
   | Ultra | 200 USD |
   | Team | 20 USD por plaza Standard y 100 por plaza Premium, compartidos, hasta 500 |
   | Free, Pro y Enterprise | Nada: hay que comprar saldo |

   El plan debe tener al menos 7 días. Lo que no se gasta caduca cada mes. No se puede cambiar de organización
   sin ayuda del servicio de soporte
   ([condiciones](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans)).
3. **Pon un límite de 20 USD al mes.** En la consola, crea un espacio de trabajo llamado «Rock Vein» y ponle ese
   límite de gasto. Da para unos 10 a 20 análisis con Opus. Deja apagada la recarga automática.
4. **Crea la clave** dentro de ese espacio, en «API keys». Solo se enseña una vez.
5. **Escríbela en «Ajustes»**, en «Inteligencia artificial»:

   | Campo | Valor |
   |---|---|
   | Proveedor | Claude (Anthropic) |
   | Clave de API | La que acabas de crear |
   | Modelo | `claude-opus-5-6` |
   | Dirección | `https://api.anthropic.com` |
   | Precio de lo que lee | 4 |
   | Precio de lo que escribe | 20 |

   No la pegues en un chat, en un correo ni en el repositorio.
6. **Guarda.** Vale al momento, y «Análisis» dirá «Conectado con Claude».

Para gastar menos, cambia el modelo a `claude-sonnet-5-6` con precios 2 y 10
([modelos y precios](https://platform.claude.com/docs/en/about-claude/pricing)). Para apagarlo, elige
«Apagada» como proveedor. Para revocarlo, borra la clave en la consola.

### Una suscripción no es una clave de API

| | Suscripción (ChatGPT Plus, Claude Pro…) | Clave de API |
|---|---|---|
| Para qué es | Hablar con la IA en la web o la aplicación del proveedor | Que otro programa use la IA |
| Cómo se paga | Cuota mensual | Por uso |
| Vale aquí | No | Sí |

- **Anthropic** no permite que otras aplicaciones usen la sesión de una suscripción de Claude:
  hay que usar una clave de su consola
  ([condiciones](https://code.claude.com/docs/en/legal-and-compliance)).
- **OpenAI** permite desde septiembre de 2026 usar el plan de ChatGPT en aplicaciones de código abierto
  o instaladas en el propio equipo
  ([condiciones](https://developers.openai.com/siwc/token-sharing-open-source)). No aclara el caso de
  un repositorio privado, y una aplicación alojada o de pago necesita su aprobación. No está programado.
- **Google** distingue la clave gratuita de la de pago. Con la gratuita usa los textos para mejorar sus
  productos, y su API no es para uso de consumidor
  ([condiciones](https://ai.google.dev/gemini-api/terms)). Usa la de pago y lee las condiciones antes.

### Otros proveedores

1. Crea la clave en la web del proveedor. Pon allí un límite de gasto y carga poco saldo.
2. En «Ajustes», en «Inteligencia artificial», escribe los datos de **un** bloque de los de abajo, o ponlos en
   `.env` y ejecuta `docker compose up -d`. No pegues la clave en un chat, en un correo ni en el repositorio.
3. «Análisis» dirá con quién está conectado.

Para apagarlo, elige «Apagada» como proveedor. Para revocarlo, borra la clave en la web del
proveedor.

OpenAI ([modelos y precios](https://developers.openai.com/api/docs/pricing)):

```sh
AI_PROVIDER=openai
AI_URL=https://api.openai.com
AI_MODEL=gpt-6.2-sol
AI_PRICE_INPUT=2
AI_PRICE_OUTPUT=10
AI_USER_EMAIL=el-correo-con-el-que-entras
AI_KEY=
```

Gemini, con una clave de pago ([modelos y precios](https://ai.google.dev/gemini-api/docs/pricing)):

```sh
AI_PROVIDER=gemini
AI_URL=https://generativelanguage.googleapis.com
AI_MODEL=gemini-3.1-pro-preview
AI_PRICE_INPUT=2
AI_PRICE_OUTPUT=12
AI_USER_EMAIL=el-correo-con-el-que-entras
AI_KEY=
```

Un modelo en tu propio ordenador, con Ollama o similar. No sale nada del equipo ni cuesta dinero, pero
necesita un ordenador potente, la calidad es menor y suele admitir menos texto:

```sh
AI_PROVIDER=compatible
AI_URL=http://host.docker.internal:11434
AI_MODEL=el-modelo-que-hayas-descargado
AI_USER_EMAIL=el-correo-con-el-que-entras
```

`compatible` sirve también para otro proveedor que use el formato de OpenAI; entonces hacen falta la
clave y los precios. Los precios de `AI_PRICE_…` son dólares por millón de tokens y solo sirven para
calcular el gasto. Si los escribes mal, el límite falla: por eso conviene el del proveedor.

### Otras IA, para comparar

En «Ajustes», «Añadir una IA» suma otra a la lista, hasta diez además de la principal, con los mismos datos que
esta. Sirven para otro proveedor o para otro modelo del mismo; en ese caso la clave puede quedar vacía y se usa la
principal, solo si la dirección es la misma. No buscan documentos ni leen noticias.

Cada una lleva un número desde el 2, y sus ajustes son `AI2_…`, `AI3_…`, también en `.env`. Un análisis guarda el
número de la IA que lo hizo, así que nunca se repite: «Quitar de la lista» deja sus valores guardados vacíos, sin
clave. Por eso, si se quita una que estaba en `.env`, esas líneas dejan de contar; para volver a tenerla, añádela
desde «Ajustes».

## Comparar lo que dicen varias IA

En un análisis terminado, «Pedir la opinión de otra IA» prepara el mismo análisis para otra de las conectadas:

- Parte de los documentos ya leídos, con el mismo precio y el mismo cambio, así que no paga la búsqueda. No ve lo
  que concluyó la primera.
- No envía nada hasta que se confirma en la pantalla siguiente, que dice a quién va y cuánto puede costar.
- Sigue con esa IA hasta el final, también al actualizarlo. Si se desconecta a medias, se para y lo dice.

«Comparar resultados» (`cartera/versus.py`) pone lado a lado hasta cuatro análisis de una compañía: el valor de los
tres escenarios frente a la cotización, los supuestos que los separan con su efecto por acción, los veredictos y los
argumentos. Las cuentas son las mismas para todos, así que la diferencia está en los supuestos. Avisa de lo que
cambia además de la IA: documentos, cotización o fecha. No dice cuál acierta, y no cuesta nada.

## Qué sale del ordenador

| Sale, solo al pulsar «Enviar y analizar» | No sale nunca |
|---|---|
| Nombre de la compañía | Cartera, operaciones, importes y cuentas |
| Los documentos que has añadido, con su título y fecha, y las direcciones oficiales que se leen | Tu correo |
| Lo que han escrito los agentes anteriores, con el valor calculado, la cotización que indicaste y el resumen de la acción en el último año | La clave de Interactive Brokers |
| La clave de API, solo al proveedor al que pertenece | |

El proveedor sabe qué compañía te interesa. Si pides análisis de tus valores, quien vea esas peticiones juntas
podría deducir tu cartera. La pantalla lo recuerda antes de cada envío. Con un modelo local no lo sabe nadie. Pega solo documentos públicos.

Conservación y entrenamiento con la API de pago, según cada proveedor:

- Anthropic borra los datos en 30 días, con excepciones
  ([página](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)).
  No entrena con ellos, salvo que envíes comentarios o lo autorices
  ([página](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training)).
- OpenAI no entrena con ellos salvo que lo actives, y guarda registros de abuso hasta 30 días
  ([página](https://developers.openai.com/api/docs/guides/your-data)).
- Google no los usa para mejorar productos en el servicio de pago y los guarda un tiempo limitado
  ([condiciones](https://ai.google.dev/gemini-api/terms)).

## Cuánto cuesta

El primer análisis real, con Claude Opus 5.6 y la búsqueda incluida, se quedó en 3,99 USD como máximo, contando
la caché a precio entero. Lo normal es unos 3 USD. Con unas 60 páginas pegadas y sin buscar, son estimaciones:

| Modelo | Coste aproximado |
|---|---|
| Claude Opus 5.6 | 1,5 a 2,5 USD |
| GPT-6.2 Sol | 0,5 a 1 USD |
| Gemini 3.1 Pro | 0,6 a 1,2 USD |
| Claude Haiku 5.5 o GPT-6 Luna | Menos de 0,10 USD, con peor criterio |
| Modelo local | 0 |

Antes de enviar, la pantalla calcula el máximo posible, que es bastante mayor porque supone que cada
agente escribe todo lo que puede. El programa no hace una petición si con ella podría pasar de
`AI_MAX_USD`, 5 USD por análisis si no lo cambias. En una minera con muchos sondeos conviene subirlo a 7: leer y
copiar las tablas añade unos 0,6 USD, una estimación sin medir todavía con un análisis real. En una petrolera que
explora pasa lo mismo. La pantalla dice cuánto es antes de empezar, y avisa si tu máximo no llega.

**Actualizar ahorra, pero menos de lo que parece.** Lo más caro es lo que escriben los agentes, no lo que leen, y
la valoración y las dos revisiones se repiten siempre. Con Opus, unas 60 páginas antiguas y pocas nuevas,
el ahorro estimado está entre un 15 y un 50 %. La pantalla da la de cada caso antes de enviar.

**Buscar los documentos** añade unos 1,1 USD con Sonnet: unos 320.000 tokens leídos y 10 búsquedas a 0,01 USD
([precios](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool)). A cambio, los agentes
leen fragmentos y no documentos enteros. No se lee un documento si, por grande que fuera, pudiera hacer pasar del máximo.

**Qué se guarda en la caché de Anthropic.** Leer de la caché cuesta el 5 % de la entrada normal con Claude Opus 5.6, y
escribir en ella, un 25 % más. Los fragmentos de los documentos van en `system`, iguales para todos los agentes;
después van las cifras, que reciben casi todos, y lo que comparten el contrario y el auditor
(`agents.prompt_parts`). Lo propio de cada uno va al final. Dos cosas borran la caché y no deben volver:

- Imponer un esquema distinto a cada agente con `output_config.format`
  ([documentación](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)). Hasta el 28 de
  diciembre de 2026 se hacía así, y cada agente pagaba otra vez los documentos enteros. Ahora el esquema se pide por
  escrito y el programa comprueba la respuesta, como antes. Si no vale, la repetición sí lo impone.
- Cambiar entre agentes de un mismo análisis las reglas de `system_text`, el modelo o el nivel de esfuerzo.

La búsqueda usa la caché porque relee sus propios pasos. La lectura de un documento, no: se lee una vez y guardarlo
costaría un 25 % más. El ahorro calculado es de 1 a 1,4 USD por análisis completo, sin medir todavía con uno real. Se
comprueba en «Ajustes»: desde el segundo agente, casi todos los tokens de documentos deben salir «de la caché».

**Adjuntar los documentos no abarata por sí solo.** Lo que se pega entero va a los agentes, que usan el modelo caro; de lo
que se busca solo les llegan los fragmentos citados. Un PDF que se lee en la web se paga por texto y por la imagen de
cada página ([documentación](https://platform.claude.com/docs/en/build-with-claude/pdf-support)).

**Ver lo gastado.** «Ajustes» reparte el consumo por pasos y por análisis (`cartera/usage.py`), con los tokens
leídos, los que salieron de la caché y los escritos. Es un registro propio, no la factura: el coste sale de los
precios configurados y va redondeado al alza. La lectura de la caché se cuenta al 10 % del precio normal,
aunque con Claude 5.6 cueste el 5 %. De lo gastado antes del 27 de diciembre de 2026 solo se conoce el total.

## Decisiones tomadas

| Decisión | Por qué |
|---|---|
| El orden lo lleva el programa, no un agente jefe | Es previsible, más barato y se puede probar |
| Los siete agentes no navegan; solo lo hace quien reúne los documentos, y en webs oficiales | Una web puede contener órdenes ocultas para la IA, y SEDAR+ y ASX prohíben la descarga automática |
| Los PDF los lee Claude, no la aplicación | Evita una dependencia nueva |
| Las cuentas las hace el programa | Un modelo de IA se equivoca al calcular |
| Una clave en «Ajustes» o en `.env`, para una sola persona | Es como se guarda la de Interactive Brokers: ver [seguridad.md](seguridad.md#claves) |
| Sin las bibliotecas de cada proveedor | Menos código ajeno, y todos se tratan igual |
| Un análisis cada vez, con gasto máximo | Evita sorpresas en la factura |
| Los agentes no ven tus posiciones | El análisis no lo necesita |
| Actualizar repite siempre las dos revisiones | Sin ellas saldría más barato, pero solo confirmaría lo anterior |

### Para distribuir la aplicación

Hay dos formas de que cada persona pague su propio uso. Propuesta: **empezar con la clave propia**.

| | Clave propia | Facturación enlazada de Claude (en beta) |
|---|---|---|
| Qué hace la persona | Crea una clave y la escribe en ajustes | Aprueba la conexión en la web de Anthropic |
| Quién guarda la clave | La aplicación, cifrada | Nadie: la aplicación no la recibe |
| Por qué organización pasan los datos | La de esa persona | La de quien ofrece la aplicación, que asume más responsabilidad |
| ¿Sirve el crédito de los planes Max, Ultra y Team? | Sí | No |
| ¿Sirve con OpenAI, Gemini o un modelo local? | Sí | No, solo con Claude |

La enlazada es más cómoda y evita custodiar claves, así que conviene revisarla cuando la aplicación esté
alojada y deje de ser beta. Quien se conecta necesita igualmente una organización de API con saldo comprado
([condiciones](https://support.claude.com/en/articles/18467148-use-your-claude-platform-account-in-a-third-party-app)).
La clave por usuario, cifrada, está entre las condiciones de [seguridad.md](seguridad.md).

## El ejemplo

«Análisis» incluye el de Cobre Valdeluna, una compañía inventada, como sus cifras, sondeos y documentos. Está en
`cartera/data/ejemplo_analisis.json`. No uses una compañía real: publicar su valoración puede tomarse por una
recomendación de inversión. El circuito de la aplicación se ha probado con un proveedor simulado; **ningún
modelo real lo ha recorrido todavía**.

## Dónde está cada cosa

| Archivo | Contenido |
|---|---|
| `cartera/geology.py` | Sondeos: comprobación de la tabla, cuentas y dibujos |
| `cartera/venture.py` | La caja de quien aún no produce |
| `cartera/prospects.py` | Prospecciones de petróleo y gas: comprobación, cuentas y dibujo |
| `cartera/agents.py` | Papeles, instrucciones, comprobaciones y orden |
| `cartera/ai.py` | Conexión con cada proveedor y límites |
| `cartera/gather.py` | Búsqueda y lectura de documentos oficiales |
| `cartera/usage.py` | Registro del consumo por pasos |
| `cartera/valuation.py` | Cuentas |
| `cartera/chapters.py` | Capítulos y semáforo |
| `cartera/remarks.py` | Conclusión y notas de la persona |
| `cartera/studies.py` | Compañía, historial, actualización y qué ha cambiado |
| `tests/test_agents.py`, `tests/test_studies.py`, `tests/test_gather.py`, `tests/test_valuation.py` | Pruebas |
