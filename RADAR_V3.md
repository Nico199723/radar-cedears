# Radar CEDEARs · versión 3.0

[Tablero](https://nico199723.github.io/radar-cedears/) · [Configuración editable](config/radar.json) · [Ejecuciones](https://github.com/Nico199723/radar-cedears/actions/workflows/actualizar.yml) · [Cambios del PR 39](https://github.com/Nico199723/radar-cedears/pull/39/files)

## Qué cambió

- El script de Python calcula una serie de puntajes por subyacente con las velas cerradas y publica el último valor como `score_decision`. Tabla, ficha, sectores y Mi lista leen ese valor, incluso si vale cero. El Top 5 y los rebotes referencian los tickers. La lista guardada en el navegador contiene exclusivamente identificadores.
- La fuerza técnica y el momento de entrada se muestran por separado. Las condiciones macro afectan al presupuesto de cartera. Las fechas de balances, la extensión y los rebotes modulan el tamaño. La liquidez mínima define qué instrumentos puede usar la simulación. El filtro de la tabla permite ver también los que quedan fuera.
- La única cartera conserva la caja, posiciones, movimientos y curva previos. Al migrar archiva las órdenes antiguas pendientes y procesa una vez el último cierre disponible. Conserva el stop de las posiciones anteriores y agrega un objetivo si falta. Las operaciones anteriores llevan la etiqueta «anterior» para evitar atribuirles una estrategia retroactivamente.
- Los gráficos y datos se publican como artefactos. El libro de operaciones y la serie de puntajes se recuperan entre corridas desde `radar-paper-ledger-v1` y `radar-score-history-v1`. La retención es de 90 días por artefacto. Conviene descargar los respaldos antes de una pausa larga.

## Parámetros del motor

Todos los valores siguientes corresponden a [config/radar.json](config/radar.json). Al cambiar reglas, actualizá `rules_version` y compará contra el motor anterior en una muestra temporal distinta antes de publicar.

| Parámetro | Predeterminado | Interpretación |
| --- | --- | --- |
| rules_version | 3.0-espectro | Separa el historial por versión |
| entry / exit | 70 / 50 | Entrada desde 70. Salida técnica estrictamente debajo de 50. En el medio se conserva el estado previo |
| family_caps | 40 / 25 / 20 / 15 | Tendencia, momentum, volumen y volatilidad. Cada aporte se limita a su máximo |
| extended_atr / extended_size | 2,5 / 0,50 | Sobre ese límite respecto de SMA21 se espera el retroceso. El tamaño se reduce también al volver por primera vez |
| earnings_sessions / earnings_size | 5 / 0,50 | Menos de cinco ruedas desde el cierre evaluado. Se muestra la fecha estimada y se reduce el riesgo a la mitad |
| unknown_earnings_size / yahoo_calendar_seconds | 0,80 / 120 | Fecha faltante en una acción y presupuesto temporal para iniciar consultas de respaldo. Los ETF se identifican aparte |
| rebound.rsi / below_atr | 32 / 1,8 | Deben coincidir sobreventa y distancia bajo SMA21 en el cierre actual o anterior |
| rebound.size / weak_size | 0,65 / 0,35 | Fracción del riesgo sobre SMA200 y debajo, respectivamente |
| rebound.weak_stop_atr / weak_max_sessions | 1,25 / 5 | Stop corto y orden de salida tras cinco ruedas completas bajo el esquema de rebote débil |
| risk_trade / stop_atr / take_profit_r | 0,008 / 2 / 2 | Riesgo inicial de 0,8% del patrimonio, stop en ATR y objetivo base en R |
| max_weight / max_group / max_positions | 0,16 / 0,35 / 8 | Peso por activo, por grupo correlacionado y cantidad total de posiciones |
| groups / hedges / hedge_weight | Semis e IA y cripto / siete ETF inversos / 0,10 | Listas explícitas en el JSON. Para los demás activos se usa el sector. Cobertura separada dentro de la misma caja, hasta 10% |
| cooldown | 3 | Tres ruedas completas sin reentrada después de un stop |
| macro | VIX 25 y 30, factores 1 / 0,50 / 0,25 | Presupuesto disponible para la cartera principal |
| cost_bps | 5 / 30 / 10 | Comisión por lado, spread total y deslizamiento por lado en puntos básicos |
| min_cedear_ars / liquidity_sessions / local_max_age_days | 10.000.000 / 20 / 5 | Mínimo del promedio diario de cierre local por volumen en ARS y antigüedad máxima en días calendario |
| execution / intraday_max_minutes | observed / 30 | Precio observable en t+1. La opción `open` usa la apertura de t+1 |
| stale_hours / max_unexplained_jump | 36 / 0,35 | Antigüedad de la lectura confirmada para la web y variación diaria absoluta mayor al 35% sin split informado |
| min_cases / oos_sessions | 30 / 252 | Mínimo por tipo y horizonte, ventana de evaluación con parámetros fijos |

## Cómo interpretar una fila

**Hechos.** El precio, la fecha, el volumen y las medias se calculan sobre el subyacente estadounidense con tres años de datos. El volumen local se obtiene por separado. La hora del cierre es la de la rueda XNYS, incluidos cierres abreviados. La hora del precio provisorio es el fin de la última vela de cinco minutos completada que pudo consultarse. La hora de consulta del navegador es independiente.

**Interpretación.** Cada familia se normaliza entre 0 y 1 antes de multiplicarla por su tope. Tendencia combina distancias en ATR de Wilder de 14 ruedas, pendientes, edad del último cruce de SMA21 y apoyo reciente en SMA200. Momentum combina RSI14, histograma MACD, estocástico, avance de cinco ruedas y variación del RSI. Volumen usa RVOL20 y el sentido del volumen acumulado. La volatilidad usa ATR en relación con el precio. Los cuatro aportes suman el puntaje redondeado a un decimal. Una lectura de 80 puntos no equivale a una probabilidad de acierto del 80%.

La prioridad de clasificación es rebote, ruptura del máximo de las 20 ruedas anteriores y, como categoría restante, retroceso o continuación dentro del rango. La última etiqueta agrupa también consolidaciones. El rebote exige un cierre sobre el máximo previo o que el RSI pase de plano o descendente a ascendente. El giro modifica tendencia y momentum dentro de sus topes. Una sobreventa por sí sola nunca abre una operación. Los candidatos de rebote debajo de 70 son sólo observaciones.

**Escenario.** La cantidad inicial es el patrimonio por el riesgo unitario, el factor macro y los factores de tamaño, dividido por la distancia al stop. Se acota por caja y límites de exposición. Se admiten fracciones del subyacente. La distancia al objetivo es la del stop por 2 y por el valor absoluto del beta frente a SPY a 63 ruedas, limitado al intervalo 0,75–1,50. Si falta beta se usa 1. No hay plazo fijo excepto para el rebote débil.

Cada índice SPY o QQQ bajo su SMA50 cuenta como una condición adversa. El VIX sobre su SMA50 o desde 25 cuenta como otra. Con cero, una o al menos dos se permite el 100%, 50% o 25% del presupuesto respectivamente. VIX desde 30 lleva al 25%. Si falta macro se usa 50%. Se limita la exposición de las nuevas compras y su riesgo individual. Las posiciones previas no se liquidan automáticamente si cambia el presupuesto. Los ETF de cobertura siguen reglas de señal y tienen un cupo agregado propio.

## Ejecución y costos

1. El cierre de t define la cola de la rueda siguiente. Se priorizan salidas y luego entradas en orden de puntaje. Una acción ya en cartera no recibe compras adicionales. Los candidatos están sujetos a los límites al ejecutar.
2. En modo observado se toma la primera cotización válida de la corrida en t+1. En su ausencia se puede usar el cierre de esa rueda. Una orden vencida se archiva. Con `open` se usa la apertura ajustada. Las cotizaciones provisorias pueden ejecutar una orden anterior o un stop existente, sin originar señales diarias.
3. Se añade o resta medio spread y deslizamiento al precio, y luego se descuenta la comisión. El supuesto total ronda 30 pb por lado. La rotación bruta es el monto comprado más el vendido desde la migración, dividido por el capital inicial. Los costos históricos anteriores a v3 no se reconstruyen.
4. Un gap se ejecuta al precio disponible. Si el máximo y el mínimo diarios alcanzan ambos límites se da prioridad al stop. En una compra intradía se omiten los extremos de la vela diaria de entrada para no usar movimientos previos a la compra. Un toque entre dos observaciones podría quedar sin detectar. La valuación provisoria se identifica aparte y la curva compara exclusivamente cierres comunes con SPY.
5. El patrimonio incluye efectivo y posiciones a mercado. Los resultados principal y de cobertura suman el resultado neto. Las posiciones sin precio nuevo conservan la última marca con aviso. Los ajustes de la serie histórica por eventos corporativos reexpresan unidades y niveles sobre la nueva base, sin duplicar dividendos.

## Cómo medir el resultado

- El estudio de señales mide la primera entrada de cada ciclo de histéresis. Usa la apertura ajustada de t+1 y el cierre de t+5, t+10 o t+20. Exige todas las velas intermedias. Publica cantidad, retorno medio neto, SPY sin costos en las mismas fechas, diferencia en puntos porcentuales y esperanza en R. Una R equivale a la distancia inicial al stop. Se trata de horizontes fijos, sin ejecutar stops en este estudio. Las observaciones pueden solaparse.
- La cuenta simulada registra las operaciones que efectivamente se pudieron ejecutar. Para cada tipo se publican acierto, retorno y R medios al reunir 30 cierres de v3, excluyendo coberturas. La curva y los movimientos individuales se conservan desde el comienzo.
- [Comparación inicial con 20 activos](https://github.com/Nico199723/radar-cedears/actions/runs/50056212237) del 16/12/2025 al 16/12/2026, con 252 ruedas y parámetros congelados.

| Motor | Operaciones | Acierto | Media R | Retorno neto | Caída máxima | Peor racha de pérdidas |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Anterior | 71 | 26,76% | −0,190 | −4,45% | 5,05% | 12 |
| V3 | 192 | 32,29% | −0,087 | −6,45% | 6,96% | 15 |

La prueba compara señales con el mismo capital por activo, costos, stop de 2 ATR, objetivo ajustado por beta y ejecución en apertura siguiente. Se cierra el remanente al final del período. El aumento de operaciones vino acompañado de una pérdida mayor. El ensayo no demuestra ventaja estadística ni reproduce los cupos del simulador. El catálogo actual introduce sesgo de supervivencia. Faltan datos históricos de anuncios tal como se conocían en cada fecha, liquidez BYMA, spreads reales y cotizaciones intradía históricas de las corridas. El modelo excluye impuestos, ratio y efecto CCL. La ventana se mueve en cada nueva ejecución de [Comparativa fuera de muestra](.github/workflows/espectro.yml). No se optimizaron parámetros con ese período. Cualquier ajuste futuro requiere otra ventana cronológica reservada.

## Cómo verificar una actualización

1. Abrí [Actions → Actualizar radar CEDEARs](https://github.com/Nico199723/radar-cedears/actions/workflows/actualizar.yml). Verificá la rama `main`, el disparador y el inicio real. El cron UTC es `3 16 * * 1-5` y `5 21 * * 1-5`. Los horarios argentinos son 13:03 y 18:05. Se evitó el minuto cero porque [GitHub documenta posibles demoras](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
2. En `actualizar-y-publicar` mirá **Verificar y registrar el corte generado**. Revisá cobertura por fuente, versión, fecha de valuación, cantidad de ejecuciones y posiciones sin precio. El paso exige coincidencia de `snapshot_id`, fecha y cero inconsistencias del motor.
3. Verificá **Guardar historial simulado**, **Guardar historial de puntajes** y **Publicar sitio**. El primer intento de Pages puede fallar y recuperarse en el segundo. La última etapa debe estar en verde. La actualización de liquidez es independiente y admite lecturas anteriores identificadas.
4. En [Pages](https://nico199723.github.io/radar-cedears/) pulsá **Actualizar**. Compará la hora de publicación y el cierre del ticker con la corrida. Una corrida intradía puede conservar el puntaje de la rueda anterior. El botón sólo relee JSON locales con caché desactivada. Un fallo parcial conserva la última lectura disponible y avisa si los cortes difieren.
5. Si se demoró el cron, **Run workflow → main** ejecuta el flujo completo. Las corridas se serializan con `concurrency`. El checkout sincroniza `main` mediante `git pull --rebase` antes de generar el sitio. El mismo workflow despliega el artefacto directamente, sin push ni commits de datos o claves.

Se reintentan descargas con espera. Se controlan precios inválidos, huecos de las últimas 21 ruedas, saltos recientes sin split y cierres atrasados. Un problema individual permite reutilizar el ticker anterior marcado como desactualizado. Si SPY está incompleto, la cobertura válida es menor al 60% o fallan las comprobaciones del libro, se conserva la publicación anterior. La caché de GitHub puede expirar. Sin datos previos verificables se muestra «Sin dato». El navegador no consulta Yahoo, Nasdaq ni FRED.

## Reproducción técnica

En un checkout de prueba con Python 3.12 y Node 24, usá los siguientes comandos. La vista previa escribe archivos de simulación locales en esa copia. Las pruebas de mercado y de Chrome requieren internet y Chrome instalado.

```bash
python -m pip install -r requirements.txt
python scripts/actualizar.py --check
python -m unittest discover -s tests -v
npm ci --ignore-scripts
npm test
python research/comparar_v3.py
python scripts/actualizar.py --preview
python -m pip install playwright
python tests/radar_ui.py
```

## Archivos modificados

Los módulos de v2 y las pruebas históricas quedan aislados para reproducir las comparaciones anteriores. El flujo de producción ejecuta el motor de `scripts/espectro.py`.

- **Automatización** · [actualizar.yml](.github/workflows/actualizar.yml) · [espectro.yml](.github/workflows/espectro.yml)

- **Parámetros** · [radar.json](config/radar.json)

- **Interfaz** · [app.js](docs/app.js) · [index.html](docs/index.html) · [style.css](docs/style.css)

- **Procesamiento** · [actualizar.py](scripts/actualizar.py) · [backtest.py](scripts/backtest.py) · [cartera.py](scripts/cartera.py) · [decision_engine.py](scripts/decision_engine.py) · [earnings_calendar.py](scripts/earnings_calendar.py) · [espectro.py](scripts/espectro.py) · [legacy_v2.py](scripts/legacy_v2.py) · [medicion.py](scripts/medicion.py) · [mercado.py](scripts/mercado.py) · [rebound.py](scripts/rebound.py) · [score_history.py](scripts/score_history.py)

- **Comparativa** · [comparar_v3.py](research/comparar_v3.py)

- **Pruebas** · [presentation_dom.cjs](tests/presentation_dom.cjs) · [radar_ui.py](tests/radar_ui.py) · [test_cartera_v3.py](tests/test_cartera_v3.py) · [test_chart_data.py](tests/test_chart_data.py) · [test_decision_consistency.py](tests/test_decision_consistency.py) · [test_earnings_calendar.py](tests/test_earnings_calendar.py) · [test_earnings_resilience.py](tests/test_earnings_resilience.py) · [test_espectro.py](tests/test_espectro.py) · [test_features.py](tests/test_features.py) · [test_frontend.py](tests/test_frontend.py) · [test_macro_risk.py](tests/test_macro_risk.py) · [test_mercado_v3.py](tests/test_mercado_v3.py) · [test_paper_daily.py](tests/test_paper_daily.py) · [test_radar.py](tests/test_radar.py) · [test_rebound.py](tests/test_rebound.py) · [test_refresh_schedule.py](tests/test_refresh_schedule.py) · [test_sector_macro.py](tests/test_sector_macro.py) · [test_track_ui.py](tests/test_track_ui.py) · [test_ui_upgrades.py](tests/test_ui_upgrades.py) · [test_unified_activation.py](tests/test_unified_activation.py) · [track_presentation.cjs](tests/track_presentation.cjs)

- **Dependencias y guías** · [LIQUIDEZ.md](LIQUIDEZ.md) · [RADAR_V3.md](RADAR_V3.md) · [README.md](README.md) · [requirements.txt](requirements.txt)
