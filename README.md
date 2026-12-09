# robot-structural-mcp

<!-- mcp-name: io.github.brdz4/robot-mcp -->

Servidor MCP para Autodesk Robot Structural Analysis. Se conecta por COM (RobotOM) al Robot
que tengas abierto y deja que Claude lea el modelo activo y sus resultados, y que lo modifique
con ensayo previo (crear, asignar y, con permiso expreso, borrar).

> **Estado: en pruebas, pero funciona.** Lo he probado en copias de proyectos reales con NEC-15
> y ACI 318-19 y pasan todas sus pruebas (162 comprobaciones, 156 de ellas contra Robot), pero
> aún no se ha usado fuera de mi equipo. Trabaja siempre sobre una copia del modelo, revisa el ensayo (`dry_run`) antes de
> aplicar y comprueba los resultados de diseño a mano. Se agradecen issues y PR.

Probado con Robot 2026 (39.0.1) en español, Python 3.12, `mcp` 2.3.0 y `pythonnet` 3.2.1,
contra un pórtico de prueba y la copia de un edificio real.

*English:* MCP server for Autodesk Robot Structural Analysis (Windows, COM API). It lets Claude
read the open model and its results, run Ecuadorian seismic code checks (NEC-SE-DS), size
reinforcement per ACI 318-19 and make guarded edits (every write is a dry run first). Status:
in testing but working. Tool descriptions and messages are in Spanish. Apache-2.0 license.
Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Instalación

Requiere Windows, Robot Structural Analysis instalado con licencia y Python 3.12 o superior.
La forma más simple es dejar que `uv` lo instale desde PyPI al registrarlo
(`.mcp.json` en la carpeta del proyecto de Claude Code):

```json
{
  "mcpServers": {
    "robot": {
      "command": "uvx",
      "args": ["robot-structural-mcp"]
    }
  }
}
```

Sin `uv`: `pip install robot-structural-mcp` y usa `"command": "robot-structural-mcp"`.

Desde el código, para desarrollar:

```bash
git clone https://github.com/brdz4/robot-mcp.git
cd robot-mcp
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

y en `.mcp.json`, `"command": "C:/ruta/robot-mcp/.venv/Scripts/robot-structural-mcp.exe"`.

## Herramientas

| Herramienta | Qué devuelve |
|---|---|
| `robot_health` | Si Robot está abierto, versión, proyecto activo, estado de resultados |
| `robot_get_project_info` | Nombre, archivo, tipo de estructura, conteos y `api_limitations` de `IRobotProject` |
| `robot_get_preferences` | Unidades de pantalla, normas activas por categoría y bases de datos de materiales/perfiles |
| `robot_list_nodes` | Nudos: coordenadas (m) y apoyo |
| `robot_list_bars` | Barras: nudos, longitud, sección, material, Gamma, relajación, offset, cable y comportamiento axial |
| `robot_list_rigid_links` | Uniones rígidas master-slave y sus grados de libertad acoplados |
| `robot_list_node_compatibilities` | Compatibilidades entre nudos (si la versión de Robot las expone vía COM) |
| `robot_list_panels` | Paneles: espesor, material, modelo (`model`/`calc_model`), malla (`mesh_size_m`) y huecos (`openings`) |
| `robot_list_claddings` | Revestimientos/bardages (claddings): contorno, nodos, área, dirección de reparto y barras de apoyo |
| `robot_list_storeys` | Pisos: niveles y alturas |
| `robot_list_sections` | Secciones: b, h, área, inercias, coeficientes de inercia agrietada |
| `robot_list_materials` | Materiales: E, ν, peso unitario, resistencia y dónde se usan |
| `robot_list_thicknesses` | Espesores de panel: homogéneos (cm) u ortótropos (tipo y dimensiones) |
| `robot_list_supports` | Tipos de apoyo, grados de libertad fijos y nudos asignados |
| `robot_list_load_cases` | Casos: naturaleza y tipo de análisis |
| `robot_list_combinations` | Combinaciones manuales con sus factores |
| `robot_list_loads` | Cargas de un caso simple: tipo, elementos y valores (kN, kN/m, kN/m²), para auditarlo |
| `robot_audit_loads` | Auditoría por caso simple: ΣFx/Fy/Fz, punto resultante, vacíos, duplicados, referencias rotas y signos |
| `robot_list_section_databases` | Bases de datos de perfiles activas (EURO, ARCLR, AISC…) y cuántos perfiles tiene cada una |
| `robot_list_catalog_sections` | Perfiles laminados de un catálogo: resumen por familia, o lista filtrada (IPE, HEA, '200'…) |
| `robot_list_backups` | Copias de seguridad automáticas (`.rtd`), de la más reciente a la más antigua, con hora, herramienta y tamaño |

Resultados (`domains/results/`; requieren el modelo calculado):

| Herramienta | Qué devuelve |
|---|---|
| `robot_get_reactions` | Reacciones por nudo apoyado y caso, y suma por caso (peso, cortante basal) |
| `robot_get_node_displacements` | Desplazamientos y giros de nudos por caso |
| `robot_get_bar_forces` | Esfuerzos N, V, M, T por barra, caso y estación |
| `robot_get_result_extremes` | Máximo y mínimo de esfuerzos, reacciones o desplazamientos, con ubicación (barra, piso, sección, caso) |
| `robot_get_modal_results` | Periodos, frecuencias, masas participantes por dirección, acumulados y modo del 90 % |
| `robot_get_buckling_results` | Factores críticos de pandeo por modo (λ_cr) y longitudes de pandeo por barra |
| `robot_check_model` | Verifica coherencia del modelo (nudos sueltos, secciones/materiales, duplicados, apoyos, masas, cargas) |
| `robot_get_storey_results` | Tabla de pisos: desplazamientos, derivas, cortantes, masa y centros |
| `robot_get_bar_deflections` | Flecha máxima de cada barra (`reference='chord'` respecto a la cuerda, o `'absolute'` evaluando `Deflections.Value` en 11 estaciones + desplazamiento de extremos en eje local z con `bar.Gamma`, con `x_uz_absolute`), L/flecha y, si se pide, si cumple L/n |
| `robot_get_panel_forces` | Máximo y mínimo de MXX, MYY, MXY, NXX… en paneles con elementos finitos, con su nudo |
| `robot_get_bar_stresses` | Tensiones normales (N, My, Mz, fibra extrema) y cortantes en barras (MPa), analítico + Robot |
| `robot_get_panel_results` | Resultados EF completos en paneles (esfuerzos, desplazamientos, tensiones top/bottom, diseño) con interpolación en puntos |
| `robot_get_cut_forces` | Integración N, V, M a lo largo de un corte de panel/muro entre dos puntos |
| `robot_get_mode_shapes` | Formas modales normalizadas por nudo y vector propio bruto paginado |
| `robot_get_rc_reinforcement` | Lee armaduras teóricas de hormigón en paneles (cm²/m y mapas) y barras |
| `robot_query_results` | Consulta masiva tabular paginada (`Results.Query`) sin límite de 600 lecturas ni de 30 casos |
| `robot_get_envelope` | Envolvente max/min por elemento y magnitud sobre 100+ combinaciones con caso y posición gobernante |

Verificaciones NEC-SE-DS 2015 (`domains/checks/nec.py`; solo lectura, también en modo `ROBOT_MCP_READ_ONLY`):

| Herramienta | Qué verifica |
|---|---|
| `robot_check_drifts` | Deriva inelástica ΔM = 0.75·R·ΔE por piso frente al límite (§6.3.9), con la tabla de pisos y con la peor línea de pórtico (la que gobierna sin diafragma rígido) |
| `robot_check_p_delta` | Índice de estabilidad Qi = Pi·Δi/(Vi·hi) por piso (§6.3.8) |
| `robot_check_base_shear` | Cortante dinámico ≥ 80 % u 85 % del estático, y factor de ajuste (§6.2.2) |
| `robot_check_irregularities` | Irregularidad torsional, piso flexible y masa (§5.2) |
| `robot_check_rc_members` | Cuantías ACI 318-19 de vigas y columnas rectangulares de hormigón (`domains/checks/aci318.py`): As superior e inferior, ρ de columna por flexocompresión biaxial y Av/s de estribos |
| `robot_check_ec2_members` | Vigas (rectangulares/T) y pilares rectangulares según Eurocódigo 2 (`domains/checks/ec2_ec8.py`): As requerida vs dispuesta, cortante cot θ, interacción biaxial y esbeltez |
| `robot_check_ec8_drifts` | Derivas dr·ν y sensibilidad P-Δ θ según Eurocódigo 8 §4.4 |
| `robot_design_footings` | Dimensionamiento geotécnico y estructural de zapatas aisladas (EC7 + punzonamiento/flexión EC2 §6.4) desde reacciones |

En `robot_check_rc_members` se pasan las combinaciones últimas, y f'c y fy son datos del
proyecto. Si una combinación contiene casos espectrales (`DYNAMIC_SPECTRAL`), se separa la parte
estática de la espectral (`|factor|·|valor|`) para revisar las 8 combinaciones de signo
(`±P, ±My, ±Mz`) en columnas y el peor signo de momento y cortante en vigas. Las columnas se
resuelven por compatibilidad de deformaciones con las barras repartidas en el perímetro y la flexión
biaxial por el contorno lineal Mx/φMnx + My/φMny ≤ 1, que es conservador. Los momentos se toman en
los nudos, no a la cara del apoyo. No incluye diseño por capacidad (cortante por momentos probables,
columna fuerte-viga débil) ni esbeltez. Las secciones que no son rectangulares de hormigón, como las
dobles T prefabricadas, se omiten.

R, los factores de escala de cada caso sísmico y el cortante estático (o su coeficiente) son
datos del proyecto que aporta quien llama: las herramientas aplican la fórmula, no eligen esos
valores. No sustituyen la revisión de un ingeniero responsable.

Escritura (`domains/*/write.py`):

| Herramienta | Qué hace |
|---|---|
| `robot_create_nodes` | Crea nudos por coordenadas; no duplica los coincidentes |
| `robot_create_bars` | Crea barras entre nudos existentes, con sección opcional |
| `robot_define_concrete_section` | Crea o redefine una sección rectangular de hormigón con inercia agrietada (`overwrite=true` conserva los factores omitidos salvo con `remove_reduction=true`) |
| `robot_assign_section` | Asigna una sección a barras |
| `robot_define_support` | Crea o redefine un apoyo nodal rígido, elástico (`KX..HZ`), inclinado (`alpha/beta/gamma`) o unidireccional (`one_way`) |
| `robot_assign_support` | Asigna un apoyo a nudos |
| `robot_assign_line_support` | Asigna apoyos lineales a bordes de panel (`I_LT_EDGE_SUPPORT`) o lecho elástico en barras |
| `robot_define_elastic_ground` | Define un terreno elástico de Winkler (`Kz` en kN/m³) sobre un espesor de panel |
| `robot_assign_planar_support` | Asigna una definición de terreno elástico de Winkler a paneles de cimentación |
| `robot_remove_support` | Retira apoyos de nudos, bordes, losas o barras con protección ante mecanismos y borrado opcional de etiquetas |
| `robot_create_load_case` | Crea un caso simple estático |
| `robot_add_loads` | Añade peso propio, fuerzas/desplazamientos en nudos, cargas puntuales/repartidas/trapezoidales/momentos/térmicas en barras y cargas uniformes/contorno/lineales/puntuales/hidrostáticas en paneles y claddings |
| `robot_create_cladding` | Crea un revestimiento/bardage no mallado (one-way X/Y o two-way) desde puntos o nudos |
| `robot_copy_loads` | Copia cargas de un caso simple a otro con escalado, remapeo de IDs y filtro antiduplicados |
| `robot_scale_loads` | Multiplica por un factor las magnitudes de registros de carga en un caso simple |
| `robot_edit_load` | Edita valores y/o elementos asignados de un registro de carga por índice |
| `robot_convert_loads_to_masses` | Convierte casos simples ponderados a masas dinámicas/modales (`I_LRT_MASS_ACTIVATION`) |
| `robot_add_masses` | Añade masas concentradas nodales (t) y masas lineales en barras (t/m) |
| `robot_apply_wind_snow` | Calcula presiones EN 1991-1-4 / 1991-1-3 y crea casos `WIND`/`SNOW` sobre paneles/revestimientos |
| `robot_create_combinations` | Crea combinaciones manuales con sus factores |
| `robot_create_nec_combinations` | Genera y crea las combinaciones LRFD de la NEC-SE-CG §3.4.3 (y D+L de servicio) a partir de los casos D, L, Lr, W, Ex y Ey; `seismic_scale_x/y` aplica la escala del espectro cuando va en las combinaciones (p. ej. I·g/R) |
| `robot_create_panel` | Crea un panel plano por su contorno, con espesor y modelo de cálculo existentes |
| `robot_delete_elements` | Borra barras, nudos, paneles o casos y combinaciones |
| `robot_delete_loads` | Borra cargas de un caso por su índice en `robot_list_loads` |
| `robot_set_structural_type` | Convierte barras en columnas o vigas (objeto constructivo); `AUTO` decide por geometría (> 45° = columna) |
| `robot_create_storeys` | Crea los pisos y asigna a cada uno sus columnas y las vigas de su nivel superior |
| `robot_create_axis_grid` | Traza y activa una malla de ejes (p. ej. 1, 2, 3… en X y A, B, C… en Y); en Z, los pisos |
| `robot_run_calculation` | Lanza el cálculo, recoge mensajes y diagnostica con `robot_check_model` si falla |
| `robot_create_modal_case` | Crea o edita un caso de análisis modal (modos, participación %, Lanczos/subespacio, matriz de masas) |
| `robot_set_case_analysis` | Cambia un caso simple o combinación a análisis lineal, P-Delta o no lineal |
| `robot_create_buckling_case` | Crea un caso de pandeo global (Euler) copiando las cargas de un caso simple |
| `robot_export_results` | Exporta cualquier tabla de resultados a CSV (UTF-8 con BOM, `,`/`;`) o XLSX multihoja en disco |
| `robot_set_view` | Cambia proyección, zoom, diagramas activos, casos y atributos visuales sin tocar el modelo |
| `robot_reset_view` | Restablece Robot a vista 3D XYZ limpia, sin diagramas y en diseño estándar |
| `robot_capture_view` | Captura la vista a PNG (≤ 1600 px) y la devuelve como `ImageContent` MCP |
| `robot_export_calc_note` | Exporta la nota de cálculo nativa de `PrintEngine` (RTF/HTML/TXT) |
| `robot_generate_report` | Genera un informe completo DOCX (o HTML de respaldo) en FR/ES con resultados, PASS/FAIL e imágenes |
| `robot_save_project` | Guarda o «guarda como»; `create_folder` crea la carpeta |
| `robot_add_steel_sections` | Carga perfiles laminados del catálogo (lista o `range='HEA 100..HEA 400'`) como secciones del proyecto, con material opcional |
| `robot_define_steel_section` | Crea o redefine una sección metálica paramétrica (`i`, `box`, `tube`, `angle`, `channel`) en mm y compara con cálculo analítico |
| `robot_define_concrete_shape` | Define secciones de hormigón en T, L, circular o rectangular manteniendo factores de inercia agrietada |
| `robot_define_timber_section` | Define una sección rectangular de madera con material opcional y verificación geométrica |
| `robot_define_tapered_section` | Define secciones variables/acarteladas en I o rectangular mediante extremos inicio/fin |
| `robot_new_project` | Crea un proyecto nuevo del tipo indicado y, con `path`, lo guarda con ese nombre (crea la carpeta si se pide) |
| `robot_open_project` | Abre un `.rtd` existente |
| `robot_restore_backup` | Restaura una copia de seguridad abriendo una copia de trabajo (sin tocar el respaldo) y, si `save_over_original=true`, guarda sobre la ruta original |
| `robot_set_preferences` | Configura normas de diseño, bases de datos y unidades de pantalla (no invalida resultados FEM) |
| `robot_define_material` | Crea o redefine un material desde catálogo (`from_database`) o con propiedades manuales (`E`, `nu`, `density`, `thermal_coeff`, `strength_mpa`) |
| `robot_move_nodes` | Mueve nudos por delta o coordenadas absolutas con guardas de apoyos, cargas, paneles, coincidencia y longitud nula |
| `robot_define_bar_release` | Define y asigna relajaciones de barra (`pinned-pinned`, `fixed-pinned`, `pinned-fixed` o DOFs con rigidez elástica) |
| `robot_define_bar_offset` | Define y asigna excentricidades rígidas de barra (`local` o `global`, en m) |
| `robot_set_bar_properties` | Asigna ángulo Gamma, relajación, offset o comportamiento (`standard`, `truss`, `tension_only`, `compression_only`, `cable`) |
| `robot_create_rigid_link` | Crea uniones rígidas master-slave entre nudos existentes |
| `robot_create_node_compatibility` | Define compatibilidades nodales de GDL entre pares de nudos |
| `robot_copy_elements` | Copia nudos, barras o paneles traslacionalmente reutilizando nudos coincidentes (< 1 mm) |
| `robot_transform_elements` | Traslada, rota o refleja elementos en el sitio o como copia |
| `robot_divide_bars` | Divide barras en partes o posiciones relativas preservando sección, relajaciones extremas y cargas |
| `robot_intersect_bars` | Detecta cruces 3D entre barras y las divide creando nudos comunes |
| `robot_add_panel_opening` | Abre un hueco poligonal/rectangular interior en un panel existente |
| `robot_define_thickness` | Define o redefine un espesor uniforme u ortótropo nervado |
| `robot_set_panel_model` | Configura modelo de cálculo (shell, plate, membrane, reparto) y opciones de malla |
| `robot_create_walls_from_storeys` | Crea muros verticales entre niveles de piso siguiendo una polilínea en planta |
| `robot_generate_structure` | Genera pórticos 3D, naves industriales, cerchas o edificios completos en un único lote |
| `robot_import_geometry` | Importa nudos y barras desde archivos locales CSV, XLSX o DXF con fusión por tolerancia |
| `robot_define_steel_member_type` | Define tipos de barra metálica (pandeo Ky/Kz, vuelco, flechas límite) y los asigna a barras |
| `robot_create_steel_design_group` | Crea grupos de dimensionamiento metálico con familias de perfiles candidatos |
| `robot_run_steel_design` | Verifica o dimensiona acero con `RDimServer` (y aplica secciones solo si `apply_sizing=true`) |
| `robot_run_rc_design` | Calcula armado teórico de losas y barras con `ConcrReinfEngine` (respaldo ACI en barras si aplica) |
| `robot_create_seismic_cases` | Crea casos sísmicos según norma activa (`EC8`, `RPA`, `PS92`) o espectrales desde caso modal |
| `robot_generate_code_combinations` | Genera combinaciones automáticas por normativa (`ULS`, `SLS`, `ACCIDENTAL`, `SEISMIC`) |

Total: 116 herramientas (46 de solo lectura y 70 de escritura).

Reglas de toda escritura:

1. `dry_run=true` por defecto: valida y devuelve el plan sin tocar el modelo. Se aplica con
   `dry_run=false`.
2. Si el modelo tiene resultados vigentes y el cambio los invalida, hace falta además
   `discard_results=true`. Las combinaciones no invalidan resultados; todo lo demás sí.
3. Se valida antes de escribir y se relee lo escrito. Si algo no cuadra, la herramienta falla.
4. No hay deshacer en Robot: antes de aplicar cualquier escritura, cálculo o reemplazo de proyecto
   abierto se guarda automáticamente una copia `.rtd` en `%LOCALAPPDATA%\robot_mcp\backups\`
   (máximo 20 por proyecto; se desactiva con `ROBOT_MCP_BACKUP=0`). Si la escritura falla a medias
   después de crear elementos (`robot_create_nodes`, `robot_create_bars`, `robot_create_panel`,
   `robot_create_load_case`, `robot_create_combinations`, `robot_create_nec_combinations`,
   `robot_add_steel_sections`), los revierte y reporta la copia en el error. El borrado se niega a
   dejar el modelo incoherente: no borra nudos que usan barras, casos que usa una combinación que
   se queda, ni las cargas que Robot genera al repartir paneles.

`robot_new_project` y `robot_open_project` reemplazan el proyecto activo sin guardarlo: si hay uno
abierto exigen `discard_current=true`. Los perfiles laminados se cargan con
`LoadFromDBase`; no se pueden crear secciones de acero a medida.

No incluye: casos modales o espectrales (el espectro se define en Robot), espesores ni
modelos de cálculo de panel nuevos, ni secciones a medida que no sean rectangulares de hormigón. Eso se
hace en Robot.

Unidades: m, cm, cm², cm⁴, MPa, kN/m³; resultados y cargas en kN, kN/m, kN·m, mm, rad y t.
Las listas largas están paginadas (`limit`, `offset`).

## Variables de entorno

| Variable | Efecto |
|---|---|
| `ROBOT_INTEROP_DLL` | Ruta de `Interop.RobotOM.dll` si no está en la instalación estándar |
| `ROBOT_MCP_AUTOSTART=1` | El servidor arranca Robot si no está abierto (por defecto no lo hace) |
| `ROBOT_MCP_READ_ONLY=1` | No registra las herramientas de escritura, cálculo ni guardado (quedan 43) |
| `ROBOT_MCP_BACKUP=0` | Desactiva las copias de seguridad automáticas `.rtd` antes de escribir/calcular |
| `ROBOT_MCP_TIMEOUT` | Segundos de espera por llamada (120) |
| `ROBOT_MCP_STARTUP_GRACE` | Segundos que debe llevar abierto Robot antes de conectar (40) |

## Arquitectura

```text
robot_structural_mcp/
  server.py          MCPServer, instrucciones y entrada main()
  registry.py        Registro central (register_all) de lecturas y escrituras
  core/              Infraestructura sin ingeniería: conexión COM (on_robot),
                     modo no interactivo, sesión/selecciones, errores, formato,
                     etiquetas, geometría básica, copias de seguridad y guarda (_execute)
  engineering/       Cálculos puros sin COM ni MCP (aci318, nec, spectral, deflection)
  domains/           Herramientas MCP agrupadas por capacidad:
    project/         salud, info, nuevo, abrir, guardar, calcular, backups
    geometry/        nudos, barras, paneles, pisos, ejes, tipo estructural y borrado
    sections/        secciones, materiales, espesores y catálogos de perfiles
    supports/        tipos de apoyo y asignación a nudos
    loads/           casos de carga, cargas, combinaciones manuales y NEC
    results/         reacciones, desplazamientos, barras, paneles, envolventes, modos, pisos
    checks/          verificaciones NEC-SE-DS y diseño ACI 318-19
scripts/             Utilidades de desarrollo (dump_robotom, check_api_names, snapshot_tools)
tests/
  offline/           Pruebas rápidas sin Robot (mocks, cuentas a mano y snapshot de herramientas)
  robot/             Pruebas de extremo a extremo contra Robot real
```

### Dónde va una herramienta nueva

1. Pon las fórmulas o lógica pura (sin `om` ni `ToolError`) en `robot_structural_mcp/engineering/`.
2. Elige el dominio en `robot_structural_mcp/domains/<dominio>/`: añade la herramienta en `read.py` (solo lectura) o `write.py` (escritura con `dry_run=true` y `_execute(..., tool=...)`), o en un submódulo importado por `register_read` / `register_write`.
3. Toda llamada COM pasa por `core.connection.on_robot`; nunca importes `engineering` ni `domains` desde `core/`.
4. Si la herramienta aparece o cambia de esquema, regenera la foto esperada con `.venv\Scripts\python.exe scripts\snapshot_tools.py --update`.

## Pruebas

Sin Robot (tardan segundos):

```bash
.venv\Scripts\python.exe tests\offline\snapshot_test.py
.venv\Scripts\python.exe tests\offline\offline_test.py
.venv\Scripts\python.exe tests\offline\offline_design_test.py
.venv\Scripts\python.exe tests\offline\offline_backup_test.py
.venv\Scripts\python.exe tests\offline\offline_rollback_test.py
.venv\Scripts\python.exe tests\offline\smoke_test.py
```

`smoke_test.py` con Robot cerrado comprueba el arranque y los mensajes de error; con un modelo abierto muestra datos reales (solo lectura). `offline_test.py` comprueba el marcador no interactivo, el hilo COM ocupado, casos estrictos, cargas generadas, combinaciones NEC, fórmulas ACI a mano, traducciones de selección, que toda llamada a `_execute` pase `tool=` y la separación de dependencias entre `core/` y `engineering/`.

Contra Robot real (requiere Windows, Robot instalado y **cerrado** antes de empezar):

```bash
.venv\Scripts\python.exe tests\robot\state_test.py
```

Prueba de estados, con Robot **cerrado**: abre su propio Robot, crea un pórtico de 2 pisos, lo
calcula y contrasta reacciones con el peso calculado a mano, lo desactualiza, cierra y reabre
Robot con el servidor en marcha, y al final lo cierra sin guardar (31 comprobaciones, ~3 min).
No requiere tocar nada: verifica que Robot no haga ninguna pregunta. Se niega a empezar si ya hay
un Robot abierto.

```bash
.venv\Scripts\python.exe tests\robot\write_test.py
```

Prueba de escritura, también con Robot **cerrado**: construye el mismo pórtico solo con las
herramientas MCP, lo carga, combina y calcula, contrasta con la cuenta a mano y comprueba los
rechazos (duplicados, números existentes, resultados vigentes) y que Robot no pregunte nada
(58 comprobaciones, ~2 min).

```bash
.venv\Scripts\python.exe tests\robot\checks_test.py
```

Prueba de las verificaciones NEC, con Robot **cerrado**: añade al pórtico dos casos laterales
de valor conocido (uno asimétrico, que provoca torsión) y compara cada verificación con la
misma cuenta hecha a partir de las herramientas de lectura (26 comprobaciones, ~1 min).

`tests\robot\make_fixture.py` crea ese pórtico en el Robot abierto, pero **reemplaza el proyecto
activo**: no lo ejecutes con un modelo real sin guardar.

```bash
.venv\Scripts\python.exe tests\robot\steel_project_test.py
```

Prueba de perfiles y proyectos, con Robot **cerrado**: crea un proyecto con nombre en una carpeta
nueva, carga un IPE y un HEA del catálogo, los usa en una barra, guarda, crea otro proyecto,
reabre el primero y comprueba que el perfil sigue ahí. Sin verificar todavía contra Robot.

```bash
.venv\Scripts\python.exe tests\robot\panel_test.py
```

Prueba de paneles, con Robot **cerrado**: convierte la losa del pórtico en panel de reparto,
le pone 2 kN/m², calcula y comprueba el modelo de cálculo del panel, la lectura de la carga
superficial, las 4 cargas trapezoidales que Robot genera en las vigas (suman los 40 kN de la
losa) y la reacción total de 400 kN (8 comprobaciones, ~1 min).

```bash
.venv\Scripts\python.exe tests\robot\design_test.py
```

Prueba de las herramientas añadidas el 2026-11-12, con Robot **cerrado**, sobre el pórtico con
su losa de elementos finitos. Crea las combinaciones NEC y las relee. Comprueba:

- La flecha de D+L es la suma de las de D y L.
- Los momentos de la losa salen con ambos signos.
- El As de la viga coincide con el cálculo a mano a partir de `robot_get_bar_forces`.
- La columna queda con la cuantía mínima.
- Un panel nuevo con 3 kN/m² eleva la reacción a 420 kN.
- Cada borrado y cada rechazo funcionan (33 comprobaciones, ~2 min).

```bash
.venv\Scripts\python.exe tests\robot\backup_test.py
.venv\Scripts\python.exe tests\robot\deflection_test.py
```

Pruebas reales de copias de seguridad/restauración (`backup_test.py`) y de flecha absoluta en
voladizo y viga biapoyada (`deflection_test.py`), ambas con Robot **cerrado**.

## Evaluación

El 2026-11-10 un subagente (Sonnet) resolvió a ciegas 10 preguntas de solo lectura sobre una copia
de un edificio real: 10 de 10 con 20 llamadas. De sus críticas salieron el filtro
`structural_type` y el contexto de barra en los extremos. Ese juego de preguntas y el guion de
la skill `mcp-builder` se retiraron el 2026-11-12 porque el modelo cambió y sus respuestas ya no
valían; si se quiere repetir, hay que generar preguntas nuevas sobre el estado actual del modelo.

## Cosas que no son obvias

- **Selecciones e idioma.** La sintaxis de selección de Robot depende del idioma: `1to4` en inglés
  es `1A4` en español, y en español `1to4` selecciona *todo*. El servidor acepta `1to10`, `1A10`,
  `1to20By2` y los traduce (`Session._from_text`). No llames a `FromText` directamente.
- **Conexión.** `RobotApplicationClass()` tumba el proceso con pythonnet 3. Se instancia por
  ProgID (`create_application`).
- **Un solo hilo.** Toda llamada COM pasa por `on_robot`; el SDK ejecuta las herramientas en un pool.
- **stdout es del protocolo.** Los logs van a stderr; no uses `print` en el servidor.
- **Inercia agrietada: la inercia que reporta la API no dice si la reducción se aplica.**
  Hay dos mediciones que no encajan entre sí y el mecanismo interno de Robot no está aclarado:
  - *Secciones creadas por API* (experimento del 2026-11-11, ya retirado: voladizos contrastados con
    PL³/3EI, en proyectos FRAME_3D y BUILDING, barras tipadas o no): el análisis sigue el valor
    de `GetValue(I_BSDV_IY)`. Coeficiente 0.5 con ese valor reducido da el doble de flecha; el
    mismo coeficiente con ese valor forzado a la inercia bruta da la flecha sin reducir.
  - *Edificio real definido en la interfaz* (una sección de viga con coeficiente 0.5 y
    `GetValue` igual a la inercia bruta): el análisis SÍ usa la inercia reducida. Comprobado tres
    veces sobre una copia: recalcular tal cual y redefinirla con `robot_define_concrete_section`
    y 0.5 dan exactamente el mismo T1; quitarle el coeficiente lo baja un 17 %.
  Consecuencias: `i*_stored_over_gross` es solo informativo y no debe usarse para afirmar que
  falta la reducción; `robot_define_concrete_section` deja la sección en un estado que analiza
  con la reducción aplicada una sola vez en ambos casos; y la única verificación fiable es
  comparar períodos o flechas con y sin coeficiente, en una copia.
- **Etiquetas.** `Labels.GetMany` no devuelve todas (omite espesores ortótropos y su material).
  Usa `_labels()`, que une `GetMany` con `GetAvailableNames` y filtra con `Exist` / `IsUsed`.
- **Pisos.** `CreateByStorey` es fiable para barras; para nudos devuelve números sin sentido.
- **Varias instancias de Robot.** COM se engancha a una sola; trabaja con una abierta.
- **Resultados: unidades y signos.** La API devuelve N, N·m, m, rad y kg. `FX > 0` en barras es
  compresión. En casos espectrales el signo no es físico; por eso `robot_check_rc_members`
  descompone cada combinación que incluye un caso `DYNAMIC_SPECTRAL` en parte estática +
  `|factor|·|espectral|` y evalúa todas las combinaciones de signo.
- **Resultados: velocidad.** Cada lectura (`Forces.Value`, `Reactions.Value`…) cuesta unos 10 ms
  por COM, así que cada llamada está limitada a 600 lecturas (`MAX_READS`). Para envolventes se usa
  `Results.Extremes`, que busca dentro de Robot (~50 ms por componente) y coincide con la lectura
  valor a valor.
- **Derivas.** `robot_get_storey_results` devuelve el `dr` de la tabla de pisos de Robot, sin
  amplificar; los factores de norma (0.75·R en NEC) y el de reducción del espectro los aplica quien
  consulta.
- **Resultados desactualizados.** Con estado `OUT_OF_DATE` la API no entrega resultados
  (`Results.Available` es falso); las herramientas lo dicen y piden recalcular.
- **Arranque de Robot.** Si se pide `Robot.Application` mientras Robot arranca (medido a los 2, 5 y
  ~15 s; a los 45 s ya no), Windows abre otra instancia oculta que se queda viva. Por eso el
  servidor no conecta con un Robot abierto hace menos de `ROBOT_MCP_STARTUP_GRACE` segundos
  (`robot_health` responde `ready: false`). Como red de seguridad, si una conexión hace aparecer
  un proceso `robot.exe` nuevo y sin título, lo cierra y pide reintentar.
- **Diálogos al modificar.** Con `Interactive = 1` (lo normal cuando el usuario trabaja en
  Robot), modificar por API un modelo calculado abre el diálogo «Los resultados de cálculos
  pueden desactualizarse. ¿Desea continuar?» y la llamada COM queda bloqueada hasta que alguien
  responde. Con `Interactive = 0` no pregunta y devuelve al instante. Por eso toda escritura y
  el cálculo pasan por `non_interactive()`, que lo restaura al salir y deja un archivo marcador
  en la carpeta temporal para repararlo si el servidor muere a mitad. Cerrar con
  `Quit(I_QO_DISCARD_CHANGES)` no pregunta. `tests\robot\dialog_watch.py` registra estos diálogos.
- **La API de Robot no valida.** Medido: `Nodes.Create` con un número existente **cambia las
  coordenadas** de ese nudo; `Bars.Create` admite barras duplicadas e ignora en silencio las que
  usan nudos inexistentes; `CaseFactors.New` acepta casos que no existen. `Bars.FindWithNodes` y
  `Nodes.GetConnectedBars` devuelven vacío, así que tanto los duplicados (`robot_create_bars`) como
  las barras conectadas antes de borrar nudos (`robot_delete_elements`) se detectan recorriendo
  todas las barras. Toda validación está en `domains/*/write.py`, antes de escribir.
- **Qué invalida resultados.** Nudos, barras, secciones o apoyos en uso, casos y cargas dejan el
  estado en `OUT_OF_DATE`; también el tipo estructural, los pisos y hasta una malla de ejes,
  aunque no cambien el análisis. Las combinaciones y las etiquetas sin usar no. Tras calcular, Robot
  congela los resultados (`ResultsFreeze`), pero una escritura no interactiva los descongela sola.
- **Masa de piso.** `Results.Storeys.Values(piso, caso).Mass` depende del caso cuando el modelo
  no tiene masas dinámicas: en el pórtico de prueba da la masa del peso propio para ese caso y
  cero para una combinación. Con análisis modal es la misma para todos los casos. Por eso
  `robot_check_irregularities` lee la masa del caso modal, o del que se indique en `mass_case`, y
  `robot_get_storey_results` también la lee del caso modal si existe.
- **Torsión en casos espectrales.** La deriva de cada borde se aproxima como diferencia de
  desplazamientos ya combinados (CQC), no como combinación de derivas modales; la herramienta lo
  marca con `approximate`. Para una comprobación exacta hace falta un caso estático.
- **P-Δ.** Δ y V salen del mismo caso sísmico, así que el factor de escala no altera Qi.
- **Cargas generadas por Robot.** Con paneles de reparto (modelo de cálculo sin elementos
  finitos, `I_LT_PANEL_CALC_MODEL`), Robot crea al calcular un registro por viga con la carga del
  panel ya repartida (`BAR_UNIFORM` o `BAR_TRAPEZOIDALE`) y lo marca `IsAutoGenerated`
  (`IRobotLoadRecordCommon`). En un edificio real son casi todos los registros de cada caso. No salen en la
  tabla de cargas de Robot, y sumarlos a la carga del panel la cuenta dos veces;
  `robot_list_loads` y `robot_list_load_cases` los separan. Aparecen un momento después de
  `CalculateEx`: leídos en la misma sesión COM justo al terminar, aún no estaban.
- **Cargas trapezoidales.** `GetValue` devuelve 0 en `PX1..PZ2`; la forma se lee por puntos con
  `IRobotLoadRecordBarTrapezoidal.PointCount` y `GetPoint(i, px, py, pz, x)`.
- **Cargas de casos espectrales.** El único registro de un caso sísmico espectral es su espectro
  (tipo 48, sin nombre en la API, con el nombre del espectro en `Description`); pedirle
  `ObjectType` u `Objects` da `E_FAIL`. `robot_list_loads` lo lista con `objects: null`.
- **Paneles sin material.** Un espesor sin material deja pasar la creación del panel, pero una
  losa de elementos finitos así no supera la verificación del cálculo (`FAILED_VERIFICATION`).
  Los paneles de solo reparto sí calculan. `robot_create_panel` avisa en el ensayo.
- **Extremos de paneles.** `IRobotFeExtremeValue.Panel` devuelve 0; el nudo y el elemento sí
  vienen. Por eso `robot_get_panel_forces` no dice el panel.
- **Barras sin tipo estructural.** Las barras creadas por la API no son `BEAM` ni `COLUMN`;
  tanto `robot_check_rc_members` como `robot_set_structural_type` (`AUTO`) las clasifican por la
  misma regla (`is_column`: > 45° es columna, ≤ 45° es viga), y los filtros `structural_type` no
  las encuentran hasta asignarles el tipo. Los modelos que vienen de Revit sí traen el tipo.
- **Mensajes de cálculo.** Si el cálculo deja avisos, Robot abre la ventana «Mensajes de
  cálculo». No bloquea, pero queda abierta.
- **Flechas absolutas.** Con `reference='absolute'`, `robot_get_bar_deflections` consulta
  `Deflections.Value(barra, caso, x)` en 11 estaciones (`0, 0.1 … 1`), suma los desplazamientos
  nodales proyectados al eje local `z` (teniendo en cuenta `bar.Gamma`) e interpolados en `x`, y
  devuelve el máximo y `x_uz_absolute`. Para voladizos reproduce el desplazamiento real de la punta.
- **Copias de seguridad.** Robot no tiene API de deshacer; `SaveToFormat(I_PSF_RTD, path)` exporta
  una copia sin cambiar `Project.FileName`. `robot_restore_backup` abre siempre una copia de trabajo
  para no alterar el respaldo y, con `save_over_original=true`, guarda sobre la ruta original.
- **Sin verificar:** área de paneles (`CalcArea` devolvió 0 en la prueba, por eso no se expone);
  la red de seguridad del arranque y la reparación del modo no interactivo tras un fallo, que no
  llegaron a dispararse; un cálculo que falle o tarde mucho; y la escritura sobre un modelo
  grande (crear barras recorre todas las existentes, ~4 ms por barra). La escritura solo se ha
  probado sobre el pórtico de prueba, nunca sobre un modelo real.

## Siguientes fases

1. Resultados que faltan: tensiones; flecha diferida (ACI 24.2.4).
2. Escritura que falta: espectro y casos sísmicos, espesores y modelos de cálculo de panel.
3. Diseño: cortante por capacidad y nudo columna fuerte-viga débil (ACI 18), secciones
   prefabricadas (dobles T).
