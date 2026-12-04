import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, date, time
import pytz
import io
import hmac
import psycopg2
from psycopg2.extensions import register_adapter, AsIs

# Adaptadores globales para evitar errores de psycopg2 con tipos de NumPy/Pandas
register_adapter(np.int64, AsIs)
register_adapter(np.int32, AsIs)
register_adapter(np.float64, AsIs)
register_adapter(np.bool_, AsIs)

st.set_page_config(page_title="Organizador de Viaje", page_icon="✈️", layout="wide")


# --- CONTROL DE ACCESO (CONTRASEÑA) ---
def obtener_password_configurada():
    try:
        return str(st.secrets.get("APP_PASSWORD", "")).strip()
    except Exception:
        return ""


def verificar_acceso():
    password_correcta = obtener_password_configurada()
    if not password_correcta:
        return True

    if st.session_state.get("autenticado", False):
        return True

    st.title("🔐 Acceso al Organizador de Viaje")
    with st.form("login_form"):
        password = st.text_input("Contraseña", type="password")
        submit = st.form_submit_button("Entrar", use_container_width=True)

    if submit:
        if hmac.compare_digest(password, password_correcta):
            st.session_state["autenticado"] = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta.")
    return False


if not verificar_acceso():
    st.stop()


# --- FUNCIONES DE BASE DE DATOS Y CONFIGURACIÓN ---
def obtener_conexion():
    return psycopg2.connect(st.secrets["DATABASE_URL"])


@st.cache_data(ttl=300)
def cargar_datos(query, parametros=None):
    query_pg = query.replace("?", "%s")
    conn = obtener_conexion()
    try:
        df = pd.read_sql_query(query_pg, conn, params=parametros)
    finally:
        conn.close()
    return df


def ejecutar_query(query, parametros=None):
    query_pg = query.replace("?", "%s").replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    conn = obtener_conexion()
    try:
        with conn.cursor() as cur:
            cur.execute(query_pg, parametros)
        conn.commit()
    finally:
        conn.close()
    st.cache_data.clear()
    st.session_state.pop("excel_bytes", None)
    st.session_state.pop("ics_bytes", None)


@st.cache_resource
def inicializar_db():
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
        CREATE TABLE IF NOT EXISTS Documentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT,
            categoria TEXT,
            url_documento TEXT,
            fecha_vencimiento TEXT,
            notas TEXT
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

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Configuracion (
            clave TEXT PRIMARY KEY,
            valor TEXT
        )
    """)

    ejecutar_query("""
        CREATE TABLE IF NOT EXISTS Tipos_Cambio (
            divisa TEXT PRIMARY KEY,
            tasa_a_base REAL
        )
    """)

    # Reparar / agregar columnas en tablas existentes
    for col in ["fecha_hora_checkin", "fecha_hora_checkout", "url_ubicacion"]:
        ejecutar_query(f"ALTER TABLE Alojamientos ADD COLUMN IF NOT EXISTS {col} TEXT")
    ejecutar_query("ALTER TABLE Puntos_Transito ADD COLUMN IF NOT EXISTS url_ubicacion TEXT")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS estado_reserva TEXT")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS costo_estimado REAL")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS requiere_reserva BOOLEAN")
    ejecutar_query("ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS url_documento TEXT")
    ejecutar_query("ALTER TABLE Presupuesto ADD COLUMN IF NOT EXISTS origen_tipo TEXT")
    ejecutar_query("ALTER TABLE Presupuesto ADD COLUMN IF NOT EXISTS origen_id INTEGER")
    ejecutar_query("ALTER TABLE Presupuesto ADD COLUMN IF NOT EXISTS pagado BOOLEAN DEFAULT FALSE")
    for sql in [
            "ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS hora_apertura VARCHAR(5)",
            "ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS hora_cierre VARCHAR(5)",
            "ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS dias_cerrado TEXT",
            "ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS hora_inicio VARCHAR(5)",
            "ALTER TABLE Actividades ADD COLUMN IF NOT EXISTS hora_fin VARCHAR(5)",
        ]:
            ejecutar_query(sql)


inicializar_db()


# --- FUNCIONES AUXILIARES ---
def parse_datetime(dt_str):
    if pd.isna(dt_str) or not dt_str or str(dt_str).strip() == "":
        return date.today(), time(12, 0)
    try:
        dt = pd.to_datetime(str(dt_str))
        return dt.date(), dt.time()
    except Exception:
        return date.today(), time(12, 0)


def parse_optional_date(d_str):
    if pd.isna(d_str) or not d_str or str(d_str).strip() == "":
        return None
    try:
        return datetime.strptime(str(d_str)[:10], "%Y-%m-%d").date()
    except Exception:
        return None

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MESES_ES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def formatear_fecha_es(fecha_obj):
    if not isinstance(fecha_obj, date):
        return str(fecha_obj)
    return f"{DIAS_SEMANA[fecha_obj.weekday()]} {fecha_obj.day} {MESES_ES[fecha_obj.month - 1]} {fecha_obj.year}"


def a_minutos(hhmm):
    """Convierte 'HH:MM' o datetime.time a minutos desde las 00:00."""
    if hhmm is None or pd.isna(hhmm):
        return None
    if isinstance(hhmm, time):
        return hhmm.hour * 60 + hhmm.minute
    txt = str(hhmm).strip()
    if txt in ("", "None", "nan", "NaT"):
        return None
    try:
        partes = txt.split(":")
        return int(partes[0]) * 60 + int(partes[1])
    except Exception:
        return None


def parse_optional_time(t_str, default=time(9, 0)):
    mins = a_minutos(t_str)
    if mins is None:
        return default
    return time(mins // 60, mins % 60)


def formatear_horario_visita(hora_inicio, hora_fin):
    ini = str(hora_inicio).strip() if pd.notna(hora_inicio) and str(hora_inicio).strip() else ""
    fin = str(hora_fin).strip() if pd.notna(hora_fin) and str(hora_fin).strip() else ""
    if ini and fin:
        return f"{ini}–{fin}"
    if ini:
        return ini
    return "Flexible"


def formatear_horario_lugar(hora_apertura, hora_cierre, dias_cerrado=None):
    ap = str(hora_apertura).strip() if pd.notna(hora_apertura) and str(hora_apertura).strip() else ""
    ci = str(hora_cierre).strip() if pd.notna(hora_cierre) and str(hora_cierre).strip() else ""
    cerr = str(dias_cerrado).strip() if pd.notna(dias_cerrado) and str(dias_cerrado).strip() else ""
    partes = []
    if ap and ci:
        partes.append(f"{ap}–{ci}")
    if cerr:
        partes.append(f"Cierra: {cerr}")
    return " · ".join(partes)


def obtener_contexto_ciudad_dia(fecha_dia, df_hoteles, df_trans=None, es_ultimo_dia=False):
    """
    Espera df_hoteles con columnas: d_in (date), d_out (date), ciudad (str)
    y df_trans opcional con columnas: d_salida (date), d_llegada (date).
    """
    estancias = df_hoteles[
        df_hoteles["d_in"].notna()
        & df_hoteles["d_out"].notna()
        & (df_hoteles["d_in"] < fecha_dia)
        & (df_hoteles["d_out"] > fecha_dia)
    ]
    salidas = df_hoteles[df_hoteles["d_out"] == fecha_dia]
    llegadas = df_hoteles[df_hoteles["d_in"] == fecha_dia]

    def ciudades_limpias(df_sub):
        vals = [str(c).strip() for c in df_sub["ciudad"].dropna().unique()]
        return [c for c in vals if c and c != "Sin ciudad"]

    ciudades_salida = ciudades_limpias(salidas)
    ciudades_llegada = ciudades_limpias(llegadas)
    ciudades_estancia = ciudades_limpias(estancias)
    ciudades_base = set(ciudades_salida + ciudades_llegada + ciudades_estancia)

    en_transito = False
    if df_trans is not None and not df_trans.empty:
        nocturnos = df_trans[
            df_trans["d_salida"].notna()
            & df_trans["d_llegada"].notna()
            & (df_trans["d_salida"] <= fecha_dia)
            & (df_trans["d_llegada"] > fecha_dia)
        ]
        en_transito = not nocturnos.empty

    alerta = None

    if not salidas.empty and not llegadas.empty:
        origen = " / ".join(ciudades_salida) or "Sin ciudad"
        destino = " / ".join(ciudades_llegada) or "Sin ciudad"
        if origen == destino:
            etiqueta = f"📍 {origen} (Cambio de alojamiento)"
        else:
            etiqueta = f"📍 {origen} ➔ {destino}"
    elif not estancias.empty:
        etiqueta = f"📍 {' / '.join(ciudades_estancia) or 'Sin ciudad'}"
    elif not llegadas.empty:
        etiqueta = f"📍 {' / '.join(ciudades_llegada) or 'Sin ciudad'} (Llegada)"
    elif not salidas.empty:
        etiqueta = f"📍 {' / '.join(ciudades_salida) or 'Sin ciudad'} (Check-out)"
        if en_transito:
            etiqueta += " · 🌙 Tránsito nocturno"
        elif not es_ultimo_dia:
            alerta = "⚠️ Sin alojamiento registrado para esta noche (tras check-out)"
    else:
        if en_transito:
            etiqueta = "🌙 En tránsito nocturno"
        else:
            etiqueta = "📍 Ciudad sin asignar"
            if not es_ultimo_dia:
                alerta = "⚠️ Sin alojamiento registrado para esta noche"

    return {
        "etiqueta": etiqueta,
        "ciudades_base": ciudades_base,
        "alerta": alerta,
    }


def validar_actividad(actividad, fecha_dia, ciudades_base_dia):
    """Devuelve lista de alertas suaves para la actividad."""
    avisos = []

    # 1. Validación flexible de ciudad (no bloquea day trips, solo informa)
    ciudad_act = str(actividad.get("ciudad") or "").strip()
    if ciudad_act and ciudad_act != "Sin ciudad" and ciudades_base_dia and ciudad_act not in ciudades_base_dia:
        base_txt = " / ".join(sorted(ciudades_base_dia))
        avisos.append(f"🧭 Fuera de ciudad base ({base_txt})")

    # 2. Validación de día cerrado
    dias_cerrado = actividad.get("dias_cerrado")
    if pd.notna(dias_cerrado) and str(dias_cerrado).strip() and isinstance(fecha_dia, date):
        dia_nombre = DIAS_SEMANA[fecha_dia.weekday()]
        cerrados = [d.strip() for d in str(dias_cerrado).split(",") if d.strip()]
        if dia_nombre in cerrados:
            avisos.append(f"🚫 Cerrado los {dia_nombre}")

    # 3. Validación de horario planeado vs. apertura del lugar
    ap = a_minutos(actividad.get("hora_apertura"))
    ci = a_minutos(actividad.get("hora_cierre"))
    ini = a_minutos(actividad.get("hora_inicio"))
    fin = a_minutos(actividad.get("hora_fin"))

    if ap is not None and ci is not None and ini is not None:
        es_nocturno = ci < ap  # Ej. 18:00 a 02:00

        def esta_abierto(m):
            if not es_nocturno:
                return ap <= m <= ci
            return m >= ap or m <= ci

        if not esta_abierto(ini):
            avisos.append(
                f"⏰ Inicio ({actividad['hora_inicio']}) fuera de horario ({actividad['hora_apertura']}–{actividad['hora_cierre']})"
            )
        else:
            if fin is not None and not esta_abierto(fin):
                avisos.append(
                    f"⏰ Termina ({actividad['hora_fin']}) después del cierre ({actividad['hora_cierre']})"
                )
            elif ap != ci:
                minutos_al_cierre = (ci - ini) % 1440
                if 0 <= minutos_al_cierre <= 30:
                    avisos.append(f"⏳ Muy cerca del cierre (cierra a las {actividad['hora_cierre']})")

    if ini is not None and fin is not None:
        es_nocturno_lugar = (ap is not None and ci is not None and ci < ap)
        if not es_nocturno_lugar and fin <= ini:
            avisos.append("⚠️ La hora de salida es anterior o igual a la de entrada")

    return avisos

def sincronizar_gasto(origen_tipo, origen_id, categoria, concepto, monto, divisa, pagado=None):
    divisa_limpia = (divisa or "MXN").strip().upper() or "MXN"
    if monto and monto > 0:
        existe = cargar_datos(
            "SELECT id_gasto, COALESCE(pagado, FALSE) AS pagado FROM Presupuesto WHERE origen_tipo = ? AND origen_id = ?",
            (origen_tipo, int(origen_id))
        )
        if not existe.empty:
            estado_pagado = bool(pagado) if pagado is not None else bool(existe.iloc[0]["pagado"])
            ejecutar_query(
                "UPDATE Presupuesto SET categoria=?, concepto=?, monto=?, divisa=?, pagado=? WHERE origen_tipo=? AND origen_id=?",
                (categoria, concepto, float(monto), divisa_limpia, estado_pagado, origen_tipo, int(origen_id))
            )
        else:
            estado_pagado = bool(pagado) if pagado is not None else False
            ejecutar_query(
                "INSERT INTO Presupuesto (categoria, concepto, monto, divisa, origen_tipo, origen_id, pagado) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (categoria, concepto, float(monto), divisa_limpia, origen_tipo, int(origen_id), estado_pagado)
            )
    else:
        ejecutar_query(
            "DELETE FROM Presupuesto WHERE origen_tipo = ? AND origen_id = ?",
            (origen_tipo, int(origen_id))
        )


def registrar_punto_si_nuevo(nombre_punto):
    nombre_limpio = (nombre_punto or "").strip()
    if not nombre_limpio:
        return
    existe = cargar_datos(
        "SELECT id_punto FROM Puntos_Transito WHERE LOWER(nombre) = LOWER(?)",
        (nombre_limpio,)
    )
    if existe.empty:
        ejecutar_query(
            "INSERT INTO Puntos_Transito (nombre, tipo, ciudad, notas) VALUES (?, ?, ?, ?)",
            (nombre_limpio, "Generado Automáticamente", "", "")
        )


def calcular_duracion_y_cambio_dia(salida_str, llegada_str, zh_origen, zh_destino):
    try:
        dt_sal = pd.to_datetime(str(salida_str))
        dt_lle = pd.to_datetime(str(llegada_str))
        if pd.isna(dt_sal) or pd.isna(dt_lle):
            return "", ""

        diff_dias = (dt_lle.date() - dt_sal.date()).days
        etiqueta_dia = f" (+{diff_dias} día{'s' if diff_dias > 1 else ''})" if diff_dias > 0 else (
            f" ({diff_dias} día{'s' if diff_dias < -1 else ''})" if diff_dias < 0 else ""
        )

        tz_o = pytz.timezone(zh_origen) if pd.notna(zh_origen) and zh_origen in pytz.all_timezones else pytz.UTC
        tz_d = pytz.timezone(zh_destino) if pd.notna(zh_destino) and zh_destino in pytz.all_timezones else pytz.UTC

        sal_loc = tz_o.localize(dt_sal.to_pydatetime())
        lle_loc = tz_d.localize(dt_lle.to_pydatetime())
        segundos = int((lle_loc.astimezone(pytz.UTC) - sal_loc.astimezone(pytz.UTC)).total_seconds())

        if segundos <= 0:
            return "", etiqueta_dia

        horas, rem = divmod(segundos, 3600)
        minutos = rem // 60
        duracion = f"{horas}h {minutos:02d}m" if horas > 0 else f"{minutos}m"
        return duracion, etiqueta_dia
    except Exception:
        return "", ""


def obtener_config_presupuesto():
    df_cfg = cargar_datos("SELECT clave, valor FROM Configuracion")
    cfg = dict(zip(df_cfg["clave"], df_cfg["valor"])) if not df_cfg.empty else {}
    moneda_base = (cfg.get("moneda_base") or "MXN").strip().upper()
    try:
        presupuesto_meta = float(cfg.get("presupuesto_meta") or 0.0)
    except ValueError:
        presupuesto_meta = 0.0

    df_tc = cargar_datos("SELECT divisa, tasa_a_base FROM Tipos_Cambio")
    tasas = dict(zip(df_tc["divisa"].str.upper(), df_tc["tasa_a_base"])) if not df_tc.empty else {}
    tasas[moneda_base] = 1.0
    return moneda_base, presupuesto_meta, tasas


def guardar_config_valor(clave, valor):
    ejecutar_query(
        "INSERT INTO Configuracion (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor",
        (clave, str(valor))
    )


def guardar_tipo_cambio(divisa, tasa):
    ejecutar_query(
        "INSERT INTO Tipos_Cambio (divisa, tasa_a_base) VALUES (?, ?) ON CONFLICT (divisa) DO UPDATE SET tasa_a_base = EXCLUDED.tasa_a_base",
        (divisa.strip().upper(), float(tasa))
    )


def obtener_rango_fechas_viaje():
    df_t = cargar_datos("SELECT fecha_hora_salida, fecha_hora_llegada FROM Desplazamientos")
    df_h = cargar_datos("SELECT fecha_hora_checkin, fecha_hora_checkout FROM Alojamientos")
    df_a = cargar_datos("SELECT fecha FROM Actividades WHERE fecha IS NOT NULL AND fecha != ''")

    fechas = []
    if not df_t.empty:
        fechas += df_t["fecha_hora_salida"].astype(str).str[:10].tolist()
        fechas += df_t["fecha_hora_llegada"].astype(str).str[:10].tolist()
    if not df_h.empty:
        fechas += df_h["fecha_hora_checkin"].astype(str).str[:10].tolist()
        fechas += df_h["fecha_hora_checkout"].astype(str).str[:10].tolist()
    if not df_a.empty:
        fechas += df_a["fecha"].astype(str).str[:10].tolist()

    fechas_validas = []
    for f in fechas:
        if isinstance(f, str) and len(f) == 10 and f.startswith("20"):
            try:
                fechas_validas.append(datetime.strptime(f, "%Y-%m-%d").date())
            except ValueError:
                pass
    if not fechas_validas:
        return None, None
    return min(fechas_validas), max(fechas_validas)


def generar_excel():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        cargar_datos("SELECT * FROM Alojamientos").to_excel(writer, sheet_name="Hoteles", index=False)
        cargar_datos("SELECT * FROM Desplazamientos").to_excel(writer, sheet_name="Transportes", index=False)
        cargar_datos("SELECT * FROM Actividades").to_excel(writer, sheet_name="Actividades", index=False)
        cargar_datos("SELECT * FROM Presupuesto").to_excel(writer, sheet_name="Presupuesto", index=False)
        cargar_datos("SELECT * FROM Documentos").to_excel(writer, sheet_name="Documentos", index=False)
        cargar_datos("SELECT * FROM Checklist").to_excel(writer, sheet_name="Checklist", index=False)
        cargar_datos("SELECT * FROM Lugares").to_excel(writer, sheet_name="Lugares", index=False)
        cargar_datos("SELECT * FROM Puntos_Transito").to_excel(writer, sheet_name="Puntos de Tránsito", index=False)
    return output.getvalue()


def escapar_ics(texto):
    if pd.isna(texto) or not texto:
        return ""
    return str(texto).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def generar_ics():
    lineas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Organizador de Viaje//ES",
        "CALSCALE:GREGORIAN"
    ]
    ahora_utc = datetime.now(pytz.UTC).strftime("%Y%m%dT%H%M%SZ")

    # 1. Transportes (con conversión real a UTC)
    df_t = cargar_datos("SELECT * FROM Desplazamientos")
    for _, row in df_t.iterrows():
        try:
            dt_s = pd.to_datetime(row["fecha_hora_salida"]).to_pydatetime()
            dt_l = pd.to_datetime(row["fecha_hora_llegada"]).to_pydatetime()
            tz_o = pytz.timezone(row["zona_horaria_origen"]) if pd.notna(row["zona_horaria_origen"]) and row["zona_horaria_origen"] in pytz.all_timezones else pytz.UTC
            tz_d = pytz.timezone(row["zona_horaria_destino"]) if pd.notna(row["zona_horaria_destino"]) and row["zona_horaria_destino"] in pytz.all_timezones else pytz.UTC
            s_utc = tz_o.localize(dt_s).astimezone(pytz.UTC).strftime("%Y%m%dT%H%M%SZ")
            l_utc = tz_d.localize(dt_l).astimezone(pytz.UTC).strftime("%Y%m%dT%H%M%SZ")

            desc_partes = []
            if pd.notna(row["reservacion_ref"]) and row["reservacion_ref"]:
                desc_partes.append(f"Reserva: {row['reservacion_ref']}")
            if pd.notna(row["url_documento"]) and row["url_documento"]:
                desc_partes.append(f"Boleto: {row['url_documento']}")

            lineas += [
                "BEGIN:VEVENT",
                f"UID:trans-{row['id_desplazamiento']}@organizadorviaje",
                f"DTSTAMP:{ahora_utc}",
                f"DTSTART:{s_utc}",
                f"DTEND:{l_utc}",
                f"SUMMARY:{escapar_ics(row['tipo_transporte'])}: {escapar_ics(row['origen'])} -> {escapar_ics(row['destino'])}",
                f"DESCRIPTION:{escapar_ics(' | '.join(desc_partes))}",
                "END:VEVENT"
            ]
        except Exception:
            continue

    # 2. Hoteles (Check-in y Check-out en hora local del destino)
    df_h = cargar_datos("SELECT * FROM Alojamientos")
    for _, row in df_h.iterrows():
        desc_partes = []
        if pd.notna(row["reservacion_ref"]) and row["reservacion_ref"]:
            desc_partes.append(f"Reserva: {row['reservacion_ref']}")
        if pd.notna(row["url_ubicacion"]) and row["url_ubicacion"]:
            desc_partes.append(f"Mapa: {row['url_ubicacion']}")
        if pd.notna(row["url_documento"]) and row["url_documento"]:
            desc_partes.append(f"Doc: {row['url_documento']}")
        desc_txt = escapar_ics(" | ".join(desc_partes))

        for tipo_ev, col_fecha, etiqueta in [
            ("in", "fecha_hora_checkin", "Check-in"),
            ("out", "fecha_hora_checkout", "Check-out")
        ]:
            try:
                dt_ev = pd.to_datetime(row[col_fecha]).to_pydatetime()
                dt_end = dt_ev + timedelta(minutes=30)
                lineas += [
                    "BEGIN:VEVENT",
                    f"UID:hotel-{tipo_ev}-{row['id_alojamiento']}@organizadorviaje",
                    f"DTSTAMP:{ahora_utc}",
                    f"DTSTART:{dt_ev.strftime('%Y%m%dT%H%M%S')}",
                    f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%S')}",
                    f"SUMMARY:{etiqueta}: {escapar_ics(row['nombre'])}",
                    f"DESCRIPTION:{desc_txt}",
                    "END:VEVENT"
                ]
            except Exception:
                continue

    # 3. Actividades (con hora planeada si existe; si no, evento de día completo)
    df_a = cargar_datos("SELECT * FROM Actividades WHERE fecha IS NOT NULL AND fecha != ''")
    for _, row in df_a.iterrows():
        try:
            d_act = datetime.strptime(str(row["fecha"])[:10], "%Y-%m-%d").date()
            desc_partes = [f"Tipo: {row['tipo']}"]

            hor_lugar = formatear_horario_lugar(
                row.get("hora_apertura"), row.get("hora_cierre"), row.get("dias_cerrado")
            )
            if hor_lugar:
                desc_partes.append(f"Horario lugar: {hor_lugar}")
            if pd.notna(row.get("estado_reserva")) and row["estado_reserva"] not in ("", "N/A"):
                desc_partes.append(f"Reserva: {row['estado_reserva']}")
            if pd.notna(row.get("url_documento")) and row.get("url_documento"):
                desc_partes.append(f"Documento: {row['url_documento']}")
            if pd.notna(row.get("notas")) and row["notas"]:
                desc_partes.append(f"Notas: {row['notas']}")

            ini_min = a_minutos(row.get("hora_inicio"))
            if ini_min is not None:
                dt_start = datetime.combine(d_act, parse_optional_time(row["hora_inicio"]))
                fin_min = a_minutos(row.get("hora_fin"))
                if fin_min is not None:
                    dt_end = datetime.combine(d_act, parse_optional_time(row["hora_fin"]))
                    if dt_end <= dt_start:
                        dt_end += timedelta(days=1)
                else:
                    dt_end = dt_start + timedelta(hours=1)

                bloque_tiempo = [
                    f"DTSTART:{dt_start.strftime('%Y%m%dT%H%M%S')}",
                    f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%S')}",
                ]
            else:
                d_sig = d_act + timedelta(days=1)
                bloque_tiempo = [
                    f"DTSTART;VALUE=DATE:{d_act.strftime('%Y%m%d')}",
                    f"DTEND;VALUE=DATE:{d_sig.strftime('%Y%m%d')}",
                ]

            lineas += [
                "BEGIN:VEVENT",
                f"UID:act-{row['id_actividad']}@organizadorviaje",
                f"DTSTAMP:{ahora_utc}",
                *bloque_tiempo,
                f"SUMMARY:Actividad: {escapar_ics(row['nombre'])}",
                f"DESCRIPTION:{escapar_ics(' | '.join(desc_partes))}",
                "END:VEVENT"
            ]
        except Exception:
            continue

    lineas.append("END:VCALENDAR")
    return "\r\n".join(lineas).encode("utf-8")


# --- INTERFAZ PRINCIPAL Y BARRA LATERAL ---
st.title("✈️ Mi Organizador de Viaje")
st.markdown("---")

menu = st.sidebar.radio(
    "Ir a:",
    [
        "🗺️ Itinerario Maestro",
        "📍 Lugares",
        "🏨 Alojamientos",
        "🚉 Puntos de Tránsito",
        "🚆 Transportes",
        "📸 Actividades",
        "📋 Documentos y Checklist",
        "💰 Presupuesto"
    ]
)

# Respaldos bajo demanda
st.sidebar.markdown("---")
st.sidebar.subheader("💾 Respaldos y Calendario")

if st.sidebar.button("🔄 Preparar respaldo Excel", use_container_width=True):
    st.session_state["excel_bytes"] = generar_excel()

if "excel_bytes" in st.session_state:
    st.sidebar.download_button(
        label="📥 Descargar Excel (.xlsx)",
        data=st.session_state["excel_bytes"],
        file_name=f"Respaldo_Viaje_{date.today()}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True
    )

if st.sidebar.button("📅 Preparar calendario (.ics)", use_container_width=True):
    st.session_state["ics_bytes"] = generar_ics()

if "ics_bytes" in st.session_state:
    st.sidebar.download_button(
        label="📥 Descargar Calendario (.ics)",
        data=st.session_state["ics_bytes"],
        file_name=f"Itinerario_Viaje_{date.today()}.ics",
        mime="text/calendar",
        use_container_width=True
    )

st.sidebar.markdown("---")
if obtener_password_configurada():
    if st.sidebar.button("🔒 Cerrar sesión", use_container_width=True):
        st.session_state["autenticado"] = False
        st.rerun()
else:
    st.sidebar.caption("🔓 Acceso sin contraseña. Agrega `APP_PASSWORD` en `secrets.toml` para proteger la app.")

# Cargar catálogos comunes
try:
    df_lugares = cargar_datos("SELECT id_lugar, nombre FROM Lugares ORDER BY nombre")
    opciones_lugares = dict(zip(df_lugares["nombre"], df_lugares["id_lugar"]))
    df_puntos = cargar_datos("SELECT nombre FROM Puntos_Transito ORDER BY nombre")
    lista_puntos = [p for p in df_puntos["nombre"].tolist() if pd.notna(p) and str(p).strip()] + ["Otra (Nueva...)"]
except Exception:
    opciones_lugares = {}
    lista_puntos = ["Otra (Nueva...)"]


# --- PESTAÑA 0: ITINERARIO MAESTRO ---
if menu == "🗺️ Itinerario Maestro":
    st.header("🗺️ Itinerario Maestro")

    df_trans = cargar_datos(
        "SELECT id_desplazamiento, tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, "
        "reservacion_ref, url_documento, zona_horaria_origen, zona_horaria_destino "
        "FROM Desplazamientos ORDER BY fecha_hora_salida"
    )
    df_hoteles = cargar_datos(
        "SELECT a.id_alojamiento, a.nombre, COALESCE(l.nombre, 'Sin ciudad') AS ciudad, "
        "a.fecha_hora_checkin, a.fecha_hora_checkout, a.reservacion_ref, a.url_ubicacion, a.url_documento "
        "FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar"
    )
    df_act = cargar_datos(
        "SELECT a.id_actividad, a.nombre, COALESCE(l.nombre, 'Sin ciudad') AS ciudad, "
        "a.tipo, a.fecha, a.estado_reserva, a.notas, a.url_documento, "
        "a.hora_apertura, a.hora_cierre, a.dias_cerrado, a.hora_inicio, a.hora_fin "
        "FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar "
        "WHERE a.fecha IS NOT NULL AND a.fecha != ''"
    )
    df_check = cargar_datos("SELECT completado FROM Checklist")

    df_trans["fecha_salida"] = df_trans["fecha_hora_salida"].astype(str).str[:10]
    df_trans["fecha_llegada"] = df_trans["fecha_hora_llegada"].astype(str).str[:10]
    df_trans["d_salida"] = df_trans["fecha_salida"].apply(parse_optional_date)
    df_trans["d_llegada"] = df_trans["fecha_llegada"].apply(parse_optional_date)

    df_hoteles["fecha_in"] = df_hoteles["fecha_hora_checkin"].astype(str).str[:10]
    df_hoteles["fecha_out"] = df_hoteles["fecha_hora_checkout"].astype(str).str[:10]
    df_hoteles["d_in"] = df_hoteles["fecha_in"].apply(parse_optional_date)
    df_hoteles["d_out"] = df_hoteles["fecha_out"].apply(parse_optional_date)

    todas_las_fechas = (
        df_trans["fecha_salida"].tolist()
        + df_trans["fecha_llegada"].tolist()
        + df_hoteles["fecha_in"].tolist()
        + df_hoteles["fecha_out"].tolist()
        + df_act["fecha"].astype(str).str[:10].tolist()
    )
    fechas_limpias = [f for f in todas_las_fechas if isinstance(f, str) and len(f) == 10 and f.startswith("20")]

    # --- PANEL RESUMEN SUPERIOR ---
    hoy = date.today()
    noches_totales = 0
    for _, h in df_hoteles.iterrows():
        if pd.notna(h["d_in"]) and pd.notna(h["d_out"]):
            noches_totales += max((h["d_out"] - h["d_in"]).days, 0)

    reservas_pend = int((df_act["estado_reserva"] == "Pendiente").sum()) if not df_act.empty else 0
    check_pend = int((df_check["completado"] == 0).sum()) if not df_check.empty else 0
    check_tot = len(df_check)

    if fechas_limpias:
        min_date = datetime.strptime(min(fechas_limpias), "%Y-%m-%d").date()
        max_date = datetime.strptime(max(fechas_limpias), "%Y-%m-%d").date()
        total_dias_viaje = (max_date - min_date).days + 1

        if hoy < min_date:
            estado_viaje_lbl = "Cuenta regresiva"
            estado_viaje_val = f"Faltan {(min_date - hoy).days} días"
        elif min_date <= hoy <= max_date:
            estado_viaje_lbl = "Estado del viaje"
            estado_viaje_val = f"Día {(hoy - min_date).days + 1} de {total_dias_viaje}"
        else:
            estado_viaje_lbl = "Estado del viaje"
            estado_viaje_val = "Finalizado"
    else:
        estado_viaje_lbl = "Cuenta regresiva"
        estado_viaje_val = "Sin fechas"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(estado_viaje_lbl, estado_viaje_val)
    m2.metric("Noches reservadas", f"{noches_totales}")
    m3.metric("Reservas pendientes", f"{reservas_pend}")
    m4.metric("Checklist pendiente", f"{check_pend} / {check_tot}")
    st.markdown("---")

    if fechas_limpias:
        calendario_viaje = [
            (min_date + timedelta(days=i)).strftime("%Y-%m-%d")
            for i in range((max_date - min_date).days + 1)
        ]

        col_f1, col_f2 = st.columns([2, 2])
        with col_f1:
            modo_vista = st.radio(
                "Vista del itinerario:",
                ["Todo el viaje", "Hoy y próximos 3 días", "Elegir un día"],
                horizontal=True
            )

        dias_a_mostrar = calendario_viaje
        if modo_vista == "Hoy y próximos 3 días":
            ventana = {(hoy + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(4)}
            dias_a_mostrar = [d for d in calendario_viaje if d in ventana]
            if not dias_a_mostrar:
                st.info("No hay eventos programados entre hoy y los próximos 3 días. Cambia la vista a 'Todo el viaje' o elige una fecha específica.")
        elif modo_vista == "Elegir un día":
            with col_f2:
                idx_hoy = calendario_viaje.index(hoy.strftime("%Y-%m-%d")) if hoy.strftime("%Y-%m-%d") in calendario_viaje else 0
                dia_sel = st.selectbox("Selecciona el día:", calendario_viaje, index=idx_hoy)
                dias_a_mostrar = [dia_sel]

        for dia in dias_a_mostrar:
            fecha_dia = datetime.strptime(dia, "%Y-%m-%d").date()
            num_dia = (fecha_dia - min_date).days + 1
            es_ultimo_dia = (fecha_dia == max_date)

            ctx = obtener_contexto_ciudad_dia(fecha_dia, df_hoteles, df_trans, es_ultimo_dia=es_ultimo_dia)

            with st.container():
                st.subheader(f"📅 Día {num_dia} — {formatear_fecha_es(fecha_dia)} — {ctx['etiqueta']}")
                if ctx["alerta"]:
                    st.caption(ctx["alerta"])

                # Hospedaje activo durante todo el día (referencia rápida con links)
                estancias = df_hoteles[
                    df_hoteles["d_in"].notna()
                    & df_hoteles["d_out"].notna()
                    & (df_hoteles["d_in"] < fecha_dia)
                    & (df_hoteles["d_out"] > fecha_dia)
                ]
                for _, hotel in estancias.iterrows():
                    link_map = f" [📍 Mapa]({hotel['url_ubicacion']})" if pd.notna(hotel["url_ubicacion"]) and hotel["url_ubicacion"] else ""
                    link_doc = f" [📄 Reserva]({hotel['url_documento']})" if pd.notna(hotel["url_documento"]) and hotel["url_documento"] else ""
                    st.info(f"🛏️ **Hospedaje**: {hotel['nombre']}{link_map}{link_doc}")

                # Actividades del día: separar flexibles (sin hora_inicio) vs. con horario
                acts_hoy = df_act[df_act["fecha"].astype(str).str[:10] == dia]
                acts_flex = []
                acts_con_hora = []
                for _, act in acts_hoy.iterrows():
                    if a_minutos(act["hora_inicio"]) is None:
                        acts_flex.append(act)
                    else:
                        acts_con_hora.append(act)

                if acts_flex:
                    st.markdown("**📌 Actividades flexibles (sin hora fija)**")
                    for act in acts_flex:
                        icono = "🛍️" if act["tipo"] == "Compras" else "🍽️" if act["tipo"] == "Comida" else "🌲" if act["tipo"] == "Naturaleza" else "📸"
                        hor_lugar = formatear_horario_lugar(act["hora_apertura"], act["hora_cierre"], act["dias_cerrado"])
                        hor_txt = f" · 🕒 Abierto {hor_lugar}" if hor_lugar else ""
                        est_txt = " · ⚠️ Reserva pendiente" if act["estado_reserva"] == "Pendiente" else (
                            " · ✅ Reserva confirmada" if act["estado_reserva"] == "Confirmada" else ""
                        )
                        link_doc_act = f" [🎟️ Boleto/Doc]({act['url_documento']})" if pd.notna(act["url_documento"]) and str(act["url_documento"]).strip() else ""
                        avisos = validar_actividad(act.to_dict(), fecha_dia, ctx["ciudades_base"])
                        avisos_txt = (" · " + " · ".join(avisos)) if avisos else ""
                        notas_txt = f"\n\n📝 {act['notas']}" if pd.notna(act["notas"]) and str(act["notas"]).strip() else ""
                        st.success(f"{icono} **{act['nombre']}**{hor_txt}{est_txt}{avisos_txt}{link_doc_act}{notas_txt}")

                # --- LÍNEA DE TIEMPO CRONOLÓGICA ---
                eventos_cron = []

                # 1. Check-outs
                checkouts_hoy = df_hoteles[df_hoteles["fecha_out"] == dia]
                for _, hotel in checkouts_hoy.iterrows():
                    hora_out = str(hotel["fecha_hora_checkout"])[11:16]
                    ini_m = a_minutos(hora_out)
                    ini_m = ini_m if ini_m is not None else 660
                    eventos_cron.append({
                        "inicio_min": ini_m,
                        "fin_min": None,
                        "orden_tipo": 0,
                        "estilo": "error",
                        "nombre_corto": f"Check-out {hotel['nombre']}",
                        "texto": f"👋 **{hora_out} · Check-out**: {hotel['nombre']}"
                    })

                # 2. Transportes (salidas del día)
                viajes_hoy = df_trans[df_trans["fecha_salida"] == dia]
                for _, viaje in viajes_hoy.iterrows():
                    hora_salida = str(viaje["fecha_hora_salida"])[11:16]
                    hora_llegada = str(viaje["fecha_hora_llegada"])[11:16]
                    sal_m = a_minutos(hora_salida)
                    sal_m = sal_m if sal_m is not None else 0
                    lle_m = a_minutos(hora_llegada)
                    if viaje["fecha_llegada"] == dia and lle_m is not None and lle_m > sal_m:
                        fin_m = lle_m
                    elif viaje["fecha_llegada"] != dia:
                        fin_m = 1440
                    else:
                        fin_m = None

                    link_doc = f" [📄 Boleto]({viaje['url_documento']})" if pd.notna(viaje["url_documento"]) and viaje["url_documento"] else ""
                    ref_txt = f" · 🔖 Ref: `{viaje['reservacion_ref']}`" if pd.notna(viaje["reservacion_ref"]) and viaje["reservacion_ref"] else ""
                    zh_o = f" ({viaje['zona_horaria_origen']})" if pd.notna(viaje["zona_horaria_origen"]) and viaje["zona_horaria_origen"] else ""
                    zh_d = f" ({viaje['zona_horaria_destino']})" if pd.notna(viaje["zona_horaria_destino"]) and viaje["zona_horaria_destino"] else ""

                    duracion, cambio_dia = calcular_duracion_y_cambio_dia(
                        viaje["fecha_hora_salida"],
                        viaje["fecha_hora_llegada"],
                        viaje["zona_horaria_origen"],
                        viaje["zona_horaria_destino"]
                    )
                    dur_txt = f" · ⏱️ {duracion}" if duracion else ""
                    eventos_cron.append({
                        "inicio_min": sal_m,
                        "fin_min": fin_m,
                        "orden_tipo": 1,
                        "estilo": "warning",
                        "nombre_corto": f"{viaje['tipo_transporte']} ({viaje['origen']} ➔ {viaje['destino']})",
                        "texto": (
                            f"🚆 **{hora_salida} · {viaje['tipo_transporte']}**: {viaje['origen']} ➔ {viaje['destino']} "
                            f"(Salida: {hora_salida}{zh_o} — Llegada: {hora_llegada}{zh_d}{cambio_dia}){dur_txt}{ref_txt}{link_doc}"
                        )
                    })

                # 2b. Llegadas de transportes nocturnos/multidía que salieron un día anterior
                llegadas_hoy = df_trans[(df_trans["fecha_llegada"] == dia) & (df_trans["fecha_salida"] != dia)]
                for _, viaje in llegadas_hoy.iterrows():
                    hora_llegada = str(viaje["fecha_hora_llegada"])[11:16]
                    lle_m = a_minutos(hora_llegada)
                    lle_m = lle_m if lle_m is not None else 0
                    zh_d = f" ({viaje['zona_horaria_destino']})" if pd.notna(viaje["zona_horaria_destino"]) and viaje["zona_horaria_destino"] else ""
                    eventos_cron.append({
                        "inicio_min": lle_m,
                        "fin_min": None,
                        "orden_tipo": 1,
                        "estilo": "warning",
                        "nombre_corto": f"Llegada {viaje['tipo_transporte']} a {viaje['destino']}",
                        "texto": f"🛬 **{hora_llegada}{zh_d} · Llegada ({viaje['tipo_transporte']})**: desde {viaje['origen']} ➔ {viaje['destino']}"
                    })

                # 3. Actividades con hora_inicio
                for act in acts_con_hora:
                    ini_m = a_minutos(act["hora_inicio"])
                    fin_m = a_minutos(act["hora_fin"])
                    if fin_m is not None and fin_m <= ini_m:
                        fin_m = None  # Evita falsos cruces si cruza medianoche

                    icono = "🛍️" if act["tipo"] == "Compras" else "🍽️" if act["tipo"] == "Comida" else "🌲" if act["tipo"] == "Naturaleza" else "📸"
                    rango_visita = formatear_horario_visita(act["hora_inicio"], act["hora_fin"])
                    hor_lugar = formatear_horario_lugar(act["hora_apertura"], act["hora_cierre"], act["dias_cerrado"])
                    hor_txt = f" · _Abierto {hor_lugar}_" if hor_lugar else ""
                    est_txt = " · ⚠️ Reserva pendiente" if act["estado_reserva"] == "Pendiente" else (
                        " · ✅ Reserva confirmada" if act["estado_reserva"] == "Confirmada" else ""
                    )
                    link_doc_act = f" [🎟️ Boleto/Doc]({act['url_documento']})" if pd.notna(act["url_documento"]) and str(act["url_documento"]).strip() else ""
                    avisos = validar_actividad(act.to_dict(), fecha_dia, ctx["ciudades_base"])
                    avisos_txt = ("\n\n" + " · ".join(avisos)) if avisos else ""
                    notas_txt = f"\n\n📝 {act['notas']}" if pd.notna(act["notas"]) and str(act["notas"]).strip() else ""

                    eventos_cron.append({
                        "inicio_min": ini_m,
                        "fin_min": fin_m,
                        "orden_tipo": 2,
                        "estilo": "success",
                        "nombre_corto": act["nombre"],
                        "texto": f"{icono} **{rango_visita} · {act['nombre']}**{hor_txt}{est_txt}{link_doc_act}{avisos_txt}{notas_txt}"
                    })

                # 4. Check-ins
                checkins_hoy = df_hoteles[df_hoteles["fecha_in"] == dia]
                for _, hotel in checkins_hoy.iterrows():
                    hora_in = str(hotel["fecha_hora_checkin"])[11:16]
                    ini_m = a_minutos(hora_in)
                    ini_m = ini_m if ini_m is not None else 900
                    ref_txt = f" · 🔖 Ref: `{hotel['reservacion_ref']}`" if pd.notna(hotel["reservacion_ref"]) and hotel["reservacion_ref"] else ""
                    link_map = f" [📍 Mapa]({hotel['url_ubicacion']})" if pd.notna(hotel["url_ubicacion"]) and hotel["url_ubicacion"] else ""
                    link_doc = f" [📄 Reserva]({hotel['url_documento']})" if pd.notna(hotel["url_documento"]) and hotel["url_documento"] else ""
                    eventos_cron.append({
                        "inicio_min": ini_m,
                        "fin_min": None,
                        "orden_tipo": 3,
                        "estilo": "info",
                        "nombre_corto": f"Check-in {hotel['nombre']}",
                        "texto": f"🏨 **{hora_in} · Check-in**: {hotel['nombre']} (A partir de las {hora_in}){ref_txt}{link_map}{link_doc}"
                    })

                # Ordenar línea de tiempo y detectar traslapes
                eventos_cron.sort(key=lambda e: (e["inicio_min"], e["orden_tipo"]))
                ultimo_fin_min = -1
                ultimo_nombre = ""

                for ev in eventos_cron:
                    cruce_txt = ""
                    if ultimo_fin_min > ev["inicio_min"]:
                        cruce_txt = f"\n\n⏱️ **Posible cruce con {ultimo_nombre}**"
                    if ev["fin_min"] is not None and ev["fin_min"] > ultimo_fin_min:
                        ultimo_fin_min = ev["fin_min"]
                        ultimo_nombre = ev["nombre_corto"]

                    mensaje_final = ev["texto"] + cruce_txt
                    if ev["estilo"] == "info":
                        st.info(mensaje_final)
                    elif ev["estilo"] == "warning":
                        st.warning(mensaje_final)
                    elif ev["estilo"] == "success":
                        st.success(mensaje_final)
                    else:
                        st.error(mensaje_final)

                st.markdown("---")
    else:
        st.info("Agrega fechas a tus registros para generar el itinerario.")

# --- PESTAÑA 1: LUGARES ---
elif menu == "📍 Lugares":
    st.header("📍 Gestor de Lugares y Ciudades")
    st.write("Administra las ciudades de tu viaje para usarlas en tus alojamientos y actividades.")

    with st.form("form_nuevo_lugar", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            n_lugar = st.text_input("Nombre de la Ciudad/Lugar")
        with col2:
            n_pais = st.text_input("País (Opcional)")
        if st.form_submit_button("Guardar Lugar") and n_lugar.strip():
            ejecutar_query("INSERT INTO Lugares (nombre, pais) VALUES (?, ?)", (n_lugar.strip(), n_pais.strip()))
            st.success("Lugar agregado.")
            st.rerun()

    df_l = cargar_datos('SELECT id_lugar, nombre AS "Ciudad", pais AS "País" FROM Lugares ORDER BY nombre')
    if not df_l.empty:
        st.dataframe(df_l.drop(columns=["id_lugar"]), use_container_width=True, hide_index=True)
        st.markdown("---")
        df_l["Etiqueta"] = "#" + df_l["id_lugar"].astype(str) + " - " + df_l["Ciudad"].fillna("Sin nombre")
        opc_edit_l = dict(zip(df_l["Etiqueta"], df_l["id_lugar"]))
        l_sel = st.selectbox("Selecciona un lugar a gestionar:", list(opc_edit_l.keys()))
        id_l_sel = int(opc_edit_l[l_sel])
        datos_l = df_l[df_l["id_lugar"] == id_l_sel].iloc[0]

        col_ed, col_del = st.columns([3, 1])
        with col_ed:
            with st.popover("✏️ Editar Lugar"):
                with st.form("form_edit_lugar"):
                    nn_lugar = st.text_input("Nombre", value=datos_l["Ciudad"] if pd.notna(datos_l["Ciudad"]) else "")
                    nn_pais = st.text_input("País", value=datos_l["País"] if pd.notna(datos_l["País"]) else "")
                    if st.form_submit_button("Actualizar"):
                        ejecutar_query("UPDATE Lugares SET nombre=?, pais=? WHERE id_lugar=?", (nn_lugar.strip(), nn_pais.strip(), id_l_sel))
                        st.rerun()
        with col_del:
            if st.button("🗑️ Eliminar Lugar", type="primary", help="Los hoteles y actividades asociados quedarán como 'Sin ciudad'."):
                ejecutar_query("DELETE FROM Lugares WHERE id_lugar=?", (id_l_sel,))
                st.rerun()


# --- PESTAÑA 2: ALOJAMIENTOS ---
elif menu == "🏨 Alojamientos":
    st.header("Mis Hoteles")

    if not opciones_lugares:
        st.warning("Primero agrega al menos una ciudad en la pestaña **📍 Lugares** para registrar alojamientos.")
    else:
        with st.expander("➕ Agregar Nuevo Alojamiento"):
            with st.form("form_nuevo_hotel", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                with col1:
                    nombre_hotel = st.text_input("Nombre del Hotel")
                    lugar_sel = st.selectbox("Ciudad", list(opciones_lugares.keys()))
                    reserva_ref = st.text_input("Código de Reserva (Opcional)")
                    costo_hotel = st.number_input("Costo Total", min_value=0.0, step=50.0)
                    divisa_hotel = st.text_input("Divisa (Ej: MXN, USD)", value="MXN")
                    pagado_hotel = st.checkbox("¿Ya pagado?", value=False)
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

                if st.form_submit_button("Guardar Hotel") and nombre_hotel.strip():
                    checkin_str = f"{f_in} {h_in.strftime('%H:%M')}"
                    checkout_str = f"{f_out} {h_out.strftime('%H:%M')}"
                    ejecutar_query(
                        "INSERT INTO Alojamientos (id_lugar, nombre, fecha_hora_checkin, fecha_hora_checkout, reservacion_ref, url_ubicacion, url_documento) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (int(opciones_lugares[lugar_sel]), nombre_hotel.strip(), checkin_str, checkout_str, reserva_ref.strip(), url_hotel.strip(), url_doc.strip())
                    )
                    nuevo_id = cargar_datos("SELECT MAX(id_alojamiento) AS id FROM Alojamientos").iloc[0]["id"]
                    sincronizar_gasto(
                        "Alojamiento", int(nuevo_id), "Alojamiento",
                        f"Alojamiento: {nombre_hotel.strip()}", costo_hotel, divisa_hotel, pagado=pagado_hotel
                    )
                    st.success("Alojamiento guardado y presupuesto sincronizado.")
                    st.rerun()

    df_hoteles = cargar_datos(
        'SELECT a.id_alojamiento, a.nombre AS "Hotel", COALESCE(l.nombre, \'Sin ciudad\') AS "Ciudad", '
        'a.fecha_hora_checkin AS "Check-In", a.fecha_hora_checkout AS "Check-Out", '
        'a.reservacion_ref AS "Reserva", a.url_ubicacion AS "Mapa", a.url_documento AS "Documento" '
        'FROM Alojamientos a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar '
        'ORDER BY a.fecha_hora_checkin'
    )
    if not df_hoteles.empty:
        st.dataframe(
            df_hoteles.drop(columns=["id_alojamiento"]),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Mapa": st.column_config.LinkColumn("Mapa"),
                "Documento": st.column_config.LinkColumn("Documento")
            }
        )
        st.markdown("---")
        df_hoteles["Etiqueta_Unica"] = (
            "#" + df_hoteles["id_alojamiento"].astype(str) + " - "
            + df_hoteles["Hotel"].fillna("Sin nombre") + " ("
            + df_hoteles["Check-In"].fillna("").astype(str).str[:10] + ")"
        )
        opc_edit_hotel = dict(zip(df_hoteles["Etiqueta_Unica"], df_hoteles["id_alojamiento"]))
        hotel_sel = st.selectbox("Selecciona un hotel a gestionar:", list(opc_edit_hotel.keys()))
        id_h_sel = int(opc_edit_hotel[hotel_sel])
        datos_h = df_hoteles[df_hoteles["id_alojamiento"] == id_h_sel].iloc[0]

        col_edit_h, col_del_h = st.columns([3, 1])
        with col_edit_h:
            with st.popover("✏️ Editar Hotel"):
                with st.form("form_editar_hotel"):
                    gasto_h = cargar_datos(
                        "SELECT monto, divisa, COALESCE(pagado, FALSE) AS pagado FROM Presupuesto WHERE origen_tipo='Alojamiento' AND origen_id=?",
                        (id_h_sel,)
                    )
                    val_costo_h = float(gasto_h.iloc[0]["monto"]) if not gasto_h.empty else 0.0
                    val_div_h = gasto_h.iloc[0]["divisa"] if not gasto_h.empty else "MXN"
                    val_pag_h = bool(gasto_h.iloc[0]["pagado"]) if not gasto_h.empty else False

                    d_in, t_in = parse_datetime(datos_h["Check-In"])
                    d_out, t_out = parse_datetime(datos_h["Check-Out"])
                    n_nom_h = st.text_input("Nombre", value=datos_h["Hotel"] if pd.notna(datos_h["Hotel"]) else "")
                    n_res_h = st.text_input("Código de Reserva", value=datos_h["Reserva"] if pd.notna(datos_h["Reserva"]) else "")

                    col_f1, col_f2 = st.columns(2)
                    with col_f1:
                        nf_in = st.date_input("Nueva Fecha In", value=d_in)
                        nt_in = st.time_input("Nueva Hora In", value=t_in)
                        n_url_h = st.text_input("🔗 Enlace de ubicación (Maps)", value=datos_h["Mapa"] if pd.notna(datos_h["Mapa"]) else "")
                        n_costo_h = st.number_input("Costo Total", min_value=0.0, value=val_costo_h, step=50.0)
                    with col_f2:
                        nf_out = st.date_input("Nueva Fecha Out", value=d_out)
                        nt_out = st.time_input("Nueva Hora Out", value=t_out)
                        n_doc_h = st.text_input("📄 Enlace a Reserva", value=datos_h["Documento"] if pd.notna(datos_h["Documento"]) else "")
                        n_div_h = st.text_input("Divisa", value=val_div_h)

                    n_pag_h = st.checkbox("¿Ya pagado?", value=val_pag_h)

                    if st.form_submit_button("Actualizar"):
                        new_checkin = f"{nf_in} {nt_in.strftime('%H:%M')}"
                        new_checkout = f"{nf_out} {nt_out.strftime('%H:%M')}"
                        ejecutar_query(
                            "UPDATE Alojamientos SET nombre=?, fecha_hora_checkin=?, fecha_hora_checkout=?, reservacion_ref=?, url_ubicacion=?, url_documento=? WHERE id_alojamiento=?",
                            (n_nom_h.strip(), new_checkin, new_checkout, n_res_h.strip(), n_url_h.strip(), n_doc_h.strip(), id_h_sel)
                        )
                        sincronizar_gasto(
                            "Alojamiento", id_h_sel, "Alojamiento",
                            f"Alojamiento: {n_nom_h.strip()}", n_costo_h, n_div_h, pagado=n_pag_h
                        )
                        st.rerun()
        with col_del_h:
            if st.button("🗑️ Eliminar Hotel", type="primary"):
                ejecutar_query("DELETE FROM Alojamientos WHERE id_alojamiento=?", (id_h_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Alojamiento' AND origen_id=?", (id_h_sel,))
                st.rerun()


# --- PESTAÑA 3: PUNTOS DE TRÁNSITO ---
elif menu == "🚉 Puntos de Tránsito":
    st.header("Gestor de Estaciones y Aeropuertos")

    opciones_ciudades = list(opciones_lugares.keys()) or [""]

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
            if st.form_submit_button("Guardar Punto") and n_punto.strip():
                ejecutar_query(
                    "INSERT INTO Puntos_Transito (nombre, tipo, ciudad, notas, url_ubicacion) VALUES (?, ?, ?, ?, ?)",
                    (n_punto.strip(), t_punto, c_punto, notas_punto.strip(), url_punto.strip())
                )
                st.success("Punto guardado.")
                st.rerun()

    df_p = cargar_datos(
        'SELECT id_punto, nombre AS "Nombre", tipo AS "Tipo", ciudad AS "Ciudad", notas AS "Notas", url_ubicacion AS "Enlace Mapa" '
        'FROM Puntos_Transito ORDER BY nombre'
    )
    if not df_p.empty:
        st.dataframe(
            df_p.drop(columns=["id_punto"]),
            use_container_width=True,
            hide_index=True,
            column_config={"Enlace Mapa": st.column_config.LinkColumn("Enlace Mapa")}
        )
        st.markdown("---")
        df_p["Etiqueta"] = (
            "#" + df_p["id_punto"].astype(str) + " - "
            + df_p["Nombre"].fillna("Sin nombre") + " ("
            + df_p["Tipo"].fillna("Otro") + ")"
        )
        opc_edit_p = dict(zip(df_p["Etiqueta"], df_p["id_punto"]))
        p_sel = st.selectbox("Selecciona un punto a gestionar:", list(opc_edit_p.keys()))
        id_p_sel = int(opc_edit_p[p_sel])
        datos_p = df_p[df_p["id_punto"] == id_p_sel].iloc[0]

        col_ed_p, col_del_p = st.columns([3, 1])
        with col_ed_p:
            with st.popover("✏️ Editar Punto"):
                with st.form("form_edit_punto"):
                    nn_punto = st.text_input("Nombre", value=datos_p["Nombre"] if pd.notna(datos_p["Nombre"]) else "")

                    tipos_disp = ["Aeropuerto", "Estación de Tren", "Estación de Autobús", "Puerto", "Otro", "Generado Automáticamente"]
                    idx_tipo = tipos_disp.index(datos_p["Tipo"]) if datos_p["Tipo"] in tipos_disp else 4
                    nt_punto = st.selectbox("Tipo", tipos_disp, index=idx_tipo)

                    ciudad_actual = datos_p["Ciudad"] if pd.notna(datos_p["Ciudad"]) else ""
                    lista_ciudades_edit = opciones_ciudades.copy()
                    if ciudad_actual and ciudad_actual not in lista_ciudades_edit:
                        lista_ciudades_edit.append(ciudad_actual)
                    idx_ciudad = lista_ciudades_edit.index(ciudad_actual) if ciudad_actual in lista_ciudades_edit else 0

                    nc_punto = st.selectbox("Ciudad/Ubicación", lista_ciudades_edit, index=idx_ciudad)
                    nnotas_punto = st.text_input("Notas", value=datos_p["Notas"] if pd.notna(datos_p["Notas"]) else "")
                    nurl_punto = st.text_input("🔗 Enlace de ubicación", value=datos_p["Enlace Mapa"] if pd.notna(datos_p["Enlace Mapa"]) else "")

                    if st.form_submit_button("Actualizar"):
                        ejecutar_query(
                            "UPDATE Puntos_Transito SET nombre=?, tipo=?, ciudad=?, notas=?, url_ubicacion=? WHERE id_punto=?",
                            (nn_punto.strip(), nt_punto, nc_punto, nnotas_punto.strip(), nurl_punto.strip(), id_p_sel)
                        )
                        st.rerun()
        with col_del_p:
            if st.button("🗑️ Eliminar Punto", type="primary"):
                ejecutar_query("DELETE FROM Puntos_Transito WHERE id_punto=?", (id_p_sel,))
                st.rerun()


# --- PESTAÑA 4: TRANSPORTES ---
elif menu == "🚆 Transportes":
    st.header("Logística y Desplazamientos")
    lista_zonas = pytz.all_timezones
    tipos_trans_disp = ["Vuelo", "Tren", "Tren Nocturno", "Autobús"]

    with st.expander("➕ Agregar Nuevo Transporte"):
        with st.form("form_nuevo_transporte", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                tipo_trans = st.selectbox("Tipo", tipos_trans_disp)
                res_trans = st.text_input("Código de Reserva (Opcional)")
                url_doc_trans = st.text_input("📄 Enlace al Boleto (Drive, PDF)")
                costo_trans = st.number_input("Costo", min_value=0.0, step=50.0)
                divisa_trans = st.text_input("Divisa (Ej: MXN, USD)", value="MXN")
                pagado_trans = st.checkbox("¿Ya pagado?", value=False)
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
                origen_final = origen_manual.strip() if origen_sel == "Otra (Nueva...)" else origen_sel
                destino_final = destino_manual.strip() if destino_sel == "Otra (Nueva...)" else destino_sel
                if origen_final and destino_final:
                    if origen_sel == "Otra (Nueva...)":
                        registrar_punto_si_nuevo(origen_final)
                    if destino_sel == "Otra (Nueva...)":
                        registrar_punto_si_nuevo(destino_final)

                    salida_str = f"{f_salida} {h_salida.strftime('%H:%M')}"
                    llegada_str = f"{f_llegada} {h_llegada.strftime('%H:%M')}"
                    ejecutar_query(
                        "INSERT INTO Desplazamientos (tipo_transporte, origen, destino, fecha_hora_salida, fecha_hora_llegada, reservacion_ref, url_documento, zona_horaria_origen, zona_horaria_destino) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (tipo_trans, origen_final, destino_final, salida_str, llegada_str, res_trans.strip(), url_doc_trans.strip(), zh_origen, zh_destino)
                    )
                    nuevo_id_t = cargar_datos("SELECT MAX(id_desplazamiento) AS id FROM Desplazamientos").iloc[0]["id"]
                    cat_p = "Vuelos" if tipo_trans == "Vuelo" else "Transporte Local"
                    sincronizar_gasto(
                        "Transporte", int(nuevo_id_t), cat_p,
                        f"{tipo_trans}: {origen_final} ➔ {destino_final}", costo_trans, divisa_trans, pagado=pagado_trans
                    )
                    st.success("Transporte guardado y presupuesto sincronizado.")
                    st.rerun()
                else:
                    st.error("Debes indicar tanto el origen como el destino.")

    df_trans = cargar_datos(
        'SELECT id_desplazamiento, tipo_transporte AS "Tipo", origen AS "Origen", destino AS "Destino", '
        'fecha_hora_salida AS "Salida", fecha_hora_llegada AS "Llegada", reservacion_ref AS "Reserva", '
        'url_documento AS "Documento", zona_horaria_origen, zona_horaria_destino '
        'FROM Desplazamientos ORDER BY fecha_hora_salida'
    )
    if not df_trans.empty:
        df_trans["Duración"] = df_trans.apply(
            lambda r: "".join(calcular_duracion_y_cambio_dia(r["Salida"], r["Llegada"], r["zona_horaria_origen"], r["zona_horaria_destino"])),
            axis=1
        )
        st.dataframe(
            df_trans[["Tipo", "Origen", "Destino", "Salida", "Llegada", "Duración", "Reserva", "Documento"]],
            use_container_width=True,
            hide_index=True,
            column_config={"Documento": st.column_config.LinkColumn("Documento")}
        )
        st.markdown("---")
        df_trans["Etiqueta"] = (
            "#" + df_trans["id_desplazamiento"].astype(str) + " - "
            + df_trans["Tipo"].fillna("") + ": "
            + df_trans["Origen"].fillna("") + " ➔ "
            + df_trans["Destino"].fillna("")
        )
        opc_edit_t = dict(zip(df_trans["Etiqueta"], df_trans["id_desplazamiento"]))
        t_sel = st.selectbox("Selecciona un transporte a gestionar:", list(opc_edit_t.keys()))
        id_t_sel = int(opc_edit_t[t_sel])
        datos_t = df_trans[df_trans["id_desplazamiento"] == id_t_sel].iloc[0]

        col_edit_t, col_del_t = st.columns([3, 1])
        with col_edit_t:
            with st.popover("✏️ Editar Transporte"):
                with st.form("form_editar_trans"):
                    gasto_t = cargar_datos(
                        "SELECT monto, divisa, COALESCE(pagado, FALSE) AS pagado FROM Presupuesto WHERE origen_tipo='Transporte' AND origen_id=?",
                        (id_t_sel,)
                    )
                    val_costo_t = float(gasto_t.iloc[0]["monto"]) if not gasto_t.empty else 0.0
                    val_div_t = gasto_t.iloc[0]["divisa"] if not gasto_t.empty else "MXN"
                    val_pag_t = bool(gasto_t.iloc[0]["pagado"]) if not gasto_t.empty else False

                    d_sal, t_sal = parse_datetime(datos_t["Salida"])
                    d_lle, t_lle = parse_datetime(datos_t["Llegada"])
                    idx_tip_t = tipos_trans_disp.index(datos_t["Tipo"]) if datos_t["Tipo"] in tipos_trans_disp else 0
                    n_tip_t = st.selectbox("Tipo", tipos_trans_disp, index=idx_tip_t)
                    n_res_t = st.text_input("Código de Reserva", value=datos_t["Reserva"] if pd.notna(datos_t["Reserva"]) else "")

                    zh_o_actual = datos_t["zona_horaria_origen"] if pd.notna(datos_t["zona_horaria_origen"]) and datos_t["zona_horaria_origen"] in lista_zonas else "UTC"
                    zh_d_actual = datos_t["zona_horaria_destino"] if pd.notna(datos_t["zona_horaria_destino"]) and datos_t["zona_horaria_destino"] in lista_zonas else "UTC"

                    c1, c2 = st.columns(2)
                    with c1:
                        ori_idx = lista_puntos.index(datos_t["Origen"]) if datos_t["Origen"] in lista_puntos else len(lista_puntos) - 1
                        n_ori_sel = st.selectbox("Origen", lista_puntos, index=ori_idx)
                        n_ori_man = st.text_input("Origen Manual", value=datos_t["Origen"] if n_ori_sel == "Otra (Nueva...)" and pd.notna(datos_t["Origen"]) else "")
                        nf_sal = st.date_input("Fecha Salida", value=d_sal)
                        nt_sal = st.time_input("Hora Salida", value=t_sal)
                        zh_origen_ed = st.selectbox("Huso Horario Origen", lista_zonas, index=lista_zonas.index(zh_o_actual))
                        n_costo_t = st.number_input("Costo", min_value=0.0, value=val_costo_t, step=50.0)
                    with c2:
                        des_idx = lista_puntos.index(datos_t["Destino"]) if datos_t["Destino"] in lista_puntos else len(lista_puntos) - 1
                        n_des_sel = st.selectbox("Destino", lista_puntos, index=des_idx)
                        n_des_man = st.text_input("Destino Manual", value=datos_t["Destino"] if n_des_sel == "Otra (Nueva...)" and pd.notna(datos_t["Destino"]) else "")
                        nf_lle = st.date_input("Fecha Llegada", value=d_lle)
                        nt_lle = st.time_input("Hora Llegada", value=t_lle)
                        zh_destino_ed = st.selectbox("Huso Horario Destino", lista_zonas, index=lista_zonas.index(zh_d_actual))
                        n_div_t = st.text_input("Divisa", value=val_div_t)

                    n_doc_t = st.text_input("📄 Enlace al Boleto", value=datos_t["Documento"] if pd.notna(datos_t["Documento"]) else "")
                    n_pag_t = st.checkbox("¿Ya pagado?", value=val_pag_t)

                    if st.form_submit_button("Actualizar"):
                        final_ori = n_ori_man.strip() if n_ori_sel == "Otra (Nueva...)" else n_ori_sel
                        final_des = n_des_man.strip() if n_des_sel == "Otra (Nueva...)" else n_des_sel
                        if n_ori_sel == "Otra (Nueva...)":
                            registrar_punto_si_nuevo(final_ori)
                        if n_des_sel == "Otra (Nueva...)":
                            registrar_punto_si_nuevo(final_des)

                        n_sal_str = f"{nf_sal} {nt_sal.strftime('%H:%M')}"
                        n_lle_str = f"{nf_lle} {nt_lle.strftime('%H:%M')}"
                        ejecutar_query(
                            "UPDATE Desplazamientos SET tipo_transporte=?, origen=?, destino=?, fecha_hora_salida=?, fecha_hora_llegada=?, reservacion_ref=?, url_documento=?, zona_horaria_origen=?, zona_horaria_destino=? WHERE id_desplazamiento=?",
                            (n_tip_t, final_ori, final_des, n_sal_str, n_lle_str, n_res_t.strip(), n_doc_t.strip(), zh_origen_ed, zh_destino_ed, id_t_sel)
                        )
                        cat_p = "Vuelos" if n_tip_t == "Vuelo" else "Transporte Local"
                        sincronizar_gasto(
                            "Transporte", id_t_sel, cat_p,
                            f"{n_tip_t}: {final_ori} ➔ {final_des}", n_costo_t, n_div_t, pagado=n_pag_t
                        )
                        st.rerun()
        with col_del_t:
            if st.button("🗑️ Eliminar Transporte", type="primary"):
                ejecutar_query("DELETE FROM Desplazamientos WHERE id_desplazamiento=?", (id_t_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Transporte' AND origen_id=?", (id_t_sel,))
                st.rerun()


# --- PESTAÑA 5: ACTIVIDADES ---
elif menu == "📸 Actividades":
    st.header("Gestor de Actividades")
    tipos_act_disp = ["Atracción", "Compras", "Comida", "Naturaleza"]
    estados_res_disp = ["N/A", "Pendiente", "Confirmada"]

    if not opciones_lugares:
        st.warning("Primero agrega al menos una ciudad en la pestaña **📍 Lugares** para registrar actividades.")
    else:
        ver_act = st.session_state.setdefault("act_form_ver", 0)
        with st.expander("➕ Agregar Nueva Actividad"):
            col1, col2, col3 = st.columns(3)
            with col1:
                nombre_act = st.text_input("Nombre de la actividad", key=f"new_act_nom_{ver_act}")
                lugar_seleccionado = st.selectbox("Lugar", list(opciones_lugares.keys()), key=f"new_act_lug_{ver_act}")
                f_act = st.date_input("Fecha Planeada (Aparecerá en el Itinerario)", key=f"new_act_fec_{ver_act}")
            with col2:
                tipo_act = st.selectbox("Tipo", tipos_act_disp, key=f"new_act_tip_{ver_act}")
                req_reserva = st.checkbox("¿Requiere reserva?", key=f"new_act_res_{ver_act}")
                url_doc_act = st.text_input("📄 Enlace a Boleto/Documento (Drive, Klook, PDF)", key=f"new_act_doc_{ver_act}")
            with col3:
                costo_act = st.number_input("Costo", min_value=0.0, step=10.0, key=f"new_act_cos_{ver_act}")
                divisa_act = st.text_input("Divisa (Ej: MXN, USD)", value="MXN", key=f"new_act_div_{ver_act}")
                pagado_act = st.checkbox("¿Ya pagado?", value=False, key=f"new_act_pag_{ver_act}")

            st.markdown("**🕒 Horarios (opcionales)**")
            col_chk1, col_chk2 = st.columns(2)
            tiene_horario_lugar = col_chk1.checkbox("Registrar horario de apertura del lugar", key=f"new_act_chklug_{ver_act}")
            tiene_horario_visita = col_chk2.checkbox("Definir hora planeada de visita", key=f"new_act_chkvis_{ver_act}")

            hora_apertura_str, hora_cierre_str, dias_cerrado_str = None, None, None
            hora_inicio_str, hora_fin_str = None, None

            if tiene_horario_lugar:
                c1, c2, c3 = st.columns([1, 1, 2])
                h_ap = c1.time_input("Abre a las", value=time(9, 0), key=f"new_act_hap_{ver_act}")
                h_ci = c2.time_input("Cierra a las", value=time(18, 0), key=f"new_act_hci_{ver_act}")
                dias_cerr = c3.multiselect("Días que cierra", DIAS_SEMANA, key=f"new_act_dcerr_{ver_act}")
                hora_apertura_str = h_ap.strftime("%H:%M")
                hora_cierre_str = h_ci.strftime("%H:%M")
                dias_cerrado_str = ", ".join(dias_cerr) if dias_cerr else None

            if tiene_horario_visita:
                v1, v2, v3 = st.columns([1, 1, 1])
                h_ini = v1.time_input("Hora de entrada / inicio", value=time(10, 0), key=f"new_act_hini_{ver_act}")
                definir_fin = v3.checkbox("Incluir hora de salida", value=True, key=f"new_act_dfin_{ver_act}")
                hora_inicio_str = h_ini.strftime("%H:%M")
                if definir_fin:
                    h_fin = v2.time_input("Hora de salida / fin", value=time(12, 0), key=f"new_act_hfin_{ver_act}")
                    hora_fin_str = h_fin.strftime("%H:%M")

            # Validación en vivo antes de guardar
            if tiene_horario_lugar or tiene_horario_visita:
                avisos_previos = validar_actividad(
                    {
                        "hora_apertura": hora_apertura_str,
                        "hora_cierre": hora_cierre_str,
                        "dias_cerrado": dias_cerrado_str,
                        "hora_inicio": hora_inicio_str,
                        "hora_fin": hora_fin_str,
                    },
                    f_act,
                    set(),
                )
                for av in avisos_previos:
                    st.warning(av)

            notas_act = st.text_area("Notas o Enlaces (Ej: Llevar bloqueador, recomendaciones)", key=f"new_act_not_{ver_act}")

            if st.button("Guardar Actividad", type="primary", key=f"btn_save_act_{ver_act}"):
                if nombre_act.strip():
                    estado = "Pendiente" if req_reserva else "N/A"
                    ejecutar_query(
                        "INSERT INTO Actividades (id_lugar, nombre, tipo, requiere_reserva, estado_reserva, costo_estimado, fecha, notas, url_documento, hora_apertura, hora_cierre, dias_cerrado, hora_inicio, hora_fin) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            int(opciones_lugares[lugar_seleccionado]),
                            nombre_act.strip(),
                            tipo_act,
                            req_reserva,
                            estado,
                            costo_act,
                            str(f_act),
                            notas_act.strip(),
                            url_doc_act.strip(),
                            hora_apertura_str,
                            hora_cierre_str,
                            dias_cerrado_str,
                            hora_inicio_str,
                            hora_fin_str,
                        )
                    )
                    nuevo_id_a = cargar_datos("SELECT MAX(id_actividad) AS id FROM Actividades").iloc[0]["id"]
                    sincronizar_gasto(
                        "Actividad", int(nuevo_id_a), "Actividades",
                        f"Actividad: {nombre_act.strip()}", costo_act, divisa_act, pagado=pagado_act
                    )
                    st.session_state["act_form_ver"] = ver_act + 1
                    st.success("Actividad guardada y presupuesto sincronizado.")
                    st.rerun()
                else:
                    st.error("Escribe el nombre de la actividad.")

    df_act = cargar_datos(
        'SELECT a.id_actividad, a.id_lugar, a.nombre AS "Actividad", COALESCE(l.nombre, \'Sin ciudad\') AS "Ciudad", '
        'a.fecha AS "Fecha", a.hora_inicio, a.hora_fin, a.hora_apertura, a.hora_cierre, a.dias_cerrado, '
        'a.tipo AS "Tipo", a.estado_reserva AS "Reserva", '
        'a.costo_estimado AS "Costo Est.", a.url_documento AS "Documento", a.notas AS "Notas" '
        'FROM Actividades a LEFT JOIN Lugares l ON a.id_lugar = l.id_lugar '
        'ORDER BY a.fecha, COALESCE(a.hora_inicio, \'99:99\'), a.nombre'
    )
    if not df_act.empty:
        df_act["Visita"] = df_act.apply(lambda r: formatear_horario_visita(r["hora_inicio"], r["hora_fin"]), axis=1)
        df_act["Horario Lugar"] = df_act.apply(
            lambda r: formatear_horario_lugar(r["hora_apertura"], r["hora_cierre"], r["dias_cerrado"]), axis=1
        )

        st.dataframe(
            df_act[["Actividad", "Ciudad", "Fecha", "Visita", "Horario Lugar", "Tipo", "Reserva", "Costo Est.", "Documento", "Notas"]],
            use_container_width=True,
            hide_index=True,
            column_config={"Documento": st.column_config.LinkColumn("Documento")}
        )
        st.markdown("---")
        df_act["Etiqueta"] = (
            "#" + df_act["id_actividad"].astype(str) + " - "
            + df_act["Actividad"].fillna("Sin nombre") + " ("
            + df_act["Ciudad"].fillna("Sin ciudad") + ")"
        )
        opc_edit = dict(zip(df_act["Etiqueta"], df_act["id_actividad"]))
        act_sel = st.selectbox("Selecciona una actividad a gestionar:", list(opc_edit.keys()))
        id_sel = int(opc_edit[act_sel])

        col_edit, col_del = st.columns([3, 1])
        with col_edit:
            with st.popover("✏️ Editar Actividad"):
                gasto_a = cargar_datos(
                    "SELECT divisa, COALESCE(pagado, FALSE) AS pagado FROM Presupuesto WHERE origen_tipo='Actividad' AND origen_id=?",
                    (id_sel,)
                )
                val_div_a = gasto_a.iloc[0]["divisa"] if not gasto_a.empty else "MXN"
                val_pag_a = bool(gasto_a.iloc[0]["pagado"]) if not gasto_a.empty else False
                d_act = df_act[df_act["id_actividad"] == id_sel].iloc[0]

                n_nom = st.text_input("Nombre", value=d_act["Actividad"] if pd.notna(d_act["Actividad"]) else "", key=f"ed_act_nom_{id_sel}")

                lista_ciudades_act = list(opciones_lugares.keys())
                if lista_ciudades_act:
                    idx_ciu = lista_ciudades_act.index(d_act["Ciudad"]) if d_act["Ciudad"] in lista_ciudades_act else 0
                    n_ciu_sel = st.selectbox("Ciudad", lista_ciudades_act, index=idx_ciu, key=f"ed_act_ciu_{id_sel}")
                    n_id_lugar = int(opciones_lugares[n_ciu_sel])
                else:
                    n_id_lugar = int(d_act["id_lugar"]) if pd.notna(d_act["id_lugar"]) else None

                try:
                    val_f = datetime.strptime(str(d_act["Fecha"])[:10], "%Y-%m-%d").date() if pd.notna(d_act["Fecha"]) and d_act["Fecha"] else date.today()
                except Exception:
                    val_f = date.today()
                n_f = st.date_input("Fecha", value=val_f, key=f"ed_act_fec_{id_sel}")

                c_te1, c_te2 = st.columns(2)
                with c_te1:
                    idx_tip = tipos_act_disp.index(d_act["Tipo"]) if d_act["Tipo"] in tipos_act_disp else 0
                    n_tip = st.selectbox("Tipo", tipos_act_disp, index=idx_tip, key=f"ed_act_tip_{id_sel}")
                with c_te2:
                    idx_est = estados_res_disp.index(d_act["Reserva"]) if d_act["Reserva"] in estados_res_disp else 0
                    n_est = st.selectbox("Estado Reserva", estados_res_disp, index=idx_est, key=f"ed_act_est_{id_sel}")

                # Horarios opcionales en edición
                st.markdown("**🕒 Horarios (opcionales)**")
                tiene_ap_actual = a_minutos(d_act["hora_apertura"]) is not None or a_minutos(d_act["hora_cierre"]) is not None or (pd.notna(d_act["dias_cerrado"]) and str(d_act["dias_cerrado"]).strip() != "")
                tiene_vis_actual = a_minutos(d_act["hora_inicio"]) is not None

                ed_chk_lug = st.checkbox("Registrar horario de apertura del lugar", value=tiene_ap_actual, key=f"ed_act_chklug_{id_sel}")
                ed_ap_str, ed_ci_str, ed_cerr_str = None, None, None
                if ed_chk_lug:
                    eh1, eh2 = st.columns(2)
                    ed_hap = eh1.time_input("Abre a las", value=parse_optional_time(d_act["hora_apertura"], time(9, 0)), key=f"ed_act_hap_{id_sel}")
                    ed_hci = eh2.time_input("Cierra a las", value=parse_optional_time(d_act["hora_cierre"], time(18, 0)), key=f"ed_act_hci_{id_sel}")
                    cerr_actual = [
                        d.strip() for d in str(d_act["dias_cerrado"]).split(",")
                        if d.strip() in DIAS_SEMANA
                    ] if pd.notna(d_act["dias_cerrado"]) and str(d_act["dias_cerrado"]).strip() else []
                    ed_dcerr = st.multiselect("Días que cierra", DIAS_SEMANA, default=cerr_actual, key=f"ed_act_dcerr_{id_sel}")
                    ed_ap_str = ed_hap.strftime("%H:%M")
                    ed_ci_str = ed_hci.strftime("%H:%M")
                    ed_cerr_str = ", ".join(ed_dcerr) if ed_dcerr else None

                ed_chk_vis = st.checkbox("Definir hora planeada de visita", value=tiene_vis_actual, key=f"ed_act_chkvis_{id_sel}")
                ed_ini_str, ed_fin_str = None, None
                if ed_chk_vis:
                    ev1, ev2 = st.columns(2)
                    ed_hini = ev1.time_input("Hora entrada / inicio", value=parse_optional_time(d_act["hora_inicio"], time(10, 0)), key=f"ed_act_hini_{id_sel}")
                    ed_ini_str = ed_hini.strftime("%H:%M")
                    tiene_fin_actual = a_minutos(d_act["hora_fin"]) is not None
                    ed_def_fin = st.checkbox("Incluir hora de salida", value=tiene_fin_actual, key=f"ed_act_dfin_{id_sel}")
                    if ed_def_fin:
                        ed_hfin = ev2.time_input("Hora salida / fin", value=parse_optional_time(d_act["hora_fin"], time(12, 0)), key=f"ed_act_hfin_{id_sel}")
                        ed_fin_str = ed_hfin.strftime("%H:%M")

                if ed_chk_lug or ed_chk_vis:
                    avisos_ed = validar_actividad(
                        {
                            "hora_apertura": ed_ap_str,
                            "hora_cierre": ed_ci_str,
                            "dias_cerrado": ed_cerr_str,
                            "hora_inicio": ed_ini_str,
                            "hora_fin": ed_fin_str,
                        },
                        n_f,
                        set(),
                    )
                    for av in avisos_ed:
                        st.warning(av)

                c_cost1, c_cost2 = st.columns(2)
                with c_cost1:
                    n_cos = st.number_input(
                        "Costo Estimado",
                        min_value=0.0,
                        value=float(d_act["Costo Est."]) if pd.notna(d_act["Costo Est."]) else 0.0,
                        step=10.0,
                        key=f"ed_act_cos_{id_sel}"
                    )
                with c_cost2:
                    n_div_a = st.text_input("Divisa", value=val_div_a, key=f"ed_act_div_{id_sel}")

                n_pag_a = st.checkbox("¿Ya pagado?", value=val_pag_a, key=f"ed_act_pag_{id_sel}")
                n_doc_a = st.text_input("📄 Enlace a Boleto/Documento", value=d_act["Documento"] if pd.notna(d_act["Documento"]) else "", key=f"ed_act_doc_{id_sel}")
                n_notas = st.text_area("Notas o Enlaces", value=d_act["Notas"] if pd.notna(d_act["Notas"]) else "", key=f"ed_act_not_{id_sel}")

                if st.button("Actualizar", type="primary", key=f"btn_upd_act_{id_sel}"):
                    ejecutar_query(
                        "UPDATE Actividades SET id_lugar=?, nombre=?, fecha=?, tipo=?, estado_reserva=?, costo_estimado=?, notas=?, url_documento=?, hora_apertura=?, hora_cierre=?, dias_cerrado=?, hora_inicio=?, hora_fin=? "
                        "WHERE id_actividad=?",
                        (
                            n_id_lugar,
                            n_nom.strip(),
                            str(n_f),
                            n_tip,
                            n_est,
                            n_cos,
                            n_notas.strip(),
                            n_doc_a.strip(),
                            ed_ap_str,
                            ed_ci_str,
                            ed_cerr_str,
                            ed_ini_str,
                            ed_fin_str,
                            id_sel,
                        )
                    )
                    sincronizar_gasto(
                        "Actividad", id_sel, "Actividades",
                        f"Actividad: {n_nom.strip()}", n_cos, n_div_a, pagado=n_pag_a
                    )
                    st.rerun()

        with col_del:
            if st.button("🗑️ Eliminar Actividad", type="primary"):
                ejecutar_query("DELETE FROM Actividades WHERE id_actividad = ?", (id_sel,))
                ejecutar_query("DELETE FROM Presupuesto WHERE origen_tipo='Actividad' AND origen_id=?", (id_sel,))
                st.rerun()
                
# --- PESTAÑA 6: BÓVEDA DE DOCUMENTOS Y CHECKLIST ---
elif menu == "📋 Documentos y Checklist":
    st.header("📋 Bóveda de Documentos y Checklist")

    tab_docs, tab_check = st.tabs(["📂 Bóveda de Documentos", "✅ Checklist de Preparativos"])

    with tab_docs:
        categorias_doc = ["Pasaporte / Visa", "Seguro de Viaje", "Salud / Vacunas", "Conectividad / eSIM", "Licencia / ID", "Otros"]

        with st.expander("➕ Agregar Documento General (Pasaporte, Seguro, Visa, eSIM)"):
            with st.form("form_nuevo_doc", clear_on_submit=True):
                c1, c2 = st.columns(2)
                with c1:
                    d_nombre = st.text_input("Nombre del documento * (Ej: Seguro Médico Internacional)")
                    d_cat = st.selectbox("Categoría", categorias_doc)
                with c2:
                    d_url = st.text_input("🔗 Enlace al archivo * (Drive, Dropbox, PDF)")
                    d_venc = st.date_input("Fecha de vencimiento (Opcional)", value=None)
                d_notas = st.text_input("Notas / Número de póliza o folio (Opcional)")

                if st.form_submit_button("Guardar Documento"):
                    if d_nombre.strip() and d_url.strip():
                        venc_str = d_venc.isoformat() if d_venc else ""
                        ejecutar_query(
                            "INSERT INTO Documentos (nombre, categoria, url_documento, fecha_vencimiento, notas) VALUES (?, ?, ?, ?, ?)",
                            (d_nombre.strip(), d_cat, d_url.strip(), venc_str, d_notas.strip())
                        )
                        st.success("Documento guardado en la bóveda.")
                        st.rerun()
                    else:
                        st.warning("El nombre y el enlace son obligatorios.")

        st.subheader("🗂️ Documentos Personales y Esenciales")
        df_docs = cargar_datos("SELECT id, nombre, categoria, url_documento, fecha_vencimiento, notas FROM Documentos ORDER BY categoria, nombre")
        hoy = date.today()

        if df_docs.empty:
            st.info("Aún no has agregado documentos generales a tu bóveda.")
        else:
            for _, d in df_docs.iterrows():
                c_info, c_open, c_edit, c_del = st.columns([4.5, 1.5, 0.8, 0.8])
                with c_info:
                    detalle = f"**{d['nombre']}** · `{d['categoria']}`"
                    if pd.notna(d["notas"]) and str(d["notas"]).strip():
                        detalle += f"  \n_{d['notas']}_"
                    st.markdown(detalle)

                    vence = parse_optional_date(d["fecha_vencimiento"])
                    if vence:
                        dias_rest = (vence - hoy).days
                        if dias_rest < 0:
                            st.error(f"Vencido el {vence.strftime('%d/%m/%Y')}")
                        elif dias_rest <= 180:
                            st.warning(f"Vence en {dias_rest} días ({vence.strftime('%d/%m/%Y')}) — revisa requisito de vigencia de 6 meses.")
                        else:
                            st.caption(f"Vigente hasta: {vence.strftime('%d/%m/%Y')}")

                with c_open:
                    if pd.notna(d["url_documento"]) and str(d["url_documento"]).strip():
                        st.link_button("📄 Abrir", str(d["url_documento"]).strip(), use_container_width=True)

                with c_edit:
                    with st.popover("✏️"):
                        with st.form(f"form_edit_doc_{d['id_documento']}"):
                            ed_nom = st.text_input("Nombre", value=d["nombre"] if pd.notna(d["nombre"]) else "")
                            idx_dc = categorias_doc.index(d["categoria"]) if d["categoria"] in categorias_doc else len(categorias_doc) - 1
                            ed_cat = st.selectbox("Categoría", categorias_doc, index=idx_dc)
                            ed_url = st.text_input("Enlace", value=d["url_documento"] if pd.notna(d["url_documento"]) else "")
                            ed_venc = st.date_input("Vencimiento (Opcional)", value=parse_optional_date(d["fecha_vencimiento"]))
                            ed_not = st.text_input("Notas / Folio", value=d["notas"] if pd.notna(d["notas"]) else "")

                            if st.form_submit_button("Actualizar"):
                                ejecutar_query(
                                    "UPDATE Documentos SET nombre=?, categoria=?, url_documento=?, fecha_vencimiento=?, notas=? WHERE id_documento=?",
                                    (ed_nom.strip(), ed_cat, ed_url.strip(), ed_venc.isoformat() if ed_venc else "", ed_not.strip(), int(d["id_documento"]))
                                )
                                st.rerun()

                with c_del:
                    if st.button("🗑️", key=f"del_doc_{d['id_documento']}", help="Eliminar documento"):
                        ejecutar_query("DELETE FROM Documentos WHERE id_documento=?", (int(d["id_documento"]),))
                        st.rerun()

                st.markdown("---")

        st.subheader("🔗 Reservas y Boletos Vinculados del Viaje")
        df_docs_h = cargar_datos(
            "SELECT nombre, reservacion_ref, fecha_hora_checkin, url_documento FROM Alojamientos "
            "WHERE url_documento IS NOT NULL AND TRIM(url_documento) != '' ORDER BY fecha_hora_checkin"
        )
        df_docs_t = cargar_datos(
            "SELECT tipo_transporte, origen, destino, reservacion_ref, fecha_hora_salida, url_documento FROM Desplazamientos "
            "WHERE url_documento IS NOT NULL AND TRIM(url_documento) != '' ORDER BY fecha_hora_salida"
        )
        df_docs_a = cargar_datos(
            "SELECT nombre, fecha, estado_reserva, url_documento FROM Actividades "
            "WHERE url_documento IS NOT NULL AND TRIM(url_documento) != '' ORDER BY fecha"
        )

        with st.expander(f"🏨 Hoteles ({len(df_docs_h)})", expanded=False):
            if df_docs_h.empty:
                st.caption("Sin documentos de alojamiento adjuntos todavía.")
            else:
                for _, row in df_docs_h.iterrows():
                    ca, cb = st.columns([4, 1.5])
                    ref = f" · Ref: `{row['reservacion_ref']}`" if pd.notna(row["reservacion_ref"]) and row["reservacion_ref"] else ""
                    f_in_lbl = str(row["fecha_hora_checkin"])[:10] if pd.notna(row["fecha_hora_checkin"]) else ""
                    ca.markdown(f"**{row['nombre']}** ({f_in_lbl}){ref}")
                    cb.link_button("📄 Abrir", str(row["url_documento"]).strip(), use_container_width=True)

        with st.expander(f"🚆 Transportes ({len(df_docs_t)})", expanded=False):
            if df_docs_t.empty:
                st.caption("Sin boletos de transporte adjuntos todavía.")
            else:
                for _, row in df_docs_t.iterrows():
                    ca, cb = st.columns([4, 1.5])
                    ref = f" · Ref: `{row['reservacion_ref']}`" if pd.notna(row["reservacion_ref"]) and row["reservacion_ref"] else ""
                    f_sal_lbl = str(row["fecha_hora_salida"])[:10] if pd.notna(row["fecha_hora_salida"]) else ""
                    ca.markdown(f"**{row['tipo_transporte']}**: {row['origen']} ➔ {row['destino']} ({f_sal_lbl}){ref}")
                    cb.link_button("📄 Abrir", str(row["url_documento"]).strip(), use_container_width=True)

        with st.expander(f"🎟️ Actividades ({len(df_docs_a)})", expanded=False):
            if df_docs_a.empty:
                st.caption("Sin boletos o documentos de actividades adjuntos todavía.")
            else:
                for _, row in df_docs_a.iterrows():
                    ca, cb = st.columns([4, 1.5])
                    f_act_lbl = str(row["fecha"])[:10] if pd.notna(row["fecha"]) else ""
                    ca.markdown(f"**{row['nombre']}** ({f_act_lbl})")
                    cb.link_button("📄 Abrir", str(row["url_documento"]).strip(), use_container_width=True)

    with tab_check:
        st.write("Controla pasaportes, visas, vacunas o cualquier preparativo antes de volar.")

        with st.form("nuevo_item_checklist", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 3, 1])
            with c1:
                cat_check = st.selectbox("Categoría", ["Documento", "Equipaje", "Salud", "Trámite"])
            with c2:
                item_check = st.text_input("Descripción (Ej: Renovar pasaporte)")
            with c3:
                st.markdown("<br>", unsafe_allow_html=True)
                submit_check = st.form_submit_button("Agregar")

            if submit_check and item_check.strip():
                ejecutar_query("INSERT INTO Checklist (categoria, item) VALUES (?, ?)", (cat_check, item_check.strip()))
                st.rerun()

        df_check = cargar_datos("SELECT id_item, categoria, item, completado FROM Checklist ORDER BY completado ASC, categoria")
        if not df_check.empty:
            total_chk = len(df_check)
            hechos_chk = int((df_check["completado"] == 1).sum())
            st.progress(hechos_chk / total_chk, text=f"Progreso del checklist: {hechos_chk} de {total_chk} completados")

            for _, row in df_check.iterrows():
                col_ch, col_txt, col_del = st.columns([0.5, 4, 0.5])
                with col_ch:
                    is_done = st.checkbox("", value=bool(row["completado"]), key=f"chk_{row['id_item']}")
                    if is_done != bool(row["completado"]):
                        ejecutar_query("UPDATE Checklist SET completado=? WHERE id_item=?", (int(is_done), int(row["id_item"])))
                        st.rerun()
                with col_txt:
                    if is_done:
                        st.markdown(f"~~[{row['categoria']}] {row['item']}~~")
                    else:
                        st.markdown(f"**[{row['categoria']}]** {row['item']}")
                with col_del:
                    if st.button("❌", key=f"del_{row['id_item']}"):
                        ejecutar_query("DELETE FROM Checklist WHERE id_item=?", (int(row["id_item"]),))
                        st.rerun()


# --- PESTAÑA 7: PRESUPUESTO ---
elif menu == "💰 Presupuesto":
    st.header("📊 Dashboard de Presupuesto")
    categorias_presupuesto = ["Vuelos", "Alojamiento", "Transporte Local", "Comida", "Actividades", "Compras", "Seguro/Visa", "Otros"]

    moneda_base, presupuesto_meta, tasas_cambio = obtener_config_presupuesto()
    df_presupuesto = cargar_datos(
        'SELECT id_gasto, categoria AS "Categoría", concepto AS "Concepto", monto AS "Monto", '
        'divisa AS "Divisa", origen_tipo, origen_id, COALESCE(pagado, FALSE) AS "Pagado" '
        'FROM Presupuesto ORDER BY id_gasto DESC'
    )

    divisas_en_uso = sorted(df_presupuesto["Divisa"].dropna().str.upper().unique().tolist()) if not df_presupuesto.empty else []

    # 1. Configuración de Moneda Base, Meta y Tipos de Cambio
    with st.expander("⚙️ Configurar Moneda Base, Meta y Tipos de Cambio"):
        with st.form("form_config_presupuesto"):
            c_cfg1, c_cfg2 = st.columns(2)
            with c_cfg1:
                nueva_base = st.text_input("Moneda Base (Ej: MXN, USD, EUR)", value=moneda_base).strip().upper() or "MXN"
            with c_cfg2:
                nueva_meta = st.number_input(f"Presupuesto Meta ({nueva_base})", min_value=0.0, value=float(presupuesto_meta), step=500.0)

            divisas_extranjeras = [d for d in divisas_en_uso if d != nueva_base]
            nuevas_tasas = {}
            if divisas_extranjeras:
                st.markdown(f"**Tipos de cambio hacia {nueva_base}:**")
                cols_tc = st.columns(min(len(divisas_extranjeras), 4))
                for i, div in enumerate(divisas_extranjeras):
                    with cols_tc[i % len(cols_tc)]:
                        val_tc = float(tasas_cambio.get(div, 1.0))
                        nuevas_tasas[div] = st.number_input(
                            f"1 {div} = ? {nueva_base}",
                            min_value=0.0001,
                            value=val_tc,
                            step=0.1,
                            format="%.4f",
                            key=f"tc_{div}"
                        )
            else:
                st.caption("Cuando registres gastos en otras divisas, aquí podrás definir su tipo de cambio.")

            if st.form_submit_button("Guardar Configuración"):
                guardar_config_valor("moneda_base", nueva_base)
                guardar_config_valor("presupuesto_meta", nueva_meta)
                guardar_tipo_cambio(nueva_base, 1.0)
                for div, tasa in nuevas_tasas.items():
                    guardar_tipo_cambio(div, tasa)
                st.success("Configuración de presupuesto actualizada.")
                st.rerun()

    # 2. Formulario para agregar gastos manuales
    with st.expander("➕ Agregar Nuevo Gasto Manual"):
        with st.form("form_nuevo_gasto", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                cat_gasto = st.selectbox("Categoría", categorias_presupuesto)
            with c2:
                concepto_gasto = st.text_input("Concepto (Ej: Cena en Shibuya)")
            with c3:
                monto_gasto = st.number_input("Monto", min_value=0.0, step=10.0)
            with c4:
                divisa_gasto = st.text_input("Divisa (Ej: MXN, USD, EUR, JPY)", value=moneda_base)
            pagado_gasto = st.checkbox("¿Ya pagado?", value=False)

            if st.form_submit_button("Registrar Gasto") and concepto_gasto.strip() and monto_gasto > 0:
                ejecutar_query(
                    "INSERT INTO Presupuesto (categoria, concepto, monto, divisa, pagado) VALUES (?, ?, ?, ?, ?)",
                    (cat_gasto, concepto_gasto.strip(), monto_gasto, (divisa_gasto or moneda_base).strip().upper(), pagado_gasto)
                )
                st.success("Gasto registrado.")
                st.rerun()

    # 3. Dashboard Consolidado + Control de Pagos + Desglose por Divisa
    if not df_presupuesto.empty:
        df_presupuesto["Divisa"] = df_presupuesto["Divisa"].fillna(moneda_base).str.upper()
        df_presupuesto["Pagado"] = df_presupuesto["Pagado"].fillna(False).astype(bool)
        df_presupuesto["Estado"] = df_presupuesto["Pagado"].map({True: "✅ Pagado", False: "⏳ Pendiente"})
        df_presupuesto["Origen"] = df_presupuesto["origen_tipo"].apply(lambda x: f"🔗 {x}" if pd.notna(x) and str(x).strip() else "Manual")
        df_presupuesto["Tasa"] = df_presupuesto["Divisa"].map(lambda d: float(tasas_cambio.get(d, 1.0)))
        col_equiv = f"Equiv. ({moneda_base})"
        df_presupuesto[col_equiv] = df_presupuesto["Monto"] * df_presupuesto["Tasa"]

        divisas_sin_tasa = [d for d in divisas_en_uso if d != moneda_base and d not in tasas_cambio]
        if divisas_sin_tasa:
            st.warning(
                f"Las divisas **{', '.join(divisas_sin_tasa)}** aún no tienen tipo de cambio configurado (se están calculando a 1:1). "
                "Ajústalas en **⚙️ Configurar Moneda Base, Meta y Tipos de Cambio**."
            )

        total_consolidado = float(df_presupuesto[col_equiv].sum())
        total_pagado = float(df_presupuesto.loc[df_presupuesto["Pagado"], col_equiv].sum())
        total_pendiente = total_consolidado - total_pagado

        min_f, max_f = obtener_rango_fechas_viaje()
        dias_viaje = (max_f - min_f).days + 1 if (min_f and max_f) else 0
        promedio_diario = total_consolidado / dias_viaje if dias_viaje > 0 else 0.0

        st.subheader(f"🌐 Resumen Consolidado ({moneda_base})")
        k1, k2, k3 = st.columns(3)
        k1.metric("Gasto Total Consolidado", f"{total_consolidado:,.2f} {moneda_base}")
        k2.metric("✅ Ya Pagado", f"{total_pagado:,.2f} {moneda_base}")
        k3.metric("⏳ Pendiente por Pagar", f"{total_pendiente:,.2f} {moneda_base}")

        k4, k5 = st.columns(2)
        if presupuesto_meta > 0:
            restante = presupuesto_meta - total_consolidado
            k4.metric(
                "Meta del Viaje",
                f"{presupuesto_meta:,.2f} {moneda_base}",
                delta=f"{restante:,.2f} {moneda_base} {'disponibles' if restante >= 0 else 'excedidos'}",
                delta_color="normal" if restante >= 0 else "inverse"
            )
        else:
            k4.metric("Meta del Viaje", "Sin definir")

        if dias_viaje > 0:
            k5.metric(f"Promedio Diario ({dias_viaje} días)", f"{promedio_diario:,.2f} {moneda_base}")
        else:
            k5.metric("Gastos Registrados", f"{len(df_presupuesto)}")

        if total_consolidado > 0:
            pct_pagado = total_pagado / total_consolidado
            st.progress(min(pct_pagado, 1.0), text=f"Avance liquidado: {pct_pagado * 100:.1f}% pagado")

        if presupuesto_meta > 0:
            pct_meta = total_consolidado / presupuesto_meta
            st.progress(min(pct_meta, 1.0), text=f"Uso del presupuesto meta: {pct_meta * 100:.1f}%")
            if pct_meta > 1.0:
                st.error(f"Has superado tu presupuesto meta por {total_consolidado - presupuesto_meta:,.2f} {moneda_base}.")

        gasto_cat_total = df_presupuesto.groupby("Categoría")[col_equiv].sum().reset_index()
        st.bar_chart(data=gasto_cat_total, x="Categoría", y=col_equiv, color="#ff4b4b")

        # 4. Control rápido de estado (Pagado vs. Pendiente)
        st.markdown("---")
        st.subheader("💳 Control Rápido de Pagos")
        filtro_pago = st.radio(
            "Mostrar gastos:",
            ["Todos", "Pendientes", "Pagados"],
            horizontal=True
        )
        if filtro_pago == "Pendientes":
            df_ctrl = df_presupuesto[~df_presupuesto["Pagado"]]
        elif filtro_pago == "Pagados":
            df_ctrl = df_presupuesto[df_presupuesto["Pagado"]]
        else:
            df_ctrl = df_presupuesto

        if df_ctrl.empty:
            st.info(f"No hay gastos en estado '{filtro_pago}'.")
        else:
            for _, row in df_ctrl.iterrows():
                c_txt, c_mon, c_tog = st.columns([4.5, 2.5, 1.5])
                c_txt.markdown(f"**{row['Concepto']}** · `{row['Categoría']}` · _{row['Origen']}_")
                monto_lbl = f"{row['Monto']:,.2f} {row['Divisa']}"
                if row["Divisa"] != moneda_base:
                    monto_lbl += f" *(≈ {row[col_equiv]:,.2f} {moneda_base})*"
                c_mon.markdown(monto_lbl)

                nuevo_est = c_tog.toggle(
                    "Pagado",
                    value=bool(row["Pagado"]),
                    key=f"tog_pagado_{row['id_gasto']}"
                )
                if nuevo_est != bool(row["Pagado"]):
                    ejecutar_query("UPDATE Presupuesto SET pagado=? WHERE id_gasto=?", (nuevo_est, int(row["id_gasto"])))
                    st.rerun()

        # 5. Desglose por Moneda Original
        st.markdown("---")
        st.subheader("💱 Desglose por Moneda Original")
        divisas_unicas = df_presupuesto["Divisa"].unique().tolist()
        tabs = st.tabs([f"Moneda: {d}" for d in divisas_unicas])

        for idx, divisa in enumerate(divisas_unicas):
            with tabs[idx]:
                df_divisa = df_presupuesto[df_presupuesto["Divisa"] == divisa]
                total_divisa = df_divisa["Monto"].sum()
                pag_divisa = df_divisa.loc[df_divisa["Pagado"], "Monto"].sum()
                pend_divisa = total_divisa - pag_divisa

                md1, md2, md3 = st.columns(3)
                md1.metric(f"Total en {divisa}", f"{total_divisa:,.2f} {divisa}")
                md2.metric(f"✅ Pagado ({divisa})", f"{pag_divisa:,.2f} {divisa}")
                md3.metric(f"⏳ Pendiente ({divisa})", f"{pend_divisa:,.2f} {divisa}")

                col_grafica, col_tabla = st.columns([1, 1])
                with col_grafica:
                    st.caption("Gasto por Categoría")
                    gasto_por_cat = df_divisa.groupby("Categoría")["Monto"].sum().reset_index()
                    st.bar_chart(data=gasto_por_cat, x="Categoría", y="Monto", color="#ff4b4b")
                with col_tabla:
                    st.caption("Movimientos")
                    st.dataframe(
                        df_divisa[["Estado", "Categoría", "Concepto", "Monto", "Divisa", "Origen"]],
                        use_container_width=True,
                        hide_index=True
                    )

        # 6. Editar y Eliminar Gastos
        st.markdown("---")
        df_presupuesto["Etiqueta_Gestion"] = (
            "#" + df_presupuesto["id_gasto"].astype(str) + " - "
            + df_presupuesto["Estado"] + " | "
            + df_presupuesto["Categoría"].fillna("") + " | "
            + df_presupuesto["Concepto"].fillna("") + " ("
            + df_presupuesto["Monto"].map(lambda x: f"{x:,.2f}") + " "
            + df_presupuesto["Divisa"].fillna("") + ")"
        )
        opc_gest_gasto = dict(zip(df_presupuesto["Etiqueta_Gestion"], df_presupuesto["id_gasto"]))
        g_sel = st.selectbox("Selecciona un gasto a gestionar:", list(opc_gest_gasto.keys()))
        id_g_sel = int(opc_gest_gasto[g_sel])
        datos_g = df_presupuesto[df_presupuesto["id_gasto"] == id_g_sel].iloc[0]

        col_ed_g, col_del_g = st.columns([3, 1])
        with col_ed_g:
            with st.popover("✏️ Editar Gasto"):
                with st.form("form_editar_gasto"):
                    if pd.notna(datos_g["origen_tipo"]) and str(datos_g["origen_tipo"]).strip():
                        st.caption(f"🔗 Gasto vinculado a {datos_g['origen_tipo']} (#{int(datos_g['origen_id'])})")

                    idx_cat_g = categorias_presupuesto.index(datos_g["Categoría"]) if datos_g["Categoría"] in categorias_presupuesto else len(categorias_presupuesto) - 1
                    e_cat = st.selectbox("Categoría", categorias_presupuesto, index=idx_cat_g)
                    e_conc = st.text_input("Concepto", value=datos_g["Concepto"] if pd.notna(datos_g["Concepto"]) else "")
                    ce1, ce2 = st.columns(2)
                    with ce1:
                        e_monto = st.number_input("Monto", min_value=0.0, value=float(datos_g["Monto"]), step=10.0)
                    with ce2:
                        e_div = st.text_input("Divisa", value=datos_g["Divisa"] if pd.notna(datos_g["Divisa"]) else moneda_base)
                    e_pagado = st.checkbox("Marcado como pagado", value=bool(datos_g["Pagado"]))

                    if st.form_submit_button("Actualizar Gasto"):
                        ejecutar_query(
                            "UPDATE Presupuesto SET categoria=?, concepto=?, monto=?, divisa=?, pagado=? WHERE id_gasto=?",
                            (e_cat, e_conc.strip(), float(e_monto), (e_div or moneda_base).strip().upper(), e_pagado, id_g_sel)
                        )
                        if datos_g["origen_tipo"] == "Actividad" and pd.notna(datos_g["origen_id"]):
                            ejecutar_query(
                                "UPDATE Actividades SET costo_estimado=? WHERE id_actividad=?",
                                (float(e_monto), int(datos_g["origen_id"]))
                            )
                        st.rerun()

        with col_del_g:
            if st.button("🗑️ Eliminar Gasto", type="primary"):
                ejecutar_query("DELETE FROM Presupuesto WHERE id_gasto=?", (id_g_sel,))
                st.rerun()
    else:
        st.info("Aún no has registrado ningún gasto.")