import streamlit as st
import pandas as pd
#import sqlite3
from datetime import datetime, timedelta, date, time
import pytz
import io # Para crear el Excel en memoria
import psycopg2

st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")

def obtener_conexion():
        return psycopg2.connect(st.secrets["DATABASE_URL"])

@st.cache_data(ttl=300)

def cargar_datos(query, parametros=None):
    # Traduce '?' de SQLite a '%s' de PostgreSQL automáticamente
    query_pg = query.replace("?", "%s")
    conn = obtener_conexion()
    try:
        df = pd.read_sql_query(query_pg, conn, params=parametros)
    finally:
        conn.close()
    return df

 # --- FUNCIONES DE BASE DE DATOS Y CONFIGURACIÓN ---
def ejecutar_query(query, parametros=None):
    # Traduce sintaxis de SQLite a PostgreSQL automáticamente
    query_pg = query.replace("?", "%s").replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    conn = obtener_conexion()
    try:
        with conn.cursor() as cur:
            cur.execute(query_pg, parametros)
        conn.commit()
    finally:
        conn.close()
    st.cache_data.clear()

@st.cache_resource
def inicializar_db():

   

    

    # --- INICIALIZACIÓN DE TABLAS EN SUPABASE (POSTGRESQL) ---

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Lugares (
            id_lugar INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT,
            pais TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Alojamientos (
            id_alojamiento INTEGER PRIMARY KEY AUTOINCREMENT,
            id_lugar INTEGER,
            nombre TEXT,
            fecha_checkin TEXT,
            fecha_checkout TEXT,
            reservacion_ref TEXT,
            url_documento TEXT,
            notas TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Puntos_Transito (
            id_punto INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT,
            tipo TEXT,
            ciudad TEXT,
            notas TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Desplazamientos (
            id_desplazamiento INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo_transporte TEXT,
            origen TEXT,
            destino TEXT,
            fecha_hora_salida TEXT,
            fecha_hora_llegada TEXT,
            reservacion_ref TEXT,
            url_documento TEXT,
            zona_horaria_origen TEXT,
            zona_horaria_destino TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Actividades (
            id_actividad INTEGER PRIMARY KEY AUTOINCREMENT,
            id_lugar INTEGER,
            nombre TEXT,
            tipo TEXT,
            notas TEXT,
            fecha TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Checklist (
            id_item INTEGER PRIMARY KEY AUTOINCREMENT,
            categoria TEXT,
            item TEXT,
            completado INTEGER DEFAULT 0
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Presupuesto (
            id_gasto INTEGER PRIMARY KEY AUTOINCREMENT,
            categoria TEXT,
            concepto TEXT,
            monto REAL,
            divisa TEXT
        )
    """)

    # Reparar columnas faltantes en Alojamientos
    for col in ["fecha_hora_checkin", "fecha_hora_checkout", "url_ubicacion"]:
        ejecutar_query(f"ALTER TABLE Alojamientos ADD COLUMN IF NOT EXISTS {col} TEXT")
    ejecutar_query("ALTER TABLE Puntos_Transito ADD COLUMN IF NOT EXISTS url_ubicacion TEXT")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS estado_reserva TEXT")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS costo_estimado REAL")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS requiere_reserva BOOLEAN")
    ejecutar_query("ALTER TABLE Presupuesto ADD COLUMN IF NOT EXISTS origen_tipo TEXT")
    ejecutar_query("ALTER TABLE Presupuesto ADD COLUMN IF NOT EXISTS origen_id INTEGER")



inicializar_db()

def parse_datetime(dt_str):
    if pd.isna(dt_str) or not dt_str or str(dt_str).strip() == "":
        return date.today(), time(12, 0)
    try:
        dt = pd.to_datetime(str(dt_str))
        return dt.date(), dt.time()
    except:
        return date.today(), time(12, 0)

def sincronizar_gasto(origen_tipo, origen_id, categoria, concepto, monto, divisa):
    if monto and monto > 0:
        existe = cargar_datos(
            "SELECT id_gasto FROM Presupuesto WHERE origen_tipo = ? AND origen_id = ?",
            (origen_tipo, origen_id)
        )
        if not existe.empty:
            ejecutar_query(
                "UPDATE Presupuesto SET categoria=?, concepto=?, monto=?, divisa=? WHERE origen_tipo=? AND origen_id=?",
                (categoria, concepto, monto, divisa.upper(), origen_tipo, origen_id)
            )
        else:
            ejecutar_query(
                "INSERT INTO Presupuesto (categoria, concepto, monto, divisa, origen_tipo, origen_id) VALUES (?, ?, ?, ?, ?, ?)",
                (categoria, concepto, monto, divisa.upper(), origen_tipo, origen_id)
            )
    else:
        # Si el monto se edita a 0, elimina el gasto asociado
        ejecutar_query(
            "DELETE FROM Presupuesto WHERE origen_tipo = ? AND origen_id = ?",
            (origen_tipo, origen_id)
        )

# NUEVA FUNCIÓN: Generar el respaldo en Excel
@st.cache_data
def generar_excel():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        # Extraemos todas las tablas importantes a diferentes pestañas del Excel
        cargar_datos("SELECT * FROM Alojamientos").to_excel(writer, sheet_name='Hoteles', index=False)
        cargar_datos("SELECT * FROM Desplazamientos").to_excel(writer, sheet_name='Transportes', index=False)
        cargar_datos("SELECT * FROM Actividades").to_excel(writer, sheet_name='Actividades', index=False)
        cargar_datos("SELECT * FROM Presupuesto").to_excel(writer, sheet_name='Presupuesto', index=False)
        cargar_datos("SELECT * FROM Lugares").to_excel(writer, sheet_name='Lugares', index=False)
        cargar_datos("SELECT * FROM Puntos_Transito").to_excel(writer, sheet_name='Puntos de Tránsito', index=False)
    return output.getvalue()

st.title("✈️ Mi Organizador de Viaje")
st.markdown("---")

# ¡NUEVO!: Se agregó "📍 Lugares" al menú
menu = st.sidebar.radio("Ir a:", ["🗺️ Itinerario Maestro", "📍 Lugares", "🏨 Alojamientos", "🚉 Puntos de Tránsito", "🚆 Transportes", "📸 Actividades", "📋 Documentos y Checklist", "💰 Presupuesto"])

# NUEVO: Botón de Respaldo Offline
st.sidebar.markdown("---")
st.sidebar.subheader("💾 Respaldo Offline")
st.sidebar.download_button(
    label="📥 Descargar todo a Excel",
    data=generar_excel(),
    file_name=f"Respaldo_Viaje_{date.today()}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

# Cargar catálogos comunes
try:
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares ORDER BY nombre")
    opciones_lugares = dict(zip(df_lugares['nombre'], df_lugares['id_lugar']))
    df_puntos = cargar_datos("SELECT nombre FROM Puntos_Transito ORDER BY nombre")
    lista_puntos = [p for p in df_puntos['nombre'].tolist() if p] + ["Otra (Nueva...)"]
except:
    opciones_lugares = {}
    lista_puntos = ["Otra (Nueva...)"]

# --- PESTAÑA 0: ITINERARIO MAESTRO ---
if menu == "🗺️ Itinerario Maestro":
    st.header("🗺️ Itinerario Maestro")
    
    df_trans = cargar_datos("SELECT tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, url_documento, zona_horaria_origen, zona_horaria_destino FROM Desplazamientos ORDER BY fecha_hora_salida")
    df_hoteles = cargar_datos("SELECT nombre, fecha_hora_checkin, fecha_hora_checkout, url_ubicacion, url_documento FROM Alojamientos")
    df_act = cargar_datos("SELECT nombre, tipo, fecha FROM Actividades WHERE fecha IS NOT NULL AND fecha != ''")
    
    df_trans['fecha_salida'] = df_trans['fecha_hora_salida'].astype(str).str[:10]
    df_hoteles['fecha_in'] = df_hoteles['fecha_hora_checkin'].astype(str).str[:10]
    df_hoteles['fecha_out'] = df_hoteles['fecha_hora_checkout'].astype(str).str[:10]
    
    todas_las_fechas = df_trans['fecha_salida'].tolist() + df_hoteles['fecha_in'].tolist() + df_hoteles['fecha_out'].tolist() + df_act['fecha'].tolist()
    fechas_limpias = [f for f in todas_las_fechas if isinstance(f, str) and len(f) == 10 and f.startswith("20")]
    
    if fechas_limpias:
        min_date = datetime.strptime(min(fechas_limpias), "%Y-%m-%d")
        max_date = datetime.strptime(max(fechas_limpias), "%Y-%m-%d")
        calendario_viaje = [(min_date + timedelta(days=i)).strftime("%Y-%m-%d") for i in range((max_date - min_date).days + 1)]
        
        for dia in calendario_viaje:
            with st.container():
                st.subheader(f"📅 {dia}")
                
                checkins_hoy = df_hoteles[df_hoteles['fecha_in'] == dia]
                for _, hotel in checkins_hoy.iterrows():
                    link_map = f" [📍 Mapa]({hotel['url_ubicacion']})" if pd.notna(hotel['url_ubicacion']) and hotel['url_ubicacion'] else ""
                    link_doc = f" [📄 Reserva]({hotel['url_documento']})" if pd.notna(hotel['url_documento']) and hotel['url_documento'] else ""
                    st.info(f"🏨 **Check-in**: {hotel['nombre']} (A partir de las {str(hotel['fecha_hora_checkin'])[11:16]}){link_map}{link_doc}")
                
                estancias = df_hoteles[(df_hoteles['fecha_in'] < dia) & (df_hoteles['fecha_out'] > dia)]
                for _, hotel in estancias.iterrows():
                    link_map = f" [📍 Mapa]({hotel['url_ubicacion']})" if pd.notna(hotel['url_ubicacion']) and hotel['url_ubicacion'] else ""
                    link_doc = f" [📄 Reserva]({hotel['url_documento']})" if pd.notna(hotel['url_documento']) and hotel['url_documento'] else ""
                    st.info(f"🛏️ **Hospedaje**: {hotel['nombre']}{link_map}{link_doc}")
                
                viajes_hoy = df_trans[df_trans['fecha_salida'] == dia]
                for _, viaje in viajes_hoy.iterrows():
                    link_doc = f" [📄 Boleto]({viaje['url_documento']})" if pd.notna(viaje['url_documento']) and viaje['url_documento'] else ""
                    zh_o = f" {viaje['zona_horaria_origen']}" if pd.notna(viaje['zona_horaria_origen']) and viaje['zona_horaria_origen'] else ""
                    zh_d = f" {viaje['zona_horaria_destino']}" if pd.notna(viaje['zona_horaria_destino']) and viaje['zona_horaria_destino'] else ""
                    
                    hora_salida = str(viaje['fecha_hora_salida'])[11:16]
                    hora_llegada = str(viaje['fecha_hora_llegada'])[11:16]
                    
                    st.warning(f"🚆 **{viaje['tipo_transporte']}**: {viaje['origen']} ➔ {viaje['destino']} (Salida: {hora_salida}{zh_o} - Llegada: {hora_llegada}{zh_d}){link_doc}")      

                acts_hoy = df_act[df_act['fecha'] == dia]
                for _, act in acts_hoy.iterrows():
                    icono = "🛍️" if act['tipo'] == "Compras" else "🍽️" if act['tipo'] == "Comida" else "🌲" if act['tipo'] == "Naturaleza" else "📸"
                    st.success(f"{icono} **Actividad**: {act['nombre']}")
                
                checkouts_hoy = df_hoteles[df_hoteles['fecha_out'] == dia]
                for _, hotel in checkouts_hoy.iterrows():
                    st.error(f"👋 **Check-out**: {hotel['nombre']} (Antes de las {str(hotel['fecha_hora_checkout'])[11:16]})")
                
                st.markdown("---")
    else:
        st.info("Agrega fechas a tus registros para generar el itinerario.")

# --- PESTAÑA NUEVA: LUGARES ---
elif menu == "📍 Lugares":
    st.header("📍 Gestor de Lugares y Ciudades")
    st.write("Administra las ciudades de tu viaje para usarlas en tus alojamientos y actividades.")
    
    with st.form("form_nuevo_lugar", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1: n_lugar = st.text_input("Nombre de la Ciudad/Lugar")
        with col2: n_pais = st.text_input("País (Opcional)")
        if st.form_submit_button("Guardar Lugar") and n_lugar:
            ejecutar_query("INSERT INTO Lugares (nombre, pais) VALUES (?, ?)", (n_lugar, n_pais))
            st.success("Lugar agregado.")
            st.rerun()

    df_l = cargar_datos('SELECT id_lugar, nombre AS "Ciudad", pais AS "País" FROM Lugares ORDER BY nombre')
    if not df_l.empty:
        st.dataframe(df_l.drop(columns=['id_lugar']), use_container_width=True, hide_index=True)
        st.markdown("---")
        opc_edit_l = dict(zip(df_l['Ciudad'], df_l['id_lugar']))
        l_sel = st.selectbox("Selecciona un lugar a gestionar:", list(opc_edit_l.keys()))
        id_l_sel = opc_edit_l[l_sel]
        datos_l = df_l[df_l['id_lugar'] == id_l_sel].iloc[0]
        
        col_ed, col_del = st.columns([3, 1])
        with col_ed:
            with st.popover("✏️ Editar Lugar"):
                with st.form("form_edit_lugar"):
                    nn_lugar = st.text_input("Nombre", value=datos_l['Ciudad'])
                    nn_pais = st.text_input("País", value=datos_l['País'] if pd.notna(datos_l['País']) else "")
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query("UPDATE Lugares SET nombre=?, pais=? WHERE id_lugar=?", (nn_lugar, nn_pais, id_l_sel))
                        st.rerun()
        with col_del:
            if st.button("🗑️ Eliminar Lugar", type="primary", help="Cuidado: Podría afectar hoteles vinculados."):
                ejecutar_query("DELETE FROM Lugares WHERE id_lugar=?", (id_l_sel,))
                st.rerun()

# --- PESTAÑA 1: ALOJAMIENTOS (Actualizada con URL de Documento) ---
elif menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    
    with st.expander("➕ Agregar Nuevo Alojamiento"):
        with st.form("form_nuevo_hotel", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                nombre_hotel = st.text_input("Nombre del Hotel")
                lugar_sel = st.selectbox("Ciudad", list(opciones_lugares.keys()))
                reserva_ref = st.text_input("Reserva (Opcional)")
                    # Agrega estos dos campos dentro de tus columnas del formulario de Alojamientos:
                costo_hotel = st.number_input("Costo Total", min_value=0.0, step=50.0)
                divisa_hotel = st.text_input("Divisa (Ej: MXN, USD)", value="MXN")
            with col2:
                st.markdown("**Check-In**")
                f_in = st.date_input("Fecha Entrada")
                h_in = st.time_input("Hora Entrada", value=time(15, 0))
                url_hotel = st.text_input("🔗 Enlace de ubicación (Maps)")
            with col3:
                st.markdown("**Check-Out**")
                f_out = st.date_input("Fecha Salida")
                h_out = st.time_input("Hora Salida", value=time(11, 0))
                url_doc = st.text_input("📄 Enlace al Documento/Reserva (Drive, PDF, etc)")
            
            if st.form_submit_button("Guardar Hotel") and nombre_hotel:
                checkin_str = f"{f_in} {h_in.strftime('%H:%M')}"
                checkout_str = f"{f_out} {h_out.strftime('%H:%M')}"
                ejecutar_query(
                    "INSERT INTO Alojamientos (id_lugar, nombre, fecha_hora_checkin, fecha_hora_checkout, reservacion_ref, url_ubicacion, url_documento) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (opciones_lugares[lugar_sel], nombre_hotel, checkin_str, checkout_str, reserva_ref, url_hotel, url_doc)
                )
                nuevo_id = cargar_datos("SELECT MAX(id_alojamiento) AS id FROM Alojamientos").iloc[0]['id']
                sincronizar_gasto("Alojamiento", int(nuevo_id), "Alojamiento", f"Alojamiento: {nombre_hotel}", costo_hotel, divisa_hotel)
                st.success("Alojamiento guardado y presupuesto sincronizado.")
                st.rerun()
    df_hoteles = cargar_datos('SELECT a.id_alojamiento, a.nombre AS "Hotel", l.nombre AS "Ciudad", a.fecha_hora_checkin AS "Check-In", a.fecha_hora_checkout AS "Check-Out", a.url_ubicacion AS "Mapa", a.url_documento AS "Documento" FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar')
    if not df_hoteles.empty:
        st.dataframe(
            df_hoteles.drop(columns=['id_alojamiento']), 
            use_container_width=True, hide_index=True,
            column_config={"Mapa": st.column_config.LinkColumn("Mapa"), "Documento": st.column_config.LinkColumn("Documento")}
        )
        st.markdown("---")
        df_hoteles['Etiqueta_Unica'] = df_hoteles['Hotel'] + " - " + df_hoteles['Check-In'].astype(str).str[:10]
        opc_edit_hotel = dict(zip(df_hoteles['Etiqueta_Unica'], df_hoteles['id_alojamiento']))
        hotel_sel = st.selectbox("Selecciona un hotel a gestionar:", list(opc_edit_hotel.keys()))
        id_h_sel = opc_edit_hotel[hotel_sel]
        datos_h = df_hoteles[df_hoteles['id_alojamiento'] == id_h_sel].iloc[0]
        
        col_edit_h, col_del_h = st.columns([3, 1])
        with col_edit_h:
            with st.popover("✏️ Editar Hotel"):
                with st.form("form_editar_hotel"):  
                    # Consultar si ya tiene un gasto vinculado
                    gasto_h = cargar_datos("SELECT monto, divisa FROM Presupuesto WHERE origen_tipo='Alojamiento' AND origen_id=?", (id_h_sel,))
                    val_costo_h = float(gasto_h.iloc[0]['monto']) if not gasto_h.empty else 0.0
                    val_div_h = gasto_h.iloc[0]['divisa'] if not gasto_h.empty else "MXN"

                    d_in, t_in = parse_datetime(datos_h['Check-In'])
                    d_out, t_out = parse_datetime(datos_h['Check-Out'])
                    n_nom_h = st.text_input("Nombre", value=datos_h['Hotel'])
                    col_f1, col_f2 = st.columns(2)
                    with col_f1:
                        nf_in = st.date_input("Nueva Fecha In", value=d_in)
                        nt_in = st.time_input("Nueva Hora In", value=t_in)
                        url_actual = df_hoteles.loc[df_hoteles['id_alojamiento'] == id_h_sel, 'Mapa'].values[0]
                        n_url_h = st.text_input("🔗 Enlace de ubicación (Maps)", value=url_actual if pd.notna(url_actual) else "")
                        n_costo_h = st.number_input("Costo Total", min_value=0.0, value=val_costo_h, step=50.0)
                    with col_f2:
                        nf_out = st.date_input("Nueva Fecha Out", value=d_out)
                        nt_out = st.time_input("Nueva Hora Out", value=t_out)
                        doc_actual = df_hoteles.loc[df_hoteles['id_alojamiento'] == id_h_sel, 'Documento'].values[0]
                        n_doc_h = st.text_input("📄 Enlace a Reserva", value=doc_actual if pd.notna(doc_actual) else "")
                        n_div_h = st.text_input("Divisa", value=val_div_h)
                    
                    if st.form_submit_button("Actualizar"):
                        new_checkin = f"{nf_in} {nt_in.strftime('%H:%M')}"
                        new_checkout = f"{nf_out} {nt_out.strftime('%H:%M')}"
                        ejecutar_query(
                            "UPDATE Alojamientos SET nombre=?, fecha_hora_checkin=?, fecha_hora_checkout=?, url_ubicacion=?, url_documento=? WHERE id_alojamiento=?",
                            (n_nom_h, new_checkin, new_checkout, n_url_h, n_doc_h, id_h_sel)
                        )
                        sincronizar_gasto("Alojamiento", int(id_h_sel), "Alojamiento", f"Alojamiento: {n_nom_h}", n_costo_h, n_div_h)
                        st.rerun()
        with col_del_h:
            if st.button("🗑️ Eliminar Hotel", type="primary"):
                ejecutar_query("DELETE FROM Alojamientos WHERE id_alojamiento=?", (id_h_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Alojamiento' AND origen_id=?", (id_h_sel,))
                st.rerun()

# --- PESTAÑA 2: PUNTOS DE TRÁNSITO ---
elif menu == "🚉 Puntos de Tránsito":
    st.header("Gestor de Estaciones y Aeropuertos")
    
    opciones_ciudades = list(opciones_lugares.keys())
    if not opciones_ciudades:
        opciones_ciudades = [""]

    with st.expander("➕ Agregar Nuevo Punto de Tránsito"):
        with st.form("form_nuevo_punto", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                n_punto = st.text_input("Nombre (Ej: Incheon T1, Estación Central)")
                t_punto = st.selectbox("Tipo", ["Aeropuerto", "Estación de Tren", "Estación de Autobús", "Puerto", "Otro"])
                url_punto = st.text_input("🔗 Enlace de ubicación (Maps)")
            with c2:
                c_punto = st.selectbox("Ciudad/Ubicación", opciones_ciudades)
                notas_punto = st.text_input("Notas adicionales (Ej: Llegar 3h antes)")
            if st.form_submit_button("Guardar Punto") and n_punto:
                ejecutar_query("INSERT INTO Puntos_Transito (nombre, tipo, ciudad, notas, url_ubicacion) VALUES (?, ?, ?, ?, ?)", (n_punto, t_punto, c_punto, notas_punto, url_punto))
                st.success("Punto guardado.")
                st.rerun()

    df_p = cargar_datos('SELECT id_punto, nombre AS "Nombre", tipo AS "Tipo", ciudad AS "Ciudad", notas AS "Notas", url_ubicacion AS "Enlace Mapa" FROM Puntos_Transito ORDER BY nombre')
    if not df_p.empty:
        st.dataframe(
            df_p.drop(columns=['id_punto']), 
            use_container_width=True, 
            hide_index=True,
            column_config={"Enlace Mapa": st.column_config.LinkColumn("Enlace Mapa")}
        )
        st.markdown("---")
        opc_edit_p = dict(zip(df_p['Nombre'] + " (" + df_p['Tipo'] + ")", df_p['id_punto']))
        p_sel = st.selectbox("Selecciona un punto a gestionar:", list(opc_edit_p.keys()))
        id_p_sel = opc_edit_p[p_sel]
        datos_p = df_p[df_p['id_punto'] == id_p_sel].iloc[0]
        
        col_ed_p, col_del_p = st.columns([3, 1])
        with col_ed_p:
            with st.popover("✏️ Editar Punto"):
                with st.form("form_edit_punto"):
                    nn_punto = st.text_input("Nombre", value=datos_p['Nombre'])
                    
                    tipos_disp = ["Aeropuerto", "Estación de Tren", "Estación de Autobús", "Puerto", "Otro", "Generado Automáticamente"]
                    idx_tipo = tipos_disp.index(datos_p['Tipo']) if datos_p['Tipo'] in tipos_disp else 4
                    nt_punto = st.selectbox("Tipo", tipos_disp, index=idx_tipo)
                    
                    ciudad_actual = datos_p['Ciudad'] if pd.notna(datos_p['Ciudad']) else ""
                    lista_ciudades_edit = opciones_ciudades.copy()
                    if ciudad_actual and ciudad_actual not in lista_ciudades_edit:
                        lista_ciudades_edit.append(ciudad_actual)
                    idx_ciudad = lista_ciudades_edit.index(ciudad_actual) if ciudad_actual in lista_ciudades_edit else 0
                    
                    nc_punto = st.selectbox("Ciudad/Ubicación", lista_ciudades_edit, index=idx_ciudad)
                    nnotas_punto = st.text_input("Notas", value=datos_p['Notas'] if pd.notna(datos_p['Notas']) else "")
                    nurl_punto = st.text_input("🔗 Enlace de ubicación", value=datos_p['Enlace Mapa'] if pd.notna(datos_p['Enlace Mapa']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query("UPDATE Puntos_Transito SET nombre=?, tipo=?, ciudad=?, notas=?, url_ubicacion=? WHERE id_punto=?", (nn_punto, nt_punto, nc_punto, nnotas_punto, nurl_punto, id_p_sel))
                        st.rerun()
        with col_del_p:
            if st.button("🗑️ Eliminar Punto", type="primary"):
                ejecutar_query("DELETE FROM Puntos_Transito WHERE id_punto=?", (id_p_sel,))
                st.rerun()
                
# --- PESTAÑA 3: TRANSPORTES (Actualizada con URL de Documento) ---
elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    
    with st.expander("➕ Agregar Nuevo Transporte"):
        with st.form("form_nuevo_transporte", clear_on_submit=True):
# DENTRO DEL FORMULARIO DE NUEVO TRANSPORTE:
# Cargar lista de zonas horarias
            lista_zonas = pytz.all_timezones
            col1, col2, col3 = st.columns(3)
            with col1:
                tipo_trans = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"])
                res_trans = st.text_input("Reserva (Opcional)")
                url_doc_trans = st.text_input("📄 Enlace al Boleto (Drive, PDF)")
                    # Agrega estos dos campos dentro de tus columnas del formulario de Transportes:
                costo_trans = st.number_input("Costo", min_value=0.0, step=50.0)
                divisa_trans = st.text_input("Divisa (Ej: MXN, USD)", value="MXN")
            with col2:
                st.markdown("**Origen**")
                origen_sel = st.selectbox("Desde", lista_puntos)
                origen_manual = st.text_input("Escribe el origen (si elegiste 'Otra')")
                f_salida = st.date_input("Fecha Salida")
                h_salida = st.time_input("Hora Salida", value=time(8, 0))
                zh_origen = st.selectbox("Huso Horario Origen", lista_zonas, index=lista_zonas.index("UTC"))
            with col3:
                st.markdown("**Destino**")
                destino_sel = st.selectbox("Hacia", lista_puntos)
                destino_manual = st.text_input("Escribe el destino (si elegiste 'Otra')")
                f_llegada = st.date_input("Fecha Llegada")
                h_llegada = st.time_input("Hora Llegada", value=time(12, 0))
                zh_destino = st.selectbox("Huso Horario Destino", lista_zonas, index=lista_zonas.index("UTC"))
            
            if st.form_submit_button("Guardar Transporte"):
                # (Mantienes tu lógica de origen_final y destino_final)
                origen_final = origen_manual if origen_sel == "Otra (Nueva...)" else origen_sel
                destino_final = destino_manual if destino_sel == "Otra (Nueva...)" else destino_sel
                if origen_final and destino_final:
                    salida_str = f"{f_salida} {h_salida.strftime('%H:%M')}"
                    llegada_str = f"{f_llegada} {h_llegada.strftime('%H:%M')}"
                    ejecutar_query(
                        "INSERT INTO Desplazamientos (tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, reservacion_ref, url_documento, zona_horaria_origen, zona_horaria_destino) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (tipo_trans, origen_final, destino_final, salida_str, llegada_str, res_trans, url_doc_trans, zh_origen, zh_destino)
                    )
                    nuevo_id_t = cargar_datos("SELECT MAX(id_desplazamiento) AS id FROM Desplazamientos").iloc[0]['id']
                    cat_p = "Vuelos" if tipo_trans == "Vuelo" else "Transporte Local"
                    sincronizar_gasto("Transporte", int(nuevo_id_t), cat_p, f"{tipo_trans}: {origen_final} ➔ {destino_final}", costo_trans, divisa_trans)
                    st.success("Transporte guardado y presupuesto sincronizado.")
                    st.rerun()

    df_trans = cargar_datos('SELECT id_desplazamiento, tipo_transporte AS "Tipo", origen AS "Origen", destino AS "Destino", fecha_hora_salida AS "Salida", fecha_hora_llegada AS "Llegada", url_documento AS "Documento" FROM Desplazamientos ORDER BY fecha_hora_salida')
    if not df_trans.empty:
        st.dataframe(
            df_trans.drop(columns=['id_desplazamiento']), 
            use_container_width=True, hide_index=True,
            column_config={"Documento": st.column_config.LinkColumn("Documento")}
        )
        st.markdown("---")
        opc_edit_t = dict(zip(df_trans['Tipo'] + ": " + df_trans['Origen'] + " ➔ " + df_trans['Destino'], df_trans['id_desplazamiento']))
        t_sel = st.selectbox("Selecciona un transporte a gestionar:", list(opc_edit_t.keys()))
        id_t_sel = opc_edit_t[t_sel]
        datos_t = df_trans[df_trans['id_desplazamiento'] == id_t_sel].iloc[0]
        
        col_edit_t, col_del_t = st.columns([3, 1])
        with col_edit_t:
            with st.popover("✏️ Editar Transporte"):
                with st.form("form_editar_trans"):
                    gasto_t = cargar_datos("SELECT monto, divisa FROM Presupuesto WHERE origen_tipo='Transporte' AND origen_id=?", (id_t_sel,))
                    val_costo_t = float(gasto_t.iloc[0]['monto']) if not gasto_t.empty else 0.0
                    val_div_t = gasto_t.iloc[0]['divisa'] if not gasto_t.empty else "MXN"
                    # Cargar lista de zonas horarias
                    lista_zonas = pytz.all_timezones
                    d_sal, t_sal = parse_datetime(datos_t['Salida'])
                    d_lle, t_lle = parse_datetime(datos_t['Llegada'])
                    n_tip_t = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"], index=["Vuelo", "Tren", "Tren Nocturno", "Autobús"].index(datos_t['Tipo']))
                    
                    c1, c2 = st.columns(2)
                    with c1:
                        ori_idx = lista_puntos.index(datos_t['Origen']) if datos_t['Origen'] in lista_puntos else len(lista_puntos)-1
                        n_ori_sel = st.selectbox("Origen", lista_puntos, index=ori_idx)
                        n_ori_man = st.text_input("Origen Manual", value=datos_t['Origen'] if n_ori_sel == "Otra (Nueva...)" else "")
                        nf_sal = st.date_input("Fecha Salida", value=d_sal)
                        nt_sal = st.time_input("Hora Salida", value=t_sal)
                        zh_origen = st.selectbox("Huso Horario Origen", lista_zonas, index=lista_zonas.index("UTC"))
                        n_costo_t = st.number_input("Costo", min_value=0.0, value=val_costo_t, step=50.0)
                    with c2:
                        des_idx = lista_puntos.index(datos_t['Destino']) if datos_t['Destino'] in lista_puntos else len(lista_puntos)-1
                        n_des_sel = st.selectbox("Destino", lista_puntos, index=des_idx)
                        n_des_man = st.text_input("Destino Manual", value=datos_t['Destino'] if n_des_sel == "Otra (Nueva...)" else "")
                        nf_lle = st.date_input("Fecha Llegada", value=d_lle)
                        nt_lle = st.time_input("Hora Llegada", value=t_lle)
                        zh_destino = st.selectbox("Huso Horario Destino", lista_zonas, index=lista_zonas.index("UTC"))
                        n_div_t = st.text_input("Divisa", value=val_div_t)
                    
                    doc_trans_actual = df_trans.loc[df_trans['id_desplazamiento'] == id_t_sel, 'Documento'].values[0]
                    n_doc_t = st.text_input("📄 Enlace al Boleto", value=doc_trans_actual if pd.notna(doc_trans_actual) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        final_ori = n_ori_man if n_ori_sel == "Otra (Nueva...)" else n_ori_sel
                        final_des = n_des_man if n_des_sel == "Otra (Nueva...)" else n_des_sel
                        
                        n_sal_str = f"{nf_sal} {nt_sal.strftime('%H:%M')}"
                        n_lle_str = f"{nf_lle} {nt_lle.strftime('%H:%M')}"
                        ejecutar_query(
                            "UPDATE Desplazamientos SET tipo_transporte=?, origen=?, destino=?, fecha_hora_salida=?, fecha_hora_llegada=?, url_documento=?, zona_horaria_origen=?, zona_horaria_destino=? WHERE id_desplazamiento=?",
                            (n_tip_t, final_ori, final_des, n_sal_str, n_lle_str, n_doc_t, zh_origen, zh_destino, id_t_sel)
                        )
                        cat_p = "Vuelos" if n_tip_t == "Vuelo" else "Transporte Local"
                        sincronizar_gasto("Transporte", int(id_t_sel), cat_p, f"{n_tip_t}: {final_ori} ➔ {final_des}", n_costo_t, n_div_t)
                        st.rerun()
        with col_del_t:
            if st.button("🗑️ Eliminar Transporte", type="primary"):
                ejecutar_query("DELETE FROM Desplazamientos WHERE id_desplazamiento=?", (id_t_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Transporte' AND origen_id=?", (id_t_sel,))
                st.rerun()
# --- PESTAÑA 4: ACTIVIDADES ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    
    with st.expander("➕ Agregar Nueva Actividad"):
        with st.form("form_nueva_actividad", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                nombre_act = st.text_input("Nombre de la actividad")
                lugar_seleccionado = st.selectbox("Lugar", list(opciones_lugares.keys()))
                f_act = st.date_input("Fecha Planeada (Aparecerá en el Itinerario)")
            with col2:
                tipo_act = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"])
                req_reserva = st.checkbox("¿Requiere reserva?")
                #costo = st.text_input("Costo estimado (Ej: ¥100, $50)")
            with col3:
                # ¡NUEVOS CAMPOS DE COSTO!
                costo_act = st.number_input("Costo", min_value=0.0, step=10.0)
                divisa_act = st.text_input("Divisa (Ej: MXN, USD)", value="MXN")
            
            notas_act = st.text_area("Notas o Enlaces (Ej: Link de Klook, llevar bloqueador)")
            
            if st.form_submit_button("Guardar Actividad") and nombre_act:
                estado = "Pendiente" if req_reserva else "N/A"
                ejecutar_query(
                    "INSERT INTO Actividades (id_lugar, nombre, tipo, requiere_reserva, estado_reserva, costo_estimado, fecha) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (opciones_lugares[lugar_seleccionado], nombre_act, tipo_act, req_reserva, estado, costo_act, str(f_act))
                )
                nuevo_id_a = cargar_datos("SELECT MAX(id_actividad) AS id FROM Actividades").iloc[0]['id']
                sincronizar_gasto("Actividad", int(nuevo_id_a), "Actividades", f"Actividad: {nombre_act}", costo_act, divisa_act)
                st.success("Actividad guardada y presupuesto sincronizado.")
                st.rerun()

    df_act = cargar_datos('SELECT a.id_actividad, a.nombre AS "Actividad", l.nombre AS "Ciudad", a.fecha AS "Fecha", a.tipo AS "Tipo", a.estado_reserva AS "Reserva", a.costo_estimado AS "Costo Est." FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar')
    if not df_act.empty:
        st.dataframe(df_act.drop(columns=['id_actividad']), use_container_width=True, hide_index=True)
        st.markdown("---")
        opc_edit = dict(zip(df_act['Actividad'] + " (" + df_act['Ciudad'] + ")", df_act['id_actividad']))
        act_sel = st.selectbox("Selecciona una actividad a gestionar:", list(opc_edit.keys()))
        id_sel = opc_edit[act_sel]
        
        col_edit, col_del = st.columns([3, 1])
        with col_edit:
            with st.popover("✏️ Editar Actividad"):
                with st.form("form_editar_actividad"):
                    gasto_a = cargar_datos("SELECT divisa FROM Presupuesto WHERE origen_tipo='Actividad' AND origen_id=?", (id_sel,))
                    val_div_a = gasto_a.iloc[0]['divisa'] if not gasto_a.empty else "MXN"
                    n_div_a = st.text_input("Divisa", value=val_div_a)
                    d_act = df_act[df_act['id_actividad'] == id_sel].iloc[0]
                    n_nom = st.text_input("Nombre", value=d_act['Actividad'])
                    try: val_f = datetime.strptime(d_act['Fecha'], "%Y-%m-%d").date() if pd.notna(d_act['Fecha']) and d_act['Fecha'] else date.today()
                    except: val_f = date.today()
                    n_f = st.date_input("Fecha", value=val_f)
                    n_tip = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"], index=["Atracción", "Compras", "Comida", "Naturaleza"].index(d_act['Tipo']))
                    n_est = st.selectbox("Estado Reserva", ["N/A", "Pendiente", "Confirmada"], index=["N/A", "Pendiente", "Confirmada"].index(d_act['Reserva']))
                    n_cos = st.number_input(
                        "Costo Estimado",
                        min_value=0.0,
                        value=float(d_act['Costo Est.']) if pd.notna(d_act['Costo Est.']) else 0.0,
                        step=10.0
                    )
                    
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query(
                            "UPDATE Actividades SET nombre=?, fecha=?, tipo=?, estado_reserva=?, costo_estimado=? WHERE id_actividad=?",
                            (n_nom, str(n_f), n_tip, n_est, n_cos, id_sel)
                        )
                        sincronizar_gasto("Actividad", int(id_sel), "Actividades", f"Actividad: {n_nom}", n_cos, n_div_a)
                        st.rerun()
                        
        with col_del:
            if st.button("🗑️ Eliminar Actividad", type="primary"):
                ejecutar_query("DELETE FROM Actividades WHERE id_actividad = ?", (id_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Actividad' AND origen_id=?", (id_sel,))
                st.rerun()

# --- PESTAÑA 5: CHECKLIST Y DOCUMENTOS ---
elif menu == "📋 Documentos y Checklist":
    st.header("📋 Tareas Previas y Documentos")
    st.write("Controla pasaportes, visas, vacunas o cualquier preparativo antes de volar.")
    
    with st.form("nuevo_item_checklist", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 3, 1])
        with c1: cat_check = st.selectbox("Categoría", ["Documento", "Equipaje", "Salud", "Trámite"])
        with c2: item_check = st.text_input("Descripción (Ej: Renovar pasaporte)")
        with c3: st.markdown("<br>", unsafe_allow_html=True); submit_check = st.form_submit_button("Agregar")
        
        if submit_check and item_check:
            ejecutar_query("INSERT INTO Checklist (categoria, item) VALUES (?, ?)", (cat_check, item_check))
            st.rerun()
            
    df_check = cargar_datos("SELECT id_item, categoria, item, completado FROM Checklist ORDER BY completado ASC, categoria")
    if not df_check.empty:
        for idx, row in df_check.iterrows():
            col_ch, col_txt, col_del = st.columns([0.5, 4, 0.5])
            with col_ch:
                is_done = st.checkbox("", value=bool(row['completado']), key=f"chk_{row['id_item']}")
                if is_done != bool(row['completado']):
                    ejecutar_query("UPDATE Checklist SET completado=? WHERE id_item=?", (int(is_done), row['id_item']))
                    st.rerun()
            with col_txt:
                if is_done: st.markdown(f"~~[{row['categoria']}] {row['item']}~~")
                else: st.markdown(f"**[{row['categoria']}]** {row['item']}")
            with col_del:
                if st.button("❌", key=f"del_{row['id_item']}"):
                    ejecutar_query("DELETE FROM Checklist WHERE id_item=?", (row['id_item'],))
                    st.rerun()

# --- PESTAÑA 6: PRESUPUESTO ---
elif menu == "💰 Presupuesto":
    st.header("📊 Dashboard de Presupuesto")
    
    # 1. Formulario para agregar gastos
    with st.expander("➕ Agregar Nuevo Gasto"):
        with st.form("form_nuevo_gasto", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns(4)
            with c1: cat_gasto = st.selectbox("Categoría", ["Vuelos", "Alojamiento", "Transporte Local", "Comida", "Actividades", "Compras", "Seguro/Visa", "Otros"])
            with c2: concepto_gasto = st.text_input("Concepto (Ej: Cena en Shibuya)")
            with c3: monto_gasto = st.number_input("Monto", min_value=0.0, step=10.0)
            with c4: divisa_gasto = st.text_input("Divisa (Ej: MXN, USD, EUR, JPY)", value="MXN")
            
            if st.form_submit_button("Registrar Gasto") and concepto_gasto and monto_gasto > 0:
                ejecutar_query("INSERT INTO Presupuesto (categoria, concepto, monto, divisa) VALUES (?, ?, ?, ?)", (cat_gasto, concepto_gasto, monto_gasto, divisa_gasto.upper()))
                st.success("Gasto registrado.")
                st.rerun()

    # 2. Cargar datos y mostrar Dashboard
    df_presupuesto = cargar_datos('SELECT id_gasto, categoria AS "Categoría", concepto AS "Concepto", monto AS "Monto", divisa AS "Divisa" FROM Presupuesto')
    
    if not df_presupuesto.empty:
        divisas_unicas = df_presupuesto['Divisa'].unique()
        
        # Crear pestañas si hay más de una divisa
        tabs = st.tabs([f"Moneda: {d}" for d in divisas_unicas])
        
        for idx, divisa in enumerate(divisas_unicas):
            with tabs[idx]:
                df_divisa = df_presupuesto[df_presupuesto['Divisa'] == divisa]
                total_divisa = df_divisa['Monto'].sum()
                
                # Métricas principales
                st.metric(label=f"Gasto Total en {divisa}", value=f"{total_divisa:,.2f} {divisa}")
                
                col_grafica, col_tabla = st.columns([1, 1])
                
                with col_grafica:
                    st.subheader("Gasto por Categoría")
                    gasto_por_cat = df_divisa.groupby('Categoría')['Monto'].sum().reset_index()
                    st.bar_chart(data=gasto_por_cat, x='Categoría', y='Monto', color="#ff4b4b")
                
                with col_tabla:
                    st.subheader("Desglose de Gastos")
                    st.dataframe(df_divisa.drop(columns=['id_gasto']), use_container_width=True, hide_index=True)
        
        # 3. Eliminar Gastos
        st.markdown("---")
        opc_del_gasto = dict(zip(df_presupuesto['Categoría'] + " - " + df_presupuesto['Concepto'] + " (" + df_presupuesto['Monto'].astype(str) + " " + df_presupuesto['Divisa'] + ")", df_presupuesto['id_gasto']))
        g_sel = st.selectbox("Selecciona un gasto para eliminar:", list(opc_del_gasto.keys()))
        if st.button("🗑️ Eliminar Gasto", type="primary"):
            ejecutar_query("DELETE FROM Presupuesto WHERE id_gasto=?", (opc_del_gasto[g_sel],))
            st.rerun()
    else:
        st.info("Aún no has registrado ningún gasto.")