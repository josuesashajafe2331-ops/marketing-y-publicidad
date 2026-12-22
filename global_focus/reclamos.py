"""Libro de Reclamaciones virtual (tablas y chats propios, separados de "Consultas")."""
import json
import os
import re
import secrets
import urllib.request
from datetime import date, datetime, timedelta

from datos import CATEGORIAS
from flask import abort, jsonify, redirect, render_template, request, url_for

PLAZO_DIAS = 15          # días hábiles para responder (reclamos y quejas)
DOCUMENTOS = ("DNI", "Carné de extranjería", "Pasaporte", "RUC")


def crear_tablas(ddl, pk, ahora_sql):
    ddl(f"""
    CREATE TABLE IF NOT EXISTS reclamos(
        id {pk},
        token TEXT NOT NULL,
        usuario_id INTEGER NOT NULL DEFAULT 0,
        nombre TEXT NOT NULL,
        doc_tipo TEXT NOT NULL,
        doc_num TEXT NOT NULL,
        domicilio TEXT NOT NULL,
        telefono TEXT NOT NULL,
        correo TEXT NOT NULL,
        apoderado TEXT NOT NULL DEFAULT '',
        bien TEXT NOT NULL,
        monto TEXT NOT NULL DEFAULT '',
        descripcion TEXT NOT NULL,
        tipo TEXT NOT NULL,
        detalle TEXT NOT NULL,
        pedido TEXT NOT NULL,
        respuesta TEXT NOT NULL DEFAULT '',
        respondido TEXT NOT NULL DEFAULT '',
        cerrado TEXT NOT NULL DEFAULT '',
        creado TEXT NOT NULL DEFAULT {ahora_sql}
    );
    CREATE TABLE IF NOT EXISTS chat_reclamos(
        id {pk},
        reclamo_id INTEGER NOT NULL,
        de TEXT NOT NULL,
        texto TEXT NOT NULL,
        creado TEXT NOT NULL DEFAULT {ahora_sql}
    );
    CREATE INDEX IF NOT EXISTS chat_rec ON chat_reclamos(reclamo_id, id)
    """)


def codigo(r):
    return f"R-{r['creado'][:4]}-{r['id']:06d}"


def _pascua(a):
    b, c = divmod(a, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * (a % 19) + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a % 19 + 11 * h + 19 * l) // 433
    n = (h + l - 7 * m + 90) // 25
    return date(a, n, (h + l - 7 * m + 33 * n + 19) % 32)


def _feriado(d):
    """Feriados nacionales del Perú. Revisar si el Gobierno agrega o cambia alguno."""
    fijos = {(1, 1), (5, 1), (6, 7), (6, 29), (7, 23), (7, 28), (7, 29), (8, 6), (8, 30),
             (10, 8), (11, 1), (12, 8), (12, 9), (12, 25)}
    pascua = _pascua(d.year)
    return (d.month, d.day) in fijos or d in (pascua - timedelta(3), pascua - timedelta(2))


def vence(creado):
    d = datetime.strptime(creado[:10], "%Y-%m-%d").date()
    faltan = PLAZO_DIAS
    while faltan:
        d += timedelta(1)
        if d.weekday() < 5 and not _feriado(d):
            faltan -= 1
    return d


def enviar_correo(app, config, para, asunto, texto):
    """Envía por la API web de Brevo (el plan gratis de Render bloquea el correo SMTP).
    Sin BREVO_API_KEY no se envía nada y devuelve False."""
    clave = os.environ.get("BREVO_API_KEY", "").strip()
    if not clave:
        return False
    cuerpo = {
        "sender": {"name": config["empresa"], "email": os.environ.get("CORREO_ENVIO", config["correo"])},
        "to": [{"email": para}],
        "bcc": [{"email": config["correo"]}],
        "subject": asunto,
        "textContent": texto,
    }
    pet = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(cuerpo).encode(),
                                 headers={"api-key": clave, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pet, timeout=8):
            return True
    except Exception as e:                      # el reclamo ya está guardado: solo se registra el fallo
        app.logger.error("No se pudo enviar el correo: %s", e)
        return False


def _texto_hoja(config, r, enlace):
    return "\n".join([
        f"LIBRO DE RECLAMACIONES - Hoja {codigo(r)}",
        f"Proveedor: {config['empresa']}" + (f" - RUC {config['ruc']}" if config.get("ruc") else ""),
        f"Dirección: {config['dir_linea1']}, {config['dir_linea2']}",
        f"Fecha y hora: {r['creado']}", "",
        f"Consumidor: {r['nombre']} ({r['doc_tipo']} {r['doc_num']})",
        f"Domicilio: {r['domicilio']}",
        f"Teléfono: {r['telefono']} - Correo: {r['correo']}",
        "",
        f"Servicio: {r['bien']}", f"Tema: {r['descripcion']}",
        f"Monto reclamado: {('S/ ' + r['monto']) if r['monto'] else '-'}",
        f"Tipo: {r['tipo']}", f"Detalle: {r['detalle']}", "",
        f"Responderemos en un plazo máximo de {PLAZO_DIAS} días hábiles.",
        f"Seguimiento y chat (enlace personal, no lo compartas): {enlace}",
    ])


def registrar(app, config, get_db, usuario, auth_ok, denegar, limite, ahora, error_db):

    def _por_token(token):
        r = get_db().execute("SELECT * FROM reclamos WHERE token=?", (token[:64],)).fetchone()
        if r is None:
            abort(404)
        return r

    def _por_id(rid):
        r = get_db().execute("SELECT * FROM reclamos WHERE id=?", (rid,)).fetchone()
        if r is None:
            abort(404)
        return r

    def _mensajes(rid, desde=0):
        return [dict(f) for f in get_db().execute(
            "SELECT id, de, texto, creado FROM chat_reclamos WHERE reclamo_id=? AND id>? ORDER BY id",
            (rid, desde)).fetchall()]

    def _anotar(rid, de, texto):
        get_db().execute("INSERT INTO chat_reclamos(reclamo_id, de, texto, creado) VALUES(?, ?, ?, ?)",
                         (rid, de, texto, ahora()))

    def _escribir(r, de):
        """Agrega un mensaje al chat (usado por el consumidor y por el asesor)."""
        if r["cerrado"]:
            return jsonify(ok=False, error="Este chat ya fue cerrado.", cerrado=r["cerrado"]), 409
        texto = str((request.get_json(silent=True) or {}).get("texto", "")).strip()[:1000]
        if not texto:
            return jsonify(ok=False, error="Escribe un mensaje."), 400
        if len(_mensajes(r["id"])) >= 200:
            return jsonify(ok=False, error="Esta conversación alcanzó su límite."), 429
        _anotar(r["id"], de, texto)
        get_db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ consumidor (sin cuenta obligatoria)
    @app.route("/libro-de-reclamaciones", methods=["GET", "POST"])
    def libro():
        u = usuario()
        datos, error = {}, ""
        if request.method == "POST":
            largos = {"nombre": 100, "doc_tipo": 30, "doc_num": 20, "domicilio": 200, "telefono": 30,
                      "correo": 120, "bien": 100, "monto": 15, "descripcion": 300,
                      "tipo": 10, "detalle": 1500}
            datos = {k: request.form.get(k, "").strip()[:n] for k, n in largos.items()}
            monto = datos["monto"].replace(",", ".")
            reglas = [
                (len(datos["nombre"]) >= 2, "Escribe tu nombre completo."),
                (datos["doc_tipo"] in DOCUMENTOS and re.fullmatch(r"[A-Za-z0-9-]{6,20}", datos["doc_num"]),
                 "Revisa el tipo y número de documento."),
                (len(datos["domicilio"]) >= 5, "Escribe tu domicilio."),
                (re.fullmatch(r"[+\d][\d\s-]{6,}", datos["telefono"]), "Escribe un teléfono válido."),
                (re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", datos["correo"]), "Escribe un correo válido."),
                (datos["bien"] in dict(CATEGORIAS), "Elige el servicio."),
                (not monto or re.fullmatch(r"\d{1,9}(\.\d{1,2})?", monto), "El monto debe ser un número, por ejemplo 150.50."),
                (datos["descripcion"] in [t for t, _ in dict(CATEGORIAS).get(datos["bien"], [])], "Elige el tema de ese servicio."),
                (datos["tipo"] in ("Reclamo", "Queja"), "Elige si es un reclamo o una queja."),
                (len(datos["detalle"]) >= 10, "Cuéntanos qué pasó (mínimo 10 caracteres)."),
                (request.form.get("acepto"), "Debes confirmar tus datos y aceptar la política de privacidad."),
            ]
            error = next((msg for ok, msg in reglas if not ok), "")
            if not error and limite("reclamo", 5, 3600, quien=f"u{u['id']}" if u else None):
                error = "Se registraron varias hojas desde tu conexión. Espera un momento o escríbenos al correo."
            if not error:
                datos["monto"] = monto
                db = get_db()
                token = secrets.token_urlsafe(24)
                campos = list(largos) + ["pedido", "token", "usuario_id", "creado"]
                valores = [datos[k] for k in largos] + ["", token, u["id"] if u else 0, ahora()]
                try:
                    cur = db.execute(f"INSERT INTO reclamos({', '.join(campos)}) VALUES({', '.join('?' * len(campos))})", valores)
                    rid = cur.lastrowid
                    _anotar(rid, "auto", "Tu hoja quedó registrada. Puedes escribirnos aquí; "
                                         "la respuesta formal aparecerá en esta misma página.")
                    db.commit()
                except error_db as e:
                    db.rollback()
                    app.logger.error("No se pudo guardar el reclamo: %s", e)
                    error = "No pudimos guardar tu hoja. Inténtalo de nuevo en unos segundos."
                else:
                    r = _por_id(rid)
                    enlace = url_for("hoja", token=token, _external=True)
                    enviado = enviar_correo(app, config, r["correo"], f"Hoja de reclamación {codigo(r)}",
                                            _texto_hoja(config, r, enlace))
                    return redirect(url_for("hoja", token=token, correo="1" if enviado else "0"), 303)
        elif u:
            datos = {"nombre": u["nombre"], "correo": u["correo"]}
        mias = []
        if u and u["rol"] != "admin":
            mias = get_db().execute("SELECT id, token, tipo, creado, respuesta FROM reclamos WHERE usuario_id=? ORDER BY id DESC LIMIT 30",
                                    (u["id"],)).fetchall()
        return render_template("reclamos_form.html", c=config, d=datos, error=error, mias=mias,
                               documentos=DOCUMENTOS, codigo=codigo, plazo=PLAZO_DIAS), 400 if error else 200

    @app.get("/libro-de-reclamaciones/hoja/<token>")
    def hoja(token):
        r = _por_token(token)
        return render_template("reclamo_hoja.html", c=config, r=r, cod=codigo(r), vence=vence(r["creado"]),
                               conv=_mensajes(r["id"]), correo_ok=request.args.get("correo"), plazo=PLAZO_DIAS)

    @app.route("/api/reclamos/<token>", methods=["GET", "POST"])
    def reclamo_chat(token):
        r = _por_token(token)
        if request.method == "POST":
            if limite("chat_reclamo", 30, 60):
                return jsonify(ok=False, error="Vas muy rápido. Espera un momento."), 429
            return _escribir(r, "cliente")
        return jsonify(ok=True, mensajes=_mensajes(r["id"], request.args.get("desde", 0, type=int)),
                       cerrado=r["cerrado"], respondido=r["respondido"])

    @app.post("/api/reclamos/<token>/cerrar")
    def reclamo_cerrar(token):
        r = _por_token(token)
        if not r["cerrado"]:
            get_db().execute("UPDATE reclamos SET cerrado='cliente' WHERE id=?", (r["id"],))
            _anotar(r["id"], "auto", "El cliente cerró el chat.")
            get_db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ panel
    @app.get("/admin/reclamaciones")
    def reclamaciones():
        if not auth_ok():
            return denegar()
        db = get_db()
        archivo = 1 if request.args.get("archivadas") else 0
        filas = []
        for f in db.execute("SELECT r.*, (SELECT COUNT(*) FROM chat_reclamos WHERE reclamo_id=r.id) AS n_chat "
                            "FROM reclamos r WHERE r.oculto=? ORDER BY r.id DESC", (archivo,)).fetchall():
            v = vence(f["creado"])
            filas.append(dict({k: f[k] for k in f.keys()}, cod=codigo(f), vence=v.strftime("%d/%m/%Y"),
                              vencido=not f["respuesta"] and ahora()[:10] > v.isoformat()))
        sel, conv = None, []
        abierto = request.args.get("chat", type=int)
        if abierto:
            sel = _por_id(abierto)
            conv = _mensajes(abierto)
        return render_template("reclamos_admin.html", c=config, filas=filas, sel=sel, conv=conv,
                               cod=codigo, usuario=usuario(), archivo=archivo)

    @app.get("/admin/reclamaciones/estado")
    def reclamos_estado():
        if not auth_ok():
            return denegar()
        db = get_db()
        return jsonify(
            total=db.execute("SELECT COUNT(*) FROM reclamos").fetchone()[0],
            cerrados=db.execute("SELECT COUNT(*) FROM reclamos WHERE cerrado<>''").fetchone()[0],
            cliente=db.execute("SELECT COALESCE(MAX(id),0) FROM chat_reclamos WHERE de='cliente'").fetchone()[0])

    @app.get("/admin/reclamaciones/<int:rid>/json")
    def reclamos_json(rid):
        if not auth_ok():
            return denegar()
        r = _por_id(rid)
        return jsonify(ok=True, mensajes=_mensajes(rid, request.args.get("desde", 0, type=int)), cerrado=r["cerrado"])

    @app.post("/admin/reclamaciones/<int:rid>/enviar")
    def reclamos_enviar(rid):
        if not auth_ok():
            return denegar()
        return _escribir(_por_id(rid), "agente")

    @app.post("/admin/reclamaciones/<int:rid>/responder")
    def reclamos_responder(rid):
        """Respuesta formal: se registra una sola vez, queda en la hoja y se envía al correo."""
        if not auth_ok():
            return denegar()
        r = _por_id(rid)
        texto = request.form.get("respuesta", "").strip()[:3000]
        if texto and not r["respuesta"]:
            db = get_db()
            db.execute("UPDATE reclamos SET respuesta=?, respondido=? WHERE id=?", (texto, ahora(), rid))
            _anotar(rid, "auto", "Se registró la respuesta formal a tu hoja. Actualiza la página para verla.")
            db.commit()
            enviado = enviar_correo(app, config, r["correo"], f"Respuesta a tu hoja {codigo(r)}",
                                    f"Hola, {r['nombre']}:\n\n{texto}\n\n{config['empresa']}\n"
                                    + url_for("hoja", token=r["token"], _external=True))
            return redirect(url_for("reclamaciones", chat=rid, correo="1" if enviado else "0"))
        return redirect(url_for("reclamaciones", chat=rid))

    @app.post("/admin/reclamaciones/<int:rid>/cerrar")
    def reclamos_cerrar(rid):
        if not auth_ok():
            return denegar()
        r = _por_id(rid)
        if not r["cerrado"]:
            get_db().execute("UPDATE reclamos SET cerrado='agente' WHERE id=?", (rid,))
            _anotar(rid, "auto", "El asesor cerró el chat. Tu hoja y su respuesta siguen disponibles aquí.")
            get_db().commit()
        return redirect(url_for("reclamaciones", chat=rid))

    @app.post("/admin/reclamaciones/<int:rid>/archivar")
    def reclamos_archivar(rid):
        """Quita de la lista (o devuelve) una hoja con el chat cerrado. No borra nada."""
        if not auth_ok():
            return denegar()
        r = _por_id(rid)
        volver = request.form.get("restaurar") == "1"
        if volver or r["cerrado"]:
            get_db().execute("UPDATE reclamos SET oculto=? WHERE id=?", (0 if volver else 1, rid))
            get_db().commit()
        return redirect(url_for("reclamaciones", archivadas=1) if volver else url_for("reclamaciones"))
