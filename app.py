import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta, date, time

st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")

# --- FUNCIONES DE BASE DE DATOS Y AYUDANTES ---
def cargar_datos(query, parametros=()):
    conn = sqlite3.connect("viaje.db")
    df = pd.read_sql_query(query, conn, params=parametros)
    conn.close()
    return df

def ejecutar_query(query, parametros=()):
    conn = sqlite3.connect("viaje.db")
    cursor = conn.cursor()
    cursor.execute(query, parametros)
    conn.commit()
    conn.close()

def parse_datetime(dt_str):
    """Convierte un string de fecha/hora de la BD en objetos date y time separados para la UI"""
    if pd.isna(dt_str) or not dt_str or str(dt_str).strip() == "":
        return date.today(), time(12, 0)
    try:
        dt = pd.to_datetime(str(dt_str))
        return dt.date(), dt.time()
    except:
        return date.today(), time(12, 0)

st.title("✈️ Mi Organizador de Viaje")
st.markdown("---")

menu = st.sidebar.radio("Ir a:", ["🗺️ Itinerario Maestro", "🏨 Alojamientos", "🚆 Transportes", "📸 Actividades"])

# Cargar catálogos comunes
try:
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares")
    opciones_lugares = dict(zip(df_lugares['nombre'], df_lugares['id_lugar']))
    
    # Cargar todos los puntos de tránsito para el autocompletado
    df_puntos = cargar_datos("SELECT DISTINCT nombre FROM Puntos_Transito UNION SELECT DISTINCT origen FROM Desplazamientos UNION SELECT DISTINCT destino FROM Desplazamientos")
    lista_puntos = [p for p in df_puntos['nombre'].tolist() if p] + ["Otra (Nueva...)"]
except:
    opciones_lugares = {}
    lista_puntos = ["Otra (Nueva...)"]

# --- PESTAÑA 0: ITINERARIO MAESTRO ---
if menu == "🗺️ Itinerario Maestro":
    st.header("🗺️ Itinerario Maestro")
    
    df_trans = cargar_datos("SELECT tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada FROM Desplazamientos")
    df_hoteles = cargar_datos("SELECT nombre, fecha_hora_checkin, fecha_hora_checkout FROM Alojamientos")
    
    df_trans['fecha_salida'] = df_trans['fecha_hora_salida'].astype(str).str[:10]
    df_hoteles['fecha_in'] = df_hoteles['fecha_hora_checkin'].astype(str).str[:10]
    df_hoteles['fecha_out'] = df_hoteles['fecha_hora_checkout'].astype(str).str[:10]
    
    todas_las_fechas_crudas = df_trans['fecha_salida'].tolist() + df_hoteles['fecha_in'].tolist() + df_hoteles['fecha_out'].tolist()
    fechas_limpias = [f for f in todas_las_fechas_crudas if isinstance(f, str) and len(f) == 10 and f.startswith("20")]
    
    if fechas_limpias:
        min_date = datetime.strptime(min(fechas_limpias), "%Y-%m-%d")
        max_date = datetime.strptime(max(fechas_limpias), "%Y-%m-%d")
        calendario_viaje = [(min_date + timedelta(days=i)).strftime("%Y-%m-%d") for i in range((max_date - min_date).days + 1)]
        
        for dia in calendario_viaje:
            with st.container():
                st.subheader(f"📅 {dia}")
                
                viajes_hoy = df_trans[df_trans['fecha_salida'] == dia]
                for _, viaje in viajes_hoy.iterrows():
                    st.warning(f"🚆 **{viaje['tipo_transporte']}**: {viaje['origen']} ➔ {viaje['destino']} (Salida: {str(viaje['fecha_hora_salida'])[11:16]})")
                
                checkins_hoy = df_hoteles[df_hoteles['fecha_in'] == dia]
                for _, hotel in checkins_hoy.iterrows():
                    st.info(f"🏨 **Check-in**: {hotel['nombre']} (A partir de las {str(hotel['fecha_hora_checkin'])[11:16]})")
                
                estancias = df_hoteles[(df_hoteles['fecha_in'] < dia) & (df_hoteles['fecha_out'] > dia)]
                for _, hotel in estancias.iterrows():
                    st.success(f"🛏️ **Hospedaje**: Noche en {hotel['nombre']}")
                
                checkouts_hoy = df_hoteles[df_hoteles['fecha_out'] == dia]
                for _, hotel in checkouts_hoy.iterrows():
                    st.error(f"👋 **Check-out**: {hotel['nombre']} (Antes de las {str(hotel['fecha_hora_checkout'])[11:16]})")
                
                st.markdown("---")
    else:
        st.info("Agrega fechas en tus alojamientos y transportes para generar el itinerario.")

# --- PESTAÑA 1: ALOJAMIENTOS ---
elif menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    
    with st.expander("➕ Agregar Nuevo Alojamiento"):
        with st.form("form_nuevo_hotel", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                nombre_hotel = st.text_input("Nombre del Hotel")
                lugar_sel = st.selectbox("Ciudad", list(opciones_lugares.keys()))
                reserva_ref = st.text_input("Reserva (Opcional)")
            with col2:
                st.markdown("**Check-In**")
                f_in = st.date_input("Fecha Entrada")
                h_in = st.time_input("Hora Entrada", value=time(15, 0))
            with col3:
                st.markdown("**Check-Out**")
                f_out = st.date_input("Fecha Salida")
                h_out = st.time_input("Hora Salida", value=time(11, 0))
            
            if st.form_submit_button("Guardar Hotel") and nombre_hotel:
                checkin_str = f"{f_in} {h_in.strftime('%H:%M')}"
                checkout_str = f"{f_out} {h_out.strftime('%H:%M')}"
                ejecutar_query("INSERT INTO Alojamientos (id_lugar, nombre, fecha_hora_checkin, fecha_hora_checkout, reservacion_ref) VALUES (?, ?, ?, ?, ?)", (opciones_lugares[lugar_sel], nombre_hotel, checkin_str, checkout_str, reserva_ref))
                st.success("Hotel guardado.")
                st.rerun()

    query_hoteles = "SELECT a.id_alojamiento, a.nombre AS Hotel, l.nombre AS Ciudad, a.fecha_hora_checkin AS 'Check-In', a.fecha_hora_checkout AS 'Check-Out', a.reservacion_ref AS 'Reserva' FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar"
    df_hoteles = cargar_datos(query_hoteles)
    
    if not df_hoteles.empty:
        st.dataframe(df_hoteles.drop(columns=['id_alojamiento']), use_container_width=True, hide_index=True)
        st.markdown("---")
        opc_edit_hotel = dict(zip(df_hoteles['Hotel'] + " (" + df_hoteles['Ciudad'] + ")", df_hoteles['id_alojamiento']))
        hotel_sel = st.selectbox("Selecciona un hotel a gestionar:", list(opc_edit_hotel.keys()))
        id_h_sel = opc_edit_hotel[hotel_sel]
        datos_h = df_hoteles[df_hoteles['id_alojamiento'] == id_h_sel].iloc[0]
        
        col_edit_h, col_del_h = st.columns([3, 1])
        with col_edit_h:
            with st.popover("✏️ Editar Hotel"):
                with st.form("form_editar_hotel"):
                    d_in, t_in = parse_datetime(datos_h['Check-In'])
                    d_out, t_out = parse_datetime(datos_h['Check-Out'])
                    
                    n_nom_h = st.text_input("Nombre", value=datos_h['Hotel'])
                    
                    col_f1, col_f2 = st.columns(2)
                    with col_f1:
                        nf_in = st.date_input("Nueva Fecha In", value=d_in)
                        nt_in = st.time_input("Nueva Hora In", value=t_in)
                    with col_f2:
                        nf_out = st.date_input("Nueva Fecha Out", value=d_out)
                        nt_out = st.time_input("Nueva Hora Out", value=t_out)
                        
                    n_res_h = st.text_input("Reserva", value=datos_h['Reserva'] if pd.notna(datos_h['Reserva']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        new_checkin = f"{nf_in} {nt_in.strftime('%H:%M')}"
                        new_checkout = f"{nf_out} {nt_out.strftime('%H:%M')}"
                        ejecutar_query("UPDATE Alojamientos SET nombre=?, fecha_hora_checkin=?, fecha_hora_checkout=?, reservacion_ref=? WHERE id_alojamiento=?", (n_nom_h, new_checkin, new_checkout, n_res_h, id_h_sel))
                        st.success("Hotel actualizado.")
                        st.rerun()
        with col_del_h:
            if st.button("🗑️ Eliminar Hotel", type="primary"):
                ejecutar_query("DELETE FROM Alojamientos WHERE id_alojamiento=?", (id_h_sel,))
                st.error("Hotel eliminado.")
                st.rerun()

# --- PESTAÑA 2: TRANSPORTES ---
elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    
    with st.expander("➕ Agregar Nuevo Transporte"):
        with st.form("form_nuevo_transporte", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                tipo_trans = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"])
                res_trans = st.text_input("Reserva (Opcional)")
            with col2:
                st.markdown("**Origen**")
                origen_sel = st.selectbox("Desde", lista_puntos, key="orig_sel")
                origen_manual = st.text_input("Escribe el origen (si elegiste 'Otra')")
                f_salida = st.date_input("Fecha Salida")
                h_salida = st.time_input("Hora Salida", value=time(8, 0))
            with col3:
                st.markdown("**Destino**")
                destino_sel = st.selectbox("Hacia", lista_puntos, key="dest_sel")
                destino_manual = st.text_input("Escribe el destino (si elegiste 'Otra')")
                f_llegada = st.date_input("Fecha Llegada")
                h_llegada = st.time_input("Hora Llegada", value=time(12, 0))
            
            if st.form_submit_button("Guardar Transporte"):
                origen_final = origen_manual if origen_sel == "Otra (Nueva...)" else origen_sel
                destino_final = destino_manual if destino_sel == "Otra (Nueva...)" else destino_sel
                
                if origen_final and destino_final:
                    salida_str = f"{f_salida} {h_salida.strftime('%H:%M')}"
                    llegada_str = f"{f_llegada} {h_llegada.strftime('%H:%M')}"
                    ejecutar_query("INSERT INTO Desplazamientos (tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, reservacion_ref) VALUES (?, ?, ?, ?, ?, ?)", (tipo_trans, origen_final, destino_final, salida_str, llegada_str, res_trans))
                    st.success("Transporte guardado.")
                    st.rerun()

    query_trans = "SELECT id_desplazamiento, tipo_transporte AS Tipo, origen AS Origen, destino AS Destino, fecha_hora_salida AS Salida, fecha_hora_llegada AS Llegada, reservacion_ref AS Reserva FROM Desplazamientos ORDER BY fecha_hora_salida"
    df_trans = cargar_datos(query_trans)
    
    if not df_trans.empty:
        st.dataframe(df_trans.drop(columns=['id_desplazamiento']), use_container_width=True, hide_index=True)
        st.markdown("---")
        opc_edit_t = dict(zip(df_trans['Tipo'] + ": " + df_trans['Origen'] + " ➔ " + df_trans['Destino'], df_trans['id_desplazamiento']))
        t_sel = st.selectbox("Selecciona un transporte a gestionar:", list(opc_edit_t.keys()))
        id_t_sel = opc_edit_t[t_sel]
        datos_t = df_trans[df_trans['id_desplazamiento'] == id_t_sel].iloc[0]
        
        col_edit_t, col_del_t = st.columns([3, 1])
        with col_edit_t:
            with st.popover("✏️ Editar Transporte"):
                with st.form("form_editar_trans"):
                    d_sal, t_sal = parse_datetime(datos_t['Salida'])
                    d_lle, t_lle = parse_datetime(datos_t['Llegada'])
                    
                    n_tip_t = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"], index=["Vuelo", "Tren", "Tren Nocturno", "Autobús"].index(datos_t['Tipo']) if datos_t['Tipo'] in ["Vuelo", "Tren", "Tren Nocturno", "Autobús"] else 0)
                    
                    c1, c2 = st.columns(2)
                    with c1:
                        n_ori_t = st.text_input("Origen", value=datos_t['Origen'])
                        nf_sal = st.date_input("Fecha Salida", value=d_sal)
                        nt_sal = st.time_input("Hora Salida", value=t_sal)
                    with c2:
                        n_des_t = st.text_input("Destino", value=datos_t['Destino'])
                        nf_lle = st.date_input("Fecha Llegada", value=d_lle)
                        nt_lle = st.time_input("Hora Llegada", value=t_lle)
                        
                    n_res_t = st.text_input("Reserva", value=datos_t['Reserva'] if pd.notna(datos_t['Reserva']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        n_sal_str = f"{nf_sal} {nt_sal.strftime('%H:%M')}"
                        n_lle_str = f"{nf_lle} {nt_lle.strftime('%H:%M')}"
                        ejecutar_query("UPDATE Desplazamientos SET tipo_transporte=?, origen=?, destino=?, fecha_hora_salida=?, fecha_hora_llegada=?, reservacion_ref=? WHERE id_desplazamiento=?", (n_tip_t, n_ori_t, n_des_t, n_sal_str, n_lle_str, n_res_t, id_t_sel))
                        st.success("Transporte actualizado.")
                        st.rerun()
        with col_del_t:
            if st.button("🗑️ Eliminar Transporte", type="primary"):
                ejecutar_query("DELETE FROM Desplazamientos WHERE id_desplazamiento=?", (id_t_sel,))
                st.error("Transporte eliminado.")
                st.rerun()

# --- PESTAÑA 3: ACTIVIDADES (Sin cambios) ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    # ... [El código de actividades se mantiene exactamente igual] ...
    with st.expander("➕ Agregar Nueva Actividad"):
        with st.form("form_nueva_actividad", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                nombre_act = st.text_input("Nombre de la actividad")
                lugar_seleccionado = st.selectbox("Lugar", list(opciones_lugares.keys()), key="nuevo_lugar")
            with col2:
                tipo_act = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"], key="nuevo_tipo")
                req_reserva = st.checkbox("¿Requiere reserva?", key="nuevo_req")
                costo = st.text_input("Costo estimado (Ej: ¥100, $50)", key="nuevo_costo")
            
            if st.form_submit_button("Guardar Actividad") and nombre_act:
                estado = "Pendiente" if req_reserva else "N/A"
                ejecutar_query("INSERT INTO Actividades (id_lugar, nombre, tipo, requiere_reserva, estado_reserva, costo_estimado) VALUES (?, ?, ?, ?, ?, ?)", (opciones_lugares[lugar_seleccionado], nombre_act, tipo_act, req_reserva, estado, costo))
                st.success("Actividad guardada.")
                st.rerun()

    query_act = "SELECT a.id_actividad, a.nombre AS Actividad, l.nombre AS Ciudad, a.tipo AS Tipo, a.estado_reserva AS Reserva, a.costo_estimado AS 'Costo Est.' FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar"
    df_actividades = cargar_datos(query_act)
    
    if not df_actividades.empty:
        st.dataframe(df_actividades.drop(columns=['id_actividad']), use_container_width=True, hide_index=True)
        st.markdown("---")
        opciones_editar = dict(zip(df_actividades['Actividad'] + " (" + df_actividades['Ciudad'] + ")", df_actividades['id_actividad']))
        actividad_seleccionada = st.selectbox("Selecciona una actividad a gestionar:", list(opciones_editar.keys()))
        id_seleccionado = opciones_editar[actividad_seleccionada]
        
        col_edit, col_del = st.columns([3, 1])
        with col_edit:
            with st.popover("✏️ Editar Actividad"):
                with st.form("form_editar_actividad"):
                    datos_actuales = df_actividades[df_actividades['id_actividad'] == id_seleccionado].iloc[0]
                    nuevo_nombre = st.text_input("Nombre", value=datos_actuales['Actividad'])
                    nuevo_tipo = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"], index=["Atracción", "Compras", "Comida", "Naturaleza"].index(datos_actuales['Tipo']))
                    nuevo_estado = st.selectbox("Estado Reserva", ["N/A", "Pendiente", "Confirmada"], index=["N/A", "Pendiente", "Confirmada"].index(datos_actuales['Reserva']))
                    nuevo_costo = st.text_input("Costo Estimado", value=datos_actuales['Costo Est.'] if pd.notna(datos_actuales['Costo Est.']) else "")
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query("UPDATE Actividades SET nombre = ?, tipo = ?, estado_reserva = ?, costo_estimado = ? WHERE id_actividad = ?", (nuevo_nombre, nuevo_tipo, nuevo_estado, nuevo_costo, id_seleccionado))
                        st.success("Actualizado correctamente.")
                        st.rerun()
        
        with col_del:
            if st.button("🗑️ Eliminar Actividad", type="primary"):
                ejecutar_query("DELETE FROM Actividades WHERE id_actividad = ?", (id_seleccionado,))
                st.error(f"'{actividad_seleccionada}' ha sido eliminada.")
                st.rerun()