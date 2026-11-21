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

# --- PESTAÑA 1 y 2 (Alojamientos y Transportes sin cambios por ahora) ---
if menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    query_hoteles = """
        SELECT a.nombre AS Hotel, l.nombre AS Ciudad, a.fecha_hora_checkin AS 'Check-In', 
               a.fecha_hora_checkout AS 'Check-Out', a.reservacion_ref AS 'Reserva'
        FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    st.dataframe(cargar_datos(query_hoteles), use_container_width=True, hide_index=True)

elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    query_transportes = """
        SELECT tipo_transporte AS Tipo, origen AS Origen, destino AS Destino, 
               fecha_hora_salida AS Salida, fecha_hora_llegada AS Llegada, reservacion_ref AS Reserva
        FROM Desplazamientos ORDER BY fecha_hora_salida
    """
    st.dataframe(cargar_datos(query_transportes), use_container_width=True, hide_index=True)

# --- PESTAÑA 3: ACTIVIDADES (Con Gestión Completa) ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares")
    opciones_lugares = dict(zip(df_lugares['nombre'], df_lugares['id_lugar']))
    
    # 1. CREAR NUEVA ACTIVIDAD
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

    # 2. MOSTRAR ACTIVIDADES (Ahora traemos el ID oculto para poder gestionar)
    st.subheader("Mi Lista de Planes")
    query_act = """
        SELECT a.id_actividad, a.nombre AS Actividad, l.nombre AS Ciudad, 
               a.tipo AS Tipo, a.estado_reserva AS Reserva, a.costo_estimado AS 'Costo Est.'
        FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    df_actividades = cargar_datos(query_act)
    
    if not df_actividades.empty:
        # Mostramos la tabla sin la columna ID para que se vea limpia
        st.dataframe(df_actividades.drop(columns=['id_actividad']), use_container_width=True, hide_index=True)
        
        st.markdown("---")
        st.subheader("⚙️ Editar o Eliminar Actividad")
        
        # Diccionario para relacionar el nombre que ve el usuario con el ID real de la base de datos
        opciones_editar = dict(zip(df_actividades['Actividad'] + " (" + df_actividades['Ciudad'] + ")", df_actividades['id_actividad']))
        actividad_seleccionada = st.selectbox("Selecciona una actividad a gestionar:", list(opciones_editar.keys()))
        id_seleccionado = opciones_editar[actividad_seleccionada]
        
        # Obtener los datos actuales de esa actividad para pre-llenar el formulario
        datos_actuales = df_actividades[df_actividades['id_actividad'] == id_seleccionado].iloc[0]
        
        col_edit, col_del = st.columns([3, 1])
        
        # 3. EDITAR ACTIVIDAD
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
        
        # 4. ELIMINAR ACTIVIDAD
        with col_del:
            if st.button("🗑️ Eliminar Actividad", type="primary"):
                ejecutar_query("DELETE FROM Actividades WHERE id_actividad = ?", (id_seleccionado,))
                st.error(f"'{actividad_seleccionada}' ha sido eliminada.")
                st.rerun()
    else:
        st.info("Aún no tienes actividades registradas.")