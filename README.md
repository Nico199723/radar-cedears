# Radar CEDEARs

[Abrir el radar](https://nico199723.github.io/radar-cedears/) · [Metodología v3, parámetros y pruebas](RADAR_V3.md) · [Ver actualizaciones](https://github.com/Nico199723/radar-cedears/actions/workflows/actualizar.yml)

El radar usa precios ajustados en USD del subyacente estadounidense. Un solo motor genera el puntaje, la señal y el tamaño relativo. La cartera ficticia parte de US$ 2.000 y conserva su historial. Mi lista guarda los tickers en el navegador. No se envían órdenes a brokers.

Los horarios previstos son **13:03 y 18:05 de Argentina** de lunes a viernes. El botón Actualizar relee los JSON de GitHub Pages. La hora de los datos puede diferir de la hora de publicación. El cron depende de la cola de GitHub.

El catálogo de 271 instrumentos incluye 254 mapeos a EE. UU. Son referencias para estudiar. Antes de operar comprobá emisión, ratio, liquidez y spread en BYMA. La sección [Liquidez](https://nico199723.github.io/radar-cedears/liquidez/) tiene su propia [guía de fuentes y configuración de FRED_API_KEY](LIQUIDEZ.md). El radar técnico funciona sin clave de mercado.

## Paso a paso para publicarlo en GitHub — sin programar

### A. Crear repositorio

1. Abrí https://github.com/new e iniciá sesión con tu cuenta.
2. En **Repository name**, escribí `radar-cedears`.
3. En **Visibility**, elegí **Public**: GitHub Pages es accesible públicamente. No cargues claves ni datos privados.
4. Para simplificar, **no marques** `Add a README file`, `.gitignore` ni licencia (el ZIP ya contiene un README). Si ya creaste el repositorio con README, podés subir todos los demás archivos y conservar el README existente.
5. Hacé clic en **Create repository**.

### B. Subir los archivos

6. Descargá `radar-cedears-github.zip` de ChatGPT.
7. En Windows, hacé clic derecho sobre el ZIP > **Extraer todo**. Abrí la carpeta extraída.
8. Volvé al repositorio de GitHub. Elegí **Add file → Upload files** (en un repositorio vacío puede decir **uploading an existing file**).
9. Arrastrá **el contenido INTERNO de la carpeta** al cuadro de subida: `.github`, `config`, `docs`, `scripts`, `tests`, `requirements.txt`, `README.md`. **No subas el ZIP cerrado**, ni una carpeta extra de nivel superior.
10. Esperá a que se termine la carga. Abajo, en **Commit changes**, poné `Primera versión radar CEDEARs` y confirmá con **Commit changes**.
11. En la pestaña **Code**, verificá que aparezcan estas rutas: `.github/workflows/actualizar.yml`, `config/universo.csv`, `docs/index.html`, `docs/app.js`, `docs/style.css`, `scripts/actualizar.py`, `tests/test_radar.py` y `requirements.txt`.

Si **no aparece `.github`** en el navegador, no quedó cargada la automatización. Entrá a **Add file → Create new file**, escribí el nombre completo `.github/workflows/actualizar.yml`, copiá el contenido de ese archivo del ZIP con Bloc de notas y guardá con **Commit changes**. GitHub crea las carpetas automáticamente.

### C. Activar la página

12. En el repositorio, abrí **Settings** (si no lo ves, abrí el menú `...` superior).
13. En la columna izquierda, buscá **Pages**.
14. Dentro de **Build and deployment**, elegí **Source: GitHub Actions**. No selecciones `Deploy from a branch`: nuestro flujo genera los indicadores antes de desplegar.
15. Volvé a la pestaña **Actions**. Si GitHub ofrece habilitar los workflows, tocá **I understand my workflows, go ahead and enable them**.
16. En el menú izquierdo de **Actions**, elegí **Actualizar radar CEDEARs**. A la derecha, tocá **Run workflow** y después el botón verde **Run workflow** (rama `main`).
17. Se iniciará el trabajo **actualizar-y-publicar**. Entrá en la ejecución para ver las etapas: instalar dependencias → validar configuración → tests → descargar mercado USD → publicar sitio. Para que funcione, debe finalizar con **tilde verde**. Si falla, revisá el paso marcado en rojo y su log.
18. Volvé a **Settings → Pages**. GitHub mostrará el enlace público del sitio. Con tu usuario, la dirección esperada es: `https://nico199723.github.io/radar-cedears/`. **Usá el enlace real de Pages; no se considera publicada hasta que GitHub lo confirme.**
19. Abrí el sitio. Al principio mostrará datos pendientes hasta que la primera actualización finalice. Después verificá que el último procesamiento sea reciente, que haya porcentaje de cobertura y que el listado muestre cotizaciones USA en USD.

### D. Qué queda automático

El archivo `.github/workflows/actualizar.yml` contiene:

```yaml
schedule:
  - cron: "3 16 * * 1-5"
  - cron: "5 21 * * 1-5"
```

- Los inicios están previstos a las 13:03 y 18:05 de Argentina, de lunes a viernes. Cada ficha identifica el último cierre disponible. El mismo despliegue incluye los JSON de liquidez y consulta las series semanales desde el viernes.
- GitHub puede demorar o no ejecutar un evento programado; las señales **se suspenden** en la interfaz si la publicación es antigua.
- Los workflows programados de repositorios públicos pueden desactivarse después de 60 días sin actividad. Si deja de actualizar, abrí **Actions**, revisá el estado y volvé a activar el workflow.

### E. Soluciones rápidas

| Problema | Qué hacer |
| --- | --- |
| 404 en la página | Revisar **Settings → Pages → Source: GitHub Actions** y el estado de **Actions**. |
| La automatización no aparece | Verificar que el archivo exista en `.github/workflows/actualizar.yml` y esté en `main`. |
| Error instalando `yfinance` | Abrí el log; repetí manualmente si fue error de conexión temporal. |
| Error «cobertura insuficiente» | Yahoo puede haber bloqueado o entregado historiales incompletos. Reintentar manualmente; no hay garantía de servicio. |
| No se actualiza a la hora exacta | GitHub Actions usa colas: son horas **programadas**, no una SLA. |
| Sale «SIN DATOS» para cierto ticker | Historial o mapeo USA no disponible; nunca reemplazar por CEDEAR ARS. |
| Ratio o disponibilidad CEDEAR | Verificar en [BYMA oficial](https://www.byma.com.ar/productos/productos-financieros/cedears) y [Caja de Valores](https://cajadevalores.com.ar/Servicios/Cedears). |
| Quiero agregar más acciones | Editar `config/universo.csv` en GitHub (botón lápiz). Agregar una fila con sector y un ticker **verdaderamente negociado en EE.UU., USD**, o dejar subyacente en blanco si no lo hay. Al guardar, se ejecuta de nuevo. |

