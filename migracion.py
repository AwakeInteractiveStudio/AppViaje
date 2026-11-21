import sqlite3
import pandas as pd
import os

# Nombre de los archivos
excel_file = "ItinerarioViaje.xlsx"
db_file = "viaje.db"

# Si ya existe una base de datos anterior, la borramos para empezar limpios en esta prueba
if os.path.exists(db_file):
    os.remove(db_file)

# Conectar a SQLite (esto crea el archivo viaje.db automáticamente)
conn = sqlite3.connect(db_file)
cursor = conn.cursor()

print("1. Creando la estructura de la base de datos...")

# Crear tablas con el nuevo modelo relacional
cursor.executescript("""
CREATE TABLE Lugares (
    id_lugar INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT UNIQUE,
    color_hex TEXT
);

CREATE TABLE Puntos_Transito (
    id_punto INTEGER PRIMARY KEY AUTOINCREMENT,
    id_lugar INTEGER,
    nombre TEXT,
    tipo TEXT,
    ubicacion_url TEXT,
    FOREIGN KEY(id_lugar) REFERENCES Lugares(id_lugar)
);

CREATE TABLE Alojamientos (
    id_alojamiento INTEGER PRIMARY KEY AUTOINCREMENT,
    id_lugar INTEGER,
    nombre TEXT,
    fecha_hora_checkin TEXT,
    fecha_hora_checkout TEXT,
    reservacion_ref TEXT,
    FOREIGN KEY(id_lugar) REFERENCES Lugares(id_lugar)
);

CREATE TABLE Desplazamientos (
    id_desplazamiento INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo_transporte TEXT,
    origen TEXT,
    destino TEXT,
    fecha_hora_salida TEXT,
    fecha_hora_llegada TEXT,
    reservacion_ref TEXT
);

CREATE TABLE Actividades (
    id_actividad INTEGER PRIMARY KEY AUTOINCREMENT,
    id_lugar INTEGER,
    nombre TEXT,
    tipo TEXT,
    requiere_reserva BOOLEAN,
    estado_reserva TEXT,
    costo_estimado TEXT,
    FOREIGN KEY(id_lugar) REFERENCES Lugares(id_lugar)
);
""")

print("2. Extrayendo y transformando datos del Excel...")

# --- 1. Llenar tabla Lugares ---
# Leemos sin encabezados porque en tu Excel la primera fila contiene datos (Ej: Seul, #0a53a8)
df_lugares = pd.read_excel(excel_file, sheet_name="Lugares", header=None)
df_lugares.columns = ["nombre", "color_hex"]
df_lugares.to_sql("Lugares", conn, if_exists="append", index=False)

# Crear un diccionario para mapear nombres de ciudades a sus IDs fácilmente en los siguientes pasos
df_lugares_db = pd.read_sql("SELECT id_lugar, nombre FROM Lugares", conn)
mapa_lugares = dict(zip(df_lugares_db.nombre, df_lugares_db.id_lugar))

# --- 2. Llenar tabla Puntos de Tránsito (Uniendo Estaciones y Aeropuertos) ---
df_estaciones = pd.read_excel(excel_file, sheet_name="Estación")
df_estaciones['tipo'] = 'Estación de Tren/Bus'

df_aeropuertos = pd.read_excel(excel_file, sheet_name="Aeropuerto")
df_aeropuertos['tipo'] = 'Aeropuerto'

# Juntamos ambos dataframes
df_puntos = pd.concat([df_estaciones, df_aeropuertos], ignore_index=True)
# Mapeamos el nombre de la ciudad a su id_lugar
df_puntos['id_lugar'] = df_puntos['Ciudad'].map(mapa_lugares)
# Renombramos columnas para que coincidan con la base de datos
df_puntos = df_puntos.rename(columns={"Nombre": "nombre", "Ubicación": "ubicacion_url"})
df_puntos[['id_lugar', 'nombre', 'tipo', 'ubicacion_url']].to_sql("Puntos_Transito", conn, if_exists="append", index=False)

# --- 3. Llenar tabla Alojamientos ---
df_hoteles = pd.read_excel(excel_file, sheet_name="Hotel")
df_hoteles['id_lugar'] = df_hoteles['Ciudad'].map(mapa_lugares)
df_hoteles = df_hoteles.rename(columns={
    "Nombre": "nombre", 
    "Reservación": "reservacion_ref"
})
# Simplificamos uniendo fecha y hora como string para este prototipo
df_hoteles['fecha_hora_checkin'] = df_hoteles['Fecha Chek-In'].astype(str) + " " + df_hoteles['Hora Check-In'].astype(str)
df_hoteles['fecha_hora_checkout'] = df_hoteles['Fecha Chek-Out'].astype(str) + " " + df_hoteles['Hora Check-Out'].astype(str)

df_hoteles[['id_lugar', 'nombre', 'fecha_hora_checkin', 'fecha_hora_checkout', 'reservacion_ref']].to_sql("Alojamientos", conn, if_exists="append", index=False)

# --- 4. Llenar tabla Desplazamientos (Uniendo Vuelos y Trenes) ---
# Extraer Trenes
df_tren = pd.read_excel(excel_file, sheet_name="Tren")
df_tren['tipo_transporte'] = 'Tren'
df_tren_transformado = pd.DataFrame({
    'tipo_transporte': df_tren['tipo_transporte'],
    'origen': df_tren['Estación de Salida'],
    'destino': df_tren['Estación de Llegada'],
    'fecha_hora_salida': df_tren['Fecha'].astype(str) + " " + df_tren['Hora de Salida'].astype(str),
    'fecha_hora_llegada': df_tren['Hora de Llegada'].astype(str),
    'reservacion_ref': df_tren['Reservación']
})

# Extraer Vuelos
df_vuelo = pd.read_excel(excel_file, sheet_name="Vuelo")
df_vuelo['tipo_transporte'] = 'Vuelo'
df_vuelo_transformado = pd.DataFrame({
    'tipo_transporte': df_vuelo['tipo_transporte'],
    'origen': df_vuelo['Aeropuerto Salida'] + " (T" + df_vuelo['Terminal'].astype(str) + ")",
    'destino': df_vuelo['Aeropuerto Llegada'] + " (T" + df_vuelo['Terminal.1'].astype(str) + ")",
    'fecha_hora_salida': df_vuelo['Fecha Salida'].astype(str) + " " + df_vuelo['Hora de Salida'].astype(str),
    'fecha_hora_llegada': df_vuelo['Fecha Llegada'].astype(str) + " " + df_vuelo['Hora de Llegada'].astype(str),
    'reservacion_ref': df_vuelo['Reservación']
})

# Consolidar
df_desplazamientos = pd.concat([df_tren_transformado, df_vuelo_transformado], ignore_index=True)
df_desplazamientos.to_sql("Desplazamientos", conn, if_exists="append", index=False)

print("3. ¡Migración exitosa!")
print("Se ha creado el archivo 'viaje.db' con toda tu información consolidada.")

# Cerrar conexión
conn.commit()
conn.close()