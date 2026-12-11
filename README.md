# mi-notch

Notch propio para Windows, escrito desde cero. Reproduce el comportamiento que observé
en la app Nusa (y en sus pantallas de ajustes), sin copiar código ni recursos suyos.
Iconos, animaciones y diseño son propios. Todas las opciones están disponibles: no hay nivel de pago.

## Instalar (otra persona, otro equipo)

Requisitos: Windows 10 (19041+) u 11, y Python 3.11 o superior
([python.org](https://www.python.org/downloads/), marca "Add python.exe to PATH"; o `winget install Python.Python.3.13`).

1. Descarga el repositorio (botón **Code → Download ZIP** y descomprímelo, o `git clone`) en una carpeta
   que no vayas a mover.
2. **Opcional, para ver los avisos de otras apps:** activa el Modo de programador
   (Configuración → Sistema → Avanzado → Para programadores). Sin él, todo lo demás funciona.
3. Doble clic en **`instalar.bat`**. Crea `.venv`, instala las dependencias, registra el paquete local
   si el Modo de programador está activo, crea el acceso directo del escritorio y abre mi-notch.
   No necesita administrador. Volver a ejecutarlo es seguro (p. ej. si mueves la carpeta).

Quitar: `powershell -ExecutionPolicy Bypass -File desinstalar.ps1` (no borra la carpeta ni tus datos).

```bash
git clone https://github.com/Miniduck0216/NUSA-con-REA.git mi-notch
```

## Abrir

- **Acceso directo "mi-notch" del escritorio** (o doble clic en `abrir-mi-notch.pyw`). Abre la versión
  con paquete si está registrada (lee avisos de Windows); si no, la normal. No hay `.exe` propio.
- **Menú Inicio → mi-notch** (solo con el paquete registrado).
- **Una sola instancia:** si ya está abierto, la segunda copia se cierra y el notch muestra
  "mi-notch ya está abierto" (mutex `Local\MiNotch.SingleInstance` + tubería con nombre).
- **Cerrar:** icono de la bandeja → **Salir**.
- Si no arranca, mira `%LOCALAPPDATA%\mi-notch\error.log`.

Rehacer el acceso directo y el icono:

```bash
.venv\Scripts\python.exe tools\make_shortcut.py
```

Instalar dependencias (y las de pruebas) y abrir a mano:

```bash
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

```bash
.venv\Scripts\pythonw.exe main.py
```

Ajustes: icono ⚙ en la barra de páginas (pasa el ratón por los puntos de abajo) o icono de la bandeja → **Ajustes…**.
Datos en `%LOCALAPPDATA%\mi-notch`.

Pruebas y capturas con fuentes reales (`tests\out\real_*.png`, sistema simulado):

```bash
.venv\Scripts\python.exe -m pytest -q
```

```bash
.venv\Scripts\python.exe tests\capture_real_screen.py
```

## Cómo está hecho

- **Ventana fija y transparente.** La forma del notch se pinta a mano y se anima con muelles
  (`notch/anim.py`): crece de píldora a panel, se ensancha para HUD y tarjetas, se alarga para la
  mascota. Los píxeles transparentes dejan pasar el ratón (comprobado con `WindowFromPoint`).
- **Animación a la frecuencia del monitor:** mientras algo se mueve (muelles, fundidos, hover), un frame
  por refresco marcado por el compositor de Windows (`DwmFlush` en un hilo; 165 Hz aquí → 6,06 ms de
  media), así no va a destiempo del monitor. Sin DWM, temporizador preciso con plazos fraccionarios.
  Contenido vivo: ojos y tarjetas a 60 fps; ecualizador, barra de la canción y cuenta atrás a 30 fps.
  En reposo solo vigila el ratón cada 40 ms y no repinta si nada cambia; escondido no anima nada.
- **Nitidez con escala 125/150 %:** portadas, logos e iconos de archivos se reducen una vez al tamaño
  físico con buen filtro y se guardan; los iconos del tiempo y los resplandores se pintan a tamaño
  físico; las líneas finas caen sobre píxeles enteros.
- **Consumo (medido en este equipo, 16 núcleos):** RAM en uso ~160 MB (privada ~75 MB). CPU con la
  píldora escondida ~6 % de un núcleo (<0,5 % del total); con la música animándose a la vista ~11 %
  de un núcleo (<1 % del total). Lo que más gastaba era releer el dispositivo de audio cada 2 s
  (~100 ms cada vez): ahora solo se relee si cambia. Fuentes y medidas de texto van en caché.
- **Ocultar sobre ventanas (por defecto):** si detrás del notch hay una ventana de una app, se esconde
  por encima del borde para dejarte pulsar lo de debajo; lleva el ratón al borde superior y emerge con un
  leve rebote, se queda 3 s tras quitar el ratón. Si detrás solo está el escritorio, se queda **fijo**
  (se comprueba cada 0,25 s con `WindowFromPoint` en 3 puntos bajo el notch). Emerge solo para HUD, tarjetas, avisos, la mascota y la letra en pantalla.
  Se desactiva en Ajustes → General o en el menú de la bandeja.
- **Llenado desde 0:** al emerger o abrir el panel, el anillo, el agua y el Pomodoro suben desde 0
  hasta su valor; al cambiar de página, la cantidad de la página nueva también.
- **Página Música:** carátula grande, título y artista grandes, barra de progreso ancha con tiempos a los
  lados y controles grandes centrados. Con letras: columna compacta a la izquierda, letras grandes que se
  ajustan en varias filas y resplandor del color de la carátula.
- **Música cerrada:** anillo + hora + ecualizador. Con "letras" activado: carátula + línea actual.
- **Estante:** selector en la cabecera entre Archivos y Copiados (tarjetas con "hace 2 min").
  Cada archivo se ve con su miniatura (imágenes) o con el icono que Windows asocia a su tipo
  (Word, PDF, vídeo, Excel, carpeta…), con nombre y tamaño. Se muestran **todos** en una tira que se
  desplaza con la rueda del ratón; los bordes se funden si hay más. Al soltar, la tira va a lo nuevo.
  "Vaciar" junto al título.
- **Clic a través:** con el notch cerrado los clics pasan a lo que hay debajo (`WS_EX_TRANSPARENT`);
  el hover funciona igual porque se lee la posición del cursor. Para soltar archivos, mantén el botón
  pulsado sobre la píldora 0,3 s: se abre en Estante y acepta el arrastre.
- **Píldora al tamaño de su contenido** y ventana ajustada a la forma (215×52 px cerrada).
- **HUD y tarjetas animados:** icono con rebote, texto en cascada, barras y anillos que se llenan con
  muelle y el número que cuenta, barras de Wi-Fi que se encienden una a una, ondas al conectar,
  icono que se apaga al desconectar, fundido cruzado entre contenidos de la píldora.
- **Pomodoro:** "reiniciar" para y vuelve a la duración completa; al acabar una fase, la siguiente
  queda en pausa hasta que pulses ▶.
- **Iconos propios** (`notch/icons.py`): vectoriales en rejilla 24×24, trazo redondeado.
- **Páginas** (`notch/pages.py`): Música, Pomodoro, Agua, Estante, Tareas, Hoy, Oración y Widgets.
  Se deslizan y funden; flechas, rueda del ratón o barra de iconos sobre los puntos. Orden y cuáles se
  ven en Ajustes → Páginas (Hoy y Oración, ocultas de fábrica).
- **Widgets:** carrusel de tarjetas (Esta semana, Batería y Clima), dos a la vista, con muelle suave.
- **Clima** (`notch/weather.py`): MET Norway (api.met.no). Solo se envían coordenadas con 2 decimales
  y el User-Agent `mi-notch/1.0`; respeta `Expires` e `If-Modified-Since`, como mucho una petición
  cada 30 min y caché en `%LOCALAPPDATA%\mi-notch\weather.json`. Ubicación de Windows si está
  permitida; si no, ciudad o coordenadas en Ajustes → Widgets. Detrás de la tarjeta, un resplandor
  del color del cielo (amanecer, día, atardecer, noche o gris si está nublado).

## Qué hay

| Función | Detalle |
|---|---|
| Música de cualquier reproductor | Sesión "Reproduciendo ahora" de Windows (SMTC): título, artista, carátula, progreso, reproducir/pausar, saltar, buscar con clic en la barra, silenciar |
| Letras sincronizadas | LRCLIB; el panel se parte en dos, la línea actual se ilumina con el color de la carátula, clic en una línea para saltar ahí; en la píldora se ve la línea actual |
| Píldora | Hora + anillo; música con carátula y ecualizador; aviso; HUD; tarjetas |
| Mascota | Ojos con brillo, miran alrededor, parpadean suave, sonríen (^ ^) cada 15 s y se adormecen tras 5 min |
| HUD | Bloq Mayús, volumen, brillo, idioma |
| Tarjetas | Batería (anillo + %), Wi-Fi (SSID + barras de señal), Bluetooth (nombre, conectado/desconectado) |
| Pomodoro, agua, tareas, estante, portapapeles, oración, calendario | Como en versiones anteriores, ahora con su página propia |
| Pausar música en oración | Hecho |
| Pausar al quitar los auriculares | Si se desconectan unos auriculares Bluetooth (aviso inmediato de Windows) o la salida de audio pasa de auriculares a otra cosa, se pausa todo lo que suena (Spotify, navegador…), una sola vez. Ajustes → Música y letras |

## Pregunta, Traducir, cálculo, OCR y calendario

| Función | Detalle |
|---|---|
| Pregunta (Gemini) | **Ctrl+Alt+Q** abre el notch con un campo de texto. Enter envía, Esc cierra (también al pasar a otra ventana), ↑ recupera la última pregunta. La respuesta llega en streaming y aparece poco a poco (negritas, listas y código en monoespaciada), con scroll y botón de copiar. Conversación corta solo en memoria |
| Clave de Gemini | Ajustes → Pregunta. Se comprueba al pegarla (lista de modelos de AI Studio; si no vale, Vertex AI exprés). Va solo a Google en la cabecera `x-goog-api-key`, nunca en la URL. Se guarda cifrada con DPAPI |
| Modelo | `gemini_model` (por defecto `gemini-2.5-flash`). Si no existe para tu clave, se usa el flash estable más nuevo |
| Avisos claros | Lento (puntos y aviso a los 8 s), sin conexión, bloqueado por seguridad, cuota agotada (429), clave inválida (400/403) |
| Traducir | Tab dentro de Pregunta. Dos columnas: idioma detectado y traducción. Destino elegible (por defecto español; si ya está en español, inglés) |
| Cálculo rápido | Si el texto termina en `=`, se calcula al momento sin Gemini: `+ - * / ^ %` y paréntesis, coma o punto decimal. Parser propio con `ast`, sin `eval` |
| Divisas | `100usd to idr=`, `100 usd a eur=`, `50€ en usd=`. Tasas de open.er-api.com, como mucho una petición cada 12 h, caché en `%LOCALAPPDATA%\mi-notch\rates.json` |
| OCR | **Ctrl+Alt+T**: capa oscura sobre todos los monitores, eliges una zona (Esc cancela) y el texto se lee offline con el OCR de Windows y se copia al portapapeles |
| Google Calendar sin OAuth | Ajustes → Calendario: pega la "Dirección secreta en formato iCal" (o cualquier `.ics`). Se descarga cada 15 min en otro hilo; parser propio (TZID, todo el día, RRULE, EXDATE). Eventos en morado y de solo lectura en Tareas, Hoy y Esta semana; aviso en el notch X minutos antes. La URL se guarda cifrada y nunca se registra |
| Oración por ubicación | Ajustes → Oración → Usar mi ubicación. Método según el país (Kemenag, MWL, ISNA, Egipto, Umm al-Qura, Karachi, MUIS, JAKIM, Diyanet…), cambiable a mano. La ciudad sigue como alternativa |
| Avisos | Píldora más tranquila: icono de la app, quién lo envía y qué dijo (con vista previa activada). Clic abre la app que lo envió; con el ratón encima no se va |

Si otra app ya tiene Ctrl+Alt+Q o Ctrl+Alt+T registrado, el gancho de teclado del notch atiende
esa combinación igualmente. Se puede apagar en Ajustes → Pregunta / OCR.

## Avisos de Windows (paquete local)

Windows solo deja leer las notificaciones de otras apps (`UserNotificationListener`) a apps con
identidad de paquete que declaren `userNotificationListener`. `AppxManifest.xml` registra esta
carpeta como paquete local, sin firmar, gracias al **Modo de programador**.

`instalar.ps1` lo hace todo. A mano: activa el Modo de programador (`start ms-settings:developers`) y

```bash
.venv\Scripts\python.exe tools\make_runtime.py
```

```bash
.venv\Scripts\python.exe tools\make_manifest.py
```

```bash
Add-AppxPackage -Register .\AppxManifest.xml
```

Ábrelo con el acceso directo o desde el menú Inicio (no con `main.py`: así no tiene identidad) y acepta
el permiso de notificaciones. Estado en Ajustes → Avisos → "Avisos de Windows".
Quitar: `Get-AppxPackage MiNotch.Local | Remove-AppxPackage`.

Detalles (comprobados en este equipo):
- El paquete ejecuta `runtime\pythonw.exe "<ruta>\main.py"`. **No** usa el `pythonw.exe` del `.venv`:
  es un lanzador cuyo proceso hijo sale del contenedor y pierde la identidad (comprobado con
  `GetPackageFullName`). Los `.exe` de `runtime\` son copias: la activación rechaza enlaces
  simbólicos y duros (`0x80070057`). Las DLL son enlaces duros.
- La ruta de `main.py` es absoluta: los paquetes arrancan con la carpeta de trabajo en System32.
- Si cambias `AppxManifest.xml`, sube `Version` antes de volver a registrar (si no: `0x80073CFB`).
- Si mueves la carpeta, actualizas Python o rehaces el `.venv`: `tools\make_runtime.py`, ajusta la ruta del
  manifiesto, sube la versión y vuelve a registrar.
- Escritura sin virtualizar (`unvirtualizedResources`): los datos siguen en `%LOCALAPPDATA%\mi-notch`.
- Con paquete, "Iniciar con Windows" arranca por `shell:AppsFolder` para conservar la identidad.
- Los avisos que ya estaban al abrir van a la página Hoy sin saltar en la píldora; los nuevos sí saltan.
- Cada aviso lleva el logo de su app: el icono del shell para su id de app (`shell:AppsFolder\<AUMID>`,
  el del menú Inicio; vale para apps empaquetadas y de escritorio) o, si no hay, el logo que da Windows
  en el aviso. El color de la app es el tono dominante del logo; logos en gris (p. ej. Autodesk) usan un
  gris claro neutro y, sin logo, un color fijo por nombre con la inicial (`notch/appicon.py`).
  La imagen del propio aviso (no el logo) Windows no la entrega a otras apps.
- Logos propios generados con `tools\make_logos.py`.

## Decisiones de diseño

1. **Letras:** al sonar una canción se envían artista, título, álbum y duración a `lrclib.net`.
   Se apaga en Ajustes → Música y letras. Solo letras sincronizadas; caché en memoria.
   Limpieza de títulos de vídeo ("Artista - Canción (Official Video)").
2. **Color de acento de la música:** tono medio de la carátula, saturado y aclarado para leerse sobre negro.
3. **Muelles:** amortiguación 0,8 en la forma (rebote leve) y 0,95–1 en páginas y letras (sin rebote).
4. **Bluetooth:** dispositivos conectados vía WinRT cada 3 s; icono de auriculares si el nombre lo sugiere.
   Si no hay acceso a Bluetooth, popup al cambiar el dispositivo de audio por defecto.
5. **Wi-Fi:** SSID y señal con `netsh wlan show interfaces` en segundo plano, solo cuando la red cambia.
6. **Música sin reproductor:** los controles se ven atenuados y no se pueden pulsar.
7. **Tareas:** la hora se escribe al final del texto ("Gym 18:00-19:00"); clic derecho en una tarea la borra.
8. **Estante:** arrastrar archivos encima del notch lo abre en la página Estante; clic abre, arrastrar
   hacia fuera los copia, clic derecho los quita.
9. **Portapapeles:** apagado por defecto; ignora lo marcado como sensible por gestores de contraseñas
   (`ExcludeClipboardContentFromMonitorProcessing`, `Clipboard Viewer Ignore`, `CanIncludeInClipboardHistory = 0`).
   "Recordar" guarda texto plano; al apagarlo se borra el archivo.
10. **Avisos:** vista previa apagada por defecto; solo en memoria.
11. **Agua:** meta ÷ botella = avisos repartidos en las horas activas; solo si vas por detrás.
12. **Oración:** cálculo local, ángulos 20°/18°, Ashar Shafi'i, zona horaria fija por ciudad.
13. **Mascota:** aparece tras 60 s sin teclado/ratón; dormida tras 5 min.
14. **Iniciar con Windows:** valor `MiNotch` en `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
15. **Tamaño "Auto"** = 100 % (Qt ya aplica el escalado de Windows).

## Respuesta inmediata

- **Bloq Mayús y volumen** por gancho de teclado (`notch/keyhook.py`): el aviso sale al pulsar, sin
  esperar sondeos, y no se traba con pulsaciones rápidas. Las teclas de volumen las atiende el notch
  (paso de 2 %, como Windows), así **no sale el aviso de volumen de Windows** (Ajustes → HUD y popups).
  No se registra ninguna otra tecla.
- **Brillo**: un hilo aparte lo lee cada 0,15 s. Su aviso de Windows no se puede ocultar: esas teclas las
  gestiona el firmware del portátil, no llegan como teclas.
- **Cargador**: lectura cada 0,5 s. **Bluetooth**: aviso inmediato de Windows (DeviceWatcher) y, si el
  dispositivo publica su batería, anillo y "Conectado · 70%".
- **Letras**: posición de la canción suavizada (sin tirones entre muestras del reproductor) y resaltado
  que se funde de una línea a la siguiente.
- **Mascota**: mira con saltos rápidos de lado a lado, respira, parpadeo doble a veces; resplandor en una
  sola capa (sin línea). Al volver al PC saluda con la mano.

## Aviso de ASUS (Bloq Num, Bloq Mayús, brillo)

En este portátil esos avisos los dibuja `AsusOSD.exe` (ventana `CNewOsd`), que corre como
**administrador**: Windows no deja que mi-notch (usuario normal) la oculte. Comprobado midiendo la
integridad de ambos procesos; un monitor de ventanas confirmó que al pulsar brillo y Bloq Num solo
aparece esa ventana (no hay aviso de Windows).

Solución opcional: un ayudante mínimo con permisos de administrador que solo oculta esa ventana
(`tools\asus_osd_guard.ps1`; sin teclado, sin red). Le pone una región vacía (`SetWindowRgn`), así
Windows no dibuja nada de ella aunque ASUS la vuelva a mostrar y mover (comprobado con una ventana
layered de prueba en otro proceso); además la saca de la pantalla si llega a verse. Se instala en `C:\Program Files\mi-notch`
(solo administradores pueden modificarlo) y arranca al iniciar sesión con una tarea programada.
Instalar (PowerShell como administrador):

```bash
powershell -ExecutionPolicy Bypass -File tools\instalar_guardia_asus.ps1
```

Quitar: `tools\desinstalar_guardia_asus.ps1` (también como administrador).

## Comprobado en este equipo

- El proceso abierto desde el paquete tiene identidad (`MiNotch.Local_1.0.3.0_x64__z8tar7wbzaz9r`),
  el permiso de avisos está concedido y lee los avisos reales del Centro de actividades.
- Instancia única: acceso directo dos veces + menú Inicio = un solo proceso.
- En reposo: ~0,4 % de CPU y ~160 MB de RAM.

## Qué no está comprobado

- **Música con un reproductor real:** el hilo WinRT conecta con Windows (sin sesión activa en las
  pruebas) y la lógica está probada con datos simulados, pero no reproduje una canción real.
- **Letras reales:** comprobé una consulta real a LRCLIB (Coldplay – Yellow: 49 líneas); la
  sincronización con un reproductor real no.
- **Bluetooth real:** la lectura funciona (hay "Minipods" emparejados, desconectados); no vi el popup
  al conectar de verdad.
- **Ratón y arrastre reales**, varios monitores, escalados distintos de 125 %.
- Fluidez percibida: las capturas muestran el estado final; la animación se probó por código
  (muelle a medio camino tras un frame, independiente de los FPS), no a ojo.
