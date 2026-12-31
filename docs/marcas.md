# Distintivos de los servicios

«Ajustes» y los avisos de «Activar función» enseñan junto a cada servicio un cuadro con dos o tres letras y un color.
Son dibujos propios (`MARKS` en `cartera/connections.py` y `.service-mark` en `app.css`), no logotipos. No se descarga nada
al abrir la pantalla, así que ningún tercero se entera.

No usamos los logotipos oficiales porque la aplicación se va a distribuir y, consultado el 28/12/2026:

| Servicio | Qué dicen |
|---|---|
| OpenAI | «Don't use the logo without permission or outside OpenAI's terms» ([normas](https://openai.com/brand/)) |
| Claude (Anthropic) | Solo con permiso y en materiales aprobados antes ([normas](https://assets.claude.com/f7874b435aabdaee5f836e888b4439b9b56a934b.pdf)) |
| Gemini (Google) | Los iconos de producto, solo si hace falta y nunca solos. Para una API, el nombre en texto ([normas](https://partnermarketinghub.withgoogle.com/brands/google/use-cases/product-co-branding/)) |
| SEC | No permite a entidades privadas usar su sello ([aviso](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-alerts/updated-13)) |
| Interactive Brokers | Marcas registradas. El contenido de su web, solo para uso personal salvo permiso escrito ([aviso](https://www.interactivebrokers.com/en/general/homepage-disclosures.php)) |
| DeGiro | Prohíbe reproducir el contenido de su web sin permiso escrito ([aviso](https://www.degiro.com/uk/disclaimer)) |
| YouTube (Google) | No hemos consultado sus normas sobre el logotipo: solo se nombra en texto |
| EODHD y Finnhub | No hemos encontrado normas sobre su logotipo, así que tampoco hay permiso |

Nombrar el servicio en texto para decir con qué se conecta la aplicación es otra cosa, y es lo que hacemos.

Los colores no son los de cada marca, a propósito: el cuadro no debe parecer una versión de su logotipo. Si un
proveedor da permiso por escrito, guarda aquí la referencia, pon su archivo en `cartera/static` tal como lo entrega y
no lo enlaces desde su web.
