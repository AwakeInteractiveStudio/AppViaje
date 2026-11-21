import streamlit as st
import pandas as pd
import sqlite3

st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")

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

st.title("✈️ Mi Organizador de Viaje")
st.markdown("---")

menu = st.sidebar.radio("Ir a:", ["🏨 Alojamientos", "🚆 Transportes", "📸 Actividades"])

# Obtener lista de ciudades (se usa en varias pestañas)
try:
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares")
    opciones_lugares = dict(zip(df_lugares['nombre'], df_lugares['id_lugar']))
except:
    opciones_lugares = {}

# --- PESTAÑA 1: ALOJAMIENTOS ---
if menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    
    # 1. AGREGAR HOTEL
    with st.expander("➕ Agregar Nuevo Alojamiento"):
        with st.form("form_nuevo_hotel", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                nombre_hotel = st.text_input("Nombre del Hotel/Alojamiento")
                lugar_sel = st.selectbox("Ciudad", list(opciones_lugares.keys()))
                reserva_ref = st.text_input("Referencia de Reserva (Opcional)")
            with col2:
                checkin = st.text_input("Fecha y Hora Check-In (Ej: 2027-03-05 16:00)")
                checkout = st.text_input("Fecha y Hora Check-Out (Ej: 2027-03-08 11:00)")
            
            if st.form_submit_button("Guardar Hotel") and nombre_hotel:
                ejecutar_query(
                    "INSERT INTO Alojamientos (id_lugar, nombre, fecha_hora_checkin, fecha_hora_checkout, reservacion_ref) VALUES (?, ?, ?, ?, ?)",
                    (opciones_lugares[lugar_sel], nombre_hotel, checkin, checkout, reserva_ref)
                )
                st.success("Hotel guardado.")
                st.rerun()

    # 2. MOSTRAR Y GESTIONAR HOTELES
    query_hoteles = """
        SELECT a.id_alojamiento, a.nombre AS Hotel, l.nombre AS Ciudad, 
               a.fecha_hora_checkin AS 'Check-In', a.fecha_hora_checkout AS 'Check-Out', 
               a.reservacion_ref AS 'Reserva'
        FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    df_hoteles = cargar_datos(query_hoteles)
    
    if not df_hoteles.empty:
        st.dataframe(df_hoteles.drop(columns=['id_alojamiento']), use_container_width=True, hide_index=True)
        
        st.markdown("---")
        st.subheader("⚙️ Editar o Eliminar Alojamiento")
        
        opc_edit_hotel = dict(zip(df_hoteles['Hotel'] + " (" + df_hoteles['Ciudad'] + ")", df_hoteles['id_alojamiento']))
        hotel_sel = st.selectbox("Selecciona un hotel a gestionar:", list(opc_edit_hotel.keys()))
        id_h_sel = opc_edit_hotel[hotel_sel]
        datos_h = df_hoteles[df_hoteles['id_alojamiento'] == id_h_sel].iloc[0]
        
        col_edit_h, col_del_h = st.columns([3, 1])
        with col_edit_h:
            with st.popover("✏️ Editar Hotel"):
                with st.form("form_editar_hotel"):
                    n_nom_h = st.text_input("Nombre", value=datos_h['Hotel'])
                    n_in_h = st.text_input("Check-In", value=datos_h['Check-In'] if pd.notna(datos_h['Check-In']) else "")
                    n_out_h = st.text_input("Check-Out", value=datos_h['Check-Out'] if pd.notna(datos_h['Check-Out']) else "")
                    n_res_h = st.text_input("Reserva", value=datos_h['Reserva'] if pd.notna(datos_h['Reserva']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query(
                            "UPDATE Alojamientos SET nombre=?, fecha_hora_checkin=?, fecha_hora_checkout=?, reservacion_ref=? WHERE id_alojamiento=?",
                            (n_nom_h, n_in_h, n_out_h, n_res_h, id_h_sel)
                        )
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
    
    # 1. AGREGAR TRANSPORTE
    with st.expander("➕ Agregar Nuevo Transporte"):
        with st.form("form_nuevo_transporte", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                tipo_trans = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"])
                origen = st.text_input("Origen (Ej: Incheon T1, HK West Kowloon)")
                destino = st.text_input("Destino (Ej: HKG T1, Zhangjiajie-Xi)")
            with col2:
                salida = st.text_input("Fecha y Hora Salida (Ej: 2027-03-08 09:00)")
                llegada = st.text_input("Fecha y Hora Llegada (Ej: 2027-03-08 12:00)")
                res_trans = st.text_input("Reserva (Opcional)")
            
            if st.form_submit_button("Guardar Transporte") and origen and destino:
                ejecutar_query(
                    "INSERT INTO Desplazamientos (tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, reservacion_ref) VALUES (?, ?, ?, ?, ?, ?)",
                    (tipo_trans, origen, destino, salida, llegada, res_trans)
                )
                st.success("Transporte guardado.")
                st.rerun()

    # 2. MOSTRAR Y GESTIONAR TRANSPORTES
    query_trans = """
        SELECT id_desplazamiento, tipo_transporte AS Tipo, origen AS Origen, destino AS Destino, 
               fecha_hora_salida AS Salida, fecha_hora_llegada AS Llegada, reservacion_ref AS Reserva
        FROM Desplazamientos ORDER BY fecha_hora_salida
    """
    df_trans = cargar_datos(query_trans)
    
    if not df_trans.empty:
        st.dataframe(df_trans.drop(columns=['id_desplazamiento']), use_container_width=True, hide_index=True)
        
        st.markdown("---")
        st.subheader("⚙️ Editar o Eliminar Transporte")
        
        # Etiqueta para el selector: "Vuelo: Origen -> Destino"
        opc_edit_t = dict(zip(df_trans['Tipo'] + ": " + df_trans['Origen'] + " ➔ " + df_trans['Destino'], df_trans['id_desplazamiento']))
        t_sel = st.selectbox("Selecciona un transporte a gestionar:", list(opc_edit_t.keys()))
        id_t_sel = opc_edit_t[t_sel]
        datos_t = df_trans[df_trans['id_desplazamiento'] == id_t_sel].iloc[0]
        
        col_edit_t, col_del_t = st.columns([3, 1])
        with col_edit_t:
            with st.popover("✏️ Editar Transporte"):
                with st.form("form_editar_trans"):
                    n_tip_t = st.selectbox("Tipo", ["Vuelo", "Tren", "Tren Nocturno", "Autobús"], index=["Vuelo", "Tren", "Tren Nocturno", "Autobús"].index(datos_t['Tipo']) if datos_t['Tipo'] in ["Vuelo", "Tren", "Tren Nocturno", "Autobús"] else 0)
                    n_ori_t = st.text_input("Origen", value=datos_t['Origen'])
                    n_des_t = st.text_input("Destino", value=datos_t['Destino'])
                    n_sal_t = st.text_input("Salida", value=datos_t['Salida'] if pd.notna(datos_t['Salida']) else "")
                    n_lle_t = st.text_input("Llegada", value=datos_t['Llegada'] if pd.notna(datos_t['Llegada']) else "")
                    n_res_t = st.text_input("Reserva", value=datos_t['Reserva'] if pd.notna(datos_t['Reserva']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query(
                            "UPDATE Desplazamientos SET tipo_transporte=?, origen=?, destino=?, fecha_hora_salida=?, fecha_hora_llegada=?, reservacion_ref=? WHERE id_desplazamiento=?",
                            (n_tip_t, n_ori_t, n_des_t, n_sal_t, n_lle_t, n_res_t, id_t_sel)
                        )
                        st.success("Transporte actualizado.")
                        st.rerun()
        with col_del_t:
            if st.button("🗑️ Eliminar Transporte", type="primary"):
                ejecutar_query("DELETE FROM Desplazamientos WHERE id_desplazamiento=?", (id_t_sel,))
                st.error("Transporte eliminado.")
                st.rerun()

# --- PESTAÑA 3: ACTIVIDADES (Sin cambios, ya lo teníamos listo) ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    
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
                ejecutar_query(
                    "INSERT INTO Actividades (id_lugar, nombre, tipo, requiere_reserva, estado_reserva, costo_estimado) VALUES (?, ?, ?, ?, ?, ?)", 
                    (opciones_lugares[lugar_seleccionado], nombre_act, tipo_act, req_reserva, estado, costo)
                )
                st.success("Actividad guardada.")
                st.rerun()

    st.subheader("Mi Lista de Planes")
    query_act = """
        SELECT a.id_actividad, a.nombre AS Actividad, l.nombre AS Ciudad, 
               a.tipo AS Tipo, a.estado_reserva AS Reserva, a.costo_estimado AS 'Costo Est.'
        FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    df_actividades = cargar_datos(query_act)
    
    if not df_actividades.empty:
        st.dataframe(df_actividades.drop(columns=['id_actividad']), use_container_width=True, hide_index=True)
        
        st.markdown("---")
        st.subheader("⚙️ Editar o Eliminar Actividad")
        
        opciones_editar = dict(zip(df_actividades['Actividad'] + " (" + df_actividades['Ciudad'] + ")", df_actividades['id_actividad']))
        actividad_seleccionada = st.selectbox("Selecciona una actividad a gestionar:", list(opciones_editar.keys()))
        id_seleccionado = opciones_editar[actividad_seleccionada]
        datos_actuales = df_actividades[df_actividades['id_actividad'] == id_seleccionado].iloc[0]
        
        col_edit, col_del = st.columns([3, 1])
        with col_edit:
            with st.popover("✏️ Editar Actividad"):
                with st.form("form_editar_actividad"):
                    nuevo_nombre = st.text_input("Nombre", value=datos_actuales['Actividad'])
                    nuevo_tipo = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"], index=["Atracción", "Compras", "Comida", "Naturaleza"].index(datos_actuales['Tipo']))
                    nuevo_estado = st.selectbox("Estado Reserva", ["N/A", "Pendiente", "Confirmada"], index=["N/A", "Pendiente", "Confirmada"].index(datos_actuales['Reserva']))
                    nuevo_costo = st.text_input("Costo Estimado", value=datos_actuales['Costo Est.'] if pd.notna(datos_actuales['Costo Est.']) else "")
                    
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query(
                            "UPDATE Actividades SET nombre = ?, tipo = ?, estado_reserva = ?, costo_estimado = ? WHERE id_actividad = ?",
                            (nuevo_nombre, nuevo_tipo, nuevo_estado, nuevo_costo, id_seleccionado)
                        )
                        st.success("Actualizado correctamente.")
                        st.rerun()
        
        with col_del:
            if st.button("🗑️ Eliminar Actividad", type="primary"):
                ejecutar_query("DELETE FROM Actividades WHERE id_actividad = ?", (id_seleccionado,))
                st.error(f"'{actividad_seleccionada}' ha sido eliminada.")
                st.rerun()