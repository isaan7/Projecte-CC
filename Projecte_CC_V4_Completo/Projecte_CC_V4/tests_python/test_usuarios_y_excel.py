import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.modules["serial"] = MagicMock()
with patch("tkinter.Tk") as mock_root:
    mock_root.return_value = MagicMock()
    import Interfaz_V4 as app


class TestUsuariosYExcel(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        app.FICHERO_USUARIOS = os.path.join(self.temp_dir.name, "usuarios.json")
        app.FICHERO_EVENTOS = os.path.join(self.temp_dir.name, "eventos_satelite.txt")
        app.FICHERO_EXCEL_EVENTOS = os.path.join(self.temp_dir.name, "eventos_satelite.xlsx")
        app.FICHERO_EXCEL_OPERADOR = os.path.join(self.temp_dir.name, "eventos_satelite_operador.xlsx")
        app.FICHERO_CSV_RESPALDO = os.path.join(self.temp_dir.name, "eventos_satelite.csv")
        app.SESION_ACTUAL = {"usuario": None, "es_admin": False, "es_superadmin": False}

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_gestion_usuarios_y_roles(self):
        app.guardar_usuarios({
            "op1": {"password": "abc", "dni": "11111111A", "is_admin": False},
            "adm1": {"password": "xyz", "dni": "22222222B", "is_admin": True},
        })
        datos = app.cargar_usuarios()
        self.assertFalse(datos["op1"]["is_admin"])
        self.assertTrue(datos["adm1"]["is_admin"])

    def test_excel_oculta_eventos_admin_a_operadores(self):
        app.SESION_ACTUAL = {"usuario": "op1", "es_admin": False, "es_superadmin": False}
        app.registrar_evento("Comando", "Inicio del sistema")
        app.registrar_evento_admin("Cambio de rol de usuario", actor="Admin")

        vista_operador = app.leer_eventos_desde_excel(incluir_admin=False)
        vista_admin = app.leer_eventos_desde_excel(incluir_admin=True)

        self.assertEqual(len(vista_operador), 1)
        self.assertEqual(len(vista_admin), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
