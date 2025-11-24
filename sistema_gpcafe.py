import sqlite3
import customtkinter as ctk
from tkinter import ttk
from datetime import datetime, timedelta
from tkinter import messagebox
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
import math

# ==============================================================================
# 1. CONFIGURACIÓN DE LA BASE DE DATOS Y FUNCIONES BÁSICAS
# ==============================================================================

DB_NAME = 'cafeteria.db'
IVA_RATE = 0.16 # IVA del 16% en México

def crear_conexion(db_file):
    """Establece una conexión a la base de datos SQLite."""
    conn = None
    try:
        conn = sqlite3.connect(db_file)
        # CLAVE: Activar la integridad referencial (claves foráneas)
        conn.execute("PRAGMA foreign_keys = ON") 
        return conn
    except sqlite3.Error as e:
        print(f"Error al conectar con SQLite: {e}")
        return None
def inicializar_base_datos():
    """Crea la BD y las tablas esenciales si no existen."""
    conn = crear_conexion(DB_NAME)
    if conn:
        try:
            cursor = conn.cursor()

            # 1. Tabla de Productos (Registro y Control del Stock de productos)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS productos (
                    id INTEGER PRIMARY KEY,
                    nombre TEXT NOT NULL,
                    descripcion TEXT,
                    precio REAL NOT NULL,
                    stock INTEGER NOT NULL,
                    categoria TEXT
                );
            """)

            # 2. Tabla de Empleados (Registro de empleados, Control de turnos)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS empleados (
                    id INTEGER PRIMARY KEY,
                    nombre TEXT NOT NULL,
                    turno TEXT,
                    contrasena TEXT NOT NULL
                );
            """)

            # 3. Tabla de Ventas (Cabecera)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS ventas (
                    id INTEGER PRIMARY KEY,
                    fecha_hora TEXT NOT NULL,
                    total REAL NOT NULL,
                    tipo_pago TEXT NOT NULL,
                    empleado_id INTEGER,
                    cliente_lealtad_id INTEGER,
                    FOREIGN KEY (empleado_id) REFERENCES empleados(id) ON DELETE SET NULL
                );
            """)

            # 4. Tabla Detalle de Venta
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS detalle_venta (
                    id INTEGER PRIMARY KEY,
                    venta_id INTEGER NOT NULL,
                    producto_id INTEGER NOT NULL,
                    cantidad INTEGER NOT NULL,
                    precio_unitario REAL NOT NULL,
                    FOREIGN KEY (venta_id) REFERENCES ventas(id),
                    FOREIGN KEY (producto_id) REFERENCES productos(id)
                );
            """)
            # 6. Tabla de Promociones (para ofertas por fecha o cupón) <--- AÑADIDO
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS promociones (
                    id INTEGER PRIMARY KEY,
                    codigo TEXT NOT NULL UNIQUE,
                    nombre TEXT NOT NULL,
                    tipo TEXT NOT NULL,      -- 'PORCENTAJE', 'MONTO_FIJO'
                    valor REAL DEFAULT 0.0,  -- 0.15 para 15%, 5.00 para $5 pesos
                    activo INTEGER DEFAULT 1
                );
            """)
            
            # Insertar promoción de ejemplo
            if cursor.execute("SELECT COUNT(*) FROM promociones").fetchone()[0] == 0:
                cursor.execute("INSERT INTO promociones (id, codigo, nombre, tipo, valor, activo) VALUES (1, 'GRADUADO15', '15% OFF Graduado', 'PORCENTAJE', 0.15, 1)")
                cursor.execute("INSERT INTO promociones (id, codigo, nombre, tipo, valor, activo) VALUES (2, 'MADRE50', '50% OFF Día de la Madre', 'PORCENTAJE', 0.50, 1)")
                cursor.execute("INSERT INTO promociones (id, codigo, nombre, tipo, valor, activo) VALUES (3, 'POSTRE10', 'Descuento $10 postres', 'MONTO_FIJO', 10.00, 1)")
                print("Promociones de prueba insertadas.")

            conn.commit()
            print(f"Base de datos {DB_NAME} y tablas verificadas/creadas.")

        except sqlite3.Error as e:
            print(f"Error al crear las tablas: {e}")
        finally:
            conn.close()


def numero_a_letras(num):
    """Convierte un número flotante (decimal) a su valor en letras (pesos y centavos)."""
    
    UNIDADES = ['CERO', 'UNO', 'DOS', 'TRES', 'CUATRO', 'CINCO', 'SEIS', 'SIETE', 'OCHO', 'NUEVE']
    DECENAS = ['', 'DIEZ', 'VEINTE', 'TREINTA', 'CUARENTA', 'CINCUENTA', 'SESENTA', 'SETENTA', 'OCHENTA', 'NOVENTA']
    DECENAS_IRREGULARES = ['DIEZ', 'ONCE', 'DOCE', 'TRECE', 'CATORCE', 'QUINCE', 'DIECISÉIS', 'DIECISIETE', 'DIECIOCHO', 'DIECINUEVE']
    CENTENAS = ['', 'CIENTO', 'DOSCIENTOS', 'TRESCIENTOS', 'CUATROCIENTOS', 'QUINIENTOS', 'SEISCIENTOS', 'SETECIENTOS', 'OCHOCIENTOS', 'NOVECIENTOS']
    
    def convertir_parte(n):
        if n == 0: return ''
        if n < 10: return UNIDADES[n]
        if n < 20: return DECENAS_IRREGULARES[n - 10]
        if n < 30:
            if n % 10 == 0: return DECENAS[2]
            return DECENAS[2] + ' Y ' + UNIDADES[n % 10]
        if n < 100:
            if n % 10 == 0: return DECENAS[n // 10]
            return DECENAS[n // 10] + ' Y ' + UNIDADES[n % 10]
        if n == 100: return 'CIEN'
        if n < 1000:
            return CENTENAS[n // 100] + (' ' + convertir_parte(n % 100) if n % 100 != 0 else '')
        
        return "VALOR FUERA DE RANGO"

    try:
        if num < 0 or num >= 10000:
            return "VALOR FUERA DE RANGO"

        pesos = math.floor(num)
        centavos = int(round((num - pesos) * 100))

        parte_entera = convertir_parte(pesos).replace(" UNO ", " UN ").strip()
        
        if not parte_entera: parte_entera = UNIDADES[0] 
        
        return f"{parte_entera} PESOS {centavos:02d}/100 M.N."

    except Exception:
        return "ERROR DE CONVERSIÓN"


# ==============================================================================
# 2. GESTORES DE LÓGICA DE NEGOCIO (Controladores)
# ==============================================================================
class GestorPromociones:
    """Clase para manejar la administración y aplicación de cupones."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def obtener_promociones_admin(self):
        """Retorna todas las promociones para la vista administrativa."""
        conn = self.__conectar()
        if conn is None: return []

        sql = "SELECT id, codigo, nombre, tipo, valor FROM promociones ORDER BY id"
        try:
            cursor = conn.execute(sql)
            return cursor.fetchall()
        except sqlite3.Error as e:
            messagebox.showerror("Error DB", f"Error al obtener promociones: {e}")
            return []
        finally:
            conn.close()

    def agregar_promocion(self, codigo, nombre, tipo, valor):
        """Registra un nuevo cupón."""
        conn = self.__conectar()
        if conn is None: return False

        sql = "INSERT INTO promociones (codigo, nombre, tipo, valor, activo) VALUES (?, ?, ?, ?, 1)"
        try:
            conn.execute(sql, (codigo, nombre, tipo, valor))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "El código de promoción ya existe.")
            return False
        except sqlite3.Error as e:
            messagebox.showerror("Error DB", f"No se pudo agregar la promoción: {e}")
            return False
        finally:
            conn.close()

    def obtener_promocion_activa(self, codigo):
        """Busca una promoción activa por su código para aplicación en TPV."""
        conn = self.__conectar()
        if conn is None: return None

        # Para simplificar, no usamos las fechas de inicio/fin, solo el código y el estado activo.
        sql = "SELECT nombre, tipo, valor FROM promociones WHERE codigo = ? AND activo = 1"
        try:
            cursor = conn.execute(sql, (codigo,))
            promo = cursor.fetchone()
            
            if promo:
                return {'nombre': promo[0], 'tipo': promo[1], 'valor': promo[2]}
            return None
        except sqlite3.Error as e:
            print(f"Error al buscar promoción: {e}")
            return None
        finally:
            conn.close()
            
class GestorEmpleados:
    """Clase para manejar las operaciones relacionadas con empleados, autenticación, y gestión CRUD."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    # --- Lógica de Autenticación y Sesión ---
    def autenticar_empleado(self, empleado_id, contrasena):
        """Verifica si el ID y la contraseña coinciden en la base de datos."""
        conn = self.__conectar()
        if conn is None: return None

        sql = "SELECT id, nombre FROM empleados WHERE id = ? AND contrasena = ?"
        try:
            cursor = conn.execute(sql, (empleado_id, contrasena))
            empleado = cursor.fetchone()
            if empleado:
                return {'id': empleado[0], 'nombre': empleado[1]}
            return None
        except sqlite3.Error as e:
            print(f"Error de autenticación: {e}")
            return None
        finally:
            conn.close()
    
    # --- Lógica de Gestión (CRUD) ---
    def obtener_empleados(self):
        """Retorna todos los empleados (ID, Nombre, Turno)."""
        conn = self.__conectar()
        if conn is None: return []

        sql = "SELECT id, nombre, turno FROM empleados ORDER BY id"
        try:
            cursor = conn.execute(sql)
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener empleados: {e}")
            return []
        finally:
            conn.close()

    def agregar_empleado(self, nombre, turno, contrasena):
        """Da de alta (registra) un nuevo empleado."""
        conn = self.__conectar()
        if conn is None: return False

        sql = "INSERT INTO empleados (nombre, turno, contrasena) VALUES (?, ?, ?)"
        try:
            conn.execute(sql, (nombre, turno, contrasena))
            conn.commit()
            return True
        except sqlite3.Error as e:
            print(f"Error al agregar empleado: {e}")
            messagebox.showerror("Error DB", f"No se pudo agregar al empleado: {e}")
            return False
        finally:
            conn.close()

    def eliminar_empleado(self, empleado_id):
        """Da de baja (elimina) un empleado por su ID, preservando sus ventas."""
        conn = self.__conectar()
        if conn is None: return False

        if empleado_id == 1:
            messagebox.showwarning("Prohibido", "No se puede eliminar el ID 1 (Administrador principal) por seguridad.")
            return False

        try:
            conn.execute("BEGIN TRANSACTION")

            sql_update_ventas = "UPDATE ventas SET empleado_id = NULL WHERE empleado_id = ?"
            conn.execute(sql_update_ventas, (empleado_id,))
            
            sql_delete_empleado = "DELETE FROM empleados WHERE id = ?"
            cursor = conn.execute(sql_delete_empleado, (empleado_id,))
            
            if cursor.rowcount == 0:
                conn.rollback()
                messagebox.showerror("Error", "Empleado no encontrado.")
                return False

            conn.commit()
            return True
            
        except sqlite3.Error as e:
            conn.rollback()
            print(f"Error al eliminar empleado: {e}")
            messagebox.showerror("Error DB", f"Error al eliminar: {e}")
            return False
        finally:
            conn.close()
            
    def actualizar_turno(self, empleado_id, nuevo_turno):
        """Edita el turno de un empleado."""
        conn = self.__conectar()
        if conn is None: return False

        sql = "UPDATE empleados SET turno = ? WHERE id = ?"
        try:
            cursor = conn.execute(sql, (nuevo_turno, empleado_id))
            conn.commit()
            if cursor.rowcount > 0:
                return True
            else:
                messagebox.showerror("Error", "Empleado no encontrado para actualizar turno.")
                return False
        except sqlite3.Error as e:
            print(f"Error al actualizar turno: {e}")
            messagebox.showerror("Error DB", f"Error al actualizar: {e}")
            return False
        finally:
            conn.close()

class GestorClientes:
    """Clase para manejar el registro y consulta de clientes por lealtad."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def obtener_clientes(self):
        """Retorna todos los clientes (ID, Nombre, Teléfono, Cumpleaños)."""
        conn = self.__conectar()
        if conn is None: return []

        sql = "SELECT id, nombre, telefono, fecha_nacimiento FROM clientes ORDER BY id"
        try:
            cursor = conn.execute(sql)
            return cursor.fetchall()
        except sqlite3.Error as e:
            messagebox.showerror("Error DB", f"Error al obtener clientes: {e}")
            return []
        finally:
            conn.close()

    def agregar_cliente(self, nombre, telefono, email, fecha_nacimiento):
        """Registra un nuevo cliente para el programa de lealtad."""
        conn = self.__conectar()
        if conn is None: return False

        sql = "INSERT INTO clientes (nombre, telefono, email, fecha_nacimiento) VALUES (?, ?, ?, ?)"
        try:
            conn.execute(sql, (nombre, telefono, email, fecha_nacimiento))
            conn.commit()
            return True
        except sqlite3.Error as e:
            messagebox.showerror("Error DB", f"No se pudo agregar al cliente: {e}")
            return False
        finally:
            conn.close()
            
    def buscar_cliente_por_nombre(self, nombre_busqueda):
        """Busca un cliente por nombre (parcial e insensible a mayúsculas/minúsculas).
           Retorna el diccionario de un cliente o None."""
        conn = self.__conectar()
        if conn is None: return None

        # Buscamos solo el primer match
        sql = "SELECT id, nombre, fecha_nacimiento FROM clientes WHERE LOWER(nombre) LIKE ? LIMIT 1"
        try:
            cursor = conn.execute(sql, ('%' + nombre_busqueda.lower() + '%',))
            cliente = cursor.fetchone()

            if not cliente: return None
            
            cliente_info = {'id': cliente[0], 'nombre': cliente[1], 'descuento_cumple': False}
            fecha_nacimiento_str = cliente[2]
            
            if fecha_nacimiento_str:
                # Lógica para verificar si hoy es su cumpleaños
                hoy = datetime.now().strftime("%m-%d")
                cumple_mes_dia = fecha_nacimiento_str[5:10]
                
                if hoy == cumple_mes_dia:
                    cliente_info['descuento_cumple'] = True
            
            return cliente_info # <--- Retornamos el DICCIONARIO DIRECTAMENTE
            
        except sqlite3.Error as e:
            messagebox.showerror("Error DB", f"Error al buscar cliente: {e}")
            return None
        finally:
            conn.close()
            
class GestorProductos:
    """Maneja las operaciones CRUD en la tabla 'productos'."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def agregar_producto(self, nombre, descripcion, precio, stock, categoria):
        """Inserta un nuevo producto."""
        conn = self.__conectar()
        if conn is None: return False

        sql = """INSERT INTO productos (nombre, descripcion, precio, stock, categoria)
                 VALUES (?, ?, ?, ?, ?)"""
        try:
            conn.execute(sql, (nombre, descripcion, precio, stock, categoria))
            conn.commit()
            return True
        except sqlite3.Error as e:
            print(f"Error al agregar producto: {e}")
            return False
        finally:
            conn.close()

    def obtener_productos(self):
        """Retorna todos los productos."""
        conn = self.__conectar()
        if conn is None: return []

        sql = "SELECT id, nombre, descripcion, precio, stock, categoria FROM productos ORDER BY id" 
        try:
            cursor = conn.cursor()
            cursor.execute(sql)
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener productos: {e}")
            return []
        finally:
            conn.close()

    def actualizar_stock(self, producto_id, cantidad_cambio):
        """Ajusta el stock (positivo para entrada/recarga, negativo para salida/venta)."""
        conn = self.__conectar()
        if conn is None: return False

        try:
            cursor = conn.execute("SELECT stock FROM productos WHERE id = ?", (producto_id,))
            stock_info = cursor.fetchone()
            if stock_info is None:
                messagebox.showerror("Error de Stock", f"Producto ID {producto_id} no encontrado.")
                return False

            stock_actual = stock_info[0]

            if stock_actual + cantidad_cambio < 0:
                 print(f"Error: Stock insuficiente para producto ID {producto_id}. Stock actual: {stock_actual}")
                 return False

            sql = "UPDATE productos SET stock = stock + ? WHERE id = ?"
            conn.execute(sql, (cantidad_cambio, producto_id))
            conn.commit()
            return True
        except sqlite3.Error as e:
            print(f"Error al actualizar stock: {e}")
            return False
        except Exception as e:
             print(f"Error: {e}")
             return False
        finally:
            conn.close()
            
    def eliminar_producto_db(self, producto_id):
        """Elimina un producto si no tiene ventas registradas (Integridad)."""
        conn = crear_conexion(DB_NAME)
        if conn is None: return False
        
        try:
            # 1. Verificar si hay ventas con este producto
            cursor = conn.execute("SELECT COUNT(*) FROM detalle_venta WHERE producto_id = ?", (producto_id,))
            if cursor.fetchone()[0] > 0:
                messagebox.showwarning("Restricción", "No se puede eliminar este producto porque ya tiene ventas registradas.")
                return False
                
            # 2. Eliminar el producto si no hay ventas
            sql = "DELETE FROM productos WHERE id = ?"
            cursor = conn.execute(sql, (producto_id,))
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Error al eliminar producto: {e}")
            return False
        finally:
            conn.close()
            
    def editar_descripcion(self, producto_id, nueva_descripcion):
        """Edita la descripción de un producto existente."""
        conn = self.__conectar()
        if conn is None: return False

        sql = "UPDATE productos SET descripcion = ? WHERE id = ?"
        try:
            cursor = conn.execute(sql, (nueva_descripcion, producto_id))
            conn.commit()
            if cursor.rowcount > 0:
                return True
            else:
                messagebox.showerror("Error", "Producto no encontrado para actualizar descripción.")
                return False
        except sqlite3.Error as e:
            print(f"Error al editar descripción: {e}")
            return False
        finally:
            conn.close()


class GestorVentas:
    """Maneja el registro de ventas y la actualización de stock."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def registrar_venta(self, lista_productos_vendidos, tipo_pago, empleado_id):
        """Registra una venta completa (cabecera y detalle) y actualiza el stock."""
        conn = crear_conexion(DB_NAME)
        if conn is None: return False

        try:
            conn.execute("BEGIN TRANSACTION")

            total_venta = 0
            gestor_productos = GestorProductos(self.db_name)

            for prod_id, cantidad, precio_unitario in lista_productos_vendidos:
                total_venta += cantidad * precio_unitario
                
                if not gestor_productos.actualizar_stock(prod_id, -cantidad):
                    raise Exception(f"Stock insuficiente para Producto ID {prod_id}.")

            # 2. Registrar la Cabecera de la Venta (tabla 'ventas')
            fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            sql_venta = """INSERT INTO ventas (fecha_hora, total, tipo_pago, empleado_id)
                           VALUES (?, ?, ?, ?)"""
            cursor = conn.execute(sql_venta, (fecha_hora, total_venta, tipo_pago, empleado_id))
            venta_id = cursor.lastrowid

            # 3. Registrar el Detalle de la Venta (tabla 'detalle_venta')
            for prod_id, cantidad, precio_unitario in lista_productos_vendidos:
                sql_detalle = """INSERT INTO detalle_venta (venta_id, producto_id, cantidad, precio_unitario)
                                 VALUES (?, ?, ?, ?)"""
                conn.execute(sql_detalle, (venta_id, prod_id, cantidad, precio_unitario))

            conn.commit()
            return True, venta_id

        except Exception as e:
            conn.rollback() 
            print(f"Error al registrar la venta: {e}")
            return False, None
        finally:
            conn.close()
            
    def obtener_detalle_venta(self, venta_id):
        """Obtiene todos los detalles para generar una factura."""
        conn = self.__conectar()
        if conn is None: return None

        sql = """
            SELECT v.fecha_hora, v.total, v.tipo_pago, e.nombre,
                   dv.cantidad, dv.precio_unitario, p.nombre, p.descripcion
            FROM ventas v
            JOIN detalle_venta dv ON v.id = dv.venta_id
            LEFT JOIN empleados e ON v.empleado_id = e.id
            JOIN productos p ON dv.producto_id = p.id
            WHERE v.id = ?
        """
        try:
            cursor = conn.execute(sql, (venta_id,))
            resultados = cursor.fetchall()
            
            if not resultados:
                return None
            
            # Agrupar los datos de la venta y el detalle
            venta_data = {
                'id': venta_id,
                'fecha_hora': resultados[0][0],
                'total': resultados[0][1],
                'tipo_pago': resultados[0][2],
                'empleado': resultados[0][3],
                'detalles': []
            }
            
            for row in resultados:
                venta_data['detalles'].append({
                    'cantidad': row[4],
                    'precio_unitario': row[5],
                    'producto_nombre': row[6],
                    'descripcion': row[7]
                })
                
            return venta_data
            
        except sqlite3.Error as e:
            print(f"Error al obtener detalle de venta: {e}")
            return None
        finally:
            conn.close()

    def generar_factura_pdf(self, venta_id, nombre_cliente="Público General", rfc_cliente="XAXX010101000"):
        """Genera un archivo PDF de factura (Comprobante Fiscal) con ajuste de formato."""
        
        venta_data = self.obtener_detalle_venta(venta_id)
        if not venta_data:
            messagebox.showerror("Error", f"No se encontró el detalle para la Venta ID {venta_id}.")
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"Factura_Venta_{venta_id}_{timestamp}.pdf"
        
        try:
            doc = SimpleDocTemplate(filename, pagesize=letter, 
                                    leftMargin=0.5*inch, rightMargin=0.5*inch, 
                                    topMargin=0.5*inch, bottomMargin=0.5*inch)
            styles = getSampleStyleSheet()
            elementos = []
            
            # --- CÁLCULOS FISCALES Y DE VENCIMIENTO ---
            total_bruto = venta_data['total']
            subtotal_base = total_bruto / (1 + IVA_RATE)
            iva_calculado = total_bruto - subtotal_base
            
            fecha_venta = datetime.strptime(venta_data['fecha_hora'], "%Y-%m-%d %H:%M:%S")
            fecha_vencimiento = fecha_venta + timedelta(days=30)
            
            valor_letras = numero_a_letras(total_bruto).upper()
            
            # --- Configuración de Estilos ---
            styles.add(ParagraphStyle(name='FacturaTitle', fontSize=18, fontName='Helvetica-Bold', alignment=1))
            styles.add(ParagraphStyle(name='FacturaHeader', fontSize=10, alignment=2))
            styles.add(ParagraphStyle(name='FacturaDetail', fontSize=10, alignment=0))
            styles.add(ParagraphStyle(name='FacturaTotal', fontSize=12, fontName='Helvetica-Bold', alignment=2))
            
            # --- 1. Encabezado General (Emisor y Número de Factura) ---
            
            emisor_data = [
                [Paragraph("<b>CAFETERÍA GPCafé</b>", styles['FacturaTitle']),
                 Paragraph(f"<b>NOTA DE VENTA No. {venta_id}</b>", styles['FacturaHeader'])],
                [Paragraph("Dirección: Av. Ejemplo #123, Col. Centro, México", styles['FacturaDetail']), ''],
                [Paragraph("RFC: GPC123456ABC | Tel: 55-5555-5555", styles['FacturaDetail']), ''],
            ]
            
            t_emisor = Table(emisor_data, colWidths=[4 * inch, 3.5 * inch])
            t_emisor.setStyle(TableStyle([
                ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LINEBELOW', (0, 0), (-1, 0), 1, colors.black),
                ('LINEAFTER', (0, 0), (0, -1), 1, colors.black),
            ]))
            elementos.append(t_emisor)
            elementos.append(Spacer(1, 0.2 * inch))

            # --- 2. Información del Cliente y Fechas ---
            fecha_local_str = fecha_venta.strftime("%d/%m/%Y %H:%M:%S")
            fecha_vencimiento_str = fecha_vencimiento.strftime("%d/%m/%Y")
            
            cliente_data = [
                [Paragraph("<b>CLIENTE:</b>", styles['FacturaDetail']), Paragraph(nombre_cliente, styles['FacturaDetail']), Paragraph("Fecha de Emisión:", styles['FacturaDetail']), Paragraph(fecha_local_str, styles['FacturaDetail'])],
                [Paragraph("<b>RFC:</b>", styles['FacturaDetail']), Paragraph(rfc_cliente, styles['FacturaDetail']), Paragraph("Vencimiento:", styles['FacturaDetail']), Paragraph(fecha_vencimiento_str, styles['FacturaDetail'])],
                [Paragraph("<b>EMPLEADO:</b>", styles['FacturaDetail']), Paragraph(venta_data['empleado'] or 'Baja', styles['FacturaDetail']), Paragraph("Tipo Pago:", styles['FacturaDetail']), Paragraph(venta_data['tipo_pago'], styles['FacturaDetail'])],
            ]
            
            t_cliente = Table(cliente_data, colWidths=[1.1*inch, 2.9*inch, 1.2*inch, 2.8*inch])
            t_cliente.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ]))
            elementos.append(t_cliente)
            elementos.append(Spacer(1, 0.2 * inch))
            
            # --- 3. Detalle de Productos (Tabla Principal) ---
            
            detalle_tabla = [["ÍTEM", "DESCRIPCIÓN", "CANTIDAD", "VR. UNITARIO", "VR. TOTAL"]]
            
            for index, item in enumerate(venta_data['detalles']):
                subtotal_item = item['cantidad'] * item['precio_unitario']
                descripcion_producto = f"{item['producto_nombre']} ({item['descripcion']})"
                
                detalle_tabla.append([
                    str(index + 1),
                    Paragraph(descripcion_producto, styles['FacturaDetail']),
                    str(item['cantidad']),
                    f"${item['precio_unitario']:.2f}",
                    f"${subtotal_item:.2f}"
                ])

            # ColWidths ajustados para evitar encimado (Descripción 4.0 pulgadas)
            t_detalle = Table(detalle_tabla, colWidths=[0.5*inch, 4.0*inch, 0.7*inch, 1.3*inch, 1.5*inch])
            t_detalle.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.darkcyan),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'RIGHT'),
                ('ALIGN', (0, 0), (1, -1), 'LEFT'), 
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                ('LEFTPADDING', (1, 1), (1, -1), 6), 
            ]))
            elementos.append(t_detalle)
            elementos.append(Spacer(1, 0.2 * inch))
            
            # --- 4. Valor en Letras y Resumen Final (Alineación) ---
            
            # Tabla de Resumen Fiscal (derecha)
            resumen_data = [
                [Paragraph("Total Bruto:", styles['FacturaDetail']), f"${subtotal_base:.2f}"],
                [Paragraph(f"IVA {int(IVA_RATE*100)}%:", styles['FacturaDetail']), f"${iva_calculado:.2f}"],
                [Paragraph("<b>TOTAL:</b>", styles['FacturaTotal']), Paragraph(f"<b>${total_bruto:.2f}</b>", styles['FacturaTotal'])],
            ]
            
            # La tabla de resumen fiscal solo ocupa 3 pulgadas
            t_resumen = Table(resumen_data, colWidths=[1.5*inch, 1.5*inch])
            t_resumen.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'RIGHT'),
                ('FONTNAME', (0, 2), (-1, 2), 'Helvetica-Bold'),
                ('BACKGROUND', (0, 2), (-1, 2), colors.lightgreen),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))

            # Datos para Valor en Letras (izquierda)
            letras_data = [
                [Paragraph("<b>Valor en Letras:</b>", styles['FacturaDetail'])],
                [Paragraph(valor_letras, styles['FacturaDetail'])],
                [Paragraph(f"Periodo de Vencimiento: {fecha_vencimiento_str}", styles['FacturaDetail'])],
            ]
            t_letras = Table(letras_data, colWidths=[4.0*inch])
            t_letras.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))

            
            # Contenedor para alinear ambas tablas (4.5 pulgadas + 3.5 pulgadas = 8 pulgadas)
            contenedor_data = [
                [t_letras, t_resumen]
            ]
            t_contenedor = Table(contenedor_data, colWidths=[4.5*inch, 3.5*inch], hAlign='LEFT')
            t_contenedor.setStyle(TableStyle([
                 ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                 ('LEFTPADDING', (0, 0), (-1, -1), 0),
                 ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ]))
            
            elementos.append(t_contenedor)
            elementos.append(Spacer(1, 0.4 * inch))
            
            # Pie de Página (CFDI Simulado)
            elementos.append(Paragraph("<i>Este documento es una representación impresa de una Nota de Venta (CFDI Simulado)</i>", styles['FacturaDetail']))


            doc.build(elementos)
            messagebox.showinfo("Facturación Exitosa", f"Factura generada: {filename}")
            
        except Exception as e:
            messagebox.showerror("Error de Facturación", f"No se pudo generar la factura PDF. Error: {e}")


class GestorReportes:
    """Clase para generar reportes de ventas (diarias - semanales)."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def obtener_resumen_ventas(self, fecha_inicio, fecha_fin):
        """Calcula el resumen de ventas para un rango de fechas."""
        conn = self.__conectar()
        if conn is None: return None

        reporte = {
            'total_general': 0.0,
            'total_efectivo': 0.0,
            'total_tarjeta': 0.0,
            'ventas_detalle': []
        }

        sql_resumen = """
            SELECT SUM(total),
                   SUM(CASE WHEN tipo_pago = 'Efectivo' THEN total ELSE 0 END),
                   SUM(CASE WHEN tipo_pago = 'Tarjeta' THEN total ELSE 0 END)
            FROM ventas
            WHERE fecha_hora BETWEEN ? AND ?
        """
        
        sql_detalle = """
            SELECT v.id, v.fecha_hora, v.total, v.tipo_pago, 
                   COALESCE(e.nombre, 'Baja') AS empleado_nombre
            FROM ventas v
            LEFT JOIN empleados e ON v.empleado_id = e.id
            WHERE v.fecha_hora BETWEEN ? AND ?
            ORDER BY v.fecha_hora DESC
        """

        try:
            cursor_resumen = conn.execute(sql_resumen, (fecha_inicio, fecha_fin))
            res = cursor_resumen.fetchone()
            
            if res and res[0] is not None:
                reporte['total_general'] = res[0]
                reporte['total_efectivo'] = res[1]
                reporte['total_tarjeta'] = res[2]

            cursor_detalle = conn.execute(sql_detalle, (fecha_inicio, fecha_fin))
            reporte['ventas_detalle'] = cursor_detalle.fetchall()

            return reporte

        except sqlite3.Error as e:
            print(f"Error al generar reporte: {e}")
            return None
        finally:
            conn.close()

    def obtener_productos_vendidos(self, fecha_inicio, fecha_fin):
        """Calcula los productos más vendidos en un rango de fechas."""
        conn = self.__conectar()
        if conn is None: return []

        sql = """
            SELECT p.nombre, SUM(dv.cantidad) AS total_vendido, SUM(dv.cantidad * dv.precio_unitario) AS ingresos
            FROM detalle_venta dv
            JOIN ventas v ON dv.venta_id = v.id
            JOIN productos p ON dv.producto_id = p.id
            WHERE v.fecha_hora BETWEEN ? AND ?
            GROUP BY p.nombre
            ORDER BY total_vendido DESC
        """
        try:
            cursor = conn.execute(sql, (fecha_inicio, fecha_fin))
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener productos vendidos: {e}")
            return []
        finally:
            conn.close()

    def generar_pdf(self, reporte_data, productos_data, fecha_inicio, fecha_fin):
        """Genera un archivo PDF con el resumen del reporte (conserva todos los reportes)."""
        
        timestamp = datetime.now().strftime("%H%M%S")
        filename = f"Reporte_Ventas_{fecha_inicio[:10]}_a_{fecha_fin[:10]}_{timestamp}.pdf"
        
        try:
            doc = SimpleDocTemplate(filename, pagesize=letter)
            styles = getSampleStyleSheet()
            elementos = []

            elementos.append(Paragraph("<b>REPORTE DE VENTAS - GPCafé</b>", styles['Title']))
            elementos.append(Paragraph(f"Periodo: {fecha_inicio[:10]} al {fecha_fin[:10]}", styles['h2']))
            elementos.append(Paragraph("<br/>", styles['Normal']))

            # Resumen General
            elementos.append(Paragraph("<b>RESUMEN FINANCIERO</b>", styles['h3']))
            resumen_data = [
                ["Total General", f"${reporte_data['total_general']:.2f}"],
                ["Ventas en Efectivo", f"${reporte_data['total_efectivo']:.2f}"],
                ["Ventas con Tarjeta", f"${reporte_data['total_tarjeta']:.2f}"]
            ]
            t_resumen = Table(resumen_data, colWidths=[150, 100])
            t_resumen.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_resumen)
            elementos.append(Paragraph("<br/>", styles['Normal']))

            # Productos Más Vendidos
            elementos.append(Paragraph("<b>PRODUCTOS MÁS VENDIDOS (Unidades e Ingresos)</b>", styles['h3']))
            productos_tabla = [["Producto", "Cantidad Vendida", "Ingresos Totales"]]
            for nombre, cantidad, ingresos in productos_data:
                productos_tabla.append([nombre, str(cantidad), f"${ingresos:.2f}"])
            
            t_productos = Table(productos_tabla, colWidths=[200, 100, 100])
            t_productos.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_productos)
            elementos.append(Paragraph("<br/>", styles['Normal']))
            
            # Detalle de Transacciones
            elementos.append(Paragraph("<b>DETALLE DE TRANSACCIONES</b>", styles['h3']))
            detalle_tabla = [["ID", "Fecha/Hora", "Total", "Pago", "Empleado"]]
            for id_v, fecha, total, pago, empleado in reporte_data['ventas_detalle']:
                detalle_tabla.append([str(id_v), fecha, f"${total:.2f}", pago, empleado])
                
            t_detalle = Table(detalle_tabla, colWidths=[40, 120, 70, 70, 150])
            t_detalle.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.skyblue),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_detalle)


            doc.build(elementos)
            messagebox.showinfo("Exportación Exitosa", f"Reporte generado: {filename}")
            
        except Exception as e:
            messagebox.showerror("Error de Exportación", f"No se pudo generar el PDF. Error: {e}")


# ==============================================================================
# 3. INTERFAZ GRÁFICA (Vistas - CustomTkinter)
# ==============================================================================

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class LoginFrame(ctk.CTk):
    """Ventana de Login (Registro de empleados, Control de turnos)."""
    def __init__(self):
        super().__init__()
        self.title("Iniciar Sesión - GPCafé")
        self.geometry("300x350")
        self.resizable(False, False)
        
        self.gestor_empleados = GestorEmpleados()
        
        self.grid_rowconfigure((0, 1, 2, 3), weight=1)
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text="INICIAR SESIÓN", font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, pady=(40, 20))

        ctk.CTkLabel(self, text="ID de Empleado:").grid(row=1, column=0, sticky="sw", padx=40)
        self.id_entry = ctk.CTkEntry(self, width=200)
        self.id_entry.grid(row=2, column=0, pady=(0, 10))

        ctk.CTkLabel(self, text="Contraseña:").grid(row=3, column=0, sticky="sw", padx=40)
        self.pass_entry = ctk.CTkEntry(self, width=200, show="*")
        self.pass_entry.grid(row=4, column=0, pady=(0, 20))
        self.pass_entry.bind('<Return>', lambda event: self.intentar_login())
        
        ctk.CTkButton(self, text="Acceder", command=self.intentar_login).grid(row=5, column=0, pady=10)
        
    def intentar_login(self):
        """Intenta autenticar al empleado y abrir la aplicación principal."""
        try:
            empleado_id = int(self.id_entry.get())
            contrasena = self.pass_entry.get()
        except ValueError:
            messagebox.showerror("Error", "El ID debe ser un número.")
            return

        empleado = self.gestor_empleados.autenticar_empleado(empleado_id, contrasena)

        if empleado:
            self.destroy() 
            app = App(empleado)
            app.mainloop()
        else:
            messagebox.showerror("Error", "ID o Contraseña incorrectos.")


class EmpleadosFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión CRUD de Empleados (Dar de alta/baja, Editar turno)."""
    
    OPCIONES_TURNO = ["Matutino", "Vespertino"]
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorEmpleados()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="👤 GESTIÓN DE EMPLEADOS", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario y Botones ---
        self.control_frame = ctk.CTkFrame(self)
        self.control_frame.grid(row=0, column=0, padx=10, pady=(60, 10), sticky="ew")
        self.control_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)
        
        # --- COLUMNA 1 & 2: ALTA ---
        ctk.CTkLabel(self.control_frame, text="Nombre:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_nombre = ctk.CTkEntry(self.control_frame)
        self.entry_nombre.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.control_frame, text="Turno:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.option_turno = ctk.CTkOptionMenu(self.control_frame, values=self.OPCIONES_TURNO)
        self.option_turno.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.control_frame, text="Contraseña:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.entry_pass = ctk.CTkEntry(self.control_frame, show="*")
        self.entry_pass.grid(row=2, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.control_frame, text="➕ Dar de Alta", command=self.dar_alta).grid(row=3, column=0, columnspan=2, padx=10, pady=5, sticky="ew")
        
        # --- COLUMNA 3 & 4: BAJA Y EDICIÓN ---
        
        # BAJA
        ctk.CTkLabel(self.control_frame, text="ID para Baja:").grid(row=0, column=2, padx=10, pady=5, sticky="w")
        self.entry_id_baja = ctk.CTkEntry(self.control_frame, placeholder_text="ID a eliminar")
        self.entry_id_baja.grid(row=0, column=3, padx=10, pady=5, sticky="ew")
        ctk.CTkButton(self.control_frame, text="❌ Dar de Baja", command=self.dar_baja, fg_color="red").grid(row=1, column=2, columnspan=2, padx=10, pady=5, sticky="ew")
        
        # EDICIÓN DE TURNO
        ctk.CTkLabel(self.control_frame, text="ID para Editar:").grid(row=2, column=2, padx=10, pady=5, sticky="w")
        self.entry_id_editar = ctk.CTkEntry(self.control_frame, placeholder_text="ID de empleado")
        self.entry_id_editar.grid(row=2, column=3, padx=10, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.control_frame, text="Nuevo Turno:").grid(row=3, column=2, padx=10, pady=5, sticky="w")
        self.option_nuevo_turno = ctk.CTkOptionMenu(self.control_frame, values=self.OPCIONES_TURNO)
        self.option_nuevo_turno.grid(row=3, column=3, padx=10, pady=5, sticky="ew")
        
        ctk.CTkButton(self.control_frame, text="✏️ Editar Turno", command=self.editar_turno).grid(row=4, column=2, columnspan=2, padx=10, pady=5, sticky="ew")

        # --- Contenedor de la Tabla ---
        self.table_frame = ctk.CTkFrame(self)
        self.table_frame.grid(row=1, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_frame.grid_columnconfigure(0, weight=1)
        self.table_frame.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_frame)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        scrollbar = ctk.CTkScrollbar(self.table_frame, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_empleados()
        
    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Nombre", "Turno")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Turno", text="Turno", anchor="w")
        tree.column("ID", width=50, stretch=False, anchor="center")
        tree.column("Turno", width=150, stretch=False, anchor="w")
        return tree

    def cargar_empleados(self):
        """Consulta y muestra todos los empleados en la tabla."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        empleados = self.gestor.obtener_empleados()
        for emp in empleados:
            self.tree.insert("", "end", values=emp)
            
    def dar_alta(self):
        """Recoge datos del formulario y registra un nuevo empleado."""
        nombre = self.entry_nombre.get()
        turno = self.option_turno.get()
        contrasena = self.entry_pass.get()
        
        if not nombre or not turno or not contrasena:
            messagebox.showwarning("Datos Incompletos", "Todos los campos de Nombre, Turno y Contraseña son obligatorios.")
            return

        if self.gestor.agregar_empleado(nombre, turno, contrasena):
            messagebox.showinfo("Éxito", f"Empleado {nombre} dado de alta con éxito.")
            self.cargar_empleados()
            self.entry_nombre.delete(0, 'end')
            self.entry_pass.delete(0, 'end')
            
    def dar_baja(self):
        """Elimina un empleado por ID."""
        try:
            empleado_id = int(self.entry_id_baja.get())
        except ValueError:
            messagebox.showerror("Error", "El ID para dar de baja debe ser un número válido.")
            return

        if messagebox.askyesno("Confirmar Baja", f"¿Está seguro de que desea dar de baja al empleado con ID {empleado_id}? (Sus ventas serán preservadas)"):
            if self.gestor.eliminar_empleado(empleado_id):
                messagebox.showinfo("Éxito", f"Empleado con ID {empleado_id} dado de baja.")
                self.cargar_empleados()
                self.entry_id_baja.delete(0, 'end')
                
    def editar_turno(self):
        """Actualiza el turno de un empleado por ID."""
        try:
            empleado_id = int(self.entry_id_editar.get())
            nuevo_turno = self.option_nuevo_turno.get()
        except ValueError:
            messagebox.showerror("Error", "El ID debe ser un número válido.")
            return
        
        if not nuevo_turno:
            messagebox.showwarning("Datos Incompletos", "El campo Nuevo Turno es obligatorio.")
            return
            
        if self.gestor.actualizar_turno(empleado_id, nuevo_turno):
            messagebox.showinfo("Éxito", f"Turno del empleado ID {empleado_id} actualizado a '{nuevo_turno}'.")
            self.cargar_empleados()
            self.entry_id_editar.delete(0, 'end')
            


class InventarioFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión de Inventario (Registro y Control del Stock)."""
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorProductos()
        self.master_app = master 
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(self, text="📦 MÓDULO DE INVENTARIO", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario de ALTA ---
        self.form_frame = ctk.CTkFrame(self)
        self.form_frame.grid(row=1, column=0, padx=10, pady=(0, 5), sticky="ew")
        self.form_frame.grid_columnconfigure((1, 3, 5), weight=1)
        
        # Campos de ALTA
        ctk.CTkLabel(self.form_frame, text="Nombre:").grid(row=0, column=0, padx=5, pady=5)
        self.entry_nombre = ctk.CTkEntry(self.form_frame, width=150)
        self.entry_nombre.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Precio:").grid(row=0, column=2, padx=5, pady=5)
        self.entry_precio = ctk.CTkEntry(self.form_frame, width=100)
        self.entry_precio.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Stock Inicial:").grid(row=0, column=4, padx=5, pady=5)
        self.entry_stock = ctk.CTkEntry(self.form_frame, width=80)
        self.entry_stock.grid(row=0, column=5, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Categoría:").grid(row=1, column=0, padx=5, pady=5)
        self.entry_categoria = ctk.CTkEntry(self.form_frame, width=150)
        self.entry_categoria.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Descripción:").grid(row=1, column=2, padx=5, pady=5)
        self.entry_descripcion = ctk.CTkEntry(self.form_frame, width=300)
        self.entry_descripcion.grid(row=1, column=3, columnspan=2, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.form_frame, text="➕ Agregar Producto", command=self.agregar_producto).grid(row=0, column=6, rowspan=2, padx=10, pady=5, sticky="nsew")
        
        # --- Contenedor de RECARGA DE STOCK ---
        self.restock_frame = ctk.CTkFrame(self)
        self.restock_frame.grid(row=2, column=0, padx=10, pady=(5, 5), sticky="ew")
        self.restock_frame.grid_columnconfigure((0, 1, 2), weight=1)
        
        ctk.CTkLabel(self.restock_frame, text="📈 RECARGA DE STOCK:", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=10, pady=5, sticky="w")
        
        ctk.CTkLabel(self.restock_frame, text="ID Producto:").grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.entry_restock_id = ctk.CTkEntry(self.restock_frame, width=80)
        self.entry_restock_id.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.restock_frame, text="Cantidad a Añadir:").grid(row=0, column=3, padx=5, pady=5, sticky="w")
        self.entry_restock_qty = ctk.CTkEntry(self.restock_frame, width=80)
        self.entry_restock_qty.grid(row=0, column=4, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.restock_frame, text="⬆️ Recargar Stock", command=self.actualizar_stock_existente).grid(row=0, column=5, padx=10, pady=5, sticky="ew")

        # --- Contenedor de EDICIÓN DE DESCRIPCIÓN ---
        self.edit_frame = ctk.CTkFrame(self)
        self.edit_frame.grid(row=3, column=0, padx=10, pady=(5, 10), sticky="ew")
        self.edit_frame.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(self.edit_frame, text="✏️ EDICIÓN RÁPIDA:", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=10, pady=5, sticky="w")
        
        ctk.CTkLabel(self.edit_frame, text="ID Producto:").grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.entry_edit_id = ctk.CTkEntry(self.edit_frame, width=80)
        self.entry_edit_id.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.edit_frame, text="Nueva Descripción:").grid(row=0, column=3, padx=5, pady=5, sticky="w")
        self.entry_new_desc = ctk.CTkEntry(self.edit_frame, width=200)
        self.entry_new_desc.grid(row=0, column=4, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.edit_frame, text="Guardar Descripción", command=self.editar_descripcion_existente).grid(row=0, column=5, padx=10, pady=5, sticky="ew")


        # --- Contenedor de la Tabla ---
        self.table_controls = ctk.CTkFrame(self)
        self.table_controls.grid(row=4, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_controls.grid_columnconfigure(0, weight=1)
        self.table_controls.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_controls)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        ctk.CTkButton(self.table_controls, text="❌ Eliminar Producto (Seleccionado)", command=self.eliminar_producto, fg_color="red").grid(row=1, column=0, padx=10, pady=(0, 10), sticky="w")
        
        scrollbar = ctk.CTkScrollbar(self.table_controls, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_productos()

    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Nombre", "Precio ($)", "Stock", "Categoría", "Descripción")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        
        # Definir encabezados y ancho
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Precio ($)", text="Precio ($)", anchor="e")
        tree.heading("Stock", text="Stock", anchor="center")
        tree.heading("Categoría", text="Categoría", anchor="w")
        tree.heading("Descripción", text="Descripción", anchor="w")

        tree.column("ID", width=40, stretch=False, anchor="center")
        tree.column("Nombre", width=150, stretch=False, anchor="w")
        tree.column("Precio ($)", width=80, stretch=False, anchor="e")
        tree.column("Stock", width=60, stretch=False, anchor="center")
        tree.column("Categoría", width=120, stretch=False, anchor="w")
        tree.column("Descripción", width=250, stretch=True, anchor="w")
        return tree

    def cargar_productos(self):
        """Consulta y muestra todos los productos en la tabla (Ordenado por ID)."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        productos = self.gestor.obtener_productos()
        for p in productos:
            data = (p[0], p[1], f"${p[3]:.2f}", p[4], p[5], p[2])
            self.tree.insert("", "end", iid=p[0], values=data)

    def agregar_producto(self):
        """Recoge datos del formulario y registra un nuevo producto."""
        nombre = self.entry_nombre.get()
        desc = self.entry_descripcion.get()
        categoria = self.entry_categoria.get()
        
        try:
            precio = float(self.entry_precio.get())
            stock = int(self.entry_stock.get())
        except ValueError:
            messagebox.showerror("Error de Entrada", "Precio y Stock deben ser números válidos.")
            return
            
        if not nombre or precio <= 0 or stock < 0:
            messagebox.showwarning("Datos Inválidos", "El Nombre es obligatorio y Precio/Stock deben ser válidos.")
            return

        if self.gestor.agregar_producto(nombre, desc, precio, stock, categoria):
            messagebox.showinfo("Éxito", f"Producto '{nombre}' agregado al inventario.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_nombre.delete(0, 'end')
            self.entry_precio.delete(0, 'end')
            self.entry_stock.delete(0, 'end')
            self.entry_categoria.delete(0, 'end')
            self.entry_descripcion.delete(0, 'end')

    def actualizar_stock_existente(self):
        """Recarga stock a un producto existente."""
        try:
            prod_id = int(self.entry_restock_id.get())
            cantidad = int(self.entry_restock_qty.get())
        except ValueError:
            messagebox.showerror("Error de Entrada", "ID y Cantidad deben ser números enteros válidos.")
            return
            
        if cantidad <= 0:
            messagebox.showwarning("Cantidad Inválida", "La cantidad a añadir debe ser mayor que cero.")
            return

        if self.gestor.actualizar_stock(prod_id, cantidad):
            messagebox.showinfo("Éxito", f"Se recargaron {cantidad} unidades al Producto ID {prod_id}.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_restock_id.delete(0, 'end')
            self.entry_restock_qty.delete(0, 'end')
        else:
            pass 
            
    def editar_descripcion_existente(self):
        """Edita la descripción de un producto existente."""
        try:
            prod_id = int(self.entry_edit_id.get())
            nueva_descripcion = self.entry_new_desc.get()
        except ValueError:
            messagebox.showerror("Error de Entrada", "El ID debe ser un número entero válido.")
            return

        if not nueva_descripcion:
            messagebox.showwarning("Dato Inválido", "La nueva descripción no puede estar vacía.")
            return

        if self.gestor.editar_descripcion(prod_id, nueva_descripcion):
            messagebox.showinfo("Éxito", f"Descripción del Producto ID {prod_id} actualizada.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_edit_id.delete(0, 'end')
            self.entry_new_desc.delete(0, 'end')
        else:
            pass


    def eliminar_producto(self):
        """Elimina el producto seleccionado en la tabla."""
        seleccion = self.tree.focus() 
        
        if not seleccion:
            messagebox.showwarning("Selección Requerida", "Por favor, selecciona un producto de la lista para eliminar.")
            return
            
        try:
            producto_id = int(seleccion)
        except ValueError:
             return
             
        if messagebox.askyesno("Confirmar Eliminación", f"¿Está seguro de que desea eliminar el Producto ID {producto_id}?"):
            if self.gestor.eliminar_producto_db(producto_id):
                messagebox.showinfo("Éxito", f"Producto ID {producto_id} eliminado del inventario.")
                self.cargar_productos()
                self.master_app.recargar_ventas()
            


class VentasTPVFrame(ctk.CTkFrame):
    """Frame dedicado al Punto de Venta (Ventas con diferentes pagos, Tickets)."""
    def __init__(self, master, empleado):
        super().__init__(master)
        self.gestor_ventas = GestorVentas()
        self.gestor_productos = GestorProductos()
        self.gestor_clientes = GestorClientes()
        self.gestor_promociones = GestorPromociones() # <-- NUEVO: Gestor de Promociones
        self.empleado = empleado 
        self.productos_en_menu = {} 
        self.productos_en_carrito = {} 
        self.ultima_venta_id = None 
        
        self.cliente_lealtad_actual = None # Almacena el ID/info del cliente
        self.descuento_cumple_rate = 0.0 # Descuento por cumpleaños (0% por defecto)
        self.promo_aplicada = None # Código de cupón aplicado (Diccionario)
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- PANEL IZQUIERDO: Menú de Productos ---
        self.menu_frame = ctk.CTkFrame(self)
        self.menu_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        ctk.CTkLabel(self.menu_frame, text="MENÚ DE CAFETERÍA", 
                     font=ctk.CTkFont(size=18, weight="bold")).pack(pady=10)
        
        # Panel de Búsqueda de Cliente (Lealtad)
        self.lealtad_frame = ctk.CTkFrame(self.menu_frame)
        self.lealtad_frame.pack(pady=5, fill="x", padx=5)
        
        ctk.CTkLabel(self.lealtad_frame, text="Buscar Cliente (Nombre):").pack(side="left", padx=(5, 0))
        self.entry_cliente_nombre = ctk.CTkEntry(self.lealtad_frame, width=150)
        self.entry_cliente_nombre.pack(side="left", padx=5)
        ctk.CTkButton(self.lealtad_frame, text="Buscar", command=self.buscar_cliente).pack(side="left", padx=5)
        
        self.lbl_lealtad_info = ctk.CTkLabel(self.lealtad_frame, text="Cliente: N/A", text_color="yellow")
        self.lbl_lealtad_info.pack(side="left", padx=10)

        # Panel de Cupones (AÑADIDO)
        self.cupon_frame = ctk.CTkFrame(self.menu_frame)
        self.cupon_frame.pack(pady=5, fill="x", padx=5)
        
        ctk.CTkLabel(self.cupon_frame, text="Código Cupón:").pack(side="left", padx=(5, 0))
        self.entry_cupon = ctk.CTkEntry(self.cupon_frame, width=100)
        self.entry_cupon.pack(side="left", padx=5)
        ctk.CTkButton(self.cupon_frame, text="Aplicar", command=self.procesar_cupon).pack(side="left", padx=5)
        selfk.lbl_cupon_info = ctk.CTkLabel(self.cupon_frame, text="Cupón: N/A", text_color="yellow")
        self.lbl_cupon_info.pack(side="left", padx=10)


        self.menu_scroll_frame = ctk.CTkScrollableFrame(self.menu_frame, label_text="Productos Disponibles")
        self.menu_scroll_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.cargar_menu()

        # --- PANEL DERECHO: Carrito de Compras y Pago ---
        self.carrito_frame = ctk.CTkFrame(self)
        self.carrito_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)
        self.carrito_frame.grid_columnconfigure(0, weight=1)
        self.carrito_frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self.carrito_frame, text="🛒 CARRITO DE COMPRAS", 
                     font=ctk.CTkFont(size=18, weight="bold")).grid(row=0, column=0, columnspan=2, pady=10)
                     
        # 1. Tabla/Lista del carrito
        self.carrito_tree = ttk.Treeview(self.carrito_frame, columns=("Producto", "Precio", "Cant", "Subtotal"), show="headings", height=10)
        self.carrito_tree.heading("Producto", text="Producto")
        self.carrito_tree.heading("Precio", text="Precio")
        self.carrito_tree.heading("Cant", text="Cant")
        self.carrito_tree.heading("Subtotal", text="Subtotal")
        self.carrito_tree.column("Cant", width=50, anchor="center")
        self.carrito_tree.column("Precio", width=80, anchor="e")
        self.carrito_tree.column("Subtotal", width=80, anchor="e")
        self.carrito_tree.grid(row=1, column=0, columnspan=2, padx=10, pady=5, sticky="ew")

        # Botón para eliminar del carrito
        self.btn_eliminar = ctk.CTkButton(self.carrito_frame, text="🗑️ Eliminar Producto", 
                                          command=self.eliminar_del_carrito, 
                                          fg_color="red")
        self.btn_eliminar.grid(row=2, column=0, columnspan=2, padx=10, pady=5, sticky="n")

        # 2. Total
        self.total_var = ctk.StringVar(value="Total: $0.00")
        ctk.CTkLabel(self.carrito_frame, textvariable=self.total_var, 
                     font=ctk.CTkFont(size=24, weight="bold")).grid(row=3, column=0, columnspan=2, pady=20)
                     
        # 3. Botones de Pago (Efectivo/Tarjeta)
        pago_frame = ctk.CTkFrame(self.carrito_frame)
        pago_frame.grid(row=4, column=0, columnspan=2, padx=10, pady=10, sticky="ew")
        pago_frame.grid_columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(pago_frame, text="PAGAR (Efectivo)", 
                      command=lambda: self.procesar_pago('Efectivo')).grid(row=0, column=0, padx=5)
        ctk.CTkButton(pago_frame, text="PAGAR (Tarjeta)", 
                      command=lambda: self.procesar_pago('Tarjeta')).grid(row=0, column=1, padx=5)

        # Botón de Factura (Oculto inicialmente)
        self.btn_factura = ctk.CTkButton(self.carrito_frame, text="📄 Imprimir Factura", 
                                          command=self.facturar_ultima_venta, 
                                          fg_color="darkgreen")
        self.btn_factura.grid(row=5, column=0, columnspan=2, padx=10, pady=5, sticky="ew")
        self.btn_factura.grid_remove() 


        self.actualizar_carrito_vista()
        self.calcular_total()


    def buscar_cliente(self):
        """Busca un cliente por nombre (o parte del nombre) y aplica el descuento de cumpleaños."""
        nombre_busqueda = self.entry_cliente_nombre.get()
        if not nombre_busqueda:
            messagebox.showwarning("Búsqueda", "Ingresa al menos parte del nombre del cliente.")
            self.cliente_lealtad_actual = None
            self.descuento_cumple_rate = 0.0
            self.lbl_lealtad_info.configure(text="Cliente: N/A", text_color="yellow")
            self.calcular_total()
            return

        cliente_match = self.gestor_clientes.buscar_cliente_por_nombre(nombre_busqueda)
        
        if cliente_match: 
            cliente = cliente_match[0]
            self.cliente_lealtad_actual = cliente
            self.descuento_cumple_rate = 0.0 
            
            if cliente['descuento_cumple']:
                self.descuento_cumple_rate = 0.10 # 10% de descuento por cumpleaños
                self.lbl_lealtad_info.configure(text=f"Cliente: {cliente['nombre']} (🥳 ¡CUMPLEAÑOS! 10% OFF)", text_color="lightgreen")
            else:
                self.lbl_lealtad_info.configure(text=f"Cliente: {cliente['nombre']} (Leal)", text_color="yellow")
                
        else:
            self.cliente_lealtad_actual = None
            self.descuento_cumple_rate = 0.0
            self.lbl_lealtad_info.configure(text="Cliente: No Encontrado", text_color="red")
            
        # Al buscar nuevo cliente, se reinicia el cupón general para que solo un descuento aplique
        self.cupon_aplicado = None
        self.lbl_cupon_info.configure(text="Cupón: N/A", text_color="yellow")
        self.entry_cupon.delete(0, 'end')

        self.calcular_total()


    def procesar_cupon(self):
        """Procesa el código de cupón ingresado y aplica el descuento o promoción."""
        codigo = self.entry_cupon.get().upper()
        if not codigo:
            self.cupon_aplicado = None
            self.lbl_cupon_info.configure(text="Cupón: N/A", text_color="yellow")
            self.calcular_total()
            return

        promo = self.gestor_promociones.obtener_promocion(codigo)

        if promo:
            self.cupon_aplicado = promo
            self.lbl_cupon_info.configure(text=f"Cupón: {promo['codigo']} ({promo['nombre']})", text_color="lightgreen")
        else:
            self.cupon_aplicado = None
            self.lbl_cupon_info.configure(text="Cupón: INVÁLIDO/VENCIDO", text_color="red")
            messagebox.showwarning("Error de Cupón", "El código de cupón ingresado no es válido o ha expirado.")
        
        # Recalcular total inmediatamente
        self.calcular_total()


    def cargar_menu(self):
        """Carga los productos de la BD como botones en el menú (Se llama desde App.recargar_ventas)."""
        for widget in self.menu_scroll_frame.winfo_children():
            widget.destroy()

        productos = self.gestor_productos.obtener_productos()
        
        for p in productos:
            prod_id, nombre, _, precio, stock, _ = p
            self.productos_en_menu[prod_id] = {'nombre': nombre, 'precio': precio, 'stock': stock}

            btn_text = f"{nombre}\n${precio:.2f} (Stock: {stock})"
            btn = ctk.CTkButton(self.menu_scroll_frame, text=btn_text, 
                                command=lambda id=prod_id: self.agregar_a_carrito(id),
                                fg_color="gray20" if stock > 0 else "gray50",
                                state="normal" if stock > 0 else "disabled") 
            btn.pack(pady=5, fill="x")

    def agregar_a_carrito(self, prod_id):
        """Añade un producto al carrito o incrementa su cantidad."""
        producto = self.productos_en_menu.get(prod_id)
        if not producto: return

        if prod_id in self.productos_en_carrito:
            cantidad_en_carrito = self.productos_en_carrito[prod_id]['cantidad']
        else:
            cantidad_en_carrito = 0

        if producto['stock'] > cantidad_en_carrito:
            if prod_id in self.productos_en_carrito:
                self.productos_en_carrito[prod_id]['cantidad'] += 1
            else:
                self.productos_en_carrito[prod_id] = {
                    'nombre': producto['nombre'],
                    'precio': producto['precio'],
                    'cantidad': 1
                }
            self.actualizar_carrito_vista()
            self.calcular_total()
            self.btn_factura.grid_remove() # Ocultar factura al añadir algo nuevo
        else:
            messagebox.showwarning("Stock Insuficiente", f"No hay más stock de {producto['nombre']} disponible.")
            

    def eliminar_del_carrito(self):
        """Elimina el producto seleccionado en la tabla del carrito."""
        seleccion = self.carrito_tree.focus() 
        
        if seleccion:
            try:
                prod_id_a_eliminar = int(seleccion)
            except ValueError:
                return 
            
            if prod_id_a_eliminar in self.productos_en_carrito:
                del self.productos_en_carrito[prod_id_a_eliminar]
                
                self.actualizar_carrito_vista()
                self.calcular_total()
                self.btn_factura.grid_remove() # Ocultar factura al editar carrito
        else:
            messagebox.showinfo("Selección Requerida", "Por favor, selecciona un producto del carrito para eliminar.")


    def actualizar_carrito_vista(self):
        """Limpia y rellena la tabla del carrito."""
        for item in self.carrito_tree.get_children():
            self.carrito_tree.delete(item)

        for prod_id, data in self.productos_en_carrito.items():
            subtotal = data['precio'] * data['cantidad']
            self.carrito_tree.insert("", "end", iid=prod_id,
                                     values=(data['nombre'], f"${data['precio']:.2f}", data['cantidad'], f"${subtotal:.2f}"))

    def calcular_total(self):
        """Calcula el total de la compra, aplicando el descuento si existe."""
        subtotal_venta = sum(data['precio'] * data['cantidad'] for data in self.productos_en_carrito.values())
        
        # --- LÓGICA DE DESCUENTO ---
        descuento_final = 0.0
        
        # 1. Aplicar Descuento de Cumpleaños (Porcentaje fijo)
        # Se aplica solo si no hay cupón general aplicado o si el descuento de cumpleaños es mayor
        descuento_cumpleanos = subtotal_venta * self.descuento_cumple_rate
        descuento_final = max(descuento_final, descuento_cumpleanos)
        
        # 2. Aplicar Descuento por Cupón (Si existe y es más ventajoso)
        if self.cupon_aplicado:
            promo = self.cupon_aplicado
            
            if promo['tipo'] == 'PORCENTAJE':
                descuento_cupon = subtotal_venta * promo['valor']
                # Se aplica el MAYOR descuento: cumpleaños o cupón
                descuento_final = max(descuento_final, descuento_cupon) 
                
            elif promo['tipo'] == 'MONTO_FIJO':
                # Se suma al descuento ya calculado (o se aplica directamente si el cumpleaños es 0)
                descuento_final += promo['valor']
                
            # Nota: Los descuentos de "Item Gratis" (Día de la Madre, Graduados)
            # deberían ser aplicados por el empleado usando un código de cupón
            # que refleje el valor descontado (como el 50% de descuento en el ejemplo MADRE50).

        total_final = subtotal_venta - descuento_final
        if total_final < 0: total_final = 0.0 
        
        self.total_var.set(f"Total: ${total_final:.2f} (Desc: ${descuento_final:.2f})")
        return total_final

    
    def procesar_pago(self, tipo_pago):
        """Prepara el pago según el tipo."""
        if not self.productos_en_carrito:
            messagebox.showwarning("Carrito Vacío", "No hay productos en el carrito para procesar el pago.")
            return
            
        total = self.calcular_total()

        if tipo_pago == 'Efectivo':
            self.mostrar_dialogo_cambio(total)
        else: # Tarjeta
            self.finalizar_venta(total, tipo_pago, monto_recibido=total, cambio=0)


    def mostrar_dialogo_cambio(self, total):
        """Muestra una ventana para introducir el monto recibido y calcular el cambio."""
        
        dialog = ctk.CTkToplevel(self)
        dialog.title("Pago en Efectivo")
        dialog.geometry("300x230")
        dialog.grab_set() 
        dialog.transient(self.master.master) 
        
        # Etiqueta de Total
        ctk.CTkLabel(dialog, text=f"Total a Pagar: ${total:.2f}", 
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=10)
        
        # Campo para Monto Recibido
        ctk.CTkLabel(dialog, text="Monto Recibido:").pack(pady=(5, 0))
        monto_recibido_entry = ctk.CTkEntry(dialog)
        monto_recibido_entry.pack(pady=5)
        
        # Etiqueta para el Cambio
        cambio_var = ctk.StringVar(value="Cambio: $0.00")
        cambio_label = ctk.CTkLabel(dialog, textvariable=cambio_var, text_color="green", 
                                    font=ctk.CTkFont(size=14, weight="bold"))
        cambio_label.pack(pady=10)
        
        # Habilitar/Deshabilitar botón de finalizar
        btn_finalizar = ctk.CTkButton(dialog, text="Finalizar Pago", state="disabled", command=lambda: [
            self.finalizar_venta(total, 'Efectivo', float(monto_recibido_entry.get()), float(cambio_var.get().replace("Cambio: $", ""))),
            dialog.destroy()
        ])
        btn_finalizar.pack(pady=10)

        def validar_y_calcular(event):
            """Valida la entrada y calcula el cambio."""
            try:
                monto_recibido = float(monto_recibido_entry.get())
                
                if monto_recibido < total:
                    cambio_var.set("¡Monto insuficiente!")
                    btn_finalizar.configure(state="disabled")
                    return

                cambio = monto_recibido - total
                cambio_var.set(f"Cambio: ${cambio:.2f}")
                btn_finalizar.configure(state="normal")

            except ValueError:
                cambio_var.set("Monto inválido.")
                btn_finalizar.configure(state="disabled")

        monto_recibido_entry.bind('<KeyRelease>', validar_y_calcular)
        monto_recibido_entry.focus_set()
        
        dialog.protocol("WM_DELETE_WINDOW", lambda: [dialog.grab_release(), dialog.destroy()])


    def finalizar_venta(self, total, tipo_pago, monto_recibido, cambio):
        """Función que registra la venta en la BD y limpia el carrito."""
        lista_vendidos = []
        for prod_id, data in self.productos_en_carrito.items():
            lista_vendidos.append((prod_id, data['cantidad'], data['precio']))
        
        exito, venta_id = self.gestor_ventas.registrar_venta(lista_vendidos, tipo_pago, self.empleado['id']) 

        if exito:
            mensaje = f"Venta ID: {venta_id} registrada con éxito ({tipo_pago}). Empleado: {self.empleado['nombre']}"
            if tipo_pago == 'Efectivo':
                mensaje += f"\nRecibido: ${monto_recibido:.2f}, Cambio: ${cambio:.2f}"
            
            messagebox.showinfo("Venta Exitosa", mensaje)
            
            self.ultima_venta_id = venta_id 
            self.btn_factura.grid() 
            
            self.productos_en_carrito = {}
            self.actualizar_carrito_vista()
            self.calcular_total()
            self.cargar_menu() 
        else:
            messagebox.showerror("Venta Fallida", "No se pudo completar la venta. Verifique stock o base de datos.")
            self.cargar_menu()
            
    def facturar_ultima_venta(self):
        """Llama a la función de facturación con el ID de la última venta."""
        if self.ultima_venta_id:
            self.mostrar_dialogo_factura()
        else:
            messagebox.showwarning("Error", "No hay ID de venta reciente para facturar.")

    def mostrar_dialogo_factura(self):
        """Muestra un diálogo para capturar Nombre y RFC del cliente."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Datos de Facturación")
        dialog.geometry("350x250")
        dialog.grab_set() 
        dialog.transient(self.master.master)

        # Campos
        ctk.CTkLabel(dialog, text="Nombre Completo del Cliente:").pack(pady=(15, 0))
        entry_nombre = ctk.CTkEntry(dialog, width=300)
        entry_nombre.pack(pady=5, padx=10)
        entry_nombre.insert(0, "Público General") # Valor por defecto

        ctk.CTkLabel(dialog, text="RFC del Cliente:").pack(pady=(10, 0))
        entry_rfc = ctk.CTkEntry(dialog, width=300)
        entry_rfc.pack(pady=5, padx=10)
        entry_rfc.insert(0, "XAXX010101000") # Valor por defecto

        def procesar():
            nombre = entry_nombre.get()
            rfc = entry_rfc.get()
            
            if not nombre or not rfc:
                 messagebox.showwarning("Error", "Ambos campos son obligatorios.")
                 return
                 
            self.gestor_ventas.generar_factura_pdf(self.ultima_venta_id, nombre, rfc)
            dialog.destroy()

        ctk.CTkButton(dialog, text="Generar y Descargar Factura", command=procesar).pack(pady=20)

class GestorReportes:
    """Clase para generar reportes de ventas (diarias - semanales)."""

    def __init__(self, db_name=DB_NAME):
        self.db_name = db_name

    def __conectar(self):
        return crear_conexion(self.db_name)

    def obtener_resumen_ventas(self, fecha_inicio, fecha_fin):
        """Calcula el resumen de ventas para un rango de fechas."""
        conn = self.__conectar()
        if conn is None: return None

        reporte = {
            'total_general': 0.0,
            'total_efectivo': 0.0,
            'total_tarjeta': 0.0,
            'ventas_detalle': []
        }

        sql_resumen = """
            SELECT SUM(total),
                   SUM(CASE WHEN tipo_pago = 'Efectivo' THEN total ELSE 0 END),
                   SUM(CASE WHEN tipo_pago = 'Tarjeta' THEN total ELSE 0 END)
            FROM ventas
            WHERE fecha_hora BETWEEN ? AND ?
        """
        
        sql_detalle = """
            SELECT v.id, v.fecha_hora, v.total, v.tipo_pago, 
                   COALESCE(e.nombre, 'Baja') AS empleado_nombre
            FROM ventas v
            LEFT JOIN empleados e ON v.empleado_id = e.id
            WHERE v.fecha_hora BETWEEN ? AND ?
            ORDER BY v.fecha_hora DESC
        """

        try:
            cursor_resumen = conn.execute(sql_resumen, (fecha_inicio, fecha_fin))
            res = cursor_resumen.fetchone()
            
            if res and res[0] is not None:
                reporte['total_general'] = res[0]
                reporte['total_efectivo'] = res[1]
                reporte['total_tarjeta'] = res[2]

            cursor_detalle = conn.execute(sql_detalle, (fecha_inicio, fecha_fin))
            reporte['ventas_detalle'] = cursor_detalle.fetchall()

            return reporte

        except sqlite3.Error as e:
            print(f"Error al generar reporte: {e}")
            return None
        finally:
            conn.close()

    def obtener_productos_vendidos(self, fecha_inicio, fecha_fin):
        """Calcula los productos más vendidos en un rango de fechas."""
        conn = self.__conectar()
        if conn is None: return []

        sql = """
            SELECT p.nombre, SUM(dv.cantidad) AS total_vendido, SUM(dv.cantidad * dv.precio_unitario) AS ingresos
            FROM detalle_venta dv
            JOIN ventas v ON dv.venta_id = v.id
            JOIN productos p ON dv.producto_id = p.id
            WHERE v.fecha_hora BETWEEN ? AND ?
            GROUP BY p.nombre
            ORDER BY total_vendido DESC
        """
        try:
            cursor = conn.execute(sql, (fecha_inicio, fecha_fin))
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener productos vendidos: {e}")
            return []
        finally:
            conn.close()

    def generar_pdf(self, reporte_data, productos_data, fecha_inicio, fecha_fin):
        """Genera un archivo PDF con el resumen del reporte (conserva todos los reportes)."""
        
        timestamp = datetime.now().strftime("%H%M%S")
        filename = f"Reporte_Ventas_{fecha_inicio[:10]}_a_{fecha_fin[:10]}_{timestamp}.pdf"
        
        try:
            doc = SimpleDocTemplate(filename, pagesize=letter)
            styles = getSampleStyleSheet()
            elementos = []

            elementos.append(Paragraph("<b>REPORTE DE VENTAS - GPCafé</b>", styles['Title']))
            elementos.append(Paragraph(f"Periodo: {fecha_inicio[:10]} al {fecha_fin[:10]}", styles['h2']))
            elementos.append(Paragraph("<br/>", styles['Normal']))

            # Resumen General
            elementos.append(Paragraph("<b>RESUMEN FINANCIERO</b>", styles['h3']))
            resumen_data = [
                ["Total General", f"${reporte_data['total_general']:.2f}"],
                ["Ventas en Efectivo", f"${reporte_data['total_efectivo']:.2f}"],
                ["Ventas con Tarjeta", f"${reporte_data['total_tarjeta']:.2f}"]
            ]
            t_resumen = Table(resumen_data, colWidths=[150, 100])
            t_resumen.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_resumen)
            elementos.append(Paragraph("<br/>", styles['Normal']))

            # Productos Más Vendidos
            elementos.append(Paragraph("<b>PRODUCTOS MÁS VENDIDOS (Unidades e Ingresos)</b>", styles['h3']))
            productos_tabla = [["Producto", "Cantidad Vendida", "Ingresos Totales"]]
            for nombre, cantidad, ingresos in productos_data:
                productos_tabla.append([nombre, str(cantidad), f"${ingresos:.2f}"])
            
            t_productos = Table(productos_tabla, colWidths=[200, 100, 100])
            t_productos.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_productos)
            elementos.append(Paragraph("<br/>", styles['Normal']))
            
            # Detalle de Transacciones
            elementos.append(Paragraph("<b>DETALLE DE TRANSACCIONES</b>", styles['h3']))
            detalle_tabla = [["ID", "Fecha/Hora", "Total", "Pago", "Empleado"]]
            for id_v, fecha, total, pago, empleado in reporte_data['ventas_detalle']:
                detalle_tabla.append([str(id_v), fecha, f"${total:.2f}", pago, empleado])
                
            t_detalle = Table(detalle_tabla, colWidths=[40, 120, 70, 70, 150])
            t_detalle.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.skyblue),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elementos.append(t_detalle)


            doc.build(elementos)
            messagebox.showinfo("Exportación Exitosa", f"Reporte generado: {filename}")
            
        except Exception as e:
            messagebox.showerror("Error de Exportación", f"No se pudo generar el PDF. Error: {e}")


# ==============================================================================
# 3. INTERFAZ GRÁFICA (Vistas - CustomTkinter)
# ==============================================================================

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class LoginFrame(ctk.CTk):
    """Ventana de Login (Registro de empleados, Control de turnos)."""
    def __init__(self):
        super().__init__()
        self.title("Iniciar Sesión - GPCafé")
        self.geometry("300x350")
        self.resizable(False, False)
        
        self.gestor_empleados = GestorEmpleados()
        
        self.grid_rowconfigure((0, 1, 2, 3), weight=1)
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text="INICIAR SESIÓN", font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, pady=(40, 20))

        ctk.CTkLabel(self, text="ID de Empleado:").grid(row=1, column=0, sticky="sw", padx=40)
        self.id_entry = ctk.CTkEntry(self, width=200)
        self.id_entry.grid(row=2, column=0, pady=(0, 10))

        ctk.CTkLabel(self, text="Contraseña:").grid(row=3, column=0, sticky="sw", padx=40)
        self.pass_entry = ctk.CTkEntry(self, width=200, show="*")
        self.pass_entry.grid(row=4, column=0, pady=(0, 20))
        self.pass_entry.bind('<Return>', lambda event: self.intentar_login())
        
        ctk.CTkButton(self, text="Acceder", command=self.intentar_login).grid(row=5, column=0, pady=10)
        
    def intentar_login(self):
        """Intenta autenticar al empleado y abrir la aplicación principal."""
        try:
            empleado_id = int(self.id_entry.get())
            contrasena = self.pass_entry.get()
        except ValueError:
            messagebox.showerror("Error", "El ID debe ser un número.")
            return

        empleado = self.gestor_empleados.autenticar_empleado(empleado_id, contrasena)

        if empleado:
            self.destroy() 
            app = App(empleado)
            app.mainloop()
        else:
            messagebox.showerror("Error", "ID o Contraseña incorrectos.")


class EmpleadosFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión CRUD de Empleados (Dar de alta/baja, Editar turno)."""
    
    OPCIONES_TURNO = ["Matutino", "Vespertino"]
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorEmpleados()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="👤 GESTIÓN DE EMPLEADOS", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario y Botones ---
        self.control_frame = ctk.CTkFrame(self)
        self.control_frame.grid(row=0, column=0, padx=10, pady=(60, 10), sticky="ew")
        self.control_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)
        
        # --- COLUMNA 1 & 2: ALTA ---
        ctk.CTkLabel(self.control_frame, text="Nombre:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_nombre = ctk.CTkEntry(self.control_frame)
        self.entry_nombre.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.control_frame, text="Turno:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.option_turno = ctk.CTkOptionMenu(self.control_frame, values=self.OPCIONES_TURNO)
        self.option_turno.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.control_frame, text="Contraseña:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.entry_pass = ctk.CTkEntry(self.control_frame, show="*")
        self.entry_pass.grid(row=2, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.control_frame, text="➕ Dar de Alta", command=self.dar_alta).grid(row=3, column=0, columnspan=2, padx=10, pady=5, sticky="ew")
        
        # --- COLUMNA 3 & 4: BAJA Y EDICIÓN ---
        
        # BAJA
        ctk.CTkLabel(self.control_frame, text="ID para Baja:").grid(row=0, column=2, padx=10, pady=5, sticky="w")
        self.entry_id_baja = ctk.CTkEntry(self.control_frame, placeholder_text="ID a eliminar")
        self.entry_id_baja.grid(row=0, column=3, padx=10, pady=5, sticky="ew")
        ctk.CTkButton(self.control_frame, text="❌ Dar de Baja", command=self.dar_baja, fg_color="red").grid(row=1, column=2, columnspan=2, padx=10, pady=5, sticky="ew")
        
        # EDICIÓN DE TURNO
        ctk.CTkLabel(self.control_frame, text="ID para Editar:").grid(row=2, column=2, padx=10, pady=5, sticky="w")
        self.entry_id_editar = ctk.CTkEntry(self.control_frame, placeholder_text="ID de empleado")
        self.entry_id_editar.grid(row=2, column=3, padx=10, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.control_frame, text="Nuevo Turno:").grid(row=3, column=2, padx=10, pady=5, sticky="w")
        self.option_nuevo_turno = ctk.CTkOptionMenu(self.control_frame, values=self.OPCIONES_TURNO)
        self.option_nuevo_turno.grid(row=3, column=3, padx=10, pady=5, sticky="ew")
        
        ctk.CTkButton(self.control_frame, text="✏️ Editar Turno", command=self.editar_turno).grid(row=4, column=2, columnspan=2, padx=10, pady=5, sticky="ew")

        # --- Contenedor de la Tabla ---
        self.table_frame = ctk.CTkFrame(self)
        self.table_frame.grid(row=1, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_frame.grid_columnconfigure(0, weight=1)
        self.table_frame.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_frame)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        scrollbar = ctk.CTkScrollbar(self.table_frame, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_empleados()
        
    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Nombre", "Turno")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Turno", text="Turno", anchor="w")
        tree.column("ID", width=50, stretch=False, anchor="center")
        tree.column("Turno", width=150, stretch=False, anchor="w")
        return tree

    def cargar_empleados(self):
        """Consulta y muestra todos los empleados en la tabla."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        empleados = self.gestor.obtener_empleados()
        for emp in empleados:
            self.tree.insert("", "end", values=emp)
            
    def dar_alta(self):
        """Recoge datos del formulario y registra un nuevo empleado."""
        nombre = self.entry_nombre.get()
        turno = self.option_turno.get()
        contrasena = self.entry_pass.get()
        
        if not nombre or not turno or not contrasena:
            messagebox.showwarning("Datos Incompletos", "Todos los campos de Nombre, Turno y Contraseña son obligatorios.")
            return

        if self.gestor.agregar_empleado(nombre, turno, contrasena):
            messagebox.showinfo("Éxito", f"Empleado {nombre} dado de alta con éxito.")
            self.cargar_empleados()
            self.entry_nombre.delete(0, 'end')
            self.entry_pass.delete(0, 'end')
            
    def dar_baja(self):
        """Elimina un empleado por ID."""
        try:
            empleado_id = int(self.entry_id_baja.get())
        except ValueError:
            messagebox.showerror("Error", "El ID para dar de baja debe ser un número válido.")
            return

        if messagebox.askyesno("Confirmar Baja", f"¿Está seguro de que desea dar de baja al empleado con ID {empleado_id}? (Sus ventas serán preservadas)"):
            if self.gestor.eliminar_empleado(empleado_id):
                messagebox.showinfo("Éxito", f"Empleado con ID {empleado_id} dado de baja.")
                self.cargar_empleados()
                self.entry_id_baja.delete(0, 'end')
                
    def editar_turno(self):
        """Actualiza el turno de un empleado por ID."""
        try:
            empleado_id = int(self.entry_id_editar.get())
            nuevo_turno = self.option_nuevo_turno.get()
        except ValueError:
            messagebox.showerror("Error", "El ID debe ser un número válido.")
            return
        
        if not nuevo_turno:
            messagebox.showwarning("Datos Incompletos", "El campo Nuevo Turno es obligatorio.")
            return
            
        if self.gestor.actualizar_turno(empleado_id, nuevo_turno):
            messagebox.showinfo("Éxito", f"Turno del empleado ID {empleado_id} actualizado a '{nuevo_turno}'.")
            self.cargar_empleados()
            self.entry_id_editar.delete(0, 'end')
            
class ClientesFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión CRUD de Clientes y Lealtad."""
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorClientes()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="💳 GESTIÓN DE CLIENTES Y LEALTAD", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario de Registro ---
        self.form_frame = ctk.CTkFrame(self)
        self.form_frame.grid(row=0, column=0, padx=10, pady=(60, 10), sticky="ew")
        self.form_frame.grid_columnconfigure((1, 3, 5), weight=1)
        
        # Campos del Formulario
        ctk.CTkLabel(self.form_frame, text="Nombre:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_nombre = ctk.CTkEntry(self.form_frame, width=200)
        self.entry_nombre.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.form_frame, text="Teléfono:").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.entry_telefono = ctk.CTkEntry(self.form_frame, width=150)
        self.entry_telefono.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Email:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.entry_email = ctk.CTkEntry(self.form_frame, width=200)
        self.entry_email.grid(row=1, column=1, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.form_frame, text="Cumpleaños (AAAA-MM-DD):").grid(row=1, column=2, padx=5, pady=5, sticky="w")
        self.entry_nacimiento = ctk.CTkEntry(self.form_frame, placeholder_text="Ej: 1990-05-15")
        self.entry_nacimiento.grid(row=1, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.form_frame, text="➕ Registrar Cliente", command=self.registrar_cliente).grid(row=0, column=4, rowspan=2, padx=10, pady=5, sticky="nsew")

        # --- Contenedor de la Tabla ---
        self.table_frame = ctk.CTkFrame(self)
        self.table_frame.grid(row=1, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_frame.grid_columnconfigure(0, weight=1)
        self.table_frame.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_frame)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        scrollbar = ctk.CTkScrollbar(self.table_frame, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_clientes()
        
    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Nombre", "Teléfono", "Cumpleaños")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Teléfono", text="Teléfono", anchor="w")
        tree.heading("Cumpleaños", text="Cumpleaños (MM-DD)", anchor="center")
        
        tree.column("ID", width=50, stretch=False, anchor="center")
        tree.column("Teléfono", width=120, stretch=False, anchor="w")
        tree.column("Cumpleaños", width=120, stretch=False, anchor="center")
        return tree

    def cargar_clientes(self):
        """Consulta y muestra todos los clientes en la tabla."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        clientes = self.gestor.obtener_clientes()
        for c in clientes:
            # c: (id, nombre, telefono, fecha_nacimiento)
            
            # Formatear la fecha para mostrar solo el día y mes
            fecha_display = c[3][5:10] if c[3] and len(c[3]) >= 10 else "N/A"
            
            self.tree.insert("", "end", values=(c[0], c[1], c[2], fecha_display))
            
    def registrar_cliente(self):
        """Recoge datos del formulario y registra un nuevo cliente."""
        nombre = self.entry_nombre.get()
        telefono = self.entry_telefono.get()
        email = self.entry_email.get()
        nacimiento = self.entry_nacimiento.get()
        
        if not nombre or not telefono:
            messagebox.showwarning("Datos Incompletos", "Nombre y Teléfono son obligatorios.")
            return

        # Validación básica de formato de fecha
        if nacimiento and (len(nacimiento) != 10 or nacimiento[4] != '-' or nacimiento[7] != '-'):
            messagebox.showerror("Error de Fecha", "Formato de cumpleaños incorrecto. Use AAAA-MM-DD.")
            return

        if self.gestor.agregar_cliente(nombre, telefono, email, nacimiento):
            messagebox.showinfo("Éxito", f"Cliente {nombre} registrado en el programa de lealtad.")
            self.cargar_clientes()
            self.entry_nombre.delete(0, 'end')
            self.entry_telefono.delete(0, 'end')
            self.entry_email.delete(0, 'end')
            self.entry_nacimiento.delete(0, 'end')

class PromocionesFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión de Promociones (Solo Admin)."""
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorPromociones()
        self.gestor_productos = GestorProductos() # Necesario para mostrar productos disponibles
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="🎁 GESTIÓN DE CUPONES Y PROMOCIONES", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario de Alta de Cupón ---
        self.form_frame = ctk.CTkFrame(self)
        self.form_frame.grid(row=0, column=0, padx=10, pady=(60, 10), sticky="ew")
        self.form_frame.grid_columnconfigure((1, 3, 5), weight=1)
        
        # Campos
        ctk.CTkLabel(self.form_frame, text="Código:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_codigo = ctk.CTkEntry(self.form_frame, width=120)
        self.entry_codigo.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.form_frame, text="Nombre Promoción:").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.entry_nombre = ctk.CTkEntry(self.form_frame, width=200)
        self.entry_nombre.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Tipo:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.option_tipo = ctk.CTkOptionMenu(self.form_frame, values=["PORCENTAJE", "MONTO_FIJO"])
        self.option_tipo.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Valor (0.15/10.00):").grid(row=1, column=2, padx=5, pady=5, sticky="w")
        self.entry_valor = ctk.CTkEntry(self.form_frame, width=100)
        self.entry_valor.grid(row=1, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.form_frame, text="➕ Agregar Cupón", command=self.agregar_promocion).grid(row=0, column=4, rowspan=2, padx=10, pady=5, sticky="nsew")


        # --- Contenedor de la Tabla de Promociones ---
        self.table_frame = ctk.CTkFrame(self)
        self.table_frame.grid(row=1, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_frame.grid_columnconfigure(0, weight=1)
        self.table_frame.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_frame)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        scrollbar = ctk.CTkScrollbar(self.table_frame, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_promociones()
        
    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Código", "Nombre", "Tipo", "Valor")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Código", text="Código", anchor="w")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Tipo", text="Tipo", anchor="center")
        tree.heading("Valor", text="Valor", anchor="e")
        
        tree.column("ID", width=50, stretch=False, anchor="center")
        tree.column("Código", width=100, stretch=False, anchor="w")
        tree.column("Tipo", width=100, stretch=False, anchor="center")
        tree.column("Valor", width=80, stretch=False, anchor="e")
        return tree

    def cargar_promociones(self):
        """Consulta y muestra todos las promociones en la tabla."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        promos = self.gestor.obtener_promociones_admin()
        for p in promos:
            # p: (id, nombre, tipo, valor, fecha_inicio, fecha_fin)
            valor_display = f"{p[3]*100:.0f}%" if p[2] == 'PORCENTAJE' else f"${p[3]:.2f}"
            self.tree.insert("", "end", values=(p[0], p[1], p[2], p[3], valor_display))
            
    def agregar_promocion(self):
        """Recoge datos del formulario y registra un nuevo cupón."""
        codigo = self.entry_codigo.get().upper()
        nombre = self.entry_nombre.get()
        tipo = self.option_tipo.get()
        
        try:
            valor = float(self.entry_valor.get())
            if tipo == 'PORCENTAJE' and (valor < 0 or valor > 1):
                 messagebox.showerror("Error de Valor", "El valor % debe estar entre 0 y 1 (ej: 0.15).")
                 return
        except ValueError:
            messagebox.showerror("Error de Entrada", "El valor debe ser un número válido.")
            return

        if not codigo or not nombre:
            messagebox.showwarning("Datos Incompletos", "Código y Nombre son obligatorios.")
            return

        if self.gestor.agregar_promocion(codigo, nombre, tipo, valor):
            messagebox.showinfo("Éxito", f"Cupón '{codigo}' agregado con éxito.")
            self.cargar_promociones()
            self.entry_codigo.delete(0, 'end')
            self.entry_nombre.delete(0, 'end')
            self.entry_valor.delete(0, 'end')
            
class InventarioFrame(ctk.CTkFrame):
    """Frame dedicado a la gestión de Inventario (Registro y Control del Stock)."""
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorProductos()
        self.master_app = master 
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(self, text="📦 MÓDULO DE INVENTARIO", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Contenedor de Formulario de ALTA ---
        self.form_frame = ctk.CTkFrame(self)
        self.form_frame.grid(row=1, column=0, padx=10, pady=(0, 5), sticky="ew")
        self.form_frame.grid_columnconfigure((1, 3, 5), weight=1)
        
        # Campos de ALTA
        ctk.CTkLabel(self.form_frame, text="Nombre:").grid(row=0, column=0, padx=5, pady=5)
        self.entry_nombre = ctk.CTkEntry(self.form_frame, width=150)
        self.entry_nombre.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Precio:").grid(row=0, column=2, padx=5, pady=5)
        self.entry_precio = ctk.CTkEntry(self.form_frame, width=100)
        self.entry_precio.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Stock Inicial:").grid(row=0, column=4, padx=5, pady=5)
        self.entry_stock = ctk.CTkEntry(self.form_frame, width=80)
        self.entry_stock.grid(row=0, column=5, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Categoría:").grid(row=1, column=0, padx=5, pady=5)
        self.entry_categoria = ctk.CTkEntry(self.form_frame, width=150)
        self.entry_categoria.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
        
        ctk.CTkLabel(self.form_frame, text="Descripción:").grid(row=1, column=2, padx=5, pady=5)
        self.entry_descripcion = ctk.CTkEntry(self.form_frame, width=300)
        self.entry_descripcion.grid(row=1, column=3, columnspan=2, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.form_frame, text="➕ Agregar Producto", command=self.agregar_producto).grid(row=0, column=6, rowspan=2, padx=10, pady=5, sticky="nsew")
        
        # --- Contenedor de RECARGA DE STOCK ---
        self.restock_frame = ctk.CTkFrame(self)
        self.restock_frame.grid(row=2, column=0, padx=10, pady=(5, 5), sticky="ew")
        self.restock_frame.grid_columnconfigure((0, 1, 2), weight=1)
        
        ctk.CTkLabel(self.restock_frame, text="📈 RECARGA DE STOCK:", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=10, pady=5, sticky="w")
        
        ctk.CTkLabel(self.restock_frame, text="ID Producto:").grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.entry_restock_id = ctk.CTkEntry(self.restock_frame, width=80)
        self.entry_restock_id.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.restock_frame, text="Cantidad a Añadir:").grid(row=0, column=3, padx=5, pady=5, sticky="w")
        self.entry_restock_qty = ctk.CTkEntry(self.restock_frame, width=80)
        self.entry_restock_qty.grid(row=0, column=4, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.restock_frame, text="⬆️ Recargar Stock", command=self.actualizar_stock_existente).grid(row=0, column=5, padx=10, pady=5, sticky="ew")

        # --- Contenedor de EDICIÓN DE DESCRIPCIÓN ---
        self.edit_frame = ctk.CTkFrame(self)
        self.edit_frame.grid(row=3, column=0, padx=10, pady=(5, 10), sticky="ew")
        self.edit_frame.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(self.edit_frame, text="✏️ EDICIÓN RÁPIDA:", font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, padx=10, pady=5, sticky="w")
        
        ctk.CTkLabel(self.edit_frame, text="ID Producto:").grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.entry_edit_id = ctk.CTkEntry(self.edit_frame, width=80)
        self.entry_edit_id.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(self.edit_frame, text="Nueva Descripción:").grid(row=0, column=3, padx=5, pady=5, sticky="w")
        self.entry_new_desc = ctk.CTkEntry(self.edit_frame, width=200)
        self.entry_new_desc.grid(row=0, column=4, padx=5, pady=5, sticky="ew")
        
        ctk.CTkButton(self.edit_frame, text="Guardar Descripción", command=self.editar_descripcion_existente).grid(row=0, column=5, padx=10, pady=5, sticky="ew")


        # --- Contenedor de la Tabla ---
        self.table_controls = ctk.CTkFrame(self)
        self.table_controls.grid(row=4, column=0, padx=10, pady=(10, 10), sticky="nsew")
        self.table_controls.grid_columnconfigure(0, weight=1)
        self.table_controls.grid_rowconfigure(0, weight=1)
        
        self._set_treeview_style()
        self.tree = self._crear_treeview(self.table_controls)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        ctk.CTkButton(self.table_controls, text="❌ Eliminar Producto (Seleccionado)", command=self.eliminar_producto, fg_color="red").grid(row=1, column=0, padx=10, pady=(0, 10), sticky="w")
        
        scrollbar = ctk.CTkScrollbar(self.table_controls, command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.cargar_productos()

    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])

    def _crear_treeview(self, parent_frame):
        columns = ("ID", "Nombre", "Precio ($)", "Stock", "Categoría", "Descripción")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        
        # Definir encabezados y ancho
        tree.heading("ID", text="ID", anchor="center")
        tree.heading("Nombre", text="Nombre", anchor="w")
        tree.heading("Precio ($)", text="Precio ($)", anchor="e")
        tree.heading("Stock", text="Stock", anchor="center")
        tree.heading("Categoría", text="Categoría", anchor="w")
        tree.heading("Descripción", text="Descripción", anchor="w")

        tree.column("ID", width=40, stretch=False, anchor="center")
        tree.column("Nombre", width=150, stretch=False, anchor="w")
        tree.column("Precio ($)", width=80, stretch=False, anchor="e")
        tree.column("Stock", width=60, stretch=False, anchor="center")
        tree.column("Categoría", width=120, stretch=False, anchor="w")
        tree.column("Descripción", width=250, stretch=True, anchor="w")
        return tree

    def cargar_productos(self):
        """Consulta y muestra todos los productos en la tabla (Ordenado por ID)."""
        for item in self.tree.get_children():
            self.tree.delete(item)
            
        productos = self.gestor.obtener_productos()
        for p in productos:
            data = (p[0], p[1], f"${p[3]:.2f}", p[4], p[5], p[2])
            self.tree.insert("", "end", iid=p[0], values=data)

    def agregar_producto(self):
        """Recoge datos del formulario y registra un nuevo producto."""
        nombre = self.entry_nombre.get()
        desc = self.entry_descripcion.get()
        categoria = self.entry_categoria.get()
        
        try:
            precio = float(self.entry_precio.get())
            stock = int(self.entry_stock.get())
        except ValueError:
            messagebox.showerror("Error de Entrada", "Precio y Stock deben ser números válidos.")
            return
            
        if not nombre or precio <= 0 or stock < 0:
            messagebox.showwarning("Datos Inválidos", "El Nombre es obligatorio y Precio/Stock deben ser válidos.")
            return

        if self.gestor.agregar_producto(nombre, desc, precio, stock, categoria):
            messagebox.showinfo("Éxito", f"Producto '{nombre}' agregado al inventario.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_nombre.delete(0, 'end')
            self.entry_precio.delete(0, 'end')
            self.entry_stock.delete(0, 'end')
            self.entry_categoria.delete(0, 'end')
            self.entry_descripcion.delete(0, 'end')

    def actualizar_stock_existente(self):
        """Recarga stock a un producto existente."""
        try:
            prod_id = int(self.entry_restock_id.get())
            cantidad = int(self.entry_restock_qty.get())
        except ValueError:
            messagebox.showerror("Error de Entrada", "ID y Cantidad deben ser números enteros válidos.")
            return
            
        if cantidad <= 0:
            messagebox.showwarning("Cantidad Inválida", "La cantidad a añadir debe ser mayor que cero.")
            return

        if self.gestor.actualizar_stock(prod_id, cantidad):
            messagebox.showinfo("Éxito", f"Se recargaron {cantidad} unidades al Producto ID {prod_id}.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_restock_id.delete(0, 'end')
            self.entry_restock_qty.delete(0, 'end')
        else:
            pass 
            
    def editar_descripcion_existente(self):
        """Edita la descripción de un producto existente."""
        try:
            prod_id = int(self.entry_edit_id.get())
            nueva_descripcion = self.entry_new_desc.get()
        except ValueError:
            messagebox.showerror("Error de Entrada", "El ID debe ser un número entero válido.")
            return

        if not nueva_descripcion:
            messagebox.showwarning("Dato Inválido", "La nueva descripción no puede estar vacía.")
            return

        if self.gestor.editar_descripcion(prod_id, nueva_descripcion):
            messagebox.showinfo("Éxito", f"Descripción del Producto ID {prod_id} actualizada.")
            self.cargar_productos()
            self.master_app.recargar_ventas()
            self.entry_edit_id.delete(0, 'end')
            self.entry_new_desc.delete(0, 'end')
        else:
            pass


    def eliminar_producto(self):
        """Elimina el producto seleccionado en la tabla."""
        seleccion = self.tree.focus() 
        
        if not seleccion:
            messagebox.showwarning("Selección Requerida", "Por favor, selecciona un producto de la lista para eliminar.")
            return
            
        try:
            producto_id = int(seleccion)
        except ValueError:
             return
             
        if messagebox.askyesno("Confirmar Eliminación", f"¿Está seguro de que desea eliminar el Producto ID {producto_id}?"):
            if self.gestor.eliminar_producto_db(producto_id):
                messagebox.showinfo("Éxito", f"Producto ID {producto_id} eliminado del inventario.")
                self.cargar_productos()
                self.master_app.recargar_ventas()
            


class VentasTPVFrame(ctk.CTkFrame):
    """Frame dedicado al Punto de Venta (Ventas con diferentes pagos, Tickets)."""
    def __init__(self, master, empleado):
        super().__init__(master)
        self.gestor_ventas = GestorVentas()
        self.gestor_productos = GestorProductos()
        self.gestor_clientes = GestorClientes()
        self.gestor_promociones = GestorPromociones() # <-- NUEVO: Gestor de Promociones
        self.empleado = empleado 
        self.productos_en_menu = {} 
        self.productos_en_carrito = {} 
        self.ultima_venta_id = None 
        
        self.cliente_lealtad_actual = None 
        self.descuento_cumple_rate = 0.0 # Descuento por cumpleaños (10%)
        self.promo_aplicada = None # Código de cupón aplicado (Diccionario)
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- PANEL IZQUIERDO: Menú de Productos ---
        self.menu_frame = ctk.CTkFrame(self)
        self.menu_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        ctk.CTkLabel(self.menu_frame, text="MENÚ DE CAFETERÍA", 
                     font=ctk.CTkFont(size=18, weight="bold")).pack(pady=10)
        
        # Panel de Búsqueda de Cliente (Lealtad)
        self.lealtad_frame = ctk.CTkFrame(self.menu_frame)
        self.lealtad_frame.pack(pady=5, fill="x", padx=5)
        
        ctk.CTkLabel(self.lealtad_frame, text="Buscar Cliente (Nombre):").pack(side="left", padx=(5, 0))
        self.entry_cliente_nombre = ctk.CTkEntry(self.lealtad_frame, width=150)
        self.entry_cliente_nombre.pack(side="left", padx=5)
        ctk.CTkButton(self.lealtad_frame, text="Buscar", command=self.buscar_cliente).pack(side="left", padx=5)
        
        self.lbl_lealtad_info = ctk.CTkLabel(self.lealtad_frame, text="Cliente: N/A", text_color="yellow")
        self.lbl_lealtad_info.pack(side="left", padx=10)

        # Panel de Cupones (AÑADIDO)
        self.cupon_frame = ctk.CTkFrame(self.menu_frame)
        self.cupon_frame.pack(pady=5, fill="x", padx=5)
        
        ctk.CTkLabel(self.cupon_frame, text="Código Cupón:").pack(side="left", padx=(5, 0))
        self.entry_cupon = ctk.CTkEntry(self.cupon_frame, width=100)
        self.entry_cupon.pack(side="left", padx=5)
        ctk.CTkButton(self.cupon_frame, text="Aplicar", command=self.procesar_cupon).pack(side="left", padx=5)
        self.lbl_cupon_info = ctk.CTkLabel(self.cupon_frame, text="Cupón: N/A", text_color="yellow")
        self.lbl_cupon_info.pack(side="left", padx=10)


        self.menu_scroll_frame = ctk.CTkScrollableFrame(self.menu_frame, label_text="Productos Disponibles")
        self.menu_scroll_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.cargar_menu()

        # --- PANEL DERECHO: Carrito de Compras y Pago ---
        self.carrito_frame = ctk.CTkFrame(self)
        self.carrito_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)
        self.carrito_frame.grid_columnconfigure(0, weight=1)
        self.carrito_frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self.carrito_frame, text="🛒 CARRITO DE COMPRAS", 
                     font=ctk.CTkFont(size=18, weight="bold")).grid(row=0, column=0, columnspan=2, pady=10)
                     
        # 1. Tabla/Lista del carrito
        self.carrito_tree = ttk.Treeview(self.carrito_frame, columns=("Producto", "Precio", "Cant", "Subtotal"), show="headings", height=10)
        self.carrito_tree.heading("Producto", text="Producto")
        self.carrito_tree.heading("Precio", text="Precio")
        self.carrito_tree.heading("Cant", text="Cant")
        self.carrito_tree.heading("Subtotal", text="Subtotal")
        self.carrito_tree.column("Cant", width=50, anchor="center")
        self.carrito_tree.column("Precio", width=80, anchor="e")
        self.carrito_tree.column("Subtotal", width=80, anchor="e")
        self.carrito_tree.grid(row=1, column=0, columnspan=2, padx=10, pady=5, sticky="ew")

        # Botón para eliminar del carrito
        self.btn_eliminar = ctk.CTkButton(self.carrito_frame, text="🗑️ Eliminar Producto", 
                                          command=self.eliminar_del_carrito, 
                                          fg_color="red")
        self.btn_eliminar.grid(row=2, column=0, columnspan=2, padx=10, pady=5, sticky="n")

        # 2. Total
        self.total_var = ctk.StringVar(value="Total: $0.00")
        ctk.CTkLabel(self.carrito_frame, textvariable=self.total_var, 
                     font=ctk.CTkFont(size=24, weight="bold")).grid(row=3, column=0, columnspan=2, pady=20)
                     
        # 3. Botones de Pago (Efectivo/Tarjeta)
        pago_frame = ctk.CTkFrame(self.carrito_frame)
        pago_frame.grid(row=4, column=0, columnspan=2, padx=10, pady=10, sticky="ew")
        pago_frame.grid_columnconfigure((0, 1), weight=1)
        
        ctk.CTkButton(pago_frame, text="PAGAR (Efectivo)", 
                      command=lambda: self.procesar_pago('Efectivo')).grid(row=0, column=0, padx=5)
        ctk.CTkButton(pago_frame, text="PAGAR (Tarjeta)", 
                      command=lambda: self.procesar_pago('Tarjeta')).grid(row=0, column=1, padx=5)

        # Botón de Factura (Oculto inicialmente)
        self.btn_factura = ctk.CTkButton(self.carrito_frame, text="📄 Imprimir Factura", 
                                          command=self.facturar_ultima_venta, 
                                          fg_color="darkgreen")
        self.btn_factura.grid(row=5, column=0, columnspan=2, padx=10, pady=5, sticky="ew")
        self.btn_factura.grid_remove() 


        self.actualizar_carrito_vista()
        self.calcular_total()


    def buscar_cliente(self):
        """Busca un cliente por nombre (o parte del nombre) y aplica el descuento de cumpleaños."""
        nombre_busqueda = self.entry_cliente_nombre.get()
        if not nombre_busqueda:
            messagebox.showwarning("Búsqueda", "Ingresa al menos parte del nombre del cliente.")
            self.cliente_lealtad_actual = None
            self.descuento_cumple_rate = 0.0
            self.lbl_lealtad_info.configure(text="Cliente: N/A", text_color="yellow")
            self.calcular_total()
            return

        cliente_match = self.gestor_clientes.buscar_cliente_por_nombre(nombre_busqueda)
        
        if cliente_match: 
            cliente = cliente_match[0]
            self.cliente_lealtad_actual = cliente
            self.descuento_cumple_rate = 0.0 
            
            if cliente['descuento_cumple']:
                self.descuento_cumple_rate = 0.10 # 10% de descuento por cumpleaños
                self.lbl_lealtad_info.configure(text=f"Cliente: {cliente['nombre']} (🥳 ¡CUMPLEAÑOS! 10% OFF)", text_color="lightgreen")
            else:
                self.lbl_lealtad_info.configure(text=f"Cliente: {cliente['nombre']} (Leal)", text_color="yellow")
                
        else:
            self.cliente_lealtad_actual = None
            self.descuento_cumple_rate = 0.0
            self.lbl_lealtad_info.configure(text="Cliente: No Encontrado", text_color="red")
            
        # Reiniciar cupón ya que el descuento total cambia si el cliente cambia
        self.promo_aplicada = None
        self.lbl_cupon_info.configure(text="Cupón: N/A", text_color="yellow")
        self.entry_cupon.delete(0, 'end')

        self.calcular_total()


    def procesar_cupon(self):
        """Procesa el código de cupón ingresado y aplica el descuento o promoción."""
        codigo = self.entry_cupon.get().upper()
        if not codigo:
            self.promo_aplicada = None
            self.lbl_cupon_info.configure(text="Cupón: N/A", text_color="yellow")
            self.calcular_total()
            return

        promo = self.gestor_promociones.obtener_promocion_activa(codigo)

        if promo:
            self.promo_aplicada = promo
            self.lbl_cupon_info.configure(text=f"Cupón: {promo['codigo']} ({promo['nombre']})", text_color="lightgreen")
        else:
            self.promo_aplicada = None
            self.lbl_cupon_info.configure(text="Cupón: INVÁLIDO/VENCIDO", text_color="red")
            messagebox.showwarning("Error de Cupón", "El código de cupón ingresado no es válido o ha expirado.")
        
        # Recalcular total inmediatamente
        self.calcular_total()


    def cargar_menu(self):
        """Carga los productos de la BD como botones en el menú (Se llama desde App.recargar_ventas)."""
        for widget in self.menu_scroll_frame.winfo_children():
            widget.destroy()

        productos = self.gestor_productos.obtener_productos()
        
        for p in productos:
            prod_id, nombre, _, precio, stock, _ = p
            self.productos_en_menu[prod_id] = {'nombre': nombre, 'precio': precio, 'stock': stock}

            btn_text = f"{nombre}\n${precio:.2f} (Stock: {stock})"
            btn = ctk.CTkButton(self.menu_scroll_frame, text=btn_text, 
                                command=lambda id=prod_id: self.agregar_a_carrito(id),
                                fg_color="gray20" if stock > 0 else "gray50",
                                state="normal" if stock > 0 else "disabled") 
            btn.pack(pady=5, fill="x")

    def agregar_a_carrito(self, prod_id):
        """Añade un producto al carrito o incrementa su cantidad."""
        producto = self.productos_en_menu.get(prod_id)
        if not producto: return

        if prod_id in self.productos_en_carrito:
            cantidad_en_carrito = self.productos_en_carrito[prod_id]['cantidad']
        else:
            cantidad_en_carrito = 0

        if producto['stock'] > cantidad_en_carrito:
            if prod_id in self.productos_en_carrito:
                self.productos_en_carrito[prod_id]['cantidad'] += 1
            else:
                self.productos_en_carrito[prod_id] = {
                    'nombre': producto['nombre'],
                    'precio': producto['precio'],
                    'cantidad': 1
                }
            self.actualizar_carrito_vista()
            self.calcular_total()
            self.btn_factura.grid_remove() # Ocultar factura al añadir algo nuevo
        else:
            messagebox.showwarning("Stock Insuficiente", f"No hay más stock de {producto['nombre']} disponible.")
            

    def eliminar_del_carrito(self):
        """Elimina el producto seleccionado en la tabla del carrito."""
        seleccion = self.carrito_tree.focus() 
        
        if seleccion:
            try:
                prod_id_a_eliminar = int(seleccion)
            except ValueError:
                return 
            
            if prod_id_a_eliminar in self.productos_en_carrito:
                del self.productos_en_carrito[prod_id_a_eliminar]
                
                self.actualizar_carrito_vista()
                self.calcular_total()
                self.btn_factura.grid_remove() # Ocultar factura al editar carrito
        else:
            messagebox.showinfo("Selección Requerida", "Por favor, selecciona un producto del carrito para eliminar.")


    def actualizar_carrito_vista(self):
        """Limpia y rellena la tabla del carrito."""
        for item in self.carrito_tree.get_children():
            self.carrito_tree.delete(item)

        for prod_id, data in self.productos_en_carrito.items():
            subtotal = data['precio'] * data['cantidad']
            self.carrito_tree.insert("", "end", iid=prod_id,
                                     values=(data['nombre'], f"${data['precio']:.2f}", data['cantidad'], f"${subtotal:.2f}"))

    def calcular_total(self):
        """Calcula el total de la compra, aplicando el descuento si existe."""
        subtotal_venta = sum(data['precio'] * data['cantidad'] for data in self.productos_en_carrito.values())
        
        # --- LÓGICA DE DESCUENTO ---
        descuento_final = 0.0
        
        # 1. Aplicar Descuento de Cumpleaños (Prioridad 1)
        descuento_cumpleanos = subtotal_venta * self.descuento_cumple_rate
        descuento_final = max(descuento_final, descuento_cumpleanos)
        
        # 2. Aplicar Descuento por Cupón (Prioridad 2)
        if self.promo_aplicada:
            promo = self.promo_aplicada
            
            if promo['tipo'] == 'PORCENTAJE':
                descuento_cupon = subtotal_venta * promo['valor']
                # Se aplica el MAYOR descuento: cumpleaños O cupón (No se suman)
                descuento_final = max(descuento_final, descuento_cupon) 
                
            elif promo['tipo'] == 'MONTO_FIJO':
                # El monto fijo se suma al descuento ya encontrado (o aplica directamente si el % es 0)
                descuento_final += promo['valor'] 
                

        total_final = subtotal_venta - descuento_final
        if total_final < 0: total_final = 0.0 
        
        self.total_var.set(f"Total: ${total_final:.2f} (Desc: ${descuento_final:.2f})")
        return total_final

    
    def procesar_pago(self, tipo_pago):
        """Prepara el pago según el tipo."""
        if not self.productos_en_carrito:
            messagebox.showwarning("Carrito Vacío", "No hay productos en el carrito para procesar el pago.")
            return
            
        total = self.calcular_total()

        if tipo_pago == 'Efectivo':
            self.mostrar_dialogo_cambio(total)
        else: # Tarjeta
            self.finalizar_venta(total, tipo_pago, monto_recibido=total, cambio=0)


    def mostrar_dialogo_cambio(self, total):
        """Muestra una ventana para introducir el monto recibido y calcular el cambio."""
        
        dialog = ctk.CTkToplevel(self)
        dialog.title("Pago en Efectivo")
        dialog.geometry("300x230")
        dialog.grab_set() 
        dialog.transient(self.master.master) 
        
        # Etiqueta de Total
        ctk.CTkLabel(dialog, text=f"Total a Pagar: ${total:.2f}", 
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=10)
        
        # Campo para Monto Recibido
        ctk.CTkLabel(dialog, text="Monto Recibido:").pack(pady=(5, 0))
        monto_recibido_entry = ctk.CTkEntry(dialog)
        monto_recibido_entry.pack(pady=5)
        
        # Etiqueta para el Cambio
        cambio_var = ctk.StringVar(value="Cambio: $0.00")
        cambio_label = ctk.CTkLabel(dialog, textvariable=cambio_var, text_color="green", 
                                    font=ctk.CTkFont(size=14, weight="bold"))
        cambio_label.pack(pady=10)
        
        # Habilitar/Deshabilitar botón de finalizar
        btn_finalizar = ctk.CTkButton(dialog, text="Finalizar Pago", state="disabled", command=lambda: [
            self.finalizar_venta(total, 'Efectivo', float(monto_recibido_entry.get()), float(cambio_var.get().replace("Cambio: $", ""))),
            dialog.destroy()
        ])
        btn_finalizar.pack(pady=10)

        def validar_y_calcular(event):
            """Valida la entrada y calcula el cambio."""
            try:
                monto_recibido = float(monto_recibido_entry.get())
                
                if monto_recibido < total:
                    cambio_var.set("¡Monto insuficiente!")
                    btn_finalizar.configure(state="disabled")
                    return

                cambio = monto_recibido - total
                cambio_var.set(f"Cambio: ${cambio:.2f}")
                btn_finalizar.configure(state="normal")

            except ValueError:
                cambio_var.set("Monto inválido.")
                btn_finalizar.configure(state="disabled")

        monto_recibido_entry.bind('<KeyRelease>', validar_y_calcular)
        monto_recibido_entry.focus_set()
        
        dialog.protocol("WM_DELETE_WINDOW", lambda: [dialog.grab_release(), dialog.destroy()])


    def finalizar_venta(self, total, tipo_pago, monto_recibido, cambio):
        """Función que registra la venta en la BD y limpia el carrito."""
        lista_vendidos = []
        for prod_id, data in self.productos_en_carrito.items():
            lista_vendidos.append((prod_id, data['cantidad'], data['precio']))
        
        exito, venta_id = self.gestor_ventas.registrar_venta(lista_vendidos, tipo_pago, self.empleado['id']) 

        if exito:
            mensaje = f"Venta ID: {venta_id} registrada con éxito ({tipo_pago}). Empleado: {self.empleado['nombre']}"
            if tipo_pago == 'Efectivo':
                mensaje += f"\nRecibido: ${monto_recibido:.2f}, Cambio: ${cambio:.2f}"
            
            messagebox.showinfo("Venta Exitosa", mensaje)
            
            self.ultima_venta_id = venta_id 
            self.btn_factura.grid() 
            
            self.productos_en_carrito = {}
            self.actualizar_carrito_vista()
            self.calcular_total()
            self.cargar_menu() 
        else:
            messagebox.showerror("Venta Fallida", "No se pudo completar la venta. Verifique stock o base de datos.")
            self.cargar_menu()
            
    def facturar_ultima_venta(self):
        """Llama a la función de facturación con el ID de la última venta."""
        if self.ultima_venta_id:
            self.mostrar_dialogo_factura()
        else:
            messagebox.showwarning("Error", "No hay ID de venta reciente para facturar.")

    def mostrar_dialogo_factura(self):
        """Muestra un diálogo para capturar Nombre y RFC del cliente."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Datos de Facturación")
        dialog.geometry("350x250")
        dialog.grab_set() 
        dialog.transient(self.master.master)

        # Campos
        ctk.CTkLabel(dialog, text="Nombre Completo del Cliente:").pack(pady=(15, 0))
        entry_nombre = ctk.CTkEntry(dialog, width=300)
        entry_nombre.pack(pady=5, padx=10)
        entry_nombre.insert(0, "Público General") # Valor por defecto

        ctk.CTkLabel(dialog, text="RFC del Cliente:").pack(pady=(10, 0))
        entry_rfc = ctk.CTkEntry(dialog, width=300)
        entry_rfc.pack(pady=5, padx=10)
        entry_rfc.insert(0, "XAXX010101000") # Valor por defecto

        def procesar():
            nombre = entry_nombre.get()
            rfc = entry_rfc.get()
            
            if not nombre or not rfc:
                 messagebox.showwarning("Error", "Ambos campos son obligatorios.")
                 return
                 
            self.gestor_ventas.generar_factura_pdf(self.ultima_venta_id, nombre, rfc)
            dialog.destroy()

        ctk.CTkButton(dialog, text="Generar y Descargar Factura", command=procesar).pack(pady=20)


class ReportesFrame(ctk.CTkFrame):
    """Frame dedicado a la generación y visualización de Reportes de Ventas."""
    
    def __init__(self, master):
        super().__init__(master)
        self.gestor = GestorReportes()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.reporte_data = None 
        self.productos_data = None
        self.fecha_inicio_reporte = None
        self.fecha_fin_reporte = None

        ctk.CTkLabel(self, text="📊 GENERACIÓN DE REPORTES", 
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=10, sticky="w")
        
        # --- Controles de Fecha ---
        self.controls_frame = ctk.CTkFrame(self)
        self.controls_frame.grid(row=0, column=0, padx=10, pady=(60, 10), sticky="ew")
        
        ctk.CTkLabel(self.controls_frame, text="Fecha Inicio:").pack(side="left", padx=(10, 5))
        self.entry_inicio = ctk.CTkEntry(self.controls_frame, placeholder_text=datetime.now().strftime("%Y-%m-%d"))
        self.entry_inicio.pack(side="left", padx=5)

        ctk.CTkLabel(self.controls_frame, text="Fecha Fin:").pack(side="left", padx=(10, 5))
        self.entry_fin = ctk.CTkEntry(self.controls_frame, placeholder_text=datetime.now().strftime("%Y-%m-%d"))
        self.entry_fin.pack(side="left", padx=5)
        
        ctk.CTkButton(self.controls_frame, text="Generar Reporte", command=self.generar_reporte).pack(side="left", padx=15)
        self.btn_exportar = ctk.CTkButton(self.controls_frame, text="Exportar a PDF", command=self.exportar_pdf, state="disabled")
        self.btn_exportar.pack(side="left", padx=5)

        # --- Área de Resultados (Scrollable) ---
        self.results_scroll_frame = ctk.CTkScrollableFrame(self, label_text="Resultados del Reporte")
        self.results_scroll_frame.grid(row=1, column=0, padx=10, pady=10, sticky="nsew")

        self.lbl_total_general = ctk.CTkLabel(self.results_scroll_frame, text="TOTAL GENERAL: $0.00", font=ctk.CTkFont(size=18, weight="bold"))
        self.lbl_total_general.pack(anchor="w", padx=10, pady=(10, 5))
        self.lbl_total_efectivo = ctk.CTkLabel(self.results_scroll_frame, text="Efectivo: $0.00")
        self.lbl_total_efectivo.pack(anchor="w", padx=10)
        self.lbl_total_tarjeta = ctk.CTkLabel(self.results_scroll_frame, text="Tarjeta: $0.00")
        self.lbl_total_tarjeta.pack(anchor="w", padx=10)

        ctk.CTkLabel(self.results_scroll_frame, text="\n--- Ventas por Producto ---", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10)
        self.productos_tree = self._crear_productos_treeview(self.results_scroll_frame)
        self.productos_tree.pack(fill="x", padx=10, pady=5)
        
        ctk.CTkLabel(self.results_scroll_frame, text="\n--- Detalle de Transacciones ---", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10)
        self.detalle_tree = self._crear_detalle_treeview(self.results_scroll_frame)
        self.detalle_tree.pack(fill="x", padx=10, pady=5)
        
        self._set_treeview_style()


    def _set_treeview_style(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2A2D2E", foreground="#DCE4EE", fieldbackground="#2A2D2E", bordercolor="#2A2D2E")
        style.map('Treeview', background=[('selected', '#1F6AA5')])


    def _crear_productos_treeview(self, parent_frame):
        columns = ("Producto", "Cantidad", "Ingresos ($)")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=5)
        tree.heading("Producto", text="Producto", anchor="w")
        tree.heading("Cantidad", text="Cantidad", anchor="center")
        tree.heading("Ingresos ($)", text="Ingresos ($)", anchor="e")
        tree.column("Cantidad", width=80, stretch=False, anchor="center")
        tree.column("Ingresos ($)", width=100, stretch=False, anchor="e")
        return tree

    def _crear_detalle_treeview(self, parent_frame):
        columns = ("ID Venta", "Fecha/Hora", "Total ($)", "Pago", "Empleado")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("ID Venta", text="ID Venta", anchor="center")
        tree.heading("Fecha/Hora", text="Fecha/Hora", anchor="center")
        tree.heading("Total ($)", text="Total ($)", anchor="e")
        tree.heading("Pago", text="Pago", anchor="center")
        tree.heading("Empleado", text="Empleado", anchor="w")
        tree.column("ID Venta", width=60, stretch=False, anchor="center")
        tree.column("Total ($)", width=80, stretch=False, anchor="e")
        tree.column("Pago", width=80, stretch=False, anchor="center")
        return tree


    def generar_reporte(self):
        """Recoge las fechas y consulta la BD para llenar los treeviews."""
        fecha_inicio_str = self.entry_inicio.get() or datetime.now().strftime("%Y-%m-%d")
        fecha_fin_str = self.entry_fin.get() or datetime.now().strftime("%Y-%m-%d")

        try:
            datetime.strptime(fecha_inicio_str, "%Y-%m-%d")
            datetime.strptime(fecha_fin_str, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("Error de Formato", "Por favor, usa el formato de fecha AAAA-MM-DD.")
            return

        self.fecha_inicio_reporte = fecha_inicio_str
        self.fecha_fin_reporte = fecha_fin_str
        
        fecha_inicio_db = f"{fecha_inicio_str} 00:00:00"
        fecha_fin_db = f"{fecha_fin_str} 23:59:59"
        
        # --- LIMPIEZA INICIAL ---
        self._limpiar_treeview(self.detalle_tree)
        self._limpiar_treeview(self.productos_tree)
        # ------------------------

        self.reporte_data = self.gestor.obtener_resumen_ventas(fecha_inicio_db, fecha_fin_db)
        if self.reporte_data and self.reporte_data['total_general'] and self.reporte_data['total_general'] > 0:
            self.lbl_total_general.configure(text=f"TOTAL GENERAL: ${self.reporte_data['total_general']:.2f}")
            self.lbl_total_efectivo.configure(text=f"Efectivo: ${self.reporte_data['total_efectivo']:.2f}")
            self.lbl_total_tarjeta.configure(text=f"Tarjeta: ${self.reporte_data['total_tarjeta']:.2f}")
            
            self._llenar_detalle_transacciones(self.reporte_data['ventas_detalle'])
            self.btn_exportar.configure(state="normal")
        else:
            self.lbl_total_general.configure(text="TOTAL GENERAL: $0.00")
            self.lbl_total_efectivo.configure(text="Efectivo: $0.00")
            self.lbl_total_tarjeta.configure(text="Tarjeta: $0.00")
            self.btn_exportar.configure(state="disabled")

        self.productos_data = self.gestor.obtener_productos_vendidos(fecha_inicio_db, fecha_fin_db)
        self._llenar_productos_vendidos(self.productos_data)


    def exportar_pdf(self):
        """Llama al gestor para generar el PDF con los datos cargados."""
        if not self.reporte_data or not self.productos_data:
            messagebox.showwarning("Sin Datos", "Genera un reporte primero antes de exportar.")
            return
            
        self.gestor.generar_pdf(self.reporte_data, self.productos_data, 
                                self.fecha_inicio_reporte, self.fecha_fin_reporte)


    def _limpiar_treeview(self, tree):
        for item in tree.get_children():
            tree.delete(item)

    def _llenar_detalle_transacciones(self, detalle_list):
        self._limpiar_treeview(self.detalle_tree)
        for venta in detalle_list:
            datos = (venta[0], venta[1], f"${venta[2]:.2f}", venta[3], venta[4])
            self.detalle_tree.insert("", "end", values=datos)
            
    def _llenar_productos_vendidos(self, productos_list):
        self._limpiar_treeview(self.productos_tree)
        for producto in productos_list:
            datos = (producto[0], producto[1], f"${producto[2]:.2f}")
            self.productos_tree.insert("", "end", values=datos)


class App(ctk.CTk):
    """Ventana Principal del Sistema GPCafé. Contiene la navegación principal."""
    def __init__(self, empleado):
        super().__init__()

        self.empleado_actual = empleado 
        self.es_administrador = (empleado['id'] == 1) 
        
        self.title(f"GPCafé - Sistema de Ventas y Gestión (Sesión: {self.empleado_actual['nombre']})")
        self.geometry(f"{1100}x{650}")

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        
        # --- 1. Inicializar los Frames (Módulos) ---
        self.inventario_frame = InventarioFrame(self)
        self.ventas_frame = VentasTPVFrame(self, self.empleado_actual)
        self.reportes_frame = ReportesFrame(self)
        self.empleados_frame = EmpleadosFrame(self) 
        self.clientes_frame = ClientesFrame(self) 
        self.current_frame = None 

        # --- 2. Creación del Panel de Navegación Lateral ---
        self.navigation_frame = ctk.CTkFrame(self, corner_radius=0)
        self.navigation_frame.grid(row=0, column=0, sticky="nsew")
        self.navigation_frame.grid_rowconfigure(8, weight=1)

        ctk.CTkLabel(self.navigation_frame, text="GPCafé System",
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=20)

        # Creación de BOTONES
        current_row = 1
        
        # 2a. Botón de Inventario (Solo Admin)
        if self.es_administrador:
            self.btn_inventario = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                                text="📦 Inventario y Stock", anchor="w",
                                                command=lambda: self.select_frame_by_name("inventario"))
            self.btn_inventario.grid(row=current_row, column=0, sticky="ew")
            current_row += 1 
        
        # 2b. Botón de Ventas (Todos)
        self.btn_ventas = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                         text="💰 Ventas (TPV)", anchor="w",
                                         command=lambda: self.select_frame_by_name("ventas"))
        self.btn_ventas.grid(row=current_row, column=0, sticky="ew")
        current_row += 1

        # 2c. Botón de Reportes (TODOS) <--- CAMBIO APLICADO AQUÍ
        self.btn_reportes = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                            text="📊 Reportes Diarios", anchor="w", command=lambda: self.select_frame_by_name("reportes"))
        self.btn_reportes.grid(row=current_row, column=0, sticky="ew")
        current_row += 1
        
        # 2d. Botón de Gestión de Empleados (Solo Admin)
        if self.es_administrador:
            self.btn_empleados = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                                text="👤 Gestión Empleados", anchor="w", command=lambda: self.select_frame_by_name("empleados"))
            self.btn_empleados.grid(row=current_row, column=0, sticky="ew")
            current_row += 1
            
        # 2e. Botón de GESTIÓN DE CLIENTES (TODOS)
        self.btn_clientes = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                            text="👥 Gestión Clientes", anchor="w", command=lambda: self.select_frame_by_name("clientes"))
        self.btn_clientes.grid(row=current_row, column=0, sticky="ew")
        current_row += 1
        
        # 3. Botón de Cerrar Sesión
        self.btn_logout = ctk.CTkButton(self.navigation_frame, corner_radius=0, height=40, border_spacing=10,
                                         text="🚪 Cerrar Sesión", anchor="w", fg_color="gray60",
                                         command=self.logout)
        self.btn_logout.grid(row=7, column=0, sticky="ew", pady=(20, 10))


        # Llamada de Inicialización Retrasada
        self.after(250, lambda: self.select_frame_by_name("ventas")) 
        
    def logout(self):
        """Cierra la sesión actual y vuelve a la pantalla de Login."""
        if messagebox.askyesno("Confirmar", "¿Está seguro de que desea cerrar la sesión?"):
            self.destroy()
            login_app = LoginFrame()
            login_app.mainloop()

    def recargar_ventas(self):
        """FUNCIÓN CENTRAL: Forzar la recarga del menú en la vista de ventas (Necesaria tras cambios en Inventario)."""
        self.ventas_frame.cargar_menu()

    def select_frame_by_name(self, name):
        """Cambia el frame de contenido principal y actualiza los botones."""
        
        # 1. Configurar Colores (visibilidad y estado del botón)
        if hasattr(self, 'btn_inventario'):
            self.btn_inventario.configure(fg_color=("gray75", "gray25") if name == "inventario" else "transparent")
            
        if hasattr(self, 'btn_empleados'):
            self.btn_empleados.configure(fg_color=("gray75", "gray25") if name == "empleados" else "transparent")
            
        self.btn_reportes.configure(fg_color=("gray75", "gray25") if name == "reportes" else "transparent") # <--- YA NO NECESITA IF
            
        self.btn_ventas.configure(fg_color=("gray75", "gray25") if name == "ventas" else "transparent")
        self.btn_clientes.configure(fg_color=("gray75", "gray25") if name == "clientes" else "transparent") 
        
        if self.current_frame: self.current_frame.grid_forget()

        # 2. Lógica de Frames
        if name == "inventario":
            if not self.es_administrador: 
                messagebox.showerror("Acceso Denegado", "No tienes permisos de administrador.")
                self.select_frame_by_name("ventas")
                return
            self.current_frame = self.inventario_frame
            self.inventario_frame.cargar_productos()
            
        elif name == "ventas":
            self.current_frame = self.ventas_frame
            self.ventas_frame.cargar_menu() 
            
        elif name == "reportes": # <--- YA NO NECESITA RESTRICCIÓN DE ADMIN
            self.current_frame = self.reportes_frame
            
        elif name == "empleados":
            if not self.es_administrador: 
                messagebox.showerror("Acceso Denegado", "No tienes permisos de administrador para este módulo.")
                self.select_frame_by_name("ventas")
                return
            self.current_frame = self.empleados_frame
            self.empleados_frame.cargar_empleados()
            
        elif name == "clientes": 
            self.current_frame = self.clientes_frame
            self.clientes_frame.cargar_clientes() 
            
        else: 
             return
            
        self.current_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)


if __name__ == "__main__":
    # 1. Aseguramos que la BD y tablas existan antes de iniciar la app
    inicializar_base_datos()
    
    # 2. Inserta datos de prueba
    conn = crear_conexion(DB_NAME)
    if conn:
        cursor = conn.cursor()
        # Insertar Empleado de prueba (ID 1, Contraseña 1234)
        if cursor.execute("SELECT COUNT(*) FROM empleados").fetchone()[0] == 0:
            cursor.execute("INSERT INTO empleados (id, nombre, turno, contrasena) VALUES (1, 'Don Pepe', 'Matutino', '1234')")
            print("Empleado de prueba 'Don Pepe' insertado (ID 1, Contraseña: 1234).")
        
        # Insertar Productos de prueba
        if cursor.execute("SELECT COUNT(*) FROM productos").fetchone()[0] == 0:
            # Insertar productos de ejemplo
            cursor.execute("INSERT INTO productos (id, nombre, descripcion, precio, stock, categoria) VALUES (1, 'Capuchino', 'Café con espuma', 45.00, 100, 'Bebidas')")
            cursor.execute("INSERT INTO productos (id, nombre, descripcion, precio, stock, categoria) VALUES (2, 'Latte Vainilla', 'Latte con vainilla', 55.50, 80, 'Bebidas')")
            cursor.execute("INSERT INTO productos (id, nombre, descripcion, precio, stock, categoria) VALUES (3, 'Pan Chocolate', 'Pan con chocolate', 28.00, 40, 'Panadería')")
            print("Productos de prueba insertados.")
        conn.commit()
        conn.close()
    
    # 3. Inicia la ventana de Login
    login_app = LoginFrame()
    login_app.mainloop()