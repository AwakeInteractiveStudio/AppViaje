import streamlit as st
import pandas as pd
from datetime import datetime

# Configuración básica de la página
st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")

# Título principal
st.title("✈️ Mi Organizador de Viaje Asiático")
st.markdown("---")

# Menú lateral de navegación
st.sidebar.header("Navegación")
menu = st.sidebar.radio(
    "Ir a:",
    ["📅 Itinerario Diario", "📸 Actividades", "🏨 Alojamientos", "🚆 Transportes"]
)

# --- PESTAÑA 1: ITINERARIO (La vista principal) ---
if menu == "📅 Itinerario Diario":
    st.header("Tu Itinerario")
    
    # Datos de prueba basados en tu Excel
    datos_itinerario = {
        "Día": ["2027-03-05", "2027-03-06", "2027-03-08", "2027-03-11"],
        "Lugar": ["Seúl", "Seúl", "Hong Kong", "Zhangjiajie"],
        "Alojamiento": ["Dongdeamun apartment", "Dongdeamun apartment", "AsiaTravelHouse", "MorningInn Hotel"],
        "Plan del día": ["Llegada y check-in", "Compras en Myeong-dong", "Vuelo ICN -> HKG", "Tren HKG -> Zhangjiajie"]
    }
    df_itinerario = pd.DataFrame(datos_itinerario)
    
    # Mostrar como tabla interactiva
    st.dataframe(df_itinerario, use_container_width=True, hide_index=True)

# --- PESTAÑA 2: ACTIVIDADES ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    
    # Formulario para agregar una nueva actividad (Prototipo visual)
    with st.expander("➕ Agregar Nueva Actividad"):
        col1, col2 = st.columns(2)
        with col1:
            st.text_input("Nombre de la actividad")
            st.selectbox("Lugar", ["Seúl", "Hong Kong", "Zhangjiajie", "Chengdu", "Beijing"])
        with col2:
            st.selectbox("Tipo", ["Atracción", "Compras", "Comida", "Naturaleza"])
            st.checkbox("¿Requiere reserva?")
        st.button("Guardar Actividad")
    
    # Tabla de actividades existentes
    st.subheader("Lista de Deseos / Planes")
    datos_actividades = {
        "Actividad": ["Muralla China", "Compras cosméticos", "Parque Nacional"],
        "Lugar": ["Beijing", "Seúl", "Zhangjiajie"],
        "Reserva": ["Confirmada", "N/A", "Pendiente"],
        "Costo Est.": ["¥160", "₩50000", "¥220"]
    }
    df_actividades = pd.DataFrame(datos_actividades)
    
    # Aplicar color según el estado de la reserva
    def color_reserva(val):
        color = '#28a745' if val == 'Confirmada' else '#ffc107' if val == 'Pendiente' else '#6c757d'
        return f'color: {color}; font-weight: bold;'
        
    st.dataframe(df_actividades.style.applymap(color_reserva, subset=['Reserva']), use_container_width=True)

# --- PESTAÑA 3: ALOJAMIENTOS ---
elif menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")
    
    col1, col2 = st.columns(2)
    with col1:
        st.info("**Dongdeamun apartment (Seúl)**\n\nCheck-in: 05-Mar-2027 16:00\n\nCheck-out: 08-Mar-2027 11:00")
    with col2:
        st.info("**AsiaTravelHouse (Hong Kong)**\n\nCheck-in: 08-Mar-2027\n\nCheck-out: 11-Mar-2027")

# --- PESTAÑA 4: TRANSPORTES ---
elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    st.write("Aquí visualizaremos los vuelos y trenes de forma cronológica.")
    
    # Ejemplo de tarjeta de vuelo
    st.success("✈️ **Vuelo: Seúl -> Hong Kong** | 08-Mar-2027 | 09:00 - 12:00 | Incheon (T2) -> HKG (T1)")
    # Ejemplo de tarjeta de tren
    st.warning("🚆 **Tren: Hong Kong -> Zhangjiajie** | 11-Mar-2027 | 08:07 - 14:49 | HK West Kowloon -> ZhangJiajie-Xi")