# Liquidez y estrés de mercado

[Panel público](https://nico199723.github.io/radar-cedears/liquidez/) · [Ejecuciones](https://github.com/Nico199723/radar-cedears/actions/workflows/actualizar.yml) · [Pesos](config/liquidez.json) · [Agenda](data/agenda.json) · [Bonos](data/bonos_ia.csv)

Entrá en **Liquidez** desde las pestañas del radar. **Índices** usa el mismo SPY, QQQ, VIX y estado macro del radar. El panel es informativo e independiente de las señales, las compras y el simulador. En los gráficos se puede tocar, mover el puntero o usar las flechas del teclado.

## Activación

1. Registrá una clave personal en [FRED](https://fredaccount.stlouisfed.org/apikeys). En GitHub, entrá en **Settings → Secrets and variables → Actions → [New repository secret](https://github.com/Nico199723/radar-cedears/settings/secrets/actions/new)**. Usá el nombre exacto `FRED_API_KEY`. Pegá el valor en **Secret** y confirmá con **Add secret**. Solo la necesita Python durante la descarga. No la guardes en archivos, variables de Pages ni commits.
2. En [Settings → Pages](https://github.com/Nico199723/radar-cedears/settings/pages), seleccioná **Build and deployment → Source → GitHub Actions**. Si ya está seleccionado, no hay que cambiarlo. En **Actions**, habilitá los flujos si están pausados.
3. En [Actualizar radar CEDEARs](https://github.com/Nico199723/radar-cedears/actions/workflows/actualizar.yml) elegí **Run workflow → main → Run workflow**. La actualización de una clave por sí sola no dispara una corrida. Revisá el paso de liquidez y el despliegue. En el panel, abrí **Metodología, pesos y fechas de las series** para comprobar la fecha y fuente de cada una.
4. Para probar solo el cálculo, elegí [Comprobar fuentes de liquidez](https://github.com/Nico199723/radar-cedears/actions/workflows/liquidez-check.yml) en `main`. Este control no publica en Pages. Los controles de pull requests consultan únicamente fuentes públicas sin la clave.

## Qué se actualiza

El mismo flujo publica todo `docs/` en una sola operación. Los horarios `3 16 * * 1-5` y `5 21 * * 1-5` corresponden a las 13:03 y 18:05 de Argentina de lunes a viernes. GitHub puede iniciar la corrida más tarde. En la primera corrida, al vencer la caché o si falta una serie se pide el histórico. Desde el viernes se renuevan una vez por semana las series semanales y se comprueba si ya cambió el dato mensual. Los cambios en los archivos de carga también disparan la actualización. Los cambios fijos de moneda se descargan una sola vez por fecha de referencia.

| Ruta | Para qué sirve |
| --- | --- |
| `.github/workflows/actualizar.yml` | Cron, restauración de la caché, pruebas, cálculo y publicación del radar completo |
| `.github/workflows/liquidez-check.yml` | Comprobación web en cinco tamaños y consulta de fuentes sin despliegue |
| `config/liquidez.json` | Pesos, fecha de cambio, costo y tope del fondeo, parámetros de agenda y fecha base |
| `data/agenda.json`, `data/bonos_ia.csv` | Únicas entradas manuales |
| `scripts/liquidez.py` | Coordinación de descargas y escritura atómica por módulo |
| `scripts/liquidez_fuentes.py` | Conexiones, unidades, frecuencia, validación y caché |
| `scripts/liquidez_modelo.py`, `scripts/liquidez_manual.py` | Cálculos de mercado y escenarios manuales |
| `docs/liquidez/` | Página, estilos, JavaScript y marca SVG |
| `docs/data/` | Salidas generadas en Actions. Incluye `estado.json`, `liquidez.json`, `curvas.json`, `fuerza.json`, `dxy.json`, `agenda.json` y `bonos_ia.json` |
| `tests/test_liquidez.py`, `tests/liquidez_ui.py` | Pruebas aisladas de cálculos, fallas y navegación en Chrome |

El navegador solo lee JSON del mismo sitio. Python guarda las series fuera de Pages, en `.cache/liquidez/`. La caché de Actions restaura las series y las salidas anteriores. Si se pierde, el script intenta recuperar cada módulo publicado. No se versionan las descargas de mercado. Una falla o retroceso de fecha conserva el corte anterior, con la incidencia en `estado.json`. En fuerza relativa se conserva individualmente cada ETF afectado. Sin histórico previo se muestra **Pendiente**. Las fechas del corte no se reemplazan por el reloj de ejecución.

## Modelo y supuestos

Se usa una observación por viernes y un corte parcial con el último día observado entre VIX y MOVE. Para cada fecha se toma el dato disponible en o antes de esa fecha, con tolerancia por frecuencia. Los períodos de M2 se alinean en un mismo mes y se incorporan al final del mes siguiente. El gráfico es una reconstrucción con las series actuales y sus revisiones. No es un backtest con las publicaciones originales de cada fecha.

| Componente | Serie y transformación | Peso y sentido |
| --- | --- | --- |
| Fed neta | `(WALCL − WTREGEN) / 1.000 − RRPONTSYD` en miles de millones de USD, variación a 13 semanas | +24% |
| M2 global aproximada | M2 de EE. UU., zona euro, China y Japón a cambio fijo, variación a 13 semanas | +18% |
| Dólar amplio | DTWEXBGS a 13 semanas | −14% |
| Crédito HY | BAMLH0A0HYM2 en % | −11% |
| Crédito de menor calidad | 100 × (BAMLH0A3HYC − BAMLH0A1HYBB) en pb | −9% |
| Volatilidad | VIXCLS y ^MOVE de Yahoo Finance | −8% y −6% |
| Estrés y condiciones financieras | STLFSI4 y NFCI | −5% cada uno |

Los pesos positivos del archivo suman 1. El código aplica los signos de la tabla. Cada z usa media y desvío poblacional móviles de tres años. El puntaje es `100 × Φ(suma de z con signo y peso − penalización)`. Un componente ausente no recibe un cero. [ICE a través de FRED](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) limita la historia inicial a tres años. Para reconstruir el año previo se identifican ventanas parciales, con al menos 100 semanas por indicador y 150 en el último corte. La caché va completándolas. En **Puntos**, los aportes se reparten por la pendiente media de Φ desde 0 hasta el agregado sin fondeo. Desde 50, suman el valor final salvo redondeo. En **Z** se ven las contribuciones antes de Φ.

Se usa SOFR menos IORB en pb, solo el exceso positivo. Resta 0,03 z por pb con tope de 0,50 z. Después se calcula el colchón como `100 × (WRESBAL / 1.000 + RRPONTSYD) / TLAACBW027SBOG`. Bajo 11% se descuentan 2,1 puntos por punto porcentual faltante, con tope de 5,2 y piso de cero en el puntaje. Se convierte ese costo a z equivalente con Φ inversa. Los bloques de flujo y riesgo muestran la media ponderada de los z orientados. Caja muestra la penalización en z equivalente. Los parámetros son hipótesis editables, sin calibración a los valores de las capturas.

Bandas sobre el valor publicado a un decimal. Sequía por debajo de 20, ajuste de 20 a 39,9, neutral de 40 a 59,9, expansión de 60 a 80 e inundación desde 80,1. La próxima banda es la superior y la distancia a neutral lleva signo.

## Fuentes y lectura

- [FRED](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) es la fuente principal de las series macro de EE. UU. Si falla la API se prueban las exportaciones CSV de FRED y ALFRED. La [publicación H.10](https://www.federalreserve.gov/releases/h10/) puede actualizar el dólar amplio con varios días de rezago. WALCL es el nivel del miércoles y WTREGEN es un promedio semanal. La liquidez neta combina esos datos con el RRP diario y debe leerse como aproximación.
- La [serie histórica de China en FRED](https://fred.stlouisfed.org/series/MYAGM2CNM189N) se detiene en 2019. Se suma M2SL con [BCE](https://data.ecb.europa.eu/data/datasets/BSI/BSI.M.U2.Y.V.M20.X.1.U2.2300.Z01.E), [Eastmoney](https://data.eastmoney.com/cjsj/hbgyl.html) y [BoJ](https://www.stat-search.boj.or.jp/ssi/mtshtml/md02_m_1_en.html). Son agregados con definiciones y ajustes de estacionalidad distintos. Se expresan en miles de millones de moneda local. Se fija el cambio del 03/01/2023 usando `USD + EUR × DEXUSEU + CNY / DEXCHUS + JPY / DEXJPUS`. El agregado aproxima cuatro economías. No mide balances de bancos centrales.
- Las tasas DGS3MO, DGS2, DGS5, DGS10 y DGS30 usan el último corte común. Respaldo oficial mediante [XML del Tesoro](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed). Cada spread es tasa larga menos corta, en pb. Cambios frente a la última rueda disponible a 7 y 91 días. El estado cuenta desde el último cambio de signo o desde el inicio visible de la serie.
- [Yahoo Finance](https://finance.yahoo.com/quote/DX-Y.NYB/) aporta DX-Y.NYB, ^MOVE y precios ajustados de los ETF. DXY usa la hora de la cotización cuando está disponible, en hora argentina. Calcula la variación frente a la rueda previa y al cierre disponible 7 días atrás. El RSI diario de Wilder arranca con las medias de los primeros 14 cambios, luego actualiza con `(13 × media anterior + cambio) / 14` por separado para ganancias y pérdidas. Los botones solo recortan el gráfico.
- RS es el percentil del cambio del ratio ETF/SPY a 91 días respecto de sus últimas 252 observaciones, con un mínimo de 220. Empates en rango medio. RS 80 significa que esa relación superó aproximadamente el 80% de su propia historia reciente. El texto sectorial es una interpretación condicional. Las curvas, RS, el DXY y los bonos no agregan puntos.
- Los datos públicos pueden llegar con distinta demora. El panel marca el estado general si faltan corridas durante más de 4 días y la antigüedad de cada módulo por separado. Umbrales de ingesta en días naturales: Yahoo 4, FRED diario 6, dólar amplio 11, semanal 17 y mensual 88 desde el primer día del mes. La agenda señala antigüedad a los 35 días y el CSV a los 7. Revisá siempre la fecha de corte.

## Agenda

Editá [data/agenda.json](data/agenda.json), actualizá `actualizado` y guardá el cambio. Cada elemento de `eventos` lleva `fecha`, `evento`, `estado`, `fuente` y `url` HTTPS. Las fechas son AAAA-MM-DD. `fin` y `nota` son opcionales. Se admiten Verificado, Estimado, Tentativo, Fecha estimada, Supuesto oficial y Fecha oficial. El estado identifica la evidencia del evento, no garantiza el impacto.

Cargá `impacto_usd` en dólares enteros con signo, sin separadores. `null` deja la estimación abierta y 0 indica efecto mecánico nulo. También podés usar solo `objetivo_tga_usd` para calcular la liberación de fondos desde WTREGEN. Cada fila calcula por separado `puntaje observado + 2 × impacto_usd / 100.000.000.000`, limitado a 0–100. La hipótesis dura 91 días desde el evento o el fin del intervalo y después vence. Las filas vencidas se archivan. No se vuelven a sumar eventos pasados a la serie observada.

La carga inicial se apoya en el [calendario de la Fed](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), las [operaciones anunciadas por la Fed de Nueva York](https://www.newyorkfed.org/markets/domestic-market-operations/monetary-policy-implementation/treasury-securities/treasury-securities-operational-details), las [recompras tentativas](https://home.treasury.gov/system/files/221/Tentative-Buyback-ScheduleQ42026.pdf) y los [supuestos del Tesoro](https://home.treasury.gov/news/press-releases/sb0675/). Las reinversiones se excluyen del flujo nuevo. Los montos máximos no garantizan compras netas.

## Bonos

En [Bonos IA](https://nico199723.github.io/radar-cedears/liquidez/#bonos) el botón **Abrir BondTerminal** lleva al [BT AI Infra Spread Index](https://bondterminal.com/ai-infra-spread) en otra pestaña. La fecha de cierre y los spreads externos se consultan allá. El radar no descarga ni republica esos valores. El enlace funciona incluso cuando falta el JSON de la canasta.

BondTerminal [promedia los spreads de cada emisor y toma la mediana entre emisores](https://bondterminal.com/methodology/ai-infra-spread). Su universo puede cambiar. El radar mantiene una canasta fija de 24 bonos con promedios simples por título. Las dos medidas quedan fuera del puntaje de liquidez y se consultan por separado.

### Carga manual de la canasta

Antes del primer corte podés desplegar los seis grupos. Las tarjetas, la tabla y las barras aparecen al cargar datos. Verificá el emisor, la serie, el cupón y el vencimiento de cada bono. Por ejemplo, [Black Pearl Compute 6,125 % con vencimiento en febrero de 2031](https://www.sec.gov/Archives/edgar/data/1089951/000094040026035732/primary_doc.xml) figura como `BLKPRL`. Cargá únicamente cifras que puedas publicar en un sitio abierto.

1. Abrí [data/bonos_ia.csv](data/bonos_ia.csv) y tocá el lápiz. Mantené los encabezados, seis grupos y 24 nombres únicos. Se puede corregir un rótulo manteniendo el grupo.
2. Dejá `fecha_base` en 2026-09-28 y completá `base_pb` una vez. Para cambiar el período de referencia actualizá también `bond_base` en la configuración.
3. Cargá `fecha_previa`, `previo_pb`, `fecha_corte` y `ultimo_pb`. Usá fechas AAAA-MM-DD iguales para toda la canasta. Los spreads van en puntos básicos con punto decimal, sin símbolo ni separador de miles. Usá la misma curva, convención de spread y hora de corte en cada comparación.
4. En `opero` poné `si`, `no` o dejalo vacío si no lo sabés. Ante falta de precio dejá la celda vacía. Si reportás un precio arrastrado, indicá `no` y repetí el spread anterior. Un 0 en el cambio puede ser falta de negociación.
5. Guardá el CSV en UTF-8 separado por comas y confirmá el cambio. Para el próximo corte mové fecha y spread actuales a las columnas previas y cargá los nuevos. Los promedios son simples, sin ponderar por monto o plazo. Cada cambio usa únicamente pares comparables. Una edición inválida conserva el último corte y marca la incidencia.

### Viabilidad de una serie propia · 17 de diciembre de 2026

La [curva diaria del Tesoro](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) permite interpolar una referencia por plazo. Falta una fuente diaria por emisión con cobertura de los 24 títulos y permiso de publicación. El [catálogo público de FINRA](https://developer.finra.org/catalog) ofrece estadísticas agregadas de deuda corporativa y 144A. El [archivo de operaciones de cierre de TRACE](https://www.finra.org/rules-guidance/rulebooks/finra-rules/7730) es arancelado. [OHLC](https://ohlc.io/docs/bond-yields) reserva la serie de bonos para planes comerciales. Los [términos de BondTerminal](https://bondterminal.com/terms) limitan la exhibición de datos de la API.

Para investigar una frecuencia menor se pueden cruzar las [tenencias N-PORT de la SEC](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets) por identificador y fecha de cartera. La SEC actualiza el conjunto público trimestralmente. El cociente entre valuación y nominal da una referencia del fondo, distinta del precio operado. Antes de calcular un spread habría que validar intereses corridos, amortizaciones, rescates y la curva del mismo día. Ese análisis se mantendría separado de los cierres diarios de TRACE.

## Verificación local

Con Python 3.12, desde la raíz del proyecto, ejecutá cada comando en orden. La clave debe estar en el entorno del proceso para la API. Con una caché previa se puede usar `python scripts/liquidez.py --offline`, que marca el resultado como local.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
node --check docs/liquidez/panel.js
python scripts/liquidez.py
python -m http.server 8000 --directory docs
```

Abrí [el panel local](http://localhost:8000/liquidez/). Las pruebas visuales usan un directorio temporal, Chrome y Playwright en Actions. Las muestras sintéticas nunca se incluyen en el artefacto de Pages.
