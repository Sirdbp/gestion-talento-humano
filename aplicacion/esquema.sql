CREATE TABLE IF NOT EXISTS usuarios (
  id INTEGER PRIMARY KEY,
  usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nombre TEXT NOT NULL,
  rol TEXT NOT NULL CHECK (rol IN ('jefe','director','analista','administrador','super')),
  clave TEXT NOT NULL,
  sesion INTEGER NOT NULL DEFAULT 1,
  cambiar_clave INTEGER NOT NULL DEFAULT 1,
  activo INTEGER NOT NULL DEFAULT 1,
  fallos INTEGER NOT NULL DEFAULT 0,
  bloqueado_hasta REAL NOT NULL DEFAULT 0,
  correo TEXT NOT NULL DEFAULT ''
);
-- En las tres tablas de gestión: "clave" identifica la fila del Excel, "origen" guarda los
-- valores que traía en la última importación y "fuente" dice de qué hoja y fila salió.
CREATE TABLE IF NOT EXISTS vacantes (
  id INTEGER PRIMARY KEY, clave TEXT NOT NULL UNIQUE, origen TEXT NOT NULL DEFAULT '{}',
  fuente TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  cargo TEXT NOT NULL, fecha_requisicion TEXT NOT NULL DEFAULT '', motivo TEXT NOT NULL DEFAULT '',
  reemplaza TEXT NOT NULL DEFAULT '', fecha_apertura TEXT NOT NULL DEFAULT '',
  estado TEXT NOT NULL DEFAULT 'Vigente', fecha_cierre TEXT NOT NULL DEFAULT '',
  contratado TEXT NOT NULL DEFAULT '', fecha_ingreso TEXT NOT NULL DEFAULT '',
  activo TEXT NOT NULL DEFAULT '', fecha_retiro TEXT NOT NULL DEFAULT '',
  motivo_retiro TEXT NOT NULL DEFAULT '', categoria_retiro TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS candidatos (
  id INTEGER PRIMARY KEY, clave TEXT NOT NULL UNIQUE, origen TEXT NOT NULL DEFAULT '{}',
  fuente TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  cargo TEXT NOT NULL, documento TEXT NOT NULL DEFAULT '', nombre TEXT NOT NULL,
  celular TEXT NOT NULL DEFAULT '', correo TEXT NOT NULL DEFAULT '',
  convocatoria TEXT NOT NULL DEFAULT '', condiciones TEXT NOT NULL DEFAULT '',
  fecha_requisicion TEXT NOT NULL DEFAULT '', fecha_perfilamiento TEXT NOT NULL DEFAULT '',
  fecha_entrevista TEXT NOT NULL DEFAULT '', perfilamiento TEXT NOT NULL DEFAULT '',
  rechazo TEXT NOT NULL DEFAULT '', asistencia TEXT NOT NULL DEFAULT '',
  seleccion TEXT NOT NULL DEFAULT '', desfavorable TEXT NOT NULL DEFAULT '',
  discapacidad TEXT NOT NULL DEFAULT '', observaciones TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS i_cand_doc ON candidatos(documento);
CREATE TABLE IF NOT EXISTS personal (
  id INTEGER PRIMARY KEY, clave TEXT NOT NULL UNIQUE, origen TEXT NOT NULL DEFAULT '{}',
  fuente TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  documento TEXT NOT NULL, nombre TEXT NOT NULL, cargo TEXT NOT NULL DEFAULT '',
  fecha_ingreso TEXT NOT NULL DEFAULT '', celular TEXT NOT NULL DEFAULT '', correo TEXT NOT NULL DEFAULT '',
  servicio TEXT NOT NULL DEFAULT '', subservicio TEXT NOT NULL DEFAULT '', contrato TEXT NOT NULL DEFAULT '',
  tipo TEXT NOT NULL DEFAULT '', observaciones TEXT NOT NULL DEFAULT '',
  analista_id INTEGER REFERENCES usuarios(id)
);
CREATE INDEX IF NOT EXISTS i_pers_doc ON personal(documento);
CREATE TABLE IF NOT EXISTS requisitos (
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL UNIQUE, orden INTEGER NOT NULL,
  fecha TEXT NOT NULL DEFAULT '' CHECK (fecha IN ('', 'vence', 'realizado'))
);
CREATE TABLE IF NOT EXISTS expediente (
  personal_id INTEGER NOT NULL REFERENCES personal(id),
  requisito_id INTEGER NOT NULL REFERENCES requisitos(id),
  estado TEXT NOT NULL DEFAULT '', fecha TEXT NOT NULL DEFAULT '', nota TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (personal_id, requisito_id)
);
CREATE TABLE IF NOT EXISTS archivos (
  id INTEGER PRIMARY KEY, entidad TEXT NOT NULL CHECK (entidad IN ('candidato','personal')),
  entidad_id INTEGER NOT NULL, tipo TEXT NOT NULL, nombre TEXT NOT NULL, archivo TEXT NOT NULL,
  subido TEXT NOT NULL, usuario_id INTEGER NOT NULL REFERENCES usuarios(id), anulado INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS i_arch ON archivos(entidad, entidad_id);
CREATE TABLE IF NOT EXISTS importaciones (
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, tipo TEXT NOT NULL, archivo TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente', resumen TEXT NOT NULL DEFAULT '', avisos TEXT NOT NULL DEFAULT '[]',
  fecha TEXT NOT NULL, usuario_id INTEGER NOT NULL REFERENCES usuarios(id)
);
-- "datos" es la foto de las cifras al crear el informe; no cambia después.
CREATE TABLE IF NOT EXISTS informes (
  id INTEGER PRIMARY KEY, tipo TEXT NOT NULL CHECK (tipo IN ('gerencial','operativo')), titulo TEXT NOT NULL,
  comentario TEXT NOT NULL DEFAULT '', datos TEXT NOT NULL, creado TEXT NOT NULL, autor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rutinas (
  id INTEGER PRIMARY KEY, tarea TEXT NOT NULL, frecuencia TEXT NOT NULL, activa INTEGER NOT NULL DEFAULT 1,
  proxima TEXT NOT NULL, ultima TEXT NOT NULL DEFAULT '', resultado TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS auditoria (
  id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, usuario TEXT NOT NULL, accion TEXT NOT NULL,
  detalle TEXT NOT NULL DEFAULT '', entidad TEXT NOT NULL DEFAULT '', entidad_id INTEGER
);
CREATE INDEX IF NOT EXISTS i_aud ON auditoria(entidad, entidad_id);
-- Un compromiso es un documento vencido, pendiente o por revisar. Desde que aparece tiene un mes calendario.
CREATE TABLE IF NOT EXISTS plazos (
  personal_id INTEGER NOT NULL REFERENCES personal(id), requisito_id INTEGER NOT NULL REFERENCES requisitos(id),
  creado TEXT NOT NULL, limite TEXT NOT NULL, cerrado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (personal_id, requisito_id)
);
-- Una fila por alerta (faltan 15 días, faltan 8 y día del plazo), para no repetirla.
CREATE TABLE IF NOT EXISTS avisos (
  personal_id INTEGER NOT NULL, requisito_id INTEGER NOT NULL, limite TEXT NOT NULL, hito INTEGER NOT NULL,
  fecha TEXT NOT NULL, correo TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (personal_id, requisito_id, limite, hito)
);
