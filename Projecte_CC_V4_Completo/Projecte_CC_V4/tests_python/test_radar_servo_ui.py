import sys
import unittest
from unittest.mock import MagicMock, patch

sys.modules["serial"] = MagicMock()
with patch("tkinter.Tk") as mock_root:
    mock_root.return_value = MagicMock()
    import Interfaz_V4 as app


class TestRadarServoUI(unittest.TestCase):
    def setUp(self):
        app.limpiar_estado_telemetria_local()
        app.sesion_ui_activa = False
        app.mySerial = MagicMock()
        app.mySerial.is_open = True
        app.btn_track = MagicMock()
        app.ax_radar = MagicMock()
        app.ax_radar.get_ylim.return_value = (0, 100)
        app.linea_guia_radar = MagicMock()
        app.canvas = MagicMock()
        app.tituloLabel = MagicMock()
        app.lbl_estado_radar = MagicMock()

    def test_posicion_servo_manual_y_limites(self):
        app.ordenar_posicion_servo(45)
        self.assertEqual(app.angulo_guia_manual, 45)
        self.assertFalse(app.modo_track_activo)
        app.mySerial.write.assert_called_with(f"2:45*{app.calcular_checksum('2:45')}\n".encode("utf-8"))

        app.ordenar_posicion_servo(250)
        self.assertEqual(app.angulo_guia_manual, 180)
        app.mySerial.write.assert_called_with(f"2:180*{app.calcular_checksum('2:180')}\n".encode("utf-8"))

    def test_modos_track_y_barrido_auto(self):
        app.activar_track_servo()
        self.assertTrue(app.modo_track_activo)
        self.assertIsNone(app.angulo_guia_manual)
        app.mySerial.write.assert_called_with(f"2:TRACK*{app.calcular_checksum('2:TRACK')}\n".encode("utf-8"))

        app.activar_barrido_servo()
        self.assertFalse(app.modo_track_activo)
        app.mySerial.write.assert_called_with(f"2:AUTO*{app.calcular_checksum('2:AUTO')}\n".encode("utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
