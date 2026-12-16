import sys
import unittest
from unittest.mock import MagicMock, patch

sys.modules["serial"] = MagicMock()
with patch("tkinter.Tk") as mock_root:
    mock_root.return_value = MagicMock()
    import Interfaz_V4 as app


class TestVentiladorUI(unittest.TestCase):
    def setUp(self):
        app.limpiar_estado_telemetria_local()
        app.sesion_ui_activa = False
        app.mySerial = MagicMock()
        app.mySerial.is_open = True
        app.btn_ventilador = MagicMock()
        app.lbl_estado_fan = MagicMock()
        app.tituloLabel = MagicMock()

    def test_encender_y_apagar_ventilador(self):
        self.assertFalse(app.ventilador_encendido)
        app.ToggleVentiladorClick()
        self.assertTrue(app.ventilador_encendido)
        trama_on = f"11:1*{app.calcular_checksum('11:1')}\n".encode("utf-8")
        app.mySerial.write.assert_called_with(trama_on)
        app.btn_ventilador.config.assert_called_with(text="Apagar Vent.", bg=app.COLOR_FALLO)

        app.ToggleVentiladorClick()
        self.assertFalse(app.ventilador_encendido)
        trama_off = f"11:0*{app.calcular_checksum('11:0')}\n".encode("utf-8")
        app.mySerial.write.assert_called_with(trama_off)
        app.btn_ventilador.config.assert_called_with(text="Encender Vent.", bg=app.COLOR_OK)


if __name__ == "__main__":
    unittest.main(verbosity=2)
