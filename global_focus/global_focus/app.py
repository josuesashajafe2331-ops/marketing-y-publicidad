"""Global Focus S.A.C. - Marketing y Publicidad Corporativo Empresarial.
Ejecutar:  pip install -r requirements.txt  &&  python app.py
Abrir:     http://127.0.0.1:5000
"""
import os
import re
import sqlite3
from flask import Flask, render_template, request, jsonify, g, Response

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "global_focus.db")

# ---- EDITA ESTOS DATOS (en tus fotos se ven cortados) ----
CONFIG = {
    "empresa": "Global Focus S.A.C.",
    "telefonos": ["960 389 151", "903 562 285"],
    "whatsapp": "51960389151",          # código de país + número, sin espacios
    "correo": "contacto@tudominio.com",  # <-- reemplaza por el correo real
    "web": "www.mkt-corporativo.com",    # <-- confirma la web real
    "ubicacion": "Centro de Lima, Perú",
    "redes": {
        "Facebook": "#", "Instagram": "#", "TikTok": "#",
        "YouTube": "#", "X": "#",
    },
}
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "cambiar123")  # cámbiala

SERVICIOS = [
    ("Diseño gráfico", "Logotipos, piezas para redes, flyers, catálogos e identidad visual completa.", "#F26B21"),
    ("Diseño digital corporativo", "Presentaciones, firmas de correo y material digital con la imagen de tu empresa.", "#0B4EA2"),
    ("Producción y animación digital", "Videos, motion graphics y animaciones para campañas y redes.", "#E3243B"),
    ("Inteligencia artificial", "Contenido, imágenes y automatizaciones con IA para ahorrar tiempo.", "#FFC400"),
    ("Desarrollo de páginas web", "Sitios y landings rápidos, claros y listos para recibir clientes.", "#0B4EA2"),
    ("Comunicación y periodismo", "Notas de prensa, redacción y estrategia de comunicación.", "#F26B21"),
    ("Relaciones públicas", "Posicionamiento y vínculos con medios, aliados y comunidad.", "#E3243B"),
    ("Marketing y publicidad corporativa", "Campañas pagadas y orgánicas con objetivos medibles.", "#FFC400"),
    ("Merchandising", "Artículos con tu marca: textiles, útiles, regalos corporativos.", "#0B4EA2"),
]

EMPRESAS = [
    ("Grupo Académica", "Asesoría y capacitación académica, talleres, clases y producción de material educativo.", "Educación"),
    ("Consultoría Magister Saraya", "Asesoría y consultoría jurídica en derecho civil, penal, laboral, registral y administrativo.", "Derecho"),
    ("Inmobiliaria Grupo Visión", "Compra, venta y alquiler de inmuebles, saneamiento y asesoría para créditos hipotecarios.", "Inmobiliaria"),
    ("Saneamiento Físico Legal", "Formalización de propiedad, planos, topografía y trámites ante registros y municipalidades.", "Saneamiento"),
]

app = Flask(__name__)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS servicios(
        id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL,
        descripcion TEXT NOT NULL, color TEXT NOT NULL, orden INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS empresas(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL,
        descripcion TEXT NOT NULL, rubro TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS mensajes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL,
        contacto TEXT NOT NULL, servicio TEXT, mensaje TEXT NOT NULL,
        creado TEXT NOT NULL DEFAULT (datetime('now','localtime')));
    """)
    if db.execute("SELECT COUNT(*) FROM servicios").fetchone()[0] == 0:
        db.executemany("INSERT INTO servicios(titulo,descripcion,color,orden) VALUES(?,?,?,?)",
                       [(t, d, c, i) for i, (t, d, c) in enumerate(SERVICIOS)])
    if db.execute("SELECT COUNT(*) FROM empresas").fetchone()[0] == 0:
        db.executemany("INSERT INTO empresas(nombre,descripcion,rubro) VALUES(?,?,?)", EMPRESAS)
    db.commit()
    db.close()


@app.route("/")
def index():
    db = get_db()
    servicios = db.execute("SELECT * FROM servicios ORDER BY orden").fetchall()
    empresas = db.execute("SELECT * FROM empresas ORDER BY id").fetchall()
    return render_template("index.html", c=CONFIG, servicios=servicios, empresas=empresas)


@app.post("/api/contacto")
def contacto():
    d = request.get_json(silent=True) or {}
    nombre = str(d.get("nombre", "")).strip()[:100]
    contacto_ = str(d.get("contacto", "")).strip()[:120]
    servicio = str(d.get("servicio", "")).strip()[:100]
    mensaje = str(d.get("mensaje", "")).strip()[:1500]
    if len(nombre) < 2:
        return jsonify(ok=False, error="Escribe tu nombre."), 400
    es_correo = re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contacto_)
    es_tel = re.fullmatch(r"[+\d][\d\s-]{6,}", contacto_)
    if not (es_correo or es_tel):
        return jsonify(ok=False, error="Escribe un correo o teléfono válido."), 400
    if len(mensaje) < 5:
        return jsonify(ok=False, error="Cuéntanos brevemente qué necesitas."), 400
    db = get_db()
    db.execute("INSERT INTO mensajes(nombre,contacto,servicio,mensaje) VALUES(?,?,?,?)",
               (nombre, contacto_, servicio, mensaje))
    db.commit()
    return jsonify(ok=True)


def _auth_ok():
    a = request.authorization
    return a and a.username == ADMIN_USER and a.password == ADMIN_PASSWORD


@app.route("/admin")
def admin():
    if not _auth_ok():
        return Response("Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})
    filas = get_db().execute("SELECT * FROM mensajes ORDER BY id DESC").fetchall()
    return render_template("admin.html", filas=filas, c=CONFIG)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
