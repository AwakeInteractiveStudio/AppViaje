import streamlit as st
import pandas as pd
import sqlite3

# Configuración básica
st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")

# Función para consultar la base de datos
def cargar_datos(query):
    conn = sqlite3.connect("viaje.db")
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df

# Función para ejecutar acciones (insertar, actualizar)
def ejecutar_query(query, parametros=()):
    conn = sqlite3.connect("viaje.db")
    cursor = conn.cursor()
    cursor.execute(query, parametros)
    conn.commit()
    conn.close()

st.title("✈️ Mi Organizador de Viaje")
st.markdown("---")

# Menú lateral
st.sidebar.header("Navegación")
menu = st.sidebar.radio(
    "Ir a:",
    ["🏨 Alojamientos", "🚆 Transportes", "📸 Actividades"]
)

# --- PESTAÑA 1: ALOJAMIENTOS ---
if menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    
    query_hoteles = """
        SELECT a.nombre AS Hotel, l.nombre AS Ciudad, 
               a.fecha_hora_checkin AS 'Check-In', 
               a.fecha_hora_checkout AS 'Check-Out', 
               a.reservacion_ref AS 'Reserva'
        FROM Alojamientos a
        LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    df_hoteles = cargar_datos(query_hoteles)
    st.dataframe(df_hoteles, use_container_width=True, hide_index=True)

# --- PESTAÑA 2: TRANSPORTES ---
elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    
    query_transportes = """
        SELECT tipo_transporte AS Tipo, origen AS Origen, destino AS Destino, 
               fecha_hora_salida AS Salida, fecha_hora_llegada AS Llegada, 
               reservacion_ref AS Reserva
        FROM Desplazamientos
        ORDER BY fecha_hora_salida
    """
    df_transportes = cargar_datos(query_transportes)
    st.dataframe(df_transportes, use_container_width=True, hide_index=True)

# --- PESTAÑA 3: ACTIVIDADES ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    
    # Obtener lista de ciudades para el formulario
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares")
    opciones_lugares = dict(zip(df_lugares['nombre'], df_lugares['id_lugar']))
    
    # Formulario para agregar una nueva actividad REAL
    with st.expander("➕ Agregar Nueva Actividad"):
        with st.form("form_actividad", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                nombre_act = st.text_input("Nombre de la actividad")
                lugar_seleccionado = st.selectbox("Lugar", list(opciones_lugares.keys()))
            with col2:
                tipo_act = st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"])
                req_reserva = st.checkbox("¿Requiere reserva?")
                costo = st.text_input("Costo estimado (Ej: ¥100, $50)")
            
            submit = st.form_submit_button("Guardar Actividad")
            
            if submit and nombre_act:
                id_lugar = opciones_lugares[lugar_seleccionado]
                estado = "Pendiente" if req_reserva else "N/A"
                
                query_insert = """
                    INSERT INTO Actividades (id_lugar, nombre, tipo, requiere_reserva, estado_reserva, costo_estimado)
                    VALUES (?, ?, ?, ?, ?, ?)
                """
                ejecutar_query(query_insert, (id_lugar, nombre_act, tipo_act, req_reserva, estado, costo))
                st.success("¡Actividad guardada correctamente!")
                st.rerun() # Recarga la página para mostrar el nuevo dato
    
    # Mostrar tabla de actividades
    st.subheader("Mi Lista de Planes")
    query_act = """
        SELECT a.nombre AS Actividad, l.nombre AS Ciudad, a.tipo AS Tipo, 
               a.estado_reserva AS Reserva, a.costo_estimado AS 'Costo Est.'
        FROM Actividades a
        LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar
    """
    df_actividades = cargar_datos(query_act)
    
    if not df_actividades.empty:
        st.dataframe(df_actividades, use_container_width=True, hide_index=True)
    else:
        st.info("Aún no tienes actividades registradas. ¡Agrega una arriba!")