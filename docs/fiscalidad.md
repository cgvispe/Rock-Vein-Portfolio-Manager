# Fiscalidad: reglas, fuentes y dudas

Revisado el 28 de diciembre de 2026. IRPF de España. La primera tabla vale para el territorio común; lo que
cambia en Navarra y el País Vasco está en «Zonas forales». Es una estimación, no
asesoramiento: confírmala con un asesor antes de declarar.

Las consultas de la Dirección General de Tributos (DGT) se han leído en resúmenes de los textos
publicados por terceros o de la web de la Agencia Tributaria, no en el buscador oficial, que no era
accesible. Conviene cotejarlas.

| Regla | Qué hace la aplicación | Apoyo | Seguridad |
|---|---|---|---|
| Orden de venta | FIFO por ISIN, con todas las cuentas juntas y gastos incluidos | Art. 37.2 de la Ley del IRPF | Alta |
| Divisa, acciones | Ganancia en la divisa, convertida al cambio del BCE del día de la venta | V0282-22, que sigue a V1740-17, V2422-20 y V0775-21 | Alta, aunque muchos brókers convierten compra y venta por separado. Se muestra también ese total |
| Divisa, fondos | Compra y venta, cada una al cambio de su día | V0775-21 | Media |
| Compra y venta en divisas distintas | El coste pasa a la divisa de venta al cambio del día de compra | — | Interpretación |
| Comisión por cambio automático de divisa (AutoFX de DeGiro) | Se suma a los gastos de la operación | — | Interpretación |
| Recompra, EE. UU. | 2 meses antes o después | V0778-25 (5 de mayo de 2025). Sustituye en la práctica a V0183-23, que decía un año | Alta mientras siga vigente la Decisión (UE) 2017/2320 |
| Recompra, Australia | 2 meses | Decisión (UE) 2017/2318, del mismo tipo | Interpretación |
| Recompra, Canadá | 1 año | La Decisión (UE) 2016/2273 solo se refiere a derivados | Interpretación prudente |
| Recompra, Reino Unido | 1 año | No se ha localizado una decisión de equivalencia | Interpretación prudente |
| Recompra, fondos sin cotizar | 1 año | Art. 33.5.g | Media |
| Qué compras bloquean | Las previas, hasta los títulos que quedan; las posteriores, todas. Una compra no bloquea dos pérdidas. Exenta la única compra del periodo si antes no había títulos | V0183-23, V2481-20 y manual de Renta 2025 | Alta |
| Cuándo se recupera | Al vender sin nueva recompra, por orden de antigüedad | V0248-18, reproducida en las pruebas, y manual de Renta 2025 | Media: el reparto por títulos es nuestro |
| Ejercicio de la venta | El de la liquidación, estimada | V5289-26, conocida solo por un artículo | Interpretación. Vender antes de la fecha límite evita la duda |
| Compensación | 25 % entre categorías y 4 años | Art. 49 y manual de Renta 2025 | Alta |
| Tipos | 19, 21, 23, 27 y 30 % desde 2025 | Art. 66 y 76 | Alta |

## País y zona

Se eligen en «Ajustes», o en «Fiscalidad» si falta la zona. Sin zona no se calcula nada: no se supone
ninguna. Fuera de España, «Fiscalidad» dice «Próximamente». Canarias, Ceuta y Melilla van en territorio común;
la deducción por residir en Ceuta o Melilla no se calcula.

## Zonas forales

Las reglas están en `cartera/tax_zones.py`. Lo que no aparece aquí se calcula como en territorio común.

| Regla | Navarra | Álava, Bizkaia y Gipuzkoa | Seguridad |
|---|---|---|---|
| Tipos del ahorro, 2026 | 20 % hasta 6.000 €, 22 % hasta 10.000, 24 % hasta 15.000, 26 % hasta 200.000, 27 % hasta 300.000 y 28 % | 19 % hasta 7.500 €, 20 % hasta 15.000, 22 % hasta 30.000, 24 % hasta 50.000, 25,5 % hasta 90.000, 26 % hasta 120.000, 26,5 % hasta 240.000, 27 % hasta 300.000 y 28 % | Media: resúmenes de terceros que coinciden, no los boletines |
| Tipos del ahorro, 2025 | Los mismos | 20 % hasta 2.500 €, 21 % hasta 10.000, 22 % hasta 15.000, 23 % hasta 30.000 y 25 % | Media: un resumen de BBVA |
| Pérdidas contra dividendos e intereses | Hasta el 25 %, cuatro años (art. 54) | No se compensan. Solo contra ganancias, cuatro años (art. 66) | Alta: texto de la norma, manual de Gipuzkoa y una resolución de Bizkaia |
| Coste actualizado | No | Se multiplica por el coeficiente del año de compra, también si hay pérdida (art. 45.2) | Alta para 2021-2026: tablas de Gipuzkoa, iguales a las de Álava (2023-2026) y Bizkaia (2025 y 2026) |
| Coste actualizado en otra divisa | — | El coeficiente se aplica antes de pasar a euros | Interpretación |
| Dividendos exentos | No | 1.500 € al año, sin contar fondos (art. 9.24) | Alta. Que valga para dividendos extranjeros es interpretación. Un fondo cotizado que el bróker presente como acción se cuenta como acción |
| Recompra | Dos meses o un año (art. 39.6) | Dos meses o un año | Alta. Qué bolsa extranjera cuenta como mercado oficial sigue a la DGT, que no vincula a las haciendas forales |

- No se calculan, pero se avisa: la exención de Navarra si las ventas del año no pasan de 3.000 € (art. 39.5.d) y
  el gravamen especial vasco del 3 % para ventas de acciones cotizadas de menos de 10.000 € al año.
- **Pendiente cada diciembre:** añadir a `BASQUE_UPDATES` la tabla del año siguiente. Para 2027 Bizkaia aprobó
  la suya (Decreto Foral 102/2026), pero no se ha podido leer entera. Hasta añadirla, las ventas vascas que se
  liquiden en 2027 salen sin resultado y con el motivo.

Fuentes: [coeficientes de Gipuzkoa](https://www.gipuzkoa.eus/es/web/ogasuna/impuestos/renta/coeficientes-actualizacion-2026),
[de Álava](https://www.fiscal-impuestos.com/alava-coeficientes-actualizacion-2026-irpf-is-transmisiones-patrimoniales)
y [de Bizkaia](https://www.fiscal-impuestos.com/bizkaia-coeficientes-irpf-is-actualizacion-2026-transmisiones-patrimoniales);
[base imponible](https://www.gipuzkoa.eus/documents/2456431/2906281/9.BASE+IMPONIBLE.PDF/02983af9-f910-e468-76fe-8c800e206f94)
y [ganancias](https://www.gipuzkoa.eus/documents/2456431/20361552/6.+GANANCIAS+Y+PERDIDAS+PATRIMONIALES.pdf/eece6fd7-0f7b-c018-23ba-b45b86475481)
en el manual de Gipuzkoa; [dividendos en Bizkaia](https://www.iberley.es/legislacion/articulo-9-irpf-bizkaia);
[art. 39](https://www.iberley.es/legislacion/articulo-39-tr-ley-impuesto-sobre-renta-personas-fisicas-irpf) y
[art. 54](https://www.iberley.es/legislacion/articulo-54-tr-ley-impuesto-sobre-renta-personas-fisicas-irpf) de Navarra;
tipos [vascos](https://guiafiscal.es/irpf/pais-vasco/), [navarros](https://guiafiscal.es/irpf/navarra/) y
[de 2025](https://www.bbvamijubilacion.es/blog/escalas-de-gravamen-y-tipos-impositivos-del-irpf-en-pais-vasco-navarra-y-en-el-resto-de-espana/).

## Qué no calcula

- Ganancias por cambiar a euros la divisa cobrada, deducción por retenciones extranjeras, mínimo
  personal y otras rentas.
- Derivados y bonos, traspasos entre fondos y fusiones o escisiones: avisa cuando los encuentra.
- Ventas a las que les falta una compra o cuyos títulos no cuadran: las señala y no las suma.
- El coste de derechos y acciones liberadas.

## Informe para el gestor

Se genera en el propio equipo, por ejercicio: Excel con fórmulas y una página que el navegador guarda
en PDF. No lleva el correo ni el número de cuenta completo. `cartera/xlsx.py` escribe el libro sin
dependencias. Una vez descargado, el archivo ya no lo protege la aplicación.

## Añadir otro país

`cartera/tax_es.py` contiene solo reglas españolas y no usa la base de datos. `cartera/tax.py`
prepara los datos. Un país nuevo necesita su propio archivo de reglas, y que `tax.available` y `tax.zone` lo
reconozcan.
