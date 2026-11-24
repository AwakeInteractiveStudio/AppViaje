import sqlite3
import psycopg2

# 1. Pega aquí tu misma URL de conexión de Supabase (la que pusiste en secrets.toml)
SUPABASE_URL = "postgresql://postgres.udylzdudreebapxoumda:(MedidaBaseSegura7@aws-0-us-west-2.pooler.supabase.com:5432/postgres"
SQLITE_DB = "viaje.db"

def migrar():
    conn_sq = sqlite3.connect(SQLITE_DB)
    cur_sq = conn_sq.cursor()

    conn_pg = psycopg2.connect(SUPABASE_URL)
    cur_pg = conn_pg.cursor()

    # Obtener todas las tablas de SQLite (ignorando las internas)
    cur_sq.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    tablas_sq = [row[0] for row in cur_sq.fetchall()]

    # Poner primero las tablas padre para respetar las llaves foráneas (FOREIGN KEY)
    prioridad = ["lugares", "puntos_transito"]
    tablas_sq.sort(key=lambda t: prioridad.index(t.lower()) if t.lower() in prioridad else 99)

    for tabla in tablas_sq:
        tabla_pg = tabla.lower()

        # Verificar qué columnas existen en PostgreSQL para esta tabla
        cur_pg.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s;",
            (tabla_pg,)
        )
        cols_pg = {row[0] for row in cur_pg.fetchall()}

        if not cols_pg:
            print(f"⚠️  Saltando '{tabla}': no existe en Supabase.")
            continue

        # Leer datos de SQLite
        cur_sq.execute(f'SELECT * FROM "{tabla}"')
        filas = cur_sq.fetchall()
        cols_sq = [desc[0] for desc in cur_sq.description]

        if not filas:
            print(f"ℹ️  '{tabla}' está vacía en SQLite.")
            continue

        # Filtrar solo las columnas que existen en ambas bases de datos
        indices_validos = [i for i, col in enumerate(cols_sq) if col.lower() in cols_pg]
        cols_comunes = [cols_sq[i].lower() for i in indices_validos]

        placeholders = ", ".join(["%s"] * len(cols_comunes))
        cols_str = ", ".join(cols_comunes)
        query_insert = f"INSERT INTO {tabla_pg} ({cols_str}) VALUES ({placeholders}) ON CONFLICT DO NOTHING;"

        insertadas = 0
        for fila in filas:
            valores = tuple(None if fila[i] == "" else fila[i] for i in indices_validos)
            cur_pg.execute(query_insert, valores)
            insertadas += cur_pg.rowcount

        # Actualizar el contador automático (SERIAL) de PostgreSQL para que no haya choques de ID al agregar nuevos registros
        col_id = cols_comunes[0]
        if col_id.startswith("id"):
            cur_pg.execute(
                f"SELECT setval(pg_get_serial_sequence('{tabla_pg}', '{col_id}'), COALESCE((SELECT MAX({col_id}) FROM {tabla_pg}), 1), true);"
            )

        conn_pg.commit()
        print(f"✅ '{tabla}': {insertadas} registros migrados.")

    conn_sq.close()
    conn_pg.close()
    print("\n🎉 ¡Migración completada!")

if __name__ == "__main__":
    migrar()
